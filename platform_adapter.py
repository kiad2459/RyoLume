"""OS decisions. Desktop integration is verified on Windows x64 only."""
from __future__ import annotations
import base64
import os
from pathlib import Path
import sys


def fit_startup_bounds(area, window_size, minimum=(1,1)):
    """Fit final native window size to the actual monitor working area."""
    left,top,aw,ah=map(int,area)
    width,height=map(int,window_size)
    mw,mh=map(int,minimum)
    width=max(mw,min(width,aw))
    height=max(mh,min(height,ah))
    return left+(aw-width)//2,top+(ah-height)//2,width,height


class Platform:
    def __init__(self, system=sys.platform):
        self.system = system
        self.supports_installer = system == "win32"
        self.supports_powershell = system == "win32"

    def profile(self,beta=False):
        override = os.environ.get("PLUME_DATA_DIR")
        if override:
            return Path(override).expanduser().resolve()
        if self.system == "win32":
            return (Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local") / ("RyoLumeBeta" if beta else "Plume")).resolve()
        if self.system == "darwin":
            return Path.home() / "Library" / "Application Support" / ("RyoLumeBeta" if beta else "RyoLume")
        return (Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share") / ("ryolume-beta" if beta else "ryolume")).resolve()

    def open_local(self, path):
        if self.system != "win32":
            raise OSError("Desktop opening is unavailable on this platform")
        # Caller verifies type, digest, scope and the explicit user gesture.
        os.startfile(str(Path(path).resolve(strict=True)))

    def shell_command(self, command, workspace):
        """Build arguments only for a command already reviewed by the policy."""
        if not self.supports_powershell:
            raise OSError("Windows PowerShell is unavailable on this platform")
        if not Path(workspace).is_dir():
            raise OSError("Workspace is unavailable")
        ps = ("[Console]::OutputEncoding = [Text.UTF8Encoding]::new($false); "
              "$ErrorActionPreference='Stop'; $ProgressPreference='SilentlyContinue';\n" +
              command + "\nif ($LASTEXITCODE -ne $null) { exit $LASTEXITCODE }")
        encoded = base64.b64encode(ps.encode("utf-16-le")).decode("ascii")
        exe = Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
        return [str(exe), "-NoLogo", "-NoProfile", "-NonInteractive", "-EncodedCommand", encoded]


HOST = Platform()
