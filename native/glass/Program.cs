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

// Explicit single-display opt-in through the Windows picker or the documented desktop monitor interop path. No frame readback, no frame storage, no network.
static class Probe {
    [DllImport("d3d11.dll")] static extern int D3D11CreateDevice(nint adapter,int driver,nint software,uint flags,nint levels,uint levelCount,uint sdk,out nint dev,out uint lvl,out nint ctx);
    [DllImport("d3d11.dll")] static extern int CreateDirect3D11DeviceFromDXGIDevice(nint dxgi,out nint obj);
    [DllImport("user32.dll")] static extern nint GetForegroundWindow();
    [DllImport("user32.dll",SetLastError=true)] static extern bool SetWindowDisplayAffinity(nint hwnd,uint affinity);
    [DllImport("user32.dll",SetLastError=true)] static extern bool GetWindowDisplayAffinity(nint hwnd,out uint affinity);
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
    sealed class RestoreControlForm:Form{
        protected override bool ShowWithoutActivation=>true;
        protected override CreateParams CreateParams {get{var c=base.CreateParams;c.ExStyle|=0x08000000|0x80;return c;}}
    }
    static void Emit(string evt,string? detail=null,string? monitorToken=null){Console.WriteLine(JsonSerializer.Serialize(new{eventName=evt,detail,monitorToken}));Console.Out.Flush();}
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
    static void RecordingDemoSyntheticTest(bool previewHold=false){
        // Entirely generated pixels; no GraphicsCaptureItem, session, pool,
        // desktop acquisition, external screen or frame readback.
        const uint w=720,h=420;
        var f=new BackdropForm{Text="LumeGlide synthetic frozen recording demo (no capture)",Width=720,Height=420,StartPosition=FormStartPosition.CenterScreen};
        f.Shown+=async (_,__)=>{
            int frames=0;string? error=null;Form? fakeHost=null;uint hostOriginal=0,previewOriginal=0;bool hostKnown=false,previewKnown=false;
            bool Check(nint hwnd,uint affinity)=>GetWindowDisplayAffinity(hwnd,out uint value)&&value==affinity;
            void Set(nint hwnd,uint expected,uint next){if(!Check(hwnd,expected)||!SetWindowDisplayAffinity(hwnd,next)||!Check(hwnd,next))throw new InvalidOperationException("Synthetic window affinity verification failed.");}
            try{
                RecordingDemo.SelfCheck();var gate=new RecordingDemo();
                fakeHost=new RestoreControlForm{Text="Synthetic host — no capture",Width=80,Height=80,Opacity=0,ShowInTaskbar=false};
                fakeHost.Show();fakeHost.Hide();
                hostKnown=GetWindowDisplayAffinity(fakeHost.Handle,out hostOriginal);previewKnown=GetWindowDisplayAffinity(f.Handle,out previewOriginal);
                if(!hostKnown||!previewKnown||hostOriginal!=0||previewOriginal!=0)throw new InvalidOperationException("Synthetic original affinity unavailable or protected.");
                Set(fakeHost.Handle,hostOriginal,0x11);Set(f.Handle,previewOriginal,0x11);
                var (wr,d,c)=Device();using(wr)using(d)using(c){
                    using var factory=DXGI.CreateDXGIFactory2<IDXGIFactory2>(false);
                    using var gpu=new GpuLens(d,c,1f);
                    var desc=new SwapChainDescription1(w,h,Format.B8G8R8A8_UNorm,false,Usage.RenderTargetOutput,2,Scaling.Stretch,SwapEffect.FlipDiscard,AlphaMode.Ignore,SwapChainFlags.None);
                    using var swap=factory.CreateSwapChainForHwnd(d,f.Handle,desc);
                    byte[] pixels=new byte[w*h*4];
                    for(int y=0;y<h;y++)for(int x=0;x<w;x++){
                        int i=(int)((y*w+x)*4);bool line=x%40<3||y%40<3;double t=x/(double)(w-1),v=y/(double)(h-1);
                        pixels[i]=(byte)(line?244:85+145*t);pixels[i+1]=(byte)(line?244:35+125*v);pixels[i+2]=(byte)(line?251:90+120*(1-t));pixels[i+3]=255;
                    }
                    using(var tex=d.CreateTexture2D<byte>(pixels,Format.B8G8R8A8_UNorm,w,h,1,1,BindFlags.ShaderResource,ResourceOptionFlags.None,ResourceUsage.Default,CpuAccessFlags.None)){
                        gpu.Copy(tex);gpu.SetParams(new Vector4(.08f,.08f,.84f,.84f),new Vector4(.7f,.3f,1,1.7f));gpu.Draw(true);gpu.Present(swap);frames++;
                    }
                    // This fixture never creates a capture session/pool. Treat
                    // their synthetic absent state as the verified stop ACK.
                    gate.BeginFreeze(true,previewOriginal==0);gate.CaptureStopped();
                    Set(f.Handle,0x11,previewOriginal);gate.PreviewReleased();Set(fakeHost.Handle,0x11,hostOriginal);gate.HostVisible();
                    for(int i=0;i<18;i++){
                        if(gate.AllowsCapture||!Check(f.Handle,0)||!Check(fakeHost.Handle,0))throw new Exception("Frozen rendering permitted an unsafe transition.");
                        float t=i/17f;
                        // Redraw the same copied GPU texture, adapting lens
                        // geometry and strength. Never call Copy again.
                        gpu.SetParams(new Vector4(.08f+.04f*t,.08f,.84f-.04f*t,.84f),new Vector4(.35f+.65f*t,.3f,1,1.7f),
                            new[]{new Vector4(.38f,.6f,.24f,.17f),new Vector4(.72f,.28f,.12f,.09f)});
                        gpu.Draw(true);gpu.Present(swap);frames++;await Task.Delay(15);
                    }
                    if(previewHold)await Task.Delay(6000);
                    Set(fakeHost.Handle,hostOriginal,0x11);gate.StartResume(Check(fakeHost.Handle,0x11),true);
                    Set(f.Handle,previewOriginal,0x11);gate.PreviewExcluded();
                    if(!Check(fakeHost.Handle,0x11)||!Check(f.Handle,0x11)||gate.AllowsCapture)throw new Exception("Resume gate did not retain both exclusions.");
                    gate.PoolReady();gate.Stop(); // simulation only, no capture pool constructed.
                }
            }catch(Exception e){error=e.GetType().Name+": "+e.Message;}
            finally{
                if(previewKnown&&Check(f.Handle,0x11))SetWindowDisplayAffinity(f.Handle,previewOriginal);
                if(hostKnown&&fakeHost!=null&&!fakeHost.IsDisposed&&Check(fakeHost.Handle,0x11))SetWindowDisplayAffinity(fakeHost.Handle,hostOriginal);
                if(fakeHost!=null){fakeHost.Close();fakeHost.Dispose();}
                bool ok=frames==19&&error==null;
                Emit(ok?"recording_demo_verified":"error",$"Synthetic GPU source copied once; rendered {frames} frames, 18 frozen redraws, both synthetic window affinities verified. No capture API. {error}");
                if(!ok)Environment.ExitCode=1;f.Close();
            }
        };Application.Run(f);
    }
#if DEBUG
    [DllImport("kernel32.dll")] static extern uint GetCurrentThreadId();
    [DllImport("user32.dll")] static extern nint GetThreadDesktop(uint thread);
    [DllImport("user32.dll",CharSet=CharSet.Unicode,SetLastError=true)]
    static extern bool GetUserObjectInformation(nint obj,int index,System.Text.StringBuilder value,uint length,out uint needed);
    static bool IsSyntheticQaDesktop(){
        var name=new System.Text.StringBuilder(260);
        return GetUserObjectInformation(GetThreadDesktop(GetCurrentThreadId()),2,name,520,out _)
            &&name.ToString().StartsWith("LumeGlideSyntheticDemoQA-",StringComparison.Ordinal);
    }
    // Debug-only opt-in QA. No externally supplied target and no pixel readback.
    // This is launched on a CREATE_DESKTOP-isolated desktop by the harness.
    static void SyntheticWindowCaptureTest(){
        if(!IsSyntheticQaDesktop()){Emit("error","Synthetic capture requires dedicated isolated QA desktop.");Environment.ExitCode=1;return;}
        using var form=new Form{Text="Synthetic capture lifecycle QA",Width=420,Height=240,BackColor=Color.MediumPurple};
        form.Shown+=async (_,__)=>{
            int completed=0;string phase="initialise";
            try{
                if(!OwnHost(form.Handle,Environment.ProcessId))throw new InvalidOperationException("Synthetic target is not owned.");
                if(!GraphicsCaptureSession.IsSupported())throw new NotSupportedException("Capture unsupported.");
                phase="CreateForWindow (own synthetic HWND on isolated desktop)";var target=MonitorConsent.CreateSyntheticWindowItem(form);phase="D3D11 device";
                var (wr,d,c)=Device();using(wr)using(d)using(c){
                    async Task Exercise(Direct3D11CaptureFramePool pool,string label){
                        phase=label+" create session";
                        using var session=pool.CreateCaptureSession(target);
                        int frames=0;object m=new();
                        var done=new TaskCompletionSource<bool>(TaskCreationOptions.RunContinuationsAsynchronously);
                        Windows.Foundation.TypedEventHandler<Direct3D11CaptureFramePool,object> onFrame=(sender,args)=>{
                            lock(m)try{using var frame=sender.TryGetNextFrame();if(frame!=null&&++frames>=2)done.TrySetResult(true);}
                            catch(Exception ex){done.TrySetException(ex);}
                        };
                        pool.FrameArrived+=onFrame;
                        try{
                            phase=label+" start";session.StartCapture();phase=label+" frames";
                            for(int i=0;i<12&&!done.Task.IsCompleted;i++){
                                form.BackColor=i%2==0?Color.SteelBlue:Color.MediumPurple;
                                form.Invalidate();await Task.Delay(100);
                            }
                            await done.Task.WaitAsync(TimeSpan.FromSeconds(2));
                            Emit("synthetic_cycle",label+": "+frames+" own-window frames, no readback.");
                        }finally{pool.FrameArrived-=onFrame;}
                    }
                    Direct3D11CaptureFramePool NewPool()=>Direct3D11CaptureFramePool.CreateFreeThreaded(wr,DirectXPixelFormat.B8G8R8A8UIntNormalized,2,target.Size);
                    // Primary regression: always recreate pool, retain exact same item.
                    for(int i=0;i<6;i++){using(var fresh=NewPool())await Exercise(fresh,"fresh-"+i);completed++;}
                    // Compare the former production path. The OS/driver may allow
                    // reuse for this synthetic window. Record outcome honestly.
                    using(var old=NewPool()){
                        await Exercise(old,"legacy-first");
                        try{await Exercise(old,"legacy-reuse");Emit("legacy_probe","Old pool reuse succeeded in this test; not a reproduction of display-specific failure.");}
                        catch(Exception e){Emit("legacy_probe",$"{phase}: 0x{e.HResult:X8}: {e.Message}");}
                    }
                }
                Emit("synthetic_capture_verified",$"Fresh pools completed {completed}/6 with one retained own-window item.");
            }catch(Exception e){Emit("error",$"{phase}; fresh {completed}/6; 0x{e.HResult:X8}: {e.GetType().Name}: {e.Message}");Environment.ExitCode=1;}
            finally{form.Close();}
        };Application.Run(form);
    }
#endif
    [STAThread] static void Main(string[] args){
        Application.SetHighDpiMode(HighDpiMode.PerMonitorV2);
#if DEBUG
        if(args.Length==1&&args[0]=="--self-check-synthetic-window-capture"){SyntheticWindowCaptureTest();return;}
#endif
        if(args.Length==1&&args[0]=="--self-check-shader"){ShaderOnlyTest();return;}
        if(args.Length==1&&args[0]=="--self-check-demo-policy"){try{RecordingDemo.SelfCheck();Emit("recording_demo_policy_verified","Synthetic lifecycle ordering and failure gates; no capture API.");}catch(Exception e){Emit("error",e.Message);Environment.ExitCode=1;}return;}
        if(args.Length==1&&args[0] is "--self-check-demo" or "--synthetic-recording-preview"){RecordingDemoSyntheticTest(args[0]=="--synthetic-recording-preview");return;}
        if(args.Length==1&&args[0]=="--self-check-capture-generation"){try{CaptureGeneration.SelfCheck();Emit("capture_generation_verified","Retired pool and stale callback generation guards; no capture API.");}catch(Exception e){Emit("error",e.Message);Environment.ExitCode=1;}return;}
        if(args.Length==1&&args[0]=="--self-check-adapter"){AdapterTest();return;}
        if(args.Length==1&&args[0]=="--self-check-consent"){try{MonitorConsent.SelfCheck();Emit("consent_verified","Synthetic physical-display identity, mismatched target and access-denial route; no capture API called.");}catch(Exception e){Emit("error",e.Message);Environment.ExitCode=1;}return;}
        if(args.Length==1&&args[0]=="--self-check-monitor-metadata"){Emit(MonitorConsent.MetadataAvailable()?"monitor_metadata_available":"monitor_metadata_unavailable","Monitor identity availability only, no capture API called.");return;}
        if(args.Length==1&&args[0]=="--self-check-monitor-interop"){try{Application.OleRequired();Emit(MonitorConsent.FactoryAvailable()?"monitor_interop_available":"monitor_interop_unavailable","WinRT activation factory interface query only; no capture item or session created.");}catch(Exception e){Emit("monitor_interop_unavailable",e.GetType().Name+": "+e.Message);}return;}
        bool idle=args.Length==1&&args[0]=="--self-check-idle";
        nint host=0;int hostPid=0;
        int requestedCap=60;string profile=args.Length>=5?args[4]:"auto";
        string selectionMode=args.Length>=6?args[5]:"picker";string? savedToken=args.Length==7?args[6]:null;
        bool remember=selectionMode=="remember",restore=selectionMode=="restore",persistent=remember||restore;
        bool validRoute=selectionMode=="picker"&&args.Length is 4 or 5||remember&&args.Length==6||restore&&args.Length==7&&MonitorConsent.ValidToken(savedToken);
        if(!idle&&(!validRoute||profile is not ("auto" or "performance" or "quality")||args[0]!="--host"||!long.TryParse(args[1],out long raw)||!int.TryParse(args[2],out hostPid)||!int.TryParse(args[3],out requestedCap)||requestedCap is not (0 or 30 or 60 or 120)||!OwnHost(host=(nint)raw,hostPid))){Emit("error","Invalid host, monitor authorization or target.");return;}
        Form control=restore?new RestoreControlForm():new Form();control.Text="LumeGlide · 桌面折射";control.Width=640;control.Height=240;control.StartPosition=FormStartPosition.CenterScreen;
        var label=new Label{Left=16,Top=13,Width=590,Height=112,Text="请通过 Windows 系统选择整个显示器。仅支持单显示器实验。\n桌面画面只留在本机 GPU，不读取、不上传、不保存图像，也不传给模型。启用期间本软件和渲染窗口暂时从屏幕录制中排除，停止后恢复；Windows 捕获指示保持开启。"};
        var choose=new Button{Left=16,Top=140,Width=230,Height=36,Text="选择显示器"};
        var cancel=new Button{Left=260,Top=140,Width=116,Height=36,Text="取消 / 停止"};
        MonitorConsent.Display? shownDisplay=null;
        if(remember){
            shownDisplay=MonitorConsent.Current(host);
            label.Text=shownDisplay==null?"无法验证本机唯一的活动显示器身份。请取消，然后使用 Windows 选择器进行本次渲染。":
                "明确授权并记住这个显示器：\n"+shownDisplay.Label+"\n屏幕内容仅用于本机 GPU 玻璃折射，不存储、不上传。之后仅在你点击恢复或另行授权自动恢复时使用该显示器；可随时停止或忘记授权。Windows 捕获指示保持开启。";
            choose.Text="授权、启用并记住";choose.Enabled=shownDisplay!=null;
        }
        if(restore){control.Opacity=0;control.ShowInTaskbar=false;}
        control.Controls.AddRange(new Control[]{label,choose,cancel});
        Form? preview=null;IDirect3DDevice? wr=null;ID3D11Device? d=null;ID3D11DeviceContext? c=null;GpuLens? gpu=null;IDXGIFactory2? factory=null;IDXGISwapChain1? swap=null;Direct3D11CaptureFramePool? pool=null;GraphicsCaptureSession? session=null;GraphicsCaptureItem? item=null;
        Windows.Foundation.TypedEventHandler<Direct3D11CaptureFramePool,object>? handler=null, poolHandler=null;
        var captureGeneration=new CaptureGeneration();bool sourceClosed=false, captureStarted=false;
        Windows.Foundation.TypedEventHandler<GraphicsCaptureItem,object>? closedHandler=null;
        object gate=new();bool live=false,stopping=false,backgroundOn=false,renderAllowed=false,showing=false,hostReady=false;
        var demo=new RecordingDemo();bool framePresented=false,demoDirty=false,captureDisposed=false,previewAffinityKnown=false;
        uint previewOriginalAffinity=0;string? demoToken=null;long demoDue=0;
        int cap=requestedCap==0?60:requestedCap;float scale=cap==30?.5f:.75f,strength=.7f,blur=.5f,aspect=1.6f;Vector4[] geometry=new Vector4[8];long due=0;int slowFrames=0;uint expectedW=0,expectedH=0;string? verifiedToken=null;bool authorizedSent=false;long identityChecked=0;Vector4 crop=new(0,0,1,1);Rectangle screen=default;
        var pickerAck=new TaskCompletionSource<bool>(TaskCreationOptions.RunContinuationsAsynchronously);
        var timer=new System.Windows.Forms.Timer{Interval=10};
        Rect lastRect=default;bool haveRect=false;long lastActive=0,lastMetrics=Stopwatch.GetTimestamp();int metricFrames=0;double metricSubmit=0;
        bool AffinityIs(nint hwnd,uint value)=>GetWindowDisplayAffinity(hwnd,out uint current)&&current==value;
        bool PreviewSet(uint from,uint to){
            if(preview==null||preview.IsDisposed||!AffinityIs(preview.Handle,from))return false;
            return SetWindowDisplayAffinity(preview.Handle,to)&&AffinityIs(preview.Handle,to);
        }
        void DisposeCapture(){
            // Serialize retirement against FrameArrived before touching WinRT.
            // Dispose outside the callback mutex: WinRT may wait for callbacks.
            lock(gate){captureGeneration.Invalidate();renderAllowed=false;due=0;}
            captureDisposed=false;
            if(pool!=null&&poolHandler!=null){pool.FrameArrived-=poolHandler;poolHandler=null;}
            session?.Dispose();session=null;
            pool?.Dispose();pool=null;
            captureDisposed=true;
        }
        void CreatePool(){
            if(pool!=null||session!=null||wr==null||item==null||handler==null)throw new InvalidOperationException("Capture pool is not ready to recreate.");
            lock(gate){
                if(sourceClosed)throw new InvalidOperationException("The authorised capture source has closed.");
                pool=Direct3D11CaptureFramePool.CreateFreeThreaded(wr,DirectXPixelFormat.B8G8R8A8UIntNormalized,2,item.Size);
                captureDisposed=false;
                long generation=captureGeneration.Begin();
                poolHandler=(sender,args2)=>{lock(gate){
                    if(!captureGeneration.IsCurrent(generation)||!live||sourceClosed)return;
                    handler(sender,args2);
                }};
                pool.FrameArrived+=poolHandler;
            }
        }
        void VerifyRetainedCapture(){
            lock(gate){if(sourceClosed||item==null)throw new InvalidOperationException("The original authorised capture source is closed.");}
            if(!OwnHost(host,hostPid)||preview==null||preview.IsDisposed||!AffinityIs(host,0x11)||!AffinityIs(preview.Handle,0x11))
                throw new InvalidOperationException("Capture exclusion is no longer verified.");
            if(Screen.AllScreens.Length!=1||Screen.FromHandle(host).Bounds!=screen||item.Size.Width!=expectedW||item.Size.Height!=expectedH)
                throw new InvalidOperationException("Display geometry changed. Select again.");
            string? identity=persistent?verifiedToken:demoToken;
            // A one-time OS picker may lack physical-monitor metadata. Its first
            // capture remains valid, but subsequent resumes require an identity,
            // not merely a matching geometry or a newly selected source.
            if((identity!=null||captureStarted)&&!MonitorConsent.Matches(MonitorConsent.Current(host),identity))
                throw new InvalidOperationException("The original display cannot be verified. Select it again.");
        }
        void Stop(string? reason=null){
            lock(gate){if(stopping)return;stopping=true;live=false;renderAllowed=false;demo.Stop();}
            timer.Stop();
            try{DisposeCapture();}catch(Exception e){captureDisposed=false;Emit("error","Capture disposal failed; helper exiting without releasing exclusion: "+e.Message);}
            if(item!=null&&closedHandler!=null)item.Closed-=closedHandler;
            try{gpu?.Dispose();swap?.Dispose();factory?.Dispose();c?.Dispose();d?.Dispose();wr?.Dispose();}
            finally{
                if(preview!=null&&!preview.IsDisposed){
                    // If disposal was uncertain, close the window without
                    // explicitly releasing its exclusion; process exit ends capture.
                    if(captureDisposed&&previewAffinityKnown&&AffinityIs(preview.Handle,0x11))PreviewSet(0x11,previewOriginalAffinity);
                    preview.Close();preview.Dispose();
                }
                Emit("stopped",reason);if(!control.IsDisposed)control.Close();
            }
        }
        void DemoFailure(string reason){Emit("error",reason);Stop(reason);}
        void FreezeDemo(){
            if(stopping)return;
            try{
                lock(gate){
                    if(demo.State!=RecordingDemo.Stage.Live||!live||!framePresented||gpu==null||swap==null||!previewAffinityKnown||previewOriginalAffinity!=0||demoToken==null){
                        Emit("demo_unavailable","A verified rendered frame and recordable original windows are required.");return;
                    }
                    if(!MonitorConsent.Matches(MonitorConsent.Current(host),demoToken))throw new InvalidOperationException("The original display cannot be verified. Live capture stopped.");
                    if(!AffinityIs(host,0x11))throw new InvalidOperationException("Host capture exclusion is not verified.");
                    demo.BeginFreeze(framePresented,previewOriginalAffinity==0);live=false;renderAllowed=false;
                }
                // Waited for any current callback before disabling live. Detach,
                // dispose the whole frame pool and session before either release.
                DisposeCapture();demo.CaptureStopped();
                if(!captureDisposed||pool!=null||session!=null)throw new InvalidOperationException("Capture was not fully disposed.");
                if(!PreviewSet(0x11,previewOriginalAffinity))throw new InvalidOperationException("Could not restore backing window's original affinity.");
                demo.PreviewReleased();
                Console.WriteLine(JsonSerializer.Serialize(new{eventName="demo_frozen",detail="Capture session and frame pool disposed; GPU texture frozen; backing window restored. Awaiting host release.",captureStopped=true,poolDisposed=true,frameFrozen=true,previewRestored=true}));Console.Out.Flush();
            }catch(Exception e){DemoFailure("Recording demo stopped safely: "+e.Message);}
        }
        void ShowFrozenDemo(){
            if(stopping)return;
            try{
                if(!captureDisposed||session!=null||pool!=null||preview==null||!AffinityIs(preview.Handle,previewOriginalAffinity)||!AffinityIs(host,0))
                    throw new InvalidOperationException("The frozen capture and both recordable windows could not be verified.");
                demo.HostVisible();lock(gate){demoDirty=true;demoDue=0;}
                Console.WriteLine(JsonSerializer.Serialize(new{eventName="demo_active",detail="Recording demo: capture stopped, frozen GPU desktop frame; normal app UI remains dynamic.",captureStopped=true,windowsRestored=true}));Console.Out.Flush();
            }catch(Exception e){DemoFailure("Recording demo stopped safely: "+e.Message);}
        }
        void ResumeDemo(){
            if(stopping)return;
            try{
                var sameDisplay=MonitorConsent.Matches(MonitorConsent.Current(host),demoToken);
                demo.StartResume(AffinityIs(host,0x11),sameDisplay);
                if(!captureDisposed||session!=null||pool!=null||item==null||item.Size.Width!=expectedW||item.Size.Height!=expectedH)
                    throw new InvalidOperationException("The original capture item is not ready.");
                if(!PreviewSet(previewOriginalAffinity,0x11))throw new InvalidOperationException("Could not re-exclude the backing window.");
                demo.PreviewExcluded();
                if(!AffinityIs(host,0x11))throw new InvalidOperationException("Host exclusion changed during restart.");
                VerifyRetainedCapture();CreatePool();demo.PoolReady();
                lock(gate){live=true;renderAllowed=false;due=0;}
                Console.WriteLine(JsonSerializer.Serialize(new{eventName="demo_resumed",detail="Live capture authorised only for the same retained display; both windows excluded again.",hostExcluded=true,previewExcluded=true,sameDisplay=true,poolReady=true}));Console.Out.Flush();
            }catch(Exception e){DemoFailure("Live capture was not restarted: "+e.Message);}
        }
        cancel.Click+=(_,__)=>Stop("User cancelled");control.FormClosing+=(_,e)=>{if(!stopping){e.Cancel=true;control.BeginInvoke(new Action(()=>Stop("Window closed")));}};
        timer.Tick+=(_,__)=>{
            if(!OwnHost(host,hostPid)){Stop("Host closed");return;}
            bool visible=IsWindowVisible(host)&&!IsIconic(host);
            if(!GetWindowRect(host,out var r)){Stop("Host geometry unavailable");return;}
            bool enclosed=r.Left>=screen.Left&&r.Top>=screen.Top&&r.Right<=screen.Right&&r.Bottom<=screen.Bottom&&r.Right>r.Left&&r.Bottom>r.Top;
            var fg=GetForegroundWindow();bool active=fg==host||(fg!=0&&GetWindowThreadProcessId(fg,out uint owner)!=0&&owner==hostPid);
            long tick=Stopwatch.GetTimestamp();if(active)lastActive=tick;
            if((persistent||demo.Frozen)&&(Screen.AllScreens.Length!=1||Screen.FromHandle(host).Bounds!=screen||(tick-identityChecked)>=Stopwatch.Frequency/2)){
                identityChecked=tick;
                var current=MonitorConsent.Current(host);
                if(!MonitorConsent.Matches(current,persistent?verifiedToken:demoToken)){Emit("error","Saved display changed or is no longer available. Desktop refraction stopped; no other display was selected.");Stop("Display identity changed");return;}
                if(demo.State==RecordingDemo.Stage.Demo&&(preview==null||!AffinityIs(preview.Handle,previewOriginalAffinity)||!AffinityIs(host,0))){DemoFailure("Original window protection changed during recording demo. Frozen preview stopped.");return;}
            }
            bool wanted=visible&&enclosed&&(active||backgroundOn||(lastActive!=0&&(tick-lastActive)<Stopwatch.Frequency/4));
            lock(gate){
                renderAllowed=wanted&&demo.AllowsCapture;
                if(enclosed){Vector4 next=new((float)(r.Left-screen.Left)/screen.Width,(float)(r.Top-screen.Top)/screen.Height,(float)(r.Right-r.Left)/screen.Width,(float)(r.Bottom-r.Top)/screen.Height);
                    if(crop!=next)demoDirty=true;crop=next;}
            }
            if(preview!=null&&!preview.IsDisposed){
                if(wanted){if(!showing){preview.Show();showing=true;haveRect=false;}if(!haveRect||r.Left!=lastRect.Left||r.Top!=lastRect.Top||r.Right!=lastRect.Right||r.Bottom!=lastRect.Bottom){SetWindowPos(preview.Handle,host,r.Left,r.Top,r.Right-r.Left,r.Bottom-r.Top,0x10|0x40);lastRect=r;haveRect=true;}}
                else if(showing){preview.Hide();showing=false;}
            }
            // The frozen path draws only the already-presented source texture.
            // No pool, session, capture callback or new frame is used in Demo.
            if(demo.Frozen&&demo.State==RecordingDemo.Stage.Demo&&wanted){
                try{lock(gate){if(demoDirty&&framePresented&&gpu!=null&&swap!=null&&tick>=demoDue){
                    if(!captureDisposed||session!=null||pool!=null)throw new InvalidOperationException("Frozen drawing cannot coexist with live capture.");
                    gpu.SetParams(crop,new Vector4(strength,blur,1,aspect),geometry);gpu.Draw(true);gpu.Present(swap);
                    demoDirty=false;demoDue=tick+Stopwatch.Frequency/Math.Max(15,cap);
                }}}catch(Exception e){DemoFailure("Frozen GPU drawing stopped: "+e.Message);return;}
            }
            // Retire both session AND pool. WGC can reject a second session
            // on a retired pool with E_UNEXPECTED. Never reopen the source.
            string captureStep="idle";
            if(demo.AllowsCapture)try{
                if(!wanted&&pool!=null){captureStep="dispose session and pool";DisposeCapture();Emit("paused",!visible?"Window hidden or minimized":!enclosed?"Window extends outside selected display":"Background focus; capture paused");}
                else if(wanted&&live&&session==null&&item!=null){
                    captureStep="verify retained display and exclusions";VerifyRetainedCapture();
                    captureStep="create fresh frame pool";if(pool==null)CreatePool();
                    captureStep="revalidate retained display and exclusions";VerifyRetainedCapture();
                    lock(gate){renderAllowed=true;due=0;}
                    captureStep="create fresh capture session";session=pool!.CreateCaptureSession(item);
                    captureStep="start capture";session.StartCapture();captureStarted=true;
                    if(remember&&!authorizedSent){authorizedSent=true;Emit("authorized","Explicit monitor consent; Windows accepted capture.",verifiedToken);}
                    Emit("resumed","Selected display resumed.");}
            }catch(Exception ex){string reason=$"Native capture pause/resume failed at {captureStep} (0x{ex.HResult:X8}): {ex.Message}";Emit("error",reason);Stop(reason);return;}
            if(tick-lastMetrics>=2*Stopwatch.Frequency){lock(gate){double seconds=(tick-lastMetrics)/(double)Stopwatch.Frequency;Emit("metrics",$"{(metricFrames/seconds):F1} presented FPS / {cap} target | raster {scale*100:F0}% | mean CPU submit {(metricFrames>0?metricSubmit/metricFrames:0):F2} ms");metricFrames=0;metricSubmit=0;lastMetrics=tick;}}
        };
        // Parent owns the host exclusion state and releases it on helper exit.
        if(!idle)Task.Run(async ()=>{
            try{string? ln;while((ln=await Console.In.ReadLineAsync())!=null){
                using var doc=JsonDocument.Parse(ln);var j=doc.RootElement;var cmd=j.GetProperty("cmd").GetString();
                if(cmd=="go"){hostReady=true;pickerAck.TrySetResult(true);}
                else if(cmd=="stop"){pickerAck.TrySetResult(false);if(!control.IsDisposed)control.BeginInvoke(new Action(()=>Stop("Host stopped")));return;}
                else if(cmd=="demo_freeze"){if(!control.IsDisposed)control.BeginInvoke(new Action(FreezeDemo));}
                else if(cmd=="demo_visible"){if(!control.IsDisposed)control.BeginInvoke(new Action(ShowFrozenDemo));}
                else if(cmd=="demo_resume"){if(!control.IsDisposed)control.BeginInvoke(new Action(ResumeDemo));}
                else if(cmd=="settings"){lock(gate){demoDirty=true;if(j.TryGetProperty("strength",out var v))strength=Math.Clamp(v.GetSingle(),0,1);if(j.TryGetProperty("blur",out v))blur=Math.Clamp(v.GetSingle(),0,1);if(j.TryGetProperty("background",out v))backgroundOn=v.GetBoolean();if(j.TryGetProperty("aspect",out v))aspect=Math.Clamp(v.GetSingle(),.25f,8);if(j.TryGetProperty("surfaces",out v)&&v.ValueKind==JsonValueKind.Array&&v.GetArrayLength()<=8){var parsed=new Vector4[8];int i=0;foreach(var row in v.EnumerateArray()){if(row.GetArrayLength()!=4)continue;var n=row.EnumerateArray().Select(t=>t.GetSingle()).ToArray();if(n.All(x=>float.IsFinite(x)&&x>=0&&x<=1)&&n[0]-n[2]>=-.001&&n[1]-n[3]>=-.001&&n[0]+n[2]<=1.001&&n[1]+n[3]<=1.001)parsed[i++]=new Vector4(n[0],n[1],n[2],n[3]);}geometry=parsed;}}}
            }}catch{}finally{pickerAck.TrySetResult(false);if(!control.IsDisposed)try{control.BeginInvoke(new Action(()=>Stop("Host pipe closed")));}catch{}}
        });
        async Task StartSelection(){
            if(idle||live||stopping)return;choose.Enabled=false;
            try{
                if(!OwnHost(host,hostPid)||Screen.AllScreens.Length!=1)throw new Exception("Experimental mode requires one active monitor.");
                if(!GraphicsCaptureSession.IsSupported())throw new NotSupportedException("Windows Graphics Capture unsupported");
                screen=Screen.FromHandle(host).Bounds;
                if(!GetWindowRect(host,out var initial)||initial.Left<screen.Left||initial.Top<screen.Top||initial.Right>screen.Right||initial.Bottom>screen.Bottom)throw new Exception("Place the host fully inside the display, then retry.");
                if(persistent){
                    var current=MonitorConsent.Current(host);
                    string? requested=restore?savedToken:shownDisplay?.Token;
                    // Revalidate the exact monitor shown in the native consent
                    // prompt or the exact locally remembered monitor. No fallback.
                    item=MonitorConsent.OpenAuthorised(current,requested,MonitorConsent.CreateMonitorItem);
                    verifiedToken=requested;screen=current!.Bounds;identityChecked=Stopwatch.GetTimestamp();
                }else{
                    var picker=new GraphicsCapturePicker();WinRT.Interop.InitializeWithWindow.Initialize(picker,control.Handle);
                    item=await picker.PickSingleItemAsync();
                    if(item==null){Stop("Picker cancelled");return;}
                }
                demoToken=MonitorConsent.Current(host)?.Token;
                expectedW=(uint)item.Size.Width;expectedH=(uint)item.Size.Height;
                if(expectedW!=screen.Width||expectedH!=screen.Height)throw new Exception("Select the entire matching display rather than a window.");
                preview=new BackdropForm{Text="RyoLume native optical backing",FormBorderStyle=FormBorderStyle.None,ShowInTaskbar=false,StartPosition=FormStartPosition.Manual,Location=new Point(initial.Left,initial.Top),Size=new Size(initial.Right-initial.Left,initial.Bottom-initial.Top),BackColor=Color.Black};
                preview.Show();preview.Hide();
                if(!GetWindowDisplayAffinity(preview.Handle,out previewOriginalAffinity))throw new Exception("Cannot read original backing window protection.");
                previewAffinityKnown=true;
                if(!PreviewSet(previewOriginalAffinity,0x11))throw new Exception("Cannot verify native preview exclusion; stopped to prevent recursion.");
                Emit("selected","Display authorised. Waiting for host exclusion acknowledgement.",verifiedToken);
                if(!await pickerAck.Task.WaitAsync(TimeSpan.FromSeconds(20))||!hostReady){Stop("Host did not authorize local preview");return;}
                if(persistent&&!MonitorConsent.Matches(MonitorConsent.Current(host),verifiedToken))throw new InvalidOperationException("The selected monitor changed before starting capture.");
                if(!AffinityIs(host,0x11))throw new InvalidOperationException("Host capture exclusion was not verified.");
                (wr,d,c)=Device();var adapter=AdapterInfo(d);(cap,scale)=RenderPolicy(adapter.vendor,adapter.memory,requestedCap,profile);Emit("adapter",$"{adapter.name} | vendor 0x{adapter.vendor:X4} | {adapter.memory/1073741824.0:F1} GiB | {profile}: {cap} FPS / {scale*100:F0}%");gpu=new GpuLens(d,c,scale);factory=DXGI.CreateDXGIFactory2<IDXGIFactory2>(false);
                uint ow=Math.Max(2,(uint)Math.Round(expectedW*scale)),oh=Math.Max(2,(uint)Math.Round(expectedH*scale));
                var desc=new SwapChainDescription1(ow,oh,Format.B8G8R8A8_UNorm,false,Usage.RenderTargetOutput,2,Scaling.Stretch,SwapEffect.FlipDiscard,AlphaMode.Ignore,SwapChainFlags.None);
                swap=factory.CreateSwapChainForHwnd(d,preview.Handle,desc);
                closedHandler=(_,__)=>{lock(gate){sourceClosed=true;live=false;captureGeneration.Invalidate();renderAllowed=false;}if(!control.IsDisposed)control.BeginInvoke(new Action(()=>{if(persistent)Emit("error","Authorised capture source closed. Restoration paused.");Stop("Capture source closed");}));};item.Closed+=closedHandler;
                handler=(sender,args2)=>{lock(gate){if(!live)return;try{using var frame=sender.TryGetNextFrame();if(frame==null)return;
                    if(frame.ContentSize.Width!=expectedW||frame.ContentSize.Height!=expectedH)throw new Exception("Display geometry changed. Select again.");
                    if(!renderAllowed)return;long now=Stopwatch.GetTimestamp(),period=Stopwatch.Frequency/cap;
                    if(due==0)due=now;if(now+Stopwatch.Frequency/3000<due)return;due+=period;while(due<now-period)due+=period;
                    bool first=!framePresented;framePresented=false;
                    using var tex=Texture(frame.Surface);gpu!.SetParams(crop,new Vector4(strength,blur,1,aspect),geometry);gpu.Copy(tex);gpu.Draw(true);gpu.Present(swap!);framePresented=true;
                    if(first&&previewOriginalAffinity==0&&demoToken!=null)Emit("demo_ready","Last complete GPU frame is available.");
                    double elapsed=(Stopwatch.GetTimestamp()-now)*1000.0/Stopwatch.Frequency;metricFrames++;metricSubmit+=elapsed;
                    if(requestedCap==0&&cap==60){slowFrames=elapsed>13?slowFrames+1:Math.Max(0,slowFrames-1);if(slowFrames>=12){cap=30;due=0;scale=.5f;framePresented=false;Emit("demo_unavailable","Waiting for the first complete frame after a raster change.");gpu.Dispose();gpu=new GpuLens(d!,c!,scale);
                        swap!.ResizeBuffers(2,Math.Max(2,(uint)Math.Round(expectedW*scale)),Math.Max(2,(uint)Math.Round(expectedH*scale)),Format.B8G8R8A8_UNorm).CheckError();
                        Emit("quality","Auto: reduced to 30 FPS / 50% raster due to sustained frame-submit time.");}}
                }catch(Exception ex){live=false;control.BeginInvoke(new Action(()=>{Emit("error",ex.GetType().Name+": "+ex.Message);Stop(ex.GetType().Name+": "+ex.Message);}));}}};
                captureDisposed=true;lock(gate)live=true;timer.Start();control.Hide();if(!restore)SetForegroundWindow(host);Emit("active","Selected display is ready; capture runs only while visible and foreground by default.");
            }catch(Exception ex){Emit("error",ex.Message);Stop(ex.GetType().Name+": "+ex.Message);}
        }
        choose.Click+=async (_,__)=>await StartSelection();
        // Restoration is requested only by the trusted host after its saved
        // per-profile consent has been checked. No picker, no source substitution,
        // no forced focus; the protected OS indicator remains enabled.
        if(restore)control.Shown+=async (_,__)=>await StartSelection();
        if(idle){control.Shown+=async (_,__)=>{await Task.Delay(300);Emit(!live&&item==null&&session==null?"idle_verified":"error","No capture source selected");Stop();};}
        Application.Run(control);
    }
}
