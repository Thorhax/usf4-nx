// Port 1483 (2026-12-27): app/src/blur_small_lists.h, the lists of the small-block allocator (#220).
// 1: ClassOf gives every size from 1 to 512 the class the branches before it gave. 2: beside the lists as they were before port 1483 (kept
// here): the same classes, no more of the arena carved and no sooner used up but for a chain or two, no thread with more free blocks than
// two chains; every count is its chain's length (port 1588). 2b: neither exchange follows a long chain's links. 3: eight
// threads allocate, pass on and free at random: no block is out twice, every block is as large as its class says, and at the end all are there.
// 4 (port 1486): 6000 threads that begin, allocate, free (some blocks of another thread's) and end, with destructors that still allocate and
// free after the lists went back: every carved block is in a global list at the end, and the arena stays small; without the end told, the
// same threads use it up. 5 (port 1588): threads that only allocate and threads that only free what those allocated, all of them ending again
// and again with lists half full, out of an arena too small for them: the global list and the arena are empty again and again.
//
//   clang++ -std=c++23 -O2 -Iapp/src tools/tests/small_lists_test.cpp -o small_lists_test && ./small_lists_test
#include "blur_small_lists.h"

#include <atomic>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <memory>
#include <random>
#include <thread>
#include <vector>

using namespace blur::small_alloc;

int failures = 0;
void Check(bool ok, const char* what) {
  std::printf("%s %s\n", ok ? "ok  " : "FAIL", what);
  if (!ok) ++failures;
}

constexpr uint32_t kKeepBefore = 128;
uint32_t ClassBefore(size_t n) {  // n in 1..512
  if (n <= 64) return uint32_t((n - 1) >> 4);
  if (n <= 128) return n <= 96 ? 4u : 5u;
  if (n <= 256) return n <= 192 ? 6u : 7u;
  return n <= 384 ? 8u : 9u;
}
void RefillBefore(Global& g, uint8_t* piece_class, List& l, uint32_t c) {
  uint32_t got = 0;
  while (got < kBatch && g.free[c]) {
    Node* n = g.free[c];
    g.free[c] = n->next;
    n->next = l.free;
    l.free = n;
    ++got;
  }
  const uint32_t size = kSize[c];
  while (got < kBatch) {
    if (!g.cursor[c] || g.cursor[c] + size > g.limit[c]) {
      if (!g.carve || g.carve + kPiece > g.end) {
        ++g.exhausted;
        break;
      }
      piece_class[size_t(g.carve - g.begin) / kPiece] = uint8_t(c);
      g.cursor[c] = g.carve;
      g.limit[c] = g.carve + kPiece;
      g.carve += kPiece;
    }
    Node* n = reinterpret_cast<Node*>(g.cursor[c]);
    g.cursor[c] += size;
    n->next = l.free;
    l.free = n;
    ++got;
  }
  l.count += got;
}
void GiveBackBefore(Global& g, List& l, uint32_t c, uint32_t keep) {
  std::lock_guard lock(g.mutex);
  while (l.count > keep) {
    Node* n = l.free;
    l.free = n->next;
    --l.count;
    n->next = g.free[c];
    g.free[c] = n;
  }
}

