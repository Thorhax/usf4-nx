#!/usr/bin/env python3
"""tools/prefetch_ahead.py (game-code ideas 174 to 177): where the statements go, what is refused, that --restore gives the
text back; and the pch's macros compiled and run on this PC: no guest byte is written, the look-ahead stays on mapped
memory.
  python tools/tests/prefetch_ahead_test.py"""
import io
import os
import re
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, 'tools'))
import prefetch_ahead as pa  # noqa: E402

CLANG = 'C:/devkitPro/msys2/clang64/bin/clang++.exe'
TEXT = '''DEFINE_REX_FUNC(sub_82000000) {
\tPPCRegister r31{};
\t// mr r31,r3
\tr31.u64 = ctx.r3.u64;
loc_82000004:
\t// lwz r11,16(r31)
\tr11.u64 = REX_LOAD_D_U32(r31.u32, 16);
\t// lwzx r9,r10,r11
\tr9.u64 = REX_LOAD_U32(r10.u32 + r11.u32);
\t// lfs f0,0(r9)
\tf0.f64 = double(REX_LOAD_D_F32(r9.u32, 0));
\t// lwz r31,1500(r31)
\tr31.u64 = REX_LOAD_D_U32(r31.u32, 1500);
\t// bne cr6,0x82000004
\tif (!cr6.eq) goto loc_82000004;
}
'''
bad = []


def check(name, ok):
    print('%-66s %s' % (name, 'ok' if ok else 'WRONG'))
    if not ok:
        bad.append(name)


def rules(text):
    with tempfile.NamedTemporaryFile('w', suffix='.txt', delete=False) as f:
        f.write(text)
    try:
        return pa.load_rules(f.name)
    finally:
        os.unlink(f.name)


done = set()
out = pa.one(TEXT, rules('82000004 lines 64 128\n82000008 array 8 0 64  # an entry two on\n82000010 lines 1840 -1840\n'
                         '8200000C lines 0\n82000010 list 1500 64\n'), done, False)
L = out.split('\n')
check('after its own load, in order', L[L.index('\tr11.u64 = REX_LOAD_D_U32(r31.u32, 16);') + 1] == '\tREX_PF_LINES(r11.u32, 0x82000004u, 64, 128);' and
      L[L.index('\tr9.u64 = REX_LOAD_U32(r10.u32 + r11.u32);') - 1] == '\tREX_PF_ARRAY(r10.u32 + r11.u32, 0x82000008u, 8, 0, 64);' and
      L[L.index('\tr31.u64 = REX_LOAD_D_U32(r31.u32, 1500);') + 1:][:2] == ['\tREX_PF_LINES(r31.u32, 0x82000010u, 1840, -1840);',
                                                                         '\tREX_PF_LIST(r31.u32, 0x82000010u, 1500, 64);'])
# port 779: a trail in front of its load, also of a float, and of a vector in front of its whole instruction
VEC = '''DEFINE_REX_FUNC(sub_82000100) {
\t// lvx128 v5,r0,r11
\tea = (r11.u32) & ~0xF;
\tsimde_mm_store_si128((simde__m128i*)ctx.v5.u8, REX_LOAD_VEC(ea));
\t// lvlx v13,0,r4
\ttemp.u32 = ctx.r4.u32;
\tsimde_mm_store_si128((simde__m128i*)ctx.v13.u8, REX_LVLX(temp.u32));
\t// lwz r9,4(r4)
\tctx.r9.u64 = REX_LOAD_D_U32(ctx.r4.u32, 4);
}
'''
there = set()
V = pa.one(VEC, rules('82000100 trail\n82000104 trail\n82000108 trail\n82000108 lines 64\n'), there, False).split('\n')
check('a trail: vectors and a plain load', there == {0x82000100, 0x82000104, 0x82000108} and
      V[1] == '\tREX_PF_TRAIL((r11.u32) & ~0xF, 0x82000100u, 0);' and V[2].startswith('\t// lvx128') and
      V[5] == '\tREX_PF_TRAIL(ctx.r4.u32, 0x82000104u, 0);' and V[6].startswith('\t// lvlx') and
      V[V.index('\tctx.r9.u64 = REX_LOAD_D_U32(ctx.r4.u32, 4);') - 1:][:3:2] == ['\tREX_PF_TRAIL(ctx.r4.u32 + 4, 0x82000108u, 0);', '\tREX_PF_LINES(ctx.r9.u32, 0x82000108u, 64);'])
check('and out again', pa.one('\n'.join(V), {}, set(), True) == VEC)
# port 1856: a trail at a lwarx, as generated and with tools/interlocked.py's #if behind the comment; no other rule there
ATO = '''DEFINE_REX_FUNC(sub_82000200) {
loc_82000200:
\tREX_LOOP_BARRIER();
\t// mfmsr r9
\t// mtmsrd r13,1
\t// lwarx r10,0,r11
%s\tea = r11.u32;
\treserved.u32 = *(uint32_t*)REX_RAW_ADDR(ea);
\tr10.u64 = __builtin_bswap32(reserved.u32);
\t// addi r10,r10,1
\tr10.s64 = r10.s64 + 1;
\t// stwcx. r10,0,r11
\tea = r11.u32;
}
'''
for name, between in (('as generated', ''), ('with the pair of exclusives', '#if defined(REX_INTERLOCKED)\n')):
    there, text = set(), ATO % between
    A = pa.one(text, rules('82000208 trail\n82000210 trail\n'), there, False)
    check('port 1856: a trail at a lwarx, %s' % name, there == {0x82000208} and A == text.replace('\t// lwarx', '\tREX_PF_TRAIL(r11.u32, 0x82000208u, 0);\n\t// lwarx') and
          pa.one(A, {}, set(), True) == text)
    there = set()
    check('    and nothing that needs its value', pa.one(text, rules('82000208 trail\n82000208 lines 64\n'), there, False) == text and not there)
# port 787: an object's places for the helper: the statement after the load, the table, its numbers, what is refused; and compiled with
# rex/trail.h, the entry a statement writes is the one the follower reads
T = pa.one(TEXT, rules('82000010 trail 1\n8200000C trail\n'), set(), False)
check('port 1850: a trail on trial', '\n\tREX_PF_TRAIL(r31.u32 + 1500, 0x82000010u, 1);\n\tr31.u64 = REX_LOAD_D_U32(r31.u32, 1500);' in T and
      '\tREX_PF_TRAIL(r9.u32 + 0, 0x8200000Cu, 0);' in T and pa.one(T, {}, set(), True) == pa.one(TEXT, {}, set(), True))
