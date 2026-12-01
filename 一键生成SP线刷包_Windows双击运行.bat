@echo off
chcp 65001 >nul 2>&1
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\unpack_sp_flash.ps1" %*
if errorlevel 1 (
    echo.
    echo ====================================================================
    echo  [ERROR] PowerShell exited with code %errorlevel%.
    echo  Please check the error message above before closing.
    echo ====================================================================
    pause
)
