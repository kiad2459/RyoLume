"""Build lightweight in-process Windows native LumeGlide.exe launcher.

Compiles a tiny 64-bit WinExe stub using the built-in Windows .NET Framework 4.x
C# compiler (csc.exe), embedding LumeGlide's .ico icon and complete Windows PE
VS_VERSION_INFO metadata. At runtime, LumeGlide.exe loads runtime/python312.dll
in-process via Py_Main (zero pythonw.exe child process), so Windows Task Manager,
window dialogs, and tray/toast attribution identify the GUI host as LumeGlide.
"""
from __future__ import annotations

import os
import re
import subprocess
import tempfile
from pathlib import Path

from release_version import installer_version
from version_info import APP_VERSION

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_ICON = ROOT / "assets" / "branding" / "ryolume" / "desktop-wordmark.ico"
CSC_CANDIDATES = (
    Path(r"C:\Windows\Microsoft.NET\Framework64\v4.0.30319\csc.exe"),
    Path(r"C:\Windows\Microsoft.NET\Framework64\v4.0.30319\csc.exe"),
)

# Without a supportedOS declaration, GetVersionEx reports build 9200 inside
# the branded CLR host on Windows 11. Keep normal user privileges and preserve
# the GUI's existing DPI policy rather than changing them in this manifest.
LAUNCHER_MANIFEST = """<?xml version="1.0" encoding="utf-8"?>
<assembly manifestVersion="1.0" xmlns="urn:schemas-microsoft-com:asm.v1">
  <assemblyIdentity version="1.0.0.0" name="LumeGlide.Desktop"/>
  <trustInfo xmlns="urn:schemas-microsoft-com:asm.v3"><security><requestedPrivileges>
    <requestedExecutionLevel level="asInvoker" uiAccess="false"/>
  </requestedPrivileges></security></trustInfo>
  <compatibility xmlns="urn:schemas-microsoft-com:compatibility.v1"><application>
    <supportedOS Id="{8e0f7a12-bfb3-4fe8-b9a5-48fd50a15a9a}"/>
  </application></compatibility>
</assembly>
"""

