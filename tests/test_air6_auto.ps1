# The only physical action tested here is in a GitHub VM with no USB hardware.
$ErrorActionPreference='Stop'
if ($env:GITHUB_ACTIONS -ne 'true' -or $env:RUNNER_ENVIRONMENT -ne 'github-hosted') {
    throw 'Hosted Windows test only'
}
function Require-EmptyUsb {
    if (Get-CimInstance Win32_PnPEntity | Where-Object DeviceID -like 'USB\VID*') { throw 'Need isolated VM' }
}
Require-EmptyUsb
$dir=Join-Path $env:RUNNER_TEMP 'Air6 RC5 (1)'
New-Item -ItemType Directory $dir | Out-Null
tar.exe xf out/Air6-RC5-Auto-Full.zip -C $dir
if ($LASTEXITCODE) { throw 'extract full' }
$dir=Join-Path $dir 'Air6-RC5-Auto'
$exe=Join-Path $dir 'Air6-Auto.exe'
$launcher=Start-Process -FilePath $exe -WorkingDirectory $dir -PassThru
try {
    Start-Sleep 3
    $launcher.Refresh()
    Write-Host "Window [$($launcher.MainWindowTitle)]"
    if ($launcher.HasExited -or $launcher.MainWindowTitle -notlike 'Air6*RC5') { throw 'GUI failed' }
} finally { if(!$launcher.HasExited) {Stop-Process -Id $launcher.Id -Force; $launcher.WaitForExit()} }
[void][Reflection.Assembly]::LoadFrom($exe)
$a=New-Object Air6($dir,[Action[string]]{param($s) Write-Host $s})
$original=Join-Path $dir 'files\firmware\misc.img'
Move-Item $original "$original.save"
try {
    [IO.File]::WriteAllText($original,'broken')
    $blocked=$false
    try { $a.Prepare('Factory') } catch { $blocked=$true }
    if (!$blocked -or (Test-Path "$dir\Auto-Factory\download_agent\flash.xml")) {throw 'Tampered file accepted'}
    Write-Host 'PASS damaged misc.img rejected'
} finally {
    Remove-Item $original
    Move-Item "$original.save" $original
}
foreach ($model in '39Wrt','OpenWrt','AirOS','Single','Factory','Stock43') {
    $a.Prepare($model)
    [xml]$xml=Get-Content -LiteralPath (Join-Path $a.Output 'MT6990_openwrt_scatter.xml') -Raw
    $active=@($xml.root.storage_type.partition_index | Where-Object is_download -eq 'true')
    $count=if ($model -eq 'Single') {31} else {33}
    if ($active.partition_name -notcontains 'qraw') { throw 'Missing qraw' }
    [xml]$manual=Get-Content -LiteralPath "$dir\files\$model\scatter.in" -Raw
    if ($manual.OuterXml -cne $xml.OuterXml) { throw "Different XML $model" }
    if ($active.Count -ne $count) { throw 'Unexpected target count' }
    foreach ($part in $active) {
        if ($part.partition_name -match '^(raw|protect|nv|seccfg|pgpt|sgpt|preloader|air6_b)') {throw 'Protected target'}
        if ((Get-Item -LiteralPath (Join-Path $a.Output $part.file_name)).Length -ne [long]$part.partition_size) {throw 'Bad length'}
    }
    Write-Host "PASS $model $count writes, protected partitions excluded"
    if ($model -ne 'Stock43') {Remove-Item -LiteralPath $a.Output -Recurse -Force}
}
Require-EmptyUsb
$proc=$a.Open()
try {
    Start-Sleep 6
# Simulate the operator only on a fresh hosted VM without any USB device.
# This helper is test-only and never packaged in the application.
Add-Type -TypeDefinition @'
using System;
using System.Runtime.InteropServices;
using System.Text;
using System.Threading;
public class SimulatedUser {
    [StructLayout(LayoutKind.Sequential)] struct Rect { public int left,top,right,bottom; }
    [DllImport("user32.dll")] static extern bool IsWindowEnabled(IntPtr h);
    [DllImport("user32.dll")] static extern IntPtr GetLastActivePopup(IntPtr h);
    [DllImport("user32.dll")] static extern uint GetWindowThreadProcessId(IntPtr w,out int p);
    [DllImport("user32.dll")] static extern bool GetClientRect(IntPtr w,out Rect r);
    [DllImport("user32.dll")] static extern int GetWindowText(IntPtr w,StringBuilder s,int n);
    [DllImport("user32.dll")] static extern bool PostMessage(IntPtr w,uint m,IntPtr a,IntPtr b);
    public static string Status="none";
    public static void Confirm(IntPtr main,int expected) {
        var t=new Thread(delegate(){
            for(int i=0;i<160;i++){
                Thread.Sleep(200);
                if(IsWindowEnabled(main))continue;
                var h=GetLastActivePopup(main);
                if(h==main || h==IntPtr.Zero)continue;
                int id; GetWindowThreadProcessId(h,out id);
                StringBuilder title=new StringBuilder(100);
                GetWindowText(h,title,100);
                Rect r; GetClientRect(h,out r);
                Status=title+" "+r.right+"x"+r.bottom;
                if(id!=expected || title.ToString()!="Warning" || r.right<165 || r.right>240 || r.bottom<70 || r.bottom>125)return;
                Thread.Sleep(400);
                IntPtr pt=new IntPtr(((r.bottom-21)<<16)|50);
                PostMessage(h,0x200,IntPtr.Zero,pt);
                PostMessage(h,0x201,new IntPtr(1),pt);
                Thread.Sleep(80);
                PostMessage(h,0x202,IntPtr.Zero,pt);
                Status+=" Continue sent";
                return;
            }
        });
        t.IsBackground=true;
        t.Start();
    }
}
'@
$proc.Refresh()
[SimulatedUser]::Confirm($proc.MainWindowHandle,$proc.Id)
    $a.Arm($proc)
    if ([SimulatedUser]::Status -notlike 'Warning*Continue sent') { throw 'Expected a vendor confirmation' }
    Write-Host 'PASS Stock43 entered USB wait on empty VM'
} finally {
    Write-Host "VM user action $([SimulatedUser]::Status)"
    $proc.Refresh()
    Write-Host "Window after download request [$($proc.MainWindowTitle)]"
    if(!$proc.HasExited) { Stop-Process -Id $proc.Id -Force; $proc.WaitForExit() }
}
Remove-Item $dir -Recurse -Force -ErrorAction SilentlyContinue
tar.exe xf out/Air6-r4-SPFT-RC5.zip
tar.exe xf out/Air6-RC5-Auto-Launcher.zip -C Air6-r4-SPFT-RC5
if ((Get-FileHash Air6-r4-SPFT-RC5/Air6-Auto.exe).Hash -ne (Get-FileHash out/Air6-Auto.exe).Hash) {throw 'Launcher hash'}
$b=New-Object Air6((Resolve-Path Air6-r4-SPFT-RC5).Path,[Action[string]]{param($s) Write-Host $s})
$b.Prepare('Factory')
Write-Host 'PASS launcher update installed on original RC5'
