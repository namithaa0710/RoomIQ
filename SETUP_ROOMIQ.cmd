@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
    python -m venv .venv || goto fail
)
.venv\Scripts\python.exe -m pip install -r backend\requirements-dev.txt || goto fail
if not exist ".env" copy ".env.example" ".env" >nul
pushd frontend
call npm.cmd ci || goto fail
call npm.cmd run build || goto fail
popd
echo Setup complete. Run START_ROOMIQ.cmd.
pause
exit /b 0
:fail
echo Setup failed. Check Python 3.12 and Node.js installation.
pause
exit /b 1
