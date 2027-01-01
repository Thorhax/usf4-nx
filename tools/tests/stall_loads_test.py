#!/usr/bin/env python3
"""Port 1555. tools/stall_loads.py: which machine instructions are loads and at which offset, the reports of a profile, whose time stands at a load, and the whole tool on a small
binary, map, profile and generated file: small functions with every way a pointer comes about give the rules expected, those with a reason against one give none. The rules it wrote,
as statements of tools/prefetch_ahead.py, are then compiled and run on this PC over memory laid out as such a game's: what is read later was asked for in time, nothing else was,
and nothing outside the memory is read. --mutants: broken rules are found, and so are broken checks of the tool.
  python tools/tests/stall_loads_test.py"""
import os
import re
import struct
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, 'tools'))
import prefetch_ahead as pa  # noqa: E402
import stall_loads as sl  # noqa: E402

CLANG = 'C:/devkitPro/msys2/clang64/bin/clang++.exe'
bad = 0


def check(name, ok):
    global bad
    print('%-78s %s' % (name, 'ok' if ok else 'WRONG'))
    bad += not ok


for word, want, text in ((0xB9400840, 8, 'ldr w0,[x2,#8]'), (0xBD40303B, 48, 'ldr s27,[x1,#48]'), (0x3940C042, 48, 'ldrb w2,[x2,#48]'), (0x3CEF4836, None, 'ldr q22,[x1,w15,uxtw]'),
                         (0x294A2482, 80, 'ldp w2,w9,[x4,#80]'), (0xB85FC05A, -4, 'ldur w26,[x2,#-4]'), (0xAD40E55A, 16, 'ldp q26,q25,[x10,#16]'), (0x885F7DA1, 0, 'ldxr w1,[x13]'),
                         (0x3CC1047F, 0, 'ldr q31,[x3],#16'), (0xF9800020, False, 'prfm pldl1keep,[x1]'), (0xB9005440, False, 'str w0,[x2,#84]'), (0xF94067E4, False, 'ldr x4,[sp,#200]'),
                         (0x290A2482, False, 'stp w2,w9,[x4,#80]'), (0x910063FD, False, 'add x29,sp,#24'), (0x94000010, False, 'bl')):
    check('load: ' + text, sl.load(word) == want and type(sl.load(word)) is type(want))

PROFILE = '''==== 10.0 s | mode: normal | game 60.0 fps | CPU total 90% (400% = 4 cores) | x
-- thread 1 "Main XThread (F8000020)": CPU 90.00%
   99.0% pc image+0x1008 x90
==== 10.0 s | mode: normal | game 50.0 fps | CPU total 90% (400% = 4 cores) | x
-- thread 1 "Main XThread (F": CPU 50.00%
   60.0% pc image+0x1008 x6
   20.0% pc image+0x100c x2
   10.0% pc image+0x1010 x1
   10.0% pc image+0x2000 x1
-- callers of nothing
    9.0% pc image+0x1008 x9
-- thread 7 "renut render": CPU 10.00%
   60.0% pc image+0x3000 x6
==== 10.0 s | mode: normal | game 5.0 fps | CPU total 90% (400% = 4 cores) | x
-- thread 1 "Main XThread (F8000020)": CPU 90.00%
   99.0% pc image+0x1008 x90
'''
GEN = '''DEFINE_REX_FUNC(sub_82000100) {
\t// mflr r12
\tx
\t// lwz r11,8(r31)
\tx
loc_82000110:
\t// lwz r10,8(r11)
\tx
\t// stw r10,8(r11)
\tx
}
DEFINE_REX_FUNC(sub_82000200) {
\t// blr 
\tx
}
'''
W = sl.windows(PROFILE.splitlines(), 1)
check('reports: the first left out, the slow one too, the threads\' names cut, no callers', len(W) == 1 and W[0][:2] == (10.0, 50.0) and
      W[0][2] == [('Main XThread', 50.0, {0x1008: 6, 0x100C: 2, 0x1010: 1, 0x2000: 1}), ('renut render', 10.0, {0x3000: 6})])
