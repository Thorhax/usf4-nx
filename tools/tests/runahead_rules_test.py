#!/usr/bin/env python3
"""tools/runahead_rules.py (port 908): the run-ahead helper's rules from the shape of the generated code.

On a small generated file: a loop that walks an array of pointers (lwzx through an induction variable, two loads behind the
pointer) gives one rule at the element load with its stride and one offset covering both fields; a load outside any loop gives
none; with a miss_left.py list the rule's weight is the waits of the loads behind it; the lines parse as prefetch rules.

    python tools/tests/runahead_rules_test.py
"""
import os, subprocess, sys, tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, 'tools'))
GEN = '''DEFINE_REX_FUNC(sub_82000000) {
	// li r11,0
loc_82000004:
	// rlwinm r10,r11,2,0,29
	// lwzx r9,r10,r3
	// lwz r8,16(r9)
	// lwz r7,48(r9)
	// addi r11,r11,1
	// cmpw cr6,r11,r4
	// blt cr6,0x82000004
	// blr
}
DEFINE_REX_FUNC(sub_82000100) {
	// lwz r9,8(r3)
	// lwz r8,16(r9)
	// blr
}
'''
WAITS = '''thread 2: 1e+06 cycles, 30 % of them waiting

The loads that wait (% of what is left, and added up):
  40.00  40.0  sub_82000000  8200000C lwz r8,16(r9)                3 visits, 1.00 waits a visit
  10.00  50.0  sub_82000000  82000010 lwz r7,48(r9)                3 visits, 1.00 waits a visit
   5.00  55.0  sub_82000100  82000104 lwz r8,16(r9)                3 visits, 1.00 waits a visit

The functions: sub_82000000 50.0
'''
fails = []


def check(ok, what):
    if not ok:
        fails.append(what)
        print('FAIL:', what)


def main():
    with tempfile.TemporaryDirectory() as tmp:
        os.makedirs(os.path.join(tmp, 'gen'))
        open(os.path.join(tmp, 'gen', 'renut_recomp.0.cpp'), 'w').write(GEN)
        open(os.path.join(tmp, 'waits.txt'), 'w').write(WAITS)
        tool = os.path.join(ROOT, 'tools', 'runahead_rules.py')
        out = subprocess.run([sys.executable, tool, '--gen', os.path.join(tmp, 'gen')], capture_output=True, text=True).stdout
        rules = [l for l in out.split('\n') if ' run ' in l and not l.startswith('#')]
        check(len(rules) == 1, 'one rule (%d)' % len(rules))
        if rules:
            p = rules[0].split('#')[0].split()
            check(p[0] == '82000008' and p[1] == 'run' and p[2] == '4' and p[3:6] == ['8', '2', '1'] and p[6:] == ['32'],
                  'the element load, stride 4, 8 entries from 2 on, mode 1, one offset for +16 and +48: %s' % p)
        out = subprocess.run([sys.executable, tool, '--gen', os.path.join(tmp, 'gen'), '--waits', os.path.join(tmp, 'waits.txt')],
                             capture_output=True, text=True).stdout
        check('50.00 % of the waits behind it' in out, 'the waits of the two loads behind it: ' + out.strip()[-120:])
        path = os.path.join(tmp, 'rules.txt')
        open(path, 'w').write(out)
        import prefetch_ahead
        r = prefetch_ahead.load_rules(path)
        check(any(k == 'run' for v in r.values() for k, _ in v), 'the lines parse as prefetch rules')
    print('runahead_rules_test:', 'FAILED' if fails else 'OK')
    return 1 if fails else 0


if __name__ == '__main__':
    sys.exit(main())