LAUNCHER_CS_TEMPLATE = r"""using System;
using System.Collections.Generic;
using System.IO;
using System.Reflection;
using System.Runtime.InteropServices;

[assembly: AssemblyTitle("LumeGlide")]
[assembly: AssemblyDescription("LumeGlide")]
[assembly: AssemblyConfiguration("")]
[assembly: AssemblyCompany("LumeGlide")]
[assembly: AssemblyProduct("LumeGlide")]
[assembly: AssemblyCopyright("Copyright (c) LumeGlide")]
[assembly: AssemblyTrademark("")]
[assembly: AssemblyCulture("")]
[assembly: AssemblyVersion("__ASSEMBLY_VERSION__")]
[assembly: AssemblyFileVersion("__ASSEMBLY_VERSION__")]
[assembly: AssemblyInformationalVersion("__APP_VERSION__")]

internal static class LumeGlideHost
{
    [DllImport("shell32.dll", CharSet = CharSet.Unicode, SetLastError = true)]
    private static extern int SetCurrentProcessExplicitAppUserModelID(string appId);

    [DllImport("kernel32.dll", CharSet = CharSet.Unicode, SetLastError = true)]
    private static extern bool SetDllDirectoryW(string lpPathName);

    [DllImport("kernel32.dll", CharSet = CharSet.Unicode, SetLastError = true)]
    private static extern IntPtr LoadLibraryW(string lpFileName);

    [DllImport("kernel32.dll", CharSet = CharSet.Ansi, SetLastError = true)]
    private static extern IntPtr GetProcAddress(IntPtr hModule, string procName);

    [UnmanagedFunctionPointer(CallingConvention.Cdecl)]
    private delegate int PyMainDelegate(int argc, IntPtr[] argv);

    private static Dictionary<string, string> ReadConfig(string path)
    {
        var cfg = new Dictionary<string, string>(StringComparer.OrdinalIgnoreCase);
        if (!File.Exists(path)) return cfg;
        foreach (string raw in File.ReadAllLines(path))
        {
            string line = raw.Trim();
            if (line.Length == 0 || line.StartsWith("#")) continue;
            int idx = line.IndexOf('=');
            if (idx <= 0) continue;
            string key = line.Substring(0, idx).Trim();
            string val = line.Substring(idx + 1).Trim();
            cfg[key] = val;
        }
        return cfg;
    }

    private static string ResolvePath(string baseDir, string candidate)
    {
        if (string.IsNullOrWhiteSpace(candidate)) return "";
        return Path.IsPathRooted(candidate) ? Path.GetFullPath(candidate) : Path.GetFullPath(Path.Combine(baseDir, candidate));
    }

    [STAThread]
    private static int Main(string[] args)
    {
        string exePath = Assembly.GetExecutingAssembly().Location;
        string baseDir = Path.GetDirectoryName(exePath) ?? Environment.CurrentDirectory;
        var cfg = ReadConfig(Path.Combine(baseDir, "LumeGlide.launcher.cfg"));

        string aumid;
        if (!cfg.TryGetValue("aumid", out aumid) || string.IsNullOrWhiteSpace(aumid))
            aumid = "__DEFAULT_AUMID__";
        try { SetCurrentProcessExplicitAppUserModelID(aumid); } catch { }

        string runtimeDir = "";
        string cfgRuntime;
        if (cfg.TryGetValue("runtime_dir", out cfgRuntime) && !string.IsNullOrWhiteSpace(cfgRuntime))
            runtimeDir = ResolvePath(baseDir, cfgRuntime);
        if (string.IsNullOrWhiteSpace(runtimeDir) || !Directory.Exists(runtimeDir))
            runtimeDir = Path.Combine(baseDir, "runtime");

        string entryScript = "";
        string cfgEntry;
        if (cfg.TryGetValue("entry_script", out cfgEntry) && !string.IsNullOrWhiteSpace(cfgEntry))
            entryScript = ResolvePath(baseDir, cfgEntry);
        if (string.IsNullOrWhiteSpace(entryScript) || !File.Exists(entryScript))
            entryScript = Path.Combine(baseDir, "RyoLumeLauncher.pyw");

        string pyDll = Path.Combine(runtimeDir, "python312.dll");
        if (!File.Exists(pyDll) || !File.Exists(entryScript))
            return 2;

        Environment.SetEnvironmentVariable("PYTHONHOME", runtimeDir);
        Environment.SetEnvironmentVariable("PYTHONPATH", null);
        Environment.SetEnvironmentVariable("PYTHONUSERBASE", null);
        Environment.SetEnvironmentVariable("PYTHONNOUSERSITE", "1");
        Environment.SetEnvironmentVariable("PYTHONDONTWRITEBYTECODE", "1");
        Environment.SetEnvironmentVariable("PYTHONUTF8", "1");
        string curPath = Environment.GetEnvironmentVariable("PATH") ?? "";
        Environment.SetEnvironmentVariable("PATH", runtimeDir + ";" + curPath);

        SetDllDirectoryW(runtimeDir);
        IntPtr hMod = LoadLibraryW(pyDll);
        if (hMod == IntPtr.Zero) return 3;

        IntPtr pPyMain = GetProcAddress(hMod, "Py_Main");
        if (pPyMain == IntPtr.Zero) return 4;

        var pyMain = (PyMainDelegate)Marshal.GetDelegateForFunctionPointer(pPyMain, typeof(PyMainDelegate));
        var argv = new List<string> { exePath, "-B", "-s", "-P", entryScript };
        bool hasSelfCheck = false;
        if (args != null)
        {
            foreach (string a in args)
            {
                if (string.Equals(a, "--self-check", StringComparison.OrdinalIgnoreCase)) hasSelfCheck = true;
                argv.Add(a);
            }
        }
        string defaultArg;
        if (!hasSelfCheck && cfg.TryGetValue("default_arg", out defaultArg) && !string.IsNullOrWhiteSpace(defaultArg))
        {
            if (!argv.Contains(defaultArg)) argv.Add(defaultArg);
        }

        IntPtr[] ptrs = new IntPtr[argv.Count + 1];
        try
        {
            for (int i = 0; i < argv.Count; i++)
                ptrs[i] = Marshal.StringToHGlobalUni(argv[i]);
            return pyMain(argv.Count, ptrs);
        }
        finally
        {
            for (int i = 0; i < ptrs.Length; i++)
            {
                if (ptrs[i] != IntPtr.Zero) Marshal.FreeHGlobal(ptrs[i]);
            }
        }
    }
}
"""


