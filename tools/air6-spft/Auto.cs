// Air6 RC4. All writes are performed by the unmodified vendor program.
// No raw USB protocol, no coordinate clicks and no unattended retry of a download.
using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Drawing;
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
                    Require(grid.GetItem(i,1).Current.Name==Plan.table[i][0],"分区顺序不同  "+Plan.table[i][0]);
                }
                Require(Same(grid.GetItem(0,3).Current.Name,Path.Combine(Output,"misc.img")),"固件路径不匹配。");
                go=Find(root,Download+"frame_3.pushButton_download");
                stop=Find(root,Download+"frame_3.pushButton_stop");
                Require(go.Current.IsEnabled && !stop.Current.IsEnabled,"请不要手动操作下载按钮。");
                break;
            } catch(Exception ex) {reason=ex.Message; go=null;}
        }
        Require(go!=null,"未自动点击下载。"+reason);
        log("已核对 XML、下载模式及 "+Plan.table.Length+" 项分区。正在启动下载…");
        var action=(InvokePattern)go.GetCurrentPattern(InvokePattern.Pattern);
        // Only invoke once. Never retry or stop a potentially active device write.
        var call=System.Threading.Tasks.Task.Factory.StartNew(()=>action.Invoke());
        timeout.Restart();
        while(timeout.Elapsed.TotalSeconds<18) {
            Thread.Sleep(350);
            if(!go.Current.IsEnabled && stop.Current.IsEnabled) {
                log("已进入下载状态。请先接 USB 数据线，再接 Air6 电源。");
                return;
            }
            if(call.IsFaulted) break;
        }
        throw new Exception("已请求下载，请查看刷机工具状态。不要重复操作或在写入中断电。");
    }
}
internal static class Entry { public static void Main(){} }
