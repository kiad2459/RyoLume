"""Native Windows transparency/material controller. No capture or pixel access."""
from __future__ import annotations
import ctypes, math, sys
from ctypes import wintypes

def backdrop_mode(background_mode, material, blur, acrylic=None):
    """Windows acrylic provides one system blur style, not a continuous blur kernel."""
    if background_mode not in ("default","global","split"):raise ValueError("Invalid source")
    if any(type(x) not in (int,float) or not math.isfinite(x) or not 0<=x<=100 for x in (material,blur)):
        raise ValueError("Invalid glass values")
    if acrylic is not None and type(acrylic) is not bool:raise ValueError("Invalid acrylic choice")
    if background_mode!="default" or material>=100:return "opaque"
    if acrylic is not None:return "acrylic" if acrylic else "clear"
    if material==0 and blur==0:return "clear"
    if blur>=75 or material>=35 and blur>=35:return "acrylic"
    return "clear"

class _Margins(ctypes.Structure):
    _fields_=[("left",ctypes.c_int),("right",ctypes.c_int),("top",ctypes.c_int),("bottom",ctypes.c_int)]

def set_native_backdrop(hwnd:int, enabled:bool)->bool:
    if sys.platform!="win32" or not hwnd:return False
    dwm=ctypes.windll.dwmapi
    dwm.DwmSetWindowAttribute.argtypes=[wintypes.HWND,wintypes.DWORD,ctypes.c_void_p,wintypes.DWORD]
    dwm.DwmExtendFrameIntoClientArea.argtypes=[wintypes.HWND,ctypes.POINTER(_Margins)]
    host=ctypes.c_int(1 if enabled else 0);style=ctypes.c_int(3 if enabled else 1)
    margin=_Margins(*([-1]*4 if enabled else [0]*4))
    if enabled:
        result=[dwm.DwmSetWindowAttribute(hwnd,17,ctypes.byref(host),4),dwm.DwmSetWindowAttribute(hwnd,38,ctypes.byref(style),4),dwm.DwmExtendFrameIntoClientArea(hwnd,ctypes.byref(margin))]
        if not all(x==0 for x in result):
            set_native_backdrop(hwnd,False)
            return False
    else:
        result=[dwm.DwmSetWindowAttribute(hwnd,38,ctypes.byref(style),4),dwm.DwmSetWindowAttribute(hwnd,17,ctypes.byref(host),4),dwm.DwmExtendFrameIntoClientArea(hwnd,ctypes.byref(margin))]
    return all(x==0 for x in result)
