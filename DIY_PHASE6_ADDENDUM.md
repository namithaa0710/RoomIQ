# Phase 6 revised — optional DIY without a KB

This overlay retains all original Phase 6 Cloudflare changes; adds a separate DIY feature using Groq's already-tested JSON reasoning path, SQLite locally, and optional AWS DynamoDB. No external KB, embedding model, vector database, AWS resource or live inference required for offline tests. DIY currently uses Groq directly, not Gemini/Cloudflare fallback; Phase 6 design router still has all three providers.

## Installation
Back up existing files. Extract into C:\namithaa\Anti_Amazon, preserving paths. Follow PHASE6_GUIDE.md for the original functionality. Additional replacements: config.py (additional settings), reasoning/groq_design.py (shared rolling-minute checks for Phase 5 and DIY markers). Additional new files: app/diy/*, app/api/diy_routes.py, frontend/src/components/DIYTester.jsx, tests/unit/test_diy.py, tests/integration/test_diy_api.py. Do not overwrite .env or caches/ledger/attempt markers. If either replacement has been changed since the Phase 5 ZIP, merge instead of blindly replacing.

In backend/app/api/routes.py append once:
```python
from app.api.diy_routes import router as diy_router
router.include_router(diy_router)
```
In frontend/src/App.jsx import DIYTester from "./components/DIYTester" and mount <DIYTester /> alongside the existing testers (do not remove them). Keep development servers bound to 127.0.0.1.

In .env add only if absent:
```dotenv
ROOMIQ_DIY_STORE=sqlite
ROOMIQ_DIY_SQLITE_PATH=.roomiq_cache/diy_history.sqlite3
ROOMIQ_DIY_LIVE_ATTEMPT_LIMIT=0
ROOMIQ_DIY_AWS_VERIFIED=false
AWS_DIY_TABLE=
```

API: POST /api/v1/diy/generate (multipart spatial_file from Phase 3 + request_json); POST /api/v1/diy/complete (scene_key + idea JSON returned from generation; user may also log DIY completed elsewhere); GET /api/v1/diy/history. Mark completed only after actually doing a project. History is persistent per user across rooms; repeat same ID is idempotent. Canonical English outcome and technique, base material, normalized ID and title similarity suppress known repeats, including across languages; no guarantee of semantic uniqueness. Deliberately conservative: a completed outcome/material pair is blocked even if the technique changes, and only 8 supported outcomes are enabled in the initial low-risk MVP. At most 100 stored completed records per user (refuse rather than silently omit history); no history deletion UI in this version. New history invalidates previous generation cache. No exact fit or verified price claims. DIY safety filters are limited, especially for translated instructions; do not present them as certification. Unknown placement remains unassigned. Local unauthenticated mode is single-user only, loopback only; no production exposure.

## AWS DynamoDB (later deployment, not run now)
Use a separate table, e.g. RoomIQ-DIY-History, in your chosen AWS region, with string partition key pk and string sort key sk. Each item represents one completed project; pk hashes the verified server identity, sk hashes the project labels; includes serialized record and completed timestamp. Query only the authenticated user's partition, no scans. Conditional put prevents repeated IDs. Configure a least-privilege app role with dynamodb:Query and dynamodb:PutItem limited to that table. Never include access keys in ZIP or frontend. Use AWS credential chain/IAM role. Configure and verify Cognito JWT/auth middleware first; after validating token signature, issuer, audience, expiration, and token use, middleware must set request.state.authenticated_user_id to an issuer-scoped subject. The API otherwise rejects DynamoDB mode and production requests without this trusted identity. Do not accept user ID from body/header. Existing local projects are not automatically migrated to AWS. Configure AWS budget/account limits and verify actual plan/usage before any cloud work; no blanket guarantee of free DynamoDB use. Local file quota ledger and history cap presume one backend instance; distributed quotas/cap transaction are future deployment work.

Install boto3 only on deployment/test environment requiring AWS SDK; offline mock uses injected fake client. Use a dedicated table, not the existing quota table:
```dotenv
ROOMIQ_DIY_STORE=dynamodb
ROOMIQ_DIY_AWS_VERIFIED=true
AWS_DIY_TABLE=RoomIQ-DIY-History
AWS_REGION=ap-southeast-2
```
Do not set verified=true or create a table until separately approved. Default SQLite requires zero AWS calls. No AWS resources created by code.

## Tests
Reconstructed backend, original Phase 6 plus DIY: 93 unittest tests passed, including 9 new tests. Actual project known baseline 92; expected 18 Phase 6 + 9 DIY = 119 if unchanged. Test count may vary. See test report. Full original Windows regression and actual frontend build are not verified here.
```powershell
.\.venv\Scripts\python.exe -m pytest -q
cd frontend
npm run build
cd ..
```
Check Swagger /docs for three DIY endpoints. No live calls until approval. Original Phase 6 Cloudflare validation stays separate (one approved attempt). For later DIY live testing explicitly set ROOMIQ_DIY_LIVE_ATTEMPT_LIMIT=2 (maximum 3); requires existing verified Groq free-plan and ZDR flags and consent. Use one request on existing living_room spatial JSON, replay cached result (allow_live=false), mark one idea completed, authorize one more live request with same input and check excluded outcome/material combination. If cache misses with live false after completion, expected. No retries, no Gemini/Roboflow/Amazon, and no AWS unless separately approved. Stop if quota, provider errors or no valid new ideas. Do not reset consumed markers. Shared Groq rolling-minute and daily quotas apply across design and DIY. Keep local single backend process. Actual multilingual DIY live output and production AWS behavior still unvalidated.
