"""Port 1288, the reset guard (app/src/cpu/reset_guard.h, tools/reset_guard.py, tools/card_spill.py): runs tools/tests/reset_guard/'s tests.

pass_test.py: the generator step on loops with different ways back, run beside the loops as they were. mutants.py: the guard itself with one
thread (random lists and writers against the plain loop) and with two, what it asks for of its own words (asks.cpp, port 1855), and broken copies of
it, each of which must fail. The groups' second
cards: made, the same a second time, taken out again."""
import os, subprocess, sys, tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
bad = 0
with tempfile.TemporaryDirectory() as tmp:
    env = dict(os.environ, RESET_GUARD_OUT=tmp + '/out')
    os.makedirs(tmp + '/out')
    jobs = [(t, subprocess.Popen([sys.executable, os.path.join(HERE, 'reset_guard', t)], env=dict(env, RESET_GUARD_OUT=tmp + '/' + t[:4]), stdout=subprocess.PIPE,
                                 stderr=subprocess.STDOUT, text=True)) for t in ('pass_test.py', 'mutants.py') if not os.makedirs(tmp + '/' + t[:4])]
    for name, job in jobs:
        out = job.communicate()[0].strip()
        print(out)
        print('%s  %s' % ('ok  ' if not job.returncode else 'FAIL', name))
        bad += job.returncode != 0
    os.makedirs(tmp + '/gen/hot')
    text = '''template <class S>
static inline void f_sub_82000000(PPCContext& ctx, uint8_t* base, S& s) {
	BANJO_HOT_STORE_D_U32(l_r9.u32, 0, l_r3.u32);
	BANJO_HOT_STORE_D_U32(l_r9.u32, %d, l_r3.u32);
	REX_CARD((u32)(l_r9.u32) + (u32)(0));
}
'''
    second = ' REX_CARD((u32)(l_r9.u32) + (u32)(%d)); /* the group\'s end */'
    tool = [sys.executable, os.path.join(ROOT, 'tools', 'card_spill.py'), '--gen', tmp + '/gen']
    for far, want in ((252, False), (256, True), (3000, True)):
        path = tmp + '/gen/hot/n_82000000.h'
        open(path, 'w', newline='\n').write(text % far)
        got = []
        for more in ([], [], ['--restore']):
            r = subprocess.run(tool + more, capture_output=True, text=True)
            got.append(open(path, newline='').read())
            bad += r.returncode != 0
        ok = ((second % (far + 3)) in got[0]) == want and got[0].count('REX_CARD') == 1 + want and got[1] == got[0] and got[2] == text % far
        print('%s  a group of %d bytes: %s' % ('ok  ' if ok else 'FAIL', far + 4, 'a second card at its end, once, and taken out again' if want else 'one card'))
        bad += not ok
print('%d FAILED' % bad if bad else 'ALL OK')
sys.exit(bad != 0)
