#!/usr/bin/env python3
"""Port 1850's test (tools/trail_add.py): a hot copy of three made-up guest functions, compiled by the Switch's compiler, a console profile whose samples stand
at its loads, the counts of two places, and a recorder's census: which loads get a `trail` rule. With the line tables in the ELF and from an object of its own.
And made-up recordings of two places of a game, whose site numbers do not agree, through the real replay: what waits in either writes the trail, but not what helps
one and costs the other more.

  python tools/tests/trail_add_test.py [--mutants]        (--mutants: the tool broken on purpose, each has to be seen)"""
import os
import random
import re
import struct
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
TOOLS = os.environ.get('RENUT_AARCH64', 'C:/devkitPro/devkitA64/bin/aarch64-none-elf-')

HOT = '''struct S { void Hit(int) {} };
[[gnu::always_inline]] static inline void f_sub_82000100(PPCContext& __restrict ctx, uint8_t* base, S& s) {
	s.Hit(3);
	ctx.r9.u64 = REX_LOAD_D_U32(ctx.r8.u32, 144);
	ctx.r12.u64 = REX_LOAD_D_U32(ctx.r8.u32, 208);
}
static void f_sub_82000000(PPCContext& __restrict ctx, uint8_t* base, S& s) {
	s.Hit(0);
	ctx.r5.u64 = REX_LOAD_D_U32(REX_RQ(ctx.r3), 512);
	ctx.r6.u64 = REX_LOAD_D_U32(REX_RQ(ctx.r3), 520);
	ctx.r7.u64 = REX_LOAD_D_U32(REX_RQ(ctx.r3), 1028);
	ctx.r8.u64 = REX_LOAD_D_U32(ctx.r1.u32, 80);
	f_sub_82000100(ctx, base, s);
loc_82000020:
	s.Hit(1);
	ctx.r10.u64 = REX_LOAD_D_U32(ctx.r9.u32, 272);
	if (ctx.r10.u32 != 0) goto loc_82000020;
	s.Hit(2);
	ctx.r11.u64 = REX_LOAD_D_U8(ctx.r6.u32, 337);
	ctx.r12.u64 = REX_LOAD_D_U32(ctx.r6.u32, 404);
	ctx.r12.u64 = REX_LOAD_D_U32(ctx.r7.u32, 464);
	REX_PF_LINES(REX_LOAD_D_U32(ctx.r7.u32, 528), 0x82000038u, 64);
}
'''
RAW = '''DEFINE_REX_FUNC(sub_82000000) {
	// lwz r5,512(r3)
	// lwz r6,520(r3)
	// lwz r7,1028(r3)
	// lwz r8,80(r1)
	// mr r4,r9
	// bl 0x82000100
	// li r10,0
	// nop
loc_82000020:
	// lwz r10,272(r9)
	// cmpwi cr6,r10,0
	// bne cr6,0x82000020
	// lbz r11,337(r6)
	// lwz r12,404(r6)
	// lwz r12,464(r7)
	// lwz r12,528(r7)
	// blr
}
DEFINE_REX_FUNC(sub_82000100) {
	// lwz r9,144(r8)
	// lwz r12,208(r8)
	// blr
}
'''
UNIT = '''#include <stdint.h>
typedef uint32_t u32;
struct PPCRegister { union { uint64_t u64; uint32_t u32; }; };
struct PPCContext { PPCRegister r1, r3, r5, r6, r7, r8, r9, r10, r11, r12; };
#define REX_RQ(r) (r).u32
#define REX_LOAD_D_U32(p, d) ({ uint8_t* q_ = base + (uint32_t)(p); __asm__("" : "+r"(q_)); *(volatile uint32_t*)(q_ + (d)); })
#define REX_LOAD_D_U8(p, d) ({ uint8_t* q_ = base + (uint32_t)(p); __asm__("" : "+r"(q_)); *(volatile uint8_t*)(q_ + (d)); })
#define REX_PF_LINES(p, site, ...) (void)(p)
#include "hot/n_82000000.h"
extern "C" void Program(PPCContext& __restrict ctx, uint8_t* base) { S s; f_sub_82000000(ctx, base, s); }
extern "C" void _start() {}
'''
PLACES = '''DEFINE_REX_FUNC(sub_82000000) {
	// lwz r31,1500(r31)
	// lwz r4,16(r31)
	// lwz r5,40(r31)
	// lwz r6,816(r31)
	// lwz r3,0(r7)
	// lwarx r8,0,r31
}
DEFINE_REX_FUNC(sub_82000100) {
	// lwz r31,1500(r31)
	// lwz r4,400(r31)
	// lwz r12,-24(r1)
	// lwz r10,0(r9)
}
'''.replace(')\n', ')\n\tstatement();\n')
CLANG = 'C:/devkitPro/msys2/clang64/bin/clang++.exe'
SHARE = range(86, 90)     # of 100 waits of place a at loads without a rule: 87


