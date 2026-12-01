@echo off
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\unpack_sp_flash.ps1" %*
