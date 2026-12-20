# Phase 9 — Multilingual RoomIQ and opt-in AWS voice history

## What is included

The complete Phase 8R3 validated project was used as the base. Existing SAM 3,
depth/spatial analysis, FLUX direct-output image editing, SerpApi Amazon sourcing,
DIY, original test photos, cached artifacts and live-attempt markers are retained.
No new object-generation or 3D feature has been added.

| Feature | Implementation |
|---|---|
| Languages | English, Hindi, Tamil, Telugu, Kannada, Malayalam, Bengali, Hinglish and Tanglish |
| UI | React + i18next; language selector with locally remembered preference; translated main task controls and voice interface |
| Input | Browser microphone or audio upload; decoded locally to mono PCM WAV at 16 kHz, capped at 30 seconds |
| STT | Groq Whisper Large V3 via multipart REST, auto-detection or language hint |
| Reasoning | Existing Gemini/Groq/Cloudflare design router, shared language schemas; localized reasoning and DIY |
| Voice output | Amazon Polly standard English/Hindi; Gemini TTS for regional speech; installed local browser voices or optional eSpeak NG |
| AWS archive | Explicit save of transcript or response text in DynamoDB; optional recorded WAV in private encrypted S3; owner-scoped recent history |
| Safety | All new live flags off; separate consent, cache first, persistent attempt caps, quota ledger, no retry/automatic paid fallback |

The current editor still requires selecting the object and confirming the action.
Voice input fills an editable text field, never executes an edit by itself.
The editor reconstruction field can accept spoken text; Amazon search style
requires short English search keywords. Design and DIY use existing validators.
Select a bundled room and its corresponding spatial artifact is loaded automatically
into design/DIY; for a new room, upload its Phase 3 spatial JSON. Advanced/legacy
diagnostic panels, provider notices and some errors remain in English. Regional
language and code-switching quality, actual speech voices, live AWS, and browser
microphone devices require live testing. Browser voice requires a locally installed
matching language voice. No claim is made that mixed-language pronunciation is exact.

## Run on Windows

Extract into a **new** folder, e.g. RoomIQ_Phase9/Amazon_Main. Keep the old .env
private, copy it into the new folder if desired (merge the Phase 9 settings from
.env.example); keep any *newer* quota/cache/attempt ledgers from the old project.
Do not overwrite them with older snapshots or delete marker files.