with tempfile.TemporaryDirectory() as tmp:
    image = bytearray(0x4000)
    struct.pack_into('<5I', image, 0x1000, 0xD503201F, 0xD503201F, 0xB9400840, 0x5AC00800, 0xD503201F)      # nop, nop, ldr w0,[x2,#8], rev w0,w0, nop
    struct.pack_into('<I', image, 0x3000, 0xB9400840)
    files = {'a.nro': bytes(image), 'p.log': PROFILE.encode(), 'r.txt': b'82000200 lines 64\n', 'x_recomp.0.cpp': GEN.encode(), 'a.map':
             b' .text.hot.sub_82000100\n                0x0000000000001000       0x20 a.o\n .text.sub_82000200\n                0x0000000000002000       0x20 a.o\n'
             b' .text._ZN5renut4DrawEv\n                0x0000000000003000       0x20 a.o\n'}
    for f, t in files.items():
        open(os.path.join(tmp, f), 'wb').write(t)

    def run(rules='r.txt', *more):
        at = [os.path.join(tmp, f) for f in ('p.log', 'a.nro', 'a.map', rules)]
        return subprocess.run([sys.executable, os.path.join(ROOT, 'tools', 'stall_loads.py'), at[0], '--bin', at[1], '--map', at[2], '--rules', at[3], '--gen', tmp, '--from-report', '1',
                               *more], capture_output=True, text=True).stdout
    out = run()
    # 50 % of a core at 50 fps: 10,000 us a frame, ten samples; six at the load and two at its first use, one elsewhere in it, one in the function that has a rule
    check('the tool: time a frame, at loads and in all', '82000100   8000 us a frame at loads of  9000, Main XThread 9000\n' in out)
    check('the load, its offset, the game\'s loads with that offset (no store)', '8000.0 us (8 samples) at +8, offset 8: 82000104 lwz r11,8(r31); 82000110 lwz r10,8(r11)\n' in out)
    check('the port\'s own code is not the game\'s', 'Draw' not in out and '00003000' not in out)
    open(os.path.join(tmp, 'r2.txt'), 'w').write('82000110 lines 64\n')
    check('a function with a rule is left out, and there with --all', '82000100' not in run('r2.txt') and 'rules: 1' in run('r2.txt', '--all'))
    elf = b'\x7fELF' + bytes(0xFFFC) + bytes(image)
    open(os.path.join(tmp, 'a.nro'), 'wb').write(elf)
    check('an ELF in the place of the NRO', run() == out)

