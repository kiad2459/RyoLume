"""Tiny deterministic WebM fixture using locally generated solid-color VP8 keyframes.

Finite duration and indexed timestamps exercise real decoder seeking without
depending on GPU/MediaRecorder timers or network/media files.
"""
import io
import struct
from PIL import Image

def _vint(n):
    for width in range(1,9):
        if n < (1<<(7*width))-1:
            return ((1<<(7*width))|n).to_bytes(width,"big")
    raise ValueError("EBML length overflow")

def _el(ident,data):
    return bytes.fromhex(ident)+_vint(len(data))+data

def _uint(ident,n):
    return _el(ident,n.to_bytes(max(1,(n.bit_length()+7)//8),"big"))

def _text(ident,s):
    return _el(ident,s.encode("ascii"))

def _vp8(color):
    stream=io.BytesIO()
    Image.new("RGB",(160,100),color).save(stream,"WEBP",quality=90,method=2,lossless=False)
    raw=stream.getvalue();assert raw[:4]==b"RIFF" and raw[8:12]==b"WEBP"
    offset=12
    while offset+8<=len(raw):
        name=raw[offset:offset+4];n=int.from_bytes(raw[offset+4:offset+8],"little")
        chunk=raw[offset+8:offset+8+n]
        if name==b"VP8 ":return chunk
        offset+=8+n+(n%2)
    raise RuntimeError("Pillow did not produce a VP8 keyframe")

def fixture_webm():
    hdr=_el("1A45DFA3",_uint("4286",1)+_uint("42F7",1)+_uint("42F2",4)+_uint("42F3",8)+_text("4282","webm")+_uint("4287",4)+_uint("4285",2))
    info=_el("1549A966",_uint("2AD7B1",1000000)+_el("4489",struct.pack(">d",2000.0))+_text("4D80","RyoLume QA")+_text("5741","RyoLume QA"))
    video=_el("E0",_uint("B0",160)+_uint("BA",100))
    entry=_el("AE",_uint("D7",1)+_uint("73C5",1)+_uint("83",1)+_uint("9C",0)+_uint("23E383",500000000)+_text("86","V_VP8")+video)
    tracks=_el("1654AE6B",entry)
    data=info+tracks;points=[]
    for stamp,color in [(0,(230,32,45)),(500,(230,175,28)),(1000,(42,210,80)),(1500,(36,90,228))]:
        cluster=_el("1F43B675",_uint("E7",stamp)+_el("A3",bytes((129,0,0,128))+_vp8(color)))
        points.append(_el("BB",_uint("B3",stamp)+_el("B7",_uint("F7",1)+_uint("F1",len(data)))))
        data+=cluster
    data+=_el("1C53BB6B",b"".join(points))
    return hdr+_el("18538067",data)
