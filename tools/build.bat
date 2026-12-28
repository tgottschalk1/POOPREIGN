@echo off
rem Nightreign Boss Lab build: CMake inside the VS 2026 x64 developer environment (vcpkg static deps).
setlocal
tasklist /FI "IMAGENAME eq nightreign.exe" /FO CSV /NH 2>nul | findstr /I /C:"nightreign.exe" >nul
if not errorlevel 1 (echo [build] Nightreign is running. Close it before building/installing the DLL. & exit /b 1)
call "C:\Program Files\Microsoft Visual Studio\18\Community\Common7\Tools\VsDevCmd.bat" -arch=x64 -host_arch=x64 >nul || (echo [build] VsDevCmd failed & exit /b 1)
cd /d "%~dp0.."
cmake --preset x64 || (echo [build] configure FAILED & exit /b 1)
cmake --build --preset release || (echo [build] build FAILED & exit /b 1)
echo [build] OK