def recording(path, seed, place, site):
    """5,000 objects anywhere in the memory, in the same order round after round. In place a the first function walks them, and the last load of the second reads one more line
    of each; in b the second walks them, and its last load runs 120 times an object over a table that is always near."""
    rnd, out = random.Random(seed), []
    objects = [0xA0000000 + 4096 * p + 16 * rnd.randrange(100) for p in rnd.sample(range(90000), 5000)]
    rec = lambda ea, x, value=0: out.append(struct.pack('<III', ea, value, site[x] | 1 << 24))  # noqa: E731
    near = lambda n, x: [rec(0x7000 + 4 * (q % 32), x) for q in range(n)]      # noqa: E731
    for _ in range(4):
        for i, o in enumerate(objects):
            nxt = objects[(i + 1) % 5000]
            if place == 'a':
                for ea, x, value in ((o + 1500, 0, nxt), (nxt + 16, 1, 0), (nxt + 40, 2, 0), (nxt + 816, 3, 0), (nxt + 2500, 9, 0), (nxt + 3300, 5, 0)):
                    rec(ea, x, value), near(20, 4)      # (so far apart that each waits for itself)
            else:
                for ea, x, value in ((o + 1500, 6, nxt), (nxt + 400, 7, 0), (0x60000000 + (o & 0xFFFFFF), 8, 0)):
                    rec(ea, x, value), near(40, 9)
    open(path, 'wb').write(b''.join(out))


def make_places(d):
    """the folders a and b, and the replay; False without devkitPro's clang++"""
    p = lambda *x: os.path.join(d, *x)      # noqa: E731
    if not os.path.exists(CLANG):
        return False
    run(CLANG, '-std=c++23', '-O2', '-static', '-I' + os.path.join(ROOT, 'app', 'src'), '-I' + os.path.join(ROOT, 'sdk', 'include'), os.path.join(ROOT, 'tools', 'miss_replay.cpp'),
        '-o', p('replay.exe'), env={**os.environ, 'PATH': os.path.dirname(CLANG) + os.pathsep + os.environ['PATH']})
    os.makedirs(p('rawp'))
    open(p('rawp/game_recomp.0.cpp'), 'w', newline='\n').write(PLACES)
    lines = [k for k, l in enumerate(PLACES.split('\n'), 1) if l.startswith('\t// ')]
    for place, site in (('a', list(range(1, 11))), ('b', list(range(10, 0, -1)))):     # (numbered as each run met them)
        os.makedirs(p(place))
        with open(p(place, 'miss_trace_sites.txt'), 'w') as f:
            f.writelines('%d C:/x/generated/game_recomp.0.cpp %d\n' % (s, l + 1) for s, l in zip(site, lines))
            f.write('11 C:/x/gener')        # (cut off, as a recorder's is)
        for seed in (1, 2):
            recording(p(place, '%d.bin' % seed), seed, place, site)
    open(p('rules_p.txt'), 'w', newline='\n').write('# kept\n82000004 trail    # it has one\n')
    return True


