"""Optional text-only DynamoDB checkpoints; no cloud use unless explicitly opted in."""
import json
import hashlib
import time
import re
from app.voice.service import VoiceError, aws_client, reserve
from app.voice.grounding import Intent
from app.reasoning.design_intent import LOCK

def partition(owner):
    return "DIALOGUE#"+hashlib.sha256(owner.encode()).hexdigest()

def configured(s):
    return bool(s.roomiq_strict_free_tier_only and s.roomiq_voice_aws_archive_verified and (s.roomiq_unlimited_usage or s.roomiq_voice_archive_limit) and s.aws_voice_table)

async def save(s,state,consent,dynamo=None):
    if not consent or not configured(s):raise VoiceError("Explicit consent and verified private DynamoDB configuration required.",403)
    # No photos, audio, product results, approval tokens or secret values.
    data={"intent":state.intent.model_dump() if state.intent else None,"anchor":state.anchor,"room_key":state.room_key,
          "style_known":state.style_known,"budget_known":state.budget_known,"detail_known":state.detail_known,
          "messages":state.messages[-12:],"blocked":state.blocked}
    raw=json.dumps(data,ensure_ascii=False)
    if len(raw.encode())>64000:raise VoiceError("Conversation checkpoint exceeds size limit.",400)
    async with LOCK:
        reserve(s,"archive",s.roomiq_voice_archive_limit)
        try:
            item={"pk":{"S":partition(state.owner)},"sk":{"S":state.id},"snapshot":{"S":raw},
                  "expires_at":{"N":str(int(time.time())+86400*7)}}
            (dynamo or aws_client("dynamodb",s)).put_item(TableName=s.aws_voice_table,Item=item)
        except Exception as exc:raise VoiceError("DynamoDB checkpoint save failed; no retry.",502) from exc
    return state.id

async def load(s,owner,checkpoint,room_key,consent,dynamo=None):
    if not consent or not configured(s):raise VoiceError("Explicit consent and verified private DynamoDB configuration required.",403)
    if not re.fullmatch(r"[a-f0-9]{32}",checkpoint):raise VoiceError("Invalid checkpoint ID.",400)
    async with LOCK:
        reserve(s,"history",s.roomiq_voice_archive_limit)
        try:
            item=(dynamo or aws_client("dynamodb",s)).get_item(TableName=s.aws_voice_table,Key={"pk":{"S":partition(owner)},"sk":{"S":checkpoint}}).get("Item")
            if not item or int(item["expires_at"]["N"])<=time.time():raise VoiceError("Checkpoint not found or expired.",404)
            data=json.loads(item["snapshot"]["S"])
            if data["room_key"]!=room_key:raise VoiceError("Checkpoint is for another room.",409)
            data["intent"]=Intent.model_validate(data["intent"]) if data["intent"] else None
            return data
        except VoiceError:raise
        except Exception as exc:raise VoiceError("DynamoDB checkpoint read failed; no retry.",502) from exc
