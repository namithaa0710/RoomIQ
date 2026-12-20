# RoomIQ — API Usage & Free-Quota Ledger Policy

## Cumulative Usage Summary (Through Phase 6 DIY Live Attempt 1/2)
- **Phase 6 Cloudflare live requests:** **0** (**0** Cloudflare Neurons, **0** AWS calls)
- **Phase 3 cloud requests:** **0** (100% local NumPy + Pillow CPU processing; **0.0** credits)
- **Roboflow SAM 3 live requests:** **9** total (`0.0045` credits)
- **Roboflow Depth Anything V3 Small live requests:** **3** total (`living_room`, `bed_room`, `study_room` = **0.0009375** credits)
- **Roboflow total credits consumed:** **0.0054375 / 10.0** monthly free credits (0.054% of monthly allowance)
- **Roboflow cache hits verified:** **15** (12 SAM 3 + 3 Depth; 0 additional requests, 0.0 additional credits)
- **Google Gemini live requests:** **8** total (2 timed-out `gemini-4-hydrogen` discovery + 3 successful `gemini-3.8-flash` discovery + 1 HTTP 503 `gemini-3.8-flash` design + 1 successful `gemini-3.5-flash-lite` design + 1 HTTP 503 `gemini-3.5-flash-lite` edit; **7,512** total tokens logged)
- **Groq (`qwen/qwen3.8-27b`) live requests:** **4** total (3 Phase 5 design calls = **11,511** tokens + 1 Phase 6 DIY attempt returning validation HTTP 502 = **1,591** tokens; **13,102** total reported tokens; cache replays = **0** requests)
- **Phase 7/8 SerpApi live requests:** **3 / 3** (`2` Amazon India searches + `1` product details lookup; cache replays = **0** requests; Amazon CDN thumbnail fetches = separate non-SerpApi downloads)
- **Other providers (Cloudflare, AWS Bedrock):** **0** calls, **0** tokens, **0** audio seconds

## Verified Free-Tier Quotas & Guardrails

| Provider | Model / Endpoint | Verified Free Quota | Guardrail in RoomIQ |
|---|---|---|---|
| **Roboflow** | `sam3/concept_segment` & Depth Anything V3 Small (Workflow) | 10 credits/month (SAM3 = 0.5/1K, Depth V3 Small = 0.3125/1K) | SHA-256 cache prevents duplicate calls; tracked in `QuotaLedger` |
| **Google Gemini** | `gemini-4-hydrogen` | Free Tier (per-project; ~5 RPM / ~20 RPD typical) | 1 call/new room; dynamic 429 fallback to Groq; consent notice required |
| **Google Gemini TTS** | `gemini-3.8-flash-tts` / `gemini-3.8-flash-lite-tts` | Free Tier (`v1beta`, project-specific quota) | Cache common phrases; browser Web Speech API fallback |
| **Groq** | `qwen/qwen3.8-27b` | 10 RPM, 100 RPD, 8K TPM, 200K TPD | Primary fallback + conversational edits; ZDR enabled |
| **Groq STT** | `whisper-large-v3` / `whisper-large-v3-turbo` | 10 RPM, 100 RPD, 1,800s/hr, 7,200s/day | Tracked in `audio_seconds_today` |
| **Cloudflare Workers AI** | `@cf/qwen/qwen3.8-27b` | 10,000 Neurons/day (hard stop on Free plan) | Tertiary fallback; compact prompts |
| **AWS Bedrock** | `qwen.qwen3-vl-235b-a22b-instruct` (`ap-southeast-2`) | **Not recurring-free** (~$0.5459/M in, $2.7398/M out) | Blocked when `ROOMIQ_STRICT_FREE_TIER_ONLY=true` |
| **Amazon Creators API** | OAuth 2.0 Creators API | Requires Associates + 10 qualifying sales/30d | Disabled by default (`AMAZON_CREATORS_ENABLED=false`) |

## Phase 8 offline refinement
0 external AI calls, 0 SerpApi calls, 0 Amazon CDN downloads, 0 AWS calls.
Existing cache and quota/attempt records retained without resetting limits.

## Phase 8R
No external AI, SerpApi, Amazon image downloads or AWS requests made in this
implementation/testing session. Original persistent attempt limits and ledgers
unchanged. Historic Phase 8 bedroom and benchmark artifacts included as
provided; their machine-local cache and new attempt records are not available
in this archive. Do not treat the older included cache as authoritative when
merging into the existing laptop project.

## Phase 8R.1
0 external model, catalog, CDN or AWS requests. Saved examples and editor
prepare endpoint perform only local rasterization and image validation.
Live detection remains explicit and uses the existing quota/cache guards.

## Phase 8R.2
Zero external AI/provider/catalog/CDN/AWS calls. Local model setup requires
one explicit public ONNX weight download and Python dependency installation.
Local inference uses no API credits and is never automatically dispatched to
cloud providers. Existing quota/attempt history untouched.

## Phase 8R.2B
0 external inference or catalog calls; 0 AWS resources. Model download and
local smoke inference are explicit user-run setup steps. No automatic paid
fallback or cache/quota resets.

## Phase 8R3
Integrated Cloudflare FLUX 2 Klein 4B. New external provider calls: 0.
New credits or neurons consumed: 0. Existing quota ledger and attempt markers
preserved; separate new FLUX attempt cap defaults to 0. Historical standalone
test reports retained under test_results/phase_8r3_flux_prior; their usage
is not booked a second time into the existing ledger. Operator must verify
account-wide remaining daily headroom (including those standalone calls).
Cloudflare reasoning and FLUX share the legacy cloudflare_qwen ledger bucket.
Model estimate: ceil(5.37 * input tiles + 26.05 * output tiles), tile=512px.
See https://developers.cloudflare.com/workers-ai/platform/pricing/ .
No paid fallback, no retries, no AWS deployment. Live validation pending.


