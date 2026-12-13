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
 Write-Host 'after request'
} finally {
 Write-Host ([SimulatedUser]::Status)
 $proc.Refresh()
 Write-Host "Title [$($proc.MainWindowTitle)]"
 Write-Host "Responding $($proc.Responding)"
 Get-ChildItem -Recurse 'C:\ProgramData\SP_FT_V6_Logs' -ErrorAction SilentlyContinue | Where-Object { !$_.PSIsContainer -and $_.Extension -in '.log','.txt' } | ForEach-Object {
  Write-Host "SPFT log $($_.Name), bytes $($_.Length)"
  Get-Content $_.FullName -Tail 60 | Select-String -Pattern 'wait|state|operation|connect|download|stage|usb|ERROR|fail' | Select-Object -Last 10 | ForEach-Object {Write-Host $_.Line.Substring(0,[Math]::Min($_.Line.Length,190))}
 }
 Add-Type -AssemblyName System.Drawing
 Add-Type -TypeDefinition @'
using System;
using System.Runtime.InteropServices;
using System.Text;
public class UiTest {
    [DllImport("user32.dll")] public static extern bool PrintWindow(IntPtr window,IntPtr dc,uint flags);
    public delegate bool WindowCB(IntPtr w,IntPtr p);
    [DllImport("user32.dll")] static extern bool EnumWindows(WindowCB c,IntPtr n);
    [DllImport("user32.dll")] static extern uint GetWindowThreadProcessId(IntPtr w,out int process);
    [DllImport("user32.dll")] static extern bool IsWindowVisible(IntPtr w);
    [DllImport("user32.dll")] static extern bool IsWindowEnabled(IntPtr w);
    [DllImport("user32.dll")] static extern int GetWindowText(IntPtr w,StringBuilder text,int n);
    public static IntPtr[] List(int wanted){
        var windows=new System.Collections.Generic.List<IntPtr>();
        EnumWindows(delegate(IntPtr w,IntPtr p) {
            int proc;GetWindowThreadProcessId(w,out proc);
            if(proc==wanted && IsWindowVisible(w)){
               StringBuilder s=new StringBuilder(300);GetWindowText(w,s,300);
               Console.WriteLine("spft hwnd="+w+" enabled="+IsWindowEnabled(w)+" title="+s.ToString());
               windows.Add(w);
            }return true;
        },IntPtr.Zero);
        return windows.ToArray();
    }
}
'@
 $n=0
 foreach($hw in [UiTest]::List($proc.Id)){
  $n++
  $image=New-Object Drawing.Bitmap 1200,850
  $g=[Drawing.Graphics]::FromImage($image)
  $dc=$g.GetHdc()
  try { [UiTest]::PrintWindow($hw,$dc,2) } finally {$g.ReleaseHdc($dc)}
  $image.Save("$PWD\spft$n.png",[Drawing.Imaging.ImageFormat]::Png)
  $g.Dispose()
  $image.Dispose()
 }
 if (!$proc.HasExited) { Stop-Process -Id $proc.Id -Force }
}
