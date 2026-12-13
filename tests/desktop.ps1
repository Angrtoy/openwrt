$ErrorActionPreference='Stop'
$src='Air6-r4-SPFT-RC4.zip'
curl.exe -fsSL --retry 2 "https://github.com/Angrtoy/openwrt/releases/download/v26.12.07-r4-spft-rc4/$src" -o $src
if((Get-FileHash $src).Hash -ne '2216d23838a30b5b5bd979d1e6209c592a35db9636e883357564b06d7787def4'){throw 'sha'}
tar.exe xf $src
$dir=(Resolve-Path Air6-r4-SPFT-RC4).Path
python -c "import scripts; import sys; sys.path.insert(0,'scripts'); from build_air6_auto import *; compile_launcher(Path('$src'),Path('Air6-r4-SPFT-RC4'))"
if ($LASTEXITCODE) {throw 'compile'}
if ($env:RUNNER_ENVIRONMENT -ne 'github-hosted' -or (Get-CimInstance Win32_PnPEntity | Where-Object DeviceID -like 'USB\VID*')) { throw 'Need isolated VM' }
[void][Reflection.Assembly]::LoadFrom("$dir\Air6-Auto.exe")
$a=New-Object Air6($dir,[Action[string]]{param($s) Write-Host $s})
$a.Prepare('Factory')
$opt=Join-Path $a.Tool 'option.ini'
(Get-Content $opt) -replace 'EnableTrace=false','EnableTrace=true' | Set-Content -Encoding ASCII $opt
$proc=$a.Open()
try {
 Start-Sleep 5
 $a.Arm($proc)
 Write-Host 'after request'
} finally {
 $proc.Refresh()
 Write-Host "Title [$($proc.MainWindowTitle)]"
 Write-Host "Responding $($proc.Responding)"
 Get-ChildItem -Recurse 'C:\ProgramData\SP_FT_V6_Logs' -ErrorAction SilentlyContinue | Where-Object { !$_.PSIsContainer -and $_.Extension -in '.log','.txt' } | ForEach-Object {
  Write-Host "SPFT log $($_.Name), bytes $($_.Length)"
  Get-Content $_.FullName -Tail 60 | Select-String -Pattern 'wait|state|operation|connect|download|stage|usb|ERROR|fail' | Select-Object -Last 10 | ForEach-Object {Write-Host $_.Line.Substring(0,[Math]::Min($_.Line.Length,190))}
 }
 if($proc.Responding) {
  Add-Type -AssemblyName System.Drawing
  Add-Type -TypeDefinition @'
using System;
using System.Runtime.InteropServices;
public class UiTest {
    [DllImport("user32.dll")] public static extern bool PrintWindow(IntPtr window,IntPtr dc,uint flags);
}
'@
  $image=New-Object Drawing.Bitmap 1200,850
  $g=[Drawing.Graphics]::FromImage($image)
  $dc=$g.GetHdc()
  try { [UiTest]::PrintWindow($proc.MainWindowHandle,$dc,2) } finally {$g.ReleaseHdc($dc)}
  $image.Save("$PWD\spft.png",[Drawing.Imaging.ImageFormat]::Png)
  $g.Dispose()
  $image.Dispose()

  Add-Type -AssemblyName UIAutomationClient
  Add-Type -AssemblyName UIAutomationTypes
  foreach ($v in [Windows.Automation.AutomationElement]::RootElement.FindAll([Windows.Automation.TreeScope]::Children,[Windows.Automation.Condition]::TrueCondition)){
   if ($v.Current.ProcessId -eq $proc.Id) {
    Write-Host "Window [$($v.Current.Name)]"
    if($v.Current.NativeWindowHandle -ne $proc.MainWindowHandle.ToInt32()){
     foreach ($e in $v.FindAll([Windows.Automation.TreeScope]::Descendants,[Windows.Automation.Condition]::TrueCondition)) {
      if (!$e.Current.IsOffscreen) {Write-Host "$($e.Current.Name) enabled=$($e.Current.IsEnabled)"}
     }
    }
   }
  }
 }
 if (!$proc.HasExited) { Stop-Process -Id $proc.Id -Force }
}
