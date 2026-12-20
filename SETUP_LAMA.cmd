@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo Create the project Python environment first using README.md.
  pause
  exit /b 1
)
echo Installing local ONNX Runtime and downloading approximately 208 MB of public model weights.
.venv\Scripts\python.exe -m pip install "onnxruntime>=1.20,<2"
if errorlevel 1 goto fail
.venv\Scripts\python.exe scripts\install_lama.py
if errorlevel 1 goto fail
echo Setup complete. Start or restart RoomIQ.
pause
exit /b 0
:fail
echo Setup failed. Read the error above. No AI API calls were made.
pause
exit /b 1
