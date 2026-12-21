@echo off
setlocal
pushd "%~dp0" || exit /b 1
if exist "runtime\python.exe" (
    "runtime\python.exe" -B -m snc_assistant %*
) else (
    powershell.exe -NoProfile -File "%~dp0Start.ps1" %*
)
set "status=%errorlevel%"
popd
if not "%status%"=="0" pause
exit /b %status%
