// Port 1630 (2026-12-27): the draw stream (app/src/renut_engine/gpu/backend/draw_stream.h), the real class: one thread writes
// records of every size as the drawing thread does, another reads them in order as the render thread does, a small ring so
// that it is full most of the time. Every byte read is the one written; a full ring gives no place (and never waits); an empty,
// a single and a largest record; off and on again with records still unread; records read out of their turn (a renderer that stops)
// never free one that is not read. Port 1633: the laps: a reader that keeps up keeps the records in the ring's first part, one that
// is far behind has all of it; a new lap as soon as it may begin or only when the ring is used up; never a writer without room
// while nothing is left to read. Port 1636: the lines made ready for the next record (here a memset: RENUT_DRAW_STREAM_TEST) are free ones,
// before and behind the reader being told, with the reader at work. Port 1817: rows of records, each read as a whole and told of (RowDone): the next
// record at the ring's start unless something is unread; a row too long for that; records read out of their turn; with the reader at work.
// Build: clang++ -std=c++20 -O2 -I app/src tools/tests/draw_stream_test.cpp && ./a.out (exit 0: all pass)
#define RENUT_DRAW_STREAM_TEST 1
#include <algorithm>
#include <atomic>
#include <cstdio>
#include <cstring>
#include <deque>
#include <memory>
#include <random>
#include <thread>
#include <vector>

#include "renut_engine/gpu/backend/load_word.h"
#define private public  // (port 1873: MoreMatches looks at everything that a look for room sets)
#include "renut_engine/gpu/backend/draw_stream.h"
#undef private

using renut::gpu::DrawStream;
using renut::gpu::ImageStream;

