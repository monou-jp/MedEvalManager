@echo off
setlocal
cd /d "%~dp0.."
python -V >nul 2>&1
if errorlevel 1 (
  py -3 app.py --backup
) else (
  python app.py --backup
)
pause
