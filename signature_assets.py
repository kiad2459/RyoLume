"""Private, safe vector personal signatures. No network or arbitrary SVG rendering."""
from __future__ import annotations
import base64,hashlib,json,math,os,re,tempfile
from pathlib import Path
from defusedxml import ElementTree
ID=re.compile(r"[a-f0-9]{64}\Z")
D=re.compile(r"[MLHVCSQTAZmlhvcsqtaz0-9eE+.,\- \t\r\n]+\Z")
NUMBER=re.compile(r"[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?")
def validate_signature(data):
    if not isinstance(data,dict) or set(data)!={"viewbox","stroke","paths"}:raise ValueError("Invalid signature")
    box=data["viewbox"];stroke=data["stroke"];paths=data["paths"]
    if not isinstance(box,list) or len(box)!=4 or any(type(x) not in (int,float) or not math.isfinite(x) or abs(x)>10000 for x in box) or not 1<=box[2]<=5000 or not 1<=box[3]<=5000:raise ValueError("Invalid viewBox")
    if type(stroke) not in (int,float) or not math.isfinite(stroke) or not .1<=stroke<=100:raise ValueError("Invalid stroke")
    if not isinstance(paths,list) or not 1<=len(paths)<=128 or sum(len(x) if isinstance(x,str) else 100000 for x in paths)>16000:raise ValueError("Invalid path count")
    for path in paths:
        if not isinstance(path,str) or not D.fullmatch(path) or path.lstrip()[:1] not in "Mm":raise ValueError("Invalid path")
        if any(not math.isfinite(float(n)) or abs(float(n))>100000 for n in NUMBER.findall(path)):raise ValueError("Invalid path coordinate")
    return {"viewbox":[float(x) for x in box],"stroke":float(stroke),"paths":paths}
def parse_signature(svg_bytes):
    if not isinstance(svg_bytes,bytes) or len(svg_bytes)>128*1024:raise ValueError("Signature SVG exceeds 128 KiB")
    root=ElementTree.fromstring(svg_bytes)
    local=lambda tag:tag.rsplit("}",1)[-1]
    if local(root.tag)!="svg":raise ValueError("Choose an SVG containing stroke paths")
    allowed={"svg":{"viewBox","width","height","fill","stroke","stroke-width","stroke-linecap","stroke-linejoin","version","role","aria-label"},"g":{"fill","stroke","stroke-width","stroke-linecap","stroke-linejoin"},"path":{"d","fill","stroke","stroke-width","stroke-linecap","stroke-linejoin"}}
    paths=[];stroke=float(root.attrib.get("stroke-width",5))
    for el in root.iter():
        k=local(el.tag)
        if k not in allowed or any(a not in allowed[k] for a in el.attrib):raise ValueError("Only simple SVG paths are allowed; no images, styles, transforms, scripts or links.")
        if "stroke-width" in el.attrib:stroke=float(el.attrib["stroke-width"])
        if k=="path":paths.append(el.attrib.get("d",""))
    box=[float(x) for x in re.split(r"[ ,]+",root.attrib.get("viewBox","").strip())]
    return validate_signature({"viewbox":box,"stroke":stroke,"paths":paths})
def _dir(data_dir):
    root=Path(data_dir).resolve();d=root/"appearance-signatures"
    if d.is_symlink() or (d.exists() and d.resolve().parent!=root):raise ValueError("Invalid signature directory")
    d.mkdir(parents=True,exist_ok=True);return d
def store_signature(data_dir,data):
    data=validate_signature(data);raw=json.dumps(data,ensure_ascii=True,separators=(",",":")).encode("utf8")
    ident=hashlib.sha256(raw).hexdigest();root=_dir(data_dir);path=root/(ident+".json")
    if path.is_symlink() or path.resolve().parent!=root.resolve():raise ValueError("Invalid signature path")
    if read_signature(data_dir,ident) is None:
        fd,tmp=tempfile.mkstemp(prefix="signature-",dir=root)
        try:
            with os.fdopen(fd,"wb") as f:f.write(raw)
            os.replace(tmp,path)
        finally:
            if os.path.exists(tmp):os.unlink(tmp)
    return {"id":ident,"signature":data}