def find_csc() -> Path:
    win_dir = Path(os.environ.get("SystemRoot", r"C:\Windows"))
    candidate = win_dir / "Microsoft.NET" / "Framework64" / "v4.0.30319" / "csc.exe"
    if candidate.is_file():
        return candidate
    raise FileNotFoundError(f"64-bit .NET Framework csc.exe not found at {candidate}")


def assembly_version_for(app_version: str = APP_VERSION) -> str:
    msi = installer_version(app_version)
    parts = [p for p in re.findall(r"\d+", msi)]
    while len(parts) < 4:
        parts.append("0")
    return ".".join(parts[:4])


def default_aumid_for(app_version: str = APP_VERSION) -> str:
    return "LumeGlide.Desktop.Beta" if "beta" in app_version.casefold() else "LumeGlide.Desktop"


def render_launcher_source(app_version: str = APP_VERSION) -> str:
    return (
        LAUNCHER_CS_TEMPLATE
        .replace("__ASSEMBLY_VERSION__", assembly_version_for(app_version))
        .replace("__APP_VERSION__", app_version)
        .replace("__DEFAULT_AUMID__", default_aumid_for(app_version))
    )


def write_launcher_config(
    cfg_path: Path,
    *,
    entry_script: str,
    runtime_dir: str | None = None,
    default_arg: str | None = None,
    aumid: str | None = None,
) -> Path:
    lines = [f"entry_script={entry_script}"]
    if runtime_dir:
        lines.append(f"runtime_dir={runtime_dir}")
    if default_arg:
        lines.append(f"default_arg={default_arg}")
    if aumid:
        lines.append(f"aumid={aumid}")
    cfg_path.write_text("\r\n".join(lines) + "\r\n", encoding="utf-8")
    return cfg_path


def build_launcher_exe(
    output_exe: Path,
    *,
    icon_path: Path = DEFAULT_ICON,
    app_version: str = APP_VERSION,
) -> Path:
    output_exe = Path(output_exe).resolve()
    icon_path = Path(icon_path).resolve()
    if not icon_path.is_file():
        raise FileNotFoundError(f"Icon file not found: {icon_path}")
    csc = find_csc()
    output_exe.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="lumeglide-launcher-") as tmp:
        src = Path(tmp) / "LumeGlideLauncher.cs"
        src.write_text(render_launcher_source(app_version), encoding="utf-8")
        manifest = Path(tmp) / "LumeGlide.exe.manifest"
        manifest.write_text(LAUNCHER_MANIFEST, encoding="utf-8")
        cmd = [
            str(csc),
            "/nologo",
            "/platform:x64",
            "/target:winexe",
            "/optimize+",
            f"/win32icon:{icon_path}",
            f"/win32manifest:{manifest}",
            f"/out:{output_exe}",
            str(src),
        ]
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
        if proc.returncode != 0 or not output_exe.is_file():
            raise RuntimeError(f"csc.exe failed ({proc.returncode}): {proc.stdout}\n{proc.stderr}")
    return output_exe
