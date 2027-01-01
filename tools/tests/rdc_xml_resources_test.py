#!/usr/bin/env python3
"""Port 944 (mua2-nx d16a208d): tools/rdc_xml_resources.py (the textures of a RenderDoc capture converted with `renderdoccmd convert -c zip.xml`).

A synthetic capture folder (cap.zip.xml and cap.zip) with two named textures and one buffer, one texture with initial contents (half
non-zero) and one without: the listing names, sizes, formats and the contents' non-zero share; --min-size filters; --dump writes the bytes.

    python tools/tests/rdc_xml_resources_test.py
"""
import os, subprocess, sys, tempfile, zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
TOOL = os.path.join(ROOT, 'tools', 'rdc_xml_resources.py')
fails = 0


def check(cond, what):
    global fails
    if not cond:
        fails += 1
        print('FAIL:', what)


def create(rid, dim, w, h, fmt):
    return (f'<chunk id="{rid}" name="ID3D12Device::CreateCommittedResource">'
            f'<enum name="Dimension" string="{dim}">3</enum><uint name="Width" width="8">{w}</uint><uint name="Height" width="4">{h}</uint>'
            f'<enum name="Format" string="{fmt}">28</enum><ResourceId name="ppvResource">{rid}</ResourceId></chunk>')


def name(rid, text):
    return (f'<chunk id="n{rid}" name="ID3D12Resource::SetName"><ResourceId name="pResource">{rid}</ResourceId>'
            f'<string name="Name">{text}</string></chunk>')


xml = '<rdc>' + create(10, 'D3D12_RESOURCE_DIMENSION_TEXTURE2D', 256, 128, 'DXGI_FORMAT_R8G8B8A8_UNORM') + name(10, 'SceneColor') + \
    create(11, 'D3D12_RESOURCE_DIMENSION_TEXTURE2D', 512, 512, 'DXGI_FORMAT_R16G16B16A16_FLOAT') + \
    create(12, 'D3D12_RESOURCE_DIMENSION_BUFFER', 4096, 1, 'DXGI_FORMAT_UNKNOWN') + \
    create(13, 'D3D12_RESOURCE_DIMENSION_TEXTURE2D', 16, 16, 'DXGI_FORMAT_R8_UNORM') + \
    '<chunk id="i1" name="Internal::Initial Contents"><ResourceId name="id">10</ResourceId><buffer name="ResourceContents">7</buffer></chunk>' + '</rdc>'
d = tempfile.mkdtemp()
open(os.path.join(d, 'cap.zip.xml'), 'w').write(xml)
data = bytes([0, 0, 0, 0, 200, 100, 50, 25] * 8)
with zipfile.ZipFile(os.path.join(d, 'cap.zip'), 'w') as z:
    z.writestr('000007', data)
out = subprocess.run([sys.executable, '-I', TOOL, d], capture_output=True, text=True).stdout.splitlines()
check(len(out) == 2, 'two textures of at least 64 (the buffer and the 16x16 are left out): %r' % out)
check(out and out[0].split()[0] == '11' and '(no initial contents)' in out[0] and 'R16G16B16A16_FLOAT' in out[0], 'largest first, no initial contents: %r' % (out[:1],))
check(len(out) > 1 and out[1].split()[:2] == ['10', 'SceneColor'] and '256x128' in out[1] and 'nonzero  50.0%' in out[1], 'named, half non-zero: %r' % (out[1:],))
out = subprocess.run([sys.executable, '-I', TOOL, d, '--min-size', '300'], capture_output=True, text=True).stdout.splitlines()
check(len(out) == 1 and out[0].split()[0] == '11', '--min-size 300: %r' % out)
dump = os.path.join(d, 'x.bin')
subprocess.run([sys.executable, '-I', TOOL, d, '--dump', '10', dump], capture_output=True, text=True)
check(open(dump, 'rb').read() == data, '--dump writes the initial contents')
if fails:
    sys.exit(1)
print('rdc_xml_resources_test: OK')
