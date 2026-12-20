ROOMIQ — PROFESSIONAL UI UPDATE
Your interior companion

INSTALLATION (Windows PowerShell)
1. Stop the frontend. Back up your existing frontend folder.
2. Extract this ZIP directly into the existing Amazon_Main folder, accepting
   overwrite for the matching filenames. Do not replace the entire project.
3. Keep your existing .env, backend, cache and Python environment.
   This update is based on Phase9 Final Shareable + the earlier Three Feature
   Update (continue editing, automatic transcription, listen to replies).
   The earlier backend /api/v1/voice/designer/continue endpoint must be installed.
4. From Amazon_Main, start the backend if not already running:
   .\.venv\Scripts\python.exe -m uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8000
5. In another terminal, from Amazon_Main:
   cd frontend
   npm.cmd run dev
6. Open http://127.0.0.1:5173/ (the old /simple.html URL works too).
   No new npm or Python dependencies are introduced.

CHANGED FILES
frontend/index.html
frontend/simple.html
frontend/classic.html (new, developer-only interface)
frontend/vite.config.js
frontend/src/App.jsx
frontend/src/SimpleApp.jsx
frontend/src/SimpleApp.css
frontend/src/assets/roomiq-logo.webp
frontend/src/assets/living_room.jpeg
frontend/src/assets/bed_room.jpeg
frontend/src/assets/study_room.jpeg

USER FLOW
Welcome/logo and language choice > Start designing (one general privacy
notice) > take/upload a photo or select a sample > chat/record/stop >
review proposed changes > choose products > create preview > continue from
the edited image or start another room. Audio appears under AI responses.
The camera input requests the rear camera on supported mobile browsers.
A desktop browser may instead offer a file picker. Uploaded photos are
normalized to JPEG, maximum 1600px on the longest side, to reduce upload size.
Continued edits use the exact prior generated image, not the original.
Actual image fidelity, detection and TTS still depend on the existing models.

PRIVACY AND SAFETY
Provider-specific approval checkboxes are replaced by a one-time general
privacy acknowledgement per browser session. Users can inspect the
provider details and revoke the UI consent using Privacy & reset. Device
camera/microphone permission prompts are controlled by the browser.
The existing backend quota/verification checks are not bypassed. Product
selection and preview creation still require the user's explicit actions.
Privacy reset clears the current frontend session; it does not delete
existing backend caches or cloud provider data.

AWS DEPLOYMENT
npm.cmd run build (in frontend) generates frontend/dist.
Use HTTPS (camera/microphone access depends on the browser), and send /api
requests to the existing backend via the same origin or reverse proxy.
The Vite development proxy is not a production API proxy. Configure
authentication, request limits, CORS and private backend storage before
public deployment. Do not expose classic.html or its developer controls
publicly; restrict it or exclude it from the deployment. Do not publish
.env or API secrets. No AWS resources are created by this patch.

The interface text is English; the existing language picker and multilingual
conversation/transcription/reply speech flow remain in place.
