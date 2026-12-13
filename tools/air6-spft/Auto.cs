// Air6 RC4. All writes are performed by the unmodified vendor program.
// No raw USB protocol, fixed screen positions, or unattended download retries.
using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Drawing;
using System.Runtime.InteropServices;
using System.IO;
using System.Linq;
using System.Reflection;
using System.Security.Cryptography;
using System.Text;
using System.Threading;
using System.Web.Script.Serialization;
using System.Windows.Automation;
using System.Windows.Forms;
using TreeScope = System.Windows.Automation.TreeScope;

public sealed class Layout {
    public string layer, root, flash, scatter;
    public string[][] table;
}
public sealed class Catalog {
    public Dictionary<string,string> files, tools;
    public Dictionary<string,Layout> layouts;
    public string options;
}
public sealed class Air6 {
    public readonly Catalog Catalog;
    public readonly string Base;
    public string Output, Xml, Tool;
    public Layout Plan;
    readonly Action<string> log;
    public Air6(string folder, Action<string> report) {
        Base=Path.GetFullPath(folder);
        log=report;
        using(var reader=new StreamReader(Assembly.GetExecutingAssembly().GetManifestResourceStream("config")))
            Catalog=new JavaScriptSerializer().Deserialize<Catalog>(reader.ReadToEnd());
    }
    static void Require(bool ok, string msg) { if(!ok) throw new InvalidOperationException(msg); }
    static void Check(string path,string expected) {
        using(var sha=SHA256.Create())
        using(var stream=File.OpenRead(path))
            Require(BitConverter.ToString(sha.ComputeHash(stream)).Replace("-","").ToLowerInvariant()==expected,
                    "文件校验失败，请重新解压完整包  "+Path.GetFileName(path));
    }
    public string Component(string file) {
        var path=Path.Combine(Base,"SPFlashTool",file);
        Check(path,Catalog.tools[file]);
        return path;
    }
    public void Prepare(string model) {
        Plan=Catalog.layouts[model];
        Require(Process.GetProcessesByName("SPFlashToolV6").Length==0,"请等待正在运行的刷写完成，关闭 SP Flash Tool 后重试。");
        Require(Base.Length<146 && Base.All(c=>c>=32 && c<127) && !Base.Contains(",") && !Base.Contains(";"),
                @"请将完整刷机包放到短英文目录，例如 C:\Air6。");
        Output=Path.Combine(Base,"Auto-"+model);
        Tool=Path.Combine(Output,"Tool");
        var agent=Path.Combine(Output,"download_agent");
        Xml=Path.Combine(agent,"flash.xml");
        Directory.CreateDirectory(agent);
        Directory.CreateDirectory(Tool);
        File.Delete(Xml);
        log("1 / 3    核对工具与下载代理");
        foreach(var entry in Catalog.tools) {
            if(entry.Key.EndsWith(".exe") && entry.Key!="SPFlashToolV6.exe") continue;
            var path=Path.Combine(Tool,entry.Key);
            Directory.CreateDirectory(Path.GetDirectoryName(path));
            File.Copy(Component(entry.Key),path,true);
        }
        File.WriteAllBytes(Path.Combine(Tool,"option.ini"),Convert.FromBase64String(Catalog.options));
        var files=Path.Combine(Base,"files");
        foreach(var key in new[]{model+"/DA_BR.bin","flash.xsd"}) {
            var path=Path.Combine(agent,Path.GetFileName(key));
            File.Copy(Path.Combine(files,key),path,true);
            Check(path,Catalog.files[key]);
        }
        log("2 / 3    合成系统并校验固件，请等待");
        var done=new HashSet<string>();
        foreach(var row in Plan.table) {
            string name=row[1], path=Path.Combine(Output,name);
            if(!done.Add(name)) continue;
            long size=long.Parse(row[2]);
            if(name=="rootfs.img") {
                using(var dest=File.Create(path))
                    foreach(var piece in new[]{"system.bin",Plan.layer+".bin"})
                        using(var src=File.OpenRead(Path.Combine(files,piece))) src.CopyTo(dest);
                Check(path,Plan.root);
            } else {
                var key=name.StartsWith("boot_") ? name :
                    name=="user_data.img" ? "data"+(size>>20)+".img" : "firmware/"+name;
                File.Copy(Path.Combine(files,key),path,true);
                Check(path,Catalog.files[key]);
            }
            Require(new FileInfo(path).Length==size,"镜像长度不匹配  "+name);
        }
        File.WriteAllBytes(Path.Combine(Output,"MT6990_openwrt_scatter.xml"),Convert.FromBase64String(Plan.scatter));
        File.WriteAllBytes(Xml,Convert.FromBase64String(Plan.flash));
        var file=Xml.Replace('\\','/');
        File.WriteAllLines(Path.Combine(Tool,"history.ini"),
            new[]{"[RecentOpenFile]","flashxmlHistory="+file,"lastFlashXMLDir="+file},Encoding.ASCII);
        log("3 / 3    "+model+"   "+Plan.table.Length+" 项已校验，保留 NV 和 qraw");
    }
    public Process Open() {
        Require(Process.GetProcessesByName("SPFlashToolV6").Length==0,"已有刷机工具运行，请勿同时打开多个实例。");
        var start=new ProcessStartInfo(Path.Combine(Tool,"SPFlashToolV6.exe")){WorkingDirectory=Tool,UseShellExecute=false};
        start.EnvironmentVariables["QT_ACCESSIBILITY"]="1";
        return Process.Start(start);
    }
    const string Panel="MainWindow.centralwidget.splitter.layoutWidget1.";
    const string Download=Panel+"tabWidget.qt_tabwidget_stackedwidget.DownloadWidget.";
    static AutomationElement Find(AutomationElement main,string id) {
        var item=main.FindFirst(TreeScope.Descendants,new PropertyCondition(AutomationElement.AutomationIdProperty,id));
        Require(item!=null && !item.Current.IsOffscreen,"未找到刷机工具控件  "+id.Split('.').Last());
        return item;
    }
    static string Value(AutomationElement control) {
        return ((ValuePattern)control.GetCurrentPattern(ValuePattern.Pattern)).Current.Value;
    }
    static bool Same(string a,string b) {return string.Equals(a.Replace('/','\\'),b,StringComparison.OrdinalIgnoreCase);}
    [DllImport("user32.dll")] static extern bool ScreenToClient(IntPtr window,ref Point point);
    [DllImport("user32.dll")] static extern bool PostMessage(IntPtr window,uint message,IntPtr w,IntPtr l);
    [DllImport("user32.dll")] static extern bool SetProcessDPIAware();
    [DllImport("user32.dll")] static extern IntPtr WindowFromPoint(Point point);
    [DllImport("user32.dll")] static extern IntPtr GetAncestor(IntPtr window,uint flags);
    static void Press(Process proc, AutomationElement go) {
        // Qt's synchronous Invoke can hold the accessibility provider until USB connects.
        // Resolve this button in the verified window, then queue one press/release pair.
        var rect=go.Current.BoundingRectangle;
        Require(!rect.IsEmpty && rect.Width>5 && rect.Height>5, "找不到下载按钮。");
        var point=new Point((int)(rect.Left+rect.Width/2),(int)(rect.Top+rect.Height/2));
        var target=WindowFromPoint(point);
        Require(target!=IntPtr.Zero && GetAncestor(target,2)==proc.MainWindowHandle, "下载按钮被遮挡。请查看工具窗口。");
        var hit=AutomationElement.FromPoint(new System.Windows.Point(point.X,point.Y));
        Require(hit!=null && hit.Current.ProcessId==proc.Id && hit.Current.IsEnabled &&
            hit.Current.AutomationId==Download+"frame_3.pushButton_download", "无法确认下载按钮。");
        Require(ScreenToClient(target,ref point) && point.X>=0 && point.Y>=0, "无法定位下载按钮。");
        IntPtr at=new IntPtr((point.Y<<16)|(point.X & 0xffff));
        Require(PostMessage(target,0x0201,new IntPtr(1),at) && PostMessage(target,0x0202,IntPtr.Zero,at),
            "无法操作下载按钮。请检查工具窗口。");
    }
    public static void InitDpi() { SetProcessDPIAware(); }
    public void Arm(Process proc) {
        var timeout=Stopwatch.StartNew();
        AutomationElement go=null, stop=null;
        string reason="等待刷机工具启动";
        while(timeout.Elapsed.TotalSeconds<35) {
            Thread.Sleep(450);
            proc.Refresh();
            Require(!proc.HasExited,"刷机工具已退出，请检查 VC++ x86 运行库和 Windows 提示。");
            if(proc.MainWindowHandle==IntPtr.Zero) continue;
            try {
                var root=AutomationElement.FromHandle(proc.MainWindowHandle);
                Require(root.Current.ProcessId==proc.Id && root.Current.IsEnabled,"请检查工具弹窗。");
                string xml=Value(Find(root,Panel+"comboBox_flash_xml_file"));
                Require(Same(xml,Xml),"工具未载入预期的 flash.xml。");
                string mode=Value(Find(root,Download+"FileLoadFrame.comboBox_Scene"));
                Require(mode=="下载" || mode=="Download Only" || mode=="Download","下载模式不匹配  "+mode);
                var view=Find(root,Download+"FileLoadFrame.tableView");
                var grid=(GridPattern)view.GetCurrentPattern(GridPattern.Pattern);
                Require(grid.Current.RowCount==Plan.table.Length,"工具中的分区数量不匹配  "+grid.Current.RowCount);
                for(int i=0;i<Plan.table.Length;i++) {
                    var row=Plan.table[i];
                    Require(grid.GetItem(i,1).Current.Name==row[0],"分区顺序不同  "+row[0]);
                    Require(Same(grid.GetItem(i,3).Current.Name,Path.Combine(Output,row[1])),"文件路径不同  "+row[1]);
                }

                go=Find(root,Download+"frame_3.pushButton_download");
                stop=Find(root,Download+"frame_3.pushButton_stop");
                Require(go.Current.IsEnabled && !stop.Current.IsEnabled,"请不要手动操作下载按钮。");
                break;
            } catch(Exception ex) {reason=ex.Message; go=null;}
        }
        Require(go!=null,"未自动点击下载。"+reason);
        log("已核对 XML、下载模式及 "+Plan.table.Length+" 项分区。正在启动下载…");
        Press(proc,go);
        timeout.Restart();
        while(timeout.Elapsed.TotalSeconds<25) {
            Thread.Sleep(350);
            if(!go.Current.IsEnabled && stop.Current.IsEnabled) {
                log("已进入下载状态。请先接 USB 数据线，再接 Air6 电源。");
                return;
            }

        }
        throw new Exception("已请求下载，请查看刷机工具状态。不要重复操作或在写入中断电。");
    }
}

