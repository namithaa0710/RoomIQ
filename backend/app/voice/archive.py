"""Optional private AWS archive. Owner is derived from trusted request context."""
import hashlib
import time
import uuid
from datetime import datetime, timezone
from app.schemas.languages import LANGUAGE_NAMES
from app.voice.service import VoiceError, aws_client, reserve, wav_duration, status
from app.reasoning.design_intent import LOCK


def owner_partition(owner):
    return "VOICE#" + hashlib.sha256(owner.encode()).hexdigest()


async def archive(settings, text, language, kind, audio, consent, s3=None, dynamo=None, *, owner="local-single-user"):
    if not consent:
        raise VoiceError("Explicit permission to persist this text/audio on AWS is required.", 403)
    if not settings.roomiq_strict_free_tier_only or not status(settings)["archive"]:
        raise VoiceError("AWS voice archive not verified/configured.", 503)
    text = text.strip()
    if not 1 <= len(text) <= 2000 or language not in LANGUAGE_NAMES or kind not in {"instruction", "response"}:
        raise VoiceError("Invalid voice archive entry.")
    if audio is not None:
        wav_duration(audio)
    async with LOCK:
        reserve(settings, "archive", settings.roomiq_voice_archive_limit)
        key = uuid.uuid4().hex
        object_key = "voice/" + key + ".wav" if audio is not None else None
        now = datetime.now(timezone.utc).isoformat()
        try:
            if audio is not None:
                (s3 or aws_client("s3", settings)).put_object(
                    Bucket=settings.aws_voice_bucket, Key=object_key, Body=audio,
                    ContentType="audio/wav", ServerSideEncryption="AES256")
            item = {"pk": {"S": owner_partition(owner)}, "sk": {"S": now + "#" + key},
                    "record_id": {"S": key},
                    "language": {"S": language}, "kind": {"S": kind}, "text": {"S": text},
                    "created_at": {"S": now}, "expires_at": {"N": str(int(time.time()) + 86400*7)}}
            if object_key:
                item["audio_key"] = {"S": object_key}
            (dynamo or aws_client("dynamodb", settings)).put_item(
                TableName=settings.aws_voice_table, Item=item,
                ConditionExpression="attribute_not_exists(pk) AND attribute_not_exists(sk)")
        except Exception as exc:
            # An S3 object may remain if the DB write fails. Required bucket lifecycle cleans it up.
            raise VoiceError("AWS archive failed; no retry. An uploaded object may remain until bucket lifecycle expiration.", 502) from exc
        return {"record_id": key, "audio_archived": audio is not None, "database": "dynamodb"}


async def history(settings, consent, owner, dynamo=None):
    if not consent:
        raise VoiceError("Consent to read the private AWS archive is required.", 403)
    if not settings.roomiq_strict_free_tier_only or not status(settings)["archive"]:
        raise VoiceError("AWS voice archive not verified/configured.", 503)
    async with LOCK:
        reserve(settings, "history", settings.roomiq_voice_archive_limit)
        try:
            result = (dynamo or aws_client("dynamodb", settings)).query(
                TableName=settings.aws_voice_table, KeyConditionExpression="pk = :owner",
                ExpressionAttributeValues={":owner": {"S": owner_partition(owner)}},
                ScanIndexForward=False, Limit=20)
            now = int(time.time())
            entries = []
            for item in result.get("Items", []):
                if int(item["expires_at"]["N"]) <= now:
                    continue
                entries.append({k: item[k]["S"] for k in
                                ("record_id", "language", "kind", "text", "created_at")})
            return {"entries": entries, "truncated": bool(result.get("LastEvaluatedKey"))}
        except Exception as exc:
            raise VoiceError("AWS history read failed; no retry.", 502) from exc
