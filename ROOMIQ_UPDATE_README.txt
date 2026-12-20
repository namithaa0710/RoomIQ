RoomIQ Phase 9 — three-feature targeted update
Base: RoomIQ_Phase9_Final_Shareable.zip / Amazon_Main

Copy these two files into your existing Amazon_Main folder, replacing the matching files:
  backend/app/api/design_agent_routes.py
  frontend/src/SimpleApp.jsx

Optional offline test:
  tests/integration/test_designer_continue.py
No .env, cached results, dependency changes or model changes are included.

Restart your backend and frontend (Ctrl+C in their respective terminals).
From Amazon_Main, run:
  .\.venv\Scripts\python.exe -m uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8000
In a separate terminal from Amazon_Main:
  cd frontend
  npm.cmd run dev
Open http://127.0.0.1:5173/simple.html

TEST
1. Make and approve a room edit as before. After the generated room appears choose Continue changing this room or Start new chat.
2. Continue requires the existing vision consent checkbox. It uses the exact generated image bytes, re-detects the room with existing Gemini + Roboflow, and retains the chat and its preferences. Old masks, old IDs and product approvals are discarded. Fresh detection may use quota; if unsuccessful the completed image is retained. Start new chat clears the image selection and conversation. The existing in-memory session expires after one hour of inactivity; browser refresh does not restore the edited-image session automatically.
3. Enable the existing speech/vision consent checkbox. Select Tamil or leave English for automatic detection. Record mic, speak, then Stop. The transcript automatically appears in the message box without a Transcribe button. Check the text and click Send message. Whisper accuracy depends on speech and language; Tamil selection supplies a Tamil hint. Mixed modes use auto detection.
4. Click Listen below an AI response. A matching installed local voice plays directly. If no matching voice exists, the existing configured speech service is used only after explicit confirmation for cloud requests. Existing optional advanced speech controls remain available. If no service is configured, a clear error appears. Amazon Polly is limited to EN/HI in this project; Tamil requires a Tamil system voice, preconfigured Gemini TTS with verified free access, or enabled eSpeak NG.
   Optional Gemini TTS settings in your existing .env, only after confirming the selected model has free access:
     ROOMIQ_TTS_FREE_VERIFIED=true
     ROOMIQ_TTS_LIVE_ATTEMPT_LIMIT=3
   Do not change any model or quota flags otherwise. Microphone access needs localhost or HTTPS in deployment.

Offline test from Amazon_Main:
  .\.venv\Scripts\python.exe -m pytest tests/integration/test_designer_continue.py -q
Build from frontend:
  npm.cmd run build

Validation performed here: continuation integration test passed; 7 existing editor geometry tests passed; native-script detection and byte reconstruction checks passed. The full frontend build/i18n test and full pytest suite were not run successfully here because dependencies are missing. No live AI, voice or product calls were made. Live acceptance testing on your machine is still required.
