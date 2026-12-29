"""Port 2040 (brazuca-nx's finding): the pop of a guest lock-free list as one reservation (tools/list_pop.py, sdk/include/rex/ppc/list_pop.h)."""
import os, re, shutil, subprocess, sys, tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
TOOL = os.path.join(ROOT, 'tools', 'list_pop.py')
HEADER = os.path.join(ROOT, 'sdk', 'include', 'rex', 'ppc', 'list_pop.h')
sys.path.insert(0, os.path.join(ROOT, 'tools'))
import list_pop as lp

bad = 0


def check(ok, what):
    global bad
    print('%s  %s' % ('ok  ' if ok else 'FAIL', what))
    bad += not ok


def loop(between, new='ctx.r6', cas='REX_GUEST_CAS_C(ea, ', gap=''):
    return ['loc_823FA5A8:', '\tREX_LOOP_BARRIER();', '\t// lwarx r8,0,r3', '\tea = ctx.r3.u32;', '\treserved.u32 = *(uint32_t*)REX_RAW_ADDR(ea);',
            '\tctx.r8.u64 = __builtin_bswap32(reserved.u32);', '\t// cmpwi r8,0', '\tcr0.compare<int32_t>(ctx.r8.s32, 0, xer);', '\tif (cr0.eq) goto loc_823FA5C0;',
            *between, *([gap] if gap else []), '\tea = ctx.r3.u32;', '\tcr0.lt = 0;',
            '\tcr0.eq = %sreinterpret_cast<uint32_t*>(REX_RAW_ADDR(ea)), reserved.s32, __builtin_bswap32(%s.s32));' % (cas, new), '\tcr0.so = xer.so;',
            '\tif (!cr0.eq) goto loc_823FA5A8;', 'loc_823FA5C0:', '\treturn;', '}']


POPS = {
    'lwzx (the game of the finding)': (loop(['\tctx.r6.u64 = REX_LOAD_U32(ctx.r4.u32 + ctx.r8.u32);']), 'REX_POP_NEXT(REX_RAW_ADDR(ctx.r4.u32 + ctx.r8.u32), ctx.r6)'),
    'lwz 4(r8)': (loop(['\tctx.r6.u64 = REX_LOAD_D_U32(ctx.r8.u32, 4);']), 'REX_POP_NEXT(REX_RAW_ADDR(ctx.r8.u32 + (4)), ctx.r6)'),
    'the _R form, a relaxed read, another card form': (loop(['\tctx.r6.u64 = REX_LOADV_D_U32(ctx.r8.u32, -8);'], cas='REX_GUEST_CAS_RUN_G(ea, '), 'REX_POP_NEXT(REX_RAW_ADDR(ctx.r8.u32 + (-8)), ctx.r6)'),
    'the address worked out in front': (loop(['\tctx.r9.s64 = ctx.r8.s64 + 16;', '\tctx.r6.u64 = REX_LOAD_D_U32(ctx.r9.u32, 0);']), 'REX_POP_NEXT(REX_RAW_ADDR(ctx.r9.u32 + (0)), ctx.r6)'),
    'locals that stand for registers (batch 11)': (loop(['\ty_r9_.s64 = ctx.r8.s64 + 16;', '\tx_r6_.u64 = REX_LOAD_D_U32(y_r9_.u32, 0);'], new='x_r6_'), 'REX_POP_NEXT(REX_RAW_ADDR(y_r9_.u32 + (0)), x_r6_)'),
    'a hot copy with its guard': (loop(['\t{ if (s.Open()) return; l_r6.u64 = REX_LOAD_D_U32_R(ctx.r8.u32, 0); }'], new='l_r6'), 'REX_POP_NEXT(REX_RAW_ADDR(ctx.r8.u32 + (0)), l_r6)'),
}
for what, (lines, want) in POPS.items():
    old = list(lines)
    n, left = lp.rewrite(lines)
    check(n == 1 and not left and want in lines[old.index(next(l for l in old if 'REX_GUEST_CAS' in l))], 'a pop: ' + what)
    check(lp.rewrite(list(lines)) == (0, []), '  a second time: nothing')
    lp.restore(lines)
    check(lines == old, '  and back to the letter')

