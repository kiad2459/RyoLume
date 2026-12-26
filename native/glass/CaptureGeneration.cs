using System;

internal sealed class CaptureGeneration
{
    long next, current;
    public long Begin()
    {
        if (current != 0) throw new InvalidOperationException("Previous capture pool still active.");
        return current = checked(++next);
    }
    public void Invalidate() => current = 0;
    public bool IsCurrent(long generation) => generation != 0 && generation == current;
    public static void SelfCheck()
    {
        var epoch = new CaptureGeneration();
        var a = epoch.Begin();
        if (!epoch.IsCurrent(a)) throw new Exception("First capture inactive.");
        bool refused = false;
        try { epoch.Begin(); } catch (InvalidOperationException) { refused = true; }
        if (!refused) throw new Exception("Capture pool reused before retirement.");
        epoch.Invalidate();
        if (epoch.IsCurrent(a)) throw new Exception("Retired callback admitted.");
        var b = epoch.Begin();
        if (epoch.IsCurrent(a) || !epoch.IsCurrent(b) || a == b) throw new Exception("Queued old callback admitted to fresh pool.");
        epoch.Invalidate();
        if (epoch.IsCurrent(b)) throw new Exception("Stopped callback admitted.");
    }
}
