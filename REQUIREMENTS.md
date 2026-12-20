# RoomIQ — Functional & Non-Functional Requirements

## 1. Project Scope
RoomIQ is a sustainable, multilingual, cloud-first agentic AI interior designer web application built from scratch. It operates from uploaded room photographs and works when the user's laptop is powered off.

**Explicit Exclusions:**
- VR and AR camera-based live tracking (ARCore/Unity live capture) are out of scope.
- Local GPU-dependent models (local SAM 3, Mask2Former, MoGe-2, SigLIP2, local Faster Whisper, local Qwen) are excluded from production.

## 2. Functional Requirements

### FR-1: Room Perception & Spatial Intelligence
- **FR-1.1:** Accept an uploaded room photograph, compute its SHA-256 hash, and cache perception results so identical images never trigger redundant API calls.
- **FR-1.2:** Detect room surfaces (`wall`, `floor`, `ceiling`, `window`, `door`) and existing objects/obstacles (`sofa`, `table`, `chair`, `bed`, `cabinet`, `television`, `outlet`, etc.) in a single multi-concept request via **Roboflow Serverless SAM 3** (`https://serverless.roboflow.com/sam3/concept_segment`).
- **FR-1.3:** Estimate relative scene depth via **Roboflow Depth Anything V3 Small** (hosted via Roboflow Serverless Workflow).
- **FR-1.4:** Run deterministic CPU spatial fusion (OpenCV + NumPy) to subtract furniture, doors, windows, and obstacles from wall/floor masks, erode by safety margins, evaluate depth discontinuities and connected components, and rank viable `candidate_regions`.
- **FR-1.5:** Track `scale_status` explicitly (`estimated | reference_calibrated | AR_measured`). Never claim exact centimetre measurements from a single uncalibrated RGB photo; report `"likely_fits"`, `"does_not_fit_visually"`, or `"physical_fit_unverified"`.

### FR-2: Agentic Interior Design Reasoning & Conversational Editing
- **FR-2.1:** Send the original image + compressed `RoomScene` JSON to **Gemini 4 Hydrogen** (`gemini-4-hydrogen`) for semantic room understanding, aesthetic style, color harmony, preservation of existing furniture, and structured `ProductRequirement` proposals.
- **FR-2.2:** Use **Groq Qwen3.8 27B** (`qwen/qwen3.8-27b`) as the primary free-tier fallback for reasoning and as the primary fast engine for conversational state edits (`"move left"`, `"remove"`, `"swap product"`, `"make it more minimalist"`, `"undo"`).
- **FR-2.3:** Use **Cloudflare Workers AI** (`@cf/qwen/qwen3.8-27b`) as the tertiary free-tier reasoning fallback.
- **FR-2.4:** Retain **AWS Bedrock Qwen3 VL 235B A22B** (`qwen.qwen3-vl-235b-a22b-instruct`, `ap-southeast-2`) strictly behind `ROOMIQ_ALLOW_AWS_CREDIT_AI=false` (never used in strict free-tier mode without explicit approval).

### FR-3: Deterministic Budget, Fit & Placement Optimization
- **FR-3.1:** Use **OR-Tools CP-SAT** on CPU to enforce total budget, category constraints, user preferences, maximum dimensions, exclusivity, and reuse-vs-buy choices.
- **FR-3.2:** Run deterministic collision and clearance validation (mask overlap, depth ordering, doorway exclusion, circulation zones).

### FR-4: Product Sourcing & Sustainability / DIY Knowledge Base
- **FR-4.1:** Integrate **Amazon Creators API** (replacing deprecated PA-API v5) when authorized (requires Amazon Associates enrollment + 10 qualifying sales in 30 days).
- **FR-4.2:** When Creators API is not authorized (`AMAZON_CREATORS_ENABLED=false`), never scrape Amazon or fabricate ASINs/prices; display structured `ProductRequirement` cards (`Amazon catalogue authorization pending — suggested product requirements...`).
- **FR-4.3:** Ground all DIY, reuse, and upcycle recommendations in a curated retrieval-grounded knowledge base with source URLs/metadata; never allow LLMs to invent chemical ratios or load-bearing instructions.

### FR-5: Photo Compositing & 3D Overlay Visualization
- **FR-5.1:** Render interactive placement previews in **React + Three.js** using surface polygons, depth ordering, perspective projection, occlusion masks, and approximate shadows.
- **FR-5.2:** Label uncalibrated previews `"placement preview — scale approximate"` (and any generative concept as `"representative concept render"`).
- **FR-5.3:** Support deterministic undo/redo, move, remove, and swap without re-running SAM 3 or depth.

### FR-6: Multilingual Voice Interface
- **FR-6.1:** Support English, Hindi, Tamil, Hinglish, and Tanglish voice commands via **Groq Whisper Large V3** (`whisper-large-v3`, fallback `whisper-large-v3-turbo`).
- **FR-6.2:** Support multilingual speech synthesis via **Gemini 3.8 Flash TTS** (`gemini-3.8-flash-tts`, fallback `gemini-3.8-flash-lite-tts`), with response caching and **browser Web Speech API** as quota-safe fallback.

## 3. Non-Functional Requirements
- **NFR-1 Zero-Cost & Quota Safety:** Enforce `ROOMIQ_STRICT_FREE_TIER_ONLY=true`; track all usage in `quota_ledger`; return `HTTP 429` with a friendly message when all free routes are exhausted; never auto-upgrade to paid tiers.
- **NFR-2 Privacy & Consent:** Display a clear consent notice before sending room photos to Google Gemini Free Tier; enable Groq Zero Data Retention (`ZDR`) where configurable; redact all API keys from logs.
- **NFR-3 Cloud-First Availability:** Deployable to AWS (API Gateway + Lambda + S3 + DynamoDB + Cognito) so the app runs with the developer laptop powered off.
- **NFR-4 Modularity & Testability:** Strict Pydantic schemas between modules; every phase unit-tested with mocked/cached fixtures before minimal live API validation.

## 4. Verified Model & API Discrepancies (Phase 0 Audit)
1. **Roboflow Depth Anything V3 Small:** Unlike SAM 3 (`https://serverless.roboflow.com/sam3/concept_segment`), Depth Anything V3 (`depth-anything-v3/small`) is documented for execution inside **Roboflow Workflows** rather than a standalone global REST URL. Phase 1 must invoke a configured Roboflow Serverless Workflow URL (`ROBOFLOW_DEPTH_WORKFLOW_URL`).
2. **Amazon PA-API v5 Deprecation:** PA-API v5 is deprecated (`403 AccessDeniedException`). Replaced by **Amazon Creators API** (OAuth 2.0), gated by 10 qualifying sales in 30 days.
3. **Gemini Free Tier Quotas:** Google does not guarantee a universal fixed RPD/RPM across all projects (commonly ~5 RPM / ~20 RPD on new free projects). RoomIQ must handle `429` dynamically and fall back to Groq Qwen3.8 27B.
4. **Cloudflare Workers AI Neurons:** `@cf/qwen/qwen3.8-27b` consumes ~40,909 Neurons/1M input tokens and ~290,909 Neurons/1M output tokens against the 10,000 Neurons/day free limit. Keep prompts compact for tertiary fallback.
