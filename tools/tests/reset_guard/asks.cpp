// What the guard asks for of its own words (port 1855, renut_reset_guard_ask_own). A run and the helper's walk: each line of the addresses they will read,
// once, and no other; nothing outside the array; every object before it is looked at. At a run's end: the next one's plan, its place in the table, its pages'
// cards. With the key off: none of them. The second argument: the helper takes its steps between the runs.
#include <cstdint>
#include <vector>
struct Event {
  bool look;             // an object looked at (`ea`), or an ask
  const void* p;
  uint32_t ea;
};
static std::vector<Event> events;
#define REX_RG_ASK(q) events.push_back({false, (q), 0})
#define REX_RG_ASK_NEAR(q) ((void)(q))
#define REX_RG_LOOKED(ea) events.push_back({true, nullptr, (ea)})
#include "host.h"
#include "../reset_guard.cpp"
#include <map>
#include <random>
#include <set>
using namespace rex::reset_guard;
using A = Cell<40, 1>;
using B = Cell<48, 4>;
static u8* M;
static std::mt19937_64 rng(1);
static u32 rnd(u32 n) { return u32(rng() % n); }
static void Mark(u32 ea) { if (M[ea >> 12]) M[ea >> 12] = 0; }
static void Put(u32 ea, u32 v) { v = __builtin_bswap32(v), std::memcpy(M + RgHost(ea), &v, 4), Mark(ea); }
static uintptr_t Line(const void* p) { return uintptr_t(p) >> 6; }
static int bad = 0, at_case = 0, at_round = 0;
static void Say(const char* what) { if (++bad < 6) std::printf("case %d round %d: %s\n", at_case, at_round, what); }
struct Count2 { u64 lines = 0, runs = 0, nothing = 0, odd = 0; };
// The events of a run, or of a step of the helper, against the plans.
static void Judge(const std::vector<Plan*>& plans, const std::set<u32>& noted, Count2& c) {  // noted: what the helper gave the run the addresses of
  std::map<u32, std::pair<Plan*, u32>> where;
  for (Plan* pl : plans) for (u32 i = 0; i < pl->n; ++i) where[pl->ptr[i]] = {pl, i};
  std::set<uintptr_t> asked, want, got, odd;
  for (const Event& e : events) {
    if (!e.look) {
      bool fresh = asked.insert(Line(e.p)).second;
      for (Plan* pl : plans) {
        const auto a = uintptr_t(e.p), from = uintptr_t(pl->ptr);
        if (a < from || a >= from + 4 * (2 * u64(pl->n) + 8)) continue;
        if (a >= from + 4 * u64(pl->n)) Say("an ask behind the addresses");
        if (!fresh) Say("a line of the addresses asked for twice");
        got.insert(Line(e.p));
      }
      continue;
    }
    const auto [pl, i] = where.at(e.ea + 40);
    if (!asked.count(Line(M + (e.ea + 40)))) Say("an object looked at that nobody asked for");
    if (noted.count(e.ea + 40)) odd.insert(Line(pl->ptr + i)), ++c.odd;
    else want.insert(Line(pl->ptr + i));
  }
  if (!g_ask_own) return got.empty() ? void() : Say("addresses asked for with the key off");
  for (uintptr_t l : want) if (!got.count(l) && !odd.count(l)) Say("a line of addresses is read that nobody asked for");
  for (uintptr_t l : got) if (!want.count(l) && !odd.count(l)) Say("a line of addresses asked for that nobody reads");
  c.lines += got.size(), ++c.runs, c.nothing += want.empty();
}
int main(int argc, char** argv) {
  const int cases = argc > 1 ? std::atoi(argv[1]) : 40;
  const bool helped = argc > 2;
  M = static_cast<u8*>(std::malloc(kAll));
  g_on = true, g_settle = 0, g_verify_every = 0, g_patience = false, g_ahead = 32, g_least_period = 0, g_most_period = ~0ull >> 2;
  Count2 mine, its;
  for (int c = 0; c < cases && bad < 6; ++c) {
    at_case = c;
    std::memset(M, 0, kAll);
    Site& s = site<0x1000>;
    g_ask_own = c % 4 != 3;
    struct L { u32 list, n; std::vector<u32> obj; };
    std::vector<L> ls(2 + rnd(4));
    u32 at = 0x4000;
    for (L& l : ls) {
      l.n = 100 + rnd(500), l.list = 0xA0000000u + u32(kPhys) - 0x40000 + u32(&l - ls.data()) * 0x3000 + 0x400;
      const u32 step = 56 + rnd(12) * 8;
      for (u32 i = 0; i < l.n; ++i, at += step) {
        if ((at & 0xFFF) > 0xFC8) at = (at | 0xFFF) + 1;  // (no object over a page's end)
        l.obj.push_back(0xA0000000u + at), Put(l.list + 4 * i, l.obj[i]);
      }
      at += rnd(3) * 4096;
    }
    std::vector<Plan*> last;  // the plans of the round before, in order
    for (int round = 0; round < 24; ++round) {
      at_round = round;
      std::vector<Plan*> now;
      const auto Plans = [&] { std::vector<Plan*> v; for (auto& p : s.plan) if (Plan* q = p.load(); q && q->state == 1) v.push_back(q); return v; };
      for (const L& l : ls) {
        for (u32 k = rnd(4); k--;) Put(l.obj[rnd(l.n)] + (rnd(2) ? 48 : 4), u32(rng()));
        const u64 v[] = {0, 0};
        std::set<u32> noted;
        for (Plan* q : Plans())
          for (u32 k = 0; k < q->pages && q->list == l.list && q->ahead == 2; ++k)
            for (u32 i = 0, m = (q->found[k].head != kNotSeen ? q->found[k].head : 0) + (q->found[k].rest != kNotSeen ? q->found[k].rest : 0); i < m; ++i) noted.insert(q->odd[q->found[k].at + i]);
        events.clear();
        const bool ran = Run<decltype(&Mark), A, B>(M, s, 0x1000, l.list, l.n, v, nullptr, 0, &Mark);
        if (!ran) for (const u32 o : l.obj) { if (M[RgHost(o + 40)]) M[RgHost(o + 40)] = 0, Mark(o + 40); if (u32 x; std::memcpy(&x, M + RgHost(o + 48), 4), x) Put(o + 48, 0); }
        Plan* pl = nullptr;
        for (auto& p : s.plan) if (Plan* q = p.load(); q && q->list == l.list) pl = q;
        now.push_back(pl);
        if (!ran || !pl || pl->loose != l.n) continue;
        Judge(Plans(), noted, mine);
        // The run that comes next (known from the second round on, once every list has its plan).
        Plan* const next = round >= 2 && last.size() == ls.size() ? last[now.size() % ls.size()] : nullptr;
        if (!next || pl->next.plan != next || !g_ask_own) continue;
        std::set<uintptr_t> all;
        for (const Event& e : events) if (!e.look) all.insert(Line(e.p));
        for (size_t o = 0; o < offsetof(Plan, odd) + 64; o += 4) if (!all.count(Line(reinterpret_cast<const u8*>(next) + o))) { Say("a line of the next plan is not asked for"); break; }
        for (auto& p : s.plan) if (p.load() == next && !all.count(Line(&p))) Say("the next plan's place is not asked for");
        for (const u32 p : {next->page[0].p, next->page[0].p + next->pages - 1})
          for (const u8* q : {M + 0xA0000 + p, M + 0xC0000 + p, M + 0xE0000 + p - 1, M + 0x7F000 + p}) if (!all.count(Line(q))) Say("the next pages' cards are not asked for");
      }
      last = now;
      for (u32 k = helped ? rnd(12) : 0; k--;) {  // what the helper finds: written before it comes
        const L& l = ls[rnd(u32(ls.size()))];
        Put(l.obj[rnd(l.n)] + 48, u32(rng()));
      }
      for (u32 k = helped ? rnd(3) * 2 * u32(ls.size()) : 0; k--;) {
        events.clear();
        AheadWork(Ticks() + (1ull << 40));
        if (!events.empty()) Judge(Plans(), {}, its);
      }
    }
    while (helped && AheadWork(Ticks() + (1ull << 40)) != ~0ull) {}
    for (auto& p : s.plan) if (Plan* q = p.exchange(nullptr)) std::free(q->ptr), std::free(q->page), std::free(q->found), delete q;
    s.before = nullptr, s.builds = 0, s.runs = 0;
  }
  std::printf("%s: %d cases; runs %llu, lines of addresses asked for %llu, with nothing to look at %llu, objects from the helper %llu; the helper's walks %llu, lines %llu\n", bad ? "FAILED" : "ok", cases,
              (unsigned long long)mine.runs, (unsigned long long)mine.lines, (unsigned long long)mine.nothing, (unsigned long long)mine.odd, (unsigned long long)its.runs, (unsigned long long)its.lines);
  return bad != 0 || mine.runs < 100 || !mine.lines || !mine.nothing || (helped && (!mine.odd || its.lines < 100));  // (what never came up has not been tested)
}
