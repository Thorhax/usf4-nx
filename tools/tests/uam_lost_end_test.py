#!/usr/bin/env python3
"""Port 1759 (2026-12-27): uam and a return after a loop in main(): the shader's last block was left out of the code (Mesa's
CFGIterator, nv50_ir_graph.cpp), its jumps went to the shader's start, and the GPU ran for ever.

    python tools/tests/uam_lost_end_test.py UAM_EXE [GLSL_FOLDER [COUNT]]

Each small shader must end (tools/deko3d_host_shader.py lost_end), and with the mend off (UAM_BANJO_FLAGS2 8192) those that had
the fault must have it, or the check sees nothing. GLSL_FOLDER (a port's out/deko3d_shaders/glsl_opt): its first COUNT shaders give the
same bytes with the mend on and off, or had the fault; and all of them end.
"""
import importlib.util
import os
import subprocess
import sys
import tempfile

TOOLS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
spec = importlib.util.spec_from_file_location('deko3d_host_shader', os.path.join(TOOLS, 'deko3d_host_shader.py'))
tool = importlib.util.module_from_spec(spec)
spec.loader.exec_module(tool)

HEAD = """#version 460
layout(location = 0) out vec4 o;
layout(std140, binding = 5) uniform U { vec4 k; };
void main() {
    int p = int(gl_FragCoord.x);
    o = k;
    %s
}
"""
LOOP = 'for (int i = p; i < int(-k.w); i++) o.y *= o.y + k.z;'
SHADERS = {  # name: (main's text, whether it had the fault)
    'a return after a loop': ('if (k.w < 0.0) { %s return; } o.x += 1.0;' % LOOP, True),
    'two of them': ('if (k.w < 0.0) { %s return; } if (k.z < 0.0) { %s return; } o.x += 1.0;' % (LOOP, LOOP), True),
    'a discard between them': ('if (k.w < 0.0) { %s if (o.y > k.x) discard; return; } o.x += 1.0;' % LOOP, True),
    'a return inside the loop': ('for (int i = p; i < int(-k.w); i++) { o.y *= o.y + k.z; if (o.y > 3.0) return; } o.x += 1.0;', False),
    'a loop and no return': ('if (k.w < 0.0) { %s } o.x += 1.0;' % LOOP, False),
    'a return and no loop': ('if (k.w < 0.0) { o.y = k.x; return; } o.x += 1.0;', False),
}


def compile_one(uam, src, stage, off, out):
    env = {k: v for k, v in os.environ.items() if not k.startswith('UAM_')}
    if off:
        env['UAM_BANJO_FLAGS2'] = '8192'
    if os.path.exists(out):
        os.remove(out)
    subprocess.run([uam, '-s', stage, '-o', out, src], env=env, capture_output=True)
    return open(out, 'rb').read() if os.path.exists(out) else None


def main():
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    uam, bad = os.path.abspath(sys.argv[1]), 0
    with tempfile.TemporaryDirectory() as tmp:
        out, src = os.path.join(tmp, 'o.dksh'), os.path.join(tmp, 's.glsl')
        for name, (text, had) in SHADERS.items():
            with open(src, 'w', encoding='utf-8') as f:
                f.write(HEAD % text)
            on, off = compile_one(uam, src, 'frag', False, out), compile_one(uam, src, 'frag', True, out)
            faults = [tool.lost_end(x) if x else 'does not compile' for x in (on, off)]
            ok = not faults[0] and bool(faults[1]) == had and (had or on == off)
            bad += not ok
            print('%s %s: %s; as Mesa: %s' % ('ok  ' if ok else 'FAIL', name, faults[0] or 'ends', faults[1] or 'ends'))
        if len(sys.argv) > 2:
            names = sorted(n for n in os.listdir(sys.argv[2]) if n.endswith('.glsl') and n[:3] in ('vs_', 'ps_'))
            names = names[:int(sys.argv[3])] if len(sys.argv) > 3 else names
            same = mended = 0
            for n in names:
                stage = 'frag' if n.startswith('ps_') else 'vert'
                on, off = [compile_one(uam, os.path.join(sys.argv[2], n), stage, x, out) for x in (False, True)]
                if on is None and off is None:
                    continue
                if on is None or off is None or tool.lost_end(on) or (on != off and not tool.lost_end(off)):
                    bad += 1
                    print('FAIL', n)
                elif on == off:
                    same += 1
                else:
                    mended += 1
            print('%d shaders the same, %d had the fault' % (same, mended))
    print('uam_lost_end_test: %s' % ('FAILED' if bad else 'OK'))
    return 1 if bad else 0


if __name__ == '__main__':
    sys.exit(main())