ON, OFF = pa.block(rules('82000010 trail 1\n'), {}), pa.block(rules('82000010 trail\n'), {})
check('its mark in both forms of the ring, and none without a rule on trial', '#if defined(REX_PF_TRAIL_ADDRESSES)\n#define REX_PF_TRIAL_(n) ((n) ? 63u : 0u)\n#else\n'
      '#define REX_PF_TRIAL_(n) ((n) ? 63u << 26 : 0u)\n#endif\n' in ON and '(ctx, (u32)(ea) >> 6 | REX_PF_TRIAL_(__VA_ARGS__))\n' in ON and 'TRIAL' not in OFF and pa.TRAIL_ENTRY in OFF)
# port 1856: what a later step took away with its code is said, what it only wrote in another form is not
with tempfile.TemporaryDirectory() as d:
    os.makedirs(d + '/hot')
    open(d + '/r.txt', 'w').write('82000010 array 8 12 48f\n82000020 ahead 64\n82000030 trail\n82000034 trail\n82000040 lines 4\n')
    COPY = ('\tREX_PF_ARRAY(r11.u32 + 0, 0x82000010u, 8, 12, (48, 1));\n\tREX_PF_AHEAD(r11.u32 + 4, 0x82000020u, 64);\n\tREX_PF_TRAIL(r11.u32 + 4, 0x82000030u, 0);\n'
            '\tREX_PF_TRAIL(r9.u32 + 0, 0x82000034u, 0);\n\tREX_PF_LINES(r9.u32, 0x82000040u, 4);\n')
    def counted(text):
        open(d + '/hot/n_82000000.h', 'w').write(text)
        return pa.placed(d)
    was = counted(COPY * 2)
    forms = COPY.replace('REX_PF_ARRAY(r11.u32 + 0', 'REX_PF_ARRAY_Q(REX_RQ(r11), 0').replace('REX_PF_AHEAD(r11.u32 + 4', 'REX_PF_AHEAD_D(REX_RQ(r11), 4')
    forms = forms.replace('0x82000030u, 0);\n\tREX_PF_TRAIL(r9.u32 + 0, 0x82000034u, 0);\n', '0x82000030u, 0);\n').replace('REX_PF_TRAIL(r11.u32 + 4', 'REX_PF_TRAIL2(r11.u32 + 4, r9.u32 + 0')
    forms = forms.replace('REX_PF_LINES(r9.u32, 0x82000040u, 4);', 'REX_PF_WHEN(11, REX_PF_LINES(r9.u32, 0x82000040u, 4));')
    check('port 1856: the same early fetches in other forms are no loss', 'TRAIL2' in forms and 'ARRAY_Q' in forms and 'WHEN' in forms and pa.gone(was, counted(forms * 2), d + '/r.txt') == [] and
          pa.gone(was, counted(forms * 3), d + '/r.txt') == [])
    check('port 1856: a loop that went away took them along', pa.gone(was, counted(forms + COPY.split('\n', 1)[1]), d + '/r.txt') ==
          ['82000010 array 8 12 48f: 1 of its 2 statements in n_82000000.h are gone'])
    two = '\tREX_PF_ARRAY(r11.u32 + 0, 0x82000010u, 8, 12);\n\tREX_PF_VIA(r11.u32 + 0, 0x82000010u, 4, 12, 28);\n'
    for one in ('ARRAY_VIA(REX_RQ(r11), 0x82000010u, 8, (12), 4, 12, (28));', 'ARRAY_VIA_KEPT(rex_pk0, r11.u32 + 0, 0x82000010u, 8, (12), 12, (28));'):
        check('port 1857: an array and a via in one statement are both there: ' + one[:14], pa.gone(counted(two), counted('\tREX_PF_' + one + '\n'), d + '/r.txt') == [] and
              len(pa.gone(counted(two * 2), counted('\tREX_PF_' + one + '\n'), d + '/r.txt')) == 1)
    check('port 1856: a trail too, and a whole copy', pa.gone(was, counted(COPY + COPY.replace('\tREX_PF_TRAIL(r9.u32 + 0, 0x82000034u, 0);\n', '')), d + '/r.txt') ==
          ['trail: 1 in n_82000000.h, of 82000034'] and len(pa.gone(was, {}, d + '/r.txt')) == 4)
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
import codegen_batch8 as b8


class Tree:  # (just what _trail_pch asks for)
    pch = 'renut_pch.h'
    def __init__(self, s): self.s = s
    def has_pch(self): return True
    def raw(self, p): return self.s
    def put(self, p, s): self.s = s


for name, s in (('with', ON), ('without', OFF)):
    t = Tree(s)
    check('batch 8 finds the entry %s a mark' % name, b8._trail_pch(t) and '#define REX_PF_TRAIL2(ea1, ea2, site, ...) rex_pf_trail2_(' in t.s and t.s.count('#define REX_PF_TRAIL(ea') == 2)
check('and at a vector', '\tREX_PF_TRAIL((r11.u32) & ~0xF, 0x82000100u, 1);' in pa.one(VEC, rules('82000100 trail 1\n'), set(), False))
FAN = rules('82000010 fan 0 100 1500\n82000010 trail\n8200000C trail\n82000108 fan -8 64\n')
fan = pa.one(TEXT, FAN, set(), False)
check('a fan after its load, a trail in front of it, whichever the rules name first', '\n\tREX_PF_TRAIL(r31.u32 + 1500, 0x82000010u, 0);\n\tr31.u64 = REX_LOAD_D_U32(r31.u32, 1500);\n\tREX_PF_FAN(r31.u32, 0x82000010u, 0, 100, 1500);\n' in fan)
check('taken out again', pa.one(fan, {}, set(), True) == TEXT)
B = pa.block(FAN)
check('the table, by address, and the helper is wanted', '  REX_PF_FAN_AT(0x82000010u, 0, 100, 1500) \\\n  REX_PF_FAN_AT(0x82000108u, -8, 64)\n' in B and 'REX_PF_HAS_TRAIL 1' in B and '#define REX_PF_SITE_82000010(p) REX_PF_FAN((p), 0x82000010u, 0, 100, 1500)\n' in B)
for name, text in (('16 lines', '82000010 fan ' + ' '.join(str(64 * i) for i in range(16))), ('15 lines that are 16 where the object starts late', '82000010 fan ' + ' '.join(str(64 * i) for i in range(15)) + ' 950'),
                   ('a place too far away', '82000010 fan 8200'), ('an offset for the L2', '82000010 fan 64f'), ('two at one load', '82000010 fan 0\n82000010 fan 64'),
                   ('16 fans', '\n'.join('820000%02X fan 0' % (4 * i) for i in range(16)))):
    with tempfile.TemporaryDirectory() as tmp:
        open(os.path.join(tmp, 'r.txt'), 'w').write(text + '\n')
        try:
            pa.load_rules(os.path.join(tmp, 'r.txt'))
            check('refused: ' + name, False)
        except SystemExit:
            check('refused: ' + name, True)
