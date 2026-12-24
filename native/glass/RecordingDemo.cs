using System;

// UI-thread-only lifecycle gate. The capture callback is separately stopped
// under its renderer lock before DisposeSessionAndPool. No recordable state
// may retain an active capture session.
internal sealed class RecordingDemo {
    internal enum Stage { Live, Freezing, CaptureStopped, AwaitHostVisible, Demo, Resuming, BothExcluded, Stopped }
    internal Stage State{get;private set;}=Stage.Live;
    internal bool AllowsCapture=>State==Stage.Live;
    internal bool Frozen=>State is Stage.AwaitHostVisible or Stage.Demo or Stage.Resuming or Stage.BothExcluded;
    internal bool AwaitingHost=>State==Stage.AwaitHostVisible;
    internal void BeginFreeze(bool hasRenderedFrame,bool previewOriginallyRecordable){
        if(State!=Stage.Live||!hasRenderedFrame||!previewOriginallyRecordable)throw new InvalidOperationException("A successfully rendered frame and recordable original preview are required.");
        State=Stage.Freezing;
    }
    internal void CaptureStopped(){
        if(State!=Stage.Freezing)throw new InvalidOperationException("Unexpected capture stop acknowledgement.");
        State=Stage.CaptureStopped;
    }
    internal void PreviewReleased(){
        if(State!=Stage.CaptureStopped)throw new InvalidOperationException("Capture must stop before preview protection is released.");
        State=Stage.AwaitHostVisible;
    }
    internal void HostVisible(){
        if(State!=Stage.AwaitHostVisible)throw new InvalidOperationException("Capture disposal and preview release must precede host release.");
        State=Stage.Demo;
    }
    internal void StartResume(bool hostExcluded,bool sameDisplay){
        if(State!=Stage.Demo||!hostExcluded||!sameDisplay)throw new InvalidOperationException("Both capture protection and the original monitor must be verified before resuming.");
        State=Stage.Resuming;
    }
    internal void PreviewExcluded(){
        if(State!=Stage.Resuming)throw new InvalidOperationException("Missing host exclusion.");
        State=Stage.BothExcluded;
    }
    internal void PoolReady(){
        if(State!=Stage.BothExcluded)throw new InvalidOperationException("Capture may not restart before both exclusions.");
        State=Stage.Live;
    }
    internal void Stop()=>State=Stage.Stopped;
    internal static void SelfCheck(){
        void Reject(Action op){try{op();}catch(InvalidOperationException){return;}throw new Exception("Unsafe recording transition was accepted");}
        var d=new RecordingDemo();Reject(()=>d.BeginFreeze(false,true));Reject(()=>d.BeginFreeze(true,false));
        Reject(d.PreviewReleased);Reject(d.HostVisible);d.BeginFreeze(true,true);if(d.AllowsCapture)throw new Exception("Capture was not blocked");
        Reject(d.PreviewReleased);d.CaptureStopped();Reject(d.HostVisible);d.PreviewReleased();
        if(d.AllowsCapture||!d.Frozen)throw new Exception("Frozen state was not protected");
        d.HostVisible();Reject(()=>d.StartResume(false,true));Reject(()=>d.StartResume(true,false));Reject(d.PoolReady);
        d.StartResume(true,true);if(d.AllowsCapture)throw new Exception("Capture resumed before preview exclusion");
        Reject(d.PoolReady);d.PreviewExcluded();if(d.AllowsCapture)throw new Exception("Capture resumed before pool recreated");
        d.PoolReady();if(!d.AllowsCapture)throw new Exception("Verified capture did not resume");
        d.Stop();Reject(()=>d.BeginFreeze(true,true));Reject(()=>d.StartResume(true,true));
        // Every partial failure can stop without ever reaching Live.
        d=new RecordingDemo();d.BeginFreeze(true,true);d.CaptureStopped();d.Stop();Reject(d.PreviewReleased);
        d=new RecordingDemo();d.BeginFreeze(true,true);d.CaptureStopped();d.PreviewReleased();d.HostVisible();d.StartResume(true,true);d.Stop();Reject(d.PoolReady);
    }
}
