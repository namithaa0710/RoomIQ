# RoomIQ — Interactive Voice Studio

## Run
Extract this complete Amazon_Main folder. Copy your existing private .env into this new folder, but keep the included .roomiq_cache and quota markers from the prior validated project. Run SETUP_ROOMIQ.cmd once if needed, then START_ROOMIQ.cmd. Open http://127.0.0.1:5173/simple.html. Classic interface at / still works.

## Try without spending credits
1. Choose Bedroom (or Living room / Study room). Leave live consent off.
2. Send: Replace the vase with a lamp.
3. The assistant shows candidate locations. Reply: The one in the left corner. The bed-room fixture resolves to the actual left vase and linked plant; confirm visually.
4. Reply Floor lamp, Modern, Black, 2000. These can also be entered in one reply. Each question can be answered by a suggested chip, typed text, or recorded/uploaded audio after reviewing transcription.
5. The reviewed plan shows the selected mask, requested product category, attributes and maximum INR budget. Search is separate; without live consent, only a fresh cached catalog result can be returned.
6. With credentials, verified free-tier flags, remaining quota and explicit live consent: confirm search. Compare the actual eligible Amazon listings, choose a listing by card/number or ask for cheaper or different alternatives. Changing the request discards previous catalog choices and approvals. No substitute is invented.
7. Confirm the exact listing and target before rendering. No purchase is performed. Direct FLUX output is checked against the original room for substantial outside-mask drift and change inside the target; it can be rejected. Quality, product fidelity, dimensions and physical fit still require visual verification.

## Conversation behavior
- One existing-object removal/replacement per plan; ambiguous or unsupported instructions trigger clarification rather than automatic execution.
- The server holds room-bound, owner-scoped, revision-checked sessions for one hour of inactivity (up to 64 sessions). Refreshing/restarting loses unsaved active conversation. Use New chat to reset; refinements use the original photo.
- Local strict English grammar, common regional answers and clickable choices avoid any Groq reasoning request. Unrecognized/multilingual replies can use context-aware Qwen through the existing Groq quota/cache/live/consent guards. Qwen only extracts intent; server geometry selects actual object IDs. Regional question templates accompany English product/target details. Full voice interpretation/TTS quality varies by provider.
- Multi-turn Groq requests share the existing persistent voice-intent cap (ROOMIQ_VOICE_INTENT_LIVE_ATTEMPT_LIMIT), default 3. Each unknown reply can consume one call, and no retries are automatic. If quota expires, use the deterministic English choices or rephrase. Do not reset quota markers.
- Search is explicit, cache-first, and uses the previous catalog safeguards; subjective styles inform the search query, hard attributes are checked against titles, no verified fit claim. A listing may still be visually inappropriate, so inspect before rendering.
- Type “cheaper” to revise the price cap, or give a new budget. Product number or “cheapest” selects only a returned listing. Review confirmation before render.

## Optional DynamoDB checkpoint
No cloud setup required for session memory. For persistent private checkpoints, existing verified AWS settings ROOMIQ_VOICE_AWS_ARCHIVE_VERIFIED, ROOMIQ_VOICE_ARCHIVE_LIMIT, AWS_VOICE_TABLE, and AWS_REGION must be configured. Table requires string partition key pk and sort key sk, TTL attribute expires_at, encryption, and owner-scoped least-privilege access. Existing local trusted owner/authentication restrictions apply. Do not use publicly exposed unauthenticated deployment. Check current free-tier/credit allowance before enabling. No AWS resources are created by this project.

Explicitly tick the separate checkpoint consent, save, keep the returned ID. In a new chat with the identical original room and segmentation, enter ID and Restore checkpoint. Seven-day expiration; no image/audio or active approval/catalog results are stored. Restored plans must be re-confirmed before search/render. AWS save/read use existing bounded persistent archive/history caps. No state writes or reads automatically occur.

## Validation scope
The tests use real cached segmentation geometry, mocked Groq/Amazon/FLUX and mocked DynamoDB. They check sequential clarification, grouped left target, preference retention, budget and product filters, explicit confirmations, invalid/stale/room-mismatched operations and cache reuse. No actual model calls, paid service calls, or AWS provisioning were performed. Live provider outputs still require a consented smoke test. Browser microphone and interactive browser layout were not verified in this environment (Chromium executable missing); both frontend production entrypoints build.
