// Port 2045: renut_engine/wake_boost.h, the priority around the frame's waits: raised only to a number an application may use, never lowered,
// put back once, not over a priority somebody else gave in between; nothing asked of the kernel with the key at 0; A/B 1350's off half.
//
// Build: clang++ -std=c++20 -O2 -static -DRENUT_WAKE_BOOST_TEST -I app/src -I sdk/include tools/tests/wake_boost_test.cpp -o wb && ./wb
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <string>

// The key, without the cvar library.
#define REXCVAR_DECLARE(type, name) extern type g_key
#define REXCVAR_GET(name) g_key
#include "renut_engine/wake_boost.h"

int32_t g_key = 0;
int banjo::renut_gpu::g_ab_off_plain = 0;
static int g_priority = 0x3B, g_gets = 0, g_sets = 0;
static bool g_refused = false;
extern "C" int RexSwitchCurrentThreadPriority(void) { return ++g_gets, g_priority; }
extern "C" bool RexSwitchSetCurrentThreadPriorityOk(int priority) {
  ++g_sets;
  if (g_refused) return false;
  return g_priority = priority, true;
}
static int failures = 0;
static void Check(bool ok, const char *what) {
  std::printf("%s %s\n", ok ? "ok  " : "FAIL", what);
  failures += !ok;
}

int main(int argc, char **argv) {
  using namespace std::chrono_literals;
  using renut::WakeBoost;
  static_assert(WakeBoost::Allowed(0) == 0 && WakeBoost::Allowed(0x2B) == 0 && WakeBoost::Allowed(0x2C) == 0x2C && WakeBoost::Allowed(0x3A) == 0x3A && WakeBoost::Allowed(0x3B) == 0);
  if (argc > 1) {  // the key is read once: a run of its own for 0
    {
      const WakeBoost boost;
      Check(!boost.Raised() && boost.Tail(400us) == 400us, "the key at 0: not raised, the limiter's last stretch as it was");
    }
    Check(!g_gets && !g_sets && g_priority == 0x3B, "and nothing asked of the kernel");
    return failures != 0;
  }
  g_key = 0x39;
  {
    const WakeBoost boost;
    Check(boost.Raised() && g_priority == 0x39, "raised while it waits");
    Check(boost.Tail(400us) == 100us && boost.Tail(50us) == 50us, "a raised thread spins 100 us at most");
    const WakeBoost inner;
    Check(!inner.Raised(), "a wait inside a wait: nothing to raise");
  }
  Check(g_priority == 0x3B && g_sets == 2, "put back behind it, once");
  g_priority = 0x2D;
  {
    const WakeBoost boost;
    Check(!boost.Raised() && g_priority == 0x2D, "a thread that is sooner already is left alone");
  }
  Check(g_priority == 0x2D && g_sets == 2, "  behind the wait too");
  g_priority = 0x3B;
  {
    const WakeBoost boost;
    g_priority = 0x3A;  // switch_thread_priorities read again, say
  }
  Check(g_priority == 0x3A, "another priority given during the wait stays");
  g_priority = 0x3B, g_refused = true, g_sets = 0;
  {
    const WakeBoost boost;
    Check(!boost.Raised(), "refused by the kernel: not raised");
  }
  Check(g_sets == 1 && g_priority == 0x3B, "  and nothing put back");
  g_refused = false, g_priority = -1, g_sets = 0;
  {
    const WakeBoost boost;
  }
  Check(!g_sets, "the kernel does not say: left alone");
  g_priority = 0x3B, g_gets = g_sets = 0, banjo::renut_gpu::g_ab_off_plain = 1350;
  {
    const WakeBoost boost;
  }
  Check(!g_gets && !g_sets, "A/B 1350's off half: as with the key at 0");
  const int other = std::system(("\"" + std::string(argv[0]) + "\" 0").c_str());
  Check(other == 0, "the run with the key at 0");
  std::printf("wake_boost_test: %s\n", failures ? "FAILED" : "all hold");
  return failures != 0;
}
