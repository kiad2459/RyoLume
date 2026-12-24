"""Raster export of the original vector brand, sized for a transparent Windows ICO.
Run with Pillow; keep exact sizes rather than asking ICO to downsample one raster.
"""
from pathlib import Path
import io,re,struct,xml.etree.ElementTree as ET
from PIL import Image,ImageDraw
ROOT=Path(__file__).resolve().parents[2]
BRAND=ROOT/"assets/branding/ryolume"
SIZES=(16,20,24,32,40,48,64,96,128,192,256)
def points(d):
    tokens=re.findall(r"[MLQC]|[-+]?(?:\d*\.\d+|\d+)",d)
    result=[];pos=0;cur=None
    def nextpoint():
        nonlocal pos
        r=(float(tokens[pos]),float(tokens[pos+1]));pos+=2;return r
    while pos<len(tokens):
        cmd=tokens[pos];pos+=1
        if cmd in ("M","L"):
            pt=nextpoint()
            if cmd=="M" and result:raise ValueError("Multiple moves in one path")
            result.append(pt);cur=pt
        else:
            controls=[nextpoint() for _ in range(2 if cmd=="Q" else 3)]
            for j in range(1,41):
                t=j/40;u=1-t
                if cmd=="Q":weights=(u*u,2*u*t,t*t)
                elif cmd=="C":weights=(u**3,3*u*u*t,3*u*t*t,t**3)
                else:raise ValueError(cmd)
                result.append(tuple(sum(w*p[k] for w,p in zip(weights,[cur,*controls])) for k in (0,1)))
            cur=controls[-1]
    return result
def raster(svg,size):
    root=ET.parse(svg).getroot();x,y,w,h=map(float,root.get("viewBox").split())
    oversample=8;n=size*oversample;image=Image.new("RGBA",(n,n),(0,0,0,0));draw=ImageDraw.Draw(image)
    shrink=(size-2.0)/max(w,h)*oversample
    ox=(n-w*shrink)/2-x*shrink;oy=(n-h*shrink)/2-y*shrink
    for group in root:
        for node in group:
            tag=node.tag.rsplit("}",1)[-1];classes=node.get("class","").split()
            if any(c.startswith("orbit-flow") for c in classes):continue
            if size<96 and any(c in classes for c in ("orbit-sub","orbit-star-mini","orbit-spark")):continue
            if tag=="circle":
                a=float(node.get("cx"))*shrink+ox;b=float(node.get("cy"))*shrink+oy;r=float(node.get("r"))*shrink
                draw.ellipse((a-r,b-r,a+r,b+r),fill=node.get("fill"));continue
            if tag!="path":continue
            width=float(node.get("stroke-width") or group.get("stroke-width") or 1)
            if size<96 and "orbit-main" in classes:width=max(width,6.5)
            if size<96 and "orbit-star-main" in classes:width=max(width,4.5)
            width=max(1,round(width*shrink));color=node.get("stroke") or group.get("stroke")
            xy=[(a*shrink+ox,b*shrink+oy) for a,b in points(node.get("d"))]
            draw.line(xy,fill=color,width=width,joint="curve")
            r=width/2
            for a,b in [xy[0],xy[-1]]:draw.ellipse((a-r,b-r,a+r,b+r),fill=color)
    return image.resize((size,size),Image.Resampling.LANCZOS)
def main():
    source=(BRAND/"wordmark-startrack.svg").read_text("utf8").replace('stroke-width="5.5"','stroke-width="8.5"')
    source=re.sub(r'<path class="orbit-flow [^"]+"[^>]*/>\s*','',source)
    source=re.sub(r'<defs>.*?</defs>\s*','',source,flags=re.S)
    full=BRAND/"desktop-wordmark.svg";full.write_text(source,"utf8",newline="\n")
    rendered=[raster(full if sz>=48 else BRAND/"plume.svg",sz) for sz in SIZES]
    data=[]
    for img in rendered:
        b=io.BytesIO();img.save(b,"PNG");data.append(b.getvalue())
    offset=6+16*len(SIZES);headers=[]
    for sz,blob in zip(SIZES,data):
        headers.append(struct.pack("<BBBBHHII",sz%256,sz%256,0,0,1,32,len(blob),offset));offset+=len(blob)
    ico=BRAND/"desktop-wordmark.ico"
    ico.write_bytes(struct.pack("<HHH",0,1,len(SIZES))+b"".join(headers)+b"".join(data))
    with Image.open(ico) as im:
        assert im.ico.sizes()=={(s,s) for s in SIZES}
        for s in SIZES:
            frame=im.ico.getimage((s,s))
            assert frame.mode=="RGBA" and frame.getpixel((0,0))[3]==0 and frame.getbbox()
    print("Desktop ICO:",ico.stat().st_size,"bytes;",SIZES)
if __name__=="__main__":main()