def import_signature(data_dir,b64):
    if not isinstance(b64,str) or len(b64)>180000:raise ValueError("Signature SVG exceeds 128 KiB")
    return store_signature(data_dir,parse_signature(base64.b64decode(b64,validate=True)))
def validate_theme(data):
    if not isinstance(data,dict) or data.get("format")!="ryolume-theme-v1" or set(data)!={"format","name","accent_color","signature"}:raise ValueError("Invalid RyoLume theme")
    name=data["name"];accent=data["accent_color"]
    if not isinstance(name,str) or not 1<=len(name)<=40 or not all(x.isprintable() for x in name):raise ValueError("Invalid theme name")
    if not isinstance(accent,str) or not re.fullmatch(r"#[0-9A-Fa-f]{6}",accent):raise ValueError("Invalid accent")
    return {"format":"ryolume-theme-v1","name":name,"accent_color":accent.upper(),"signature":validate_signature(data["signature"])}
def import_theme(data_dir,data):
    clean=validate_theme(data);signature=store_signature(data_dir,clean["signature"])
    return {"name":clean["name"],"accent_color":clean["accent_color"],**signature}
def bundled_theme(root):
    p=Path(root)/"custom-theme.json"
    try:
        if not p.is_file() or p.is_symlink() or p.stat().st_size>128*1024:return None
        return validate_theme(json.loads(p.read_text("utf-8-sig")))
    except (ValueError,OSError,TypeError):return None
def read_signature(data_dir,ident):
    if not isinstance(ident,str) or not ID.fullmatch(ident):return None
    try:
        root=_dir(data_dir);p=root/(ident+".json")
        if p.is_symlink() or p.resolve().parent!=root.resolve() or p.stat().st_size>131072:return None
        raw=p.read_bytes()
        if hashlib.sha256(raw).hexdigest()!=ident:return None
        return validate_signature(json.loads(raw))
    except (OSError,ValueError,TypeError):return None

