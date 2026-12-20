# RoomIQ — Implementation Progress

## Current Phase: Phase 7 & Phase 8 — Amazon India Sourcing & Photo Preview (Completed & Live Validated — Awaiting Approval)

| Phase | Module | Status | Notes |
|---|---|---|---|
| Phase 0 | Project scaffolding, config, cache, quota, schemas, tests, docs | **Completed** | 13/13 regression tests passing |
| Phase 1 | Roboflow SAM 3 object & surface segmentation | **Completed** | 30/30 tests passing; 3-room live validation & multi-component fix verified |
| Phase 1B | Gemini dynamic concept discovery + 2-batch SAM 3 | **Completed** | 38/38 tests passing; `gemini-3.8-flash` + novel SAM 3 batch verified |
| Phase 2 | Roboflow Depth Anything V3 Small depth estimation | **Completed** | 45/45 tests passing; 3-room depth maps & stats verified (`0.0009375` credits) |
| Phase 3 | Local NumPy/Pillow spatial fusion & candidate regions | **Completed** | 56/56 tests passing; 0 cloud API calls |
| Phase 4 | Structured Gemini reasoning & conversational edits | **Initial Live Validated** | `gemini-3.5-flash-lite` initial plan validated; edit hit HTTP 503 |
| Phase 5 | Groq `qwen/qwen3.8-27b` reasoning & fallback | **Completed (3/3 Slots Validated)** | 92/92 tests passing; initial, edit, and Tamil live scenarios validated |
| Phase 6 | Cloudflare `@cf/qwen/qwen3.8-27b` fallback & DIY (SQLite / DynamoDB adapter) | **Offline Verified (DIY Prompt/Validation Fixed)** | 121/121 tests passing; DIY live attempt 1/2 hit validation 502; prompt & validation aligned offline |
| Phase 7 & 8 | SerpApi Amazon India sourcing, budget bundle & photo placement preview | **Completed & Live + Quality Hardened** | 131/131 tests passing; 3/3 SerpApi calls validated; cutout/lifestyle-photo rejection, tiny-region rejection (`<32px` / `<1200px²`), and image-suitability bundle filtering verified offline with 0 extra calls. |

## Phase 8 refinement — offline follow-up
- Image cache/permission, aspect-ratio ranking, constrained floor shadow,
  and original-room fallback implemented.
- 111 unittest regression tests passed; full pytest and frontend build
  pending local verification. JSX syntax and all 3 photo alignments verified.
- No new live product render: no eligible cached product cutout bytes supplied.
- Next: local verification, then user approval for Phase 9. AWS integration
  remains planned; no AWS resources provisioned.

## Phase 8R — Replacement-only MVP (new scope)
Implemented existing-object selection, matching-category Amazon India search and
bounded mask-based 2D replacement. Available offline suite 119 passed, 8 new
replacement tests included. Real three-room target preflight passed (3 living,
3 bedroom, 7 study eligible). Full Windows pytest/build and real live replacement
validation pending; no new AWS or provider calls. Earlier decoration and DIY
modules retained as advanced tools.

## Phase 8R.1 — Interactive object selection
New default editor, verified canonical photo, polygon hit testing, overlap
picker, multi-select, local mobility policy, conservative duplicate groups,
selection export. Three saved rooms audited; 7 duplicate detections grouped.
126 available backend unittest tests and 7 frontend logic tests passed.
Visual browser/build and full pytest validation pending on laptop.
No live API requests or AWS provisioning. No AI removal implemented yet.

## Phase 8R.2 — AI inpainting integration
Local LaMa CPU ONNX adapter, checksum-pinned explicit model setup, selected
mask validation, protected overlap policy, and before/after removal controls
implemented. 134 available unittest and 7 JS tests passed. 3 real mask audits
passed. Actual model inference and visual validation pending; no external
provider calls, no AWS resources. Next phase only after live local quality test.

## Phase 8R.2B — PowerPaint
Implemented isolated PowerPaint V2 (IOPaint adapter), no LaMa execution path.
Object-aware prompts, exact mask-scoped compositing, configurable seed/task/steps,
and separate cache namespace. Offline integration verified; actual model setup
and room-image quality validation pending on target hardware. AWS hosting pending.

## Phase 8R3 — Cloudflare full-frame object editor
Integrated FLUX.2 Klein 4B into the existing selectable-object editor as the
default removal/replacement provider. Direct image bytes, two/three aligned
references, optional uploaded product or Amazon listing, shared neuron quota,
explicit consent, persistent attempt caps and cache-first replay. No local GPU.
170 backend tests, 7 frontend geometry tests and production build passed.
Prior standalone live outputs retained separately; integrated live call and
visual acceptance remain pending. No new provider calls or AWS provisioning.
3D editing and deployment remain future phases.