# Small functions of a game that is none, one for each way a pointer comes about and one for each reason to write no rule. "=" in front: the load the samples stand at.
GAME = {
    0x82001000: """mflr r12|lwz r11,0(r26)|mr r28,r11|cmplw cr6,r11,r26|beq cr6,END|W:lwz r11,0(r11)|cmplw cr6,r11,r26|bne cr6,W|bl 0x82009000|H:lwz r10,0(r24)|lwz r11,8(r28)
                   |lbz r9,48(r11)|cmplwi cr6,r9,0|beq cr6,N|=lwz r9,20(r11)|lwz r10,16(r11)|lfs f11,12(r11)|=lfs f0,56(r10)|lfs f1,48(r10)|N:lwz r28,0(r28)|cmplw cr6,r28,r26|bne cr6,H|END:blr""",
    0x82002000: """lwz r31,0(r3)|lwz r30,4(r3)|H:lwz r3,0(r31)|bl 0x82002100|addi r31,r31,8|cmplw cr6,r31,r30|bne cr6,H|blr""",
    0x82002100: """mflr r12|mr r31,r3|=lwz r11,8(r31)|cmplwi cr6,r11,4|bgt cr6,E|lwz r3,0(r31)|bl 0x82009000|E:blr""",
    0x82003000: """li r28,256|H:=lbz r11,422(r30)|cmplwi cr6,r11,0|beq cr6,N|stw r30,0(r4)|N:addi r30,r30,428|addi r28,r28,-1|cmpwi cr6,r28,0|bne cr6,H|blr""",
    0x82004000: """lwz r31,0(r3)|H:lwz r11,8(r31)|=lwz r10,64(r11)|bl 0x82009000|lwz r31,4(r31)|cmplwi cr6,r31,0|bne cr6,H|blr""",
    0x82005000: """H:lwz r11,0(r29)|lwz r10,24(r11)|=lwz r9,100(r10)|addi r29,r29,4|addi r28,r28,-1|cmpwi cr6,r28,0|bne cr6,H|blr""",
    # two loops that wait, each with its own load: a rule for each
    0x82005100: """H:lwz r11,0(r29)|=lwz r10,36(r11)|addi r29,r29,4|cmplw cr6,r29,r30|bne cr6,H|G:lwz r11,0(r27)|=lwz r10,72(r11)|addi r27,r27,8|cmplw cr6,r27,r30|bne cr6,G|blr""",
    # no rule: a call in between may change the pointer; the same object every turn; one of two pointers; no loop; a store; a short step; two callers; eight samples; the cold copy
    0x82006000: """H:lwz r10,0(r29)|bl 0x82009000|=lwz r9,32(r10)|addi r29,r29,4|cmplw cr6,r29,r30|bne cr6,H|blr""",
    0x82006100: """H:=lwz r9,32(r31)|addi r29,r29,4|cmplw cr6,r29,r30|bne cr6,H|blr""",
    0x82006200: """H:lwz r10,0(r29)|cmplwi cr6,r10,0|bne cr6,G|lwz r10,4(r29)|G:=lwz r9,32(r10)|addi r29,r29,8|cmplw cr6,r29,r30|bne cr6,H|blr""",
    0x82006300: """lwz r10,0(r29)|=lwz r9,32(r10)|blr""",
    0x82006400: """H:lwz r10,0(r29)|=stw r9,32(r10)|addi r29,r29,4|cmplw cr6,r29,r30|bne cr6,H|blr""",
    0x82006500: """H:=lwz r9,32(r29)|addi r29,r29,16|cmplw cr6,r29,r30|bne cr6,H|blr""",
    0x82006600: """=lwz r9,32(r3)|blr""",
    0x82006700: """H:lwz r3,0(r29)|bl 0x82006600|addi r29,r29,4|cmplw cr6,r29,r30|bne cr6,H|blr""",
    0x82006800: """H:lwz r3,0(r29)|bl 0x82006600|addi r29,r29,4|cmplw cr6,r29,r30|bne cr6,H|blr""",
    0x82006900: """H:lwz r10,0(r29)|=lwz r9,32(r10)|addi r29,r29,4|cmplw cr6,r29,r30|bne cr6,H|blr""",
    0x82006A00: """H:lwz r10,0(r29)|=lwz r9,32(r10)|addi r29,r29,4|cmplw cr6,r29,r30|bne cr6,H|blr""",
    0x82009000: "blr",
}
WORKS = {0x82001000: 30, 0x82002000: 2, 0x82002100: 1, 0x82003000: 8}         # samples that stand at no load; the others 30: a wait shorter than the work
FEW, COLD = 0x82006900, 0x82006A00


def words(f):
    """[(label or '', whether the samples stand there, instruction)] of a function of GAME, the labels made addresses."""
    out, at = [], {}
    for k, x in enumerate(re.sub(r'\s*\n\s*', '', GAME[f]).split('|')):
        m = re.match(r'(?:([A-Z]+):)?(=?)(.*)$', x)
        if m[1]:
            at[m[1]] = f + 4 * k
        out.append((m[1], bool(m[2]), m[3]))
    return [(n, w, re.sub(r'\b(%s)$' % '|'.join(at or ['-']), lambda q: '0x%08x' % at[q[1]], x)) for n, w, x in out]


def generated():
    t = ''
    for f in GAME:
        t += 'DEFINE_REX_FUNC(sub_%08X) {\n' % f
        for k, (label, _, x) in enumerate(words(f)):
            t += ('loc_%08X:\n' % (f + 4 * k) if label else '') + '\t// ' + x + '\n'
            m = re.match(r'l(wz|bz) (r\d+),(-?\d+)\((r\d+)\)$', x)
            t += '\t%s.u64 = REX_LOAD_D_U%d(%s.u32, %s);\n' % (m[2], 32 if m[1] == 'wz' else 8, m[4], m[3]) if m else '\tx();\n'
        t += '}\n\n'
    return t


