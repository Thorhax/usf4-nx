#!/usr/bin/env python3
"""Port 941 (mua2-nx d16a208d): tools/member_writeback_check.py, a static check of the member copies' write-backs (an opt-in tool).

On throw-away headers in the generated form: a context-form member that changes r3 and returns without writing it back, called by a function
that reloads r3 from the context after the call and reads it (flagged, exit 1, in the C++ liveness form), the same member that writes r3 back
(clean, exit 0), a member that calls itself and leaves a register out (flagged), and the guest form with a liveness file (the register is
needed after the call: flagged; not needed: clean).

    python tools/tests/member_writeback_check_test.py
"""
import json, os, subprocess, sys, tempfile, shutil

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
TOOL = os.path.join(ROOT, 'tools', 'member_writeback_check.py')
fails = 0


def check(cond, what):
    global fails
    if not cond:
        fails += 1
        print('FAIL:', what)


SIG = 'static void {}(PPCContext& __restrict ctx, uint8_t* base, [[maybe_unused]] S& s) {{'


def header(member_writes_back, self_call=False):
    m = ['\tPPCRegister l_r3 = ctx.r3;', '\tl_r3.u64 = 5;']
    if self_call:
        m += ['\tif (l_r3.u32) { f_sub_82000010(ctx, base, s); l_r3 = ctx.r3; }']
    if member_writes_back:
        m += ['\t{ ctx.r3 = l_r3; return; }']
    else:
        m += ['\treturn;']
    c = ['\tPPCRegister l_r3 = ctx.r3;', '\tf_sub_82000010(ctx, base, s); l_r3 = ctx.r3;', '\tctx.r4 = l_r3;', '\treturn;']
    return '\n'.join([SIG.format('f_sub_82000010')] + m + ['}', SIG.format('f_sub_82000020')] + c + ['}', ''])


def run(text, *extra):
    d = tempfile.mkdtemp()
    try:
        open(os.path.join(d, 'n_82000020.h'), 'w').write(text)
        r = subprocess.run([sys.executable, TOOL, d] + list(extra), capture_output=True, text=True)
        return r.returncode, r.stdout
    finally:
        shutil.rmtree(d, ignore_errors=True)


rc, out = run(header(False))
check(rc == 1 and 'f_sub_82000010' in out and '\tr3\t' in out, 'a member leaving r3 out, read after the call: flagged (rc %d)\n%s' % (rc, out))
rc, out = run(header(True))
check(rc == 0 and '0 sites flagged' in out, 'the member writing r3 back: clean (rc %d)\n%s' % (rc, out))
rc, out = run(header(False, self_call=True))
check(rc == 1, 'a member that calls itself and leaves a register out: flagged (rc %d)' % rc)

# the guest form: rows {function: [[kind, callee, ?, live-after mask]]}; r3 is bit 3
d = tempfile.mkdtemp()
try:
    open(os.path.join(d, 'n_82000020.h'), 'w').write(header(False))
    for after, want in ((1 << 3, 1), (1 << 4, 0)):
        lj = os.path.join(d, 'live.json')
        json.dump({'sites': {'82000020': [['c', '82000010', '0', hex(after)]]}}, open(lj, 'w'))
        r = subprocess.run([sys.executable, TOOL, '--guest', d, lj], capture_output=True, text=True)
        check(r.returncode == want, 'guest form, live mask %x: rc %d (wanted %d)\n%s' % (after, r.returncode, want, r.stdout))
finally:
    shutil.rmtree(d, ignore_errors=True)
if fails:
    sys.exit(1)
print('member_writeback_check_test: OK')