with tempfile.TemporaryDirectory() as tmp:
    table = B[B.index('#define REX_PF_FANS'):]
    open(os.path.join(tmp, 'f.cpp'), 'w').write('''#include <rex/trail.h>
#include <array>
#include <iterator>
#include <cstdio>
typedef uint32_t u32;
''' + table[:table.index('#endif')] + '''
static constexpr auto rows = [] {
  constexpr int at[][61] = {
#define REX_PF_FAN_AT(site, ...) {int(std::size({__VA_ARGS__})), __VA_ARGS__},
      REX_PF_FANS
#undef REX_PF_FAN_AT
  };
  std::array<rex::trail::Fan, 4 * std::size(at)> r{};
  for (size_t k = 0; k < std::size(at); ++k)
    if (!rex::trail::FanRows(&at[k][1], uint32_t(at[k][0]), &r[4 * k])) throw 1;
  return r;
}();
static_assert(rows.size() == 8 && rex_pf_fan_(0x82000010u) == 0 && rex_pf_fan_(0x82000108u) == 1);
#define ENTRY(p, site) ((u32)(p) >> 6 | (1 + 4 * rex_pf_fan_(site) + ((u32)(p) >> 4 & 3)) << 26)
int main() {
  int bad = 0;
  for (u32 p = 0xA0000000u; p < 0xA0001000u; p += 4) {
    const u32 e = ENTRY(p, 0x82000010u), f = ENTRY(p, 0x82000108u);
    bad += e != rex::trail::FanEntry(p, 0) || f != rex::trail::FanEntry(p, 1);
    const u32 q = p & ~15u;
    for (const int o : {0, 100, 1500}) {
      bool there = false;
      for (int k = 0; k < rows[(e >> 26) - 1].count; ++k) there |= (e & rex::trail::kLine) + u32(rows[(e >> 26) - 1].line[k]) == (q + u32(o)) >> 6;
      bad += !there;
    }
    for (const int o : {-8, 64}) {
      bool there = false;
      for (int k = 0; k < rows[(f >> 26) - 1].count; ++k) there |= (f & rex::trail::kLine) + u32(rows[(f >> 26) - 1].line[k]) == (q + u32(o)) >> 6;
      bad += !there;
    }
  }
  std::printf("%d wrong\\n", bad);
  return bad != 0;
}
''')
    env = dict(os.environ, PATH=os.path.dirname(CLANG) + ';' + os.environ['PATH'])
    r = subprocess.run([CLANG, '-std=c++23', '-O2', '-static', '-I', os.path.join(ROOT, 'sdk', 'include'), os.path.join(tmp, 'f.cpp'), '-o', os.path.join(tmp, 'f.exe')], capture_output=True, text=True, env=env)
    check('the table compiles with rex/trail.h', r.returncode == 0 or print(r.stderr[:2000]))
    if not r.returncode:
        r = subprocess.run([os.path.join(tmp, 'f.exe')], capture_output=True, text=True, env=env)
        check('a statement\'s entry is the follower\'s, and its lines are the object\'s places', r.returncode == 0)
F = pa.one(TEXT, rules('8200000C trail\n'), set(), False).split('\n')
check('a trail at a float', F[F.index('\tf0.f64 = double(REX_LOAD_D_F32(r9.u32, 0));') - 1] == '\tREX_PF_TRAIL(r9.u32 + 0, 0x8200000Cu, 0);')
# --retune: two rules of a kind at one load keep their own numbers, the same load in a copy gets both again, one that is gone goes
with tempfile.TemporaryDirectory() as tmp:
    os.makedirs(os.path.join(tmp, 'hot'))
    two = pa.one(TEXT, rules('82000010 ahead 64\n82000010 ahead 128\n8200000C trail\n'), set(), False)
    for f in ('x_pch.h', 'x_recomp.0.cpp', os.path.join('hot', 'n_82000000.h')):
        open(os.path.join(tmp, f), 'w', newline='').write('' if f == 'x_pch.h' else two + (two if 'hot' in f else ''))
    pa.retune(tmp, rules('82000010 ahead 192\n82000010 ahead 256\n8200000C trail\n'))
    got = [re.findall(r'REX_PF_(\w+)\([^;]*?, (-?\d+)\);', open(os.path.join(tmp, f)).read()) for f in ('x_recomp.0.cpp', os.path.join('hot', 'n_82000000.h'))]
    one_ = [('TRAIL', '0'), ('AHEAD', '192'), ('AHEAD', '256')]
    was = open(os.path.join(tmp, 'x_recomp.0.cpp')).read()
    pa.retune(tmp, rules('82000010 ahead 192\n82000010 ahead 256\n8200000C trail 1\n'))
    mark = open(os.path.join(tmp, 'x_recomp.0.cpp')).read()
    pa.retune(tmp, rules('82000010 ahead 192\n82000010 ahead 256\n8200000C trail\n'))
    check('--retune: a trail on trial and back', 'REX_PF_TRAIL(r9.u32 + 0, 0x8200000Cu, 1);' in mark and mark.count('REX_PF_TRAIL') == was.count('REX_PF_TRAIL') and
          open(os.path.join(tmp, 'x_recomp.0.cpp')).read() == was)
    check('retune: two of a kind at one load', got == [one_, one_ * 2])
    pa.retune(tmp, rules('82000010 ahead 320\n8200000C trail\n'))
    check('retune: one of the two gone', re.findall(r'AHEAD\([^;]*?, (-?\d+)\);', open(os.path.join(tmp, 'x_recomp.0.cpp')).read()) == ['320'])
L2 = pa.one(TEXT.replace('r9.', 'll_r9.'), rules('82000008 lines 64\n'), set(), False)
check('a load into a loop local', 'REX_PF_LINES(ll_r9.u32, 0x82000008u, 64);' in L2)
check('a rule at anything but a 32-bit integer load is left out', 0x8200000C not in done and len(done) == 3)
check('restored to the byte', pa.one(out, {}, set(), True) == TEXT)
L = pa.one(TEXT, rules('82000010 array 4 0\n'), set(), False).split('\n')
check('an array whose load overwrites its own address: in front of it',
      L[L.index('\tr31.u64 = REX_LOAD_D_U32(r31.u32, 1500);') - 1] == '\tREX_PF_ARRAY(r31.u32 + 1500, 0x82000010u, 4, 0);')
