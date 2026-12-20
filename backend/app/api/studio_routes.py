"""Authenticated RoomIQ studio, private saved designs, optional AWS storage, weather."""
import asyncio
import base64
import hashlib
import hmac
import json
import logging
import math
import re
import secrets
import smtplib
import ssl
import sqlite3
import threading
import time
import uuid
from contextlib import contextmanager
from email.message import EmailMessage
from email.utils import formataddr
from pathlib import Path
from weakref import WeakValueDictionary

import httpx
from fastapi import APIRouter, File, Form, HTTPException, Request, UploadFile
from pydantic import BaseModel, Field
from starlette.concurrency import run_in_threadpool

from app.api.voice_edit_routes import source
from app.api.editor_routes import prepare, remember_scene
from app.schemas.scene import RoomScene
from app.voice.design_agent import evidence, session
from app.reasoning.design_intent import digest

router = APIRouter(prefix="/studio", tags=["studio"])
STORAGE_LOCK = asyncio.Lock()
AUTH_THROTTLE_LOCK = threading.Lock()
AUTH_LOCKS = WeakValueDictionary()
OTP_LIFETIME = 300
RESET_LIFETIME = 600
RESEND_COOLDOWN = 60
OTP_ATTEMPTS = 5
DESIGN_LOCKS = WeakValueDictionary()

def design_lock(user,design):
    key=(user,design)
    lock=DESIGN_LOCKS.get(key)
    if lock is None:
        lock=asyncio.Lock();DESIGN_LOCKS[key]=lock
    return lock


def mode(s):
    if s.roomiq_studio_auth == "cognito":
        if not (s.roomiq_studio_aws_verified and s.aws_cognito_app_client_id and s.aws_cognito_user_pool_id and
                s.aws_s3_bucket and s.aws_dynamodb_table):
            raise HTTPException(503, "Account service is temporarily unavailable.")
        return "cognito"
    if s.roomiq_env not in ("development", "test"):
        raise HTTPException(503, "Account service is temporarily unavailable.")
    return "local"


def aws(s, service):
    logging.getLogger("botocore").setLevel(logging.WARNING)
    logging.getLogger("boto3").setLevel(logging.WARNING)
    import boto3
    from botocore.config import Config
    return boto3.client(service, region_name=s.aws_region,
                        config=Config(retries={"total_max_attempts": 1}, connect_timeout=5, read_timeout=20))


@contextmanager
def db(s):
    p = Path(s.roomiq_cache_dir) / "studio_private" / "studio.sqlite3"
    p.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(p, timeout=5) as con:
        con.execute("CREATE TABLE IF NOT EXISTS users (email TEXT PRIMARY KEY, uid TEXT UNIQUE, salt TEXT, password TEXT)")
        if "name" not in {row[1] for row in con.execute("PRAGMA table_info(users)")}:
            try:
                con.execute("ALTER TABLE users ADD COLUMN name TEXT NOT NULL DEFAULT ''")
            except sqlite3.OperationalError:
                if "name" not in {row[1] for row in con.execute("PRAGMA table_info(users)")}:raise
        con.execute("CREATE TABLE IF NOT EXISTS tokens (token TEXT PRIMARY KEY, uid TEXT, expires INTEGER, verified INTEGER NOT NULL DEFAULT 0)")
        columns = {row[1] for row in con.execute("PRAGMA table_info(tokens)")}
        if "verified" not in columns:
            try:
                con.execute("ALTER TABLE tokens ADD COLUMN verified INTEGER NOT NULL DEFAULT 0")
            except sqlite3.OperationalError:
                if "verified" not in {row[1] for row in con.execute("PRAGMA table_info(tokens)")}:raise
        # Previous developer-inbox sessions must authenticate under the new policy.
        if "password_auth" not in {row[1] for row in con.execute("PRAGMA table_info(tokens)")}:
            try:
                con.execute("ALTER TABLE tokens ADD COLUMN password_auth INTEGER NOT NULL DEFAULT 0")
            except sqlite3.OperationalError:
                if "password_auth" not in {row[1] for row in con.execute("PRAGMA table_info(tokens)")}:raise
        con.execute("CREATE TABLE IF NOT EXISTS account_challenges (id TEXT PRIMARY KEY, version TEXT, expires INTEGER, data TEXT)")
        con.execute("CREATE TABLE IF NOT EXISTS designs (uid TEXT, id TEXT, updated INTEGER, snapshot BLOB, PRIMARY KEY(uid,id))")
        yield con


def email_ready(s):
    if s.roomiq_email_provider=="ses":
        return bool(s.roomiq_studio_aws_verified and s.ses_from_email and len(s.roomiq_otp_secret)>=32)
    sender=s.smtp_from_email or s.smtp_username
    same_sender=(s.smtp_host.lower()!="smtp.gmail.com" or sender.casefold()==s.smtp_username.casefold())
    return bool(s.smtp_host and s.smtp_username and s.smtp_password and s.smtp_use_tls and same_sender
                and (s.roomiq_env not in {"production","staging"}))


