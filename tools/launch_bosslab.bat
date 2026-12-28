@echo off
rem Launch ELDEN RING NIGHTREIGN offline with the Boss Lab me3 profile (BossLab.sl2, only NightreignBossLab.dll).
setlocal
set ROOT=%~dp0..
if exist "%ROOT%\data\poopreign\native_manifest.json" (
    "%ROOT%\tools\.venv\Scripts\python.exe" "%ROOT%\tools\poopreign\validate_native_package.py"
    if errorlevel 1 exit /b 1
)
rem Start the hardware reader OUTSIDE the Steam-injected game process.
rem It waits for Nightreign and exits automatically when that process ends.
if not exist "%ROOT%\bin\ArenaPadReader.exe" (echo Missing ArenaPadReader.exe - run tools\build.bat first. & exit /b 1)
set "BOSSLAB_PAD_READER=%ROOT%\bin\ArenaPadReader.exe"
powershell -NoProfile -Command "Start-Process -FilePath $env:BOSSLAB_PAD_READER -ArgumentList '--watch' -WindowStyle Hidden"
if errorlevel 1 exit /b 1
"%ROOT%\tools\me3-0.13.0\bin\me3.exe" --crash-reporting false --profile-dir "%ROOT%\profiles" launch -g nightreign -p "%ROOT%\profiles\bosslab.me3"