with tempfile.TemporaryDirectory() as d:
    open(os.path.join(d, 'a_recomp.0.cpp'), 'w', newline='\n').write(out)
    os.mkdir(os.path.join(d, 'hot'))
    open(os.path.join(d, 'hot', 'n_82000000.h'), 'w', newline='\n').write('\tREX_PF_LINES(l_r31.u32, 0x82000010u, 1840, -1840);\n\tREX_PF_ARRAY(ll_r10.u32 + r11.u32, 0x82000008u, 8, 0, 64);\n')
    open(os.path.join(d, 'a_pch.h'), 'w', newline='\n').write('before\n' + pa.block(rules('82000004 lines 64\n')) + 'after\n')
    pa.retune(d, rules('82000010 lines 5 6 7\n82000004 lines 1\n82000010 list 1500 9\n'))
    t = open(os.path.join(d, 'a_recomp.0.cpp')).read() + open(os.path.join(d, 'hot', 'n_82000000.h')).read()
    check('retuned in processed code, the copies too; a rule gone takes its statements along',
          t.count('0x82000010u, 5, 6, 7);') == 2 and '0x82000004u, 1);' in t and '0x82000010u, 1500, 9);' in t and 'ARRAY' not in t)
    p = open(os.path.join(d, 'a_pch.h')).read()
    check('the rules for the hand natives, in their place in the pch', p.startswith('before\n') and p.endswith('after\n') and
          '#define REX_PF_SITE_82000004(p) REX_PF_LINES((p), 0x82000004u, 1)\n' in p and p.count(pa.MARKER) == 1 and
          '#define REX_PF_SITE_82000010(p) REX_PF_LINES((p), 0x82000010u, 5, 6, 7)\n' in p)
L = pa.one(TEXT, rules('82000008 array 8 36\n82000008 via 4 36 0 64\n'), set(), False).split('\n')
i = L.index('\tr9.u64 = REX_LOAD_U32(r10.u32 + r11.u32);')
check('an array and what its entry points to, both in front', L[i - 2:i] == ['\tREX_PF_ARRAY(r10.u32 + r11.u32, 0x82000008u, 8, 36);',
                                                                             '\tREX_PF_VIA(r10.u32 + r11.u32, 0x82000008u, 4, 36, 0, 64);'])
check('restored to the byte, the via too', pa.one('\n'.join(L), {}, set(), True) == TEXT)
L = pa.one(TEXT, rules('82000008 ahead 128\n8200000C ahead 64 -64f\n'), set(), False).split('\n')
check('a walk: in front of any plain load, with its address', '\tREX_PF_AHEAD(r10.u32 + r11.u32, 0x82000008u, 128);' == L[L.index('\tr9.u64 = REX_LOAD_U32(r10.u32 + r11.u32);') - 1] and
      '\tREX_PF_AHEAD(r9.u32 + 0, 0x8200000Cu, 64, REX_PF_FAR - 64);' == L[L.index('\tf0.f64 = double(REX_LOAD_D_F32(r9.u32, 0));') - 1])
check('restored to the byte, the walk too', pa.one('\n'.join(L), {}, set(), True) == TEXT)
# port 1287 (found by the memory round's agent MH): RUN was missing in both patterns, so a second run of post_codegen.py on the same
# tree doubled the run-ahead's posts, and --restore left them in
L = pa.one(TEXT, rules('82000008 run 4 8 2 1 64\n'), set(), False)
check('the run-ahead\'s post is there, and restored to the byte', L.count('REX_PF_RUN(') == 1 and pa.one(L, {}, set(), True) == TEXT)
check('a second run gives the same text', pa.one(L, rules('82000008 run 4 8 2 1 64\n'), set(), False) == L)
kinds = {m for m in re.findall(r'^#define REX_PF_([A-Z][A-Z0-9]*)\((?:[^)]*\bsite\b|[^)]*\bat\b)', pa.block(rules('82000008 lines 64\n')), re.M)}
check('every macro of the block with a rule\'s address is one of ours: %s' % ' '.join(sorted(kinds)),
      len(kinds) > 8 and all(pa.OURS.match('\tREX_PF_%s(r1.u32, 0x82000008u, 0);' % k) and pa.TUNE.match('\tREX_PF_%s(r1.u32, 0x82000008u, 0);' % k) for k in kinds))
L = pa.one(TEXT, rules('82000010 lines 64 1840f -128f\n'), set(), False)
check('lines into the L2 only', 'REX_PF_LINES(r31.u32, 0x82000010u, 64, REX_PF_FAR + 1840, REX_PF_FAR - 128);' in L and pa.one(L, {}, set(), True) == TEXT)
L = pa.one(TEXT, rules('82000008 path2 4 12 20 0 64f\n82000008 path3 4 12 20 4 16\n'), set(), False)
check('paths, in front of the load', 'REX_PF_PATH2(r10.u32 + r11.u32, 0x82000008u, 4, 12, 20, 0, REX_PF_FAR + 64);' in L and 'REX_PF_PATH3(r10.u32 + r11.u32, 0x82000008u, 4, 12, 20, 4, 16);' in L and
      pa.one(L, {}, set(), True) == TEXT)
L = pa.one(TEXT, rules('82000004 log 2 11 0 64\n82000008 log 16 10 0f\n'), set(), False)
M = L.split('\n')
check('a log, behind its load', M[M.index('\tr11.u64 = REX_LOAD_D_U32(r31.u32, 16);') + 1] == '\tREX_PF_LOG(r11.u32, 0x82000004u, 2, 11, 0, 64);' and
      'REX_PF_LOG(r9.u32, 0x82000008u, 16, 10, REX_PF_FAR + 0);' in L and pa.one(L, {}, set(), True) == TEXT)
L = pa.one(TEXT, rules('82000004 logat 2 11 0\n8200000C logat 4 9 0f\n'), set(), False)
M = L.split('\n')
check('a log of addresses, in front of any plain load', M[M.index('\tr11.u64 = REX_LOAD_D_U32(r31.u32, 16);') - 1] == '\tREX_PF_LOGAT(r31.u32 + 16, 0x82000004u, 2, 11, 0);' and
      M[M.index('\tf0.f64 = double(REX_LOAD_D_F32(r9.u32, 0));') - 1] == '\tREX_PF_LOGAT(r9.u32 + 0, 0x8200000Cu, 4, 9, REX_PF_FAR + 0);' and pa.one(L, {}, set(), True) == TEXT)
