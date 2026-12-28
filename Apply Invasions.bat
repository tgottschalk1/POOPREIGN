@echo off
setlocal
cd /d "%~dp0"
"tools\.venv\Scripts\python.exe" "tools\poopreign\invasions.py" apply
if errorlevel 1 (
    echo.
    echo Invasions were not applied. Correct the reported workbook error and try again.
) else (
    echo.
    echo Invasion designs saved and compiled. The DLL loads them while idle.
    echo Drafts and disabled rows do not trigger events.
)
pause
