"""Private account + winter preference + history tests. No live AWS or AI calls."""
import base64
import json
import uuid
import time
from pathlib import Path
from unittest.mock import AsyncMock
from app.api import design_agent_routes as design
from app.api import studio_routes as studio
from app.voice.design_agent import Decision

ROOT=Path(__file__).resolve().parents[2]
PREFIX="/api/v1/studio"

TEST_PASSWORD="RoomIQ-test-123"

def registration_body(email):
    return {"email":email,"name":"RoomIQ Tester","password":TEST_PASSWORD,"confirm_password":TEST_PASSWORD}


def register(client,email,monkeypatch):
    sent={}
    monkeypatch.setattr(studio,"send_otp_email",lambda s,recipient,code:sent.update({recipient:code}))
    r=client.post(PREFIX+"/auth/register",json=registration_body(email))
    assert r.status_code==200,r.text
    assert r.json()["otp_required"] and "token" not in r.json() and "code" not in r.json()
    r=client.post(PREFIX+"/auth/verify_otp",json={"email":email,"password":TEST_PASSWORD,"code":sent[email],"challenge_id":r.json()["challenge_id"]})
    assert r.status_code==200,r.text
    return {"Authorization":"Bearer "+r.json()["token"]}

def test_private_winter_design_lifecycle(client,monkeypatch):
    a=register(client,"a@example.test",monkeypatch); b=register(client,"b@example.test",monkeypatch)
    assert client.get(PREFIX+"/designs").status_code==401
    assert not client.get(PREFIX+"/designs",headers=b).json()
    async def decide(s,c,l,scene,inv,context,*args):
        assert context["optional_preferences"]["mode"]=="winter"
        return Decision(action="discuss",reply="Try warmer bedding."),0
    monkeypatch.setattr(design,"decide",AsyncMock(side_effect=decide))
    prefs={"mode":"winter","theme":"Cozy Winter","budget":5000}
    r=client.post("/api/v1/voice/designer/chat",headers=a,data={"example_id":"bed_room","event":"message",
        "text":"Suggest winter ideas.","consent":"true","studio_preferences":json.dumps(prefs)})
    assert r.status_code==200,r.text
    state=r.json();sid=state["session_id"]; did=uuid.uuid4().hex
    st=client.app.state.design_agent_sessions[sid]
    photo=(ROOT/"room_test_images/bed_room.jpeg").read_bytes()
    product={"asin":"B000000001","title":"Example blanket","price_inr":500,"url":"https://www.amazon.in/dp/B000000001"}
    st.stage="done";st.result={"output_base64":base64.b64encode(photo).decode(),"output_mime":"image/jpeg","products":[product]}
    form={"example_id":"bed_room","session_id":sid,"revision":state["revision"],"preferences":json.dumps(prefs)}
    assert client.post(PREFIX+"/designs/"+did,headers=b,data=form).status_code==404
    r=client.post(PREFIX+"/designs/"+did,headers=a,data=form)
    assert r.status_code==200,r.text
    assert r.json()["versions"]==1
    assert client.post(PREFIX+"/designs/"+did,headers=a,data=form).json()["versions"]==1
    assert client.get(PREFIX+"/designs/"+did,headers=b).status_code==404
    r=client.get(PREFIX+"/designs/"+did,headers=a)
    saved=r.json()
    assert saved["original"] and saved["versions"][0]["products"]==[{**product,"image_url":None}]
    assert saved["messages"][-1]["text"]=="Try warmer bedding."
    assert saved["preferences"]==prefs
    assert saved["latest_render"]==saved["versions"][0]["id"]
    assert client.get(PREFIX+"/designs",headers=a).json()[0]["id"]==did
    files={"file":("room.jpg",photo,"image/jpeg"),"scene_file":("scene.json",json.dumps(saved["current"]["scene"]),"application/json")}
    r=client.post(PREFIX+"/designs/"+did+"/resume",headers=a,data={"version":"current"},files=files)
    assert r.status_code==200,r.text
    assert r.json()["session_id"]!=sid and r.json()["stage"]=="discuss" and not r.json()["chosen"]
    assert r.json()["messages"][0]["text"]=="Suggest winter ideas."
    assert client.delete(PREFIX+"/designs/"+did,headers=b).status_code==200
    assert client.get(PREFIX+"/designs/"+did,headers=a).status_code==200
    assert client.delete(PREFIX+"/designs/"+did,headers=a).status_code==200
    assert client.get(PREFIX+"/designs/"+did,headers=a).status_code==404
    assert client.post(PREFIX+"/logout",headers=a).status_code==200
    assert client.get(PREFIX+"/designs",headers=a).status_code==401