def send_otp_email(s, recipient: str, code: str) -> None:
    if not email_ready(s):
        raise HTTPException(503,"Email verification is unavailable. Configure the email sender.")
    message=(f"Your RoomIQ verification code is: {code}\n\n"
             "This code expires in five minutes. If you did not request it, ignore this email.")
    subject="Your RoomIQ verification code"
    try:
        if s.roomiq_email_provider=="ses":
            aws(s,"ses").send_email(Source=formataddr(("RoomIQ",s.ses_from_email)),
                Destination={"ToAddresses":[recipient]},
                Message={"Subject":{"Data":subject,"Charset":"UTF-8"},
                         "Body":{"Text":{"Data":message,"Charset":"UTF-8"}}})
            return
        msg=EmailMessage()
        msg["Subject"]=subject
        msg["From"]=formataddr(("RoomIQ",s.smtp_from_email or s.smtp_username))
        msg["To"]=recipient
        msg.set_content(message)
        password=s.smtp_password.replace(" ","") if s.smtp_host.lower()=="smtp.gmail.com" else s.smtp_password
        if s.smtp_port==465:
            with smtplib.SMTP_SSL(s.smtp_host,s.smtp_port,timeout=15,context=ssl.create_default_context()) as client:
                client.login(s.smtp_username,password)
                client.send_message(msg)
        else:
            with smtplib.SMTP(s.smtp_host,s.smtp_port,timeout=15) as client:
                client.starttls(context=ssl.create_default_context())
                client.login(s.smtp_username,password)
                client.send_message(msg)
    except Exception as exc:
        raise HTTPException(502,"Unable to send the verification email. Please try again.") from exc


def hash_token(value):
    return hashlib.sha256(value.encode()).hexdigest()


def password_hash(password,salt):
    # Preserve the format used by existing RoomIQ password accounts.
    return hashlib.pbkdf2_hmac("sha256",password.encode(),bytes.fromhex(salt),600_000).hex()


def password_matches(password,salt,stored):
    if not salt or not stored:return False
    try:return hmac.compare_digest(password_hash(password,salt),stored)
    except ValueError:return False


class Credentials(BaseModel):
    email: str = Field(min_length=3,max_length=254)
    name: str = Field(default="",max_length=100)
    password: str = Field(default="",max_length=128)
    confirm_password: str = Field(default="",max_length=128)
    code: str = Field(default="",max_length=6)
    challenge_id: str = Field(default="",max_length=128)
    reset_token: str = Field(default="",max_length=128)
    purpose: str = Field(default="register",max_length=12)


def email_value(raw):
    email=raw.strip().casefold()
    if not re.fullmatch(r"[^@\s<>]+@[^@\s<>]+\.[^@\s<>]+",email) or any(ord(c)<32 for c in email):
        raise HTTPException(400,"Enter a valid email address.")
    return email


def validate_password(body):
    if len(body.password)<8:
        raise HTTPException(400,"Use at least eight characters for your password.")
    if body.password!=body.confirm_password:
        raise HTTPException(400,"Passwords do not match.")


def otp_hash(s,challenge_id,code):
    key=s.roomiq_otp_secret or (s.smtp_password if s.roomiq_email_provider=="smtp" else "")
    if not key or (s.roomiq_email_provider=="ses" and len(key)<32):
        raise HTTPException(503,"Email verification is unavailable. Configure the email sender.")
    return hmac.new(key.encode(),f"{challenge_id}:{code}".encode(),hashlib.sha256).hexdigest()


def account_lock(email):
    with AUTH_THROTTLE_LOCK:
        lock=AUTH_LOCKS.get(email)
        if lock is None:
            lock=threading.RLock()
            AUTH_LOCKS[email]=lock
    return lock


def challenge_key(email,purpose):
    return "STUDIO_OTP#"+hash_token(purpose+":"+email)


def cloud_challenge_key(key):
    return {"pk":{"S":key},"sk":{"S":"CHALLENGE"}}


def read_challenge(s,key):
    if mode(s)=="local":
        with db(s) as con:
            row=con.execute("SELECT data FROM account_challenges WHERE id=?",(key,)).fetchone()
        return json.loads(row[0]) if row else None
    item=aws(s,"dynamodb").get_item(TableName=s.aws_dynamodb_table,
        Key=cloud_challenge_key(key),ConsistentRead=True).get("Item")
    return json.loads(item["data"]["S"]) if item else None


