# Phase 8R3 — Cloudflare FLUX full-frame room editor

## What changed
- Default RoomEditor now uses Cloudflare FLUX.2 Klein 4B
  (`@cf/black-forest-labs/flux-2-klein-4b`) for removal or replacement.
- Click/select an existing object, preview the verified SAM 3 mask, then remove
  or choose one replacement. Replacement can use a user-uploaded product photo
  or a selected Amazon India search result from the existing SerpApi catalog.
  Searches are category/budget filtered and live requests are explicit.
- Room + binary mask, and optional product reference, are sent as multipart
  input_image_0/1/2. Entire references are scaled to at most 510 pixels per
  side (room and mask remain aligned). Requested output is the canonical
  room size (up to 1280px); the returned bytes are retained exactly.
- No generated-output crop, resize, paste, blending or postprocessing.
  Only the original room is displayed behind the selection canvas; the
  result section presents the direct provider output, not a composite.
- Prior local PowerPaint/LaMa source and tests retained for history and
  compatibility, but not invoked by the default edit UI. No model/GPU setup.
- Actual hidden geometry, exact product identity, physical fit and unchanged
  outside-mask pixels are not guaranteed. Mask is a visual reference, not a
  dedicated native inpainting argument. Dimensions and pixel difference are
  reported honestly when measurable. Highly overlapping detections may yield
  partial masks; review the mask and select carefully.

## Setup (Windows PowerShell)
Extract to a new folder, not on top of your original. Keep original local
credentials and any newer caches/attempt records; never delete attempt markers
to bypass limits. In project root:

    python -m venv .venv
    .\.venv\Scripts\python.exe -m pip install -r backend\requirements-dev.txt
    Copy-Item .env.example .env
    .\.venv\Scripts\python.exe -m pytest -q
    cd frontend
    npm.cmd ci
    npm.cmd run build
    npm.cmd run test:editor
    cd ..
    .\START_ROOMIQ.cmd

If python is not 3.12, use your installed Python 3.12 interpreter.
Open http://127.0.0.1:5173 . Use Bedroom -> select blanket -> Preview edit mask.
Saved rooms and mask previews work without credentials. Live generation is
blocked by default, and an empty cache returns a clear error.

## Explicitly authorized one-call validation
Use your own authorized Cloudflare credentials locally in .env.
Confirm actual Workers Free plan, model availability and current remaining daily
Neurons in the dashboard. Set only after verification:
    CLOUDFLARE_ACCOUNT_ID=<your account id>
    CLOUDFLARE_API_TOKEN=<your token>
    ROOMIQ_STRICT_FREE_TIER_ONLY=true
    ROOMIQ_FLUX_FREE_TIER_VERIFIED=true
    ROOMIQ_FLUX_LIVE_ATTEMPT_LIMIT=1
    ROOMIQ_CLOUDFLARE_VERIFIED_REMAINING_NEURONS=<verified integer headroom>

Current Cloudflare pricing: 5.37 neurons/input 512px tile and 26.05
neurons/output 512px tile. Estimates rounded up, not actual provider usage.
The existing cloudflare_qwen ledger bucket is shared with reasoning, not a
separate quota. The new persistent flux_live_attempts markers are separate
from phase6 markers, and all existing standalone benchmark locks are retained
in test_results. Headroom must account for standalone/external calls as
well. Use one backend process (no multi-worker deployment); the shared async
lock is process-local. Local estimates/caps are not a billing guarantee.
Do not enable a paid plan or provision AWS resources.

Restart backend, open saved bedroom, select blanket, inspect white selection.
Select Remove OR upload a product photo for replacement. Tick explicit
Cloudflare data consent and one-call permission. Click Generate once. Renders
are cache-first; identical source, mask, seed, model, prompt and product
reference replay without network. A failed attempt is still reserved, with
no retry. Allow another slot only after explicit approval.

For Amazon integration, choose Amazon mode and search (cache-only by default).
Enable existing SerpApi settings and separate search permission only if
approved and quota verified. Catalog snapshots expire after one hour.
Select an actual listing; image CDN downloads require both server
ROOMIQ_CATALOG_IMAGE_FETCH permission and separate UI permission. Only one
reference is fetched. The product photo upload route works without SerpApi.
Use the same selected listing and search while its snapshot is fresh to replay.
Price and physical fit remain unverified.

## Previous live evidence, not new integrated runs
test_results/phase_8r3_flux_prior contains the supplied five standalone
Cloudflare benchmark result folders, including original report and locks.
The prior blanket removal and product replacement both requested 1280x853
and received 1280x848. Their JPEG outputs were losslessly encoded as PNG
by that standalone script. The integrated adapter instead returns raw
provider image bytes, including actual MIME type. No automatic reuse as
new cache entries, because the dynamic prompt/mask keys differ.

## API
GET /api/v1/editor/flux/status
POST /api/v1/editor/flux/search (selection + example or photo and scene,
budget/style, allow_live)
POST /api/v1/editor/flux/render (same sources, product_file OR asin OR neither,
allow_live, cloudflare_consent, allow_image_fetch).
Existing APIs are preserved. Frontend renders the actual returned image MIME.
No 3D generation/drag editor or AWS deployment in this phase.
