@echo off
setlocal
cd /d "%~dp0"
set "ROOMIQ_PYTHON=.venv\Scripts\python.exe"
if exist "%ROOMIQ_PYTHON%" (
  "%ROOMIQ_PYTHON%" -c "import uvicorn" >nul 2>&1
  if errorlevel 1 set "ROOMIQ_PYTHON=.venv-local\Scripts\python.exe"
) else (
  set "ROOMIQ_PYTHON=.venv-local\Scripts\python.exe"
)
if not exist "%ROOMIQ_PYTHON%" (
  echo Python environment missing. Follow README.md setup first.
  pause
  exit /b 1
)
if not exist "frontend\node_modules\vite\bin\vite.js" (
  echo Frontend dependencies missing. Run npm.cmd ci inside frontend first.
  pause
  exit /b 1
)
start "RoomIQ backend" cmd /k "%ROOMIQ_PYTHON% -m uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8000"
start "RoomIQ frontend" /d "%~dp0frontend" cmd /k "npm.cmd run dev"
echo Open http://127.0.0.1:5173 for RoomIQ.
echo Configure Gmail SMTP in .env for registration and password recovery.
