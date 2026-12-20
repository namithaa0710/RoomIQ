# RoomIQ — System Architecture & Data Flow

## 1. High-Level Architecture
RoomIQ uses a **hybrid cloud-first architecture** separating:
1. **Hosted Specialized Computer Vision** (Roboflow SAM 3 + Depth Anything V3 Small)
2. **Deterministic CPU Spatial & Optimization Engine** (OpenCV, NumPy, OR-Tools CP-SAT)
3. **Multimodal Reasoning & Conversational Editing** (Gemini 4 Hydrogen → Groq Qwen3.8 27B → Cloudflare Workers AI)
4. **Authorized Product Sourcing & Grounded DIY KB** (Amazon Creators API + Requirement Fallback + Retrieval KB)
5. **Multilingual Voice Pipeline** (Groq Whisper Large V3 + Gemini 3.8 Flash TTS + Browser Web Speech Fallback)
6. **Interactive Web Client** (React + Three.js)

## 2. End-to-End Request & Data Flow

```
[React + Three.js Client]
   │  1. Consent Check + Room Photo / Voice / Text
   ▼
[FastAPI Orchestration Layer (Local Dev -> AWS API Gateway / Lambda)]
   │
   ├──► [SHA-256 Artifact Cache] (Local JSON -> S3)
   ├──► [QuotaLedger] (Local JSON -> DynamoDB `quota_ledger`)
   │
   ├──► (Cache Miss) [Perception: Roboflow SAM 3 + Depth Anything V3 Workflow]
   │         │
   │         ▼
   ├──► [CPU Spatial Fusion: OpenCV + NumPy] -> Canonical `RoomScene` JSON
   │         │
   │         ▼
   ├──► [Reasoning: Gemini 4 Hydrogen] ──(429/Quota)──► [Groq Qwen3.8 27B] ──► [Cloudflare Qwen3.8]
   │         │                                                ▲
   │         │ (Iterative Edits: move/remove/swap/undo) ──────┘
   │         ▼
   ├──► [Sourcing: Amazon Creators API (if authorized) / Requirement Fallback + DIY KB]
   │         │
   │         ▼
   ├──► [Optimization: OR-Tools CP-SAT + Collision/Clearance Validator]
   │         │
   │         ▼
   └──► [Updated `RoomScene` JSON] ──► [Three.js Overlay + Persistent Session]
```

## 3. Canonical Data Schemas (`backend/app/schemas/`)
- **`RoomScene` (`scene.py`)**: `scene_id`, `image_sha256`, `image_width`, `image_height`, `scale_status`, `surfaces[]`, `objects[]`, `candidate_regions[]`, `placements[]`, `provenance[]`.
- **`DesignProposal` / `ProductRequirement` / `EditCommand` (`design.py`)**: Structured aesthetic rationale, budget-bounded requirements, and state-edit commands.
- **`QuotaLedgerState` (`quota.py`)**: Per-provider daily/monthly counters (`requests_today`, `tokens_today`, `audio_seconds_today`, `credits_month`, `neurons_today`, `fallback_active`).
- **`TranscriptionResult` / `SpeechSynthesisResponse` (`voice.py`)**: Multilingual STT/TTS payloads with browser fallback flag.

## 4. Directory Structure
```
Anti_Amazon/
├── backend/
│   ├── app/
│   │   ├── main.py              # FastAPI factory, CORS, 429 QuotaExhaustedError handler
│   │   ├── config.py            # Pydantic Settings & strict free-tier guardrails
│   │   ├── api/routes.py        # /api/v1/health, /api/v1/quota, /api/v1/cache/stats
│   │   ├── core/                # logging.py, cache.py, quota.py
│   │   ├── schemas/             # scene.py, design.py, quota.py, voice.py
│   │   ├── perception/          # Phase 1
│   │   ├── reasoning/           # Phase 2
│   │   ├── optimization/        # Phase 3
│   │   ├── sourcing/            # Phase 4
│   │   └── voice/               # Phase 5
│   ├── requirements.txt
│   └── requirements-dev.txt
├── frontend/                    # React 19 + Vite + Three.js
└── tests/                       # Unit + integration pytest suite
```


## Phase 9 voice workflow

React/i18next language selector → microphone/file → local 16kHz mono PCM conversion → FastAPI /voice/transcribe → cache + quota + Groq Whisper → editable instruction → existing editor/validated design or DIY route → speech response via /voice/synthesize (Polly en/hi, Gemini TTS, local eSpeak or browser voice). Optional user-consented DynamoDB archive and private S3 WAV storage. Public deployment not yet implemented; persistent shared quota and authenticated identity required.