# port 1520: the lines behind an argument, asked for as the function begins
HEAD = 'DEFINE_REX_FUNC(sub_82000000) {\n\tPPCRegister r31{};\n'
E = rules('82000000 entry 3 1788 64f\n82000000 entry 5 -16\n82000004 lines 64\n')
done = set()
L = pa.one(TEXT, E, done, False)
check('an entry: behind the declarations, in front of the first instruction, a register after the other', L.startswith(
    HEAD + '\tREX_PF_ENTRY(ctx.r3.u32, 0x82000000u, 3, 1788, REX_PF_FAR + 64);\n\tREX_PF_ENTRY(ctx.r5.u32, 0x82000000u, 5, -16);\n\t// mr r31,r3\n'))
check('an entry leaves the other rules where they were', L.count('\tREX_PF_') == 3 and 'REX_PF_LINES(r11.u32, 0x82000004u, 64);' in L and done == pa.wanted(E) == {~0x82000000, 0x82000004})
check('an entry: restored to the byte, and a second run gives the same text', pa.one(L, {}, set(), True) == TEXT and pa.one(L, E, set(), False) == L)
LOOP = TEXT.replace('\t// mr r31,r3\n\tr31.u64 = ctx.r3.u64;\nloc_82000004:\n', 'loc_82000000:\n')
L = pa.one(LOOP, rules('82000000 entry 3 0\n82000000 lines 64\n'), set(), False)
check('an entry stands in front of a label at the first instruction: a loop does not ask again', LOOP != TEXT and
      L.startswith(HEAD + '\tREX_PF_ENTRY(ctx.r3.u32, 0x82000000u, 3, 0);\nloc_82000000:\n') and 'REX_PF_LINES(r11.u32, 0x82000000u, 64);' in L)
done = set()
check('an entry of a function that is not there is not counted as placed', pa.one(TEXT, rules('82000100 entry 3 0\n'), done, False) == TEXT and not done)
check('an entry makes no macro for the hand natives, and hides none', 'REX_PF_SITE_82000000(p) REX_PF_LINES((p), 0x82000000u, 64)' in pa.block(rules('82000000 entry 3 0\n82000000 lines 64\n')) and
      'REX_PF_SITE_' not in pa.block(rules('82000000 entry 3 0\n')))
for wrong in ('82000000 entry 1 0', '82000000 entry 11 0', '82000000 entry 3', '82000000 entry 3f 0', '82000000 entry 3 0\n82000000 entry 3 64', '82000000 entry 3 65536'):
    try:
        rules(wrong)
        check('refused: ' + wrong, False)
    except SystemExit:
        check('refused: ' + wrong.replace('\n', ' and '), True)
with tempfile.TemporaryDirectory() as tmp:
    os.makedirs(os.path.join(tmp, 'hot'))
    three = pa.one(TEXT, rules('82000000 entry 3 0\n82000000 entry 4 64\n82000000 entry 5 128\n'), set(), False)
    for f in ('x_pch.h', 'x_recomp.0.cpp', os.path.join('hot', 'n_82000000.h')):
        open(os.path.join(tmp, f), 'w', newline='').write('' if f == 'x_pch.h' else three.replace('ctx.r', 'l_r') if 'hot' in f else three)
    pa.retune(tmp, rules('82000000 entry 5 256f\n82000000 entry 3 -64\n'))
    got = [re.findall(r'REX_PF_ENTRY\((.*)\);', open(os.path.join(tmp, f)).read()) for f in ('x_recomp.0.cpp', os.path.join('hot', 'n_82000000.h'))]
    check('an entry is retuned by its register, not by its turn, in the copies too; one that is gone goes', got == [
        ['ctx.r3.u32, 0x82000000u, 3, -64', 'ctx.r5.u32, 0x82000000u, 5, REX_PF_FAR + 256'], ['l_r3.u32, 0x82000000u, 3, -64', 'l_r5.u32, 0x82000000u, 5, REX_PF_FAR + 256']])
err, sys.stderr = sys.stderr, io.StringIO()
some, told, sys.stderr = pa.at_loads(rules('82000000 entry 3 0\n82000000 lines 64\n82000100 entry 4 8\n'), 'x'), sys.stderr.getvalue, err
check('the tools with a replay get no entry rule, also where its function begins with a load that has another, and are told', some == {0x82000000: [('lines', [64])]} and '2 `entry` rules' in told())
with tempfile.TemporaryDirectory() as tmp:
    f, g = os.path.join(tmp, 'a.txt'), os.path.join(tmp, 'b.txt')
    open(f, 'w').write('# 82000000 entry 9 9\n82000000 entry 3 0    # why\n82000000 lines 64\n82000000 entry 4 8\n82000010 entry 3 16')
    open(g, 'w').write('82000000 entry 3 64\n82000010 lines 16\n')
    check("a file written anew keeps the entry lines as they stand, but not the ones another file has", pa.entry_lines(f) == ['82000000 entry 3 0    # why\n', '82000000 entry 4 8\n', '82000010 entry 3 16\n'] and
          pa.entry_lines(f, g) == ['82000000 entry 4 8\n', '82000010 entry 3 16\n'])
# port 1857: a place of its own inside a hand native, which runs instead of its function's loads
N = rules('82000000 native 0 1492 64f\n82000000 native 3 -16\n82000004 lines 64\n82000000 lines 8\n')
done = set()
L = pa.one(TEXT, N, done, False)
check('a native place: no statement in the generated code, the other rules as ever, nothing missed',
      L == pa.one(TEXT, rules('82000004 lines 64\n82000000 lines 8\n'), set(), False) and 'native' not in L.lower() and done == {0x82000004} and pa.wanted(N) == {0x82000000, 0x82000004})
t = pa.block(N)
check('a native place: its lines in the pch, each place once, and no address macro of its own', t.count('struct RexPfNative<0x82000000u, ') == 2 and
      'struct RexPfNative<0x82000000u, 0> {' in t and '{ REX_PF_IF_(0x82000000u, (rex_pf_held_(base, p, 1492, held...), rex_pf_held_(base, p, REX_PF_FAR + 64, held...))); }' in t and '{ REX_PF_IF_(0x82000000u, (rex_pf_held_(base, p, -16, held...))); }' in t and
      '#define REX_PF_SITE_82000000(p) REX_PF_LINES((p), 0x82000000u, 8)' in t and 'struct RexPfNative<0x' not in pa.block(rules('82000004 lines 64\n')))