def test_weather_cached_and_no_location_data(client,monkeypatch):
    a=register(client,"weather@example.test",monkeypatch)
    calls=[]
    class Response:
        def __init__(self,data):self.data=data
        def raise_for_status(self):pass
        def json(self):return self.data
    class Fake:
        def __init__(self,**kw):pass
        async def __aenter__(self):return self
        async def __aexit__(self,*args):pass
        async def get(self,url,params):
            calls.append((url,params))
            if "geocoding" in url:
                return Response({"results":[{"name":"Chennai","country":"India","latitude":13,"longitude":80}]})
            return Response({"current":{"temperature_2m":21,"apparent_temperature":20,"time":"2026-12-20T09:00"},
                "daily":{"temperature_2m_min":[18],"temperature_2m_max":[25]}})
    monkeypatch.setattr(studio.httpx,"AsyncClient",Fake)
    r=client.get(PREFIX+"/weather",headers=a,params={"city":"Chennai"})
    assert r.status_code==200,r.text
    assert r.json()["city"]=="Chennai, India" and r.json()["temperature"]==21
    assert client.get(PREFIX+"/weather",headers=a,params={"city":"Chennai"}).json()==r.json()
    assert len(calls)==2

def test_production_requires_verified_cloud(test_settings):
    from app.main import create_app
    from fastapi.testclient import TestClient
    s=test_settings.model_copy(update={"roomiq_env":"production"})
    with TestClient(create_app(s)) as c:
        assert c.get("/api/v1/studio/config").status_code==503
        assert c.get("/api/v1/editor/examples").status_code==401


def test_aws_adapter_owner_scoped_and_encrypted(test_settings,monkeypatch):
    import io
    from types import SimpleNamespace
    settings=test_settings.model_copy(update={"roomiq_studio_auth":"cognito","roomiq_studio_aws_verified":True,
        "aws_cognito_app_client_id":"client","aws_cognito_user_pool_id":"pool","aws_region":"ap-southeast-2",
        "aws_s3_bucket":"private-bucket","aws_dynamodb_table":"private-table"})
    records={}; blobs={}
    class Dynamo:
        def put_item(self,TableName,Item,**kwargs):
            records[Item["pk"]["S"],Item["sk"]["S"]]=Item
        def get_item(self,TableName,Key,**kw):
            return {"Item":records.get((Key["pk"]["S"],Key["sk"]["S"]))}
        def query(self,TableName,ExpressionAttributeValues,**kw):
            return {"Items":[i for (p,_),i in records.items() if p==ExpressionAttributeValues[":p"]["S"]]}
    class S3:
        def put_object(self,Bucket,Key,Body,ServerSideEncryption,**kw):
            assert ServerSideEncryption=="AES256";blobs[Key]=Body
        def get_object(self,Bucket,Key):
            return {"Body":io.BytesIO(blobs[Key])}
    def cloud(s,service):return {"dynamodb":Dynamo(),"s3":S3()}[service]
    monkeypatch.setattr(studio,"aws",cloud)
    did=uuid.uuid4().hex
    snap={"title":"Private winter room","messages":[{"role":"user","text":"Make it cozy"}]}
    studio.save(settings,"cognito:alice",did,snap)
    assert studio.load(settings,"cognito:alice",did)==snap
    assert studio.load(settings,"cognito:bob",did) is None
    assert studio.list_designs(settings,"cognito:bob")==[]
    assert studio.list_designs(settings,"cognito:alice")[0]["id"]==did
    # Cognito service response is the validated user's sub; mismatched app client is rejected.
    def token(claims):
        return "e30."+base64.urlsafe_b64encode(json.dumps(claims).encode()).decode().rstrip("=")+".signature"
    claims={"iss":"https://cognito-idp.ap-southeast-2.amazonaws.com/pool","client_id":"client","token_use":"access","sub":"alice"}
    def auth_cloud(s,service):
        if service=="cognito-idp":
            return SimpleNamespace(get_user=lambda AccessToken:{"UserAttributes":[{"Name":"sub","Value":"alice"}]})
        return cloud(s,service)
    monkeypatch.setattr(studio,"aws",auth_cloud)
    assert studio.authenticate(settings,token(claims)) is None
    Dynamo().put_item(settings.aws_dynamodb_table,{**studio.verified_session_key(token(claims)),"expires":{"N":str(int(time.time())+3600)}})
    assert studio.authenticate(settings,token(claims))=="cognito:alice"
    assert studio.authenticate(settings,token({**claims,"client_id":"other"})) is None