struct Arena {
  std::unique_ptr<uint8_t[]> raw;
  std::vector<uint8_t> classes;
  Global g;
  explicit Arena(size_t pieces) : raw(new uint8_t[(pieces + 1) * kPiece]), classes(pieces) {
    g.begin = g.carve = reinterpret_cast<uint8_t*>((reinterpret_cast<uintptr_t>(raw.get()) + kPiece - 1) & ~uintptr_t(kPiece - 1));
    g.end = g.begin + pieces * kPiece;
  }
};
struct Thread {  // before
  List of[kClasses];
};
const auto kNobody = [] {};
template <bool kNow, class T>
uint8_t* New(Arena& a, T& t, size_t n) {
  const uint32_t c = kNow ? ClassOf(n - 1) : ClassBefore(n);
  List& l = t.of[c];
  if (!l.free) {
    if constexpr (kNow) {  // (as blur_small_alloc.cpp)
      return reinterpret_cast<uint8_t*>(TakeSlow(a.g, a.classes.data(), t, c, kNobody));
    } else {
      std::lock_guard lock(a.g.mutex);
      RefillBefore(a.g, a.classes.data(), l, c);
    }
  }
  Node* const b = l.free;
  if (b) l.free = b->next, --l.count;
  return reinterpret_cast<uint8_t*>(b);
}
template <bool kNow, class T>
void Delete(Arena& a, T& t, uint8_t* p) {
  const uint32_t c = a.classes[size_t(p - a.g.begin) / kPiece];
  List& l = t.of[c];
  Node* const n = reinterpret_cast<Node*>(p);
  n->next = l.free;
  l.free = n;
  ++l.count;
  if constexpr (kNow) {
    if (l.count > kKeep) PutSlow(a.g, t, c, kNobody);
  } else if (l.count > kKeepBefore) {
    GiveBackBefore(a.g, l, c, kKeepBefore / 2);
  }
}
uint64_t Length(const Node* n) {
  uint64_t k = 0;
  for (; n; n = n->next) ++k;
  return k;
}
uint64_t Count(const List& l) { return l.count & ~kNotYet; }
bool Held(const ThreadLists& t, uint32_t c) {  // the counts are the chains' lengths
  return Length(t.of[c].free) == Count(t.of[c]) && Length(t.aside[c].free) == t.aside[c].count;
}
// The blocks of a class in the global list, and whether every chain is as long as it says and none too long. (Nobody else is there.)
uint64_t InGlobal(Global& g, uint32_t c, bool& ok) {
  uint64_t n = 0;
  for (const Node* f = g.free[c]; f; f = reinterpret_cast<const Node*>(uintptr_t(f->chain & ((uint64_t(1) << kLengthShift) - 1)))) {
    const uint64_t k = Length(f);
    ok &= k == f->chain >> kLengthShift && k <= kKeep + 1;
    n += k;
  }
  return n;
}