def write_challenge(s,key,state,previous):
    state={**state,"version":secrets.token_hex(16)}
    raw=json.dumps(state,separators=(",",":"))
    if mode(s)=="local":
        with db(s) as con:
            if previous:
                changed=con.execute("UPDATE account_challenges SET version=?,expires=?,data=? WHERE id=? AND version=?",
                    (state["version"],state["expires"],raw,key,previous["version"])).rowcount
            else:
                changed=con.execute("INSERT OR IGNORE INTO account_challenges VALUES(?,?,?,?)",
                    (key,state["version"],state["expires"],raw)).rowcount
            if changed!=1:raise HTTPException(409,"Verification changed. Request a new code.")
    else:
        condition={"ConditionExpression":"attribute_not_exists(pk)"}
        if previous:
            condition={"ConditionExpression":"#v = :previous",
                       "ExpressionAttributeNames":{"#v":"version"},
                       "ExpressionAttributeValues":{":previous":{"S":previous["version"]}}}
        try:
            aws(s,"dynamodb").put_item(TableName=s.aws_dynamodb_table,
                Item={**cloud_challenge_key(key),"data":{"S":raw},"version":{"S":state["version"]},
                      "expires":{"N":str(state["expires"])}},**condition)
        except Exception as exc:
            if cloud_error(exc)=="ConditionalCheckFailedException":
                raise HTTPException(409,"Verification changed. Request a new code.") from exc
            raise
    return state


def delete_challenge(s,key,state):
    if mode(s)=="local":
        with db(s) as con:
            con.execute("DELETE FROM account_challenges WHERE id=? AND version=?",(key,state["version"]))
    else:
        aws(s,"dynamodb").delete_item(TableName=s.aws_dynamodb_table,Key=cloud_challenge_key(key),
            ConditionExpression="#v = :previous",ExpressionAttributeNames={"#v":"version"},
            ExpressionAttributeValues={":previous":{"S":state["version"]}})


def cloud_error(exc):
    return getattr(exc,"response",{}).get("Error",{}).get("Code")


def find_account(s,email):
    if mode(s)=="local":
        with db(s) as con:
            row=con.execute("SELECT uid,salt,password,name FROM users WHERE email=?",(email,)).fetchone()
        return {"uid":row[0],"salt":row[1],"password":row[2],"name":row[3]} if row else None
    try:
        result=aws(s,"cognito-idp").admin_get_user(UserPoolId=s.aws_cognito_user_pool_id,Username=email)
    except Exception as exc:
        if cloud_error(exc)=="UserNotFoundException":return None
        raise
    attrs={attr["Name"]:attr["Value"] for attr in result.get("UserAttributes",[])}
    return {"uid":result["Username"],"email":attrs.get("email"),"verified":attrs.get("email_verified")=="true",
            "enabled":result.get("Enabled",True),"status":result.get("UserStatus")}


def local_token(con,uid,email):
    token=secrets.token_urlsafe(32)
    now=int(time.time())
    con.execute("DELETE FROM tokens WHERE expires<?",(now,))
    con.execute("INSERT INTO tokens(token,uid,expires,verified,password_auth) VALUES(?,?,?,1,1)",
                (hash_token(token),uid,now+43200))
    return {"token":token,"email":email}


def verified_session_key(token):
    return {"pk":{"S":"STUDIO_AUTH#"+hash_token(token)},"sk":{"S":"email_verified"}}


def cognito_session(s,result,email):
    token=result["AuthenticationResult"]["AccessToken"]
    claims=json.loads(base64.urlsafe_b64decode(token.split(".")[1]+"==="))
    aws(s,"dynamodb").put_item(TableName=s.aws_dynamodb_table,
        Item={**verified_session_key(token),"expires":{"N":str(claims["exp"])}})
    return {"token":token,"email":email}


def login(s,email,password):
    if not password:raise HTTPException(401,"Email or password is incorrect.")
    if mode(s)=="cognito":
        result=aws(s,"cognito-idp").initiate_auth(ClientId=s.aws_cognito_app_client_id,
            AuthFlow="USER_PASSWORD_AUTH",AuthParameters={"USERNAME":email,"PASSWORD":password})
        if not result.get("AuthenticationResult"):
            raise HTTPException(401,"Unable to sign in. Reset your password or verify your account.")
        return cognito_session(s,result,email)
    account=find_account(s,email)
    if not account or not password_matches(password,account["salt"],account["password"]):
        if not account or not account.get("password"):
            password_hash(password or "invalid","0"*32)
        raise HTTPException(401,"Email or password is incorrect. Use Forgot password if needed.")
    with db(s) as con:
        return local_token(con,account["uid"],email)


