@echo off
setlocal EnableExtensions DisableDelayedExpansion
pushd "%~dp0" || exit /b 1
if "%~1"=="" goto menu
if "%~1"=="1" goto factory
if "%~1"=="2" goto wrt
if "%~1"=="3" goto openwrt
if "%~1"=="4" goto airos
if "%~1"=="5" goto single
if /i not "%~x1"==".xml" goto fail
"%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe" -NoProfile -File "%~dp0Match.ps1" "%~f1"
if errorlevel 16 goto fail
if errorlevel 15 goto single
if errorlevel 14 goto airos
if errorlevel 13 goto openwrt
if errorlevel 12 goto wrt
if errorlevel 11 goto factory
goto fail

:menu
echo.
echo    Air6 OpenWrt r4   /   SP Flash Tool V6   /   Offline
echo.
echo    Choose the CURRENT layout. See README.txt for details.
echo    Or drag your original scatter XML onto Start.cmd.
echo.
echo    1   Factory   512 MiB   fh_data       dual
echo    2   39Wrt     512 MiB   39wrt_info    dual
echo    3   OpenWrt   128 MiB   user_data 128 MiB
echo    4   AirOS     128 MiB   user_data  32 MiB
echo    5   Single    512 MiB   air6_b_data
echo    Q   Quit
echo.
choice /c 12345Q /n /m "Select [1-5/Q] "
if errorlevel 7 goto fail
if errorlevel 6 exit /b 0
if errorlevel 5 goto single
if errorlevel 4 goto airos
if errorlevel 3 goto openwrt
if errorlevel 2 goto wrt
if errorlevel 1 goto factory
goto fail

:factory
set "model=Factory"
set "layer=dual512"
goto build
:wrt
set "model=39Wrt"
set "layer=dual512"
goto build
:openwrt
set "model=OpenWrt"
set "layer=dual128"
goto build
:airos
set "model=AirOS"
set "layer=dual128"
goto build
:single
set "model=Single"
set "layer=single512"

:build
ver >nul
echo Preparing %model% files locally. No device is connected by this script.
set "out=Air6-%model%"
if not exist "%out%\download_agent\" mkdir "%out%\download_agent" || goto fail
if exist "%out%\download_agent\flash.xml" del /q "%out%\download_agent\flash.xml" || goto fail
copy /y /b "files\system.bin"+"files\%layer%.bin" "%out%\rootfs.img" >nul || goto fail
if "%model%"=="Single" goto bootB
copy /y /b "files\boot_a.img" "%out%\boot_a.img" >nul || goto fail
:bootB
copy /y /b "files\boot_b.img" "%out%\boot_b.img" >nul || goto fail
copy /y /b "files\%model%\scatter.in" "%out%\MT6990_openwrt_scatter.xml" >nul || goto fail
copy /y /b "files\flash.xsd" "%out%\download_agent\flash.xsd" >nul || goto fail
if exist "DA_BR.bin" copy /y /b "DA_BR.bin" "%out%\download_agent\DA_BR.bin" >nul || goto fail
copy /y /b "files\%model%\flash.in" "%out%\download_agent\flash.xml" >nul || goto fail
echo.
if not exist "%out%\download_agent\DA_BR.bin" echo Add the matching authorized DA_BR.bin to %out%\download_agent\
echo Open %out%\download_agent\flash.xml in SP Flash Tool V6.
echo Download Only. Flashing will replace your system settings.
if not defined AIR6_CI pause
popd
exit /b 0

:fail
echo Cannot prepare files. Check extraction, free space and layout. See README.txt.
if not defined AIR6_CI pause
popd
exit /b 1
