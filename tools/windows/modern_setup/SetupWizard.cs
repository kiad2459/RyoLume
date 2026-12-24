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
  readonly Color paper=Visuals.Paper,ink=Visuals.Ink,accent=Visuals.Accent;
  readonly Label header,detail,phase,percentage,pathTitle;readonly Panel page;readonly StageRail stageRail;readonly PageTransition transition;readonly BrandSurface brand;readonly TextBox directory;readonly Button browse,primary,secondary;
  readonly Panel line;readonly CheckBox accept;readonly bool upgrade;readonly string initialPath;
  volatile bool busy,cancel;bool cancelSent,done;long total,ticks,perAction;int direction=1,lastReported=-1;bool actionTicks;string verifiedTarget;
  Native.Handler handler;
  int displayed=-1;
  string RegisteredPath(){ using(var k=RegistryKey.OpenBaseKey(RegistryHive.CurrentUser,RegistryView.Registry64).OpenSubKey(Build.RegistryKey)) return k==null?null:k.GetValue("InstallFolder") as string; }
  public Wizard(){
   Text="LumeGlide 安装向导";StartPosition=FormStartPosition.CenterScreen;Font=new Font("Microsoft YaHei UI",10f);BackColor=paper;ForeColor=ink;ClientSize=new Size(870,500);MinimumSize=new Size(870,500);MaximizeBox=false;AutoScaleMode=AutoScaleMode.Dpi;FormBorderStyle=FormBorderStyle.FixedDialog;
   try{Icon=System.Drawing.Icon.ExtractAssociatedIcon(Application.ExecutablePath);}catch{}
   brand=new BrandSurface{Dock=DockStyle.Left,Width=284};Controls.Add(brand);
   page=new Panel{Location=new Point(284,0),Size=new Size(586,500),BackColor=paper,Anchor=AnchorStyles.Top|AnchorStyles.Left|AnchorStyles.Right|AnchorStyles.Bottom};Controls.Add(page);
   stageRail=new StageRail{Location=new Point(32,28),Size=new Size(522,36),BackColor=paper};page.Controls.Add(stageRail);
   header=new Label{Text="欢迎使用 LumeGlide",Font=new Font("Microsoft YaHei UI",22f,FontStyle.Bold),AutoSize=false,Location=new Point(31,95),Size=new Size(527,52)};page.Controls.Add(header);
   detail=new Label{Text="轻盈的个人 AI Agent。安装程序将保留现有工作区和本地配置。",ForeColor=Visuals.Muted,AutoSize=false,Location=new Point(33,157),Size=new Size(522,45)};page.Controls.Add(detail);
   initialPath=RegisteredPath();upgrade=!String.IsNullOrWhiteSpace(initialPath);
   pathTitle=new Label{Text=upgrade?"现有安装位置":"安装位置",Font=new Font("Microsoft YaHei UI",10f,FontStyle.Bold),AutoSize=false,Location=new Point(33,218),Size=new Size(522,25)};page.Controls.Add(pathTitle);
   directory=new TextBox{Location=new Point(34,249),Size=new Size(406,33),Text=upgrade?initialPath:Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),"Programs",Build.Family),ReadOnly=true,BackColor=Color.White,ForeColor=ink,BorderStyle=BorderStyle.FixedSingle};page.Controls.Add(directory);
   browse=MakeButton("更改位置",new Point(451,243),104,false);browse.Enabled=!upgrade;page.Controls.Add(browse);browse.Click+=(s,e)=>{using(var dlg=new FolderBrowserDialog{Description="选择要安装 LumeGlide 的空目录",SelectedPath=directory.Text})if(dlg.ShowDialog(this)==DialogResult.OK)directory.Text=dlg.SelectedPath;};
   accept=new CheckBox{Text="我了解此安装程序尚无可信发布者签名，并同意 MIT 许可。",AutoSize=false,Location=new Point(34,300),Size=new Size(522,42),ForeColor=ink};page.Controls.Add(accept);
   phase=new Label{Text=upgrade?"将使用已安装位置，保留数据。":"安装后可直接启动。",ForeColor=Visuals.Muted,AutoSize=false,Location=new Point(35,353),Size=new Size(519,48)};page.Controls.Add(phase);
   line=new Panel{BackColor=paper,Location=new Point(35,304),Size=new Size(518,13),Visible=false};line.Paint+=(s,e)=>{var g=e.Graphics;g.SmoothingMode=SmoothingMode.AntiAlias;using(var rail=Visuals.Round(new RectangleF(0,0,line.Width,line.Height),line.Height/2f))using(var fill=new SolidBrush(Visuals.Pale))g.FillPath(fill,rail);if(displayed>0){float width=line.Width*displayed/100f;using(var clip=Visuals.Round(new RectangleF(0,0,line.Width,line.Height),line.Height/2f)){g.SetClip(clip);using(var b=new LinearGradientBrush(new RectangleF(0,0,line.Width,line.Height),accent,Color.FromArgb(156,131,217),LinearGradientMode.Horizontal))using(var bar=Visuals.Round(new RectangleF(0,0,width,line.Height),line.Height/2f))g.FillPath(b,bar);g.ResetClip();}}};page.Controls.Add(line);
   percentage=new Label{Text="",Font=new Font("Microsoft YaHei UI",11f,FontStyle.Bold),ForeColor=accent,AutoSize=false,Location=new Point(35,327),Size=new Size(517,25)};page.Controls.Add(percentage);
   secondary=MakeButton("取消",new Point(303,436),104,false);page.Controls.Add(secondary);secondary.Click+=(s,e)=>{if(busy)RequestCancel();else Close();};
   primary=MakeButton("安装",new Point(421,436),134,true);page.Controls.Add(primary);primary.Enabled=false;accept.CheckedChanged+=(s,e)=>{if(!busy&&!done)primary.Enabled=accept.Checked;};primary.Click+=(s,e)=>{if(done){if(primary.Text=="打开软件")Launch();else Close();}else BeginInstall();};
   transition=new PageTransition();page.Controls.Add(transition);
   Shown+=(s,e)=>{if(!upgrade)accept.Focus();else secondary.Focus();};FormClosing+=(s,e)=>{if(busy){e.Cancel=true;RequestCancel();}};
  }
  Button MakeButton(string label,Point p,int width,bool primary){return new SoftButton(primary){Text=label,Location=p,Size=new Size(width,42),Font=new Font("Microsoft YaHei UI",10f,primary?FontStyle.Bold:FontStyle.Regular)};}
  void ShowStage(int stage,bool halted){stageRail.Stage=stage;stageRail.Halted=halted;stageRail.Invalidate();stageRail.AccessibleName=halted?"安装未完成":stage==0?"准备安装":stage==1?"正在安装":"安装完成";brand.Stage=stage;}
  void HideWelcomeFields(){pathTitle.Visible=false;directory.Visible=false;browse.Visible=false;accept.Visible=false;}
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
  void BeginInstall(){string target;try{target=ValidateDestination();}catch(Exception e){MessageBox.Show(this,e.Message);return;}
   Bitmap old=transition.Snapshot(page);busy=true;cancel=false;cancelSent=false;accept.Enabled=false;browse.Enabled=false;primary.Enabled=false;primary.Text="安装中";header.Text="正在安装 LumeGlide";detail.Text="正在验证安装包，然后由 Windows Installer 完成安装。请保持此窗口打开。";HideWelcomeFields();ShowStage(1,false);phase.Text="正在核对内置安装包…";line.Visible=true;displayed=-1;lastReported=-1;verifiedTarget=null;percentage.Text="正在准备安装…";line.Invalidate();transition.Start(old,page);new Thread(()=>Install(target)){IsBackground=true}.Start();}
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
  void Finish(uint rc,string failure){Bitmap old=transition.Snapshot(page);busy=false;done=true;secondary.Enabled=true;secondary.Text="关闭";primary.Enabled=true;primary.Text="关闭";bool success=rc==0&&failure==null;ShowStage(success?2:1,!success);
   if(success){header.Text="安装完成";detail.Text="LumeGlide 已准备就绪。既有个人配置和会话文件可继续使用。";phase.Text="已验证安装版本与路径。可以启动软件。";displayed=100;percentage.Text="安装进度 100%";primary.Text="打开软件";}
   else if(rc==1602){header.Text="安装已取消";detail.Text="已结束本次安装，您可以关闭向导。";phase.Text="Windows Installer 已返回取消。";}
   else if(rc==3010){header.Text="安装需要重启";detail.Text="请保存其他工作，重启后再启动软件。";phase.Text="Windows Installer 请求重启；请先保存其他工作，再自行重启。";}
   else{header.Text="安装未完成";detail.Text="未验证安装成功，软件不会自动启动。";phase.Text="错误代码 "+rc+(failure==null?"。请关闭运行中的旧版，再重新尝试。":" · "+failure);}
   if(!success){secondary.Visible=false;percentage.Text=displayed<0?"安装未完成":"最后报告进度 "+displayed+"%";}line.Invalidate();transition.Start(old,page);}
  void Launch(){try{var path=SafeLocalPath(RegisteredPath());if(verifiedTarget==null||!SamePath(path,verifiedTarget))throw new IOException("未核实安装位置。");InstalledFiles(path,true);System.Diagnostics.Process.Start(new System.Diagnostics.ProcessStartInfo{FileName=Path.Combine(path,"runtime","pythonw.exe"),Arguments="-I -B \""+Path.Combine(path,"RyoLumeLauncher.pyw")+"\"",WorkingDirectory=path,UseShellExecute=false});Close();}catch(Exception ex){MessageBox.Show(this,ex.Message);}}

 }
 static class Entry { [STAThread] static void Main(){Application.EnableVisualStyles();Application.SetCompatibleTextRenderingDefault(false);Application.Run(new Wizard());} }
}
