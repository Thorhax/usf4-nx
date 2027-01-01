#!/usr/bin/env python3
"""Port 1495: small_text of tools/deko3d_host_shader.py takes indentation, empty lines and remarks out of a host shader's GLSL and
nothing else: the tokens stay the same, line by line for the preprocessor, and so does every word plume looks for in the text.
With --uam UAM.EXE [HOST_SHADERS_FOLDER] the made headers' shaders (host_shaders/*.deko3d.h) are compiled both ways as well and the
DKSH bytes compared.
Run: python tools/tests/host_shader_text_test.py [--uam uam.exe folder]
"""
import glob, os, re, struct, subprocess, sys, tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, 'tools'))
import deko3d_host_shader as tool  # noqa: E402

fails = 0


def check(what, ok):
    global fails
    if not ok:
        fails += 1
        print('FAIL:', what)


def tokens(text):
    """The lines that hold a token, each as its tokens (remarks out)."""
    text = re.sub(r'/\*.*?\*/', lambda m: ' ' + '\n' * m.group().count('\n'), text, flags=re.S)
    lines = (re.sub(r'//.*', '', line).split() for line in text.split('\n'))
    return [line for line in lines if line]


SAMPLE = '''#version 460
// banjo-dk ubo=0x20 ssbo=0x0 tex=1
// a remark
//  of two lines

layout(location = 0) in vec2 uv;  // the place
/* a block
   of remarks */
void main()
{
    if (uv.x > 0.0)  // half
    {
        #define A(x) \\
            (x)
        discard;
    }
\t// indented remark
}
'''
small = tool.small_text(SAMPLE)
check('the sample keeps its tokens', tokens(small) == tokens(SAMPLE))
check('the sample gets smaller', len(small) < len(SAMPLE) - 60)
check('plume\'s line stays where it was', small.startswith('#version 460\n// banjo-dk ubo=0x20 ssbo=0x0 tex=1\n'))
check('no plain remark is left', 'remark\n' not in small and 'half' not in small and 'the place' not in small)
check('once is enough', tool.small_text(small) == small)
licence = '#version 460\n// Copyright (c) somebody\n// permission is granted\nvoid main() {}\n'
check('a licence stays', tool.small_text(licence) == licence)
named = SAMPLE.replace('a remark', 'reads gl_FragCoord')
check('a word plume looks for in a remark: the text stays', tool.small_text(named) == named)

for path in sorted(glob.glob(os.path.join(ROOT, 'app/src/renut_engine/gpu/shaders/host/*.deko3d.glsl'))):
    text = open(path, encoding='utf-8').read()
    check(os.path.basename(path), tokens(tool.small_text(text)) == tokens(text))

if len(sys.argv) > 2 and sys.argv[1] == '--uam':
    before = after = count = 0
    stages = {number: name for name, number in tool.STAGES.values()}
    with tempfile.TemporaryDirectory() as tmp:
        glsl, dksh = os.path.join(tmp, 'a.glsl'), os.path.join(tmp, 'a.dksh')
        for path in sorted(glob.glob(os.path.join(sys.argv[3], '*.deko3d.h'))):
            blob = tool.plain_blob(path)  # (port 1920: stored packed)
            _, stage, size, _ = struct.unpack('<IIII', blob[:16])
            text = blob[16:16 + size].decode('utf-8')
            out = []
            for form in (text, tool.small_text(text)):
                with open(glsl, 'w', encoding='utf-8', newline='\n') as f:
                    f.write(form)
                r = subprocess.run([sys.argv[2], '-s', stages[stage], '-o', dksh, glsl], capture_output=True, text=True)
                out.append((r.returncode, r.stdout + r.stderr, open(dksh, 'rb').read() if r.returncode == 0 else b''))
            check('%s compiles to the same bytes' % os.path.basename(path), out[0] == out[1] and out[0][0] == 0)
            count, before, after = count + 1, before + len(text), after + len(tool.small_text(text))
    print('%d shaders compiled both ways: %d bytes of text, %d now' % (count, before, after))
print('host_shader_text_test:', 'FAILED %d' % fails if fails else 'ok')
sys.exit(fails != 0)
