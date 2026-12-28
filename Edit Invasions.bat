@echo off
setlocal
cd /d "%~dp0"
if not exist "docs\Nightreign_Invasions.xlsx" (
    "tools\.venv\Scripts\python.exe" "tools\poopreign\invasions.py" export
    if errorlevel 1 exit /b 1
)
start "" "docs\Nightreign_Invasions.xlsx"
