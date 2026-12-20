@echo off
setlocal
cd /d "%~dp0"
echo PowerPaint V2 setup: separate Python 3.11, several GB of model files.
echo This downloads public model weights, not inference API credits.
if not exist ".venv_powerpaint\Scripts\python.exe" (
    py -3.11 -m venv .venv_powerpaint
    if errorlevel 1 goto fail
)
set "PY=.venv_powerpaint\Scripts\python.exe"
"%PY%" -m pip install --upgrade pip
if errorlevel 1 goto fail
set "DEVICE=%~1"
if "%DEVICE%"=="" set "DEVICE=auto"
if /I "%DEVICE%"=="cpu" (
    "%PY%" -m pip install torch==2.6.0 torchvision==0.21.0 --index-url https://download.pytorch.org/whl/cpu
) else (
    "%PY%" -m pip install torch==2.6.0 torchvision==0.21.0 --index-url https://download.pytorch.org/whl/cu124
)
if errorlevel 1 goto fail
"%PY%" -m pip install -r backend\requirements-powerpaint.txt
if errorlevel 1 goto fail
"%PY%" scripts\powerpaint_worker.py --prepare --device %DEVICE%
if errorlevel 1 goto fail
echo PowerPaint ready. Start RoomIQ using START_ROOMIQ.cmd.
exit /b 0
:fail
echo Setup did not complete. Do not claim PowerPaint is ready. See the first error above.
exit /b 1
