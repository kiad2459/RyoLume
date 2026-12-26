"""Private, bounded background imports. No model/network operations."""
from __future__ import annotations
import base64, hashlib, io, re, os, tempfile
from pathlib import Path
from PIL import Image, ImageOps
SLOTS=("global","sidebar","main","startup")
MAX_BYTES=16*1024*1024
ID=re.compile(r"[0-9a-f]{64}")
def signature_presets(raw, selected=""):
    """Bounded private index; the empty ID is the built-in signature."""
    rows=[];seen=set()
    for item in raw[:128] if isinstance(raw,list) else []:
        if not isinstance(item,dict):continue
        ident=item.get("id");name=item.get("name")
        if not isinstance(ident,str) or not ID.fullmatch(ident) or ident in seen:continue
        name="".join(c for c in name if c.isprintable()).strip()[:60] if isinstance(name,str) else ""
        rows.append({"id":ident,"name":name or "Imported signature",**({"builtin":True} if item.get("builtin") is True else {})});seen.add(ident)
    if isinstance(selected,str) and selected and ID.fullmatch(selected) and selected not in seen:
        rows=rows[:127]+[{"id":selected,"name":"Imported signature"}]
    return rows

def normalize_preferences(raw):
    raw=raw if isinstance(raw,dict) else {}
    mode=raw.get("background_mode","default")
    if mode not in ("default","global","split"): mode="default"
    ids=raw.get("backgrounds",{})
    if not isinstance(ids,dict):ids={}
    ids={k:v for k,v in ids.items() if k in SLOTS and isinstance(v,str) and ID.fullmatch(v)}
    def percent(key,default):
        try:return max(0,min(100,int(raw.get(key,default))))
        except (TypeError,ValueError,OverflowError):return default
    fit=raw.get("background_fit","cover")
    if fit not in ("cover","contain","center"):fit="cover"
    nickname=raw.get("nickname","")
    nickname="".join(c for c in nickname if c.isprintable())[:40].strip() if isinstance(nickname,str) else ""
    material=percent("material",100)
    blur=percent("glass_blur",50)
    acrylic=raw.get("native_acrylic")
    if type(acrylic) is not bool:
        acrylic=bool(material<100 and (blur>=75 or material>=35 and blur>=35))
    signature=raw.get("signature_id","")
    if not isinstance(signature,str) or not ID.fullmatch(signature):signature=""
    return dict(signature_id=signature,signature_presets=signature_presets(raw.get("signature_presets"),signature),signature_startup=raw.get("signature_startup",True) is True,signature_sidebar=raw.get("signature_sidebar",True) is True,signature_animate=raw.get("signature_animate",True) is True,
                signature_flow=raw.get("signature_flow",raw.get("signature_animate",True)) is True,
                background_mode=mode,backgrounds=ids,material=material,native_acrylic=acrylic,glass_scope=raw.get("glass_scope") if raw.get("glass_scope") in ("layered","uniform") else "layered",optical_profile=raw.get("optical_profile") if raw.get("optical_profile") in ("auto","performance","quality") else "auto",optical_target=raw.get("optical_target") if type(raw.get("optical_target")) is int and raw["optical_target"] in (0,30,60,120) else 0,
                font_contrast=percent("font_contrast",72),background_shade=percent("background_shade",25),glass_blur=percent("glass_blur",50),glass_refraction=percent("glass_refraction",70),background_rendering=raw.get("background_rendering") is True,background_fit=fit,
                background_x=percent("background_x",50),background_y=percent("background_y",50),nickname=nickname)
def _directory(data_dir):
    root=Path(data_dir).resolve();d=root/"appearance-images"
    if d.is_symlink() or (d.exists() and d.resolve().parent!=root):raise ValueError("Invalid appearance directory")
    d.mkdir(parents=True,exist_ok=True);return d
def _path(data_dir,ident):
    if not isinstance(ident,str) or not ID.fullmatch(ident):raise ValueError("Unknown image")
    d=_directory(data_dir);p=d/(ident+".jpg")
    if p.is_symlink() or p.resolve().parent!=d.resolve():raise ValueError("Invalid image path")
    return p
