@echo off
setlocal
cd /d "%~dp0"

if not exist ".venv\Scripts\activate.bat" (
    echo Missing .venv — create it with: python -m venv .venv
    echo Then: .venv\Scripts\activate.bat ^&^& pip install -r requirements.txt
    exit /b 1
)

call .venv\Scripts\activate.bat
python -m sendtraffic

endlocal