namespace {
int g_fail = 0;
void Check(bool ok, const char *what) {
  if (!ok) {
    std::printf("FAIL: %s\n", what);
    ++g_fail;
  }
}
struct Head {
  uint64_t end, seed;
  uint32_t bytes, number;
};
uint8_t ByteOf(uint64_t seed, uint32_t i) { return uint8_t((seed * 0x9E3779B97F4A7C15ull >> 32) + i * 7u + (i >> 8)); }
void Fill(uint8_t *at, uint64_t seed, uint32_t bytes) {
  for (uint32_t i = sizeof(Head); i < bytes; ++i)
    at[i] = ByteOf(seed, i);
}
bool Same(const uint8_t *at, uint64_t seed, uint32_t bytes) {
  for (uint32_t i = sizeof(Head); i < bytes; ++i)
    if (at[i] != ByteOf(seed, i))
      return false;
  return true;
}
// A record as QueueStreamDraw writes one ('seed': one more each time: its number); null: no place.
template <typename Stream>
uint8_t *Write(Stream &s, uint64_t seed, uint32_t bytes, uint32_t number = 0) {
  uint8_t *const at = s.Begin();
  if (!at)
    return nullptr;
  s.ReadyWindow();  // (port 1639; it does nothing in the two older ways)
  Fill(at, seed, bytes);
  const Head h{s.EndOf(bytes), seed, bytes, number ? number : uint32_t(seed)};
  std::memcpy(at, &h, sizeof(h));
  s.Commit(h.end);
  return at;
}
Head Read(const uint8_t *at) {
  Head h;
  std::memcpy(&h, at, sizeof(h));
  return h;
}
template <typename Stream>
void Done(Stream &s, const uint8_t *at) {
  const Head h = Read(at);
  s.Done(h.number, h.end);
}

// The lines behind a record's end are made ready by Ready or by Commit, one of the two, and only as far as there is room; or by neither (port
// 1639: Windows; ports 1870, 1872: with kNone and kAsk no line is but by whoever writes the record).
template <typename DrawStream>
void MadeReady(typename DrawStream::ReadyWhen when) {
  using When = typename DrawStream::ReadyWhen;
  auto s = std::make_unique<DrawStream>();
  s->Make(DrawStream::kLeast);
  s->Use(true, true, when);
  uint8_t *const first = s->Begin();
  std::memset(first, 0xEE, DrawStream::kLeast);  // (all free yet)
  if (when != When::kStart)
    s->ReadyWindow();
  const auto zeroed = [&](uint64_t from) {
    uint64_t n = 0;
    while (from + n < DrawStream::kLeast && first[from + n] == 0)
      ++n;
    return n;
  };
  const uint64_t end = s->EndOf(300);
  s->Commit(end);
  Check(zeroed(0) == 0, "the window is the third way's alone");
  Check(zeroed(end) == (when == When::kBefore ? DrawStream::kAhead : 0), "Commit makes lines ready only when Ready does not");
  s->Ready(end);
  Check(zeroed(end) == (when == When::kStart || when == When::kNone || when == When::kAsk ? 0 : DrawStream::kAhead) && first[end - 1] == 0xEE, "the lines behind the record are ready");
  Check(s->OwnsLines() == (when == When::kStart), "whole lines are taken over in the third way alone");
}

// Port 1639: where a record begins, the lines from its start to kWindow are ready: each asked for once, none before the start, and all of them
// again when the record before went past them or a new lap has begun.
void Windows() {
  auto s = std::make_unique<DrawStream>();
  constexpr uint64_t kSize = DrawStream::kLeast, kW = DrawStream::kWindow;
  s->Make(kSize);
  s->Use(true);
  uint8_t *const base = s->Begin();
  std::mt19937 rng(5);
  uint64_t ready = 0;  // (a place in the lap: the lines before it are ready)
  uint32_t number = 0, wholes = 0, parts = 0, nones = 0, laps = 0;
  bool only = true, all = true;
  for (int i = 0; i < 20000; ++i) {
    uint8_t *const at = s->Begin();
    if (!at) {
      Check(false, "the reader keeps up: there is room");
      return;
    }
    const uint64_t from = uint64_t(at - base);
    if (from == 0 && i)
      ready = 0, ++laps;
    std::memset(base, 0xEE, kSize);
    s->ReadyWindow();
    const uint64_t begin = ready > from ? ready : from, end = from + kW;
    for (uint64_t k = 0; k < kSize; ++k)
      (k >= begin && k < end ? all : only) &= (base[k] == 0) == (k >= begin && k < end);
    ++(begin == from ? wholes : begin == end ? nones : parts);
    ready = end;
    std::memset(base, 0xEE, kSize);
    s->ReadyWindow();
    only = only && base[from] == 0xEE && base[end - 1] == 0xEE;  // (asked twice: nothing more)
    const uint32_t bytes = rng() % 30 == 0 ? 1 + rng() % uint32_t(DrawStream::kMost) : 1 + rng() % 900;
    const uint64_t done = s->EndOf(bytes);
    s->Commit(done);
    s->Done(++number, done);
  }
  Check(all, "a window's lines are ready");
  Check(only, "and no others are touched");
  Check(wholes > 300 && parts > 10000 && laps > 100, "windows: whole ones, parts and laps enough");
}

template <typename DrawStream>
void OneThread() {
  auto s = std::make_unique<DrawStream>();
  Check(!s->Begin(), "no memory: no place");
  Check(!s->Make(DrawStream::kLeast - 1), "too small a ring is not made");
  Check(s->Make(DrawStream::kLeast + 5000) && s->size() == DrawStream::kLeast, "the size is rounded down");
  Check(!s->Begin(), "not in use: no place");
  s->Use(true);
  // Full with nothing read: the places given are apart, and none is given past the ring.
  std::vector<uint8_t *> at;
  uint64_t seed = 1;
  while (uint8_t *const p = Write(*s, seed, uint32_t(DrawStream::kMost))) {
    at.push_back(p);
    ++seed;
  }
  Check(at.size() == DrawStream::kLeast / DrawStream::kMost, "a ring of largest records holds as many as fit");
  bool same = true;
  for (size_t i = 0; i < at.size(); ++i)
    same = same && Same(at[i], i + 1, uint32_t(DrawStream::kMost));
  Check(same, "a full ring's records are whole");
  Check(!s->Begin() && !s->Begin(), "full: no place, asked again: none");
  const typename DrawStream::Counts c = s->TakeCounts();
  Check(c.full == 3 && c.laps == 0, "the counts");
  // Off, read, on again: the positions go on.
  s->Use(false);
  for (uint8_t *p : at)
    Done(*s, p);
  Check(!s->Begin(), "off: no place though all is read");
  s->Use(true);
  uint8_t *const p = Write(*s, 77, sizeof(Head), uint32_t(seed));
  Check(p && Same(p, 77, sizeof(Head)) && s->head() % DrawStream::kLine == 0, "the smallest record after it");
}

// Port 1633: how much of the ring the records take: 'behind' of them unread at a time.
template <typename DrawStream>
void Laps(size_t behind, size_t behind_then, bool early, uint64_t least, uint64_t most) {
  auto s = std::make_unique<DrawStream>();
  constexpr uint64_t kSize = 1024 * 1024;
  s->Make(kSize);
  s->Use(true, early);
  std::deque<const uint8_t *> waiting;
  const uint8_t *first = nullptr;
  uint64_t reach = 0, none = 0;
  bool ok = true;
  for (uint64_t seed = 1; seed <= 20000; ++seed) {
    if (seed == 10000)
      behind = behind_then;  // (from here on the reader is further behind, or nearer)
    const uint32_t bytes = 200 + uint32_t(seed * 7919 % 700);
    uint8_t *const at = Write(*s, seed, bytes);
    if (!at) {
      ++none;
      continue;
    }
    if (!first)
      first = at;
    ok = ok && at >= first && s->Written(uint32_t(reinterpret_cast<uintptr_t>(at) + 13)) == at + 13;
    reach = std::max(reach, uint64_t(at - first) + bytes);
    waiting.push_back(at);
    while (waiting.size() > behind) {
      ok = ok && Same(waiting.front(), Read(waiting.front()).seed, Read(waiting.front()).bytes);
      Done(*s, waiting.front());
      waiting.pop_front();
    }
  }
  const typename DrawStream::Counts c = s->TakeCounts();
  Check(ok && !none && !c.full, "laps: every record as written, never without room");
  Check(c.laps > 0 && c.longest <= reach + DrawStream::kLine && reach <= kSize, "laps: counted");
  Check(reach >= least && reach <= most, "laps: the ring's part they take");
}
// Nothing left to read and still no room: that would be so for good. (The reader tells what it has read a kTell at a time.)
template <typename DrawStream>
void NeverStuck(uint32_t seed0, bool early) {
  auto s = std::make_unique<DrawStream>();
  s->Make(DrawStream::kLeast);
  s->Use(true, early);
  std::mt19937 rng(seed0);
  std::deque<const uint8_t *> waiting;
  uint64_t seed = 1, full = 0;
  for (int round = 0; round < 20000; ++round) {
    const int kind = int(rng() % 4);
    for (int k = 0; k < 400; ++k) {
      const uint32_t bytes = kind == 0 ? uint32_t(DrawStream::kMost) - rng() % 200 : kind == 1 ? uint32_t(sizeof(Head)) : uint32_t(sizeof(Head)) + rng() % 9000;
      uint8_t *const at = Write(*s, seed, bytes);
      if (!at) {
        ++full;
        break;
      }
      ++seed;
      waiting.push_back(at);
      if (rng() % 300 == 0)
        break;
    }
    for (; !waiting.empty(); waiting.pop_front())
      Done(*s, waiting.front());
    if (!s->Begin()) {
      Check(false, "never without room when all is read");
      return;
    }
  }
  Check(full > 1000 && seed > 20000, "often enough full to say so");
}

// Records of random sizes, read some behind, one thread doing both by turns: more than taken, taken to the last one.
template <typename DrawStream>
void ByTurns(uint32_t seed0) {
  auto s = std::make_unique<DrawStream>();
  s->Make(DrawStream::kLeast);
  s->Use(true);
  std::mt19937 rng(seed0);
  std::deque<const uint8_t *> waiting;
  uint64_t seed = 1, next = 1, none = 0, laps = 0;
  bool ok = true;
  for (int step = 0; step < 60000; ++step) {
    if (rng() % 97 == 0)
      s->Use(rng() % 3 != 0, rng() % 2, typename DrawStream::ReadyWhen(rng() % 5));
    else if (rng() % 40 == 0)
      s->Use(true, rng() % 2, typename DrawStream::ReadyWhen(rng() % 5));
    const uint32_t writes = rng() % 6, reads = rng() % 6 + (waiting.size() > 200 ? 3 : 0);
    for (uint32_t w = 0; w < writes; ++w) {
      const uint32_t bytes = rng() % 50 == 0 ? uint32_t(DrawStream::kMost) : uint32_t(sizeof(Head)) + rng() % 1500;
      uint8_t *const at = Write(*s, seed, bytes);
      if (!at) {
        ++none;
        break;
      }
      waiting.push_back(at);
      s->Ready(s->head());
      ++seed;
    }
    for (uint32_t r = 0; r < reads && !waiting.empty(); ++r) {
      const Head h = Read(waiting.front());
      ok = ok && h.seed == next && Same(waiting.front(), h.seed, h.bytes);
      ++next;
      Done(*s, waiting.front());
      waiting.pop_front();
    }
  }
  laps = s->TakeCounts().laps;
  Check(ok, "by turns: every record as written, in order");
  Check(none > 100 && laps > 100 && next > 50000, "by turns: full, and at its start again, often enough to count");
}

// Records read out of their turn, as pushes run in place while the renderer stops: whatever is not read is not written over.
void OutOfTurn(uint32_t seed0) {
  auto s = std::make_unique<DrawStream>();
  s->Make(DrawStream::kLeast);
  s->Use(true);
  std::mt19937 rng(seed0);
  std::deque<const uint8_t *> waiting;
  uint64_t seed = 1, none = 0;
  bool ok = true;
  for (int step = 0; step < 3000; ++step) {
    const bool stopping = step >= 2000;
    bool found_full = false;
    if (const uint8_t *const at = Write(*s, seed, uint32_t(sizeof(Head)) + rng() % 1500)) {
      ++seed;
      s->Ready(s->head());
      if (stopping && rng() % 2) {
        Done(*s, at);  // drawn at once, before the ones that wait
        continue;
      }
      waiting.push_back(at);
    } else {
      ++none;
      found_full = true;
    }
    for (const uint8_t *at : waiting)
      ok = ok && Same(at, Read(at).seed, Read(at).bytes);
    if (waiting.size() > 40 || (found_full && !stopping && !waiting.empty()) || (stopping && !waiting.empty() && rng() % 4 == 0)) {
      Done(*s, waiting.front());
      waiting.pop_front();
    }
  }
  Check(ok, "out of turn: what waits is as written");
  Check(none > 100 && seed > 2000, "out of turn: the ring fills up then, and gives no place");
}

// Port 1873: a row's first look in one piece is MoreRoom's: two rings with the same records, one that looks as the program does, one by MoreRoom alone:
// the same words in both after every step, whatever was unread, on or off, with a lap or none.
template <typename DrawStream>
void MoreMatches(uint32_t seed0) {
  using renut::gpu::StreamRows;
  auto a = std::make_unique<DrawStream>(), b = std::make_unique<DrawStream>();
  std::mt19937 rng(seed0);
  a->Make(DrawStream::kLeast);
  b->Make(DrawStream::kLeast);
  struct Record {
    uint32_t number;
    uint64_t end;
  };
  std::deque<Record> waiting;
  uint32_t number = 0;
  uint64_t straight = 0, other = 0;
  bool same = true;
  for (int step = 0; step < 400000; ++step) {
    if (step == 0 || rng() % 200 == 0) {
      const bool on = rng() % 8 != 0, early = rng() % 2;
      const auto rows = rng() % 6 == 0 ? StreamRows::kNone : rng() % 3 ? StreamRows::kTold : StreamRows::kEach;
      a->Use(on, early, DrawStream::ReadyWhen::kNone, rows);
      b->Use(on, early, DrawStream::ReadyWhen::kNone, rows);
    }
    const uint32_t what = rng() % 16;
    if (what < 9) {  // a record (as HeldPlaceFor begins one)
      uint8_t *pa = a->RowEnded() ? nullptr : a->Here(), *pb = b->RowEnded() ? nullptr : b->Here();
      if (!pa) {
        const uint64_t laps = a->laps_;
        pa = a->More();
        ++(pa == a->base_ && a->laps_ != laps ? straight : other);
      }
      if (!pb)
        pb = b->MoreOther();
      same &= (pa ? pa - a->base_ : -1) == (pb ? pb - b->base_ : -1);
      if (pa) {
        const uint64_t bytes = rng() % 60 == 0 ? DrawStream::kMost : 64 + rng() % 1500 % DrawStream::kMost, end = a->EndOf(bytes);
        same &= end == b->EndOf(bytes);
        a->Commit(end);
        b->Commit(end);
        waiting.push_back({++number, end});
      }
    } else if (what < 13 || rng() % 3) {  // a row is run, all of it or not
      for (uint32_t n = rng() % 5 ? uint32_t(waiting.size()) : rng() % (waiting.size() + 1); n; --n) {
        a->Done(waiting.front().number, waiting.front().end);
        b->Done(waiting.front().number, waiting.front().end);
        waiting.pop_front();
      }
      if (rng() % 8) {
        a->RowDone();
        b->RowDone();
      }
    }
    same &= a->head_ == b->head_ && a->room_ == b->room_ && a->lap_ == b->lap_ && a->before_ == b->before_ && a->laps_ == b->laps_ && a->full_ == b->full_ &&
            a->longest_ == b->longest_ && a->ready_ == b->ready_ && a->row_ended_ == b->row_ended_ && a->done_ == b->done_ &&
            a->origin_ - uintptr_t(a->base_) == b->origin_ - uintptr_t(b->base_);
  }
  Check(same, "a row's first look: the same words as by the long way");
  Check(straight > 10000 && other > 1000, "a row's first look: either way often enough");
}

// Port 1817: rows of records, by turns. 'rows' says which records look for a row's end.
template <typename DrawStream>
void Rows(uint32_t seed0, renut::gpu::StreamRows rows) {
  using renut::gpu::StreamRows;
  auto s = std::make_unique<DrawStream>();
  s->Make(DrawStream::kLeast);
  std::mt19937 rng(seed0);
  s->Use(true, true, DrawStream::ReadyWhen::kStart, rows);
  std::deque<const uint8_t *> waiting;
  const uint8_t *base = nullptr;
  uint64_t seed = 1, next = 1, begun = 0, none = 0;
  // (full once: the writer may have gone over what was unread, and the place it stands at is nobody's end until a record has been read there)
  bool ok = true, at_start = true, told = false, on = true, was_full = false;
  for (int row = 0; row < 30000; ++row) {
    if (rng() % 500 == 0) {  // (what it was before goes on)
      on = rng() % 3 != 0;
      s->Use(true, rng() % 2, typename DrawStream::ReadyWhen(rng() % 5), on ? rows : StreamRows::kNone);
    }
    const bool longest = rng() % 200 == 0;
    for (uint32_t n = longest ? 400 : rng() % 34; n; --n) {
      const uint32_t bytes = rng() % 300 == 0 ? uint32_t(DrawStream::kMost) : uint32_t(sizeof(Head)) + rng() % 1200;
      if (rows == StreamRows::kTold && s->RowEnded())
        s->More();
      uint8_t *const at = Write(*s, seed, bytes);
      if (!at) {
        ++none;
        ok = ok && !waiting.empty();  // (never without room when all is read)
        was_full = true;
        break;
      }
      base = base ? base : at;
      if (told && on && !was_full)
        ++begun, at_start = at_start && at == base;
      was_full = was_full && !told;
      told = false;
      ++seed;
      waiting.push_back(at);
    }
    const size_t leave = rng() % 20 == 0 ? rng() % 4 : 0;  // (another thread's, not read yet)
    while (waiting.size() > leave) {
      const Head h = Read(waiting.front());
      ok = ok && h.seed == next && Same(waiting.front(), h.seed, h.bytes);
      ++next;
      Done(*s, waiting.front());
      waiting.pop_front();
    }
    if (rng() % 50) {
      s->RowDone();
      told = waiting.empty() && next > 1;
    }
  }
  Check(ok, "rows: every record as written, in order, never without room");
  Check(at_start && begun > 12000, "rows: the first record behind a row lies at the ring's start");
  Check(none > 20, "rows: too long ones too");
}
// A ring whose Use is called once (the clears' and resolves'): LookNext at every record.
void LooksNext() {
  using renut::gpu::StreamRows;
  auto s = std::make_unique<DrawStream>();
  s->Make(DrawStream::kLeast);
  s->Use(true);
  const uint8_t *first = nullptr;
  bool same = true, moved = false;
  for (uint64_t seed = 1; seed < 400; ++seed) {
    const bool rows = seed % 100 > 20;
    const uint8_t *const at = Write(*s, seed, 200);
    s->LookNext(rows ? StreamRows::kTold : StreamRows::kNone);
    first = first ? first : at;
    if (seed % 100 > 22)
      same = same && at == first;
    if (seed % 100 < 20 && seed % 100 > 3)
      moved = moved || at != first;
    Check(at && Same(at, seed, 200), "a record of the small ring");
    Done(*s, at);
    s->RowDone();
  }
  Check(same && moved, "the small ring's records at its start, while rows are told of");
}
void TwoThreadRows(uint32_t seed0) {
  using renut::gpu::StreamRows;
  auto s = std::make_unique<DrawStream>();
  s->Make(DrawStream::kLeast);
  s->Use(true, true, DrawStream::ReadyWhen::kStart, seed0 % 2 ? StreamRows::kTold : StreamRows::kEach);
  constexpr uint64_t kDraws = 300000;
  constexpr uint32_t kSlots = 4096;
  std::vector<std::atomic<const uint8_t *>> slot(kSlots);
  std::atomic<uint64_t> wrong{0};
  std::thread reader([&] {  // a row: whatever is there
    for (uint64_t n = 0; n < kDraws;) {
      const uint64_t from = n;
      const uint8_t *at;
      while (n < kDraws && (at = slot[n % kSlots].load(std::memory_order_acquire))) {
        const Head h = Read(at);
        if (h.seed != n + 1 || !Same(at, h.seed, h.bytes))
          wrong.fetch_add(1);
        slot[n % kSlots].store(nullptr, std::memory_order_release);
        s->Done(h.number, h.end);
        ++n;
      }
      if (n != from)
        s->RowDone();
      else
        std::this_thread::yield();
    }
  });
  std::mt19937 rng(seed0);
  const uint8_t *base = nullptr;
  uint64_t starts = 0;
  for (uint64_t n = 0; n < kDraws; ++n) {
    while (slot[n % kSlots].load(std::memory_order_acquire))
      std::this_thread::yield();
    const uint8_t *at;
    if (seed0 % 2 && s->RowEnded())
      s->More();
    while (!(at = Write(*s, n + 1, uint32_t(sizeof(Head)) + rng() % 900)))
      std::this_thread::yield();
    base = base ? base : at;
    starts += at == base;
    slot[n % kSlots].store(at, std::memory_order_release);
    if (rng() % 16 == 0)
      std::this_thread::yield();
  }
  reader.join();
  Check(wrong.load() == 0, "rows, two threads: every record as written, in order");
  Check(starts > 100, "rows, two threads: at the ring's start often enough");
}

void TwoThreads(uint32_t seed0) {
  auto s = std::make_unique<DrawStream>();
  s->Make(DrawStream::kLeast);
  s->Use(true, true, DrawStream::ReadyWhen(seed0 % 5));
  constexpr uint64_t kDraws = 400000;
  constexpr uint32_t kSlots = 4096;  // the render thread's ring: the records' places in order
  std::vector<std::atomic<const uint8_t *>> slot(kSlots);
  std::atomic<uint64_t> wrong{0};
  uint64_t none = 0;
  std::thread reader([&] {
    for (uint64_t n = 0; n < kDraws; ++n) {
      const uint8_t *at;
      while (!(at = slot[n % kSlots].load(std::memory_order_acquire)))
        std::this_thread::yield();
      const Head h = Read(at);
      if (h.seed != n + 1 || !Same(at, h.seed, h.bytes) || Read(at).end != h.end)
        wrong.fetch_add(1);
      slot[n % kSlots].store(nullptr, std::memory_order_release);
      s->Done(h.number, h.end);
    }
  });
  std::mt19937 rng(seed0);
  for (uint64_t n = 0; n < kDraws; ++n) {
    while (slot[n % kSlots].load(std::memory_order_acquire))
      std::this_thread::yield();
    const uint32_t bytes = rng() % 400 == 0 ? uint32_t(DrawStream::kMost) : uint32_t(sizeof(Head)) + rng() % 900;
    const uint8_t *at;
    while (!(at = Write(*s, n + 1, bytes))) {  // (the renderer takes a pooled capture instead; here it is asked again)
      ++none;
      std::this_thread::yield();
    }
    slot[n % kSlots].store(at, std::memory_order_release);
    s->Ready(s->head());  // (the reader may be through with it by now)
  }
  reader.join();
  Check(wrong.load() == 0, "two threads: every record as written, in order");
  Check(none > 0, "two threads: the ring was full at times");
}
}  // namespace

