#!/usr/bin/env python3
"""Port 1188 (mf2_nx, MasaGratoR): tools/spin_waits.py on made-up generated code: which loops it takes, what it writes, that
--restore gives the text back byte for byte, and (with clang++) that a taken loop's code compiles and leaves when another
thread stores the word."""
import os
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
TOOL = os.path.join(ROOT, 'tools', 'spin_waits.py')

CODE = '''#include "x_pch.h"

DEFINE_REX_FUNC(sub_82000000) {
\tREX_FUNC_PROLOGUE();
loc_82000010:
\tREX_LOOP_BARRIER_W();
\t// lwz r11,32(r31)
\tr11.u64 = REX_LOAD_D_U32(r31.u32, 32);
\t// cmplwi cr6,r11,0
\tcr6.compare<uint32_t>(r11.u32, 0, xer);
\t// beq cr6,0x82000010
\tif (cr6.eq) goto loc_82000010;
\tREX_STORE_D_U32_C(r31.u32, 32, r30.u32);
\tREX_STORE_D_U32_C(r31.u32, 36, r30.u32);
loc_82000030:
\tREX_LOOP_BARRIER();
\t// lbz r10,5(r30)
\tl_r10.u64 = REX_LOAD_D_U8(ctx.r30.u32, 5);
\tctx.cr0.compare<int32_t>(l_r10.s32, r4.s32, ctx.xer);
\tif (!ctx.cr0.gt) goto loc_82000030;
loc_82000050:
\tREX_LOOP_BARRIER();
\tr25.u64 = REX_LOAD_D_U32(r25.u32, 28);
\tcr0.compare<uint32_t>(r25.u32, 0, xer);
\tif (!cr0.eq) goto loc_82000050;
loc_82000060:
\tREX_LOOP_BARRIER();
\tr11.u64 = REX_LOAD_D_U32(r31.u32, 0);
\tr9.s64 = r9.s64 + 1;
\tcr6.compare<uint32_t>(r11.u32, 0, xer);
\tif (!cr6.eq) goto loc_82000060;
}
DEFINE_REX_FUNC(sub_82001000) {
\tREX_STORE_D_U32_C(r31.u32, 32, r30.u32);
loc_82001010:
\tr11.u64 = REX_LOAD_U32(ctx.r3.u32 + 8);
\tcr6.compare<uint32_t>(r11.u32, 5, xer);
\tif (cr6.lt) goto loc_82001010;
}
'''
HOT = CODE.replace('DEFINE_REX_FUNC(sub_82000000) {', 'static void o_sub_82000000(PPCContext& ctx, uint8_t* base) {').replace(
    'DEFINE_REX_FUNC(sub_82001000) {', 'static void f_sub_82001000(PPCContext& ctx, uint8_t* base) {')


def run(gen, lst, *args, env=None):
    r = subprocess.run([sys.executable, TOOL, '--gen', gen, '--list', lst, *args], capture_output=True, text=True,
                       env=dict(os.environ, **(env or {})))
    assert r.returncode == 0, r.stderr
    return r.stdout


def read(p):
    with open(p, encoding='utf-8', newline='') as f:
        return f.read()