def place_cases(tool, d):
    p = lambda *x: os.path.join(d, *x)      # noqa: E731
    out = []
    four = ['82000000', '8200000C', '82000014', '82000100', '82000104']
    for what, rounds, want in (('two places: what waits in either, and no other', '0', four + ['8200010C']), ('and not what costs one more than it wins the other', '1', four)):
        try:
            said = run(sys.executable, tool, '--rules', p('rules_p.txt'), '--raw', p('rawp'), '--gen', p('rawp'), '--out', p('new_p.txt'), '--place', p('a'),
                       '--place', p('b') + '=' + p('rawp'), '--replay', p('replay.exe'), '--model', '--trail-cost 4', '--rounds', rounds)
            text = open(p('new_p.txt')).read()
            got = re.findall(r'^([0-9A-F]{8}) trail    # sub_[0-9A-F]{8} l', text[len('# kept\n82000004 trail    # it has one\n'):], re.M)
            gain = [float(x) for x in re.findall(r'did not see: ([-+][\d.]+) %', said)]
            share = int((re.findall(r'^a: 6 loads wait and have no rule: (\d+) %', said, re.M) or [-1])[0])
            right = got == want and share in SHARE and text.startswith('# kept\n82000004 trail    # it has one\n') and len(gain) == 2 and (rounds == '0' or max(gain) < -20)
            out.append((what, right, '' if right else 'got %s, gains %s, share %d, wanted %s' % (got, gain, share, want)))
        except RuntimeError as e:
            out.append((what, False, str(e)))
    return out


# displacement of the load in the machine code: its samples, each a hundred cycles of a frame
WAITS = {512: 5000, 520: 2000, 1028: 1000, 80: 3000, 144: 4000, 208: 2500, 272: 2000, 337: 3000, 404: 1500, 464: 6000, 528: 5000}
A = {'82000000': [2000, 10000, 4000, 2000]}         # visits a frame: the blocks here
B = {'82000000': [2000, 10000, 900000, 2000]}     # and elsewhere