def issue_challenge(s,email,purpose,body,resend=False):
    key=challenge_key(email,purpose)
    previous=read_challenge(s,key)
    now=int(time.time())
    active=previous and previous["expires"]>now
    if resend and (not previous or previous["id"]!=body.challenge_id or previous["stage"]!="otp"):
        raise HTTPException(400,"Verification expired. Start again to request a new code.")
    if active:
        if previous["stage"]=="processing":raise HTTPException(409,"Verification is being completed.")
        if previous["stage"]=="otp" and previous["attempts"]>=OTP_ATTEMPTS:
            raise HTTPException(429,"Too many incorrect codes. Wait for the current code to expire.")
        if now<previous.get("resend_at",0):
            raise HTTPException(429,"Wait before requesting another code.")
    if resend:
        state={**previous}
    elif purpose=="register":
        name=body.name.strip()
        if not name or any(ord(c)<32 for c in name):raise HTTPException(400,"Enter your name.")
        validate_password(body)
        if find_account(s,email):raise HTTPException(409,"This email is already registered. Sign in or reset your password.")
        salt=secrets.token_hex(16)
        state={"name":name,"salt":salt,"password":password_hash(body.password,salt),"eligible":True}
    else:
        account=find_account(s,email)
        eligible=bool(account and (mode(s)=="local" or
            (account["enabled"] and account["verified"] and (account["email"] or "").casefold()==email)))
        state={"eligible":eligible,"uid":account["uid"] if eligible else ""}
    code=f"{secrets.randbelow(1_000_000):06d}"
    challenge_id=secrets.token_urlsafe(32)
    state.update(id=challenge_id,stage="otp",otp=otp_hash(s,challenge_id,code),
        attempts=previous.get("attempts",0) if active and previous["stage"]=="otp" else 0,
        expires=now+OTP_LIFETIME,resend_at=now+RESEND_COOLDOWN)
    state=write_challenge(s,key,state,previous)
    if state["eligible"]:
        try:send_otp_email(s,email,code)
        except Exception:
            delete_challenge(s,key,state)
            raise
    return {"otp_required":True,"challenge_id":challenge_id,"resend_after":RESEND_COOLDOWN}


def check_otp(s,email,purpose,body):
    key=challenge_key(email,purpose)
    state=read_challenge(s,key)
    if not state or state["id"]!=body.challenge_id or state["expires"]<=int(time.time()) or state["stage"]!="otp":
        raise HTTPException(400,"Verification expired. Request a new code.")
    if state["attempts"]>=OTP_ATTEMPTS:
        raise HTTPException(429,"Too many incorrect codes. Wait for the current code to expire.")
    valid=(state["eligible"] and re.fullmatch(r"\d{6}",body.code)
           and hmac.compare_digest(otp_hash(s,state["id"],body.code),state["otp"]))
    if not valid:
        write_challenge(s,key,{**state,"attempts":state["attempts"]+1},state)
        raise HTTPException(400,"Incorrect verification code.")
    return key,state


def finish_registration(s,email,body):
    key,state=check_otp(s,email,"register",body)
    if not password_matches(body.password,state["salt"],state["password"]):
        raise HTTPException(400,"Registration changed. Start again.")
    if mode(s)=="local":
        with db(s) as con:
            con.execute("BEGIN IMMEDIATE")
            consumed=con.execute("DELETE FROM account_challenges WHERE id=? AND version=?",(key,state["version"])).rowcount
            if consumed!=1:raise HTTPException(409,"Verification already used.")
            uid=uuid.uuid4().hex
            try:
                con.execute("INSERT INTO users(email,uid,salt,password,name) VALUES(?,?,?,?,?)",
                             (email,uid,state["salt"],state["password"],state["name"]))
            except sqlite3.IntegrityError as exc:
                raise HTTPException(409,"This email is already registered.") from exc
            return local_token(con,uid,email)
    # Registration creates a Cognito identity only after proof of mailbox ownership.
    delete_challenge(s,key,state)
    c=aws(s,"cognito-idp")
    user=c.admin_create_user(UserPoolId=s.aws_cognito_user_pool_id,Username=email,
        TemporaryPassword=body.password,MessageAction="SUPPRESS",
        UserAttributes=[{"Name":"email","Value":email},{"Name":"email_verified","Value":"true"},
                        {"Name":"name","Value":state["name"]}])
    c.admin_set_user_password(UserPoolId=s.aws_cognito_user_pool_id,
        Username=user["User"]["Username"],Password=body.password,Permanent=True)
    return login(s,email,body.password)


def verify_reset(s,email,body):
    key,state=check_otp(s,email,"reset",body)
    token=secrets.token_urlsafe(32)
    updated={**state,"stage":"reset","otp":"","reset_hash":hash_token(token),
             "expires":int(time.time())+RESET_LIFETIME}
    write_challenge(s,key,updated,state)
    return {"reset_verified":True,"reset_token":token}


def finish_reset(s,email,body):
    validate_password(body)
    key=challenge_key(email,"reset")
    state=read_challenge(s,key)
    if (not state or state["stage"]!="reset" or state["expires"]<=int(time.time()) or not body.reset_token
            or not hmac.compare_digest(hash_token(body.reset_token),state.get("reset_hash",""))):
        raise HTTPException(400,"Password reset expired. Request a new code.")
    account=find_account(s,email)
    if (not account or account["uid"]!=state["uid"] or
            (mode(s)=="cognito" and (not account["enabled"] or not account["verified"] or (account["email"] or "").casefold()!=email))):
        raise HTTPException(400,"Password reset expired. Request a new code.")
    if mode(s)=="local":
        salt=secrets.token_hex(16)
        hashed=password_hash(body.password,salt)
        with db(s) as con:
            con.execute("BEGIN IMMEDIATE")
            consumed=con.execute("DELETE FROM account_challenges WHERE id=? AND version=?",(key,state["version"])).rowcount
            if consumed!=1:raise HTTPException(409,"Password reset already used.")
            con.execute("UPDATE users SET salt=?,password=? WHERE uid=?",(salt,hashed,account["uid"]))
            con.execute("DELETE FROM tokens WHERE uid=?",(account["uid"],))
    else:
        # Claim the grant before remote operations. Only this verified user can reset.
        processing=write_challenge(s,key,{**state,"stage":"processing"},state)
        c=aws(s,"cognito-idp")
        args={"UserPoolId":s.aws_cognito_user_pool_id,"Username":account["uid"]}
        try:
            c.admin_user_global_sign_out(**args)
            c.admin_set_user_password(**args,Password=body.password,Permanent=True)
            c.admin_user_global_sign_out(**args)
        except Exception:
            write_challenge(s,key,state,processing)
            raise
        delete_challenge(s,key,processing)
    return {"password_reset":True}


