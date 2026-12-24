using System.Diagnostics;
using System.Numerics;
using System.Runtime.InteropServices;
using System.Text.Json;
using Windows.Graphics.Capture;
using Windows.Graphics.DirectX;
using Windows.Graphics.DirectX.Direct3D11;
using Vortice.Direct3D11;
using Vortice.Direct3D;
using Vortice.DXGI;
using Vortice.D3DCompiler;

// Interactive experimental lab. Only the official Windows picker may select a live source. No frame readback, no frame storage, no network.
static class Probe {
    [DllImport("d3d11.dll")] static extern int D3D11CreateDevice(nint adapter,int driver,nint software,uint flags,nint levels,uint levelCount,uint sdk,out nint dev,out uint lvl,out nint ctx);
    [DllImport("d3d11.dll")] static extern int CreateDirect3D11DeviceFromDXGIDevice(nint dxgi,out nint obj);
    [DllImport("user32.dll")] static extern nint GetForegroundWindow();
    [DllImport("user32.dll",SetLastError=true)] static extern bool SetWindowDisplayAffinity(nint hwnd,uint affinity);
    [DllImport("user32.dll")] static extern bool IsWindow(nint hwnd);
    [DllImport("user32.dll")] static extern bool IsWindowVisible(nint hwnd);
    [DllImport("user32.dll")] static extern bool IsIconic(nint hwnd);
    [DllImport("user32.dll")] static extern uint GetWindowThreadProcessId(nint hwnd,out uint pid);
    [DllImport("user32.dll")] static extern bool GetWindowRect(nint hwnd,out Rect bounds);
    [DllImport("user32.dll")] static extern bool SetWindowPos(nint hwnd,nint after,int x,int y,int w,int h,uint flags);
    [DllImport("user32.dll")] static extern bool SetForegroundWindow(nint hwnd);
    [StructLayout(LayoutKind.Sequential)] struct Rect{public int Left,Top,Right,Bottom;}
    sealed class BackdropForm:Form{
        protected override bool ShowWithoutActivation=>true;
        protected override CreateParams CreateParams {get{var c=base.CreateParams;c.ExStyle|=0x08000000|0x80;return c;}}
    }
    static void Emit(string evt,string? detail=null){Console.WriteLine(JsonSerializer.Serialize(new{eventName=evt,detail}));Console.Out.Flush();}
    static bool OwnHost(nint h,int p){return h!=0&&p>0&&IsWindow(h)&&GetWindowThreadProcessId(h,out uint p2)!=0&&p2==p;}
    [ComImport,Guid("A9B3D012-3DF2-4EE3-B8D1-8695F457D3C1"),InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    interface ISurfaceAccess { [PreserveSig] int GetInterface(ref Guid iid,out nint item); }
    static (IDirect3DDevice,ID3D11Device,ID3D11DeviceContext) Device(){
        nint dev=0,ctx=0,dxgi=0,unknown=0;
        try{
            Marshal.ThrowExceptionForHR(D3D11CreateDevice(0,1,0,0x20,0,0,7,out dev,out _,out ctx));
            Guid iid=new("54EC77FA-1377-44E6-8C32-88FD5F44C84C");
            Marshal.ThrowExceptionForHR(Marshal.QueryInterface(dev,ref iid,out dxgi));
            Marshal.ThrowExceptionForHR(CreateDirect3D11DeviceFromDXGIDevice(dxgi,out unknown));
            var winrt=WinRT.MarshalInterface<IDirect3DDevice>.FromAbi(unknown);
            var v=new ID3D11Device(dev);dev=0;
            var c=new ID3D11DeviceContext(ctx);ctx=0;
            return (winrt,v,c);
        }finally{foreach(var p in new[]{unknown,dxgi,ctx,dev})if(p!=0)Marshal.Release(p);}
    }
    static (string name,uint vendor,ulong memory) AdapterInfo(ID3D11Device d){
        using var dx=d.QueryInterface<IDXGIDevice>();
        dx.GetAdapter(out var adapter).CheckError();
        using(adapter){var a=adapter.Description;return (a.Description,a.VendorId,(ulong)a.DedicatedVideoMemory);}
    }
    static (int cap,float scale) RenderPolicy(uint vendor,ulong memory,int requested,string profile){
        bool highNvidia=vendor==0x10de&&memory>=8UL*1024*1024*1024;
        bool discrete=memory>=4UL*1024*1024*1024;
        int cap=requested!=0?requested:profile=="performance"?30:discrete?60:30;
        float scale=profile=="performance"?.5f:profile=="quality"?(highNvidia?1f:discrete?.85f:.65f):cap==30?.5f:.75f;
        return(cap,scale);
    }
    static void AdapterTest(){
        try{
            var (wr,d,c)=Device();using(wr)using(d)using(c){
                var a=AdapterInfo(d);
                foreach(var profile in new[]{"auto","performance","quality"}){
                    var p=RenderPolicy(a.vendor,a.memory,0,profile);
                    Emit("adapter",$"{a.name} | vendor 0x{a.vendor:X4} | {a.memory/1073741824.0:F1} GiB | {profile}: {p.cap} FPS / {p.scale*100:F0}%");
                }
                if(RenderPolicy(0x10de,12UL<<30,0,"quality")!=(60,1f)||RenderPolicy(0x8086,0,0,"auto")!=(30,.5f)||RenderPolicy(0x10de,12UL<<30,120,"performance")!=(120,.5f))throw new Exception("GPU policy mismatch");
                Emit("adapter_verified","Actual D3D11 adapter detected; NVIDIA/integrated/manual policy fixtures passed.");
            }
        }catch(Exception e){Emit("error",e.Message);Environment.ExitCode=1;}
    }
    static ID3D11Texture2D Texture(IDirect3DSurface surface){
        nint abi=0,p=0;object? obj=null;
        try{
            abi=WinRT.MarshalInterface<IDirect3DSurface>.FromManaged(surface);
            obj=Marshal.GetObjectForIUnknown(abi);
            Guid iid=new("6F15AAF2-D208-4E89-9AB4-489535D34F9C");
            Marshal.ThrowExceptionForHR(((ISurfaceAccess)obj).GetInterface(ref iid,out p));
            var tex=new ID3D11Texture2D(p);p=0;return tex;
        }finally{if(p!=0)Marshal.Release(p);if(obj!=null&&Marshal.IsComObject(obj))Marshal.ReleaseComObject(obj);if(abi!=0)Marshal.Release(abi);}
    }
    const string VS=@"struct O{float4 p:SV_Position;float2 uv:TEXCOORD0;};O main(uint i:SV_VertexID){O o;o.uv=float2((i<<1)&2,i&2);o.p=float4(o.uv*float2(2,-2)+float2(-1,1),0,1);return o;}";
    const string SAMPLE=@"Texture2D<float4> scene:register(t0);SamplerState smp:register(s0);float4 main(float4 p:SV_Position,float2 uv:TEXCOORD0):SV_Target{return scene.Sample(smp,uv);}";
    const string LENS=@"Texture2D<float4> scene:register(t0);SamplerState smp:register(s0);
cbuffer Params:register(b0){float4 crop;float4 opt;float4 surfaces[8];};
float rr(float2 p,float2 hs,float radius,float asp){float2 q=abs(p*float2(asp,1))-hs*float2(asp,1)+radius;return length(max(q,0.))+min(max(q.x,q.y),0.)-radius;}
float2 nn(float2 p,float2 hs,float r,float asp){float2 n=float2(rr(p+float2(.001,0),hs,r,asp)-rr(p-float2(.001,0),hs,r,asp),rr(p+float2(0,.001),hs,r,asp)-rr(p-float2(0,.001),hs,r,asp));return normalize(n+1e-6);}
float4 main(float4 pos:SV_Position,float2 uv:TEXCOORD0):SV_Target{
float asp=max(.25,opt.w);float2 p=uv-.5,hs=float2(.493,.49);float radius=.032;
float d=rr(p,hs,radius,asp),band=.030,bend=.059,specBand=.008;
float inside=1.-smoothstep(-.0015,.002,d),edge=exp(-pow((d+.012)/band,2.))*inside;
float2 n=nn(p,hs,radius,asp);
[unroll]for(int k=0;k<8;k++){
 float4 v=surfaces[k];if(v.z>0.&&v.w>0.){
  float2 q=uv-v.xy;float small=min(v.z*asp,v.w),r=small*.72;
  // Early box test limits SDF work to nearby controls.
  if(abs(q.x)<v.z+.012 && abs(q.y)<v.w+.012){
    float z=rr(q,v.zw,r,asp),b=max(.004,small*.55),ii=1.-smoothstep(-.001,.001,z);
    float e=exp(-pow((z+b*.4)/b,2.))*ii;
    if(e>edge){d=z;band=b;bend=min(.04,b*1.8);specBand=max(.0018,b*.31);inside=ii;edge=e;n=nn(q,v.zw,r,asp);}
  }
 }
}
float2 q=uv-n*float2(1./asp,1)*bend*edge*opt.x;float2 su=crop.xy+saturate(q)*crop.zw;
float spectral=exp(-pow((d+.004)/specBand,2.))*inside*min(.008,band*.30)*opt.x;
float2 dispersion=n*float2(1./asp,1)*spectral*crop.zw;
float3 col=scene.Sample(smp,su).rgb;
col.r=scene.Sample(smp,clamp(su+dispersion,crop.xy,crop.xy+crop.zw)).r;col.b=scene.Sample(smp,clamp(su-dispersion,crop.xy,crop.xy+crop.zw)).b;
float2 b=.0025*opt.y*crop.zw;
float3 blur=(scene.Sample(smp,clamp(su+b,crop.xy,crop.xy+crop.zw)).rgb+scene.Sample(smp,clamp(su-b,crop.xy,crop.xy+crop.zw)).rgb+scene.Sample(smp,clamp(su+float2(b.x,-b.y),crop.xy,crop.xy+crop.zw)).rgb+scene.Sample(smp,clamp(su+float2(-b.x,b.y),crop.xy,crop.xy+crop.zw)).rgb)*.25;
col=lerp(col,blur,opt.y*.65);float rim=exp(-pow((d+.002)/max(.0015,specBand*.36),2.))*inside;float light=max(0,dot(n,normalize(float2(-.7,-.7))));
float bright=dot(col,float3(.2126,.7152,.0722));col+=float3(.95,.94,.99)*rim*(.10+.52*light)*(.3+.7*bright)*opt.z;col-=float3(.06,.045,.075)*edge*(1.-light)*opt.z;return float4(col,1);}";
    sealed class GpuLens:IDisposable{
        readonly ID3D11Device d;readonly ID3D11DeviceContext c;readonly ID3D11VertexShader vs;
        readonly ID3D11PixelShader lens;readonly ID3D11SamplerState sampler;readonly ID3D11Buffer paramBuffer;readonly float scale;readonly Vector4[] parameters=new Vector4[10];
        ID3D11Texture2D? input,output;ID3D11ShaderResourceView? srv;ID3D11RenderTargetView? rtv;
        uint w,h,ow,oh;
        public GpuLens(ID3D11Device dev,ID3D11DeviceContext ctx,float renderScale){
            d=dev;c=ctx;scale=renderScale;paramBuffer=d.CreateBuffer(160,BindFlags.ConstantBuffer,ResourceUsage.Default,CpuAccessFlags.None,ResourceOptionFlags.None,0);
            vs=d.CreateVertexShader(Compiler.Compile(VS,"main","fixture-vs","vs_5_0",ShaderFlags.OptimizationLevel3,EffectFlags.None).Span);
            lens=d.CreatePixelShader(Compiler.Compile(LENS,"main","fixture-lens","ps_5_0",ShaderFlags.OptimizationLevel3,EffectFlags.None).Span);
            sampler=d.CreateSamplerState(new SamplerDescription(Filter.MinMagMipLinear,TextureAddressMode.Clamp,TextureAddressMode.Clamp,TextureAddressMode.Clamp,0,1,ComparisonFunction.Never,0,float.MaxValue));
        }
        void Drop(){rtv?.Dispose();srv?.Dispose();output?.Dispose();input?.Dispose();rtv=null;srv=null;input=null;output=null;}
        public void Ensure(ID3D11Texture2D src){
            var desc=src.Description;if(w==desc.Width&&h==desc.Height&&input!=null)return;Drop();w=desc.Width;h=desc.Height;
            var common=new Texture2DDescription(desc.Format,w,h,1,1,BindFlags.ShaderResource,ResourceUsage.Default,CpuAccessFlags.None,1,0,ResourceOptionFlags.None);
            input=d.CreateTexture2D(common);srv=d.CreateShaderResourceView(input);
            ow=Math.Max(2,(uint)Math.Round(w*scale));oh=Math.Max(2,(uint)Math.Round(h*scale));common.Width=ow;common.Height=oh;common.BindFlags=BindFlags.RenderTarget;output=d.CreateTexture2D(common);rtv=d.CreateRenderTargetView(output);

        }
        public void Copy(ID3D11Texture2D src){Ensure(src);c.CopyResource(input!,src);}
        public void SetParams(Vector4 r,Vector4 optics,Vector4[]? geometry=null){
            if(r.X<0||r.Y<0||r.Z<=0||r.W<=0||r.X+r.Z>1.00001f||r.Y+r.W>1.00001f)throw new ArgumentOutOfRangeException("crop");
            parameters[0]=r;parameters[1]=optics;for(int i=0;i<8;i++)parameters[i+2]=geometry!=null&&i<geometry.Length?geometry[i]:default;
        }
        public void Draw(bool warped){
            c.UpdateSubresource(parameters,paramBuffer,0,0,0,null);c.PSSetConstantBuffer(0,paramBuffer);

            c.OMSetRenderTargets(rtv!);c.RSSetViewport(0,0,ow,oh,0,1);c.IASetPrimitiveTopology(PrimitiveTopology.TriangleList);c.VSSetShader(vs);c.PSSetShader(lens);c.PSSetSampler(0,sampler);c.PSSetShaderResource(0,srv);c.Draw(3,0);c.PSSetShaderResource(0,null);
        }
        public void Present(IDXGISwapChain1 swap){
            using var back=swap.GetBuffer<ID3D11Texture2D>(0);
            c.CopyResource(back,output!);swap.Present(0).CheckError();
        }
        public void Dispose(){c.ClearState();Drop();paramBuffer.Dispose();sampler.Dispose();lens.Dispose();vs.Dispose();}
    }
    static void ShaderOnlyTest(){
        const uint w=720,h=420;
        var f=new Form{Text="RyoLume shader test — synthetic data only",Width=720,Height=420,StartPosition=FormStartPosition.CenterScreen};
        f.Shown+=async (_,__)=>{
            int frames=0;string? error=null;
            try{
                var (winrt,device,context)=Device();using var wr=winrt;using var d=device;using var c=context;
                using var factory=DXGI.CreateDXGIFactory2<IDXGIFactory2>(false);
                foreach(float scale in new[]{1f,.75f,.5f}){
                    using var gpu=new GpuLens(d,c,scale);
                    uint ow=(uint)Math.Round(w*scale),oh=(uint)Math.Round(h*scale);
                    var desc=new SwapChainDescription1(ow,oh,Format.B8G8R8A8_UNorm,false,Usage.RenderTargetOutput,2,Scaling.Stretch,SwapEffect.FlipDiscard,AlphaMode.Ignore,SwapChainFlags.None);
                    using var swap=factory.CreateSwapChainForHwnd(d,f.Handle,desc);
                    for(int frame=0;frame<12;frame++){
                        byte[] pixels=new byte[w*h*4];
                        for(int y=0;y<h;y++)for(int x=0;x<w;x++){int i=(int)((y*w+x)*4),v=((x+frame*5)/12+y/35)%2==0?230:20;pixels[i]=(byte)v;pixels[i+1]=(byte)(255-v);pixels[i+2]=120;pixels[i+3]=255;}
                        using var tex=d.CreateTexture2D<byte>(pixels,Format.B8G8R8A8_UNorm,w,h,1,1,BindFlags.ShaderResource,ResourceOptionFlags.None,ResourceUsage.Default,CpuAccessFlags.None);
                        gpu.Copy(tex);gpu.SetParams(new Vector4(.1f,.1f,.8f,.8f),new Vector4(.7f,.5f,1,1.7f),new[]{new Vector4(.62f,.66f,.08f,.04f),new Vector4(.25f,.25f,.12f,.06f)});gpu.Draw(true);gpu.Present(swap);frames++;await Task.Delay(15);
                    }
                }
            }catch(Exception ex){error=ex.GetType().Name+": "+ex.Message;}
            finally{Emit(frames==36&&error==null?"shader_verified":"error",$"Synthetic frames presented: {frames}; {error}");f.Close();}
        };Application.Run(f);
    }
    [STAThread] static void Main(string[] args){
        Application.SetHighDpiMode(HighDpiMode.PerMonitorV2);
        if(args.Length==1&&args[0]=="--self-check-shader"){ShaderOnlyTest();return;}
        if(args.Length==1&&args[0]=="--self-check-adapter"){AdapterTest();return;}
        bool idle=args.Length==1&&args[0]=="--self-check-idle";
        nint host=0;int hostPid=0;
        int requestedCap=60;string profile=args.Length==5?args[4]:"auto";
        if(!idle&&(args.Length is not (4 or 5)||profile is not ("auto" or "performance" or "quality")||args[0]!="--host"||!long.TryParse(args[1],out long raw)||!int.TryParse(args[2],out hostPid)||!int.TryParse(args[3],out requestedCap)||requestedCap is not (0 or 30 or 60 or 120)||!OwnHost(host=(nint)raw,hostPid))){Emit("error","Invalid host or target.");return;}
        var control=new Form{Text="RyoLume · 实验桌面折射",Width=600,Height=220,StartPosition=FormStartPosition.CenterScreen};
        var label=new Label{Left=16,Top=13,Width=550,Height=90,Text="请通过 Windows 系统选择整个显示器。仅支持单显示器实验。\n桌面画面只留在本机 GPU，不读取、不上传、不保存图像，也不传给模型。启用期间 RyoLume 和渲染窗口暂时从屏幕录制中排除，停止后恢复。"};
        var choose=new Button{Left=16,Top=112,Width=170,Height=36,Text="选择显示器"};
        var cancel=new Button{Left=204,Top=112,Width=100,Height=36,Text="取消 / 停止"};
        control.Controls.AddRange(new Control[]{label,choose,cancel});
        Form? preview=null;IDirect3DDevice? wr=null;ID3D11Device? d=null;ID3D11DeviceContext? c=null;GpuLens? gpu=null;IDXGIFactory2? factory=null;IDXGISwapChain1? swap=null;Direct3D11CaptureFramePool? pool=null;GraphicsCaptureSession? session=null;GraphicsCaptureItem? item=null;
        Windows.Foundation.TypedEventHandler<Direct3D11CaptureFramePool,object>? handler=null;
        Windows.Foundation.TypedEventHandler<GraphicsCaptureItem,object>? closedHandler=null;
        object gate=new();bool live=false,stopping=false,backgroundOn=false,renderAllowed=false,showing=false,hostReady=false;
        int cap=requestedCap==0?60:requestedCap;float scale=cap==30?.5f:.75f,strength=.7f,blur=.5f,aspect=1.6f;Vector4[] geometry=new Vector4[8];long due=0;int slowFrames=0;uint expectedW=0,expectedH=0;Vector4 crop=new(0,0,1,1);Rectangle screen=default;
        var pickerAck=new TaskCompletionSource<bool>(TaskCreationOptions.RunContinuationsAsynchronously);
        var timer=new System.Windows.Forms.Timer{Interval=10};
        Rect lastRect=default;bool haveRect=false;long lastActive=0,lastMetrics=Stopwatch.GetTimestamp();int metricFrames=0;double metricSubmit=0;
        void Stop(string? reason=null){
            lock(gate){if(stopping)return;stopping=true;live=false;}
            timer.Stop();if(pool!=null&&handler!=null)pool.FrameArrived-=handler;if(item!=null&&closedHandler!=null)item.Closed-=closedHandler;
            session?.Dispose();pool?.Dispose();gpu?.Dispose();swap?.Dispose();factory?.Dispose();c?.Dispose();d?.Dispose();wr?.Dispose();
            if(preview!=null&&!preview.IsDisposed){SetWindowDisplayAffinity(preview.Handle,0);preview.Close();preview.Dispose();}
            Emit("stopped",reason);if(!control.IsDisposed)control.Close();
        }
        cancel.Click+=(_,__)=>Stop("User cancelled");control.FormClosing+=(_,e)=>{if(!stopping){e.Cancel=true;control.BeginInvoke(new Action(()=>Stop("Window closed")));}};
        timer.Tick+=(_,__)=>{
            if(!OwnHost(host,hostPid)){Stop("Host closed");return;}
            bool visible=IsWindowVisible(host)&&!IsIconic(host);
            if(!GetWindowRect(host,out var r)){Stop("Host geometry unavailable");return;}
            bool enclosed=r.Left>=screen.Left&&r.Top>=screen.Top&&r.Right<=screen.Right&&r.Bottom<=screen.Bottom&&r.Right>r.Left&&r.Bottom>r.Top;
            var fg=GetForegroundWindow();bool active=fg==host||(fg!=0&&GetWindowThreadProcessId(fg,out uint owner)!=0&&owner==hostPid);
            long tick=Stopwatch.GetTimestamp();if(active)lastActive=tick;
            bool wanted=visible&&enclosed&&(active||backgroundOn||(lastActive!=0&&(tick-lastActive)<Stopwatch.Frequency/4));
            lock(gate){renderAllowed=wanted;if(enclosed)crop=new((float)(r.Left-screen.Left)/screen.Width,(float)(r.Top-screen.Top)/screen.Height,(float)(r.Right-r.Left)/screen.Width,(float)(r.Bottom-r.Top)/screen.Height);}
            if(preview!=null&&!preview.IsDisposed){
                if(wanted){if(!showing){preview.Show();showing=true;haveRect=false;}if(!haveRect||r.Left!=lastRect.Left||r.Top!=lastRect.Top||r.Right!=lastRect.Right||r.Bottom!=lastRect.Bottom){SetWindowPos(preview.Handle,host,r.Left,r.Top,r.Right-r.Left,r.Bottom-r.Top,0x10|0x40);lastRect=r;haveRect=true;}}
                else if(showing){preview.Hide();showing=false;}
            }
            // Suspend the capture session (not merely the shader) while unfocused.
            // Reuse only the item already selected through the system picker during this active session.
            try{
                if(!wanted&&session!=null){session.Dispose();session=null;Emit("paused",!visible?"Window hidden or minimized":!enclosed?"Window extends outside selected display":"Background focus; capture paused");}
                else if(wanted&&live&&session==null&&pool!=null&&item!=null){session=pool.CreateCaptureSession(item);session.StartCapture();due=0;Emit("resumed","Selected display resumed.");}
            }catch(Exception ex){Emit("error","Native capture pause/resume failed: "+ex.Message);Stop("Native capture pause/resume failed: "+ex.Message);}
            if(tick-lastMetrics>=2*Stopwatch.Frequency){lock(gate){double seconds=(tick-lastMetrics)/(double)Stopwatch.Frequency;Emit("metrics",$"{(metricFrames/seconds):F1} presented FPS / {cap} target | raster {scale*100:F0}% | mean CPU submit {(metricFrames>0?metricSubmit/metricFrames:0):F2} ms");metricFrames=0;metricSubmit=0;lastMetrics=tick;}}
        };
        // Parent owns the host exclusion state and releases it on helper exit.
        if(!idle)Task.Run(async ()=>{
            try{string? ln;while((ln=await Console.In.ReadLineAsync())!=null){
                using var doc=JsonDocument.Parse(ln);var j=doc.RootElement;var cmd=j.GetProperty("cmd").GetString();
                if(cmd=="go"){hostReady=true;pickerAck.TrySetResult(true);}
                else if(cmd=="stop"){pickerAck.TrySetResult(false);if(!control.IsDisposed)control.BeginInvoke(new Action(()=>Stop("Host stopped")));return;}
                else if(cmd=="settings"){lock(gate){if(j.TryGetProperty("strength",out var v))strength=Math.Clamp(v.GetSingle(),0,1);if(j.TryGetProperty("blur",out v))blur=Math.Clamp(v.GetSingle(),0,1);if(j.TryGetProperty("background",out v))backgroundOn=v.GetBoolean();if(j.TryGetProperty("aspect",out v))aspect=Math.Clamp(v.GetSingle(),.25f,8);if(j.TryGetProperty("surfaces",out v)&&v.ValueKind==JsonValueKind.Array&&v.GetArrayLength()<=8){var parsed=new Vector4[8];int i=0;foreach(var row in v.EnumerateArray()){if(row.GetArrayLength()!=4)continue;var n=row.EnumerateArray().Select(t=>t.GetSingle()).ToArray();if(n.All(x=>float.IsFinite(x)&&x>=0&&x<=1)&&n[0]-n[2]>=-.001&&n[1]-n[3]>=-.001&&n[0]+n[2]<=1.001&&n[1]+n[3]<=1.001)parsed[i++]=new Vector4(n[0],n[1],n[2],n[3]);}geometry=parsed;}}}
            }}catch{}finally{pickerAck.TrySetResult(false);if(!control.IsDisposed)try{control.BeginInvoke(new Action(()=>Stop("Host pipe closed")));}catch{}}
        });
        choose.Click+=async (_,__)=>{
            if(idle||live||stopping)return;choose.Enabled=false;
            try{
                if(!OwnHost(host,hostPid)||Screen.AllScreens.Length!=1)throw new Exception("Experimental mode requires one active monitor.");
                if(!GraphicsCaptureSession.IsSupported())throw new NotSupportedException("Windows Graphics Capture unsupported");
                screen=Screen.FromHandle(host).Bounds;
                if(!GetWindowRect(host,out var initial)||initial.Left<screen.Left||initial.Top<screen.Top||initial.Right>screen.Right||initial.Bottom>screen.Bottom)throw new Exception("Place the host fully inside the display, then retry.");
                var picker=new GraphicsCapturePicker();WinRT.Interop.InitializeWithWindow.Initialize(picker,control.Handle);
                item=await picker.PickSingleItemAsync();
                if(item==null){Stop("Picker cancelled");return;}
                expectedW=(uint)item.Size.Width;expectedH=(uint)item.Size.Height;
                if(expectedW!=screen.Width||expectedH!=screen.Height)throw new Exception("Select the entire matching display rather than a window.");
                preview=new BackdropForm{Text="RyoLume native optical backing",FormBorderStyle=FormBorderStyle.None,ShowInTaskbar=false,StartPosition=FormStartPosition.Manual,Location=new Point(initial.Left,initial.Top),Size=new Size(initial.Right-initial.Left,initial.Bottom-initial.Top),BackColor=Color.Black};
                preview.Show();preview.Hide();
                if(!SetWindowDisplayAffinity(preview.Handle,0x11))throw new Exception("Cannot exclude native preview; stopped to prevent recursion.");
                Emit("selected","Display chosen. Waiting for host exclusion acknowledgement.");
                if(!await pickerAck.Task.WaitAsync(TimeSpan.FromSeconds(20))||!hostReady){Stop("Host did not authorize local preview");return;}
                (wr,d,c)=Device();var adapter=AdapterInfo(d);(cap,scale)=RenderPolicy(adapter.vendor,adapter.memory,requestedCap,profile);Emit("adapter",$"{adapter.name} | vendor 0x{adapter.vendor:X4} | {adapter.memory/1073741824.0:F1} GiB | {profile}: {cap} FPS / {scale*100:F0}%");gpu=new GpuLens(d,c,scale);factory=DXGI.CreateDXGIFactory2<IDXGIFactory2>(false);
                uint ow=Math.Max(2,(uint)Math.Round(expectedW*scale)),oh=Math.Max(2,(uint)Math.Round(expectedH*scale));
                var desc=new SwapChainDescription1(ow,oh,Format.B8G8R8A8_UNorm,false,Usage.RenderTargetOutput,2,Scaling.Stretch,SwapEffect.FlipDiscard,AlphaMode.Ignore,SwapChainFlags.None);
                swap=factory.CreateSwapChainForHwnd(d,preview.Handle,desc);
                pool=Direct3D11CaptureFramePool.CreateFreeThreaded(wr,DirectXPixelFormat.B8G8R8A8UIntNormalized,2,item.Size);
                closedHandler=(_,__)=>{if(!control.IsDisposed)control.BeginInvoke(new Action(()=>Stop("Capture source closed")));};item.Closed+=closedHandler;
                handler=(sender,args2)=>{lock(gate){if(!live)return;try{using var frame=sender.TryGetNextFrame();if(frame==null)return;
                    if(frame.ContentSize.Width!=expectedW||frame.ContentSize.Height!=expectedH)throw new Exception("Display geometry changed. Select again.");
                    if(!renderAllowed)return;long now=Stopwatch.GetTimestamp(),period=Stopwatch.Frequency/cap;
                    if(due==0)due=now;if(now+Stopwatch.Frequency/3000<due)return;due+=period;while(due<now-period)due+=period;
                    using var tex=Texture(frame.Surface);gpu!.SetParams(crop,new Vector4(strength,blur,1,aspect),geometry);gpu.Copy(tex);gpu.Draw(true);gpu.Present(swap!);
                    double elapsed=(Stopwatch.GetTimestamp()-now)*1000.0/Stopwatch.Frequency;metricFrames++;metricSubmit+=elapsed;
                    if(requestedCap==0&&cap==60){slowFrames=elapsed>13?slowFrames+1:Math.Max(0,slowFrames-1);if(slowFrames>=12){cap=30;due=0;scale=.5f;gpu.Dispose();gpu=new GpuLens(d!,c!,scale);
                        swap!.ResizeBuffers(2,Math.Max(2,(uint)Math.Round(expectedW*scale)),Math.Max(2,(uint)Math.Round(expectedH*scale)),Format.B8G8R8A8_UNorm).CheckError();
                        Emit("quality","Auto: reduced to 30 FPS / 50% raster due to sustained frame-submit time.");}}
                }catch(Exception ex){live=false;control.BeginInvoke(new Action(()=>{Emit("error",ex.GetType().Name+": "+ex.Message);Stop(ex.GetType().Name+": "+ex.Message);}));}}};
                pool.FrameArrived+=handler;lock(gate)live=true;timer.Start();control.Hide();SetForegroundWindow(host);Emit("active","Selected display is ready; capture runs only while visible and foreground by default.");
            }catch(Exception ex){Emit("error",ex.Message);Stop(ex.GetType().Name+": "+ex.Message);}
        };
        if(idle){control.Shown+=async (_,__)=>{await Task.Delay(300);Emit(!live&&item==null&&session==null?"idle_verified":"error","No capture source selected");Stop();};}
        Application.Run(control);
    }
}
