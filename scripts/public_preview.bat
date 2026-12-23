@echo off
setlocal
cd /d "%~dp0.."
python -V >nul 2>&1
if errorlevel 1 (
  py -3 app.py --public-demo --open
) else (
  python app.py --public-demo --open
)
pause