def main():
    with tempfile.TemporaryDirectory() as tmp:
        gen = os.path.join(tmp, 'generated')
        os.makedirs(os.path.join(gen, 'hot'))
        cpp, hot, pch, lst = (os.path.join(gen, 'x_recomp.0.cpp'), os.path.join(gen, 'hot', 'n_82000000.h'),
                              os.path.join(gen, 'x_pch.h'), os.path.join(tmp, 'spin_waits.txt'))
        first = {cpp: CODE, hot: HOT, pch: '#pragma once\n'}
        for p, t in first.items():
            open(p, 'w', encoding='utf-8', newline='').write(t)
        census = run(gen, lst, '--census')
        assert '3 polling loops' in census and '82000010' in census and '82000030' in census and '82001010' in census, census
        assert '82000050' not in census and '82000060' not in census, census
        open(lst, 'w').write('# none\n')
        assert 'no loop listed' in run(gen, lst)
        assert all(read(p) == t for p, t in first.items()), 'an empty list changes nothing'
        open(lst, 'w').write('0x82000010  # the count\n82000030\n82000050\n82000060\n82001010\n82009990\nnonsense\n')
        out = run(gen, lst)
        assert '3 of 6 listed loops' in out and '2 stores wake' not in out and '82000050 82000060' in out and '82009990' in out, out
        a = read(cpp)
        assert ('if (cr6.eq) { RexWaitWhileSame(REX_RAW_ADDR((u32)(r31.u32) + (32)), r11.u32, 4); goto loc_82000010; }' in a and
                'if (!ctx.cr0.gt) { RexWaitWhileSame(REX_RAW_ADDR((u32)(ctx.r30.u32) + (5)), l_r10.u32, 1); goto loc_82000030; }' in a and
                'if (cr6.lt) { RexWaitWhileSame(REX_RAW_ADDR(ctx.r3.u32 + 8), r11.u32, 4); goto loc_82001010; }' in a), a
        assert a.count('RexWakeWaiters(') == 1 and '36, r30.u32);\n\tRexWake' not in a, 'the store in the function, to that word'
        h = read(hot)
        assert h.count('RexWaitWhileSame(') == 1 and h.index('RexWaitWhileSame(') > h.index('f_sub_82001000'), "not the guard's body"
        assert '#include <rex/ppc/spin_wait.h>' in read(pch)
        again = {p: read(p) for p in first}
        run(gen, lst)
        assert all(read(p) == t for p, t in again.items()), 'twice is once'
        run(gen, lst, '--restore')
        assert all(read(p) == t for p, t in first.items()), 'restored byte for byte'
        run(gen, lst)
        run(gen, lst, env={'RENUT_SPIN_WAITS': '0'})
        assert all(read(p) == t for p, t in first.items()), 'off'

        clang = shutil.which('clang++') or 'C:/devkitPro/msys2/clang64/bin/clang++.exe'
        if not os.path.exists(clang):
            print('spin_waits_test: OK (no clang++: the compiled half left out)')
            return 0
        run(gen, lst)
        body = read(cpp).split('loc_82000050:')[0].split('REX_FUNC_PROLOGUE();\n')[1]
        open(os.path.join(tmp, 't.cpp'), 'w', newline='\n').write('''
#include <atomic>
#include <chrono>
#include <cstdio>
#include <mutex>
#include <condition_variable>
#include <thread>
#include <rex/ppc/spin_wait.h>
using u32 = uint32_t;
struct Reg { union { uint64_t u64; int64_t s64; uint32_t u32; int32_t s32; }; };
struct Cr { bool lt, gt, eq; template <class T> void compare(T a, T b, int) { lt = a < b, gt = a > b, eq = a == b; } };
struct Ctx { Reg r30; Cr cr0; int xer = 0; };
alignas(16) uint8_t mem[256];
std::mutex m;
std::condition_variable cv;
std::atomic<int> sleeps{0}, wakes{0};
// the kernel's wait: compares again under its lock, sleeps until a wake (no time limit here: a missed wake hangs the test)
extern "C" void RexWaitWhileSame(const void* at, uint32_t seen, uint32_t bytes) {
  const auto f = rex::ppc::SpinFieldAt(reinterpret_cast<uintptr_t>(at), bytes);
  std::unique_lock lock(m);
  const auto same = [&] { return rex::ppc::SpinFieldOf(__atomic_load_n(reinterpret_cast<uint32_t*>(f.word), __ATOMIC_SEQ_CST), f, bytes) == seen; };
  if (same()) ++sleeps;
  cv.wait(lock, [&] { return !same(); });
}
extern "C" void RexWakeWaiters(const void*) { ++wakes; std::lock_guard lock(m); cv.notify_all(); }
#define REX_LOOP_BARRIER() __asm__ __volatile__("" ::: "memory")
#define REX_LOOP_BARRIER_W() REX_LOOP_BARRIER()
#define REX_RAW_ADDR(x) (base + (u32)(x))
#define REX_LOAD_D_U32(r, d) __builtin_bswap32(*(u32*)(base + (r) + (d)))
#define REX_LOAD_D_U8(r, d) (*(base + (r) + (d)))
#define REX_STORE_D_U32_C(r, d, y) (*(u32*)(base + (r) + (d)) = __builtin_bswap32(y))
void loop(uint8_t* base) {
  Ctx ctx; Reg r11{}, r31{}, r30{}, l_r10{}, r4{}; Cr cr6{}; int xer = 0;
  ctx.r30.u64 = 128, r30.u32 = 7;
''' + body + '''
}
int main() {
  constexpr rex::ppc::SpinField a = rex::ppc::SpinFieldAt(0x1005, 1), b = rex::ppc::SpinFieldAt(0x1002, 2), c = rex::ppc::SpinFieldAt(0x1003, 2);
  static_assert(a.whole && a.word == 0x1004 && a.shift == 16 && b.whole && b.shift == 0 && !c.whole);
  static_assert(rex::ppc::SpinFieldOf(0x44332211u, a, 1) == 0x22 && rex::ppc::SpinFieldOf(0x44332211u, b, 2) == 0x3344 &&
                rex::ppc::SpinFieldOf(0x44332211u, rex::ppc::SpinFieldAt(0x1000, 4), 4) == 0x11223344u);
  std::thread t([] { loop(mem); });
  const auto set = [](uint32_t at, uint8_t v) {
    std::this_thread::sleep_for(std::chrono::milliseconds(30));
    std::lock_guard lock(m); __atomic_store_n(mem + at, v, __ATOMIC_SEQ_CST); cv.notify_all();
  };
  set(32 + 1, 1);   // the count: 0x00010000
  set(128 + 5, 9);  // the byte: greater than r4
  t.join();
  const bool ok = sleeps >= 2 && wakes == 1 && mem[35] == 7;
  std::printf("compiled loops: %d sleeps, %d wakes, %s\\n", int(sleeps), int(wakes), ok ? "ok" : "WRONG");
  return !ok;
}
''')
        exe = os.path.join(tmp, 't.exe')
        r = subprocess.run([clang, '-std=c++20', '-O2', '-static', '-I', os.path.join(ROOT, 'sdk', 'include'),
                            os.path.join(tmp, 't.cpp'), '-o', exe], capture_output=True, text=True)
        assert r.returncode == 0, r.stderr[:2000]
        r = subprocess.run([exe], capture_output=True, text=True, timeout=20)
        assert r.returncode == 0, r.stdout
        print(r.stdout.strip())
    print('spin_waits_test: OK')
    return 0


if __name__ == '__main__':
    sys.exit(main())
