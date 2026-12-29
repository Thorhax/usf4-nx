"""Port 535 (uam patch 10, from wwe2k14-nx's 67cdf629): ConstantFolding's OP_SET case folded a zero test of a
SET_AND / SET_OR into the inner compare by inverting only that compare, keeping the AND / OR with the predicate:
!(a && p) became (!a && p). This compiles shaders that test such a combined compare against zero (`<= 0`: the
inverting tests) with the uam given and reads its final nv50 IR (UAM_IR_DEBUG=1): the combining SET must keep the
source's own compare ('le' for `c.x <= 0.5`, 'lt' for `c.x < 0.25`), not its inverse ('gt', 'ge').

    python tools/tests/uam_set_and_fold_test.py <uam.exe>               (exit 0: all pass)
    python tools/tests/uam_set_and_fold_test.py <uam.exe> --expect-bug  (exit 0: an unpatched uam shows the bug)

The PC tool: tools/deko3d_build_tools.sh (out/deko3d_tools/uam-build/uam.exe).
"""
import os
import re
import subprocess
import sys
import tempfile

HEAD = '''#version 460
layout(std140, binding = 0) uniform U { vec4 c; };
layout(location = 0) in vec4 pos;
layout(location = 0) out vec4 col;
void main() {
  %s
  col = fill ? vec4(1.0) : vec4(0.0, 0.25, 0.5, 0.75);
  gl_Position = pos;
}
'''

# (name, the statements defining 'fill', the combining op, the compare it must keep)
CASES = [
    ('and_le', 'float f = float(0.0 < c.x && c.x <= 0.5); bool fill = f <= 0.0;', 'and', 'le'),
    ('or_lt', 'float f = float(c.y > 0.75 || c.x < 0.25); bool fill = f <= 0.0;', 'or', 'lt'),
]
ANSI = re.compile(r'\x1b\[[0-9;]*m')
CONDS = ('lt', 'le', 'gt', 'ge', 'eq', 'ne', 'ltu', 'leu', 'gtu', 'geu', 'equ', 'neu')


def final_ir(uam, glsl):
    with tempfile.TemporaryDirectory() as d:
        src = os.path.join(d, 'case.glsl')
        with open(src, 'w', encoding='utf-8') as f:
            f.write(glsl)
        env = dict(os.environ, UAM_IR_DEBUG='1')
        r = subprocess.run([uam, '-s', 'vert', '-o', os.path.join(d, 'case.dksh'), src], env=env,
                           capture_output=True, text=True)
        if r.returncode != 0:
            raise SystemExit('uam failed: ' + r.stderr[-400:])
        text = ANSI.sub('', r.stdout + r.stderr)
    # The last listing is the final IR: lines "  N: op ...", restarting at 0 for each listing.
    listings, cur = [], []
    for line in text.splitlines():
        m = re.match(r'\s*(\d+): (.*)', line)
        if not m:
            continue
        if m.group(1) == '0' and cur:
            listings.append(cur)
            cur = []
        cur.append(m.group(2))
    if cur:
        listings.append(cur)
    if not listings:
        raise SystemExit('no IR printed (UAM_IR_DEBUG not supported by this uam?)')
    return listings[-1]


def main():
    if len(sys.argv) < 2:
        raise SystemExit(__doc__)
    uam, expect_bug = sys.argv[1], '--expect-bug' in sys.argv[2:]
    bugs = 0
    for name, body, op, keep in CASES:
        ir = final_ir(uam, HEAD % body)
        sets = [l for l in ir if l.startswith('set ' + op + ' ')]
        if not sets:
            # Nothing combined is left to check (Mesa may have lowered it otherwise): not the bug, said.
            print('%s: no "set %s" in the final IR: %s' % (name, op, ir[:4]))
            continue
        conds = [next((t for t in l.split() if t in CONDS), '?') for l in sets]
        ok = all(c.rstrip('u') == keep for c in conds)
        print('%s: set %s compares %s (%s)' % (name, op, ','.join(conds), 'kept' if ok else 'INVERTED: the bug'))
        bugs += 0 if ok else 1
    if expect_bug:
        print('expect-bug: %d of %d cases show the bug' % (bugs, len(CASES)))
        return 0 if bugs else 1
    print('uam_set_and_fold: ' + ('all pass' if not bugs else '%d failed' % bugs))
    return 1 if bugs else 0


if __name__ == '__main__':
    sys.exit(main())