def console(tool=os.path.join(ROOT, 'tools', 'stall_loads.py')):
    """The rules' file as tools/stall_loads.py writes it for GAME, and what it says."""
    with tempfile.TemporaryDirectory() as tmp:
        image, where, prof = bytearray(0x10000), '', '==== 10.0 s | mode: normal | game 50.0 fps | CPU total 90% (400% = 4 cores) | x\n-- thread 1 "Main XThread (F": CPU 50.00%\n'
        for n, f in enumerate(GAME):
            at = 0x1000 + 0x200 * n
            image[at:at + 0x200] = struct.pack('<I', 0xD503201F) * 128
            where += ' .text.%ssub_%08X\n                0x%016x      0x200 a.o\n' % ('unlikely.' if f == COLD else 'hot.', f, at)
            stands = [x for _, w, x in words(f) if w]
            for k, x in enumerate(stands):
                off, byte = int(re.search(r',(-?\d+)\(', x)[1]), x.startswith('lbz')
                struct.pack_into('<I', image, at + 16 * k, (0x39400040 | off << 10) if byte else (0xB9000040 if x.startswith('st') else 0xB9400040) | off // 4 << 10)
                prof += '    1.0%% pc image+0x%x x%d\n' % (at + 16 * k + 4 * (k & 1), 8 if f == FEW else 24)     # (at the load, or on what comes behind it)
            prof += '    1.0%% pc image+0x%x x%d\n' % (at + 0x100, WORKS.get(f, 30 * len(stands) or 5))
        for name, t in (('a.nro', bytes(image)), ('a.map', where.encode()), ('p.log', prof.encode()), ('x_recomp.0.cpp', generated().encode()), ('r.txt', b'# rules\r\n82009000 lines 64\r\n')):
            open(os.path.join(tmp, name), 'wb').write(t)
        r = subprocess.run([sys.executable, tool, os.path.join(tmp, 'p.log'), '--bin', os.path.join(tmp, 'a.nro'), '--map', os.path.join(tmp, 'a.map'),
                            '--gen', tmp, '--rules', os.path.join(tmp, 'r.txt'), '--from-report', '0', '--write'], capture_output=True, text=True)
        if r.returncode:
            print(r.stderr[-2000:])
        return open(os.path.join(tmp, 'r.txt'), 'rb').read().decode(), r.stdout, pa.load_rules(os.path.join(tmp, 'r.txt'))


file, said, rules = console()
got = sorted(l.split('    #')[0] for l in file.split('\r\n') if re.match(r'82', l))
want = ['82001014 array 8 12 48', '8200104C path3 0 0 8 16 48', '82002008 array 64 0f', '82003004 ahead 1284', '82004010 via 0 8 64', '82005000 array 8 24', '82005000 via 4 24 100', '82005100 array 4 36', '82005114 array 8 72', '82009000 lines 64']
check('the rules for a list walked twice, an array\'s objects read in another function, objects a step apart, a list, two pointers on, two loops in one function', got == want)
if got != want:
    print('  got ', got)
check('the old rules stay, line ends as they were', file.startswith('# rules\r\n82009000 lines 64\r\n# tools/stall_loads.py: ') and '\n' not in file.replace('\r\n', ''))
for f, text in ((0x82006000, 'a call in between'), (0x82006100, 'the same object every turn'), (0x82006200, 'one of two pointers'), (0x82006300, 'no loop'), (0x82006400, 'a store'),
                (0x82006500, 'a short step'), (0x82006600, 'two loops that call it'), (FEW, 'too few samples'), (COLD, 'a copy with the cold code')):
    check('no rule: ' + text, '%08X' % f not in file and not any(f <= at < f + 0x100 for at in rules))
check('and it says so', 'no rule for 82006200' in said and 'no rule for 82006600' in said and 'no rule for 82006900' not in said)
rules.pop(0x82009000)
code = pa.one(generated(), rules, set(), False)


def step(at):
    """The statements at the load at `at` and the load itself, as the build has them."""
    lines, k = code.split('\n'), [n for n, l in enumerate(code.split('\n')) if '0x%08Xu' % at in l][0]
    out = []
    while True:
        out.append(lines[k])
        if 'REX_LOAD' in lines[k]:
            return '\n'.join(out)
        k += 1


STEP = [step(at) for at in (0x82001014, 0x82002008, 0x82003004, 0x82004010, 0x82005000, 0x8200104C)]
TEST = '''
#include <algorithm>
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <map>
#include <set>
#include <vector>
#define NOMINMAX
#include <windows.h>
typedef uint64_t u64; typedef uint32_t u32; typedef uint8_t u8;
constexpr u32 LOW = 0xA0000000u, THERE = 0x400000u;
static u8* g_mem; static std::set<u32> g_l1, g_l2;
// The lines a rule's own read would wait for: an object's, not asked for yet or only in this very turn.
static std::set<u32> g_object; static std::map<u32, u32> g_when; static u32 g_turn = 0, g_waited = 0, g_counted = 0;
// Where a guest address lies: in the 4 GB set aside for them, of which only the game's part is there. A prefetch may be given any; a read of another ends the test.
static const u8* At(u32 a) {
  if (const u32 l = (a - LOW) >> 6; g_object.contains(l) && (!g_when.contains(l) || g_when[l] == g_turn)) ++g_waited, g_counted = a;
  return g_mem - LOW + u64(a); }
static void Asked(const void* p, int to) { const u64 a = u64((const u8*)p) - u64(g_mem); if (g_counted && g_counted >> 8 == (a + LOW) >> 8) --g_waited, g_counted = 0;     // (where the object asked for lies was worked out, not read: each has 256 bytes of its own)
  if (a < THERE) (to == 3 ? g_l1 : g_l2).insert(u32(a) >> 6), g_when.try_emplace(u32(a) >> 6, g_turn); }
#define __builtin_prefetch(p, w, to) Asked((p), (to))
#define REX_RAW_ADDR(x) At((u32)(x))
#define REX_LOAD_D_U32(r, d) __builtin_bswap32(*(const u32*)At((u32)(r) + (d)))
#define REX_LOAD_D_U8(r, d) (*At((u32)(r) + (d)))
#define RENUT_PREFETCH_AHEAD 1
#define REX_PF_PEEK_PLAIN 1
@BLOCK@
static void Put(u32 a, u32 v) { v = __builtin_bswap32(v); std::memcpy(g_mem + (a - LOW), &v, 4); }
static u32 Get(u32 a) { u32 v; std::memcpy(&v, g_mem + (a - LOW), 4); return __builtin_bswap32(v); }
static u32 g_seed = 7;
static u32 Rand(u32 n) { g_seed = g_seed * 1103515245u + 12345u; return (g_seed >> 8) % n; }
int main() {
  u8* const all = (u8*)VirtualAlloc(nullptr, size_t(1) << 32, MEM_RESERVE, PAGE_NOACCESS);
  if (!all || !VirtualAlloc(all + LOW, THERE, MEM_COMMIT, PAGE_READWRITE)) return 99;
  g_mem = all + LOW;
  int bad = 0;
  const auto expect = [&](const char* what, bool ok) { std::printf("%-78s %s\\n", what, ok ? "ok" : "WRONG"); bad += !ok; };
  const u8* base = g_mem;
  (void)base;
  {                                                // the list: nodes, objects and what these point to, everywhere, 16 bytes aligned as the game's allocator does
    std::vector<u32> place;
    for (u32 i = 0; i < 300; ++i) place.push_back(LOW + 0x1000 + i * 256 + 16 * Rand(8));
    for (u32 i = 299; i; --i) std::swap(place[i], place[Rand(i + 1)]);
    const u32 end = LOW + 0x100;
    u32 at = end;
    std::vector<u32> node;
    for (u32 i = 0; i < 100; ++i) {
      Put(at, place[3 * i]), at = place[3 * i], node.push_back(at);
      Put(at + 8, place[3 * i + 1]);
      Put(place[3 * i + 1] + 16, place[3 * i + 2]);
    }
    Put(at, end);
    struct { uint64_t u64; uint32_t u32; } r11;
    r11.u64 = r11.u32 = Get(end);
    std::set<u32> need, all;
    for (u32 n : node) {
      const u32 object = Get(n + 8), to = Get(object + 16);
      for (u32 o = 12; o <= 48; o += 4) need.insert((object + o - LOW) >> 6);
      for (u32 o = 48; o <= 56; o += 4) all.insert((to + o - LOW) >> 6);
    }
    all.insert(need.begin(), need.end());
    g_object = all;
    for (u32 guard = 0; r11.u32 != end && guard < 1000; ++guard, ++g_turn) {
@LIST@
      r11.u32 = uint32_t(r11.u64);
    }
    expect("the list: every object the second walk reads was asked for in the first", !need.empty() && g_l1 == need && g_l2.empty());
    u32 late = 0, turns = 0;
    struct { uint64_t u64; uint32_t u32; } r28;
    r28.u64 = r28.u32 = Get(end);
    for (; r28.u32 != end && turns < 1000; ++turns, ++g_turn) {
      const u32 to = Get(Get(r28.u32 + 8) + 16);
      late += turns >= 2 && (!g_l1.contains((to + 48 - LOW) >> 6) || g_when[(to + 48 - LOW) >> 6] + 2 > g_turn);
@SECOND@
      r28.u32 = uint32_t(r28.u64);
    }
    expect("the list: what they point to was asked for two nodes before, in the second", !late && turns == 100);
    expect("the list: nothing else was, and no rule waited for a line only just asked for", std::includes(all.begin(), all.end(), g_l1.begin(), g_l1.end()) && g_l2.empty() && !g_waited);
    g_object.clear();
  }
  g_l1.clear(), g_l2.clear();
  {                                                // the array: entries of eight bytes, a pointer first
    const u32 from = LOW + 0x200000 + 0x120, n = 700;
    for (u32 i = 0; i < n; ++i) Put(from + 8 * i, LOW + 0x210000 + 192 * ((i * 377) % n));
    u32 late = 0, there = 0;
    struct { uint64_t u64; uint32_t u32; } r31, r3;
    for (u32 i = 0; i < n; ++i) {
      r31.u64 = r31.u32 = from + 8 * i;
      const bool had = g_l2.contains((Get(r31.u32) + 8 - LOW) >> 6);
      const bool able = i >= 8 && (from + 8 * i) >> 12 == (from + 8 * (i - 8)) >> 12;      // (the rule looks no further than its page)
      late += able && !had, there += had;
@ARRAY@
      r3.u32 = uint32_t(r3.u64);
      if (r3.u32 != Get(r31.u32)) ++bad;
    }
    expect("the array: every object was asked for before its turn", !late && there >= 670 && g_l1.empty());
  }
  g_l1.clear(), g_l2.clear();
  {                                                // 256 objects of 428 bytes, a byte of each
    const u32 from = LOW + 0x300010;
    u32 late = 0;
    struct { uint64_t u64; uint32_t u32; } r30, r11;
    for (u32 i = 0; i < 256; ++i) {
      r30.u64 = r30.u32 = from + 428 * i;
      late += i >= 3 && !g_l1.contains((r30.u32 + 422 - LOW) >> 6);
@BYTES@
      (void)r11;
    }
    expect("the objects a fixed distance apart: every one from the fourth on", !late && g_l2.empty());
  }
  g_l1.clear(), g_l2.clear();
  {                                                // a list walked once: the next node's object is asked for a turn before it is read
    std::vector<u32> node;
    for (u32 i = 0; i < 200; ++i) node.push_back(LOW + 0x340000 + 512 * ((i * 83) % 200) + 16 * Rand(4));
    for (u32 i = 0; i < 200; ++i) Put(node[i] + 4, i < 199 ? node[i + 1] : 0), Put(node[i] + 8, node[i] + 256);
    u32 late = 0, turns = 0;
    struct { uint64_t u64; uint32_t u32; } r31;
    r31.u64 = r31.u32 = node[0];
    for (; r31.u32; ++turns) {
      late += turns && !g_l1.contains((Get(r31.u32 + 8) + 64 - LOW) >> 6);
@ONCE@
      r31.u32 = uint32_t(r31.u64);
    }
    expect("a list walked once: every object but the first", !late && turns == 200 && g_l1.size() == 199 && g_l2.empty());
  }
  g_l1.clear(), g_l2.clear();
  {                                                // an array's objects and what these point to
    const u32 from = LOW + 0x380000, n = 600;
    for (u32 i = 0; i < n; ++i) {
      const u32 object = LOW + 0x390000 + 192 * ((i * 377) % n);
      Put(from + 4 * i, object), Put(object + 24, object + 128 - 100);
    }
    u32 late = 0;
    struct { uint64_t u64; uint32_t u32; } r29, r11;
    for (u32 i = 0; i < n; ++i) {
      r29.u64 = r29.u32 = from + 4 * i;
      const u32 object = Get(r29.u32);
      if (i >= 2) late += !g_l1.contains((object + 24 - LOW) >> 6) || !g_l1.contains((Get(object + 24) + 100 - LOW) >> 6);
@CHAIN@
      (void)r11;
    }
    expect("an array's objects and what these point to: every one from the third on", !late && g_l2.empty());
  }
  return bad;
}
'''


def compiled(steps):
    """The test's output and whether all of it is well, with these three loops' statements."""
    t = TEST.replace('@BLOCK@', pa.block(rules))
    for name, x in zip(('LIST', 'ARRAY', 'BYTES', 'ONCE', 'CHAIN', 'SECOND'), steps):
        t = t.replace('@%s@' % name, x)
    with tempfile.TemporaryDirectory() as tmp:
        open(os.path.join(tmp, 't.cpp'), 'w').write(t)
        env = dict(os.environ, PATH=os.path.dirname(CLANG) + ';' + os.environ['PATH'])
        r = subprocess.run([CLANG, '-std=c++23', '-O1', '-static', '-w', os.path.join(tmp, 't.cpp'), '-o', os.path.join(tmp, 't.exe')], capture_output=True, text=True, env=env)
        if r.returncode:
            return 'does not compile\n' + r.stderr[:3000], False
        r = subprocess.run([os.path.join(tmp, 't.exe')], capture_output=True, text=True, env=env, timeout=60)
        return r.stdout, r.returncode == 0


out, ok = compiled(STEP)
print(out, end='')
bad += not ok
if '--mutants' in sys.argv:
    for name, k, old, new in (('the object\'s far line not asked for', 0, '8, 12, 48', '8, 12'), ('the object\'s near line not asked for', 0, '8, 12, 48', '8, 48'),
                              ('another word of the node', 0, 'u, 8, 12, 48', 'u, 12, 12, 48'), ('another pointer of the object', 5, '8, 16, 48', '8, 20, 48'), ('one node on only', 5, 'PATH3(', 'PATH2('),
                              ('another line of what it points to', 5, '8, 16, 48', '8, 16, 128'),
                              ('a pointer of the object read in the first walk (the form before)', 0, 'REX_PF_ARRAY(', 'REX_PF_VIA(r11.u32 + 0, 0x82001014u, 8, 16, 48); REX_PF_ARRAY('), ('the array\'s object at another place', 1, 'REX_PF_FAR + 0)', 'REX_PF_FAR + 128)'),
                              ('an entry too far', 1, 'u, 64,', 'u, 72,'), ('objects of another size', 2, '1284', '1220'), ('another word of the next node', 3, '0, 8, 64', '0, 12, 64'),
                              ('another line of the pointer in between', 4, '8, 24)', '8, 88)'), ('its second pointer', 4, '4, 24, 100', '4, 28, 100')):
        steps = list(STEP)
        steps[k] = STEP[k].replace(old, new)
        said, well = compiled(steps)
        check('found: ' + name, steps[k] != STEP[k] and not well and 'WRONG' in said)
    # the tool's own checks, each taken out: a rule it must not write is there, or one it must write is not
    tool = open(sl.__file__, encoding='utf-8').read()
    for name, old, new in (('a call changes registers', "return reg in CLOBBERED", 'return False'), ('ways round the pointer\'s load', 'and not d[-1] < i < here:', 'and False:'),
                           ('one caller only', 'if len(found) != 1:', 'if not found:'), ('the cold copies', r"not re.match(r'(unlikely|exit|startup)\.|.*\.cold', name)", 'True'),
                           ('the least samples', 'q[0] >= least', 'q[0] >= 3'), ('the short step', 'abs(step) < 64', 'abs(step) < 8'), ('the walk before', 'origin(code, reg, w.head) == origin(code, node, w.head)', 'False'),
                           ('the wait against the work', 'h * max(works, 1e-9) >= waits', 'True'), ('two nodes on', 'two = k == 2 and (len(fields) > 2 or early > 1)', 'two = False'),
                           ('the first walk reads no object', "out.append((code[link[1]][0], 'path%d 0", "out.append((code[again[1]][0], 'path%d 0")):
        with tempfile.TemporaryDirectory() as tmp:
            other = os.path.join(tmp, 'tools')
            os.mkdir(other)
            for f in ('guest_count', 'hot_data_carry', 'hot_data', 'prefetch_ahead'):
                open(os.path.join(other, f + '.py'), 'w', encoding='utf-8').write(open(os.path.join(ROOT, 'tools', f + '.py'), encoding='utf-8').read())
            open(os.path.join(other, 'stall_loads.py'), 'w', encoding='utf-8').write(tool.replace(old, new, 1))
            text = console(tool=os.path.join(other, 'stall_loads.py'))[0]
        check('found: without ' + name, tool.count(old) == 1 and '82009000' in text and sorted(l.split('    #')[0] for l in text.split('\r\n') if re.match(r'82', l)) != want)
print('ALL OK' if not bad else '%d WRONG' % bad)
sys.exit(bool(bad))