OTHERS = {
    'a count (lwarx; addi; stwcx.)': loop(['\tctx.r6.s64 = ctx.r8.s64 + 1;']),
    'a push (the new head was there before)': loop([], new='ctx.r4'),
    'the new value read from a fixed place': loop(['\tctx.r6.u64 = REX_LOAD_D_U32(ctx.r5.u32, 0);']),
    'a read from the node that is only compared': loop(['\tctx.r7.u64 = REX_LOAD_D_U32(ctx.r8.u32, 0);', '\tctx.r6.s64 = 0;']),
    'a label between the two': loop(['\tctx.r6.u64 = REX_LOAD_D_U32(ctx.r8.u32, 0);'], gap='loc_823FA5B4:'),
}
for what, lines in OTHERS.items():
    old = list(lines)
    check(lp.rewrite(lines) == (0, []) and lines == old, 'left alone: ' + what)
NAMED = {
    'a value worked out from the node': loop(['\tctx.r7.u64 = REX_LOAD_D_U32(ctx.r8.u32, 0);', '\tctx.r6.s64 = ctx.r7.s64 + 1;']),
    "a half-word of the node": loop(['\tctx.r6.u64 = REX_LOAD_D_U16(ctx.r8.u32, 0);']),
    'the next goes into the register of its address': loop(['\tctx.r8.u64 = REX_LOAD_D_U32(ctx.r8.u32, 0);'], new='ctx.r8'),
    'the address given another register whole behind the read (batch 11)': loop(['\tctx.r6.u64 = REX_LOAD_D_U32(ctx.r8.u32, 0);', '\tctx.r8 = x_r8_;']),
    'the address changed behind the read': loop(['\tctx.r6.u64 = REX_LOAD_D_U32(ctx.r8.u32, 0);', '\tctx.r8.s64 = 0;']),
}
for what, lines in NAMED.items():
    old = list(lines)
    n, left = lp.rewrite(lines)
    check(n == 0 and len(left) == 1 and lines == old, 'left alone and named: ' + what)

with tempfile.TemporaryDirectory() as tmp:
    os.makedirs(tmp + '/hot')
    text = '\r\n'.join(['DEFINE_REX_FUNC(sub_823FA5A0) {'] + POPS['lwz 4(r8)'][0][:0] + loop(['\tctx.r6.u64 = REX_LOAD_D_U32(ctx.r8.u32, 4);'])) + '\r\n'
    none = '\n'.join(['DEFINE_REX_FUNC(sub_82000000) {'] + loop(['\tctx.r6.s64 = ctx.r8.s64 + 1;'])) + '\n'
    pch = '#pragma once\r\n#include <x>\r\n'
    files = {'/renut_recomp.0.cpp': text, '/hot/n_1.h': text, '/renut_recomp.1.cpp': none, '/renut_pch.h': pch}
    for n, t in files.items():
        open(tmp + n, 'w', encoding='utf-8', newline='').write(t)
    read = lambda n: open(tmp + n, encoding='utf-8', newline='').read()
    run = lambda *a: subprocess.run([sys.executable, TOOL, '--gen', tmp, *a], capture_output=True, text=True)
    r = run('--check')
    check(r.returncode == 1 and all(read(n) == t for n, t in files.items()), '--check: writes nothing and says no')
    r = run()
    check(r.returncode == 0 and '2 pops' in r.stdout and read('/renut_recomp.1.cpp') == none and read('/renut_recomp.0.cpp').count('\r\n') == text.count('\r\n'), r.stdout.strip())
    check(read('/renut_pch.h').startswith(pch) and read('/renut_pch.h').count('list_pop.h>') == 1, 'the header gets its include')
    once = {n: read(n) for n in files}
    check(run().returncode == 0 and {n: read(n) for n in files} == once, 'a second run changes nothing')
    check(run('--check').returncode == 0, '--check: content')
    run('--restore')
    check(all(read(n) == t for n, t in files.items()), '--restore: the same bytes, the header too')
    for n in ('/renut_recomp.0.cpp', '/hot/n_1.h'):
        open(tmp + n, 'w', encoding='utf-8', newline='').write(none)
    run()
    check(read('/renut_pch.h') == pch, 'a game without such a list: the header stays')

post = open(os.path.join(ROOT, 'tools', 'post_codegen.py'), encoding='utf-8').read()
calls = [m.start() for m in re.finditer(r"run\(tool\('list_pop\.py'\)", post)]
steps = [m.start() for m in re.finditer(r"run\(tool\('(?!list_pop|check_inlined_args)\w+\.py'\)", post)]
check(len(calls) == 2 and calls[0] < min(p for p in steps if "'--restore'" in post[p:p + 90]) and calls[1] > max(steps), 'post_codegen.py: out first of all, in last of all')
check("RENUT_LIST_POP" in post, 'its switch')

