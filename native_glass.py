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

def _apply(hwnd,mode,dark,dwm):
    """Return what DWM accepted. No color key, opacity trick or desktop capture."""
    if mode not in ("opaque","clear","acrylic","optical") or type(dark) is not bool:
        raise ValueError("Invalid backdrop")
    def put(attribute,value):
        return dwm.DwmSetWindowAttribute(hwnd,attribute,ctypes.byref(ctypes.c_int(value)),4)==0
    def extend(value):
        margin=_Margins(value,value,value,value)
        return dwm.DwmExtendFrameIntoClientArea(hwnd,ctypes.byref(margin))==0

    # DWMWA_USE_IMMERSIVE_DARK_MODE is a frame hint. Older builds might not
    # implement it or DWMWA_SYSTEMBACKDROP_TYPE, even when glass is available.
    put(20,int(dark))
    # Windows 11 DWMWA_BORDER_COLOR: preserve the rounded compositor geometry without a hard frame line.
    # Older Windows ignores the optional attribute. The OS shadow/radius is retained.
    put(34,-1 if mode=="opaque" else -2)
    if mode=="acrylic" and put(17,1) and put(38,3) and extend(-1):
        return {"mode":"acrylic"}
    put(38,1)
    put(17,0)
    if mode!="opaque" and extend(-1):
        if mode=="acrylic":return {"mode":"clear","fallback":True}
        return {"mode":mode}
    extend(0)
    put(34,-1)
    return {"mode":"opaque","fallback":True} if mode!="opaque" else {"mode":"opaque"}


def apply_native_material(hwnd,mode,dark=False):
    if sys.platform!="win32" or not hwnd:return {"mode":"opaque","fallback":True}
    try:
        # Own the ctypes function wrappers. windll.dwmapi caches _FuncPtr
        # objects globally; pywebview uses a distinct MARGINS class when
        # creating another window, so changing that shared argtypes breaks it.
        dwm=ctypes.WinDLL("dwmapi",use_last_error=True)
        dwm.DwmSetWindowAttribute.argtypes=[wintypes.HWND,wintypes.DWORD,ctypes.c_void_p,wintypes.DWORD]
        dwm.DwmExtendFrameIntoClientArea.argtypes=[wintypes.HWND,ctypes.POINTER(_Margins)]
        enabled=wintypes.BOOL()
        if dwm.DwmIsCompositionEnabled(ctypes.byref(enabled))!=0 or not enabled.value:
            return {"mode":"opaque","fallback":True}
        return _apply(hwnd,mode,dark,dwm)
    except (OSError,AttributeError):
        return {"mode":"opaque","fallback":True}


def set_native_backdrop(hwnd:int, enabled:bool)->bool:
    """Compatibility for helpers switching from acrylic to clear composition."""
    mode="acrylic" if enabled else "clear"
    return apply_native_material(hwnd,mode)["mode"]==mode
