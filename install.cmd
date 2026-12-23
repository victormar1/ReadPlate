@echo off
setlocal
pushd "%~dp0" || exit /b 1
py -3.13 -I -B -X utf8 tools\install.py
set "rc=%errorlevel%"
if not "%rc%"=="0" echo Installation failed. See docs\installation.md
popd
if /I not "%~1"=="--quiet" pause
exit /b %rc%