def trace_raster_signature(raw):
    """Bounded local vectorization for high-contrast handwritten signatures.
    Raster cannot reveal the real pen sequence; paths approximate the ink skeleton."""
    from PIL import Image,ImageOps
    from io import BytesIO
    from statistics import median
    if len(raw)>4*1024*1024:raise ValueError("Signature image exceeds 4 MiB")
    with Image.open(BytesIO(raw)) as pic:
        if pic.format not in ("PNG","JPEG","WEBP") or pic.width*pic.height>24_000_000:raise ValueError("Choose a valid PNG, JPG or WebP signature")
        im=ImageOps.exif_transpose(pic).convert("RGBA");im.thumbnail((520,520))
    bgim=Image.new("RGBA",im.size,"white");bgim.alpha_composite(im);gray=bgim.convert("L")
    w,h=gray.size;pix=gray.load()
    border=[pix[x,y] for x,y in [(x,0) for x in range(w)]+[(x,h-1) for x in range(w)]+[(0,y) for y in range(h)]+[(w-1,y) for y in range(h)]]
    bg=median(border);dark=bg>=128;threshold=min(185,bg-42) if dark else max(120,bg+42)
    ink={(x,y) for y in range(h) for x in range(w) if (pix[x,y]<threshold if dark else pix[x,y]>threshold)}
    if not 20<=len(ink)<=w*h*.38:raise ValueError("Use a high-contrast signature on a plain background")
    offsets=((0,-1),(1,-1),(1,0),(1,1),(0,1),(-1,1),(-1,0),(-1,-1))
    todo=set(ink);keep=set()
    while todo:
        origin=todo.pop();comp=[origin];stack=[origin]
        while stack:
            x,y=stack.pop()
            for a,b in offsets:
                n=(x+a,y+b)
                if n in todo:todo.remove(n);stack.append(n);comp.append(n)
        if len(comp)>=3 and not any(x in (0,w-1) or y in (0,h-1) for x,y in comp):keep.update(comp)
    if len(keep)<20:raise ValueError("No clean signature found")
    area=len(keep);ske=set(keep)
    # Zhang-Suen thinning, constrained input and iteration count.
    for _ in range(80):
        changed=False
        for passno in (0,1):
            remove=[]
            for x,y in ske:
                n=[(x+a,y+b) in ske for a,b in offsets];count=sum(n)
                if not 2<=count<=6 or sum(not n[i] and n[(i+1)%8] for i in range(8))!=1:continue
                if passno==0 and (n[0] and n[2] and n[4] or n[2] and n[4] and n[6]):continue
                if passno==1 and (n[0] and n[2] and n[6] or n[0] and n[4] and n[6]):continue
                remove.append((x,y))
            if remove:ske.difference_update(remove);changed=True
        if not changed:break
    if not ske:raise ValueError("Cannot trace signature")
    def neighbors(p):
        x,y=p;out=[]
        for a,b in offsets:
            q=(x+a,y+b)
            if q not in ske:continue
            if a and b and ((x+a,y) in ske or (x,y+b) in ske):continue
            out.append(q)
        return out
    graph={p:neighbors(p) for p in ske};seen=set();segments=[]
    def edge(a,b):return tuple(sorted((a,b)))
    def walk(a,b):
        seq=[a,b];seen.add(edge(a,b))
        while len(graph[b])==2:
            c=next((n for n in graph[b] if n!=a),None)
            if c is None or edge(b,c) in seen:break
            seen.add(edge(b,c));seq.append(c);a,b=b,c
        return seq
    for p in sorted(graph):
        if len(graph[p])!=2:
            if not graph[p]:segments.append([p,(p[0]+.1,p[1]+.1)])
            for q in graph[p]:
                if edge(p,q) not in seen:segments.append(walk(p,q))
    for p in sorted(graph):
        for q in graph[p]:
            if edge(p,q) not in seen:segments.append(walk(p,q))
    def simplify(seq):
        if len(seq)<3:return seq
        a,b=seq[0],seq[-1];dx=b[0]-a[0];dy=b[1]-a[1];den=math.hypot(dx,dy)
        dist=[abs(dy*(x-a[0])-dx*(y-a[1]))/den if den else math.hypot(x-a[0],y-a[1]) for x,y in seq]
        i=max(range(1,len(seq)-1),key=dist.__getitem__)
        if dist[i]<=1.15:return [a,b]
        return simplify(seq[:i+1])[:-1]+simplify(seq[i:])
    paths=[]
    for seg in sorted(segments,key=lambda x:(min(p[0] for p in x),min(p[1] for p in x))):
        pts=simplify(seg);p0=pts[0];path=f"M{p0[0]:.1f},{p0[1]:.1f}"
        for a,b in zip(pts[1:-1],pts[2:]):path+=f" Q{a[0]:.1f},{a[1]:.1f} {(a[0]+b[0])/2:.1f},{(a[1]+b[1])/2:.1f}"
        path+=f" L{pts[-1][0]:.1f},{pts[-1][1]:.1f}";paths.append(path)
    if len(paths)>128:raise ValueError("Signature is too complex; crop closer or use a vector SVG")
    xs=[p[0] for p in keep];ys=[p[1] for p in keep];pad=8
    return validate_signature({"viewbox":[min(xs)-pad,min(ys)-pad,max(xs)-min(xs)+pad*2,max(ys)-min(ys)+pad*2],"stroke":max(1.5,min(28,area/max(1,len(ske)))),"paths":paths})
def import_raster_signature(data_dir,b64):
    if not isinstance(b64,str) or len(b64)>5_600_000:raise ValueError("Signature image exceeds 4 MiB")
    return store_signature(data_dir,trace_raster_signature(base64.b64decode(b64,validate=True)))