From PowerShell in Amazon_Main:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r backend\requirements-dev.txt
if (!(Test-Path .env)) { Copy-Item .env.example .env }
.\.venv\Scripts\python.exe -m pytest -q
cd frontend
npm.cmd ci
npm.cmd run build
npm.cmd run test:editor
npm.cmd run test:voice
cd ..
.\START_ROOMIQ.cmd
```

Open http://127.0.0.1:5173. Choose the language and a saved bedroom/study/living room.
Expand **Voice input**, type text in Transcript and choose Use this text (works
offline). Alternatively record/upload audio then authorize Groq if configured.
For a design result click Listen to read its message; DIY results have per-idea
Listen controls. Choose a speech provider and only enable a live request if allowed.
For browser-local voices, no provider consent or AI call is needed. If not installed,
the browser displays a warning and you can choose a different provider manually.
The result of a cached API call is replayed without using a new request.

## Verify provider access before any live request

The account owner must check dashboards. Read-only AWS listing does not establish
permission to synthesize speech. Model/free-tier limits can change, and quota
markers are local, not authoritative account billing controls. The default zero
attempt caps prevent spending accidentally. Never turn on a paid plan for testing.
For each minimum live test, enable just one attempt **only after** approval and
free allowance confirmation. Use actual locally stored API credentials, never paste
them into chats or include them in a zip. Existing free-tier guards also apply to reasoning.

**Groq speech**: verify the Whisper Large V3 free-model allowance and ZDR in the
Groq dashboard. Use existing GROQ_API_KEY and set
ROOMIQ_GROQ_ZDR_VERIFIED=true, GROQ_ENABLE_ZDR=true,
ROOMIQ_STT_FREE_VERIFIED=true, ROOMIQ_STT_LIVE_ATTEMPT_LIMIT=1,
ROOMIQ_STT_VERIFIED_AUDIO_SECONDS to the verified remaining conservative allowance
(at least 30 for a 30-second recording). Billing-duration reservation is conservatively
rounded up, minimum 10 seconds. Separate from Groq reasoning cap. No automatic fallback.

**Gemini speech**: verify the specific Gemini TTS model is accessible and free in
your project. Use GEMINI_API_KEY, GEMINI_TTS_MODEL (default from previous project),
ROOMIQ_TTS_FREE_VERIFIED=true, ROOMIQ_TTS_LIVE_ATTEMPT_LIMIT=1.
Google's free-tier data terms may permit use for product improvement; consent separately.
If not free/available, do not enable it.

**Polly**: in the AWS account, verify that standard synthesis for the intended selected
voice is free/included in remaining allowance (not merely DescribeVoices access).
Use AWS SDK default credentials (AWS_PROFILE when applicable), AWS_REGION (default
ap-southeast-2), ROOMIQ_POLLY_FREE_VERIFIED=true,
ROOMIQ_POLLY_LIVE_ATTEMPT_LIMIT=1, ROOMIQ_POLLY_VERIFIED_CHARACTERS to verified remaining
character allowance capped at 40000. Polly uses Raveena/en-IN and Aditi/hi-IN with standard engine.
Local quota ledger stores Polly character counts in the legacy tokens counter (not LLM tokens).

**eSpeak NG**: optional CPU-only program; install from official eSpeak NG distribution,
ensure espeak-ng is on PATH, verify available voices using espeak-ng --voices, and set
ROOMIQ_VOICE_ESPEAK_ENABLED=true. It is not automatically downloaded. Mixed-language
quality is limited; browser speech is restricted to localService voices only.

Reference docs (provider behavior; dashboard determines account eligibility):
- https://console.groq.com/docs/speech-to-text
- https://console.groq.com/docs/api-reference
- https://ai.google.dev/gemini-api/docs/speech-generation
- https://docs.aws.amazon.com/polly/latest/dg/API_SynthesizeSpeech.html

## One-request CLI check (optional, after approval)

Offline: `python scripts/validate_phase9.py` (browser fallback metadata only).
Groq: `python scripts/validate_phase9.py --provider groq --language ta --audio speech.wav --consent --live`
Polly: `python scripts/validate_phase9.py --provider polly --language hi --text "नमस्ते" --consent --live`
Gemini: `python scripts/validate_phase9.py --provider gemini --language ta --text "வணக்கம்" --consent --live`
Run one approved test at a time. Script stops on error, otherwise replays cached output
with live=false and checks audio/transcript equality. It prints metadata, not raw keys or audio.
The final script does not make provider calls unless explicitly authorized; the default obeys
cache-only rules. A failure consumes the allocated slot; no retries.

## AWS integration — optional, no resource provisioning by this package

Architecture: Browser → FastAPI → speech APIs or Polly. Private save action →
S3 PutObject (only when audio requested) + DynamoDB PutItem. Load history → DynamoDB Query
on authenticated owner partition. History displays at most 20 non-expired entries; after
7 days entries expire when DynamoDB TTL is enabled. Browser language preference itself
is kept locally; language metadata is also written with each archived entry.

For an AWS archive, use an existing approved private bucket with Block Public Access,
server-side encryption and 7-day lifecycle expiration for prefix voice/. Use an
approved DynamoDB table with String partition key `pk`, String sort key `sk` and TTL
attribute `expires_at`. Ensure S3 version retention and any noncurrent versions are
also bounded; TTL is eventual. Configure AWS_VOICE_BUCKET and AWS_VOICE_TABLE, region,
ROOMIQ_VOICE_AWS_ARCHIVE_VERIFIED=true and ROOMIQ_VOICE_ARCHIVE_LIMIT=1 (or verified
bounded limit). No resources are created automatically. AWS credentials remain in
the SDK default chain (do not add AWS access keys to the frontend). Each explicit archive
attempt can write one S3 object and one DynamoDB record; one separate history-read cap
uses the same numerical limit. A partial S3 upload may survive DB failure until lifecycle.
Do not enable if the account has no safe usage allowance.

Suggested minimal role permissions once administrator verifies approved resources:
polly:SynthesizeSpeech (only when Polly enabled), dynamodb:PutItem and dynamodb:Query
on that table, s3:PutObject for that bucket's voice/* prefix. No public audio URLs or
bucket/table creation API is present. Voice endpoints restrict unauthenticated calls
to localhost development; public deployment needs trusted auth middleware setting
request.state.authenticated_user_id (never accept an arbitrary header). Existing app
auth and shared quota storage require separate deployment hardening before public use.

**Deployment remains a separate step.** Recommended AWS target: S3 + CloudFront for
static frontend, API Gateway and Lambda for lightweight backend routes, Cognito for
trusted identities, DynamoDB for persistent shared quota/history and private S3 for
room/audio artifacts. Current JSON cache/attempt locks are single-worker local
state; do not deploy live inference on multiple ephemeral Lambda instances until
atomic shared quota/cache state and request-size/time limits are implemented and tested.
No AWS account changes, public deployment or live Polly inference were performed here.

## Offline verification

Backend pytest, frontend build, editor geometry tests, language dictionary test are
recorded in TEST_REPORT.md. Tests use mocked HTTP and mock AWS clients. Existing
artifact cache and attempts are byte-preserved from input. Test records contain no
new live calls. See ANTIGRAVITY_PHASE9_PROMPT.txt for handoff.