def profile(at, other):
    """two reports count, the loading screen and the other thread do not"""
    def report(fps, scale):
        rows = ''.join('    1.0%%  pc image+0x%x x%d  nearest somewhere+0x1\n' % (pc, n * scale // 1000) for pc, n in at.items())
        return ('==== 10.0 s | mode: normal | game %.1f fps ====\n-- thread 5 "Main XThread (F8000020)": CPU %.1f%%\n%s'
                '-- thread 6 "Main helper": CPU 1.0%%\n    1.0%%  pc image+0x%x x90000\n-- memory\n    1.0%%  pc image+0x%x x90000\n') % (fps, CPU, rows, other, other)
    return report(60.0, 500) + report(12.0, 90000) + report(60.0, 500)


def run(*args, **more):
    r = subprocess.run(args, capture_output=True, text=True, **more)
    if r.returncode:
        raise RuntimeError(' '.join(args[:2]) + ': ' + (r.stderr or r.stdout)[-1500:])
    return r.stdout


CPU = 0.0


def fixtures(d):
    global CPU
    os.makedirs(os.path.join(d, 'gen/hot'))
    os.makedirs(os.path.join(d, 'raw'))
    os.makedirs(os.path.join(d, 'obj'))
    p = lambda *x: os.path.join(d, *x)      # noqa: E731
    for name, text in (('gen/hot/n_82000000.h', HOT), ('raw/game_recomp.0.cpp', RAW), ('gen/unit.cpp', UNIT)):
        open(p(name), 'w', newline='\n').write(text)
    make = [TOOLS + 'g++', '-std=c++20', '-O2', '-ffunction-sections', '-I' + p('gen'), p('gen/unit.cpp')]
    run(*make, '-g1', '-c', '-o', p('obj/unit.o'))
    run(TOOLS + 'g++', '-nostdlib', '-Wl,-Ttext=0x10000', p('obj/unit.o'), '-o', p('lines.elf'))
    run(TOOLS + 'objcopy', '--strip-debug', p('lines.elf'), p('plain.elf'))
    # (the recorder's build has no copies: its lines are the generated code's, where the instruction is the comment above the statement)
    made = ''.join(l + '\n' + ('\tctx.r0.u64 = REX_LOAD_D_U32(ctx.r0.u32, 0);\n' if l.startswith('\t// l') else '') for l in RAW.split('\n'))
    open(p('gen/game_recomp.0.cpp'), 'w', newline='\n').write(made)
    open(p('nm.txt'), 'w').write(run(TOOLS + 'nm', '-S', p('lines.elf')))
    at, whole = {}, 0
    for l in run(TOOLS + 'objdump', '-d', p('lines.elf')).split('\n'):
        m = re.match(r'\s*([0-9a-f]+):\s+[0-9a-f]{8}\s+ldrb?\s+\w+, \[x\d+, #(\d+)\]', l)
        if m and int(m.group(2)) in WAITS and int(m.group(1), 16) not in at:
            at[int(m.group(1), 16)] = WAITS[int(m.group(2))]
    assert sorted(at.values()) == sorted(WAITS.values()), at
    whole = sum(at.values())
    CPU = whole * 60 / (10 * 1020 * 1000) * 100     # a frame of a hundred times `whole` cycles at 1020 MHz, 60 a second, in per cent of a core
    other = min(at) - 4
    open(p('rex_profile.log'), 'w').write(profile({pc: n * 2 for pc, n in at.items()}, other))
    for name, place in (('here', A), ('there', B)):
        for when, frames in ((1, 200), (2, 700)):
            with open(p('%s_%d.txt' % (name, when)), 'w') as f:
                f.write('# banjo_hot_count: <function> <block> <entries>\n')
                f.writelines('sub_%s %d %d\n' % (c, k, n * frames + 7000000) for c, v in place.items() for k, n in enumerate(v))
                f.writelines('sub_830000%02X 0 %d\n' % (k, frames) for k in range(8))      # (called once a frame: that is how a frame is told)
    open(p('rules.txt'), 'wb').write(b'# the list as it was\r\n82000008 trail    # the third load has one\r\n82000100 lines 64\r\n82000200 list 1 64\r\n')


def add(tool, d, *more):
    p = lambda x: os.path.join(d, x)        # noqa: E731
    out = run(sys.executable, tool, '--rules', p('rules.txt'), '--raw', p('raw'), '--gen', p('gen'), '--out', p('new.txt'), *more, cwd=d,
              env={**os.environ, 'TEMP': d})
    return open(p('new.txt'), 'rb').read(), out


def cases(tool, d):
    """[(what, right)]"""
    p = lambda x: os.path.join(d, x)        # noqa: E731
    old = open(p('rules.txt'), 'rb').read()
    lines = ['--samples', p('rex_profile.log'), '--elf', p('lines.elf')]
    here, there = ['--counts', p('here_2.txt'), p('here_1.txt')], ['--elsewhere', p('there_2.txt'), p('there_1.txt')]
    out = []

    def check(what, want, *args):
        try:
            text, said = add(tool, d, *args)
        except RuntimeError as e:
            out.append((what, False, str(e)))
            return ''
        got = re.findall(rb'^([0-9A-F]{8}) trail    # sub_[0-9A-F]{8} l', text[len(old):], re.M)
        ok = text.startswith(old) and got == [w.encode() for w in want] and text.count(b'\n') == text.count(b'\r\n')
        out.append((what, ok, '' if ok else 'got %s, wanted %s' % (got, want)))
        return text.decode() + said

    # 512: 250 cycles a visit. 520: the line of 512, behind it. 1028: has its rule. 80: the guest's stack. 144: a rule of another kind there, in the inlined function.
    # 272: 20 cycles a visit, the L2. 337: 75. 404: 37.5, no line of 337's. 464: 150. 208: 125, in the inlined function. 528: our own ask.
    text = check('the loads that wait, and no other', ['82000000', '8200002C', '82000030', '82000034', '82000104'], *lines, *here)
    out.append(('the price a visit', '250 cycles a visit, 2000 visits a frame' in text and '75 cycles a visit, 4000 visits a frame' in text, text[-900:]))
    check('dear elsewhere: only what wins more', ['82000000', '82000104'], *lines, *here, *there)
    for k in '12':
        open(p('some_%s.txt' % k), 'w').writelines(l for l in open(p('here_%s.txt' % k)) if not l.startswith('sub_82000000 3 '))
    check('a load nobody counted is left out', ['82000000', '8200002C', '82000030', '82000034'], *lines, '--counts', p('some_2.txt'), p('some_1.txt'))
    check('dearer ones only', ['82000000', '82000034', '82000104'], *lines, *here, '--cycles', '100')
    check('without counts', ['82000000', '82000020', '8200002C', '82000030', '82000034', '82000104'], *lines)
    check('from an object of its own', ['82000000', '8200002C', '82000030', '82000034', '82000104'], *lines[:3], p('plain.elf'), '--objects', p('obj'), *here)
    text = check('an ELF without lines says nothing', [], *lines[:3], p('plain.elf'), *here)
    out.append(('and names the function', 'without line tables: Program' in text, text[-400:]))
    word = open(p('plain.elf'), 'rb').read()
    pc = 0x10000
    data = bytearray(word)
    i = word.index(bytes.fromhex('c0035fd6'))       # (a ret: another instruction there, and the object is not this ELF's)
    data[i - 4:i] = bytes(4)
    open(p('other.elf'), 'wb').write(data)
    check('an object that is not the ELF\'s code', [], *lines[:3], p('other.elf'), '--objects', p('obj'), *here)
    check('no slow report, no other thread', ['82000000', '8200002C', '82000030', '82000034', '82000104'], *lines, *here, '--thread', 'Main X')
    made = open(p('gen/game_recomp.0.cpp')).read()
    row = {l.strip(): k + 1 for k, l in enumerate(made.split('\n'), 1)}
    with open(p('miss_census.txt'), 'w') as f:
        for k, (l, l2) in enumerate((('lwz r5,512(r3)', 4000), ('lbz r11,337(r6)', 100), ('lwz r7,1028(r3)', 4000))):     # waits, seldom, has its rule
            f.write('%d C:/x/generated/game_recomp.0.cpp %d 9000 %d %d 0\n' % (k + 1, row['// ' + l], l2, l2))
    check('the recorder\'s census', ['82000000'], '--census', p('miss_census.txt'))
    # behind tools/stall_loads.py's own work, in one go
    try:
        plain, _ = add(tool, d, *lines, *here)
        open(p('both.txt'), 'wb').write(old)
        said = run(sys.executable, os.path.join(ROOT, 'tools', 'stall_loads.py'), p('rex_profile.log'), '--bin', p('lines.elf'), '--map', p('nm.txt'), '--gen', p('gen'), '--rules', p('both.txt'),
                   '--write', '--trail', '--raw', p('raw'), '--elf', p('lines.elf'), *here)
        out.append(('tools/stall_loads.py --trail', open(p('both.txt'), 'rb').read() == plain and '5 loads more' in said, said[-400:]))
    except RuntimeError as e:
        out.append(('tools/stall_loads.py --trail', False, str(e)))
    # on trial, and what becomes of them
    try:
        plain, _ = add(tool, d, *lines, *here)
        text, _ = add(tool, d, *lines, *here, '--trial')
        os.replace(p('new.txt'), p('tried.txt'))
        marked = text[len(old):].count(b' trail 1    #') == 5 and text.startswith(old)
        settle = [run(sys.executable, tool, '--rules', p('tried.txt'), '--out', p(k), '--settle', k) for k in ('yes', 'no')]
        yes, no = (open(p(k), 'rb').read() for k in ('yes', 'no'))
        out.append(('on trial; then they stay or go', marked and yes == plain and no == old and '5 loads' in settle[0], str((marked, yes == plain, no == old, settle))))
    except RuntimeError as e:
        out.append(('on trial; then they stay or go', False, str(e)))
    return out


MUTANTS = [
    ('a load nobody counted comes in', '        if visits and not often:', '        if False:'),
    ('a load with a rule gets another', "        if g[0] in rules:\n            known += n\n            continue\n", ''),
    ('the L2\'s waits count', '(each < a.cycles or each <= NEAR + POST)', 'False'),
    ('the guest\'s stack counts', ' or int(q.group(2)) == STACK', ''),
    ('the same line twice', '        if guest.beside(', '        if False and guest.beside('),
    ('any register\'s line is the same line', 'q.group(2) == m.group(2) and abs(', 'abs('),
    ('the bytes of a line do not matter', ' < 64:\n                return True', ' < 6400:\n                return True'),
    ('our own asks are the game\'s loads', "        if func is None or 'REX_PF_' in text:       # (our own asks are no loads of the game)\n            return []\n", ''),
    ('every report counts', 'fps <= float(m.group(1)) < 1000', 'True'),
    ('an object of other code will do', 'all(rel or words[off // 4] == w', 'all(True or words[off // 4] == w'),
    ('elsewhere costs nothing', 'wins < POST *', 'wins < 0 *'),
    ('the outer function of an inlined one', "own = next((x for x in at if guest.text(x[0])), None)", "own = next((x for x in reversed(at) if guest.text(x[0])), None)"),
    ('the counts from the start of the run', 'v - a.get(k, 0) for k, v in b.items() if v > a.get(k, 0)', 'v for k, v in b.items()'),
    ('a frame is the most called one\'s', 'calls.most_common(1)[0][0]', 'max(calls)'),
    ('the marks go from every rule\'s numbers', '{8} trail) 1(?=', '{8} \\w+) 1(?='),
    ('a trial that marks nothing', "' 1' if a.trial else ''", "''"),
    ('the census\' rare waits count', " and s['l2'] >= a.ratio * s['n']", ''),
    ('the list\'s line ends change', "end = '\\r\\n' if '\\r\\n' in text else '\\n'", "end = '\\n'"),
]


PLACE_MUTANTS = [
    ('one place\'s numbers for the other', "        self.sites = os.path.join(folder, 'miss_trace_sites.txt')", "        self.sites = os.path.join(os.path.dirname(folder), 'a', 'miss_trace_sites.txt')"),
    ('only the first place counts', 'return [(1e9 * sum(x) / len(x), 0, {}) for x in zip(*got)]', 'return [(1e9 * x[0], 0, {}) for x in zip(*got)]'),
    ('only the first place\'s waits', "        for p in places:\n            p.open(p.traces[:-1])", "        for p in places:\n            p.open(p.traces[:-1])\n            if p is not places[0]:\n                continue"),
    ('a rule there is a candidate again', "if x not in rules and v[2]", "if v[2]"),
    ('the stack\'s loads too', " and not re.search(r'\\(r%d\\)$' % STACK, insn)", ''),
    ('a lwarx is left out', "r'l\\w+ '", "r'l(?!\\w+arx )\\w+ '"),
    ('two loads of one line', '            if not guest.beside(x, trails | keep):', '            if True:'),
    ('the old trail is not in the replay', "if k != 'trail'])) for x, l in rules.items() for k, num in l if k != 'run']", "])) for x, l in rules.items() for k, num in l if k not in ('run', 'trail')]"),
]


def main():
    if not os.path.exists(TOOLS + 'g++.exe') and not os.path.exists(TOOLS + 'g++'):
        print('no Switch compiler: skipped')
        return 0
    tool = os.path.join(ROOT, 'tools', 'trail_add.py')
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
        fixtures(d)
        bad = 0
        there = make_places(d)
        if not there:
            print('no clang++: the places are not tried')
        for what, right, why in cases(tool, d) + (place_cases(tool, d) if there else []):
            print('%-55s %s' % (what, 'ok' if right else 'WRONG ' + why))
            bad += not right
        if '--mutants' in sys.argv:
            seen, text = 0, open(tool, encoding='utf-8', newline='').read().replace('\r\n', '\n')
            for what, old, new in MUTANTS + (PLACE_MUTANTS if there else []):
                broken = os.path.join(d, 'trail_add.py')
                assert text.count(old) == 1, (what, text.count(old))
                with open(broken, 'w', encoding='utf-8', newline='\n') as f:
                    f.write(text.replace(old, new).replace('os.path.dirname(os.path.abspath(__file__))', repr(os.path.join(ROOT, 'tools')), 1))
                wrong = [w for w, right, _ in (cases if (what, old, new) in MUTANTS else place_cases)(broken, d) if not right]
                seen += bool(wrong)
                print('%-55s %s' % (what, 'seen: ' + wrong[0] if wrong else 'NOT SEEN'))
            n = len(MUTANTS) + len(PLACE_MUTANTS) * there
            print('%d of %d broken forms seen' % (seen, n))
            bad += seen != n
    print('PASS' if not bad else 'FAIL')
    return bad != 0


if __name__ == '__main__':
    sys.exit(main())