def auth(s,action,body):
    email=email_value(body.email)
    with account_lock(email):
        try:
            if action=="login":return login(s,email,body.password)
            if action=="register":return issue_challenge(s,email,"register",body)
            if action=="forgot_password":return issue_challenge(s,email,"reset",body)
            if action=="resend_otp":
                if body.purpose not in {"register","reset"}:raise HTTPException(400,"Invalid verification request.")
                return issue_challenge(s,email,body.purpose,body,resend=True)
            if action=="verify_otp":return finish_registration(s,email,body)
            if action=="verify_reset":return verify_reset(s,email,body)
            if action=="reset_password":return finish_reset(s,email,body)
            raise HTTPException(404,"Not found.")
        except HTTPException:raise
        except Exception as exc:
            if cloud_error(exc) in {"NotAuthorizedException","UserNotFoundException","UserNotConfirmedException","PasswordResetRequiredException"}:
                raise HTTPException(401,"Email or password is incorrect. Use Forgot password if needed.") from exc
            if cloud_error(exc) in {"UsernameExistsException","AliasExistsException"}:
                raise HTTPException(409,"This email is already registered.") from exc
            if cloud_error(exc)=="InvalidPasswordException":
                raise HTTPException(400,"Choose a stronger password that meets the account password policy.") from exc
            if cloud_error(exc) in {"LimitExceededException","TooManyRequestsException"}:
                raise HTTPException(429,"Please wait before trying again.") from exc
            raise HTTPException(503,"Account service is temporarily unavailable. Please try again.") from exc


def authenticate(s, token):
    if not token or len(token) > 8192:
        return None
    if mode(s) == "cognito":
        try:
            # Cognito validates access token; derive identity from the verified sub, never client input.
            result = aws(s, "cognito-idp").get_user(AccessToken=token)
            attrs = {a["Name"]: a["Value"] for a in result["UserAttributes"]}
            # Validate the token's issuer/client claims after Cognito verifies the signature and expiry.
            claims = json.loads(base64.urlsafe_b64decode(token.split(".")[1] + "==="))
            issuer = f"https://cognito-idp.{s.aws_region}.amazonaws.com/{s.aws_cognito_user_pool_id}"
            if claims.get("iss") != issuer or claims.get("client_id") != s.aws_cognito_app_client_id or claims.get("token_use") != "access" or claims.get("sub") != attrs.get("sub"):
                return None
            marker = aws(s, "dynamodb").get_item(
                TableName=s.aws_dynamodb_table, Key=verified_session_key(token), ConsistentRead=True,
            ).get("Item")
            if not marker or int(marker["expires"]["N"]) <= int(time.time()):
                return None
            return "cognito:" + attrs["sub"]
        except Exception as exc:
            code=getattr(exc,"response",{}).get("Error",{}).get("Code")
            if code in {"NotAuthorizedException","UserNotFoundException","InvalidParameterException"} or isinstance(exc,(ValueError,KeyError,TypeError)):
                return None
            raise HTTPException(503,"Account service is temporarily unavailable.") from exc
    with db(s) as con:
        hit = con.execute("SELECT uid FROM tokens WHERE token=? AND expires>? AND verified=1 AND password_auth=1",
                          (hash_token(token), int(time.time()))).fetchone()
    return "local:" + hit[0] if hit else None


def uid(request):
    user = getattr(request.state, "authenticated_user_id", None)
    if not user:
        raise HTTPException(401, "Sign in to access your private designs.")
    return user


@router.get("/config")
def config(request: Request):
    s = request.app.state.settings
    return {"auth":mode(s),"weather":False,"email_ready":email_ready(s)}


