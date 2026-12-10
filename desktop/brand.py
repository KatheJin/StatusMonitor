"""Draw the original two-track S mark at each Windows icon size, with no imaging dependency."""
import math
import struct
import zlib


def segment(x, y, a, b):
    dx, dy = b[0]-a[0], b[1]-a[1]
    t = max(0, min(1, ((x-a[0])*dx+(y-a[1])*dy)/(dx*dx+dy*dy)))
    return math.hypot(x-a[0]-t*dx, y-a[1]-t*dy)


def color(x, y):
    if math.hypot(max(0, abs(x-32)-18), max(0, abs(y-32)-18)) > 12:
        return (0,0,0,0)
    for points, ink in [([(16,34),(24,21),(45,21)], (158,250,209)),
                        ([(20,43),(40,43),(49,29)], (247,255,251))]:
        if any(segment(x,y,a,b) < 3.9 for a,b in zip(points,points[1:])):
            return (*ink,255)
    return (14,78+int((64-y)/6),76+int(x/8),255)


def png(n):
    pixels = bytearray()
    for y in range(n):
        pixels.append(0)
        for x in range(n):
            samples = [color(64*(x+dx)/n,64*(y+dy)/n) for dx in (.25,.75) for dy in (.25,.75)]
            solid = [p for p in samples if p[3]]
            pixels.extend([round(sum(p[k] for p in solid)/len(solid)) if solid else 0 for k in range(3)])
            pixels.append(round(255*len(solid)/4))
    def chunk(tag, data):
        return struct.pack(">I",len(data))+tag+data+struct.pack(">I",zlib.crc32(tag+data))
    return (bytes.fromhex("89504e470d0a1a0a")+chunk(b"IHDR",struct.pack(">IIBBBBB",n,n,8,6,0,0,0))
            +chunk(b"IDAT",zlib.compress(bytes(pixels),9))+chunk(b"IEND",b""))


def write(app, ui):
    sizes = (16,24,32,48,64,128,256)
    images = [png(n) for n in sizes]
    (ui/"mark.png").write_bytes(images[5])
    offset = 6 + 16*len(images)
    entries = bytearray(struct.pack("<HHH",0,1,len(images)))
    for n, data in zip(sizes, images):
        entries.extend(struct.pack("<BBBBHHII",n%256,n%256,0,0,1,32,len(data),offset))
        offset += len(data)
    (app/"StatusMonitor.ico").write_bytes(entries+b"".join(images))