## Phase 9 usage

0 live AI or Amazon requests, 0 AWS operations/provisioned resources. New voice endpoints are opt-in. Groq STT reserves bounded actual WAV duration (minimum 10 seconds); Gemini TTS request cap; Polly request and character cap; separate persistent archive/read caps. Cached speech uses zero new inference. All new live flags default off. See PHASE9_GUIDE.md.

- **Local validation (2026-12-20):** **0** new live Phase 9 STT/TTS/AWS archive requests executed; **0** AWS resources provisioned; existing caches, quota ledger, and attempt markers preserved.
- **Interactive Voice Chat validation (2026-12-20):** **0** new live Groq intent/STT, SerpApi, Cloudflare FLUX, or AWS DynamoDB/S3 calls executed; all caches, quota ledgers, and attempt markers preserved.
- **Live Bedroom Voice Chat validation (2026-12-20):** **1** SerpApi search, **1** Amazon CDN image fetch, **1** Cloudflare FLUX.2 Klein render (rejected by `quality_gate` for outside-mask drift; output cached); **0** Groq calls, **0** AWS calls.
- **Conversational Designer offline validation (2026-12-20):** **0** new live Groq, SerpApi, Cloudflare, or AWS calls executed; all caches, quota ledgers, and attempt markers preserved.
- **Conversational Designer live validation (2026-12-20):** **4** live Groq Qwen calls (`3` Study room English turns + `1` Tanglish turn; `1` additional turn hit HTTP 429, `1` turn replayed from cache); **0** new SerpApi calls (hit local `10/10` cap), **0** new Cloudflare FLUX calls, **0** AWS calls. All caches, quota ledgers, and attempt markers preserved.
- **Conversational Designer live search re-run (2026-12-20, after user-approved cap update):** **5** live Groq Qwen calls (`obj-desk-1` disambiguation, chair match, bookshelf lock + ₹10,000 budget, confirm plan, `"Show me cheaper alternatives."`), **2** live SerpApi searches (`obj-desk-1` + `obj-office chair-1`, 15 eligible listings); **0** Cloudflare FLUX calls, **0** AWS calls.

## Phase 9 grounding
No live provider or AWS calls in this update. Added local intent resolution, protected mask confirmation, requested Amazon category selection, one optional capped multilingual Groq intent call (mocked), and raw FLUX output quality checks. Existing attempt markers preserved.

## Interactive conversation usage
No live AI/Amazon/AWS operations or provisioning performed for this update. Local grammar and choice buttons are zero-call. Contextual Groq uses shared persistent voice-intent cap, ledger and cache; search/render retain existing verified opt-in guards. Optional checkpoint reads/writes require separate consent and verified AWS configuration, use existing bounded archive/history caps.

## Phase 9 final conversational designer
No live Groq, SerpApi, Cloudflare, vision or AWS calls made in this update. New /voice/designer/chat uses audited Groq Qwen with shared voice attempt markers, cache namespace design_agent_v1, strict free-tier/ZDR checks and rolling/daily caps. No photo/audio sent to reasoning model. Natural-language approvals and UI controls invoke existing guarded catalog/FLUX paths only after state checks. Batch render uses at most four references and same shared Neuron/attempt guards. Private checkpoint uses existing AWS verified archive/read caps. Existing quota ledgers and markers preserved. No automatic retries, purchases, or AWS provisioning.

## Public studio usage policy
RoomIQ no longer enforces local AI request, token, audio, credit, Neuron or
attempt quotas in the running application. Groq, Gemini, Roboflow, Cloudflare,
voice and catalog adapters still record usage where supported and reuse cached
results. Existing ledgers and attempt history are retained. Provider-side
account quotas, model input/output constraints, consent and credential
verification continue to apply. Authentication codes and session security
retain expiry and retry protections. No successful live inference, catalog, AWS or email delivery operations were
performed. A legacy SAM3 quota test reached Roboflow with a fake credential and
received HTTP 401. The test now explicitly uses a mock transport.

## Production audit live validation
The user explicitly approved live provider testing on the included bedroom
sample only. Three reasoning requests verified English, Tamil and Hindi.
Two room analysis attempts included one successful Gemini discovery request
and two Roboflow segmentation requests. One SerpApi search returned eight
eligible real historical-at-test-time listings; a selected public Amazon
thumbnail was used for the replacement preview. Two live Cloudflare renders
produced removal and replacement images. Gemini speech requests initially
exposed a WAV format mismatch and spoken instruction prefix; after correction
the final generated phrase was transcribed exactly by Groq. All provider
consumption was recorded in the configured ledger where supported. No personal
room photos, user emails or live AWS resources were used. See
test_results/production/reference_live_results.json for final sample results.


## Authentication delivery verification

The live local authentication test submitted three OTP email messages through configured Gmail SMTP as RoomIQ <verify.roomiq@gmail.com>. Gmail accepted all three sends. Mailbox receipt awaits user confirmation. Registration, resend and recovery used an isolated account database. AWS authentication was tested without provisioning resources.

## Conversational approval fix

Standalone confirmations now use the current reviewed stage without another reasoning request. Regression tests used simulated catalog and reasoning responses. No live provider requests were made.
