// The few runtime functions the generated test code calls (mtmsrd / mfmsr: the global lock; mftb: the guest clock).
#include <rex/thread/mutex.h>
#include <rex/chrono/clock.h>
#include <rex/sys_counters.h>
#include <chrono>
#include <cstdio>
#include <cstdlib>

namespace rex::thread {
// Single-threaded tests. Port 1151 (2026-12-26): the lock is a std::recursive_mutex in this SDK (tw2de_nx's has a class of
// its own, so this file did not compile here); held once more than the tests ask, so that a test's mtmsrd without the
// matching one (they test the register, not the lock) does not unlock what is not held.
std::recursive_mutex& global_critical_region::mutex() {
  static std::recursive_mutex m;
  static const bool held = (m.lock(), true);
  (void)held;
  return m;
}
}  // namespace rex::thread

namespace rex::chrono {
uint64_t Clock::QueryGuestTickCount() {
  using namespace std::chrono;
  return uint64_t(duration_cast<nanoseconds>(steady_clock::now().time_since_epoch()).count()) / 20;  // 50 MHz
}
}  // namespace rex::chrono

extern "C" void __assert_func(const char* file, int line, const char* fn, const char* expr) {
  std::fprintf(stderr, "assert %s:%d %s: %s\n", file, line, fn, expr);
  std::abort();
}

// Port 1151 (2026-12-26): the floating-point mode changes' census by code address (rex/sys_counters.h): counts nothing here.
namespace rex::syscount {
void CensusSite(unsigned) {}
void Census(unsigned, uint64_t) {}
}  // namespace rex::syscount

// Logging (ppc_trap's messages): no logger, so nothing is logged.
#include <rex/logging/api.h>
namespace rex {
LogCategoryId RegisterLogCategory(const char*) { return LogCategoryId(0); }
spdlog::logger* GetLoggerRaw(LogCategoryId) { return nullptr; }
}  // namespace rex

#if defined(__linux__) && defined(__aarch64__)
// -mtp=soft (the Switch flags): the thread pointer through a call; libnx has it on the console.
extern "C" __attribute__((naked)) void* __aarch64_read_tp() {
  __asm__("mrs x0, tpidr_el0\n\tret");
}
#endif

// renut-ultimate (port 147): the spin-wait hints with spin_hint_yield on (rex/ppc/context.h): nothing to yield to here.
extern "C" void rex_spin_hint(void) {}
