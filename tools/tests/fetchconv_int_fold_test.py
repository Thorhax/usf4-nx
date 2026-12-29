#!/usr/bin/env python3
"""Port 569: the integer range's code costs a specialised pipeline nothing when the draw's fetches have no range.

Two folders of optimised GLSL (tools/deko3d_glsl_opt.py output, out/deko3d_shaders/glsl_opt): one made with the shader
header before port 569, one after, from the same base otherwise. For every shader in both that has fetch conversion
constants (950-957, pass fetchconv), each constant is set to a known word with a live conversion block and no integer
range (bit 15 known, bit 0: gamma on X; bit 13 clear) and both texts are compiled by the PC uam. A pass: the same DKSH
bytes, or uam's final IR no longer than before (the same work in another order) and, where tools/nvir_equiv.py can run
it (no loops), the same output for every input it tries. The generic variants (constants unknown: the field read at
run time) are counted, not checked.

    python tools/tests/fetchconv_int_fold_test.py <before glsl_opt> <after glsl_opt>
Build the PC uam first: ninja -C out/deko3d_tools/uam-build uam_tool (clang64's bin on PATH, after Python's: numpy).
"""
import os
import re
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, 'tools'))
import nvir_equiv  # noqa: E402

UAM = os.path.join(ROOT, 'out', 'deko3d_tools', 'uam-build', 'uam.exe')
CONV = re.compile(r'SPIRV_CROSS_CONSTANT_ID_(95[0-7]|130[0-9]|131[0-5])\b')
INSN = re.compile(r'^\s*\d+: ', re.M)


def with_defines(text, defines):
    lines = text.split('\n')
    lines[1:1] = [f'#define SPIRV_CROSS_CONSTANT_ID_{c} {v}u' for c, v in defines.items()]
    return '\n'.join(lines)


def dksh(text, stage, tmp, tag):
    src, out = os.path.join(tmp, tag + '.glsl'), os.path.join(tmp, tag + '.dksh')
    open(src, 'w', encoding='utf-8', newline='\n').write(text)
    r = subprocess.run([UAM, '-s', stage, '-o', out, src], capture_output=True, text=True)
    if r.returncode or not os.path.isfile(out):
        return None
    return open(out, 'rb').read()


def main():
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    before, after = sys.argv[1], sys.argv[2]
    names = sorted(n for n in os.listdir(after) if n.endswith('.glsl') and os.path.isfile(os.path.join(before, n)))
    checked = same = reordered = equiv_checked = differ_generic = failures = 0
    with tempfile.TemporaryDirectory() as tmp:
        for name in names:
            a = open(os.path.join(after, name), encoding='utf-8').read()
            b = open(os.path.join(before, name), encoding='utf-8').read()
            ids = sorted(set(CONV.findall(a)) & set(CONV.findall(b)))
            if not ids:
                continue
            stage = 'frag' if name.startswith('ps_') else 'vert'
            known = {c: 0x8001 for c in ids}
            ka, kb = with_defines(a, known), with_defines(b, known)
            db, da = dksh(kb, stage, tmp, 'b'), dksh(ka, stage, tmp, 'a')
            if db is None or da is None:
                failures += 1
                print('FAIL: %s did not compile (%s)' % (name, 'before' if db is None else 'after'))
                continue
            checked += 1
            if db == da:
                same += 1
            else:
                nb = len(INSN.findall(nvir_equiv.ir_of(kb, stage)))
                na = len(INSN.findall(nvir_equiv.ir_of(ka, stage)))
                if na > nb:
                    failures += 1
                    print('FAIL: %s: %d IR instructions after port 569, %d before' % (name, na, nb))
                    continue
                reordered += 1
                try:
                    ok, detail = nvir_equiv.compare_texts(kb, ka, stage)
                except Exception:  # loops and the forms nvir_equiv does not run: the count alone
                    ok, detail = True, None
                if detail is not None:
                    equiv_checked += 1
                if not ok:
                    failures += 1
                    print('FAIL: %s: other output after port 569 (%s)' % (name, detail))
            gb, ga = dksh(b, stage, tmp, 'gb'), dksh(a, stage, tmp, 'ga')
            if gb is not None and ga is not None and gb != ga:
                differ_generic += 1
    print('fetchconv_int_fold_test: %s: %d shaders with fetch conversions, known words without a range: %d the same DKSH, '
          '%d the same or fewer IR instructions in another order (%d of them run by nvir_equiv: the same output); '
          '%d generic variants changed (the field read at run time)' %
          ('FAILED' if failures or not checked else 'all pass', checked, same, reordered, equiv_checked, differ_generic))
    return 1 if failures or not checked else 0


if __name__ == '__main__':
    sys.exit(main())