@router.post("/auth/{action}")
def auth_route(request: Request, action: str, body: Credentials):
    if action not in ("login","register","verify_otp","resend_otp","forgot_password","verify_reset","reset_password"):
        raise HTTPException(404)
    # Per-process throttle; production gateway/WAF should also rate-limit public account endpoints.
    with AUTH_THROTTLE_LOCK:
        attempts = getattr(request.app.state, "studio_auth_attempts", {})
        request.app.state.studio_auth_attempts = attempts
        host=request.client.host if request.client else "unknown"
        email=email_value(body.email)
        now=time.monotonic()
        for key in list(attempts):
            attempts[key]=[t for t in attempts[key] if t>now-60]
            if not attempts[key]:del attempts[key]
        keys=[(("host",host),120),(("account",host,email),15)]
        if action in {"register","forgot_password","resend_otp"}:
            keys.append((("delivery",email),6))
        if any(len(attempts.get(key,[]))>=maximum for key,maximum in keys):
            raise HTTPException(429,"Wait a minute before retrying.")
        for key,_ in keys:attempts.setdefault(key,[]).append(now)
    return auth(request.app.state.settings,action,body)


@router.post("/logout")
def logout(request: Request):
    uid(request)
    s = request.app.state.settings
    token = request.headers["authorization"].split(" ", 1)[1]
    if mode(s) == "local":
        with db(s) as con:
            con.execute("DELETE FROM tokens WHERE token=?", (hash_token(token),))
    else:
        try:
            aws(s, "dynamodb").delete_item(TableName=s.aws_dynamodb_table, Key=verified_session_key(token))
            aws(s, "cognito-idp").global_sign_out(AccessToken=token)
        except Exception as exc:
            raise HTTPException(502, "Unable to revoke AWS session.") from exc
    return {"ok": True}


def partition(user):
    return "STUDIO#" + hashlib.sha256(user.encode()).hexdigest()


def key_for(user, design):
    return {"pk": {"S": partition(user)}, "sk": {"S": design}}


def object_key(user, design):
    return f"roomiq-studio/{partition(user)}/{design}.json"


def validate_id(design):
    try:
        if uuid.UUID(design).hex != design:
            raise ValueError()
    except ValueError:
        raise HTTPException(400, "Invalid design ID.")


def load(s, user, design):
    validate_id(design)
    if mode(s) == "local":
        with db(s) as con:
            row = con.execute("SELECT snapshot FROM designs WHERE uid=? AND id=?", (user, design)).fetchone()
        return json.loads(row[0]) if row else None
    try:
        item = aws(s, "dynamodb").get_item(TableName=s.aws_dynamodb_table, Key=key_for(user, design),
                                             ConsistentRead=True).get("Item")
        if not item:
            return None
        key=item.get("object_key",{}).get("S",object_key(user,design))
        stream = aws(s,"s3").get_object(Bucket=s.aws_s3_bucket,Key=key)["Body"]
        try:
            raw = stream.read()
        finally:
            stream.close()
        return json.loads(raw)
    except Exception as exc:
        raise HTTPException(502, "Private design storage unavailable.") from exc


def list_designs(s, user):
    if mode(s) == "local":
        with db(s) as con:
            rows = con.execute("SELECT id,updated,json_extract(snapshot,'$.title') FROM designs WHERE uid=? ORDER BY updated DESC",
                               (user,)).fetchall()
        return [{"id": r[0], "updated": r[1], "title": r[2] or "Room design"} for r in rows]
    try:
        client = aws(s, "dynamodb")
        args = {"TableName": s.aws_dynamodb_table, "KeyConditionExpression": "pk = :p",
                "ExpressionAttributeValues": {":p": {"S": partition(user)}}, "ConsistentRead": True}
        items = []
        while True:
            result = client.query(**args)
            items.extend(result.get("Items", []))
            if not result.get("LastEvaluatedKey"):
                break
            args["ExclusiveStartKey"] = result["LastEvaluatedKey"]
        return sorted([{"id":i["sk"]["S"],"title":i["title"]["S"],"updated":int(i["updated"]["N"])}
                       for i in items],key=lambda x:x["updated"],reverse=True)
    except Exception as exc:
        raise HTTPException(502, "Private design storage unavailable.") from exc


