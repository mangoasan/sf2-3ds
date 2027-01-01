@echo off
cd /d "%~dp0"
set PYTHONUTF8=1
set PYTHONIOENCODING=utf-8
if exist "%~dp0python\python.exe" (
    "%~dp0python\python.exe" sf2_extractor.py
    if errorlevel 1 pause
    exit /b %errorlevel%
)
where python >nul 2>&1
if errorlevel 1 (
    echo Python 3 is required. Download from https://www.python.org/downloads/
    pause
    exit /b 1
)
python -c "import PIL, unicorn, elftools" >nul 2>&1
if errorlevel 1 (
    echo First-time setup: installing required Python packages automatically...
    python -m pip install --disable-pip-version-check -r requirements.txt
)
python sf2_extractor.py
if errorlevel 1 pause
