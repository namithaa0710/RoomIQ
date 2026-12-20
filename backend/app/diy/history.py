"""Local SQLite and opt-in DynamoDB storage. Store completed projects only."""
import hashlib
import json
import sqlite3
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
from app.diy.models import CompletedDIY

class HistoryError(Exception): pass

def idea_key(idea):
    # Conservative canonical outcome/material fingerprint; technique changes do not reset it.
    return hashlib.sha256("|".join((idea.outcome,idea.base_material)).encode()).hexdigest()

def owner_key(owner):
    return hashlib.sha256(owner.encode()).hexdigest()

class SQLiteHistory:
    def __init__(self,path):
        self.path=Path(path)
        self.path.parent.mkdir(parents=True,exist_ok=True)
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("CREATE TABLE IF NOT EXISTS completed (owner TEXT, id TEXT, payload TEXT, completed_at TEXT, PRIMARY KEY(owner,id))")
    def list(self,owner):
        with closing(sqlite3.connect(self.path)) as db:
            rows=db.execute("SELECT payload FROM completed WHERE owner=? ORDER BY id",(owner_key(owner),)).fetchall()
        return [CompletedDIY.model_validate_json(r[0]) for r in rows]
    def complete(self,owner,record):
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            key=idea_key(record.idea)
            existing=db.execute("SELECT 1 FROM completed WHERE owner=? AND id=?",(owner_key(owner),key)).fetchone()
            if existing:return False
            db.execute("INSERT INTO completed VALUES(?,?,?,?)",(owner_key(owner),key,record.model_dump_json(),datetime.now(timezone.utc).isoformat()))
            return True

class DynamoHistory:
    """Low-level boto3 client; injected offline fake in tests. Single writer MVP."""
    def __init__(self,client,table): self.client,self.table=client,table
    def list(self,owner):
        args={"TableName":self.table,"KeyConditionExpression":"#pk = :owner",
              "ExpressionAttributeNames":{"#pk":"pk"},"ExpressionAttributeValues":{":owner":{"S":owner_key(owner)}},
              "ConsistentRead":True}
        rows=[]
        while True:
            out=self.client.query(**args)
            rows.extend(out.get("Items",[]))
            last=out.get("LastEvaluatedKey")
            if not last:break
            args["ExclusiveStartKey"]=last
        return [CompletedDIY.model_validate_json(r["payload"]["S"]) for r in rows]
    def complete(self,owner,record):
        records=self.list(owner)
        key=idea_key(record.idea)
        if any(idea_key(r.idea)==key for r in records):return False
        try:
            self.client.put_item(TableName=self.table,Item={"pk":{"S":owner_key(owner)},"sk":{"S":key},
                "payload":{"S":record.model_dump_json()},"completed_at":{"S":datetime.now(timezone.utc).isoformat()}},
                ConditionExpression="attribute_not_exists(pk) AND attribute_not_exists(sk)")
        except Exception as exc:
            if getattr(exc,"response",{}).get("Error",{}).get("Code")=="ConditionalCheckFailedException":return False
            raise
        return True

def history_for(settings):
    if settings.roomiq_diy_store=="sqlite":
        return SQLiteHistory(settings.roomiq_diy_sqlite_path)
    if not (settings.roomiq_diy_aws_verified and settings.aws_diy_table and settings.roomiq_strict_free_tier_only):
        raise HistoryError("AWS DIY storage not explicitly verified/configured.")
    try:
        import boto3
        from botocore.config import Config
    except ImportError as exc:raise HistoryError("Install optional boto3 dependency before AWS deployment.") from exc
    return DynamoHistory(boto3.client("dynamodb",region_name=settings.aws_region,
        config=Config(retries={"total_max_attempts":1},connect_timeout=5,read_timeout=5)),settings.aws_diy_table)
