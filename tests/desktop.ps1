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
$proc=$a.Open()
try {
 Start-Sleep 5
 $a.Arm($proc)
 Write-Host 'PASS Auto Factory'
} finally {
 $proc.Refresh()
 Write-Host "Title [$($proc.MainWindowTitle)]"
 Add-Type -AssemblyName UIAutomationClient
 Add-Type -AssemblyName UIAutomationTypes
 foreach ($v in [Windows.Automation.AutomationElement]::RootElement.FindAll([Windows.Automation.TreeScope]::Children,[Windows.Automation.Condition]::TrueCondition)){
  if($v.Current.ProcessId -eq $proc.Id) {
   Write-Host "Window [$($v.Current.Name)]"
   foreach($e in $v.FindAll([Windows.Automation.TreeScope]::Descendants,[Windows.Automation.Condition]::TrueCondition)) {
    if (!$e.Current.IsOffscreen -and $e.Current.ControlType.ProgrammaticName -match 'Button|Text') {Write-Host "$($e.Current.Name) enabled=$($e.Current.IsEnabled)"}
   }
  }
 }
 if (!$proc.HasExited) { Stop-Process -Id $proc.Id -Force }
}