# The model: another thread takes A and B off the list and puts A back, in between the read of A's next and the store.
SRC = r'''
#include <atomic>
#include <cstdio>
#include <cstdint>
#include <cstring>
%s
template <typename T, typename E, typename D> static bool RexGuestCas(T* p, E e, D d) { T x = (T)e; return __atomic_compare_exchange_n(p, &x, (T)d, false, __ATOMIC_SEQ_CST, __ATOMIC_SEQ_CST); }
#define REX_GUEST_CAS(p, e, d) RexGuestCas((p), (e), (d))
#include "%s"
union R { uint64_t u64; int64_t s64; uint32_t u32; int32_t s32; };
alignas(64) static uint8_t mem[4096];
static uint8_t* base = mem;
#define REX_RAW_ADDR(x) (base + (uint32_t)(x))
static uint32_t Get(uint32_t a) { uint32_t v; std::memcpy(&v, mem + a, 4); return __builtin_bswap32(v); }
static void Put(uint32_t a, uint32_t v) { v = __builtin_bswap32(v); std::memcpy(mem + a, &v, 4); }
int main() {
  constexpr uint32_t H = 16, A = 256, B = 512, C = 768;
  int bad = 0;
  for (int other = 0; other < 3; ++other) {
    Put(H, A), Put(A + 4, B), Put(B + 4, C), Put(C + 4, 0);
    R r8{}, r6{}, reserved{};
    const uint32_t ea = H;
    reserved.u32 = *(uint32_t*)REX_RAW_ADDR(ea);
    r8.u64 = __builtin_bswap32(reserved.u32);
    r6.u64 = Get(r8.u32 + 4);
    if (other == 1) Put(H, C), Put(B + 4, 0x740800), Put(A + 4, C), Put(H, A);  // both taken, B written to, A put back
    if (other == 2) Put(H, B);                                                   // A taken for good
    const bool ok = REX_GUEST_CAS(reinterpret_cast<uint32_t*>(REX_RAW_ADDR(ea)), reserved.s32, REX_POP_NEXT(REX_RAW_ADDR(r8.u32 + (4)), r6));
    const uint32_t head = Get(H);
    const bool good = other == 0 ? ok && head == B && r6.u64 == B : other == 1 ? ok && head == C && r6.u64 == C : !ok && head == B;
    std::printf("%%d:%%d:%%x ", other, ok, head);
    bad += !good;
  }
  std::printf("%%s", bad ? "BAD" : "GOOD");
}'''
clang = shutil.which('clang++')
if clang:
    with tempfile.TemporaryDirectory() as tmp:
        for flags, want in ((('',), 'GOOD'), (('#define REX_LIST_POP_OFF',), 'BAD')):
            open(tmp + '/t.cpp', 'w').write(SRC % (flags[0], HEADER.replace('\\', '/')))
            subprocess.run([clang, '-std=c++20', '-O2', '-static', tmp + '/t.cpp', '-o', tmp + '/t.exe'], check=True)
            said = subprocess.run([tmp + '/t.exe'], capture_output=True, text=True).stdout
            check(said.endswith(want), ('the list comes out right' if want == 'GOOD' else 'the old compare breaks it (the model shows the fault)') + ': ' + said)
gcc = r'C:\devkitPro\devkitA64\bin\aarch64-none-elf-g++.exe'
if os.path.isfile(gcc):
    with tempfile.TemporaryDirectory() as tmp:
        for flag, store in ((), 'stxr'), (('-DREX_GUEST_CAS_RUNTIME_SWITCH',), 'stlxr'):
            open(tmp + '/a.cpp', 'w').write('#include <cstdint>\n#include "%s"\nunion R { uint64_t u64; int32_t s32; };\n'
                                            'bool pop(uint8_t* base, uint32_t ea, int32_t e, uint32_t n, R& x) { R r6 = x; bool ok = RexGuestCas(reinterpret_cast<uint32_t*>(base + ea), e, REX_POP_NEXT(base + n, r6)); x = r6; return ok; }\n'
                                            % HEADER.replace('\\', '/'))
            subprocess.run([gcc, '-std=gnu++23', '-O3', '-march=armv8-a+crc+crypto', '-mtune=cortex-a57', '-S', *flag, tmp + '/a.cpp', '-o', tmp + '/a.s'], check=True)
            ops = re.findall(r'^\s+(ldaxr|ldxr|stl?xr|ldr|str|cbnz|dmb|eor)\b', open(tmp + '/a.s').read(), re.M)
            at = ops.index('ldaxr')
            check(ops[at:at + 5] == ['ldaxr', 'eor', 'cbnz', 'ldr', store] and sum(o.endswith('xr') for o in ops) == 2, 'the Switch: ' + ' '.join(ops))
print('list_pop_test: ' + ('%d FAILED' % bad if bad else 'all hold'))
sys.exit(1 if bad else 0)