def palette(pixels):
    thumb=pixels.copy();thumb.thumbnail((96,96))
    q=thumb.quantize(colors=8);choices=q.getcolors() or [];pal=q.getpalette()
    colors=[]
    for _,i in sorted(choices,reverse=True):
        r,g,b=pal[i*3:i*3+3]
        # Keep neutrals usable as accents too, but add chromatic alternatives.
        if max(r,g,b)-min(r,g,b)<14:continue
        h=f"#{r:02X}{g:02X}{b:02X}"
        if h not in colors:colors.append(h)
    return (colors+["#6B5BA8","#147D7F","#A85D24"])[:5]
def import_image(data_dir,encoded):
    if not isinstance(encoded,str) or len(encoded)>((MAX_BYTES+2)//3)*4:raise ValueError("Image exceeds 16 MiB")
    b=base64.b64decode(encoded,validate=True)
    if not b or len(b)>MAX_BYTES:raise ValueError("Invalid image")
    with Image.open(io.BytesIO(b),formats=["PNG","JPEG","WEBP"]) as im:
        if im.width*im.height>24_000_000 or getattr(im,"n_frames",1)!=1:raise ValueError("Choose a static image up to 24 megapixels")
        im.load()
        pixels=ImageOps.exif_transpose(im).convert("RGB")
        pixels.thumbnail((1920,1920),Image.Resampling.LANCZOS)
        pixels.info.clear()
        o=io.BytesIO();pixels.save(o,"JPEG",quality=87,optimize=True)
        raw=o.getvalue();colors=palette(pixels)
    ident=hashlib.sha256(raw).hexdigest();p=_path(data_dir,ident)
    if not p.exists():
        fd,temp=tempfile.mkstemp(suffix=".tmp",dir=p.parent)
        try:
            with os.fdopen(fd,"wb") as f:f.write(raw)
            os.replace(temp,p)
        finally:
            if os.path.exists(temp):os.unlink(temp)
    return {"id":ident,"uri":"data:image/jpeg;base64,"+base64.b64encode(raw).decode(),"palette":colors}
def read_image(data_dir,ident):
    try:
        p=_path(data_dir,ident)
        if not p.is_file() or p.stat().st_size>MAX_BYTES:return ""
        raw=p.read_bytes()
        if hashlib.sha256(raw).hexdigest()!=ident:return ""
        return "data:image/jpeg;base64,"+base64.b64encode(raw).decode()
    except (OSError,ValueError):return ""
def cleanup(data_dir,ids):
    d=_directory(data_dir);keep=set(ids)
    for p in d.glob("*.jpg"):
        if ID.fullmatch(p.stem) and p.stem not in keep and not p.is_symlink() and p.resolve().parent==d.resolve():p.unlink(missing_ok=True)

def startup_ink_color(uri,accent,dark,material,shade):
    # Local image sampling only; choose a legible brand-colored ink.
    try:
        raw=base64.b64decode(uri.split(",",1)[1],validate=True)
        with Image.open(io.BytesIO(raw),formats=["JPEG"]) as im:
            im.thumbnail((16,16));pixels=list(im.convert("RGB").getdata())
        avg=[sum(p[i] for p in pixels)/len(pixels)*(1-shade/100) for i in range(3)]
        surface=(32,31,43) if dark else (250,248,245)
        bg=[avg[i]*(1-material)+surface[i]*material for i in range(3)]
        rgb=[int(accent[i:i+2],16) for i in (1,3,5)]
        def lum(c):
            values=[v/255 for v in c];linear=[v/12.92 if v<=.04045 else ((v+.055)/1.055)**2.4 for v in values]
            return sum(v*w for v,w in zip(linear,(.2126,.7152,.0722)))
        def contrast(a,b):
            x,y=lum(a),lum(b);return (max(x,y)+.05)/(min(x,y)+.05)
        direction=255 if contrast([255]*3,bg)>=contrast([0]*3,bg) else 0
        for i in range(21):
            candidate=[round(v+(direction-v)*i/20) for v in rgb]
            if contrast(candidate,bg)>=4.5:return "#"+"".join(f"{v:02X}" for v in candidate)
    except Exception:pass
    return "#6B5BA8" if not dark else "#FFFFFF"
