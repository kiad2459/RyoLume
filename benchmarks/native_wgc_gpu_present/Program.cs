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

// Own process synthetic test window only. No arbitrary capture source, no persistent frame data.
static class Probe {
    [DllImport("d3d11.dll")] static extern int D3D11CreateDevice(nint adapter,int driver,nint software,uint flags,nint levels,uint levelCount,uint sdk,out nint dev,out uint lvl,out nint ctx);
    [DllImport("d3d11.dll")] static extern int CreateDirect3D11DeviceFromDXGIDevice(nint dxgi,out nint obj);
    [DllImport("combase.dll")] static extern int WindowsCreateString([MarshalAs(UnmanagedType.LPWStr)] string value,uint length,out nint hstring);
    [DllImport("combase.dll")] static extern int WindowsDeleteString(nint hstring);
    [DllImport("combase.dll")] static extern int RoGetActivationFactory(nint id,ref Guid iid,out nint factory);
    [DllImport("user32.dll")] static extern uint GetWindowThreadProcessId(nint hwnd,out uint pid);
    [ComImport,Guid("3628E81B-3CAC-4C60-B7F4-23CE0E0C3356"),InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    interface ICaptureItemInterop {
        [PreserveSig] int CreateForWindow(nint hwnd,ref Guid iid,out nint item);
        [PreserveSig] int CreateForMonitor(nint monitor,ref Guid iid,out nint item);
    }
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
    static GraphicsCaptureItem OwnFixture(Form form){
        GetWindowThreadProcessId(form.Handle,out var pid);
        if(pid!=Environment.ProcessId||form.Name!="RyoLumeSyntheticOnly")throw new InvalidOperationException("not the own synthetic fixture");
        nint str=0,factory=0,item=0;object? com=null;
        try{
            const string name="Windows.Graphics.Capture.GraphicsCaptureItem";
            Marshal.ThrowExceptionForHR(WindowsCreateString(name,(uint)name.Length,out str));
            Guid interop=new("3628E81B-3CAC-4C60-B7F4-23CE0E0C3356"),iid=new("79C3F95B-31F7-4EC2-A464-632EF5D30760");
            Marshal.ThrowExceptionForHR(RoGetActivationFactory(str,ref interop,out factory));
            com=Marshal.GetObjectForIUnknown(factory);
            Marshal.ThrowExceptionForHR(((ICaptureItemInterop)com).CreateForWindow(form.Handle,ref iid,out item));
            return GraphicsCaptureItem.FromAbi(item);
        }finally{if(item!=0)Marshal.Release(item);if(com!=null&&Marshal.IsComObject(com))Marshal.FinalReleaseComObject(com);if(factory!=0)Marshal.Release(factory);if(str!=0)WindowsDeleteString(str);}
    }
    const string VS=@"struct O{float4 p:SV_Position;float2 uv:TEXCOORD0;};O main(uint i:SV_VertexID){O o;o.uv=float2((i<<1)&2,i&2);o.p=float4(o.uv*float2(2,-2)+float2(-1,1),0,1);return o;}";
    const string SAMPLE=@"Texture2D<float4> scene:register(t0);SamplerState smp:register(s0);cbuffer Crop:register(b0){float4 crop;};float4 main(float4 p:SV_Position,float2 uv:TEXCOORD0):SV_Target{return scene.Sample(smp,crop.xy+uv*crop.zw);}";
    const string LENS=@"Texture2D<float4> scene:register(t0);SamplerState smp:register(s0);cbuffer Crop:register(b0){float4 crop;};
float sdf(float2 p){float2 q=abs(p)-float2(.355,.31)+.062;return length(max(q,0.))+min(max(q.x,q.y),0.)-.062;}
float4 main(float4 pos:SV_Position,float2 uv:TEXCOORD0):SV_Target{
float2 p=uv-.5;float d=sdf(p);float i=1.-smoothstep(-.0015,.002,d);float edge=exp(-pow((d+.013)/.030,2.))*i;
float2 n=normalize(float2(sdf(p+float2(.001,0))-sdf(p-float2(.001,0)),sdf(p+float2(0,.001))-sdf(p-float2(0,.001)))+1e-6);
float2 q=uv-n*.035*edge;return scene.Sample(smp,crop.xy+q*crop.zw);}";
    sealed class GpuLens:IDisposable{
        readonly ID3D11Device d;readonly ID3D11DeviceContext c;readonly ID3D11VertexShader vs;
        readonly ID3D11PixelShader plain,lens;readonly ID3D11SamplerState sampler;readonly ID3D11Buffer cropBuffer;Vector4 crop=new(0,0,1,1);
        ID3D11Texture2D? input,output,stage;ID3D11ShaderResourceView? srv;ID3D11RenderTargetView? rtv;
        uint w,h;
        public GpuLens(ID3D11Device dev,ID3D11DeviceContext ctx){
            d=dev;c=ctx;
            vs=d.CreateVertexShader(Compiler.Compile(VS,"main","fixture-vs","vs_5_0",ShaderFlags.OptimizationLevel3,EffectFlags.None).Span);
            plain=d.CreatePixelShader(Compiler.Compile(SAMPLE,"main","fixture-plain","ps_5_0",ShaderFlags.OptimizationLevel3,EffectFlags.None).Span);
            lens=d.CreatePixelShader(Compiler.Compile(LENS,"main","fixture-lens","ps_5_0",ShaderFlags.OptimizationLevel3,EffectFlags.None).Span);
            cropBuffer=d.CreateBuffer(16,BindFlags.ConstantBuffer,ResourceUsage.Default,CpuAccessFlags.None,ResourceOptionFlags.None,0);
            sampler=d.CreateSamplerState(new SamplerDescription(Filter.MinMagMipLinear,TextureAddressMode.Clamp,TextureAddressMode.Clamp,TextureAddressMode.Clamp,0,1,ComparisonFunction.Never,0,float.MaxValue));
        }
        void Drop(){rtv?.Dispose();srv?.Dispose();stage?.Dispose();output?.Dispose();input?.Dispose();rtv=null;srv=null;input=null;output=null;stage=null;}
        public void Ensure(ID3D11Texture2D src){
            var desc=src.Description;if(w==desc.Width&&h==desc.Height&&input!=null)return;Drop();w=desc.Width;h=desc.Height;
            var common=new Texture2DDescription(desc.Format,w,h,1,1,BindFlags.ShaderResource,ResourceUsage.Default,CpuAccessFlags.None,1,0,ResourceOptionFlags.None);
            input=d.CreateTexture2D(common);srv=d.CreateShaderResourceView(input);
            common.BindFlags=BindFlags.RenderTarget;output=d.CreateTexture2D(common);rtv=d.CreateRenderTargetView(output);
            common.BindFlags=BindFlags.None;common.Usage=ResourceUsage.Staging;common.CPUAccessFlags=CpuAccessFlags.Read;
            stage=d.CreateTexture2D(common);
        }
        public void Copy(ID3D11Texture2D src){Ensure(src);c.CopyResource(input!,src);}
        public void SetCrop(Vector4 r){
            if(r.X<0||r.Y<0||r.Z<=0||r.W<=0||r.X+r.Z>1||r.Y+r.W>1)throw new ArgumentOutOfRangeException("crop");
            crop=r;
        }
        public void Draw(bool warped){
            c.UpdateSubresource(in crop,cropBuffer,0,0,0,null);c.PSSetConstantBuffer(0,cropBuffer);

            c.OMSetRenderTargets(rtv!);c.RSSetViewport(0,0,w,h,0,1);c.IASetPrimitiveTopology(PrimitiveTopology.TriangleList);c.VSSetShader(vs);c.PSSetShader(warped?lens:plain);c.PSSetSampler(0,sampler);c.PSSetShaderResource(0,srv);c.Draw(3,0);c.PSSetShaderResource(0,null);
        }
        public void Present(IDXGISwapChain1 swap){
            using var back=swap.GetBuffer<ID3D11Texture2D>(0);
            c.CopyResource(back,output!);swap.Present(0).CheckError();
        }
        public int[] EdgeSamples(){
            // This staging read is used ONLY for numerical proof on the own synthetic fixture.
            c.CopyResource(stage!,output!);var map=c.Map(stage!,0,MapMode.Read,Vortice.Direct3D11.MapFlags.None);
            try{var values=new int[3*64];for(int i=0;i<64;i++){int x=(int)(w*(.77+.077*i/63)),y=(int)(h*.47);
                    int offset=checked((int)(y*map.RowPitch+x*4));for(int k=0;k<3;k++)values[i*3+k]=Marshal.ReadByte(map.DataPointer,offset+k);}
                return values;
            }finally{c.Unmap(stage!,0);}
        }
        public void Dispose(){c.ClearState();Drop();cropBuffer.Dispose();sampler.Dispose();lens.Dispose();plain.Dispose();vs.Dispose();}
    }
    [STAThread] static void Main(){
        var report=Path.Combine(Path.GetTempPath(),"ryolume-wgc-crop.json");
        var f=new Form{Name="RyoLumeSyntheticOnly",Text="RyoLume WGC GPU synthetic fixture",Width=640,Height=420,BackColor=Color.CornflowerBlue,StartPosition=FormStartPosition.CenterScreen};
        int toggles=0;f.Paint+=(_,e)=>{for(int x=-20;x<f.ClientSize.Width+20;x+=18){var pos=x+toggles%18;using var brush=new SolidBrush((x/18)%2==0?Color.Indigo:Color.LightCyan);e.Graphics.FillRectangle(brush,pos,0,9,f.ClientSize.Height);}};
        f.Shown+=async (_,__)=>{
            var sw=Stopwatch.StartNew();int frames=0,width=0,height=0,warpDelta=0,motionDelta=0,presented=0,cropDelta=0;string? err=null;int[]? first=null;object gate=new();
            try{
                if(!GraphicsCaptureSession.IsSupported())throw new NotSupportedException("GraphicsCaptureSession unsupported");
                var (winrt,device,context)=Device();using var dev=winrt;using var d=device;using var c=context;using var gpu=new GpuLens(d,c);
                var item=OwnFixture(f);
                using var preview=new Form{Name="RyoLumeSyntheticPreview",Text="RyoLume synthetic GPU lens output",Width=640,Height=420,StartPosition=FormStartPosition.Manual,Location=new Point(Math.Max(0,f.Left+90),Math.Max(0,f.Top+70)),BackColor=Color.Black};
                preview.Show();
                using var factory=DXGI.CreateDXGIFactory2<IDXGIFactory2>(false);
                var desc=new SwapChainDescription1((uint)item.Size.Width,(uint)item.Size.Height,Format.B8G8R8A8_UNorm,false,Usage.RenderTargetOutput,2,Scaling.Stretch,SwapEffect.FlipDiscard,AlphaMode.Ignore,SwapChainFlags.None);
                using var swap=factory.CreateSwapChainForHwnd(d,preview.Handle,desc);
                using var pool=Direct3D11CaptureFramePool.CreateFreeThreaded(dev,DirectXPixelFormat.B8G8R8A8UIntNormalized,2,item.Size);
                using var session=pool.CreateCaptureSession(item);
                bool closing=false;
                Windows.Foundation.TypedEventHandler<Direct3D11CaptureFramePool,object> handler=(sender,args)=>{
                    lock(gate){if(closing||err!=null)return;try{using var frame=sender.TryGetNextFrame();if(frame==null)return;using var tex=Texture(frame.Surface);width=frame.ContentSize.Width;height=frame.ContentSize.Height;gpu.Copy(tex);
                        if(frames==0){gpu.SetCrop(new Vector4(0,0,1,1));gpu.Draw(false);var full=gpu.EdgeSamples();gpu.SetCrop(new Vector4(.12f,.12f,.75f,.75f));gpu.Draw(false);var plain=gpu.EdgeSamples();cropDelta=full.Zip(plain,(a,b)=>Math.Abs(a-b)).Sum();gpu.Draw(true);first=gpu.EdgeSamples();warpDelta=plain.Zip(first,(a,b)=>Math.Abs(a-b)).Sum();}
                        else {gpu.Draw(true);if(frames%12==0&&first!=null){var now=gpu.EdgeSamples();motionDelta=Math.Max(motionDelta,now.Zip(first,(a,b)=>Math.Abs(a-b)).Sum());}}
                        gpu.Present(swap);presented++;frames++;
                    }catch(Exception e){err=e.GetType().Name+": "+e.Message;}}};
                pool.FrameArrived+=handler;session.StartCapture();
                using var timer=new System.Windows.Forms.Timer{Interval=25};
                timer.Tick+=(_,__)=>{toggles++;f.BackColor=toggles%2==0?Color.CornflowerBlue:Color.IndianRed;f.Invalidate();};
                timer.Start();await Task.Delay(3000);timer.Stop();
                lock(gate){closing=true;}pool.FrameArrived-=handler;
            }catch(Exception e){err=e.GetType().Name+": "+e.Message;}
            finally{var data=new{status=frames>4&&presented==frames&&cropDelta>100&&warpDelta>100&&motionDelta>100&&err==null?"PASS":"FAIL",source="OWN_SYNTHETIC_WINDOW_ONLY",frames,presented,toggles,width,height,cropDelta,warpDelta,motionDelta,elapsed_ms=sw.ElapsedMilliseconds,error=err,frame_storage=false,real_desktop=false};var output=JsonSerializer.Serialize(data);Console.WriteLine(output);File.WriteAllText(report,output);f.Close();}
        };Application.Run(f);
    }
}
