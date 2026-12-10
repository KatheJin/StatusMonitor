"""Draw the original two-track S mark at each Windows icon size, with no imaging dependency."""
import json
from pathlib import Path
import math
import struct
import zlib


def segment(x, y, a, b):
    dx, dy = b[0]-a[0], b[1]-a[1]
    t = max(0, min(1, ((x-a[0])*dx+(y-a[1])*dy)/(dx*dx+dy*dy)))
    return math.hypot(x-a[0]-t*dx, y-a[1]-t*dy)


PALETTE = json.loads(Path(__file__).with_name("theme.json").read_text(encoding="ascii"))
INDIGO = bytes.fromhex(PALETTE["accent"][1:])
TRACK = ((45,17),(27,17),(15,29),(20,34),(43,34),(48,39),(38,49),(18,49))


def color(x, y):
    if math.hypot(max(0,abs(x-32)-20),max(0,abs(y-32)-20)) > 10:
        return (0,0,0,0)
    ends = min(math.hypot(x-a,y-b) for a,b in (TRACK[0], TRACK[-1]))
    if ends < 5 or any(segment(x,y,a,b)<2.8 for a,b in zip(TRACK,TRACK[1:])):
        return (255,255,255,255)
    return (*INDIGO,255)


def rgba(n):
    pixels = bytearray()
    for y in range(n):
        for x in range(n):
            samples = [color(64*(x+dx)/n,64*(y+dy)/n) for dx in (.25,.75) for dy in (.25,.75)]
            solid = [p for p in samples if p[3]]
            pixels.extend([round(sum(p[k] for p in solid)/len(solid)) if solid else 0 for k in range(3)])
            pixels.append(round(255*len(solid)/4))
    return bytes(pixels)


def png(n, pixels=None):
    pixels = rgba(n) if pixels is None else pixels
    scanlines = b"".join(b"\0" + pixels[y*n*4:(y+1)*n*4] for y in range(n))
    def chunk(tag, data):
        return struct.pack(">I",len(data))+tag+data+struct.pack(">I",zlib.crc32(tag+data))
    return (bytes.fromhex("89504e470d0a1a0a")+chunk(b"IHDR",struct.pack(">IIBBBBB",n,n,8,6,0,0,0))
            +chunk(b"IDAT",zlib.compress(scanlines,9))+chunk(b"IEND",b""))


def dib(n, pixels):
    # System.Drawing.Icon on .NET Framework decodes the small frames as bitmaps.
    stride = ((n + 31) // 32) * 4
    colors = bytearray()
    mask = bytearray(n * stride)
    for row in range(n):
        y = n - 1 - row
        for x in range(n):
            i = (y*n + x) * 4
            red, green, blue, alpha = pixels[i:i+4]
            colors.extend((blue, green, red, alpha))
            if alpha == 0:
                mask[row*stride + x//8] |= 0x80 >> (x % 8)
    header = struct.pack("<IiiHHIIiiII", 40, n, n*2, 1, 32, 0, len(colors), 0, 0, 0, 0)
    return header + colors + mask


def write(app, ui):
    sizes = (16,24,32,48,64,128,256)
    images = []
    for n in sizes:
        pixels = rgba(n)
        if n == 128:
            (ui / "mark.png").write_bytes(png(n, pixels))
        images.append(png(n, pixels) if n == 256 else dib(n, pixels))
    offset = 6 + 16*len(images)
    entries = bytearray(struct.pack("<HHH",0,1,len(images)))
    for n, data in zip(sizes, images):
        entries.extend(struct.pack("<BBBBHHII",n%256,n%256,0,0,1,32,len(data),offset))
        offset += len(data)
    (app/"StatusMonitor.ico").write_bytes(entries+b"".join(images))
