# RoomIQ — Module-by-Module Implementation Plan

Each phase requires unit tests, integration tests, visual/output validation, and user approval before proceeding to the next phase.

## Phase 0: Foundation & Architecture (Completed & Approved)
- Verified cloud models, endpoints, and free-tier quotas against official documentation.
- Defined canonical schemas (`RoomScene`, `DesignProposal`, `QuotaLedgerState`, `Voice`).
- Initialized FastAPI backend, React/Three.js frontend, `.env.example`, `.gitignore`.
- Implemented `config.py`, `logging.py` (with secret redaction), `cache.py` (SHA-256), and `quota.py` (strict free-tier ledger + HTTP 429 handler).
- Set up pytest unit & integration test suite (13/13 passing).

## Phase 1: Roboflow SAM 3 Object & Surface Segmentation (`backend/app/perception/sam3.py`)
- Implement secure image upload, validation, preprocessing (resize/orientation-safe), and SHA-256 hashing.
- Implement Roboflow Serverless SAM 3 client (`POST https://serverless.roboflow.com/sam3/concept_segment`) requesting up to 16 room concepts (walls, floors, ceilings, doors, windows, furniture, decorations, obstacles) in a single API call.
- Generate pixel-level polygon masks, bounding boxes, normalized coordinates, unique object IDs, and structured `RoomScene` output.
- Enforce SHA-256 caching and Roboflow credit tracking (`0.0005` credits/image).
- Build React frontend testing interface displaying original image, interactive segmentation overlays, bounding boxes, detected objects list, and JSON output.
- Validate with mocked `respx` tests first, then validate with a maximum of 3 live API calls on 3 representative room images (living room, bedroom, study room).

## Phase 2: Roboflow Depth Anything V3 Small Depth Estimation (`backend/app/perception/depth.py`)
- Implement Roboflow Serverless Workflow client (`ROBOFLOW_DEPTH_WORKFLOW_URL`) for Depth Anything V3 Small (`0.0003125` credits/image).
- Cache relative depth maps by SHA-256 and track credits in `QuotaLedger`.
- Visualize depth maps in the frontend testing UI and validate on the 3 saved room images.

## Phase 3: OpenCV & NumPy Spatial Fusion (`backend/app/perception/spatial_fusion.py`)
- Combine Phase 1 SAM 3 masks and Phase 2 relative depth maps on CPU using OpenCV + NumPy.
- Subtract furniture, doors, windows, and obstacles from wall/floor masks; erode by safety margins; evaluate depth discontinuities and connected components.
- Rank viable `CandidateRegion` polygons and preserve `scale_status` honesty (`estimated | reference_calibrated`).

## Phase 4: Multimodal Design Reasoning & Conversational Editing (`backend/app/reasoning/`)
- Implement Gemini 4 Hydrogen adapter (`gemini-4-hydrogen`) for initial room understanding + structured `DesignProposal`.
- Implement Groq Qwen3.8 27B adapter (`qwen/qwen3.8-27b`) as automatic 429 fallback and primary conversational edit router.
- Implement Cloudflare Workers AI (`@cf/qwen/qwen3.8-27b`) as tertiary fallback.
- Ensure HTTP 429 when all free routes are exhausted; keep Bedrock disabled unless explicitly enabled.

## Phase 5: Deterministic Optimization & Collision Validation (`backend/app/optimization/`)
- Implement OR-Tools CP-SAT solver for budget, dimensions, category constraints, exclusivity, and reuse-vs-buy selection.
- Implement deterministic collision, doorway clearance, and depth-ordering validator.

## Phase 6: Product Sourcing & Retrieval-Grounded DIY KB (`backend/app/sourcing/`)
- Implement Amazon Creators API OAuth 2.0 client (active only when `AMAZON_CREATORS_ENABLED=true`).
- Implement structured `ProductRequirement` fallback UI/response when Creators API is unauthorized.
- Build curated DIY/upcycling JSON/Markdown knowledge base with source URLs and retrieval matching.

## Phase 7: Multilingual Voice Pipeline (`backend/app/voice/`)
- Implement Groq Whisper Large V3 (`whisper-large-v3`, fallback `whisper-large-v3-turbo`) for EN/HI/TA/Hinglish/Tanglish STT.
- Implement Gemini 3.8 Flash TTS (`gemini-3.8-flash-tts`, fallback `gemini-3.8-flash-lite-tts`) with caching and browser Web Speech API fallback.

## Phase 8: Interactive Three.js Frontend & AWS Cloud Deployment
- Build full Three.js 2D/3D product plane overlay, occlusion/shadow compositing, and undo/redo UI.
- Wire AWS S3, DynamoDB (`quota_ledger` + sessions), Cognito, and Lambda/API Gateway deployment (only with explicit user approval).
