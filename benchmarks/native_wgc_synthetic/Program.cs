using System.Diagnostics;
using System.Runtime.InteropServices;
using System.Text.Json;
using Windows.Graphics.Capture;
using Windows.Graphics.DirectX;
using Windows.Graphics.DirectX.Direct3D11;

// Synthetic test only. The capture item is an own-process test form and no frames are read or retained.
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
    static IDirect3DDevice Device(){
        nint dev=0,ctx=0,dxgi=0,unknown=0;
        try{
            Marshal.ThrowExceptionForHR(D3D11CreateDevice(0,1,0,0x20,0,0,7,out dev,out _,out ctx));
            Guid iid=new("54EC77FA-1377-44E6-8C32-88FD5F44C84C");
            Marshal.ThrowExceptionForHR(Marshal.QueryInterface(dev,ref iid,out dxgi));
            Marshal.ThrowExceptionForHR(CreateDirect3D11DeviceFromDXGIDevice(dxgi,out unknown));
            return WinRT.MarshalInterface<IDirect3DDevice>.FromAbi(unknown);
        }finally{foreach(var p in new[]{unknown,dxgi,ctx,dev})if(p!=0)Marshal.Release(p);}
    }
    static GraphicsCaptureItem OwnFixture(Form form){
        GetWindowThreadProcessId(form.Handle,out var pid);
        if(pid!=Environment.ProcessId||form.Name!="RyoLumeSyntheticOnly")throw new InvalidOperationException("not the own synthetic fixture");
        nint str=0,factory=0,item=0;
        object? com=null;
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
    [STAThread] static void Main(){
        var report=Path.Combine(Path.GetTempPath(),"ryolume-wgc-synthetic.json");
        var f=new Form{Name="RyoLumeSyntheticOnly",Text="RyoLume WGC synthetic fixture",Width=500,Height=340,BackColor=Color.CornflowerBlue,StartPosition=FormStartPosition.CenterScreen};
        f.Shown+=async (_,__)=>{
            var sw=Stopwatch.StartNew();int frames=0,toggles=0,width=0,height=0;string? err=null;
            try{
                if(!GraphicsCaptureSession.IsSupported())throw new NotSupportedException("GraphicsCaptureSession unsupported");
                using var dev=Device();
                var item=OwnFixture(f);
                using var pool=Direct3D11CaptureFramePool.CreateFreeThreaded(dev,DirectXPixelFormat.B8G8R8A8UIntNormalized,2,item.Size);
                using var session=pool.CreateCaptureSession(item);
                pool.FrameArrived+=(sender,args)=>{try{using var frame=sender.TryGetNextFrame();if(frame!=null){width=frame.ContentSize.Width;height=frame.ContentSize.Height;Interlocked.Increment(ref frames);}}catch(Exception e){err=e.GetType().Name;}};
                session.StartCapture();
                using var timer=new System.Windows.Forms.Timer{Interval=32};
                timer.Tick+=(_,__)=>{toggles++;f.BackColor=toggles%2==0?Color.CornflowerBlue:Color.IndianRed;f.Invalidate();};
                timer.Start();await Task.Delay(2400);timer.Stop();
            }catch(Exception e){err=e.GetType().Name+": "+e.Message;}
            finally{
                var data=new{status=frames>4&&err==null?"PASS":"FAIL",source="OWN_SYNTHETIC_WINDOW_ONLY",frames,toggles,width,height,elapsed_ms=sw.ElapsedMilliseconds,error=err,frame_storage=false};
                var output=JsonSerializer.Serialize(data);Console.WriteLine(output);File.WriteAllText(report,output);f.Close();
            }
        };Application.Run(f);
    }
}