def test_password_login_and_existing_account_preserved(client,monkeypatch):
    email="legacy@example.test"
    settings=client.app.state.settings
    salt="01"*16
    with studio.db(settings) as con:
        con.execute("INSERT INTO users(email,uid,salt,password,name) VALUES(?,?,?,?,?)",
                    (email,"existing-id",salt,studio.password_hash(TEST_PASSWORD,salt),"Existing User"))
    studio.save(settings,"local:existing-id",uuid.uuid4().hex,{"title":"Existing room"})
    def unexpected_email(*args):raise AssertionError("Normal login must not send email")
    monkeypatch.setattr(studio,"send_otp_email",unexpected_email)
    assert client.post(PREFIX+"/auth/login",json={"email":email,"password":"incorrect"}).status_code==401
    r=client.post(PREFIX+"/auth/login",json={"email":email,"password":TEST_PASSWORD})
    assert r.status_code==200 and "token" in r.json() and "otp_required" not in r.json()
    assert studio.authenticate(settings,r.json()["token"])=="local:existing-id"
    assert client.get(PREFIX+"/designs",headers={"Authorization":"Bearer "+r.json()["token"]}).json()[0]["title"]=="Existing room"


def test_registration_waits_for_otp_and_resends(client,monkeypatch):
    email="new@example.test";sent=[]
    settings=client.app.state.settings
    monkeypatch.setattr(studio,"send_otp_email",lambda s,recipient,code:sent.append(code))
    invalid={**registration_body(email),"confirm_password":"different"}
    assert client.post(PREFIX+"/auth/register",json=invalid).status_code==400
    first=client.post(PREFIX+"/auth/register",json=registration_body(email))
    assert first.status_code==200 and studio.find_account(settings,email) is None
    old=first.json()
    assert "code" not in old
    resend={"email":email,"challenge_id":old["challenge_id"],"purpose":"register"}
    assert client.post(PREFIX+"/auth/resend_otp",json=resend).status_code==429
    key=studio.challenge_key(email,"register")
    state=studio.read_challenge(settings,key)
    studio.write_challenge(settings,key,{**state,"resend_at":0},state)
    second=client.post(PREFIX+"/auth/resend_otp",json=resend)
    assert second.status_code==200 and len(sent)==2
    current=second.json()
    body={"email":email,"password":TEST_PASSWORD,"challenge_id":current["challenge_id"]}
    wrong="000000" if sent[-1]!="000000" else "111111"
    assert client.post(PREFIX+"/auth/verify_otp",json={**body,"code":wrong}).status_code==400
    assert client.post(PREFIX+"/auth/verify_otp",json={**body,"challenge_id":old["challenge_id"],"code":sent[0]}).status_code==400
    verified=client.post(PREFIX+"/auth/verify_otp",json={**body,"code":sent[-1]})
    assert verified.status_code==200 and verified.json()["token"]
    assert studio.find_account(settings,email)["name"]=="RoomIQ Tester"
    assert client.post(PREFIX+"/auth/verify_otp",json={**body,"code":sent[-1]}).status_code==400


def test_expired_and_attempt_limited_otp(client,monkeypatch):
    email="expire@example.test";sent=[]
    settings=client.app.state.settings
    monkeypatch.setattr(studio,"send_otp_email",lambda s,recipient,code:sent.append(code))
    first=client.post(PREFIX+"/auth/register",json=registration_body(email)).json()
    key=studio.challenge_key(email,"register")
    state=studio.read_challenge(settings,key)
    studio.write_challenge(settings,key,{**state,"expires":int(time.time())-1},state)
    assert client.post(PREFIX+"/auth/verify_otp",json={"email":email,"password":TEST_PASSWORD,"challenge_id":first["challenge_id"],"code":sent[0]}).status_code==400
    fresh=client.post(PREFIX+"/auth/resend_otp",json={"email":email,"challenge_id":first["challenge_id"],"purpose":"register"}).json()
    body={"email":email,"password":TEST_PASSWORD,"challenge_id":fresh["challenge_id"]}
    wrong="000000" if sent[-1]!="000000" else "111111"
    for _ in range(5):
        assert client.post(PREFIX+"/auth/verify_otp",json={**body,"code":wrong}).status_code==400
    assert client.post(PREFIX+"/auth/verify_otp",json={**body,"code":sent[-1]}).status_code==429
    assert studio.find_account(settings,email) is None


