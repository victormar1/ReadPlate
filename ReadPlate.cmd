@echo off
setlocal
pushd "%~dp0" || exit /b 1
if not "%~1"=="" goto cli
if not exist ".desktop\Scripts\pythonw.exe" goto missing
start "" ".desktop\Scripts\pythonw.exe" -E -s "desktop.py"
popd
exit /b 0

:cli
if not defined READPLATE_WSL set "READPLATE_WSL=Ubuntu"
set READPLATE_WSL | "%SystemRoot%\System32\findstr.exe" /r /i /x "READPLATE_WSL=[a-z0-9._-][a-z0-9._-]*" >nul
if errorlevel 1 (
    echo Invalid WSL distribution name. Use letters, digits, periods, underscores or hyphens. 1>&2
    popd
    exit /b 1
)
wsl.exe -d %READPLATE_WSL% --cd "%CD%" --exec .venv/bin/python -m readplate %*
set "rc=%errorlevel%"
popd
exit /b %rc%

:missing
echo ReadPlate environment missing. See Guide.txt.
pause
popd
exit /b 1
