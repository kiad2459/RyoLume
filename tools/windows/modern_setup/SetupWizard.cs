using System;
using System.Drawing;
using System.Drawing.Drawing2D;
using System.IO;
using System.Reflection;
using System.Runtime.InteropServices;
using System.Security.Cryptography;
using System.Threading;
using System.Windows.Forms;
using Microsoft.Win32;

namespace LumeGlideSetup {
 static class Native {
  internal delegate int Handler(IntPtr ctx,uint message,uint record);
  [DllImport("msi.dll",CharSet=CharSet.Unicode)] internal static extern uint MsiInstallProductW(string path,string command);
  [DllImport("msi.dll")] internal static extern uint MsiSetInternalUI(uint level,IntPtr owner);
  [DllImport("msi.dll")] internal static extern uint MsiSetExternalUIRecord(Handler handler,uint filter,IntPtr ctx,out IntPtr previous);
  [DllImport("msi.dll")] internal static extern int MsiRecordGetInteger(uint record,uint field);
 }
 sealed class Wizard : Form {
  readonly Color paper=Color.FromArgb(249,247,252),ink=Color.FromArgb(40,33,52),accent=Color.FromArgb(105,87,166);
  readonly Label header,detail,phase,percentage;readonly TextBox directory;readonly Button browse,primary,secondary;
  readonly Panel line;readonly CheckBox accept;readonly bool upgrade;readonly string initialPath;
  volatile bool busy,cancel;bool cancelSent,done;long total,ticks,perAction;int direction=1,lastReported=-1;bool actionTicks;string verifiedTarget;
  Native.Handler handler;
  int displayed=-1;
  string RegisteredPath(){ using(var k=RegistryKey.OpenBaseKey(RegistryHive.CurrentUser,RegistryView.Registry64).OpenSubKey(Build.RegistryKey)) return k==null?null:k.GetValue("InstallFolder") as string; }
  public Wizard(){
   Text="LumeGlide 安装向导";StartPosition=FormStartPosition.CenterScreen;Font=new Font("Segoe UI",10f);BackColor=paper;ForeColor=ink;ClientSize=new Size(700,430);MinimumSize=new Size(700,430);MaximizeBox=false;AutoScaleMode=AutoScaleMode.Dpi;FormBorderStyle=FormBorderStyle.FixedDialog;
   var left=new Panel{BackColor=Color.FromArgb(43,34,68),Dock=DockStyle.Left,Width=188};Controls.Add(left);
   var mark=new Label{Text="Lume\nGlide",ForeColor=Color.FromArgb(238,226,255),Font=new Font("Segoe UI Light",34f),AutoSize=false,Size=new Size(172,148),Location=new Point(14,30)};left.Controls.Add(mark);
   left.Controls.Add(new Label{Text="让灵感轻盈落地\n\nWindows x64\n"+Build.Version,ForeColor=Color.FromArgb(204,194,223),AutoSize=false,Size=new Size(163,130),Location=new Point(18,188)});
   header=new Label{Text="欢迎使用 LumeGlide",Font=new Font("Segoe UI",22f,FontStyle.Bold),AutoSize=false,Location=new Point(214,28),Size=new Size(462,45)};Controls.Add(header);
   detail=new Label{Text="个人 AI Agent · 原 RyoLume\n选择安装位置。已有工作区和本地配置会保留。",AutoSize=false,Location=new Point(217,83),Size=new Size(454,61)};Controls.Add(detail);
   initialPath=RegisteredPath();upgrade=!String.IsNullOrWhiteSpace(initialPath);
   directory=new TextBox{Location=new Point(217,158),Size=new Size(348,30),Text=upgrade?initialPath:Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),"Programs",Build.Family),ReadOnly=true};Controls.Add(directory);
   browse=Button("更改位置",new Point(573,155),94,false);browse.Enabled=!upgrade;Controls.Add(browse);browse.Click+=(s,e)=>{using(var dlg=new FolderBrowserDialog{Description="选择要安装 LumeGlide 的空目录",SelectedPath=directory.Text})if(dlg.ShowDialog(this)==DialogResult.OK)directory.Text=dlg.SelectedPath;};
   accept=new CheckBox{Text="我了解此安装程序尚无可信发布者签名，并同意 MIT 许可。",AutoSize=false,Location=new Point(217,208),Size=new Size(455,48)};Controls.Add(accept);
   phase=new Label{Text=upgrade?"将使用已安装位置，保留数据。":"安装后可直接启动。",AutoSize=false,Location=new Point(217,267),Size=new Size(450,36)};Controls.Add(phase);
   line=new Panel{BackColor=Color.Transparent,Location=new Point(217,310),Size=new Size(428,8),Visible=false};line.Paint+=(s,e)=>{e.Graphics.SmoothingMode=SmoothingMode.AntiAlias;using(var b=new SolidBrush(Color.FromArgb(227,220,240)))e.Graphics.FillRectangle(b,0,0,line.Width,line.Height);if(displayed>=0){using(var b=new SolidBrush(accent))e.Graphics.FillRectangle(b,0,0,(int)(line.Width*displayed/100.0),line.Height);}};Controls.Add(line);
   percentage=new Label{Text="",AutoSize=false,Location=new Point(217,324),Size=new Size(430,25)};Controls.Add(percentage);
   secondary=Button("取消",new Point(426,367),109,false);Controls.Add(secondary);secondary.Click+=(s,e)=>{if(busy)RequestCancel();else Close();};
   primary=Button("安装",new Point(548,367),119,true);Controls.Add(primary);primary.Enabled=false;accept.CheckedChanged+=(s,e)=>{if(!busy&&!done)primary.Enabled=accept.Checked;};primary.Click+=(s,e)=>{if(done){if(primary.Text=="打开软件")Launch();else Close();}else BeginInstall();};
   FormClosing+=(s,e)=>{if(busy){e.Cancel=true;RequestCancel();}};
  }
  Button Button(string label,Point p,int width,bool primary){var b=new Button{Text=label,Location=p,Size=new Size(width,36),FlatStyle=FlatStyle.Flat,BackColor=primary?accent:Color.White,ForeColor=primary?Color.White:ink};b.FlatAppearance.BorderColor=Color.FromArgb(197,186,222);return b;}
  void RequestCancel(){if(cancel)return;if(MessageBox.Show(this,"确认取消安装？Windows Installer 将尝试回滚尚未提交的操作。","取消安装",MessageBoxButtons.YesNo,MessageBoxIcon.Question)!=DialogResult.Yes)return;cancel=true;secondary.Enabled=false;phase.Text="正在取消并等待 Windows Installer 回滚…";}
  static string SafeLocalPath(string value){
   if(String.IsNullOrWhiteSpace(value)||!Path.IsPathRooted(value)||value.IndexOf('"')>=0||value.StartsWith(@"\\"))throw new IOException("请选择本地磁盘上的非根目录。");
   string path=Path.GetFullPath(value),root=Path.GetPathRoot(path);
   if(String.IsNullOrEmpty(root)||String.Equals(path.TrimEnd('\\'),root.TrimEnd('\\'),StringComparison.OrdinalIgnoreCase)||path.Substring(root.Length).IndexOf(':')>=0)throw new IOException("请选择本地磁盘上的非根目录。");
   path=path.TrimEnd('\\');
   for(var d=new DirectoryInfo(path);d!=null;d=d.Parent){
    try{if((File.GetAttributes(d.FullName)&FileAttributes.ReparsePoint)!=0)throw new IOException("不支持通过符号链接或重解析点安装。");}
    catch(FileNotFoundException){}catch(DirectoryNotFoundException){}
   }
   return path;
  }
  static bool SamePath(string a,string b){return String.Equals(a,b,StringComparison.OrdinalIgnoreCase);}
  static void InstalledFiles(string path,bool exact){
   foreach(string name in new[]{"RyoLumeLauncher.pyw","version_info.py",Path.Combine("runtime","pythonw.exe")}){
    string file=Path.Combine(path,name);if(!File.Exists(file)||(File.GetAttributes(file)&FileAttributes.ReparsePoint)!=0)throw new IOException("未核实安装文件。");
   }
   SafeLocalPath(Path.Combine(path,"runtime"));
   if(exact&&!System.Text.RegularExpressions.Regex.IsMatch(File.ReadAllText(Path.Combine(path,"version_info.py")),@"(?m)^APP_VERSION\s*=\s*"+System.Text.RegularExpressions.Regex.Escape("\""+Build.Version+"\"")+@"\s*$"))throw new IOException("未核实安装版本。");
  }
  string ValidateDestination(){string path=SafeLocalPath(directory.Text);if(upgrade){if(!SamePath(path,SafeLocalPath(initialPath)))throw new IOException("已有安装必须使用原位置。");InstalledFiles(path,false);}else if(Directory.Exists(path)&&Directory.GetFileSystemEntries(path).Length!=0)throw new IOException("首次安装须选择空目录，避免覆盖其他文件。");return path;}
  void BeginInstall(){string target;try{target=ValidateDestination();}catch(Exception e){MessageBox.Show(this,e.Message);return;}busy=true;cancel=false;cancelSent=false;accept.Enabled=false;browse.Enabled=false;primary.Enabled=false;primary.Text="安装中";header.Text="正在安装 LumeGlide";phase.Text="正在核对内置安装包…";line.Visible=true;displayed=-1;lastReported=-1;verifiedTarget=null;line.Invalidate();new Thread(()=>Install(target)){IsBackground=true}.Start();}
  void UI(Action action){try{if(!IsDisposed)BeginInvoke(action);}catch(InvalidOperationException){}}
  internal static int ProgressPercent(long total,long ticks,int direction){if(total<=0)return -1;double current=direction>0?(double)ticks:(double)total-ticks;return (int)Math.Max(0,Math.Min(99,Math.Floor(current/total*100.0)));}
  void UpdateProgress(){int pc=ProgressPercent(total,ticks,direction);if(pc<0||pc==lastReported)return;lastReported=pc;UI(()=>{if(done)return;displayed=pc;percentage.Text="安装进度 "+pc+"%";line.Invalidate();});}
  int Callback(IntPtr ctx,uint type,uint record){try{uint kind=type&0xFF000000;if(cancel&&!cancelSent&&(kind==0x0A000000||kind==0x09000000||kind==0x08000000)){cancelSent=true;return 2;}
   if(kind==0x0A000000&&record!=0){int k=Native.MsiRecordGetInteger(record,1),v=Native.MsiRecordGetInteger(record,2);if(k==0&&v>0){total=v;direction=Native.MsiRecordGetInteger(record,3)==1?-1:1;ticks=direction>0?0:total;lastReported=-1;actionTicks=false;UI(()=>{phase.Text=cancelSent?"正在回滚…":"正在复制文件并注册安装…";});}else if(k==1){perAction=Math.Max(0,v);actionTicks=Native.MsiRecordGetInteger(record,3)==1;}else if(k==2&&v>0)ticks+=(long)direction*v;else if(k==3&&v>0)total+=v;UpdateProgress();return 1;}
   if(kind==0x09000000&&actionTicks){ticks+=(long)direction*perAction;UpdateProgress();return 1;}
   // No implicit approval to close apps, ignore files-in-use or accept unexpected errors.
   if(kind==0x05000000||kind==0x19000000)return 2;
   return 0;}catch{return 0;}}
  void Install(string target){string folder=null,msi=null;uint rc=1603;string failure=null;try{
   folder=Path.Combine(Path.GetTempPath(),"LumeGlideSetup-"+Guid.NewGuid().ToString("N"));Directory.CreateDirectory(folder);msi=Path.Combine(folder,"setup.msi");
   using(var input=Assembly.GetExecutingAssembly().GetManifestResourceStream("LumeGlide.Payload"))using(var output=new FileStream(msi,FileMode.CreateNew,FileAccess.Write,FileShare.None)){if(input==null)throw new IOException("缺少内置 MSI");input.CopyTo(output);}
   using(var stream=File.OpenRead(msi))using(var sha=SHA256.Create()){string h=BitConverter.ToString(sha.ComputeHash(stream)).Replace("-","").ToLowerInvariant();if(h!=Build.Sha)throw new IOException("安装包 SHA-256 不匹配。");}
   if(cancel){rc=1602;return;}UI(()=>{phase.Text="正在调用 Windows Installer…";});
   handler=Callback;IntPtr previous;Native.MsiSetInternalUI(2,IntPtr.Zero);uint setup=Native.MsiSetExternalUIRecord(handler,0x0400|0x0200|0x0100|0x0020|0x02000000,IntPtr.Zero,out previous);if(setup!=0)throw new IOException("无法注册 Windows Installer 进度: "+setup);
   try{rc=Native.MsiInstallProductW(msi,"INSTALLFOLDER=\""+target+"\" REBOOT=ReallySuppress MSIRESTARTMANAGERCONTROL=Disable");}finally{Native.MsiSetExternalUIRecord(null,0,IntPtr.Zero,out previous);GC.KeepAlive(handler);}
   if(rc==0){var installed=SafeLocalPath(RegisteredPath());if(!SamePath(installed,target))throw new IOException("安装完成但未能核实位置。");InstalledFiles(installed,true);verifiedTarget=installed;}

  }catch(Exception e){failure=e.Message;if(rc==0)rc=1603;}finally{try{if(msi!=null&&File.Exists(msi))File.Delete(msi);if(folder!=null&&Directory.Exists(folder))Directory.Delete(folder,false);}catch{}uint code=rc;string message=failure;UI(()=>Finish(code,message));}}
  void Finish(uint rc,string failure){busy=false;done=true;secondary.Enabled=true;secondary.Text="关闭";primary.Enabled=true;primary.Text="关闭";if(rc==0&&failure==null){header.Text="安装完成";phase.Text="已验证安装版本与路径。可以启动软件。";displayed=100;percentage.Text="安装进度 100%";primary.Text="打开软件";}else if(rc==1602){header.Text="安装已取消";phase.Text="Windows Installer 已返回取消。";}else if(rc==3010){header.Text="安装需要重启";phase.Text="Windows Installer 请求重启；请先保存其他工作，再自行重启。";}else{header.Text="安装未完成";phase.Text="错误代码 "+rc+(failure==null?"。请关闭运行中的旧版，再重新尝试。":" · "+failure);}line.Invalidate();}
  void Launch(){try{var path=SafeLocalPath(RegisteredPath());if(verifiedTarget==null||!SamePath(path,verifiedTarget))throw new IOException("未核实安装位置。");InstalledFiles(path,true);System.Diagnostics.Process.Start(new System.Diagnostics.ProcessStartInfo{FileName=Path.Combine(path,"runtime","pythonw.exe"),Arguments="-I -B \""+Path.Combine(path,"RyoLumeLauncher.pyw")+"\"",WorkingDirectory=path,UseShellExecute=false});Close();}catch(Exception ex){MessageBox.Show(this,ex.Message);}}

 }
 static class Entry { [STAThread] static void Main(){Application.EnableVisualStyles();Application.SetCompatibleTextRenderingDefault(false);Application.Run(new Wizard());} }
}
