// One thread: random lists, random writers (every view, unaligned over a page's end, one mark for a group of 256 bytes), against the plain loop on a mirror.
#include "host.h"
static void Looked();
#define REX_RG_LOOKED(p) Looked()
static bool Away(const uint8_t* h);
#define REX_RG_AWAY(h) Away(h)
#include "../reset_guard.cpp"
#include <functional>
#include <random>
using namespace rex::reset_guard;
static u8 *M, *R;  // the guard's memory, the plain loop's
static std::mt19937_64 rng;
static u32 rnd(u32 n) { return u32(rng() % n); }
static void Mark(u32 ea) { if (M[ea >> 12]) M[ea >> 12] = 0; }
static bool helped = false;  // port 1852: the helper's steps, at any place between two of the test's
static u32 away = 0;  // a physical page the helper cannot read at the moment (0: none)
static bool Away(const u8* h) { return away && size_t(h - M) >> 12 == 0x100 + away; }
static bool helping = false;
static std::function<void()> within;  // the game's thread at any object the helper looks at: a list changed, all of them run
static void Looked() {
  if (!helping || !within || rnd(4000)) return;
  helping = false, within(), helping = true;
}
static void Help() {
  if (!helped) return;
  helping = true;
  away = rnd(3) ? 0 : 1 + rnd(60);
  for (u32 k = rnd(4); k--;) AheadWork(Ticks() + (1ull << 40));
  helping = false;
}
static void Put(u32 ea, const void* p, u32 n, bool mark = true) {
  std::memcpy(M + RgHost(ea), p, n), std::memcpy(R + RgHost(ea), p, n);
  if (mark) Mark(ea);
}
static u32 View(u32 phys) {  // a guest address of a physical one, through a view at random
  switch (rnd(4)) {
    case 0: return 0xA0000000u + phys;
    case 1: return 0xC0000000u + phys;
    case 2: return phys >= 0x1000 ? 0xE0000000u + phys - 0x1000 : 0xA0000000u + phys;
    default: return 0x7F000000u + phys;
  }
}
struct L { u32 list, n, mgr; std::vector<u32> obj; };
template <class... C>
static void Loop(u8* base, u32 mgr, const u64* v, bool guard) {
  const auto r32 = [&](u32 ea) { u32 x; std::memcpy(&x, base + RgHost(ea), 4); return __builtin_bswap32(x); };
  u32 i = 0;
  const u32 n = r32(mgr + 4);
  if (guard && n > kLeast) {
    const u32 keep[] = {mgr, mgr + 4};
    if (Run<decltype(&Mark), C...>(base, site<0x1000u + sizeof...(C) * 16 + u32(std::get<0>(std::tuple<C...>()).size)>, 0x1000, r32(mgr), n - 1, v, keep, 2, &Mark)) i = n - 1;
  }
  do {
    const u32 p = r32(r32(mgr) + 4 * i);
    [&]<size_t... I>(std::index_sequence<I...>) {
      ((Load<C>(base + RgHost(p + C::off)) != Turned<C>(v[I]) ? (Store<C>(base + RgHost(p + C::off), Turned<C>(v[I])), guard ? Mark(p + C::off) : void()) : void()), ...);
    }(std::make_index_sequence<sizeof...(C)>{});
    ++i;
  } while (int32_t(i) < int32_t(r32(mgr + 4)));
}
template <class... C>
static int Case(u64 seed) {
  rng.seed(seed);
  std::memset(M, 0, kAll);
  for (size_t i = 0x100000; i < kAll; i += 8) { const u64 x = rnd(4) ? 0 : rng(); std::memcpy(M + i, &x, 8); }
  std::memcpy(R, M, kAll);
  for (u32 i = 0; i < 0x100000; ++i) M[i] = rnd(2);  // Renut's bits
  u64 v[4] = {};
  const bool zero = rnd(3) != 0;
  const auto Vals = [&] { u32 i = 0; ((v[i++] = zero ? 0 : (rng() & (C::size == 8 ? ~0ull : (1ull << (8 * C::size)) - 1))), ...); };
  Vals();
  std::vector<L> ls(1 + rnd(4));
  u32 at = 0x2000 + rnd(64) * 16;
  const u32 lay = rnd(8);
  u32 heap = 0x40000000u;
  for (L& l : ls) {
    l.n = 65 + rnd(700);
    if (rnd(4) == 0) at = 0x2000 + rnd(200) * 4096 + rnd(4096) / 8 * 8;
    const u32 step = 16 + rnd(16) * 8;
    for (u32 i = 0; i < l.n; ++i) {
      u32 ea = View(at);
      if (lay == 1 && rnd(20) == 0) ea = 0x40080000u + rnd(0x7F000) / 8 * 8;
      if (lay == 2 && i && rnd(50) == 0) ea = l.obj[rnd(i)];
      if (lay == 3 && i && rnd(200) == 0) ea = l.obj[rnd(i)] + 4;
      l.obj.push_back(ea);
      at += step + (rnd(3) ? 0 : 16);
      if (at > kPhys - 0x40000) at = 0x2000;
    }
    if (rnd(3) == 0) std::shuffle(l.obj.begin(), l.obj.end(), rng);
    l.mgr = heap, heap += 16;
    if (rnd(3)) l.list = View(kPhys - 0x40000 + u32(&l - ls.data()) * 0x3000 + (rnd(2) ? rnd(70) : rnd(1000)) * 4);
    else l.list = 0x40001000u + u32(&l - ls.data()) * 0x3000;
    const u32 w[] = {__builtin_bswap32(l.list), __builtin_bswap32(l.n)};
    Put(l.mgr, w, 8);
    for (u32 i = 0; i < l.n; ++i) { const u32 x = __builtin_bswap32(l.obj[i]); Put(l.list + 4 * i, &x, 4); }
  }
  // Port 1560: an object written again and again (its page is watched at every eighth run only), now and then another one.
  const auto Any = [&] { const L& l = ls[rnd(u32(ls.size()))]; return l.obj[rnd(l.n)]; };
  u32 busy[3] = {Any(), Any(), Any()};
  within = [&] {
    const L& l = ls[rnd(u32(ls.size()))];
    const u32 x = __builtin_bswap32(l.obj[rnd(l.n)]), y = u32(rng());
    if (rnd(2)) Put(l.list + 4 * rnd(l.n), &x, 4);
    if (rnd(2)) Put(Any() + rnd(8) * 4, &y, 4);
    for (const L& k : ls) Loop<C...>(M, k.mgr, v, true), Loop<C...>(R, k.mgr, v, false);
  };
  for (int step = 0; step < 150; ++step) {
    Help();
    for (u32& o : busy) {
      if (rnd(40) == 0) o = Any();
      const u32 x = u32(rng());
      if (step % 50 < 40 && rnd(30)) Put(o + rnd(8) * 4, &x, 4);
    }
    if (rnd(6) == 0) {  // a group of 256 bytes with one mark at its start, which lies in front of a list's page or in the list: some of the list's words change
      const L& l = ls[rnd(u32(ls.size()))];
      if (l.list >= 0x7F000000u) {
        const u32 lp = u32(RgHost(l.list) - 0x100000), page = lp & ~4095u, e = (rnd(2) ? page : lp) - rnd(65) * 4;
        u8 now[256];
        std::memcpy(now, M + RgHost(View(e)), 256);
        for (u32 i = 0; i < 256; i += 4)
          if (e + i >= lp && e + i < lp + 4 * l.n && rnd(3) == 0) { const u32 x = __builtin_bswap32(l.obj[rnd(l.n)]); std::memcpy(now + i, &x, 4); }
        const u32 v = View(e);
        if (RgHost(v) + 256 <= kAll - kHeap) Put(v, now, 256);
      }
    }
    for (u32 k = rnd(12); k--;) {
      Help();
      const L& l = ls[rnd(u32(ls.size()))];
      const u32 o = l.obj[rnd(l.n)];
      u8 junk[256];
      for (u8& b : junk) b = u8(rng());
      const u32 phys = o >= 0x7F000000u ? u32(RgHost(o) - 0x100000) : 0;
      switch (rnd(9)) {
        case 0: case 1: case 2: { const u32 e = (phys ? View(phys) : o) + rnd(56); Put(e, junk, 1u << rnd(4)); break; }
        case 3: if (phys) { const u32 e = View((phys | 4095) - rnd(3)); Put(e, junk, 4 + rnd(12)); } break;                 // over the page's end
        case 4: if (phys) { const u32 e = View((phys & ~4095u) - rnd(250) - 1); if (RgHost(e) >= 0x101000) Put(e, junk, 256); } break;  // a group with one mark
        case 5: { const u32 x = __builtin_bswap32(l.obj[rnd(l.n)]); if (rnd(4) == 0) Put(l.list + 4 * rnd(l.n), &x, 4); break; }
        case 6: if (rnd(20) == 0) { const u32 x = __builtin_bswap32(65 + rnd(l.n - 64)); Put(l.mgr + 4, &x, 4); } break;
        case 7: if (rnd(30) == 0 && !zero) Vals(); break;
        case 8: { const u32 p = 0xA0000u + rnd(kPhys >> 12); M[p] = (M[p] & ~1) | u8(rnd(2)); break; }                         // Renut, bit 0 only
      }
    }
    for (const L& l : ls) {
      if (rnd(8) == 0) continue;
      if (rnd(4) == 0) Help();
      Loop<C...>(M, l.mgr, v, true), Loop<C...>(R, l.mgr, v, false);
    }
    if (std::memcmp(M + 0x100000, R + 0x100000, kAll - 0x100000)) return std::printf("seed %llu step %d: memory differs\n", (unsigned long long)seed, step), 1;
  }
  return 0;
}
template <class S> static void Tell(S& s) {
  std::printf("runs %llu objects %llu looked %.1f %% stored %llu builds %llu fallbacks %llu verified %llu wrong %llu\n", (unsigned long long)s.runs, (unsigned long long)s.objects,
              100.0 * double(s.looked) / double(s.objects + !s.objects), (unsigned long long)s.stored, (unsigned long long)s.builds, (unsigned long long)s.fallbacks, (unsigned long long)s.verified, (unsigned long long)s.wrong);
  for (auto& p : s.plan) if (Plan* q = p.exchange(nullptr)) std::free(q->ptr), std::free(q->page), std::free(q->found), delete q;
  s.before = nullptr;
}
int main(int argc, char** argv) {
  M = (u8*)std::malloc(kAll), R = (u8*)std::malloc(kAll);
  g_on = true, g_settle = 0, g_verify_every = argc > 2 ? std::atoi(argv[2]) : 0;
  const int old = argc > 3 ? std::atoi(argv[3]) : 0;  // port 1560's three parts taken back, a bit each
  if (old & 1) g_list_front_seldom = false;
  if (old & 2) g_ahead = 0;
  if (old & 4) g_patience = false;
  if (argc > 4) g_ahead = u32(std::atoi(argv[4]));
  helped = argc > 5 && std::atoi(argv[5]);
  g_least_period = 0, g_most_period = ~0ull >> 2;
  const int n = argc > 1 ? std::atoi(argv[1]) : 200;
  int bad = 0;
  u64 runs = 0, seen = 0, all = 0, before = 0;
  for (int i = 0; i < n && bad < 3; ++i) {
    switch (i % 4) {
#define CASE(...) { bad += Case<__VA_ARGS__>(i + 1); auto& s = site<0x1000u + std::tuple_size_v<std::tuple<__VA_ARGS__>> * 16 + u32(std::get<0>(std::tuple<__VA_ARGS__>()).size)>; while (helped && AheadWork(Ticks() + (1ull << 40)) != ~0ull) {} runs += s.runs, before += s.foreseen, s.foreseen = 0, seen += s.looked, all += s.objects; if (i < 4) Tell(s); for (auto& p : s.plan) if (Plan* q = p.exchange(nullptr)) std::free(q->ptr), std::free(q->page), std::free(q->found), delete q; s.before = nullptr, s.runs = 0, s.builds = 0, s.objects = 0, s.looked = 0; bad += s.wrong != 0; }
      case 0: { using A = Cell<40, 1>; using B = Cell<48, 4>; CASE(A, B) break; }
      case 1: { using A = Cell<0, 4>; CASE(A) break; }
      case 2: { using A = Cell<8, 8>; using B = Cell<-4, 2>; CASE(A, B) break; }
      case 3: { using A = Cell<1, 1>; using B = Cell<2, 2>; using D = Cell<4, 4>; CASE(A, B, D) break; }
    }
  }
  std::printf("%s: %d cases, guard runs %llu, objects looked at %.1f %%, by the helper %.1f %%\n", bad ? "FAILED" : "ok", n, (unsigned long long)runs, 100.0 * double(seen) / double(all + !all),
              100.0 * double(before) / double(all + !all));
  return bad != 0 || (helped && before * 20 < all);  // (a helper whose looks nobody takes would pass everything)
}
