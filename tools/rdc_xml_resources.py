#!/usr/bin/env python3
"""Port 944 (mua2-nx d16a208d, github.com/FurryLilManChild/MUA2-nx, GPL-3.0; 2026-12-08): reads a RenderDoc capture exported by `renderdoccmd convert -c zip.xml` (qrenderdoc's
--python mode never starts its script on this PC) and lists every texture the capture created with its name, size,
format and what its initial contents (the resource as it stood when the captured frame began) hold: the share of
non-zero bytes and the mean of each byte lane. A render target's initial contents are the previous frame's picture,
so an all-zero scene target says the scene pass draws nothing; a full one says the loss is later.

  python tools/rdc_xml_resources.py <folder with cap.zip.xml and cap.zip> [--min-size 64] [--dump <id> <out.bin>]
"""
import re
import sys
import zipfile
import os

folder = sys.argv[1]
xml = open(os.path.join(folder, 'cap.zip.xml'), encoding='utf-8').read()
zf = zipfile.ZipFile(os.path.join(folder, 'cap.zip'))
names = {}
for m in re.finditer(r'name="ID3D12Resource::SetName".*?<ResourceId[^>]*>(\d+)</ResourceId>\s*<string name="Name"[^>]*>([^<]*)<', xml, re.S):
    names[int(m.group(1))] = m.group(2)
res = {}
for m in re.finditer(r'<chunk [^>]*name="ID3D12Device[0-9]*::Create(?:Placed|Committed)Resource[0-9]*".*?</chunk>', xml, re.S):
    c = m.group(0)
    dim = re.search(r'name="Dimension"[^>]*string="([^"]+)"', c)
    w = re.search(r'<uint name="Width"[^>]*>(\d+)<', c)
    h = re.search(r'<uint name="Height"[^>]*>(\d+)<', c)
    f = re.search(r'name="Format"[^>]*string="([^"]+)"', c)
    rid = re.findall(r'<ResourceId name="(?:pResource|ppvResource)"[^>]*>(\d+)<', c)
    if not rid:
        continue
    res[int(rid[-1])] = (dim.group(1) if dim else '?', int(w.group(1)) if w else 0, int(h.group(1)) if h else 0,
                         f.group(1) if f else '?')
init = {}
for m in re.finditer(r'<chunk [^>]*name="Internal::Initial Contents".*?</chunk>', xml, re.S):
    c = m.group(0)
    rid = int(re.search(r'<ResourceId name="id"[^>]*>(\d+)<', c).group(1))
    b = re.search(r'<buffer name="ResourceContents"[^>]*>(\d+)<', c)
    if b:
        init[rid] = int(b.group(1))
if '--dump' in sys.argv:
    i = sys.argv.index('--dump')
    rid, out = int(sys.argv[i + 1]), sys.argv[i + 2]
    open(out, 'wb').write(zf.read('%06d' % init[rid]))
    print('wrote', out)
    sys.exit(0)
min_size = int(sys.argv[sys.argv.index('--min-size') + 1]) if '--min-size' in sys.argv else 64
for rid, (dim, w, h, f) in sorted(res.items(), key=lambda kv: -kv[1][1] * max(kv[1][2], 1)):
    if 'TEXTURE' not in dim or w < min_size:
        continue
    line = '%6d %-28s %5dx%-5d %-34s' % (rid, names.get(rid, '')[:28], w, h, f)
    if rid in init:
        data = zf.read('%06d' % init[rid])
        nz = sum(1 for x in data if x) / max(len(data), 1)
        lanes = [sum(data[k::4]) / max(len(data) // 4, 1) for k in range(4)]
        line += ' init %8d B nonzero %5.1f%% lanes %s' % (len(data), 100 * nz, ' '.join('%.0f' % v for v in lanes))
    else:
        line += ' (no initial contents)'
    print(line)
