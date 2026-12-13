@echo off
setlocal DisableDelayedExpansion
"%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe" -NoLogo -NoProfile -File "%~dp0Prepare.ps1" -VerifyOnly
set "result=%errorlevel%"
if not "%result%"=="0" echo STOP. Do not use any old flash.xml. See README.txt.
if not defined AIR6_CI pause
exit /b %result%