with tempfile.TemporaryDirectory() as tmp:
    open(os.path.join(tmp, 'natives.h'), 'w').write('  REX_PF_NATIVE(0x82000000u, 3, next);\n')
    check('a native place that no native asks at is named', pa.no_native(N, tmp) == [(0x82000000, 0)] and pa.no_native(rules('82000000 lines 8\n'), tmp) == [])
    f = os.path.join(tmp, 'a.txt')
    open(f, 'w').write('82000000 native 3 0    # why\n82000000 entry 3 0\n82000000 lines 64\n82000000 native 4 8\n')
    open(f + '2', 'w').write('82000000 native 3 64\n')
    check('a file written anew keeps the native lines too; an entry and a native place of one number are two rules', pa.entry_lines(f) == [
        '82000000 native 3 0    # why\n', '82000000 entry 3 0\n', '82000000 native 4 8\n'] and pa.entry_lines(f, f + '2') == ['82000000 entry 3 0\n', '82000000 native 4 8\n'])
err, sys.stderr = sys.stderr, io.StringIO()
some, told, sys.stderr = pa.at_loads(N, 'x'), sys.stderr.getvalue, err
check('the tools with a replay get no native place, and are told', some == {0x82000004: [('lines', [64])], 0x82000000: [('lines', [8])]} and '2 `native` rules' in told() and 'entry' not in told())
for wrong in ('82000000 native 16 0', '82000000 native -1 0', '82000000 native 3', '82000000 native 3f 0', '82000000 native 3 0\n82000000 native 3 64'):
    try:
        rules(wrong)
        check('refused: ' + wrong, False)
    except SystemExit:
        check('refused: ' + wrong.replace('\n', ' and '), True)
with tempfile.TemporaryDirectory() as tmp:
    f = os.path.join(tmp, 'x_recomp.0.cpp')
    text = pa.one(TEXT, rules('82000004 lines 64\n'), set(), False, {(0x82000004, 'lines', (64,)): 11})
    open(f, 'w', newline='').write(text)
    try:
        pa.retune(tmp, rules('82000004 lines 128\n'))
        check('--retune refuses code with single rules under a group, and leaves it alone', False)
    except SystemExit:
        check('--retune refuses code with single rules under a group, and leaves it alone', 'REX_PF_WHEN(11, ' in text and open(f, newline='').read() == text and os.listdir(tmp) == ['x_recomp.0.cpp'])
t = pa.block(rules('82000004 log 2 11 0\n82000004 lines 64\n'))
check('it is in the pch, only where rules are on', '#if defined(RENUT_PREFETCH_AHEAD)\ninline constinit RexPfLog<11> rex_pf_log_0x82000004u;\n#endif\n' in t)
# pgr4-nx: a word that a base is added to before it is an address
SUMS = '''DEFINE_REX_FUNC(sub_82001000) {
loc_82001000:
\t// lwz r11,20(r29)
\tr11.u64 = REX_LOAD_D_U32(r29.u32, 20);
\t// lwz r10,0(r28)
\tctx.r10.u64 = REX_LOAD_D_U32(r28.u32, 0);
\t// add r3,r11,r10
\tctx.r3.u64 = r11.u64 + ctx.r10.u64;
\t// lwz r11,4(r3)
\tr11.u64 = REX_LOAD_D_U32(ctx.r3.u32, 4);
\t// lwz r9,8(r28)
\tctx.r9.u64 = REX_LOAD_D_U32(r28.u32, 8);
\t// rlwinm r9,r9,4,0,27
\tctx.r9.u64 = __builtin_rotateleft64(ctx.r9.u32 | (ctx.r9.u64 << 32), 4) & 0xFFFFFFF0;
\t// add r8,r9,r30
\tctx.r8.u64 = ctx.r9.u64 + r30.u64;
\t// stfs f0,12(r8)
\tREX_STORE_D_F32(ctx.r8.u32, 12, f0.f64);
\t// lwz r7,0(r28)
\tctx.r7.u64 = REX_LOAD_D_U32(r28.u32, 0);
\t// lwz r6,4(r28)
\tctx.r6.u64 = REX_LOAD_D_U32(r28.u32, 4);
\t// mr r6,r5
\tctx.r6.u64 = ctx.r5.u64;
\t// add r4,r6,r7
\tctx.r4.u64 = ctx.r6.u64 + ctx.r7.u64;
\t// lwz r4,0(r4)
\tctx.r4.u64 = REX_LOAD_D_U32(ctx.r4.u32, 0);
\t// lwz r7,0(r28)
\tctx.r7.u64 = REX_LOAD_D_U32(r28.u32, 0);
\t// bl 0x82002000
\tsub_82002000(ctx, base);
\t// add r4,r6,r7
\tctx.r4.u64 = ctx.r6.u64 + ctx.r7.u64;
\t// lwz r4,0(r4)
\tctx.r4.u64 = REX_LOAD_D_U32(ctx.r4.u32, 0);
}
'''
found = pa.relative(SUMS.split('\n'))
check('sums: the word, where its address is used, the shift, the base', found == {0x82001004: (0x8200100C, 4, 0, 'r11'), 0x82001010: (0x8200101C, 12, 4, 'r30')})
check('sums: none whose base changes on the way, none over a call', 0x82001020 not in found and 0x82001024 not in found and 0x82001034 not in found)
KEEP = SUMS.split('\tbl')[0].split('\t// lwz r9,8(r28)')[0]
for name, more in (('an access that moves the base', '\t// lwzu r6,4(r11)\n\tr6.u64 = 0;\n'), ('a store that moves the base', '\t// stwux r6,r11,r5\n\tr6.u64 = 0;\n'),
                   ('the base written under its C++ name', '\tr11.u64 = ctx.r11.u64;\n')):
    T = KEEP.replace('\t// add r3,r11,r10\n', more + '\t// add r3,r11,r10\n')
    check('sums: none over ' + name, T != KEEP and pa.relative(KEEP.split('\n')) != {} and pa.relative(T.split('\n')) == {})
