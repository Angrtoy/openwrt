@echo off
setlocal DisableDelayedExpansion
echo Air6 r4 - Windows multi-layout edition. Building the ZIP requires Python 3.10+.
python "%~dp0unpack_sp_flash.py"
set "rc=%errorlevel%"
if not "%rc%"=="0" echo Build failed. Do not use any previously generated files.
if not defined AIR6_CI pause
exit /b %rc%