def save(s, user, design, snap):
    raw = json.dumps(snap, ensure_ascii=False, separators=(",", ":")).encode()
    t = int(time.time())
    if mode(s) == "local":
        with db(s) as con:
            con.execute("INSERT OR REPLACE INTO designs VALUES(?,?,?,?)",(user,design,t,raw))
        return
    dynamo=aws(s,"dynamodb")
    storage=aws(s,"s3")
    key=key_for(user,design)
    base=object_key(user,design)
    new_key=base.removesuffix(".json")+"/"+uuid.uuid4().hex+".json"
    try:
        old=dynamo.get_item(TableName=s.aws_dynamodb_table,Key=key,ConsistentRead=True).get("Item")
        previous_revision=int(old.get("revision",{}).get("N","0")) if old else 0
        revision=int(snap.get("storage_revision",previous_revision+1))
        if revision!=previous_revision+1:
            raise HTTPException(409,"This design changed in another session. Open it again.")
        item={**key,"updated":{"N":str(t)},"title":{"S":snap["title"]},
              "revision":{"N":str(revision)},"object_key":{"S":new_key}}
        if old is None:
            condition={"ConditionExpression":"attribute_not_exists(pk)"}
        elif "revision" in old:
            condition={"ConditionExpression":"#rev = :expected","ExpressionAttributeNames":{"#rev":"revision"},
                       "ExpressionAttributeValues":{":expected":{"N":str(previous_revision)}}}
        else:
            condition={"ConditionExpression":"attribute_exists(pk) AND attribute_not_exists(#rev)","ExpressionAttributeNames":{"#rev":"revision"}}
        storage.put_object(Bucket=s.aws_s3_bucket,Key=new_key,Body=raw,
                           ContentType="application/json",ServerSideEncryption="AES256")
        try:
            dynamo.put_item(TableName=s.aws_dynamodb_table,Item=item,**condition)
        except Exception as exc:
            # A timeout can occur after a successful write. Inspect the committed pointer first.
            current=dynamo.get_item(TableName=s.aws_dynamodb_table,Key=key,ConsistentRead=True).get("Item")
            if not current or current.get("object_key",{}).get("S")!=new_key:
                storage.delete_object(Bucket=s.aws_s3_bucket,Key=new_key)
                if getattr(exc,"response",{}).get("Error",{}).get("Code")=="ConditionalCheckFailedException":
                    raise HTTPException(409,"This design changed in another session.") from exc
                raise
        if old:
            previous_key=old.get("object_key",{}).get("S",base)
            try:storage.delete_object(Bucket=s.aws_s3_bucket,Key=previous_key)
            except Exception:pass  # Deletion sweeps all design objects, including abandoned snapshots.
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(502,"Could not save privately. Keep the current room open and retry.") from exc


@router.get("/designs")
def designs(request: Request):
    return list_designs(request.app.state.settings,uid(request))


@router.get("/designs/{design}")
def read_design(request: Request,design:str):
    data=load(request.app.state.settings,uid(request),design)
    if not data:raise HTTPException(404,"Design not found.")
    if request.app.state.settings.roomiq_env in {"production","staging"}:
        remember_scene(request,RoomScene.model_validate(data["current"]["scene"]))
    return data


@router.delete("/designs/{design}")
async def delete_design(request:Request,design:str):
    s=request.app.state.settings; user=uid(request);validate_id(design)
    async with design_lock(user,design):
        if mode(s)=="local":
            def remove():
                with db(s) as con:con.execute("DELETE FROM designs WHERE uid=? AND id=?",(user,design))
            await run_in_threadpool(remove)
        else:
            def remove():
                storage=aws(s,"s3")
                base=object_key(user,design)
                storage.delete_object(Bucket=s.aws_s3_bucket,Key=base)
                args={"Bucket":s.aws_s3_bucket,"Prefix":base.removesuffix(".json")+"/"}
                while True:
                    page=storage.list_objects_v2(**args)
                    for item in page.get("Contents",[]):storage.delete_object(Bucket=s.aws_s3_bucket,Key=item["Key"])
                    if not page.get("IsTruncated"):break
                    args["ContinuationToken"]=page["NextContinuationToken"]
                aws(s,"dynamodb").delete_item(TableName=s.aws_dynamodb_table,Key=key_for(user,design))
            try:await run_in_threadpool(remove)
            except Exception as exc:raise HTTPException(502,"Design deletion failed; retry.") from exc
    return {"ok":True}


@router.post("/designs/{design}")
async def save_design(request:Request,design:str,session_id:str=Form(...),revision:int=Form(...),
                      title:str=Form("Room design"),preferences:str=Form("{}"),save_as_copy:bool=Form(False),
                      example_id:str|None=Form(None),scene_file:UploadFile|None=File(None),file:UploadFile|None=File(None)):
    user=uid(request);s=request.app.state.settings;validate_id(design)
    st=getattr(request.app.state,"design_agent_sessions",{}).get(session_id)
    if not st or st.owner!=user:raise HTTPException(404,"Conversation unavailable.")
    try:
        scene,photo=await source(example_id,scene_file,file,request)
        pref=json.loads(preferences)
        if not isinstance(pref,dict) or len(preferences)>4000:raise ValueError("Invalid preferences.")
    except (ValueError,OSError,TypeError) as exc:raise HTTPException(400,"Invalid saved room source.") from exc
    async with st.lock:
        if st.revision!=revision or st.room_key!=digest([scene.image_sha256,scene.model_dump(mode="json")]):
            raise HTTPException(409,"Room or conversation changed; retry saving.")
        async with design_lock(user,design):
            old=await run_in_threadpool(load,s,user,design)
            if save_as_copy and old is not None:raise HTTPException(409,"Choose a new design identifier.")
            if not save_as_copy and st.design_id and st.design_id!=design:
                raise HTTPException(409,"This conversation belongs to another saved design.")
            if not save_as_copy and (old is None and st.saved_revision or old is not None and (
                not st.design_id or int(old.get("storage_revision",0))!=st.saved_revision
            )):
                raise HTTPException(409,"This design changed in another session. Open it again before saving.")
            current={"image":base64.b64encode(photo).decode(),"scene":scene.model_dump(mode="json")}
            snap=old or {"id":design,"original":current["image"],"versions":[]}
            # The session owns the full current branch; earlier versions retain their own history.
            history=list(st.messages)
            snap.update({"title":title.strip()[:80] or "Room design","current":current,
                         "messages":history,"memory":st.memory,"preferences":pref})
            if st.result and st.stage=="done":
                result=st.result
                image=result["output_base64"]
                fingerprint=hashlib.sha256(image.encode()).hexdigest()
                if not any(v["id"]==fingerprint for v in snap["versions"]):
                    snap["versions"].append({"id":fingerprint,"image":image,"mime":result["output_mime"],
                                             "products":[{**p,"image_url":next((x.get("image_url") for x in st.products.get(p.get("target_id"),[]) if x["asin"]==p["asin"]),None)} for p in result.get("products",[])],"messages":history})
            # Preserve currently chosen listings even before rendering.
            snap["latest_render"]=fingerprint if st.result and st.stage=="done" else None
            snap["selected"]=[p for target,asin in st.chosen.items() for p in st.products.get(target,[]) if p["asin"]==asin]
            snap["storage_revision"]=1 if save_as_copy else st.saved_revision+1
            await run_in_threadpool(save,s,user,design,snap)
            st.design_id=design;st.saved_revision=snap["storage_revision"]
            return {"id":design,"versions":len(snap["versions"])}