T = KEEP.replace('\t// lwz r11,4(r3)\n', '\t// lwzu r6,4(r3)\n\tr6.u64 = 0;\n\t// lwz r11,4(r3)\n')
check('sums: not the second access, after the sum has moved', pa.relative(T.split('\n')) == {})
done = set()
check('a word without a sum gets nothing and is named', pa.one(SUMS, rules('82001020 rel 8 0\n'), done, False) == SUMS and not done)
done = set()
L = pa.one(SUMS, rules('82001004 rel 8 16f 64\n82001010 rel -4 0\n82001020 rel 8 0\n'), done, False)
M = L.split('\n')
check('a sum: in front of the load, with its base', M[M.index('\tctx.r10.u64 = REX_LOAD_D_U32(r28.u32, 0);') - 1] == '\tREX_PF_REL(r28.u32 + 0, r11.u32, 0, 0x82001004u, 8, REX_PF_FAR + 16, 64);' and
      M[M.index('\tctx.r9.u64 = REX_LOAD_D_U32(r28.u32, 8);') - 1] == '\tREX_PF_REL(r28.u32 + 8, r30.u32, 4, 0x82001010u, -4, 0);' and
      done == {0x82001004, 0x82001010} and L.count('REX_PF_REL(') == 2 and pa.one(L, {}, set(), True) == SUMS)
M = pa.TUNE.match('\tREX_PF_REL(r28.u32 + 0, r11.u32, 0, 0x82001004u, 8, REX_PF_FAR + 16, 64);')
check('a sum can be retuned', M and M.group(2) == 'REL' and M.group(3) == '82001004')
for wrong in ('82000004 log 17 10 0', '82000004 log 0 10 0', '82000004 log 2 17 0', '82000004 log 2 5 0', '82000004 log 2 10', '82000004 log 2f 10 0', '82000004 log 2 10 0\n82000004 log 1 10 0', '82000004 log 2 10 0\n82000004 logat 1 10 0', '82000004 path2 4 12 20', '82000004 array 8f 64', '82000004 lines 64g', '82000004 via 4 36', '82000004 line 64', '82000004 lines', 'zz lines 4', '82000004 jump 2 12 0', '82000004 list 1500', '82000004 lines 70000'):
    try:
        rules(wrong)
        check('refused: ' + wrong, False)
    except SystemExit:
        check('refused: ' + wrong.replace('\n', ' and '), True)

