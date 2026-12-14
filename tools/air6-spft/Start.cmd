@echo off
setlocal EnableExtensions DisableDelayedExpansion
pushd "%~dp0" || exit /b 1
if "%~1"=="" goto menu
if "%~1"=="1" goto factory
if "%~1"=="2" goto wrt
if "%~1"=="3" goto openwrt
if "%~1"=="4" goto airos
if "%~1"=="5" goto single
if "%~1"=="6" goto stock43
if /i not "%~x1"==".xml" goto fail
"%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe" -NoProfile -File "%~dp0Match.ps1" "%~f1"
if errorlevel 17 goto fail
if errorlevel 16 goto stock43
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
echo    RC5 overwrites system, modem firmware and user_data. Back up first.
echo    Check your GPT with Check.html. Stock does NOT always mean option 1.
echo    Or drag your original scatter XML onto Start.cmd.
echo.
echo    1   Factory   512 MiB   fh_data       dual
echo    2   39Wrt     512 MiB   39wrt_info    dual
echo    3   OpenWrt   128 MiB   user_data 128 MiB
echo    4   AirOS     128 MiB   user_data  32 MiB
echo    5   Single    512 MiB   air6_b_data
echo    6   Stock43   128 MiB   user_data 0xBD4F0000 (A775)
echo    D   Install MediaTek USB driver (first use)
echo    R   Install Visual C++ runtime for SP Flash Tool
echo    Q   Quit
echo.
choice /c 123456DRQ /n /m "Select [1-6/D/R/Q] "
if errorlevel 10 goto fail
if errorlevel 9 goto quit
if errorlevel 8 goto runtime
if errorlevel 7 goto driver
if errorlevel 6 goto stock43
if errorlevel 5 goto single
if errorlevel 4 goto airos
if errorlevel 3 goto openwrt
if errorlevel 2 goto wrt
if errorlevel 1 goto factory
goto fail

:driver
start "" /wait "%CD%\SPFlashTool\Driver.exe"
if errorlevel 1 echo Check the driver setup result before using USB.
goto menu

:runtime
start "" /wait "%CD%\SPFlashTool\VC_redist.x86.exe"
goto menu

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
:stock43
set "model=Stock43"
set "layer=dual128"
goto build
:single
set "model=Single"
set "layer=single512"

:build
ver >nul
set "capacity=1536"
if "%model%"=="Stock43" set "capacity=3028"
if "%model%"=="AirOS" set "capacity=32"
if "%model%"=="OpenWrt" set "capacity=128"
echo Preparing %model% files locally. No device is connected by this script.
set "out=Air6-%model%"
if not exist "%out%\download_agent\" mkdir "%out%\download_agent" || goto fail
if exist "%out%\download_agent\flash.xml" del /q "%out%\download_agent\flash.xml" || goto fail
copy /y /b "files\system.bin"+"files\%layer%.bin" "%out%\rootfs.img" >nul || goto fail
if "%model%"=="Single" goto bootB
copy /y /b "files\boot_a.img" "%out%\boot_a.img" >nul || goto fail
:bootB
copy /y /b "files\boot_b.img" "%out%\boot_b.img" >nul || goto fail
for %%F in (@FIRMWARE@) do (
    copy /y /b "files\firmware\%%F" "%out%\%%F" >nul || goto fail
)
copy /y /b "files\data%capacity%.img" "%out%\user_data.img" >nul || goto fail
copy /y /b "files\%model%\scatter.in" "%out%\MT6990_openwrt_scatter.xml" >nul || goto fail
copy /y /b "files\flash.xsd" "%out%\download_agent\flash.xsd" >nul || goto fail
copy /y /b "files\%model%\DA_BR.bin" "%out%\download_agent\DA_BR.bin" >nul || goto fail
copy /y /b "files\%model%\flash.in" "%out%\download_agent\flash.xml" >nul || goto fail
set "xmlFile=%CD%\%out%\download_agent\flash.xml"
if not exist "%xmlFile%" goto fail
for %%I in ("%xmlFile%") do if %%~zI LEQ 0 goto fail
rem V6.2124 can open the lastFlashXMLDir value as a document on startup.
setlocal EnableDelayedExpansion
set "xmlFile=!xmlFile:\=/!"
(
  echo [RecentOpenFile]
  echo flashxmlHistory=!xmlFile!
  echo lastFlashXMLDir=!xmlFile!
) > "SPFlashTool\history.ini" || goto fail
endlocal
if not exist "SPFlashTool\history.ini" goto fail
echo.
echo Selected %model%. Use Download Only. Flashing replaces system, modem firmware and user_data.
echo If prompted, open %out%\download_agent\flash.xml
echo This launcher never starts the device write. RC5 writes qraw.
echo Stop on Security deny. Do not format, skip partitions or retry.
if defined AIR6_CI goto quit
pushd "SPFlashTool" || goto fail
start "" "%CD%\SPFlashToolV6.exe"
if errorlevel 1 goto launch_failed
popd
:quit
popd
exit /b 0

:launch_failed
popd
echo Run Start.cmd again and press R to install the bundled runtime.
:fail
echo Cannot prepare or launch. Check extraction, free space and layout. See README.txt.
if not defined AIR6_CI pause
popd
exit /b 1
