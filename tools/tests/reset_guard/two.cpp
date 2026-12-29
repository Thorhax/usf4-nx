// Two threads: the writer stores a flag into an object, looks at the page's card as a guest store does, and says so (release); the guard's thread runs all the
// time, and a run that began after the word came must find the flag and take it back. With a second argument (port 1852) the runs are some 50 microseconds apart, and a
// third thread is the trail's helper: it arms and looks in between, the writer stores at any moment.
#include "host.h"
#include "../reset_guard.cpp"
#include <thread>
using namespace rex::reset_guard;
static u8* M;
static void Mark(u32 ea) { volatile u8* c = M + (ea >> 12); if (*c) *c = 0; }
int main(int argc, char** argv) {
  M = (u8*)std::calloc(1, kAll);
  g_on = true;
  g_settle = 20000;  // ns here
  const double secs = argc > 1 ? std::atof(argv[1]) : 5;
  const bool helped = argc > 2;
  g_least_period = 0, g_most_period = 1000000000;
  constexpr u32 n = 256, mgr = 0x40000000u, list = 0x40001000u;
  for (u32 i = 0; i < n; ++i) { const u32 x = __builtin_bswap32(0xA0002000u + i * 64); std::memcpy(M + RgHost(list + 4 * i), &x, 4); }
  std::atomic<u32> said{0}, heard{0};
  std::atomic<bool> stop{false};
  std::atomic<u32> spin{0};
  std::thread h([&] {
    if (!helped) return;
    while (!stop) {
      const u64 left = AheadWork(Ticks());
      if (left > 100000) std::this_thread::yield();
    }
  });
  std::thread w([&] {
    u64 x = 1;
    for (u32 k = 1; !stop; ++k) {
      x = x * 6364136223846793005ull + 1442695040888963407ull;
      const u32 o = 0xA0002000u + u32(x >> 40) % n * 64;
      for (u32 z = u32(x >> 33) & (helped ? 16383 : 1023); z--;) spin.fetch_add(0, std::memory_order_relaxed);
      volatile u8* a = M + RgHost(o);
      // another line first, so the flag's store waits in the store buffer while the card is read
      *(volatile u64*)(M + RgHost(0xA0100000u + (u32(x >> 20) & 0x1FFFC0u))) = x;
      *a = 7;
      Mark(o);
      said.store((k << 8) | (u32(x >> 40) % n), std::memory_order_release);
      while (heard.load(std::memory_order_acquire) != said.load(std::memory_order_relaxed) && !stop) {}
    }
  });
  u64 bad = 0, runs = 0, words = 0;
  const u64 t0 = Ticks();
  const u64 v[] = {0};
  const u32 keep[] = {mgr};
  u32 last = 0;
  while (double(Ticks() - t0) < secs * 1e9) {
    const u32 s = said.load(std::memory_order_acquire);
    if (!Run<decltype(&Mark), Cell<0, 1>>(M, site<1>, 1, list, n, v, keep, 1, &Mark))
      for (u32 i = 0; i < n; ++i) { const u32 o = 0xA0002000u + i * 64; if (M[RgHost(o)]) M[RgHost(o)] = 0, Mark(o); }
    ++runs;
    if (helped) for (const u64 t = Ticks(); Ticks() - t < 30000 + runs * 7919 % 40000;) {}
    if (s != last) {
      last = s, ++words;
      if (M[RgHost(0xA0002000u + (s & 255) * 64)]) { ++bad; M[RgHost(0xA0002000u + (s & 255) * 64)] = 0; }
      heard.store(s, std::memory_order_release);
    }
  }
  stop = true;
  w.join(), h.join();
  auto& s = site<1>;
  std::printf("%s: %llu runs, %llu words, %llu lost; looked at %.1f %%\n", bad ? "FAILED" : "ok", (unsigned long long)runs, (unsigned long long)words, (unsigned long long)bad, 100.0 * double(s.looked) / double(s.objects + !s.objects));
  return bad != 0;
}