def test_password_reset_revokes_sessions_and_keeps_designs(client,monkeypatch):
    email="reset@example.test"
    first=register(client,email,monkeypatch)
    second=client.post(PREFIX+"/auth/login",json={"email":email,"password":TEST_PASSWORD}).json()["token"]
    settings=client.app.state.settings
    owner=studio.authenticate(settings,second)
    studio.save(settings,owner,uuid.uuid4().hex,{"title":"Saved design"})
    sent=[]
    monkeypatch.setattr(studio,"send_otp_email",lambda s,recipient,code:sent.append(code))
    reset=client.post(PREFIX+"/auth/forgot_password",json={"email":email}).json()
    assert reset["otp_required"] and len(sent)==1
    verified=client.post(PREFIX+"/auth/verify_reset",json={"email":email,"challenge_id":reset["challenge_id"],"code":sent[0]})
    assert verified.status_code==200 and verified.json()["reset_verified"]
    new="New-room-password-1"
    body={"email":email,"reset_token":verified.json()["reset_token"],"password":new,"confirm_password":new}
    assert client.post(PREFIX+"/auth/reset_password",json={**body,"confirm_password":"different"}).status_code==400
    assert client.post(PREFIX+"/auth/reset_password",json=body).json()["password_reset"]
    assert client.get(PREFIX+"/designs",headers=first).status_code==401
    assert client.get(PREFIX+"/designs",headers={"Authorization":"Bearer "+second}).status_code==401
    assert client.post(PREFIX+"/auth/login",json={"email":email,"password":TEST_PASSWORD}).status_code==401
    token=client.post(PREFIX+"/auth/login",json={"email":email,"password":new}).json()["token"]
    assert client.get(PREFIX+"/designs",headers={"Authorization":"Bearer "+token}).json()[0]["title"]=="Saved design"
    assert client.post(PREFIX+"/auth/reset_password",json=body).status_code==400


def test_saved_design_list_is_not_capped(test_settings):
    user="local:owner"
    for i in range(12):
        studio.save(test_settings,user,uuid.uuid4().hex,{"title":f"Room {i}"})
    assert len(studio.list_designs(test_settings,user))==12

def test_cognito_password_auth_and_ses_registration_reset(test_settings,monkeypatch):
    from fastapi.testclient import TestClient
    from app.main import create_app

    settings=test_settings.model_copy(update={"roomiq_env":"production","roomiq_studio_auth":"cognito",
        "roomiq_studio_aws_verified":True,"aws_cognito_app_client_id":"client","aws_cognito_user_pool_id":"pool",
        "aws_s3_bucket":"bucket","aws_dynamodb_table":"table","roomiq_email_provider":"ses","ses_from_email":"sender@example.test"})
    records={}; users={}; active={}; sent=[]
    class Unknown(Exception):
        response={"Error":{"Code":"UserNotFoundException"}}
    class Cognito:
        def admin_get_user(self,**kw):
            email=kw["Username"]
            if email not in users:raise Unknown()
            return {"Username":email,"Enabled":True,"UserStatus":"CONFIRMED",
                    "UserAttributes":[{"Name":"email","Value":email},{"Name":"email_verified","Value":"true"}]}
        def admin_create_user(self,**kw):
            assert sent and kw["MessageAction"]=="SUPPRESS"
            email=kw["Username"];assert email not in users
            users[email]=None
            return {"User":{"Username":email}}
        def admin_set_user_password(self,**kw):
            assert kw["Permanent"];users[kw["Username"]]=kw["Password"]
        def initiate_auth(self,**kw):
            assert kw["AuthFlow"]=="USER_PASSWORD_AUTH"
            email=kw["AuthParameters"]["USERNAME"]
            assert users[email]==kw["AuthParameters"]["PASSWORD"]
            claims={"iss":f"https://cognito-idp.{settings.aws_region}.amazonaws.com/pool","client_id":"client",
                    "token_use":"access","sub":email,"exp":int(time.time())+3600,"jti":uuid.uuid4().hex}
            token="e30."+base64.urlsafe_b64encode(json.dumps(claims).encode()).decode().rstrip("=")+".signature"
            active[token]=email
            return {"AuthenticationResult":{"AccessToken":token}}
        def get_user(self,**kw):
            token=kw["AccessToken"]
            if token not in active:raise Unknown()
            return {"UserAttributes":[{"Name":"sub","Value":active[token]}]}
        def admin_user_global_sign_out(self,**kw):
            for token,email in list(active.items()):
                if email==kw["Username"]:active.pop(token)
    class Dynamo:
        def put_item(self,TableName,Item,**kwargs):records[Item["pk"]["S"]]=Item
        def get_item(self,TableName,Key,**kwargs):return {"Item":records.get(Key["pk"]["S"])}
        def delete_item(self,TableName,Key,**kwargs):records.pop(Key["pk"]["S"],None)
    class SES:
        def send_email(self,**kw):
            assert kw["Source"]=="RoomIQ <sender@example.test>"
            text=kw["Message"]["Body"]["Text"]["Data"]
            sent.append(text.split("code is: ")[1].splitlines()[0])
    monkeypatch.setattr(studio,"aws",lambda s,service:{"cognito-idp":Cognito(),"dynamodb":Dynamo(),"ses":SES()}[service])
    with TestClient(create_app(settings)) as c:
        email="owner@example.test"
        begin=c.post(PREFIX+"/auth/register",json=registration_body(email)).json()
        assert begin["otp_required"] and not users and len(sent)==1
        r=c.post(PREFIX+"/auth/verify_otp",json={"email":email,"password":TEST_PASSWORD,"challenge_id":begin["challenge_id"],"code":sent[-1]})
        assert r.status_code==200,r.text
        token=r.json()["token"]
        assert studio.authenticate(settings,token)=="cognito:"+email
        login=c.post(PREFIX+"/auth/login",json={"email":email,"password":TEST_PASSWORD})
        assert login.status_code==200 and len(sent)==1
        reset=c.post(PREFIX+"/auth/forgot_password",json={"email":email}).json()
        proof=c.post(PREFIX+"/auth/verify_reset",json={"email":email,"challenge_id":reset["challenge_id"],"code":sent[-1]}).json()
        new="Fresh-password-2"
        done=c.post(PREFIX+"/auth/reset_password",json={"email":email,"password":new,"confirm_password":new,"reset_token":proof["reset_token"]})
        assert done.status_code==200 and users[email]==new
        assert studio.authenticate(settings,token) is None