internal sealed class Launcher : Form {
    readonly string[] models={"Factory","39Wrt","OpenWrt","AirOS","Single"};
    readonly ComboBox layout=new ComboBox();
    readonly TextBox status=new TextBox();
    readonly Panel buttons=new Panel();
    readonly Air6 kit;
    bool busy;
    static readonly Color ink=Color.FromArgb(27,47,69), accent=Color.FromArgb(0,104,105);
    Label Line(string text,int y,int h,float size,Color color) {
        var l=new Label { Text=text, ForeColor=color, Left=27, Top=y, Width=590, Height=h,
            Font=new Font(Font.FontFamily,size, size>=13 ? FontStyle.Bold : FontStyle.Regular) };
        Controls.Add(l); return l;
    }
    void ActionButton(string name,int left,int width,bool primary,Action click) {
        var b=new Button{ Text=name, Width=width, Left=left, Height=42, FlatStyle=FlatStyle.Flat,
            BackColor=primary?accent:Color.White, ForeColor=primary?Color.White:ink, Cursor=Cursors.Hand };
        b.FlatAppearance.BorderColor=primary?accent:Color.LightGray;
        b.Click+=(s,e)=>click(); buttons.Controls.Add(b);
    }
    void Log(string s) {
        if(InvokeRequired) { BeginInvoke(new Action<string>(Log),s); return; }
        status.AppendText(s+Environment.NewLine);
    }
    void Install(string file) {
        try { Process.Start(new ProcessStartInfo(kit.Component(file)){UseShellExecute=true}); }
        catch(Exception e) {Log(e.Message);}
    }
    void Run(bool automatic) {
        if(layout.SelectedIndex<0) {MessageBox.Show(this,"请先选择设备当前的分区布局。"); return;}
        string model=models[layout.SelectedIndex];
        if(automatic && MessageBox.Show(this,
            "当前选择  "+layout.Text+"\n\n会清空系统配置和 user_data，更新系统、基带、DSP、LK 等固件。\n保留 GPT、preloader、NV、protect、raw1/2 和 qraw。\n\n请确认已备份、布局正确，路由器已断电且 USB 已拔掉。\n请断开其他待刷设备。进入等待后接入设备会立即开始写入。\n\n确认开始自动刷机？",
            "Air6   /   "+model,MessageBoxButtons.YesNo,MessageBoxIcon.Warning,MessageBoxDefaultButton.Button2)!=DialogResult.Yes) return;
        busy=true; buttons.Enabled=layout.Enabled=false; status.Clear();
        var thread=new Thread(delegate() {
            try {
                kit.Prepare(model);
                var proc=kit.Open();
                if(automatic) {
                    kit.Arm(proc);
                    Log("请看刷机工具进度。出现成功提示前请勿断电或拔线。");
                } else Log("已打开工具，未点击下载。可切到“回读”备份本机分区。");
            } catch(Exception ex) {
                Log(ex.GetBaseException().Message);
                Log("请查看工具状态。如已传输请勿断开设备或重复点击。");
            }
            finally { BeginInvoke(new Action(()=>{busy=false; buttons.Enabled=layout.Enabled=true;})); }
        });
        thread.SetApartmentState(ApartmentState.MTA);
        thread.Start();
    }
    public Launcher() {
        Text="Air6   /   Windows 线刷助手     RC4";
        Font=new Font("Microsoft YaHei UI",10);
        AutoScaleMode=AutoScaleMode.Dpi;
        AutoScaleDimensions=new SizeF(96,96);
        ClientSize=new Size(646,478); BackColor=Color.White; ForeColor=ink;
        FormBorderStyle=FormBorderStyle.FixedSingle; MaximizeBox=false;
        StartPosition=FormStartPosition.CenterScreen;
        Line("Air6   /   自动线刷",22,42,18,ink);
        Line("先拔下 Air6 的 USB 和电源。请选择现有分区布局，工具不会自动识别主板。",72,28,10,ink);
        layout.SetBounds(30,107,584,34); layout.DropDownStyle=ComboBoxStyle.DropDownList;
        layout.Font=new Font(Font.FontFamily,11);
        layout.Items.AddRange(new object[]{
            "1    Factory    原厂 512 MiB 双系统  ·  fh_data",
            "2    39Wrt    512 MiB 双系统  ·  39wrt_info",
            "3    OpenWrt    128 MiB 双系统  ·  user_data 128 MiB",
            "4    AirOS    128 MiB 双系统  ·  user_data 32 MiB",
            "5    Single    已合并的单系统  ·  air6_b_data"});
        Controls.Add(layout);
        Line("会清空系统配置与 user_data，保留本机 NV 和 qraw。首次刷机请先备份。",153,28,10,Color.SaddleBrown);
        buttons.SetBounds(30,190,590,47); Controls.Add(buttons);
        ActionButton("安装 USB 驱动",0,132,false,()=>Install("Driver.exe"));
        ActionButton("VC++ x86",142,100,false,()=>Install("VC_redist.x86.exe"));
        ActionButton("仅准备 / 备份",252,137,false,()=>Run(false));
        ActionButton("自动刷机",399,185,true,()=>Run(true));
        status.SetBounds(30,255,584,152); status.Multiline=true; status.ReadOnly=true;
        status.BackColor=Color.FromArgb(244,248,249); status.BorderStyle=BorderStyle.FixedSingle;
        status.ScrollBars=ScrollBars.Vertical; status.ForeColor=ink; Controls.Add(status);
        Line("仅在提示等待连接后接入目标设备。进度和结果以 SP Flash Tool 为准。",427,34,10,accent);
        kit=new Air6(AppDomain.CurrentDomain.BaseDirectory,Log);
        Log("准备就绪。自动刷机会完成校验，载入 XML 并点击一次“下载”。");
        Log("如需回读备份，点“仅准备 / 备份”，再在工具内操作。");
        FormClosing+=(s,e)=>{if(busy) e.Cancel=true;};
    }
    [STAThread] public static void Main() {
        Air6.InitDpi();
        Application.EnableVisualStyles();
        Application.SetCompatibleTextRenderingDefault(false);
        bool owner;
        using(var gate=new Mutex(true,@"Local\Air6AutoRC4",out owner)) {
            if(!owner) {MessageBox.Show("已有一个线刷助手正在运行。"); return;}
            Application.Run(new Launcher());
        }
    }
}