int main() {
  bool same = true;
  for (size_t n = 1; n <= kMaxSmall; ++n) {
    const uint32_t c = ClassOf(n - 1);
    same &= c == ClassBefore(n) && n <= kSize[c] && (c == 0 || n > kSize[c - 1]);
  }
  Check(same, "1: every size's class, and the class holds it");

  {
    // two threads' lists a side; the same calls on both sides
    auto now = std::make_unique<Arena>(16), before = std::make_unique<Arena>(16);
    ThreadLists tn[2];
    Thread tb[2];
    std::vector<std::pair<uint8_t*, uint8_t*>> out;
    std::mt19937 rng(1483);
    size_t classes = 0, none = 0, none_before = 0, news = 0, many = 0, carved = 0;
    for (int step = 0; step < 3000000; ++step) {
      const int who = rng() & 1;
      const bool grow = (step / 40000) % 2 == 0;
      if (out.empty() || rng() % 100 < (grow ? 56u : 44u)) {
        const size_t n = 1 + rng() % (rng() % 4 ? 96 : 512);
        uint8_t *const p = New<true>(*now, tn[who], n), *const q = New<false>(*before, tb[who], n);
        ++news;
        none += !p;
        none_before += !q;
        if (!p || !q) {
          if (p) Delete<true>(*now, tn[who], p);
          if (q) Delete<false>(*before, tb[who], q);
          continue;
        }
        classes += now->classes[size_t(p - now->g.begin) / kPiece] != before->classes[size_t(q - before->g.begin) / kPiece];
        out.push_back({p, q});
      } else {
        const size_t k = rng() % 3 ? out.size() - 1 - rng() % std::min<size_t>(out.size(), 50) : rng() % out.size();
        Delete<true>(*now, tn[who], out[k].first), Delete<false>(*before, tb[who], out[k].second);
        out[k] = out.back();
        out.pop_back();
      }
      for (uint32_t c = 0; c < kClasses; ++c) many += Count(tn[who].of[c]) + tn[who].aside[c].count > 2 * kKeep + 1;
      if (now->g.carve > before->g.carve) ++carved;
    }
    std::printf("  %zu blocks, %zu times none left (before %zu), %zu classes that differ, %zu times too many, %zu steps with more pieces carved\n", news,
                none, none_before, classes, many, carved);
    Check(!classes && !many && none_before && none <= none_before + none_before / 20, "2: the same classes, no more held, used up no sooner");
    Check(carved * 100 < 3000000, "2: no more of the arena carved (but for a moment)");
    bool held = true;
    for (uint32_t c = 0; c < kClasses; ++c) {
      for (int who = 0; who < 2; ++who) held &= Held(tn[who], c);
      InGlobal(now->g, c, held);
    }
    Check(held, "2: every count is its chain's length");
  }
  {
    // Every link but a chain's first leads nowhere while the lists fill, are handed back and taken: whoever followed one would crash.
    auto a = std::make_unique<Arena>(4);
    ThreadLists give, take;
    std::vector<uint8_t*> p;
    for (int k = 0; k < 400; ++k) p.push_back(New<true>(*a, take, 16));
    Node* const nowhere = reinterpret_cast<Node*>(uintptr_t(0x10));
    std::vector<std::pair<Node*, Node*>> cut;  // (block, its link)
    size_t handed = 0;
    for (uint8_t* q : p) {
      if (Node* const second = give.of[0].free) {  // the next delete makes it the second
        cut.push_back({second, second->next});
        second->next = nowhere;
      }
      const Node* const aside = give.aside[0].free;
      Delete<true>(*a, give, q);
      handed += give.aside[0].free != aside;
    }
    while (take.of[0].free || take.aside[0].free) New<true>(*a, take, 16);
    const uint8_t* carve = a->g.cursor[0];
    New<true>(*a, take, 16);  // a refill: two of the chains
    Check(handed >= 5 && carve == a->g.cursor[0] && take.of[0].count == kKeep && take.aside[0].count == kKeep + 1,
          "2b: a chain is handed back and taken without its links being followed");
    for (auto& [n, next] : cut) n->next = next;
    // Chains of one block (threads that ended): one refill joins them, not to a long one.
    auto b = std::make_unique<Arena>(4);
    ThreadLists u;
    std::vector<uint8_t*> q;
    for (int k = 0; k < 40; ++k) q.push_back(New<true>(*b, u, 16));
    for (int k = 0; k < 40; ++k) {
      ThreadLists ends;
      Delete<true>(*b, ends, q[size_t(k)]);
      EndOfThread(b->g, ends);
    }
    ThreadLists v;
    New<true>(*b, v, 16);
    bool ok = v.of[0].count == kFew - 1 && v.aside[0].count == 1 && Held(v, 0);
    Check(ok && InGlobal(b->g, 0, ok) == 40 - kFew - 1 && ok, "2b: short chains are joined");
    Node one{nullptr, 0};
    b->g.free[0] = nullptr;
    ThreadLists w, x;
    std::vector<uint8_t*> full;
    for (uint32_t k = 0; k < kKeep + 1; ++k) full.push_back(New<true>(*b, w, 16));
    for (uint8_t* f : full) Delete<true>(*b, x, f);
    PushChain(b->g, 0, x.aside[0]);
    PushChain(b->g, 0, {&one, 1});
    ThreadLists y;
    New<true>(*b, y, 16);
    Check(y.of[0].count == 0 && y.aside[0].count == kKeep + 1, "2b: but not to a long one");
  }
  {
    auto a = std::make_unique<Arena>(256);
    constexpr int kThreads = 8;
    std::atomic<uint8_t*> passed[256]{};
    std::atomic<uint64_t> wrong{0}, total{0};
    std::vector<ThreadLists> lists(kThreads);
    std::vector<std::thread> threads;
    for (int id = 0; id < kThreads; ++id)
      threads.emplace_back([&, id] {
        std::mt19937 rng(unsigned(id) * 977 + 5);
        ThreadLists& t = lists[size_t(id)];
        std::vector<uint8_t*> mine;
        const auto Drop = [&](uint8_t* p) {
          const uint32_t size = kSize[a->classes[size_t(p - a->g.begin) / kPiece]];
          for (uint32_t i = 9; i < size; ++i) wrong += p[i] != p[8];  // nobody else wrote into it
          Delete<true>(*a, t, p);
        };
        for (int step = 0; step < 400000; ++step) {
          if (mine.size() < 400 && rng() % 2) {
            const size_t n = 1 + rng() % 512;
            uint8_t* p = New<true>(*a, t, n);
            if (!p) continue;
            const uint32_t size = kSize[a->classes[size_t(p - a->g.begin) / kPiece]];
            wrong += size < n;
            std::memset(p, int(rng()), size);
            std::memset(p + 8, id * 16 + int(rng() % 16), size - 8);
            ++total;
            if (rng() % 3 == 0) {  // another thread frees it
              if (uint8_t* old = passed[rng() % 256].exchange(p)) Drop(old);
            } else {
              mine.push_back(p);
            }
          } else if (!mine.empty()) {
            const size_t k = rng() % mine.size();
            Drop(mine[k]);
            mine[k] = mine.back();
            mine.pop_back();
          }
        }
        for (uint8_t* p : mine) Drop(p);
      });
    for (auto& t : threads) t.join();
    for (auto& p : passed)
      if (uint8_t* q = p.load()) Delete<true>(*a, lists[0], q);
    bool all = true;
    for (uint32_t c = 0; c < kClasses; ++c) {
      uint64_t have = InGlobal(a->g, c, all), carved = 0;
      for (const ThreadLists& t : lists) all &= Held(t, c), have += Count(t.of[c]) + t.aside[c].count;
      for (size_t k = 0; k < size_t(a->g.carve - a->g.begin) / kPiece; ++k)
        if (a->classes[k] == c) carved += kPiece / kSize[c];
      if (a->g.cursor[c]) carved -= uint64_t(a->g.limit[c] - a->g.cursor[c]) / kSize[c];
      all &= have == carved;
    }
    std::printf("  %llu blocks by eight threads, %llu wrong\n", (unsigned long long)total.load(), (unsigned long long)wrong.load());
    Check(!wrong.load() && total.load() > 1000000, "3: no block out twice, each large enough");
    Check(all, "3: at the end every carved block is in a list, once");
  }
  {
    // Three threads allocate, three free, a ring between them; each of the six ends after some hundred blocks and comes again with new lists.
    auto a = std::make_unique<Arena>(1);
    constexpr size_t kBytes = 48;
    constexpr uint32_t kClass = 2;
    constexpr uint64_t kBlocks = 600000;
    std::atomic<uint8_t*> ring[2048]{};
    std::atomic<uint64_t> made{0}, freed{0}, wrong{0}, none{0}, few{0}, full{0};
    std::vector<std::thread> threads;
    const auto EndNow = [&](ThreadLists& t) {
      for (const List* l : {&t.of[kClass], &t.aside[kClass]})
        if (const uint64_t n = Count(*l)) ++(n < kKeep ? few : full);
      EndOfThread(a->g, t);
    };
    for (int id = 0; id < 6; ++id)
      threads.emplace_back([&, id] {
        std::mt19937 rng(unsigned(id) + 1588);
        while (id < 3 ? made.load() < kBlocks : freed.load() < kBlocks) {
          ThreadLists t;
          for (uint32_t left = 1 + rng() % 300; left; --left) {
            if (id < 3) {
              if (made.fetch_add(1) >= kBlocks) {
                --made;
                break;
              }
              uint8_t* p;
              while (!(p = New<true>(*a, t, kBytes))) ++none, std::this_thread::yield();
              const uint64_t mark = reinterpret_cast<uintptr_t>(p) * 0x9E3779B97F4A7C15u + uint64_t(id);
              for (size_t k = 0; k < kBytes; k += 8) std::memcpy(p + k, &mark, 8);
              for (uint32_t at = rng();; ++at) {
                uint8_t* empty = nullptr;
                if (ring[at % 2048].compare_exchange_strong(empty, p)) break;
                if (at % 2048 == 0) std::this_thread::yield();
              }
            } else {
              uint8_t* p = nullptr;
              for (uint32_t at = rng(); !p && freed.load() < kBlocks; ++at) {
                p = ring[at % 2048].exchange(nullptr);
                if (at % 2048 == 0) std::this_thread::yield();
              }
              if (!p) break;
              uint64_t mark[kBytes / 8];
              std::memcpy(mark, p, kBytes);
              for (uint64_t m : mark) wrong += m != mark[0];  // whole, and this block's own
              wrong += mark[0] - reinterpret_cast<uintptr_t>(p) * 0x9E3779B97F4A7C15u > 2;
              Delete<true>(*a, t, p);
              ++freed;
            }
          }
          EndNow(t);
        }
      });
    for (auto& t : threads) t.join();
    bool chains = true;
    const uint64_t have = InGlobal(a->g, kClass, chains), carved = uint64_t(a->g.cursor[kClass] - a->g.begin) / kBytes;
    std::printf("  %llu blocks from three threads freed by three others, %llu times none left; %llu lists handed over half full, %llu full; %llu of %llu "
                "blocks back\n", (unsigned long long)freed.load(), (unsigned long long)none.load(), (unsigned long long)few.load(),
                (unsigned long long)full.load(), (unsigned long long)have, (unsigned long long)carved);
    Check(!wrong.load() && made.load() == kBlocks && freed.load() == kBlocks, "5: each block out once at a time, whole");
    Check(chains && have == carved && few.load() > 1000 && full.load() > 100 && none.load() > 100, "5: half-full lists handed over, none left at times, every block back, every chain as long as it says");
  }
  for (const bool tell : {true, false}) {
    auto a = std::make_unique<Arena>(48);
    std::atomic<uint8_t*> passed[64]{};
    std::atomic<uint64_t> none{0}, blocks{0}, wrong{0};
    // new and delete as blur_small_alloc.cpp has them
    const auto NewT = [&](ThreadLists& t, size_t n, auto&& arrive) {
      List& l = t.of[ClassOf(n - 1)];
      Node* const b = l.free;
      if (!b) return reinterpret_cast<uint8_t*>(TakeSlow(a->g, a->classes.data(), t, ClassOf(n - 1), arrive));
      l.free = b->next, l.count = l.count - 1;
      return reinterpret_cast<uint8_t*>(b);
    };
    const auto DeleteT = [&](ThreadLists& t, uint8_t* p, auto&& arrive) {
      const uint32_t c = a->classes[size_t(p - a->g.begin) / kPiece];
      List& l = t.of[c];
      Node* const n = reinterpret_cast<Node*>(p);
      n->next = l.free;
      l.free = n;
      if (++l.count > kKeep) PutSlow(a->g, t, c, arrive);
    };
    for (int round = 0; round < 750; ++round) {
      std::vector<std::thread> threads;
      for (int id = 0; id < 8; ++id)
        threads.emplace_back([&, id, round] {
          std::mt19937 rng(unsigned(round * 8 + id));
          ThreadLists t;
          int arrived = 0;
          const auto arrive = [&] { ++arrived; };
          std::vector<uint8_t*> mine;
          const int steps = round % 5 == 0 ? 2000 : 60;
          if (id == 0)  // a thread that only frees
            for (auto& p : passed)
              if (uint8_t* q = p.exchange(nullptr)) DeleteT(t, q, arrive);
          for (int k = 0; k < steps && id; ++k) {
            if (rng() % 5 < 3) {
              const size_t n = 1 + rng() % 512;
              uint8_t* p = NewT(t, n, arrive);
              if (!p) {
                ++none;
                continue;
              }
              ++blocks;
              wrong += kSize[a->classes[size_t(p - a->g.begin) / kPiece]] < n;
              std::memset(p, id, n);
              if (rng() % 4 == 0) p = passed[rng() % 64].exchange(p);
              if (p) mine.push_back(p);
            } else if (!mine.empty()) {
              DeleteT(t, mine.back(), arrive);
              mine.pop_back();
            }
          }
          uint8_t* late = mine.empty() ? nullptr : mine.back();
          if (late) mine.pop_back();
          for (uint8_t* p : mine) DeleteT(t, p, arrive);
          bool has = false;
          for (const List& l : t.of) has |= l.free != nullptr;
          for (const List& l : t.aside) has |= l.free != nullptr;
          wrong += has && !arrived;  // blocks, and nobody would be told at the end
          if (!tell) {
            if (late) DeleteT(t, late, arrive);
            return;
          }
          if (arrived) EndOfThread(a->g, t);
          if (!arrived) return void(wrong += late != nullptr);
          if (late) DeleteT(t, late, arrive);  // a later destructor's
          uint8_t* again = NewT(t, 1 + rng() % 512, arrive);
          if (again) DeleteT(t, again, arrive);
          for (const List& l : t.of) wrong += l.free != nullptr;
          for (const List& l : t.aside) wrong += l.free != nullptr;
        });
      for (auto& t : threads) t.join();
    }
    uint64_t lost = 0;
    bool chains = true;
    for (auto& p : passed) lost += p.load() != nullptr;
    const uint64_t out = lost;
    for (uint32_t c = 0; c < kClasses; ++c) {
      for (size_t k = 0; k < size_t(a->g.carve - a->g.begin) / kPiece; ++k)
        if (a->classes[k] == c) lost -= kPiece / kSize[c];
      if (a->g.cursor[c]) lost += uint64_t(a->g.limit[c] - a->g.cursor[c]) / kSize[c];
      lost += InGlobal(a->g, c, chains);
    }
    std::printf("  ends told: %d: %llu blocks by 6000 threads, %zu of 48 pieces used, %lld blocks lost, %llu still out, %llu times none left\n", tell,
                (unsigned long long)blocks.load(), size_t(a->g.carve - a->g.begin) / kPiece, -(long long)lost, (unsigned long long)out,
                (unsigned long long)none.load());
    if (tell) Check(!wrong.load() && lost == 0 && !none.load() && chains, "4: threads that end give everything back");
    else Check(!wrong.load() && none.load() > 0, "4: (without that the arena is used up)");
  }
  std::printf("small_lists_test: %s\n", failures ? "FAIL" : "PASS");
  return failures != 0;
}
