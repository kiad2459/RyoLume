"""Conservative portable shortcut migration, only after the new UI is ready."""
from __future__ import annotations
import os,subprocess,sys,time
from pathlib import Path


def migrate_after_ready(window,root,version,profile,workspaces=(),*,timeout=20):
    if sys.platform!="win32" or {"--memory-profile","--plan-preview","--self-check","--legacy"}.intersection(sys.argv):return False
    from update_install import can_install,portable_root
    try:
        root=Path(root).resolve(strict=True)
        # MSI already migrates the managed shortcuts as part of its transaction.
        if can_install(root,version) or not portable_root(root,version,profile,workspaces=workspaces):return False
        script=root/"tools"/"windows"/"migrate-brand-shortcuts.ps1"
        if not script.is_file():return False
        # Observe a live, initialized WebView. A failed update/failed launch
        # must not touch the user's existing shortcuts, even on rollback.
        deadline=time.monotonic()+timeout
        while time.monotonic()<deadline:
            if window.events.loaded.wait(.25):
                try:
                    if window.evaluate_js("Boolean(window.pywebview && typeof state !== 'undefined' && state.ready && $('startupVeil').hidden)"):break
                except Exception:pass
                time.sleep(.25)
        else:return False
        # Fixed system executable; exact paths passed as separate arguments.
        ps=Path(os.environ.get("SystemRoot",r"C:\Windows"))/"System32"/"WindowsPowerShell"/"v1.0"/"powershell.exe"
        if not ps.is_file():return False
        result=subprocess.run([str(ps),"-NoLogo","-NoProfile","-NonInteractive","-File",str(script),"-Root",str(root),"-Version",version],cwd=str(root),capture_output=True,timeout=15,creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
        return result.returncode==0
    except (OSError,ValueError,TypeError,subprocess.SubprocessError):return False
