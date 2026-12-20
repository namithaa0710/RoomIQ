# Phase 8R.2B — prompt-controlled object removal
## Architecture and scope
Canonical room image -> SAM 3 selected polygons -> protected-overlap mask and
bounded dilation -> square context crop -> PowerPaint V2 / SD1.5 -> composite
only inside mask -> before / reconstructed room preview.
This does not add arbitrary products or guarantee the actual hidden geometry.
A new photo needs its own segmented RoomScene. The saved examples need no vision
calls. Background prompts are category rules, not additional LLM inference.
The user can enter the intended background and choose text-guided mode.
The transparent boundary masks preserve all unselected pixels exactly in the
canonical image; shadows outside the mask may persist. If a result is inaccurate,
change the selection, expansion or prompt, or try a different seed.
## Model
IOPaint 1.6.0 integrates Sanster/PowerPaint_v2 (BrushNet) and an SD1.5-compatible
base. The repackaged V2 is intentionally chosen instead of the differently
structured V2-1 release, which is not supported by the chosen adapter.
There is no silent switch to LaMa or any other model. The IOPaint source is
archived; the separate Python environment avoids its old dependencies
conflicting with RoomIQ. Setup downloads public weights only, then runs
a 512 px synthetic smoke test; only on success is ready.json written.
No weights or virtual environments are bundled.
Sources:
- https://github.com/Sanster/IOPaint/blob/main/iopaint/model/power_paint/power_paint_v2.py
- https://huggingface.co/Sanster/PowerPaint_v2
- https://huggingface.co/stable-diffusion-v1-5/stable-diffusion-v1-5
Check upstream applicable model licenses before redistribution or commercial
deployment: the repack's model card does not supply explicit license metadata.
The SD1.5 model has CreativeML Open RAIL-M terms.
## Windows setup
Use normal README instructions for backend/frontend, then install Python 3.11
if needed (py -3.11 --version). Run SETUP_POWERPAINT.cmd. Allow several GB of
disk space and RAM; actual minimum hardware has not been measured here.
Use SETUP_POWERPAINT.cmd cpu only if needed. CPU mode is not guaranteed to be
fast; a small GPU can still run out of memory with offload. No AWS account or
API key is required for saved examples.
## Acceptance
1. Run backend pytest and frontend build.
2. Run scripts/validate_phase8r2b.py with no arguments (mask-only offline).
3. Run once with --infer --room bed_room (blanket). Inspect mask and output in
   test_results/phase_8r2b. Check that bed stays a bed, blanket no longer shows,
   and there are no seams or distorted visible objects. Not yet validated.
4. Compare sofa and chair only after approving blanket result. Do not call
   remote segmentation or shopping APIs for these saved scenes.
5. Run UI using START_ROOMIQ.cmd. The model status must be ready. If setup fails,
   report the error; do not bypass the marker. Repeat with another seed or
   --task text-guided --prompt "smooth existing beige mattress with natural fabric"
   only when useful. Cache keys include model fingerprint, mask, input, task,
   resolution, seed, steps and prompts.
## AWS direction (not deployed)
Keep the web/backend and persistence services on AWS (S3 for private images and
artifacts, DynamoDB for jobs/history, SQS for asynchronous render requests).
The inference worker can be containerized on an eligible GPU compute service
when the account allows it; do not assume GPU availability or free credit
eligibility. A Lambda-only diffusion runtime is not planned. No AWS resources
were created; no billable deployment or plan upgrade is authorized by this ZIP.