@router.post("/designs/{design}/resume")
async def resume(request:Request,design:str,version:str=Form("current"),scene_file:UploadFile=File(...),file:UploadFile=File(...)):
    user=uid(request)
    snap=await run_in_threadpool(load,request.app.state.settings,user,design)
    if not snap:raise HTTPException(404,"Design not found.")
    v=next((v for v in snap["versions"] if v["id"]==version),None)
    if version!="current" and not v:raise HTTPException(404,"Preview not found.")
    try:
        scene,photo=await source(None,scene_file,file,request)
        expected=base64.b64decode(v["image"] if v else snap["current"]["image"],validate=True)
        if not hmac.compare_digest(hashlib.sha256(photo).digest(),hashlib.sha256(expected).digest()):
            raise ValueError("Resume from the exact saved photograph.")
        entries,_=await run_in_threadpool(evidence,scene)
        st=session(request.app,user,scene,"",0)
        st.design_id=design;st.saved_revision=int(snap.get("storage_revision",0))
        st.messages=list(v.get("messages",[]) if v else snap.get("messages",[]))
        st.memory=(snap.get("memory","")+" Previous design approvals are expired. Re-identify objects and reconfirm all changes.")[-700:]
        st.tell("assistant","Your saved room is ready. What would you like to change next?")
        from app.api.design_agent_routes import payload
        return await run_in_threadpool(payload,st,scene,entries)
    except (ValueError,TypeError,OSError) as exc:raise HTTPException(409,str(exc)[:200]) from exc


@router.get("/weather")
async def weather(request:Request,city:str):
    user=uid(request)
    s=request.app.state.settings
    city=city.strip()
    if not s.roomiq_weather_enabled:raise HTTPException(503,"Weather lookup is disabled.")
    if not 2<=len(city)<=100:raise HTTPException(400,"Enter a city name.")
    key=digest([city.casefold(),int(time.time())//1800])
    cached=request.app.state.cache.get("studio_weather",key)
    if cached:return cached
    try:
        # Only city names leave RoomIQ, never a precise address or room image.
        async with STORAGE_LOCK:
            cached=request.app.state.cache.get("studio_weather",key)
            if cached:return cached
            async with httpx.AsyncClient(timeout=8,follow_redirects=False) as c:
                r=await c.get("https://geocoding-api.open-meteo.com/v1/search",params={"name":city,"count":1,"language":"en","format":"json"})
                r.raise_for_status();place=r.json().get("results",[])
                if not place:raise HTTPException(404,"City not found. Try its English spelling and country.")
                p=place[0]
                r=await c.get("https://api.open-meteo.com/v1/forecast",params={"latitude":p["latitude"],"longitude":p["longitude"],
                    "current":"temperature_2m,apparent_temperature","daily":"temperature_2m_min,temperature_2m_max","forecast_days":1,"timezone":"auto"})
                r.raise_for_status();d=r.json()
            temp=float(d["current"]["temperature_2m"])
            if not math.isfinite(temp):raise ValueError()
            data={"city":", ".join(str(p[k]) for k in ("name","admin1","country") if p.get(k)),
                  "temperature":temp,"feels_like":d["current"]["apparent_temperature"],
                  "low":d["daily"]["temperature_2m_min"][0],"high":d["daily"]["temperature_2m_max"][0],
                  "time":d["current"]["time"],"source":"Open-Meteo"}
            request.app.state.cache.set("studio_weather",key,data);return data
    except HTTPException:raise
    except Exception as exc:raise HTTPException(502,"Weather is temporarily unavailable. Enter your comfort preferences instead.") from exc