## Phase 9 — Multilingual voice and optional AWS history

Offline implementation complete. 192 backend tests passing, frontend build succeeded, 7 geometry tests and 1 locale dictionary test passed. All nine language codes and primary UI translations, voice input/output routes, saved-room context, optional AWS archive/history implemented. Live speech recognition, synthesis, real AWS archive and deployment remain unverified; no AWS provisioning.

### Phase 9 Local Validation (2026-12-20)
- **Backend & Frontend:** `pytest -q` (**192 passed**, 16.04s), `npm run test:editor` (**7/7**), `npm run test:voice` (**1/1**), `npm run build` (70 modules), and `scripts/validate_phase9.py` all passed.
- **Local Server & Gates:** Verified `/api/v1/voice/status`, `/voice/synthesize` browser fallback across all 9 languages (`en`, `hi`, `ta`, `te`, `kn`, `ml`, `bn`, `hinglish`, `tanglish`), consent/offline gates on `/voice/transcribe`, `/voice/synthesize` (Polly/Gemini), `/voice/archive`, and `/voice/history`, plus existing RoomEditor mask preview & FLUX status.
- **Pending:** Live Groq STT, live Polly/Gemini TTS, live DynamoDB/S3 voice archive (no `AWS_VOICE_BUCKET`/`AWS_VOICE_TABLE` configured), and interactive browser microphone testing at `http://127.0.0.1:5173/`.

### Phase 9 Interactive Voice Chat Validation (2026-12-20)
- **Tests & Build:** `pytest -q` (**208 passed**, 90.39s), `npm run test:editor` (**7/7**), `npm run test:voice` (**1/1**), and `npm run build` (74 modules, both `index.html` and `simple.html`) all passed.
- **Offline Multi-Turn Dialogue Verified (`/api/v1/voice/edit/chat`):** Verified Bedroom vase disambiguation (`obj-vase-4` + `obj-houseplant-2`), sequential clarification (`floor lamp`, `modern`, `black wood`, `2000`), preference revision (`cheaper` → `1500`), pre-search/pre-product render blocks (`409`), room-mismatch session guard (`409`), protected-object guard, and Tamil/Hindi/Tanglish/Hinglish/ambiguous offline clarification gates.
- **Pending Live Approval:** End-to-end live Groq multilingual intent extraction (if non-English), live SerpApi search, and live Cloudflare FLUX render await explicit user approval.

### Phase 9 Live End-to-End Validation (2026-12-20)
- **Live Bedroom Flow (`bed_room`, `obj-vase-4` + `obj-houseplant-2` → floor lamp ≤ ₹2,000):**
  - **Amazon Search (`B0H6K2ZVLZ` selected, ₹899):** Succeeded (`8` eligible listings returned).
  - **FLUX.2 Klein Render + `quality_gate`:** Fixed `quality_gate` in `backend/app/api/voice_edit_routes.py` to accept Cloudflare's multiple-of-16 dimension rounding (`1280×853` → `1280×848`) for drift measurement without resizing raw output. The live FLUX render achieved `74.3%` target change, and `quality_gate` rejected it due to full-frame outside-mask drift (`MAE 23.5`, `37.7%` significant drift > `4%` cap).

### Phase 9 Conversational Designer Offline Validation (2026-12-20)
- **Tests & Build:** `pytest -q` (**215 passed**, 168.77s, including 7 tests in `test_design_agent_api.py`), `npm run test:editor` (**7/7**), `npm run test:voice` (**1/1**), and `npm run build` (74 modules: `simple.html` + `index.html`) all passed.
- **Route & Offline Gates Verified:** Verified `frontend/src/SimpleApp.jsx` calls `/api/v1/voice/designer/chat` (not `/voice/edit/chat`), `http://127.0.0.1:5173/simple.html` serves `200 OK`, and `/api/v1/voice/designer/chat` enforces explicit consent and cache-only gates with no keyword fallback (`0` external requests).
- **Pending Live Approval:** Live multi-turn Study room conversation (Groq Qwen), Amazon search (SerpApi), and Cloudflare FLUX render await explicit user approval.

