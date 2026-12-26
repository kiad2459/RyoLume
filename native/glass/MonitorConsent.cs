using System.Runtime.InteropServices;
using System.Security.Cryptography;
using System.Text;
using Windows.Graphics.Capture;

// No capture on enumeration. The token binds local OS monitor interface
// identity AND full display geometry; it is never sent over a network.
static class MonitorConsent {
    const string MonitorClass="{e6f07b5f-ee97-4a90-b076-33f57bf4eaa7}";
    internal sealed record Display(nint Handle,Rectangle Bounds,string Token,string Label);
    [StructLayout(LayoutKind.Sequential,CharSet=CharSet.Unicode)] struct DisplayDevice {
        public int cb;
        [MarshalAs(UnmanagedType.ByValTStr,SizeConst=32)] public string DeviceName;
        [MarshalAs(UnmanagedType.ByValTStr,SizeConst=128)] public string DeviceString;
        public uint StateFlags;
        [MarshalAs(UnmanagedType.ByValTStr,SizeConst=128)] public string DeviceID;
        [MarshalAs(UnmanagedType.ByValTStr,SizeConst=128)] public string DeviceKey;
    }
    [DllImport("user32.dll",CharSet=CharSet.Unicode,SetLastError=true)]
    static extern bool EnumDisplayDevices(string device,uint index,ref DisplayDevice info,uint flags);
    [DllImport("user32.dll")] static extern nint MonitorFromWindow(nint window,uint flags);
    [DllImport("user32.dll")] static extern nint GetDesktopWindow();
    [DllImport("combase.dll",CharSet=CharSet.Unicode)] static extern int WindowsCreateString(string value,uint length,out nint handle);
    [DllImport("combase.dll")] static extern int WindowsDeleteString(nint handle);
    [DllImport("combase.dll")] static extern int RoGetActivationFactory(nint classId,ref Guid iid,out nint factory);
    [ComImport,Guid("3628E81B-3CAC-4C60-B7F4-23CE0E0C3356"),InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    interface IGraphicsCaptureItemInterop {
        [PreserveSig] int CreateForWindow(nint window,ref Guid iid,out nint item);
        [PreserveSig] int CreateForMonitor(nint monitor,ref Guid iid,out nint item);
    }
    internal static bool ValidToken(string? token)=>token!=null&&token.Length==64&&token.All(c=>c is >= '0' and <= '9' or >= 'a' and <= 'f');
    internal static string? Fingerprint(string? interfaceName,Rectangle bounds) {
        // Reject null/truncated, generic/non-PnP, and non-monitor interface IDs.
        if(string.IsNullOrWhiteSpace(interfaceName)||!interfaceName.StartsWith(@"\\?\DISPLAY#",StringComparison.OrdinalIgnoreCase)
            ||!interfaceName.EndsWith(MonitorClass,StringComparison.OrdinalIgnoreCase)
            ||interfaceName.Contains("Default_Monitor",StringComparison.OrdinalIgnoreCase)
            ||bounds.Width<=0||bounds.Height<=0)return null;
        return Convert.ToHexString(SHA256.HashData(Encoding.UTF8.GetBytes(
            $"{interfaceName.ToUpperInvariant()}|{bounds.X}|{bounds.Y}|{bounds.Width}|{bounds.Height}"))).ToLowerInvariant();
    }
    internal static Display? Current(nint host) {
        if(host==0||SystemInformation.TerminalServerSession||Screen.AllScreens.Length!=1)return null;
        var screen=Screen.FromHandle(host);nint hmon=MonitorFromWindow(host,0);
        if(hmon==0)return null;
        var devices=new List<DisplayDevice>();
        for(uint i=0;i<32;i++){
            var dev=new DisplayDevice{cb=Marshal.SizeOf<DisplayDevice>()};
            if(!EnumDisplayDevices(screen.DeviceName,i,ref dev,1))break;
            // DISPLAY_DEVICE_ACTIVE, child monitor. Multiple active children
            // can indicate cloning; never infer a physical target in that case.
            if((dev.StateFlags&1)!=0)devices.Add(dev);
        }
        if(devices.Count!=1)return null;
        var selected=devices[0];string? token=Fingerprint(selected.DeviceID,screen.Bounds);
        if(token==null)return null;
        string label=string.IsNullOrWhiteSpace(selected.DeviceString)?"唯一显示器":selected.DeviceString;
        label=new string(label.Where(c=>!char.IsControl(c)).Take(80).ToArray());
        return new Display(hmon,screen.Bounds,token,$"{label}  ·  {screen.Bounds.Width} × {screen.Bounds.Height}");
    }
    internal static bool MetadataAvailable()=>Current(GetDesktopWindow())!=null;
    internal static bool Matches(Display? actual,string? expected)=>actual!=null&&ValidToken(expected)
        &&string.Equals(actual.Token,expected,StringComparison.Ordinal);
    internal static T OpenAuthorised<T>(Display? actual,string? expected,Func<nint,T> create) {
        if(!Matches(actual,expected))throw new InvalidOperationException("Saved display changed or its physical identity cannot be verified. Authorise the display again; no other display was selected.");
        return create(actual!.Handle);
    }
    static T WithDesktopFactory<T>(Func<IGraphicsCaptureItemInterop,T> action) {
        nint hstr=0,factory=0;object? rcw=null;
        const string runtimeClass="Windows.Graphics.Capture.GraphicsCaptureItem";
        try{
            Marshal.ThrowExceptionForHR(WindowsCreateString(runtimeClass,(uint)runtimeClass.Length,out hstr));
            Guid factoryIid=new("3628E81B-3CAC-4C60-B7F4-23CE0E0C3356");
            Marshal.ThrowExceptionForHR(RoGetActivationFactory(hstr,ref factoryIid,out factory));
            rcw=Marshal.GetObjectForIUnknown(factory);
            return action((IGraphicsCaptureItemInterop)rcw);
        }finally{
            if(rcw!=null&&Marshal.IsComObject(rcw))Marshal.ReleaseComObject(rcw);
            if(factory!=0)Marshal.Release(factory);
            if(hstr!=0)WindowsDeleteString(hstr);
        }
    }
    internal static bool FactoryAvailable() {
        // QI/activation only: no GraphicsCaptureItem creation, no capture.
        return WithDesktopFactory(interop=>interop!=null);
    }
    internal static GraphicsCaptureItem CreateMonitorItem(nint monitor) {
        // Official Desktop interop API (Windows 10 1903+), not the packaged
        // TryCreateFromDisplayId path. Never ignore HRESULT or retry with a
        // different display/API if Windows rejects this request.
        return WithDesktopFactory(interop=>{
            nint item=0;
            try{
                Guid itemIid=new("79C3F95B-31F7-4EC2-A464-632EF5D30760");
                Marshal.ThrowExceptionForHR(interop.CreateForMonitor(monitor,ref itemIid,out item));
                return GraphicsCaptureItem.FromAbi(item)??throw new InvalidOperationException("Windows did not provide a capture item for the authorised monitor.");
            }finally{if(item!=0)Marshal.Release(item);}
        });
    }
#if DEBUG
    [DllImport("user32.dll")] static extern uint GetWindowThreadProcessId(nint hwnd,out uint pid);
    internal static GraphicsCaptureItem CreateSyntheticWindowItem(Form ownedForm){
        if(!ownedForm.IsHandleCreated||ownedForm.IsDisposed||GetWindowThreadProcessId(ownedForm.Handle,out uint pid)==0||pid!=Environment.ProcessId)
            throw new InvalidOperationException("Only the debug fixture's own window may be captured.");
        return WithDesktopFactory(interop=>{
            nint item=0;
            try{
                Guid iid=new("79C3F95B-31F7-4EC2-A464-632EF5D30760");
                Marshal.ThrowExceptionForHR(interop.CreateForWindow(ownedForm.Handle,ref iid,out item));
                return GraphicsCaptureItem.FromAbi(item)??throw new InvalidOperationException("Synthetic window item unavailable.");
            }finally{if(item!=0)Marshal.Release(item);}
        });
    }
#endif
    internal static void SelfCheck() {
        var box=new Rectangle(0,0,1920,1080);
        const string first=@"\\?\DISPLAY#MOCK_A#SYNTHETIC#{e6f07b5f-ee97-4a90-b076-33f57bf4eaa7}";
        const string second=@"\\?\DISPLAY#MOCK_B#SYNTHETIC#{e6f07b5f-ee97-4a90-b076-33f57bf4eaa7}";
        string a=Fingerprint(first,box)??throw new Exception("Fingerprint fixture invalid");
        if(a!=Fingerprint(first.ToLowerInvariant(),box)||a==Fingerprint(second,box)||a==Fingerprint(first,new Rectangle(0,0,2560,1600))
            ||Fingerprint("DISPLAY1",box)!=null||Fingerprint(first.Substring(0,first.Length-3),box)!=null)throw new Exception("Identity fixture failed");
        var display=new Display((nint)123,box,a,"synthetic monitor");
        int opens=0;
        foreach(var token in new string?[]{null,"wrong",Fingerprint(second,box)}) {
            try{OpenAuthorised(display,token,h=>{opens++;return h;});throw new Exception("Invalid token accepted");}
            catch(InvalidOperationException){}
        }
        try{OpenAuthorised<nint>(null,a,h=>{opens++;return h;});throw new Exception("Absent display accepted");}catch(InvalidOperationException){}
        if(opens!=0||OpenAuthorised(display,a,h=>{opens++;return h;})!=(nint)123||opens!=1)throw new Exception("Monitor routing fixture failed");
        // Windows access-denied is propagated; no second create or fallback.
        try{OpenAuthorised<nint>(display,a,h=>{opens++;throw new UnauthorizedAccessException("fixture denial");});throw new Exception("Access denied ignored");}
        catch(UnauthorizedAccessException){}
        if(opens!=2)throw new Exception("Unexpected retry");
    }
}