TEST = '''
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <vector>
#include <sys/mman.h>
typedef uint64_t u64; typedef uint32_t u32; typedef uint8_t u8;
static long g_pf = 0; static std::vector<uint64_t> g_at; static std::vector<int> g_to;
static const uint8_t* g_base;
#define __builtin_prefetch(p, w, to) (++g_pf, g_at.push_back((const uint8_t*)(p) - g_base), g_to.push_back(to))
#define REX_RAW_ADDR(x) (base + (u32)(x))
#define REX_LOAD_U32(ea) __builtin_bswap32(*(const volatile u32*)REX_RAW_ADDR(ea))
#define RENUT_PREFETCH_AHEAD 1
#define REX_PF_PEEK_PLAIN 1
%s
int main() { return Main(); }
'''
CODE = pa.block(rules('82000004 lines 64 128\n82000010 log 2 8 0 64\n82000014 log 1 6 0\n82000000 native 2 192 1840f\n')) + '''
static void Put(uint8_t* base, u32 a, u32 v) { v = __builtin_bswap32(v); std::memcpy(base + a, &v, 4); }
static int Main() {
  int bad = 0;
  auto expect = [&](const char* what, bool ok) { std::printf("%-66s %s\\\\n", what, ok ? "ok" : "WRONG"); bad += !ok; };
  uint8_t* base = GuestSpace();      // 4 GB of addresses, two pages of them there: 0xA0000000 and 0x40000000
  g_base = base;
  const u32 P = 0xA0000000u;
  REX_PF_LINES(P, 1u, 64, 1840, -128);
  expect("lines: three prefetches where asked", g_at == std::vector<uint64_t>({P + 64ull, P + 1840ull, P - 128ull}));
  g_at.clear();
  g_to.clear();
  REX_PF_LINES(P, 1u, 64, REX_PF_FAR + 1840, REX_PF_FAR - 128);
  expect("lines: the L1, the L2, the L2", g_at == std::vector<uint64_t>({P + 64ull, P + 1840ull, P - 128ull}) && g_to == std::vector<int>({3, 2, 2}));
  g_at.clear();
  g_to.clear();
  REX_PF_NATIVE(0x82000000u, 2, P);
  expect("a native place asks for its rule's lines behind its object", g_at == std::vector<uint64_t>({P + 192ull, P + 1840ull}) && g_to == std::vector<int>({3, 2}));
  float made = 1.0f, used = 2.0f;
  REX_PF_NATIVE(0x82000000u, 2, P, made, used);
  expect("the same with the two values that hold it in its place, which stay", g_at == std::vector<uint64_t>({P + 192ull, P + 1840ull, P + 192ull, P + 1840ull}) && made == 1.0f && used == 2.0f);
  g_at.resize(2);
  REX_PF_NATIVE(0x82000000u, 1, P);
  REX_PF_NATIVE(0x82000004u, 2, P, made, used);
  expect("a place without a rule asks for nothing", g_at.size() == 2);
  g_at.clear();
  g_to.clear();
  REX_PF_ENTRY(P, 1u, 3, 64, REX_PF_FAR + 1840);
  expect("an entry asks for its offsets, not for its register's number", g_at == std::vector<uint64_t>({P + 64ull, P + 1840ull}) && g_to == std::vector<int>({3, 2}));
  g_at.clear();
  {                                          // what came after: written down in one round, told in the next ones
    std::vector<u32> way(97);
    for (u32 k = 0; k < 97; ++k) way[k] = 0x40000000u + 64 * ((k * k * 7 + 3 * k) % 89);     // many come twice
    long right = 0, told = 0;
    const auto round = [&](const std::vector<u32>& now, bool count) {
      for (size_t k = 0; k < now.size(); ++k) {
        g_at.clear();
        REX_PF_LOG(now[k], 0x82000010u, 2, 8, 0, 64);
        if (count && k + 2 < now.size()) ++told, right += g_at.size() == 2 && g_at[0] == now[k + 2] && g_at[1] == g_at[0] + 64;
      }
    };
    round(way, false);
    round(way, true);
    expect("log: the second round told, two visits ahead", told == 95 && right >= 85);       // its place is found within eight visits
    for (int k = 0; k < 20; ++k) round(way, false);
    right = told = 0;
    round(way, true);
    expect("log: and round after round, across its end", right == 95);
    std::vector<u32> less = way;
    less.erase(less.begin() + 40, less.begin() + 43);              // three objects gone, one new, then half a round left out
    less.insert(less.begin() + 60, 0x40008000u);
    right = told = 0;
    round(less, true);
    expect("log: three gone and a new one: most of the rest told", right >= 85);
    round(way, false);
    round(std::vector<u32>(way.begin() + 48, way.end()), false);
    right = told = 0;
    round(way, true);
    std::printf("  (%ld of 95 right)\\n", right);
    expect("log: found again after half a round was left out", right >= 70);
    for (u32 i = 0, x = 1; i < 400000; ++i) {                      // whatever comes: no place outside the log (the sanitizer looks)
      x = x * 1664525u + 1013904223u;
      REX_PF_LOG(i & 1 ? x : x >> 28, 0x82000014u, 1, 6, 0);
    }
    rex_pf_log_0x82000014u.w = 5, rex_pf_log_0x82000014u.r = 0xFFFFFFF0u;      // as two threads at once could leave it
    for (u32 i = 0; i < 200; ++i) REX_PF_LOG(way[i % 97], 0x82000014u, 1, 6, 0);
    expect("log: any pointers, any state", rex_pf_log_0x82000014u.w == 205);
    g_at.clear();
  }
  Put(base, P + 16, 0x40001000u);
  REX_PF_SITE_82000004(P);
  expect("a rule's own macro", g_at == std::vector<uint64_t>({P + 64ull, P + 128ull}));
  g_at.clear();
  REX_PF_LIST(P, 1u, 16, 0, 64);
  expect("list: the next node's lines", g_at == std::vector<uint64_t>({0x40001000ull, 0x40001040ull}));
  g_at.clear();
  REX_PF_LIST(0x50000000u, 1u, 16, 0);       // not there: reading its link would fault
  REX_PF_LIST(0u, 1u, 16, 0);
  REX_PF_LIST(0xFFE2C3A0u, 1u, 16, 0);       // behind the last physical view's end: never there
  REX_PF_LIST(0xFFD00000u, 1u, 16, 0);
  REX_PF_LIST(P + 2, 1u, 16, 0);             // no object lies there
  expect("list: no link read outside the physical ranges, or off a word", g_at.empty());
  Put(base, P + 8, 0x40002000u);
  REX_PF_ARRAY(P, 1u, 8, 0);
  expect("array: the entry further on", g_at == std::vector<uint64_t>({0x40002000ull}));
  g_at.clear();
  REX_PF_ARRAY(P + 0xFFC, 1u, 8, 0);         // the entry lies on the next page, which is not there
  REX_PF_ARRAY(P, 1u, (u32)-4, 0);
  expect("array: nothing read off the page", g_at.empty());
  Put(base, P + 8, 0x120u);                  // pgr4-nx: a word that is none before its base is added
  REX_PF_REL(P, 0x40002000u, 0, 1u, 8, 0, 64);
  REX_PF_REL(P, 0x40002000u, 4, 1u, 8, 4);
  REX_PF_REL(P + 0xFFC, 0x40002000u, 0, 1u, 8, 0);
  expect("rel: base and word, shifted; nothing read off the page", g_at == std::vector<uint64_t>({0x40002120ull, 0x40002160ull, 0x40003204ull}));
  g_at.clear();
  Put(base, P + 8, P + 0x100);
  Put(base, P + 0x124, 0x40003000u);
  REX_PF_VIA(P, 1u, 8, 0x24, 0, 64);
  expect("via: what the next entry's field points to", g_at == std::vector<uint64_t>({0x40003000ull, 0x40003040ull}));
  g_at.clear();
  Put(base, P + 8, 0x50000000u);              // an entry that is not there, and one past the page
  REX_PF_VIA(P, 1u, 8, 0x24, 0);
  Put(base, P + 8, 0xFFE2C3A2u);              // what build B7 met (2026-12-13)
  REX_PF_VIA(P, 1u, 8, 28, 12);
  REX_PF_VIA(P + 0xFFC, 1u, 8, 0x24, 0);
  expect("via: nothing read that may not be there", g_at.empty());
  Put(base, P + 8, P + 0x100);                // the entry, its pointer at 12, that one's at 20, that one's at 4
  Put(base, P + 0x10C, P + 0x200);
  Put(base, P + 0x214, P + 0x300);
  Put(base, P + 0x304, 0x40004000u);
  REX_PF_PATH2(P, 1u, 8, 12, 20, 0, REX_PF_FAR + 64);
  expect("path2: two pointers along", g_at == std::vector<uint64_t>({P + 0x300ull, P + 0x340ull}));
  g_at.clear();
  REX_PF_PATH3(P, 1u, 8, 12, 20, 4, 16);
  expect("path3: three", g_at == std::vector<uint64_t>({0x40004010ull}));
  g_at.clear();
  Put(base, P + 0x10C, 0xFFE2C3A0u);          // a guess on the way that is none
  REX_PF_PATH2(P, 1u, 8, 12, 20, 0);
  REX_PF_PATH3(P, 1u, 8, 12, 20, 4, 0);
  expect("paths: they end where a pointer is none", g_at.empty());
  return bad;
}
'''
GUEST = '''
#undef __builtin_prefetch
static uint8_t* GuestSpace();
'''
with tempfile.TemporaryDirectory() as d:
    src = (TEST % '').replace('#include <sys/mman.h>\n', '#define WIN32_LEAN_AND_MEAN\n#define NOMINMAX\n#include <windows.h>\n')
    head, tail = src.split('int main()')
    guest = '''static uint8_t* GuestSpace() {
  uint8_t* b = (uint8_t*)VirtualAlloc(nullptr, 0x100000000ull, MEM_RESERVE, PAGE_NOACCESS);
  if (!b || !VirtualAlloc(b + 0xA0000000ull, 0x1000, MEM_COMMIT, PAGE_READWRITE) || !VirtualAlloc(b + 0x40000000ull, 0x1000, MEM_COMMIT, PAGE_READWRITE)) std::exit(9);
  return b;
}
'''
    open(os.path.join(d, 't.cpp'), 'w').write('#include <cstdlib>\n' + head + guest + CODE.replace('\\\\n', '\\n') + 'int main()' + tail)
    r = subprocess.run([CLANG, '-std=c++23', '-O2', '-Wno-builtin-macro-redefined', os.path.join(d, 't.cpp'), '-o', os.path.join(d, 't.exe')], capture_output=True, text=True)
    if r.returncode:
        print(r.stderr[:3000])
    check('the macros compile', r.returncode == 0)
    if r.returncode == 0:
        r = subprocess.run([os.path.join(d, 't.exe')], capture_output=True, text=True, env=dict(os.environ, PATH=os.path.dirname(CLANG) + ';' + os.environ['PATH']))
        print(r.stdout, end='')
        check('no fault, every case as expected', r.returncode == 0)
print('FAIL: ' + ', '.join(bad) if bad else 'PASS')
sys.exit(bool(bad))