### Phase 9 Conversational Designer Live Validation (2026-12-20)
- **Live Study Room Multi-Turn Flow (`/api/v1/voice/designer/chat`):**
  - Themes, follow-up chair preferences, `"Keep the bookshelf unchanged. My total budget is 10000 rupees."` (`edits=2`: `desk` ₹6,000 + `office chair` ₹4,000, `keep=['obj-bookshelf-1']`, `budget=10000`), and `"Yes, looks good, confirm the plan."` (`stage=review`) all succeeded via live Groq Qwen (`qwen/qwen3.8-27b`) with no hardcoded synonyms.
  - **Live Tanglish Turn:** `"En study room la irukura wooden table ah black table ah maathu, budget 5000"` → `200 OK`, responded in Tanglish asking to disambiguate `obj-desk-1` vs `obj-desk-2`.
  - **SerpApi Search & FLUX Render:** Blocked at `event="search"` by `Local SerpApi cap reached` (`serpapi_attempts.sqlite3` at `10/10`); attempt limits were preserved without reset.
- **Live Study Room Flow Re-run (After User-Approved Cap Increase to 250 SerpApi / 50 Voice & FLUX):**
  - Disambiguated `obj-desk-1` vs `obj-desk-2` (`"The large desk on the right."`), added `obj-office chair-1`, locked `obj-bookshelf-1` with `₹10,000` total budget (`₹6,000` desk + `₹4,000` chair), confirmed plan, and executed live SerpApi search returning **15 eligible Amazon listings** (`8` for `obj-desk-1`, `7` for `obj-office chair-1`), plus `"Show me cheaper alternatives."` refinement.

- Phase 9 grounding: implemented and offline validated. Exact bedroom left vase + plant, ambiguity handling, replacement category search, consent and raw-output guard. Live validation pending. See PHASE9_GROUNDING_GUIDE.md.

- Interactive voice chat: multi-turn conversation, room-bound local sessions, contextual Groq fallback, preference/budget elicitation, gated Amazon search and listing confirmation, optional private AWS checkpoints. Offline validated; live providers pending.

## Phase 9 final — Conversational designer
Replaced Voice Studio's default rule-first path with model-led planning over detected instance IDs, geometry, surface evidence, linked components, user preferences, and contextual chat. Natural advice, theme suggestions, multilingual clarification, protected keep IDs, product comparisons and confirmed live search/render. Supports up to two actual replacement products (four total edits including removals) per full-frame output. Optional local voice autoplay and private DynamoDB checkpoints. See PHASE9_CONVERSATIONAL_DESIGNER_GUIDE.md.

## Public studio readiness
- Application-wide unlimited usage is enabled for all normal and deployed app
  sessions. Legacy capped validation remains available only for offline tests or
  standalone tooling. Provider usage accounting, caches, consent and account
  verification remain active.
- Removed limits on saved designs, saved render versions, conversation history,
  simultaneous active conversation count, DIY history and weather requests.
- All public frontend entry points use the streamlined studio. Registration
  and sign-in require email OTP, and existing unverified sessions expire.
- Production hides API documentation and quota/cache diagnostics, and serves
  the built UI when available. SMTP or Cognito/SES must be configured before
  live authentication can be accepted.

## Production hardening and full reference-room validation
Unified email-code sign-in and registration, added optional native passwordless
Cognito authentication, isolated private caches, verified server-generated
segmentation, restricted production API routes, bounded request bodies and
improved storage consistency and concurrent-save recovery. Explicit controls
authorize search and render. Added request replay protection, reasoning-provider
fallbacks, verified image previews and responsive recovery/error handling.
Removed the unlicensed public weather option and duplicate makeover selection.
Live approved bedroom testing verified room discovery, segmentation, multilingual
chat, catalog search, removal, replacement and speech. A Docker deployment
definition and pinned production dependencies are included. AWS and SMTP delivery
need actual deployment configuration; see docs/AWS_STUDIO_SETUP.txt.


Local launch follow-up: added explicit loopback-only OTP inbox for local testing without SMTP. Production email authentication remains delivery-backed.

## Email and password authentication update

Restored password login for existing accounts. Added email-verified account creation, resend and password recovery with session revocation. Existing account IDs, password hashes and saved designs are preserved. Local Gmail SMTP and production Cognito with SES are configurable. Removed the developer inbox fallback. The running local backend reports email readiness.

## Conversational approval fix

Accept clear multilingual text and voice confirmations at the current reviewed stage, execute the authorized action, and retain the existing plan across language switches. Repeated identical model fields are accepted. Genuine changed plans or unresolved choices require clarification or review. Existing confirmation buttons continue to work.
