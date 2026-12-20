# Phase 9 voice grounding update

Open **http://127.0.0.1:5173/simple.html** after running SETUP_ROOMIQ.cmd (one time) and START_ROOMIQ.cmd. The classic UI is still at /. On a new extraction, copy your existing private .env into Amazon_Main before setup, if you already configured credentials. No secret is included in this ZIP. Do not reset quota markers or cache.

1. Pick a saved room, or load a new photo with matching detected scene JSON. New photo detection is an explicit consented Gemini/Roboflow action.
2. Record/upload audio or type an instruction. Click Analyze instruction. A new recording clears stale text and old selection.
3. Clear English can be parsed locally; unfamiliar and multilingual commands use the audited Groq Qwen reasoning adapter with explicit consent, free-tier and ZDR verification, separate persistent intent attempt cap, shared Groq token quota, and cache. It returns structured intent without IDs or photo input. Languages: English, Hindi, Tamil, Telugu, Kannada, Malayalam, Bengali, Hinglish and Tanglish. Interpretation may need clarification; correct the transcript if needed.
4. Position and relative references filter actual SAM 3 detections. Left/right are view-relative. Multiple matches require explicit selection. If no match or overlap makes isolation unsafe, stop. Matching pot and plant masks are linked by lower-base geometry. Review the **actual protected edit mask** in teal and confirm. No stale selection override.
5. For replacement, search by requested replacement category and constraints, not original category. Generic lamp type uses a location heuristic; verify the shown requirement. Choose a listing yourself. No prompt-only or invented replacement fallback. Title matching cannot verify actual material/dimensions/fit. Removal does not call Amazon.
6. Generate direct Cloudflare FLUX raw output. Reject wrong dimensions, mean absolute outside-mask RGB error >4, significant outside drift (>25 max-channel difference) >4%, or too little target change (<8% meaningful pixels). These conservative checks may reject plausible edits; they cannot guarantee semantic correctness, exact pixels, exact product appearance, or geometry. No cropping, compositing, or retry. Review accepted outputs manually.

## Configuration
Existing .env and provider verifications are still required for live calls. ROOMIQ_VOICE_INTENT_LIVE_ATTEMPT_LIMIT defaults to 3; set 0 to disable new semantic requests. Existing Groq verified free tier/ZDR, strict free-tier mode and quota guard are required. No extra credentials for the new adapter. English local parser and saved room preview use zero network calls. Live speech, Amazon and FLUX are separately guarded by existing settings. Do not enable unverified flags or increase caps to bypass quota.

## Exact regression example
Bedroom: “can u change the vase in the left corner to a beautiful light lamp” -> obj-vase-4 and obj-houseplant-2, 24,181 selected pixels; 26,645 editable pixels after mask expansion and protection, 0 selected overlap. Requested category floor lamp, default maximum ₹5,000 (explicit budget overrides it). No IDs or image-specific coordinates are hardcoded in production grounding.

## Scope
No new DIY functionality, AWS provisioning, live AI or Amazon calls. Full local regression and frontend checks run. Live multilingual speech/intent and actual FLUX replacement quality need a real consented smoke test. Old classic routes remain for compatibility.