def test_gmail_smtp_requires_tls_and_sends_only_to_recipient(test_settings,monkeypatch):
    settings=test_settings.model_copy(update={"smtp_host":"smtp.gmail.com","smtp_port":587,
        "smtp_username":"sender@example.test","smtp_password":"mock app password",
        "smtp_from_email":"sender@example.test","roomiq_email_provider":"smtp"})
    events=[]
    class SMTP:
        def __init__(self,host,port,timeout):assert (host,port)==("smtp.gmail.com",587)
        def __enter__(self):return self
        def __exit__(self,*args):pass
        def starttls(self,context):events.append("tls")
        def login(self,username,password):assert events==["tls"];events.append("login")
        def send_message(self,message):
            assert message["To"]=="recipient@example.test"
            assert str(message["From"])=="RoomIQ <sender@example.test>"
            assert "123456" in message.get_content()
            events.append("sent")
    monkeypatch.setattr(studio.smtplib,"SMTP",SMTP)
    studio.send_otp_email(settings,"recipient@example.test","123456")
    assert events==["tls","login","sent"]


def test_passwordless_legacy_account_recovers_same_uid(client,monkeypatch):
    email="previous@example.test";settings=client.app.state.settings
    with studio.db(settings) as con:
        con.execute("INSERT INTO users(email,uid,salt,password,name) VALUES(?,?,?,?,?)",(email,"previous-id","","",""))
    assert client.post(PREFIX+"/auth/login",json={"email":email,"password":TEST_PASSWORD}).status_code==401
    sent=[]
    monkeypatch.setattr(studio,"send_otp_email",lambda s,recipient,code:sent.append(code))
    r=client.post(PREFIX+"/auth/forgot_password",json={"email":"unknown@example.test"})
    assert r.status_code==200 and not sent
    reset=client.post(PREFIX+"/auth/forgot_password",json={"email":email}).json()
    proof=client.post(PREFIX+"/auth/verify_reset",json={"email":email,"challenge_id":reset["challenge_id"],"code":sent[-1]}).json()
    done=client.post(PREFIX+"/auth/reset_password",json={"email":email,"password":TEST_PASSWORD,"confirm_password":TEST_PASSWORD,"reset_token":proof["reset_token"]})
    assert done.status_code==200
    token=client.post(PREFIX+"/auth/login",json={"email":email,"password":TEST_PASSWORD}).json()["token"]
    assert studio.authenticate(settings,token)=="local:previous-id"
