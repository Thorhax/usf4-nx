#!/usr/bin/env python3
"""Port 2052: the press that closes the system's controller applet does not reach the game. The gate of Poll and WithoutAppletPresses are taken
out of switch_input_driver.cpp as they are and run on this PC with a clock of the test's own."""
import os
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
CLANG = 'C:/devkitPro/msys2/clang64/bin/clang++.exe'
MAIN = r'''
#include <algorithm>
#include <atomic>
#include <cstdint>
#include <cstdio>
enum : uint64_t { HidNpadButton_A = 1, HidNpadButton_B = 2, HidNpadButton_X = 4, HidNpadButton_Y = 8, HidNpadButton_Plus = 16, HidNpadButton_Minus = 32,
                  HidNpadButton_ZL = 64, HidNpadButton_ZR = 128, HidNpadButton_L = 256 };
static int64_t g_now = 1'000'000'000;
static int64_t SteadyNs() { return g_now; }
struct SwitchInputDriver {
  struct Taps { uint64_t held = 0; void Clear(uint64_t h) { held = h; } };
  struct Slot { bool wait_applet_release = false; int64_t applet_closed_seen = 0; Taps taps; };
  int64_t neutral_until_ns_ = 0;
  std::atomic<int64_t> applet_closed_ns_{0};
  uint64_t WithoutAppletPresses(Slot& slot, uint64_t held);
  uint64_t Poll(Slot& slot, uint64_t held) {
    struct { uint64_t held; } p{held};
//@GATE@
    return p.held;
  }
};
//@RULE@
static int bad = 0;
static void Check(bool ok, const char* what) { std::printf("%s %s\n", ok ? "ok  " : "FAIL", what); bad += !ok; }
int main() {
  SwitchInputDriver d;
  SwitchInputDriver::Slot a, b;
  Check(d.Poll(a, HidNpadButton_A) == HidNpadButton_A && !a.wait_applet_release, "no applet yet: every press is the game's");
  d.applet_closed_ns_ = g_now;
  Check(d.Poll(a, HidNpadButton_A | HidNpadButton_L) == HidNpadButton_L, "the press that closed the applet is held back, a shoulder is not");
  g_now += 300'000'000;
  Check(d.Poll(a, HidNpadButton_A) == 0, "as long as it is held");
  Check(d.Poll(a, 0) == 0 && d.Poll(a, HidNpadButton_A) == HidNpadButton_A, "and the next press is the game's");
  Check(d.Poll(b, HidNpadButton_Plus) == 0 && d.Poll(b, 0) == 0 && d.Poll(b, HidNpadButton_Plus) == HidNpadButton_Plus, "each pad for itself, also one read later");
  d.applet_closed_ns_ = g_now;
  d.Poll(a, 0);
  Check(d.Poll(a, HidNpadButton_B) == 0, "a press within 250 ms of the close is the applet's");
  g_now += 250'000'000;
  Check(d.Poll(a, 0) == 0 && d.Poll(a, HidNpadButton_B) == HidNpadButton_B, "after them it is the game's");
  return bad != 0;
}
'''


def main():
    src = open(os.path.join(ROOT, 'sdk/src/input/switch/switch_input_driver.cpp'), encoding='utf-8').read().replace('\r\n', '\n')

    def cut(first, behind):
        a = src.index(first)
        return src[a:src.index(behind, a)]

    gate = cut('  if (const int64_t closed = applet_closed_ns_.load', '  if (latch_presses_)')
    rule = cut('[[gnu::cold, gnu::noinline]] uint64_t SwitchInputDriver::WithoutAppletPresses(', '\n}\n') + '\n}\n'
    own = cut('  if (!pairing_plan_) {  // the base\'s own', '  ConsoleMode mode')
    assert own.index('input_applet_release)) applet_closed_ns_.store(') < own.index('applet_busy_.store(false'), 'told before the next applet can open'
    assert own.index('hidLaShowControllerSupport(') < own.index('applet_closed_ns_.store('), 'told after it closed'
    with tempfile.TemporaryDirectory() as d:
        cpp, exe = os.path.join(d, 't.cpp'), os.path.join(d, 't.exe')
        open(cpp, 'w', encoding='utf-8').write(MAIN.replace('//@GATE@', gate).replace('//@RULE@', rule))
        subprocess.run([CLANG, '-std=c++20', '-static', cpp, '-o', exe], check=True)
        r = subprocess.run([exe], capture_output=True, text=True)
    print(r.stdout.strip())
    if r.returncode:
        sys.exit('applet_release_test: FAILED')
    print('applet_release_test: all hold')


if __name__ == '__main__':
    main()
