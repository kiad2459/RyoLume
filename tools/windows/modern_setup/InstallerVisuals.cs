using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Drawing;
using System.Drawing.Drawing2D;
using System.Drawing.Imaging;
using System.Globalization;
using System.IO;
using System.Reflection;
using System.Runtime.InteropServices;
using System.Text.RegularExpressions;
using System.Windows.Forms;
using System.Xml;

namespace LumeGlideSetup {
 static class Visuals {
  internal static readonly Color Paper=Color.FromArgb(250,248,253), Ink=Color.FromArgb(43,36,55), Muted=Color.FromArgb(98,88,116), Accent=Color.FromArgb(107,91,168), Pale=Color.FromArgb(236,230,246);
  [DllImport("user32.dll",SetLastError=true)] static extern bool SystemParametersInfo(uint action,uint param,out int value,uint flags);
  internal static readonly bool Motion=ReadMotion();
  static bool ReadMotion(){int value;return !SystemParametersInfo(0x1042,0,out value,0)||value!=0;}
  internal static GraphicsPath Round(RectangleF r,float radius) {
   var p=new GraphicsPath();float d=Math.Min(2*radius,Math.Min(r.Width,r.Height));if(d<1){p.AddRectangle(r);return p;}
   p.AddArc(r.X,r.Y,d,d,180,90);p.AddArc(r.Right-d,r.Y,d,d,270,90);p.AddArc(r.Right-d,r.Bottom-d,d,d,0,90);p.AddArc(r.X,r.Bottom-d,d,d,90,90);p.CloseFigure();return p;
  }
  internal static float Clamp(float v){return Math.Max(0f,Math.Min(1f,v));}
  internal static float Ease(float v){v=Clamp(v);return v*v*(3-2*v);}
 }
 // Read the exact application SVG, not an independent font or imitation.
 internal sealed class BrandStroke {
  readonly PointF[] points;readonly float[] distances;
  internal readonly float Width, Length;internal readonly PointF Center;
  internal BrandStroke(GraphicsPath path,float width) {
   Width=width;var bounds=path.GetBounds();Center=new PointF(bounds.X+bounds.Width/2,bounds.Y+bounds.Height/2);
   path.Flatten(null,.15f);points=path.PathPoints;distances=new float[points.Length];
   for(int i=1;i<points.Length;i++){float dx=points[i].X-points[i-1].X,dy=points[i].Y-points[i-1].Y;distances[i]=distances[i-1]+(float)Math.Sqrt(dx*dx+dy*dy);}Length=distances[distances.Length-1];
  }
  internal PointF At(float distance) {
   distance=Math.Max(0,Math.Min(Length,distance));int i=Array.BinarySearch(distances,distance);
   if(i>=0)return points[i];i=~i;if(i<=0)return points[0];if(i>=points.Length)return points[points.Length-1];
   float range=distances[i]-distances[i-1],t=range==0?0:(distance-distances[i-1])/range;
   return new PointF(points[i-1].X+(points[i].X-points[i-1].X)*t,points[i-1].Y+(points[i].Y-points[i-1].Y)*t);
  }
  internal void Draw(Graphics g,Pen p,float from,float to) {
   from=Math.Max(0,from);to=Math.Min(Length,to);if(to<=from)return;
   var list=new List<PointF>();list.Add(At(from));
   for(int i=1;i<points.Length-1;i++)if(distances[i]>from&&distances[i]<to)list.Add(points[i]);
   list.Add(At(to));g.DrawLines(p,list.ToArray());
  }
 }
 internal sealed class BrandSurface : Control {
  readonly List<BrandStroke> ink=new List<BrandStroke>(),stars=new List<BrandStroke>();
  readonly List<Tuple<PointF,float>> sparks=new List<Tuple<PointF,float>>();
  readonly Stopwatch clock=new Stopwatch();readonly Timer timer=new Timer();
  float length;int stage;
  internal float InkFraction{get{return Visuals.Motion?Visuals.Clamp((float)clock.Elapsed.TotalMilliseconds/1950f):1;}}
  internal bool Stamped{get{return !Visuals.Motion||clock.Elapsed.TotalMilliseconds>=2300;}}
  internal int Stage{get{return stage;}set{stage=value;Invalidate();}}
  internal BrandSurface(){
   SetStyle(ControlStyles.AllPaintingInWmPaint|ControlStyles.UserPaint|ControlStyles.OptimizedDoubleBuffer|ControlStyles.ResizeRedraw,true);
   AccessibleName="LumeGlide 品牌签名";TabStop=false;ReadBrand();
   timer.Interval=16;timer.Tick+=(s,e)=>{if(Visible&&FindForm()!=null&&FindForm().WindowState!=FormWindowState.Minimized)Invalidate();};
   HandleCreated+=(s,e)=>{clock.Restart();if(Visuals.Motion)timer.Start();};HandleDestroyed+=(s,e)=>timer.Stop();
  }
  protected override void Dispose(bool disposing){if(disposing)timer.Dispose();base.Dispose(disposing);}
  static float N(string s){return float.Parse(s,CultureInfo.InvariantCulture);}
  static PointF Point(MatchCollection parts,ref int i){return new PointF(N(parts[i++].Value),N(parts[i++].Value));}
  static BrandStroke Parse(string data,float width){
   var parts=Regex.Matches(data,@"[MLQC]|[-+]?(?:\d*\.\d+|\d+)");int i=0;PointF current=PointF.Empty;
   using(var path=new GraphicsPath()){
    while(i<parts.Count){string cmd=parts[i++].Value;if(cmd=="M"){current=Point(parts,ref i);path.StartFigure();}
     else if(cmd=="L"){PointF end=Point(parts,ref i);path.AddLine(current,end);current=end;}
     else if(cmd=="Q"){PointF mid=Point(parts,ref i),end=Point(parts,ref i);PointF a=new PointF(current.X+2*(mid.X-current.X)/3,current.Y+2*(mid.Y-current.Y)/3),b=new PointF(end.X+2*(mid.X-end.X)/3,end.Y+2*(mid.Y-end.Y)/3);path.AddBezier(current,a,b,end);current=end;}
     else if(cmd=="C"){PointF a=Point(parts,ref i),b=Point(parts,ref i),end=Point(parts,ref i);path.AddBezier(current,a,b,end);current=end;}
     else throw new InvalidDataException("Unsupported official signature command");
    }
    return new BrandStroke(path,width);
   }
  }
  void ReadBrand(){
   using(var stream=Assembly.GetExecutingAssembly().GetManifestResourceStream("LumeGlide.Wordmark")){
    if(stream==null)throw new InvalidDataException("Missing application wordmark");
    var svg=new XmlDocument();svg.XmlResolver=null;svg.Load(stream);
    var paths=svg.SelectNodes("//*[local-name()='path']");
    foreach(XmlElement e in paths){string kind=e.GetAttribute("class");if(kind.Contains("orbit-flow"))continue;
     string w=e.GetAttribute("stroke-width");float width=w.Length==0?5.5f:N(w);
     var stroke=Parse(e.GetAttribute("d"),width);
     if(kind.Contains("orbit-star"))stars.Add(stroke);
     else{ink.Add(stroke);length+=stroke.Length;}
    }
    foreach(XmlElement e in svg.SelectNodes("//*[local-name()='circle']"))sparks.Add(Tuple.Create(new PointF(N(e.GetAttribute("cx")),N(e.GetAttribute("cy"))),N(e.GetAttribute("r"))));
   }
   if(ink.Count<12||stars.Count!=2)throw new InvalidDataException("Incorrect official signature geometry");
  }
  static Pen RoundedPen(Color color,float width){return new Pen(color,width){StartCap=LineCap.Round,EndCap=LineCap.Round,LineJoin=LineJoin.Round};}
  void DrawBrand(Graphics g,RectangleF panel) {
   float scale=Math.Min(panel.Width/424f,panel.Height/165f),x=panel.X+(panel.Width-424*scale)/2,y=panel.Y+(panel.Height-165*scale)/2;
   GraphicsState state=g.Save();g.TranslateTransform(x,y);g.ScaleTransform(scale,scale);g.TranslateTransform(-8,-15);
   float remain=InkFraction*length;PointF pen=PointF.Empty;bool active=false;
   foreach(var stroke in ink){float painted=Math.Min(remain,stroke.Length);if(painted>0){using(var p=RoundedPen(Color.FromArgb(242,232,255),stroke.Width))stroke.Draw(g,p,0,painted);pen=stroke.At(painted);active=painted<stroke.Length;}remain-=stroke.Length;if(remain<=0)break;}
   if(InkFraction<1&&active){using(var b=new SolidBrush(Color.White))g.FillEllipse(b,pen.X-2.5f,pen.Y-2.5f,5,5);}
   float time=(float)clock.Elapsed.TotalMilliseconds;
   if(InkFraction>=1){
    for(int i=0;i<stars.Count;i++){var star=stars[i];float v=Visuals.Motion?Visuals.Clamp((time-1950-i*18)/265):1;if(v<=0)continue;
     float z=v<.52f?1.32f-.5f*Visuals.Ease(v/.52f):v<.82f?.82f+.24f*Visuals.Ease((v-.52f)/.3f):1.06f-.06f*Visuals.Ease((v-.82f)/.18f);
     GraphicsState stamp=g.Save();g.TranslateTransform(star.Center.X,star.Center.Y-5*(1-v));g.ScaleTransform(z,z);g.TranslateTransform(-star.Center.X,-star.Center.Y);
     using(var p=RoundedPen(Color.FromArgb((int)(255*Math.Min(1,v*3)),235,211,255),star.Width))star.Draw(g,p,0,star.Length);g.Restore(stamp);
    }
    if(Stamped){foreach(var s in sparks)using(var b=new SolidBrush(Color.FromArgb(223,196,247)))g.FillEllipse(b,s.Item1.X-s.Item2,s.Item1.Y-s.Item2,2*s.Item2,2*s.Item2);
     if(Visuals.Motion){for(int i=ink.Count-2;i<ink.Count;i++){var rail=ink[i];float center=(time-2300)%(i==ink.Count-2?4200:5600)/(i==ink.Count-2?4200f:5600f)*rail.Length;
      for(int j=-6;j<=6;j++){float a=center+j*rail.Length/70,b=a+rail.Length/70;using(var p=RoundedPen(Color.FromArgb((int)(150*(1-Math.Abs(j)/7f)),255,255,255),rail.Width*.85f))rail.Draw(g,p,a,b);}
     }}
    }
   }
   g.Restore(state);
  }
  protected override void OnPaint(PaintEventArgs e){
   var g=e.Graphics;g.SmoothingMode=SmoothingMode.AntiAlias;g.TextRenderingHint=System.Drawing.Text.TextRenderingHint.ClearTypeGridFit;
   var r=ClientRectangle;using(var b=new LinearGradientBrush(r,Color.FromArgb(37,28,60),Color.FromArgb(79,57,125),LinearGradientMode.ForwardDiagonal))g.FillRectangle(b,r);
   using(var p=new Pen(Color.FromArgb(32,230,216,255),1f)){for(int i=0;i<4;i++){float offset=i*23;g.DrawBezier(p,-40,r.Height*.63f+offset,r.Width*.38f,r.Height*.46f+offset,r.Width*.88f,r.Height*.92f+offset,r.Width+36,r.Height*.72f+offset);}}
   float m=r.Width*.09f;using(var f=new Font("Segoe UI",9f,FontStyle.Bold))using(var b=new SolidBrush(Color.FromArgb(209,194,239)))g.DrawString("LUMEGLIDE  /  INSTALLER",f,b,m,32);
   DrawBrand(g,new RectangleF(m,r.Height*.22f,r.Width-2*m,r.Height*.28f));
   using(var f=new Font("Microsoft YaHei UI",13f,FontStyle.Regular))using(var b=new SolidBrush(Color.FromArgb(245,237,255)))g.DrawString("让灵感轻盈落地",f,b,m,r.Height*.49f);
   using(var f=new Font("Segoe UI",9f))using(var b=new SolidBrush(Color.FromArgb(205,190,232)))g.DrawString("WINDOWS  x64",f,b,m,r.Height-81);
   using(var p=new Pen(Color.FromArgb(110,234,219,255),1))using(var b=new SolidBrush(Color.FromArgb(40,255,255,255)))using(var box=Visuals.Round(new RectangleF(m,r.Height-48,r.Width-2*m,26),13)){g.FillPath(b,box);g.DrawPath(p,box);}
   using(var f=new Font("Segoe UI",9f,FontStyle.Bold))using(var b=new SolidBrush(Color.FromArgb(240,228,255)))g.DrawString(Build.Version,f,b,m+11,r.Height-44);
  }
 }
 internal sealed class StageRail : Control {
  internal int Stage=0;internal bool Halted=false;
  internal StageRail(){SetStyle(ControlStyles.AllPaintingInWmPaint|ControlStyles.UserPaint|ControlStyles.OptimizedDoubleBuffer|ControlStyles.ResizeRedraw,true);TabStop=false;}
  protected override void OnPaint(PaintEventArgs e){
   var g=e.Graphics;g.SmoothingMode=SmoothingMode.AntiAlias;
   string[] labels={"准备安装",Halted?"安装未完成":"正在安装","完成"};
   float spacing=Width/3f;
   using(var p=new Pen(Color.FromArgb(211,201,230),1.5f)){for(int i=1;i<3;i++)g.DrawLine(p,i*spacing-23,17,i*spacing-8,17);}
   for(int i=0;i<3;i++){
    float x=i*spacing+1;bool current=i==Stage,finished=i<Stage;Color fg=current&&Halted?Color.FromArgb(142,99,58):current||finished?Visuals.Accent:Visuals.Muted;
    using(var b=new SolidBrush(finished||current?fg:Visuals.Pale))g.FillEllipse(b,x,5,24,24);
    using(var f=new Font("Segoe UI",9f,FontStyle.Bold)){TextRenderer.DrawText(g,finished?"✓":(i+1).ToString("00"),f,new Rectangle((int)x,5,24,24),finished||current?Color.White:Visuals.Muted,TextFormatFlags.HorizontalCenter|TextFormatFlags.VerticalCenter|TextFormatFlags.NoPadding);}
    using(var f=new Font("Microsoft YaHei UI",9f,current?FontStyle.Bold:FontStyle.Regular))TextRenderer.DrawText(g,labels[i],f,new Rectangle((int)x+31,3,(int)spacing-35,28),fg,TextFormatFlags.VerticalCenter|TextFormatFlags.EndEllipsis|TextFormatFlags.NoPadding);
   }
  }
 }
 internal sealed class SoftButton : Button {
  readonly bool primary;bool hover,down;
  internal SoftButton(bool primary){this.primary=primary;FlatStyle=FlatStyle.Flat;FlatAppearance.BorderSize=0;UseVisualStyleBackColor=false;SetStyle(ControlStyles.AllPaintingInWmPaint|ControlStyles.UserPaint|ControlStyles.OptimizedDoubleBuffer,true);Cursor=Cursors.Hand;}
  protected override void OnMouseEnter(EventArgs e){hover=true;Invalidate();base.OnMouseEnter(e);}
  protected override void OnMouseLeave(EventArgs e){hover=down=false;Invalidate();base.OnMouseLeave(e);}
  protected override void OnMouseDown(MouseEventArgs e){down=true;Invalidate();base.OnMouseDown(e);}
  protected override void OnMouseUp(MouseEventArgs e){down=false;Invalidate();base.OnMouseUp(e);}
  protected override void OnEnabledChanged(EventArgs e){Invalidate();base.OnEnabledChanged(e);}
  protected override void OnPaint(PaintEventArgs e){
   var g=e.Graphics;g.SmoothingMode=SmoothingMode.AntiAlias;g.Clear(Parent==null?Visuals.Paper:Parent.BackColor);
   var rect=new RectangleF(1,1,Width-3,Height-3);
   Color bg=primary?(Enabled?(down?Color.FromArgb(83,66,142):hover?Color.FromArgb(119,100,185):Visuals.Accent):Color.FromArgb(229,223,241)):(hover?Visuals.Pale:Color.White);
   Color fg=primary?(Enabled?Color.White:Color.FromArgb(126,113,151)):(Enabled?Visuals.Ink:Visuals.Muted);
   using(var path=Visuals.Round(rect,9))using(var b=new SolidBrush(bg))using(var p=new Pen(primary?bg:Color.FromArgb(214,206,232),1f)){g.FillPath(b,path);g.DrawPath(p,path);}
   if(Focused&&ShowFocusCues){using(var p=new Pen(Visuals.Accent,1){DashStyle=DashStyle.Dot})using(var path=Visuals.Round(new RectangleF(4,4,Width-9,Height-9),7))g.DrawPath(p,path);}
   TextRenderer.DrawText(g,Text,Font,ClientRectangle,fg,TextFormatFlags.HorizontalCenter|TextFormatFlags.VerticalCenter|TextFormatFlags.NoPadding);
  }
 }
 // Real screen transition: snapshots of actual adjacent WinForms pages. No
 // simulated MSI state; only the presentation interpolates for 240ms.
 internal sealed class PageTransition : Control {
  Bitmap before,after;readonly Timer timer=new Timer();readonly Stopwatch time=new Stopwatch();
  internal bool Animating{get{return timer.Enabled;}}
  internal PageTransition(){SetStyle(ControlStyles.AllPaintingInWmPaint|ControlStyles.UserPaint|ControlStyles.OptimizedDoubleBuffer,true);Visible=false;TabStop=false;timer.Interval=16;timer.Tick+=(s,e)=>{if(time.ElapsedMilliseconds>=240)Stop();else Invalidate();};}
  internal Bitmap Snapshot(Control page){if(!Visuals.Motion)return null;Stop();Bitmap b=null;try{b=new Bitmap(Math.Max(1,page.Width),Math.Max(1,page.Height));page.DrawToBitmap(b,new Rectangle(Point.Empty,b.Size));return b;}catch{if(b!=null)b.Dispose();return null;}}
  internal void Start(Bitmap old,Control page){
   if(old==null)return;try{before=old;after=new Bitmap(page.Width,page.Height);page.DrawToBitmap(after,new Rectangle(Point.Empty,after.Size));Bounds=page.ClientRectangle;BringToFront();Visible=true;time.Restart();timer.Start();Invalidate();}
   catch{Stop();}
  }
  internal void Stop(){timer.Stop();Visible=false;if(before!=null){before.Dispose();before=null;}if(after!=null){after.Dispose();after=null;}}
  protected override void Dispose(bool disposing){if(disposing){Stop();timer.Dispose();}base.Dispose(disposing);}
  protected override void OnPaint(PaintEventArgs e){if(before==null||after==null)return;float t=Visuals.Ease((float)time.ElapsedMilliseconds/240f);var g=e.Graphics;g.Clear(Visuals.Paper);g.DrawImage(before,new Rectangle(-(int)(12*t),0,Width,Height));
   using(var a=new ImageAttributes()){var matrix=new ColorMatrix();matrix.Matrix33=t;a.SetColorMatrix(matrix);g.DrawImage(after,new Rectangle((int)(12*(1-t)),0,Width,Height),0,0,after.Width,after.Height,GraphicsUnit.Pixel,a);}}
 }
}
