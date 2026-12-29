"""Port 1266 (MPayne3-nx, 2026-12-26): vpkuwus(128) and the element loads in the register liveness (port 1039 has fres,
frsqrte and vrfip): each writes its destination and reads its operands only; with RENUT_LIVENESS_PACK_FORMS=0 as before. The builders
still write them so (sdk/src/codegen). tools/liveness_unknown_forms.py finds what the tables lack.

    python tools/tests/liveness_forms_more_test.py
"""
import os
import re
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, 'tools'))
import reg_liveness as rl  # noqa: E402

CASES = (('vpkuwus128', 'v7,v8,v9'), ('vpkuwus', 'v7,v8,v9'), ('lvehx', 'v4,r3,r5'), ('lvebx', 'v4,r3,r5'),
         ('lvewx', 'v4,0,r5'), ('lvewx128', 'v70,r3,r5'))


def main():
    failed = []
    on = rl.PACK_FORMS
    for mn, ops in CASES:
        w, u = rl.defuse_rfv(mn, ops)
        dest, _, rest = ops.partition(',')
        if not w & rl.regs(dest):
            failed.append(f'{mn}: does not write {dest}')
        if on and u != rl.regs(rest):
            failed.append(f'{mn}: reads more than {rest}')
        if not on and not u & rl.regs(dest):
            failed.append(f'{mn}: switched off, but not as before')
    w, u = rl.defuse_rfv('vrlimi128', 'v7,v8,4,3')
    if not u & rl.regs('v7'):
        failed.append('vrlimi128 reads its destination')
    if on:
        src = lambda *p: open(os.path.join(ROOT, 'sdk', 'src', 'codegen', *p), encoding='utf-8').read()
        table = src('instruction_dispatch.cpp')
        for form in ('LVEBX', 'LVEHX', 'LVEWX', 'LVEWX128'):
            if not re.search(r'PPC_INST_%s, build_lvx\}' % form, table):
                failed.append(f'{form} is no longer generated as lvx')
        import liveness_unknown_forms as luf
        if luf.unknown('vpkuwus', 'v3,v4,v5') or not luf.unknown('nosuchform', 'r3,r4') or not luf.unknown('vnosuch', 'v3,v4'):
            failed.append('liveness_unknown_forms')
        if luf.unknown('vnosuch', 'v3,v3') or luf.unknown('bctrl', '') or luf.unknown('twllei', 'r3,0'):
            failed.append('liveness_unknown_forms: a known one listed')
        env = dict(os.environ, RENUT_LIVENESS_PACK_FORMS='0')
        r = subprocess.run([sys.executable, os.path.abspath(__file__)], env=env, capture_output=True, text=True)
        if r.returncode:
            failed.append('switched off: ' + r.stdout.strip())
    for f in failed:
        print('FAIL:', f)
    print('liveness_forms_more_test:', 'FAILED' if failed else 'OK')
    return 1 if failed else 0


if __name__ == '__main__':
    sys.exit(main())
