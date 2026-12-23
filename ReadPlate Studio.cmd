@echo off
setlocal
pushd "%~dp0" || exit /b 1
if not exist ".desktop\Scripts\python.exe" (
    echo Install ReadPlate first. See docs\installation.md.
    pause
    exit /b 1
)
".desktop\Scripts\python.exe" -E -s -B -X utf8 -m studio.webhost
set "rc=%errorlevel%"
popd
if not "%rc%"=="0" pause
exit /b %rc%
