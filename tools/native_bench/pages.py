#!/usr/bin/env python3
# every page any recording holds, once (the first copy found): out/bench/pages.bin, for replay.cpp's missing pages
import glob,struct,os
seen={}
for f in sorted(glob.glob('out/captures/sub_*/*.bin')):
    with open(f,'rb') as h:
        m,cs,n,_=struct.unpack('<4I',h.read(16)); h.seek(2*cs,1)
        for i in range(n):
            ix=struct.unpack('<2I',h.read(8))[0]
            if ix in seen: h.seek(8192,1)
            else: seen[ix]=h.read(4096); h.seek(4096,1)
with open('out/bench/pages.bin.tmp','wb') as o:
    o.write(struct.pack('<4I',0x31475054,len(seen),0,0))
    for ix in sorted(seen): o.write(struct.pack('<2I',ix,0)); o.write(seen[ix])
os.replace('out/bench/pages.bin.tmp','out/bench/pages.bin'); print(len(seen),'pages', [hex(i) for i in seen if 0x82060<=i<0x82070])