int main() {
  OneThread<DrawStream>();
  OneThread<ImageStream>();  // port 1631
  for (int when = 0; when < 5; ++when) {  // ports 1636, 1639, 1870 and 1872
    MadeReady<DrawStream>(DrawStream::ReadyWhen(when));
    MadeReady<ImageStream>(ImageStream::ReadyWhen(when));
  }
  for (uint32_t i = 1; i <= 3; ++i) {
    MoreMatches<DrawStream>(i);
    MoreMatches<ImageStream>(i);
    MoreMatches<renut::gpu::DrawStreamOf<1024, 0>>(i);  // (the resolves' ring)
  }
  Windows();
  Laps<DrawStream>(0, 0, true, 48 * 1024, 200 * 1024);
  Laps<DrawStream>(50, 0, true, 48 * 1024, 230 * 1024);
  Laps<DrawStream>(700, 700, true, 400 * 1024, 800 * 1024);
  Laps<DrawStream>(0, 1100, true, 620 * 1024, 1024 * 1024);  // (a reader near for long, then far behind: the ring's rest is there)
  Laps<DrawStream>(0, 0, false, 900 * 1024, 1024 * 1024);
  for (uint32_t i = 1; i <= 3; ++i) {
    NeverStuck<DrawStream>(i, true);
    NeverStuck<DrawStream>(i, false);
  }
  for (uint32_t i = 1; i <= 4; ++i) {
    ByTurns<DrawStream>(i);
    ByTurns<ImageStream>(i);
  }
  for (uint32_t i = 1; i <= 4; ++i)
    OutOfTurn(i);
  for (uint32_t i = 1; i <= 2; ++i)
    TwoThreads(i);
  for (uint32_t i = 1; i <= 3; ++i) {  // port 1817
    Rows<DrawStream>(i, renut::gpu::StreamRows::kTold);
    Rows<ImageStream>(i, renut::gpu::StreamRows::kEach);
    TwoThreadRows(i);
  }
  LooksNext();
  std::printf(g_fail ? "%d checks failed\n" : "draw stream: all pass\n", g_fail);
  return g_fail != 0;
}
