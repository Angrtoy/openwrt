$ErrorActionPreference='Stop'
$env:AIR6_CI='1'
$base='https://github.com/Angrtoy/openwrt/releases/download/v26.12.07-r4-spft-rc4/'
foreach ($name in 'Air6-r4-SPFT-RC4','Air6-RC4-Start-Fix') {
    curl.exe --retry 2 -fsSL ($base+$name+'.zip') -o "$name.zip"
    $sha = if ($name -like '*Fix') {'8105157bf258944847cf6e6d71569c47340cd7093bfe2e0508d517eb28798755'} else {'2216d23838a30b5b5bd979d1e6209c592a35db9636e883357564b06d7787def4'}
    if ((Get-FileHash "$name.zip").Hash -ne $sha) {throw 'ZIP hash'}
    tar.exe xf "$name.zip"
}
$dir=(Resolve-Path Air6-r4-SPFT-RC4).Path
Copy-Item Start.cmd $dir -Force
& "$dir\Start.cmd" 1
if ($LASTEXITCODE) {throw 'start'}
$tool="$dir\SPFlashTool"
$env:QT_ACCESSIBILITY='1'
Add-Type -AssemblyName UIAutomationClient
Add-Type -AssemblyName UIAutomationTypes
$proc=Start-Process -FilePath "$tool\SPFlashToolV6.exe" -WorkingDirectory $tool -PassThru
try {
 Start-Sleep 10
 $proc.Refresh()
 $main=[System.Windows.Automation.AutomationElement]::FromHandle($proc.MainWindowHandle)
 Write-Host "Title: $($main.Current.Name)"
 $elements=$main.FindAll([System.Windows.Automation.TreeScope]::Descendants,[System.Windows.Automation.Condition]::TrueCondition)
 Write-Host "Count $($elements.Count)"

 foreach ($e in $elements) {
   if ($e.Current.AutomationId -like '*.FileLoadFrame.tableView') {
     $grid=$e.GetCurrentPattern([System.Windows.Automation.GridPattern]::Pattern)
     Write-Host "rows=$($grid.Current.RowCount) cols=$($grid.Current.ColumnCount)"
     foreach($r in 0,1,31,32) {
       for($j=0;$j -lt $grid.Current.ColumnCount;$j++) {
         try { $el=$grid.GetItem($r,$j); Write-Host "Cell $r,$j=[$($el.Current.Name)]" } catch {Write-Host $_}
       }
     }
   }
   if ($e.Current.AutomationId -like '*.DownloadWidget.frame_3.pushButton_download') { $go=$e }
   if ($e.Current.AutomationId -like '*.DownloadWidget.frame_3.pushButton_stop') { $halt=$e }
 }
 if ($env:RUNNER_ENVIRONMENT -ne 'github-hosted' -or (Get-CimInstance Win32_PnPEntity | Where-Object DeviceID -like 'USB\VID*')) { throw 'Need isolated VM' }
 $go.GetCurrentPattern([System.Windows.Automation.InvokePattern]::Pattern).Invoke()
 Start-Sleep 3
 Write-Host "download=$($go.Current.IsEnabled) stop=$($halt.Current.IsEnabled)"
 if ($halt.Current.IsEnabled) {$halt.GetCurrentPattern([System.Windows.Automation.InvokePattern]::Pattern).Invoke()}
} finally { if(!$proc.HasExited) {Stop-Process -Id $proc.Id -Force} }
