// Port 1671 (2026-12-27): host test of an event's one atomic word (sdk/include/rex/thread/event_word.h) and of its hand-over to
// the event with a mutex (sdk/src/core/address_event_core.h's Adopt and Block with `resume`), both run as they are, with
// Windows' WaitOnAddress for svcWaitForAddress. The Event below mirrors PosixCondition<Event> on the Switch in
// sdk/src/core/threading_posix.cpp (Signal, Reset, Wait, GoOnClosed, CloseWord, InterruptWaiters).
//   1  every state and step beside the mutex's rules (AddressEventCore's own SetLocked), by random runs of steps
//   2  threads: hand-overs, single release, release of all, timeouts, interrupts, each also with the word closed while they
//      run. The safety look every 100 ms is a minute here, so a lost wake-up stops the test (the watchdog, exit code 3).
//   4  port 1674 (sdk/include/rex/thread/unheld_wait.h): threads that wait on the word of an event they hold no reference to, while
//      it is set and destroyed at once, closed, or destroyed without ever being set.
//   3  two threads that write one variable, set or reset an event and read the other's (Dekker's pattern): one sees the other.
//
//   C:\devkitPro\msys2\clang64\bin\clang++.exe -O2 -std=c++20 -static -I sdk/include tools/tests/event_word_test.cpp -o out/event_word_test.exe -lsynchronization
//   event_word_test [seconds=12]
#include <windows.h>
#include <synchapi.h>

#include <atomic>
#include <chrono>
#include <cstdio>
#include <cstdlib>
#include <memory>
#include <mutex>
#include <random>
#include <thread>
#include <vector>

#include <rex/thread/event_word.h>
#include <rex/thread/unheld_wait.h>

#include "../../sdk/src/core/address_event_core.h"

using namespace std::chrono;
using rex::thread::EventWord;
using rex::thread::OpenWaitResult;
using rex::thread::detail::AddressEventCore;
using rex::thread::detail::AddressWaitResult;

#define CHECK(x) \
  do { \
    if (!(x)) { \
      std::printf("line %d: %s\n", __LINE__, #x); \
      std::exit(1); \
    } \
  } while (0)

namespace {

struct WinArbiter {
  static bool WaitIfEqual(std::atomic<uint32_t>* word, uint32_t value, int64_t ns) {
    DWORD ms = ns < 0 ? INFINITE : DWORD((ns + 999999) / 1000000);
    uint32_t v = value;
    if (WaitOnAddress(reinterpret_cast<volatile void*>(word), &v, sizeof(v), ms)) return true;
    return GetLastError() != ERROR_TIMEOUT;
  }
  static void Wake(std::atomic<uint32_t>* word, int32_t count) {
    if (count == 1)
      WakeByAddressSingle(reinterpret_cast<void*>(word));
    else
      WakeByAddressAll(reinterpret_cast<void*>(word));
  }
};

std::atomic<uint64_t> g_progress{0};
std::atomic<uint64_t> g_gone_on{0};  // threads that were asleep on a word when it was closed

class Event {
 public:
  Event(bool manual_reset, bool initial)
      : signal_(initial), manual_reset_(manual_reset), word_(*new EventWord(manual_reset, initial, false)) {}
  ~Event() {
    if (!word_.lasting()) {
      delete &word_;
      return;
    }
    const uint64_t was = word_.Close();
    if (word_.Bury(was, signal_, core_.blocked_locked(), core_.grants_locked())) WinArbiter::Wake(word_.address(), -1);
  }
  EventWord& word() { return word_; }
  bool GoOnClosed(uint32_t start, bool infinite, steady_clock::time_point deadline) {
    bool late;
    std::unique_lock<std::mutex> lock(mutex_);
    return Done(core_.Block(lock, signal_, nullptr, infinite, deadline, safety_ns, true, start, &late, true));
  }
  void Set() {
    int32_t wake;
    if (word_.Set(&wake)) {
      if (wake) WinArbiter::Wake(word_.address(), wake);
      return;
    }
    {
      std::lock_guard<std::mutex> lock(mutex_);
      CHECK(word_.closed());
      wake = core_.SetLocked(manual_reset_, signal_);
    }
    if (wake) core_.Wake(wake);
  }
  void Reset() {
    if (word_.Reset()) return;
    std::lock_guard<std::mutex> lock(mutex_);
    signal_ = false;
  }
  bool Wait(milliseconds t, const std::atomic<bool>* interrupt = nullptr) {
    if (!word_.closed()) {
      if (t.count() == 0) {
        const auto step = word_.Look();
        if (step != EventWord::Step::kClosed) return step == EventWord::Step::kTaken;
      } else {
        auto deadline = steady_clock::time_point::max();
        uint32_t start = 0;
        bool counted = false, late = false;
        switch (rex::thread::WaitOnOpenWord<WinArbiter>(word_, interrupt, t, &deadline, safety_ns, &start, &counted, &late)) {
          case OpenWaitResult::kSuccess:
            return true;
          case OpenWaitResult::kTimeout:
            return false;
          default:
            if (counted) {
              g_gone_on.fetch_add(1, std::memory_order_relaxed);
              std::unique_lock<std::mutex> lock(mutex_);
              return Done(core_.Block(lock, signal_, interrupt, t == milliseconds::max(), deadline, safety_ns, true, start, &late, true));
            }
        }
      }
    }
    const bool infinite = t == milliseconds::max();
    const auto deadline = infinite ? steady_clock::time_point::max() : steady_clock::now() + t;
    std::unique_lock<std::mutex> lock(mutex_);
    if (signal_) {
      if (!manual_reset_) signal_ = false;
      return true;
    }
    if (interrupt && interrupt->load(std::memory_order_acquire)) return false;
    if (!infinite && steady_clock::now() >= deadline) return false;
    return Done(core_.Block(lock, signal_, interrupt, infinite, deadline, safety_ns));
  }
  void Close() {
    bool sleepers = false;
    {
      std::lock_guard<std::mutex> lock(mutex_);
      const uint64_t s = word_.Close();
      if (!(s & EventWord::kClosed)) {
        signal_ = (s & EventWord::kSignal) != 0;
        core_.Adopt(EventWord::Gen(s), EventWord::Blocked(s), EventWord::Grants(s));
        sleepers = EventWord::Blocked(s) != 0;
      }
    }
    if (sleepers) WinArbiter::Wake(word_.address(), -1);
  }
  void Interrupt() {  // (the flag is raised already)
    Close();
    int32_t wake;
    {
      std::lock_guard<std::mutex> lock(mutex_);
      wake = core_.InterruptLocked();
    }
    if (wake) core_.Wake(wake);
  }
  bool idle(bool signalled) {
    std::lock_guard<std::mutex> lock(mutex_);
    if (word_.closed()) return core_.blocked_locked() == 0 && core_.grants_locked() == 0 && signal_ == signalled;
    const uint64_t s = word_.State();
    return !EventWord::Blocked(s) && !EventWord::Grants(s) && bool(s & EventWord::kSignal) == signalled;
  }
  uint32_t blocked() {
    std::lock_guard<std::mutex> lock(mutex_);
    return word_.closed() ? core_.blocked_locked() - core_.grants_locked()
                          : EventWord::Blocked(word_.State()) - EventWord::Grants(word_.State());
  }

 private:
  bool Done(AddressWaitResult r) {
    if (r == AddressWaitResult::kSignaled && !manual_reset_) signal_ = false;
    return r == AddressWaitResult::kSignaled || r == AddressWaitResult::kGranted;
  }
  static constexpr int64_t safety_ns = 60'000'000'000;
  std::mutex mutex_;
  bool signal_;
  const bool manual_reset_;
  EventWord& word_;
  AddressEventCore<WinArbiter> core_;
};

// Port 1674: XEvent's part of it: a count of references, the event, and the word that outlives both.
class Owned {
 public:
  Owned(bool manual_reset, bool initial) : event_(new Event(manual_reset, initial)) {
    event_->word().SetOwner(this);
    event_->word().MakeLasting();
  }
  bool TryRetain() {
    int32_t n = refs_.load();
    while (n > 0)
      if (refs_.compare_exchange_weak(n, n + 1)) return true;
    return false;
  }
  void Release() {
    if (--refs_ == 0) delete this;
  }
  Event& event() { return *event_; }

 private:
  ~Owned() {
    rex::thread::WordOwners::Leave(event_->word(), [this] { event_.reset(); });
    refs_ = -1000;
  }
  std::atomic<int32_t> refs_{1};
  std::unique_ptr<Event> event_;
};
std::atomic<uint64_t> g_kept_owner{0}, g_not_done{0};
// As XObject::WaitOnWord. 1: released, 0: timeout, -1: nothing was done.
int WaitOnWord(EventWord& word, milliseconds t) {
  bool late = false;
  switch (rex::thread::WaitUnheld<WinArbiter, Owned>(
      word, t, 60'000'000'000,
      [](Owned& owner, uint32_t start, bool infinite, steady_clock::time_point deadline) {
        g_kept_owner.fetch_add(1, std::memory_order_relaxed);
        return owner.event().GoOnClosed(start, infinite, deadline);
      },
      &late)) {
    case rex::thread::UnheldWait::kSuccess:
      return 1;
    case rex::thread::UnheldWait::kTimeout:
      return 0;
    default:
      g_not_done.fetch_add(1, std::memory_order_relaxed);
      return -1;
  }
}

// ---- 1: steps beside the mutex's rules --------------------------------------------------------------------------------
void Steps(uint32_t seed) {
  std::mt19937 rng(seed);
  using Step = EventWord::Step;
  for (int run = 0; run < 4000; ++run) {
    const bool manual = rng() & 1, initial = rng() & 1;
    EventWord word(manual, initial, false);
    // The mutex's event: AddressEventCore's SetLocked on its own counters, the rest as PosixCondition<Event>::AddressWait and
    // Block do it (a thread that runs: a grant, the signal, then out).
    AddressEventCore<WinArbiter> core;
    bool signal = initial;
    uint32_t blocked = 0, grants = 0, gen = 0;
    if (run % 7 == 0) {  // near the end of gen: it must not run into the bits above it
      for (int i = 0; i < 3; ++i) reinterpret_cast<std::atomic<uint32_t>*>(word.address())->fetch_sub(1);
      gen = uint32_t(-3);
    }
    const int steps = 5 + int(rng() % 60);
    for (int i = 0; i < steps; ++i) {
      switch (rng() % 6) {
        case 0: {
          int32_t wake = 7;
          CHECK(rng() & 1 ? word.Set(&wake) : word.SetWaited(&wake));  // (port 1913: the same, asked of whichever state)
          const int32_t want = core.SetLocked(manual, signal);
          CHECK(wake == want);
          if (want) {
            grants = manual ? blocked : grants + 1;
            ++gen;
          }
          break;
        }
        case 1:
          CHECK(word.Reset());
          signal = false;
          break;
        case 2: {
          const Step step = word.Look();
          CHECK(step == (signal ? Step::kTaken : Step::kNothing));
          if (signal && !manual) signal = false;
          break;
        }
        case 3: {
          const bool want = signal;
          CHECK(word.TryTake() == want);
          if (signal && !manual) signal = false;
          break;
        }
        case 4: {
          uint32_t seen = 0x1234;
          const Step step = word.Enter(&seen);
          CHECK(seen == gen);
          CHECK(step == (signal ? Step::kTaken : Step::kBlocked));
          if (signal) {
            if (!manual) signal = false;
          } else {
            ++blocked;
            core.Adopt(gen, 1, 0);
          }
          break;
        }
        default: {
          if (!blocked) break;
          const bool leave = rng() & 1;
          uint32_t seen = 0;
          const Step step = word.Resume(&seen, leave);
          CHECK(seen == gen);
          if (grants) {
            CHECK(step == Step::kGranted);
            --grants, --blocked;
            core.Adopt(gen, uint32_t(-1), uint32_t(-1));
          } else if (signal) {
            CHECK(step == Step::kTaken);
            if (!manual) signal = false;
            --blocked;
            core.Adopt(gen, uint32_t(-1), 0);
          } else {
            CHECK(step == (leave ? Step::kNothing : Step::kBlocked));
            if (leave) {
              --blocked;
              core.Adopt(gen, uint32_t(-1), 0);
            }
          }
        }
      }
      const uint64_t s = word.State();
      CHECK(EventWord::Gen(s) == gen && EventWord::Blocked(s) == blocked && EventWord::Grants(s) == grants);
      CHECK(bool(s & EventWord::kSignal) == signal && bool(s & EventWord::kManual) == manual && !word.closed());
      CHECK(core.blocked_locked() == blocked && core.grants_locked() == grants);
    }
    const uint64_t before = word.State(), was = word.Close();
    CHECK(was == before && word.closed() && EventWord::Gen(word.State()) == uint32_t(gen + 1));
    int32_t wake;
    uint32_t seen;
    const uint64_t shut = word.State();
    CHECK(!word.Set(&wake) && !word.SetWaited(&wake) && !word.Reset() && !word.TryTake() && word.Look() == Step::kClosed);
    CHECK(word.Enter(&seen) == Step::kClosed && word.Resume(&seen, true) == Step::kClosed);
    CHECK(word.State() == shut && word.Close() == shut && word.State() == shut);
  }
}

// ---- 2: threads -------------------------------------------------------------------------------------------------------
steady_clock::time_point g_until;
bool Over() {
  g_progress.fetch_add(1, std::memory_order_relaxed);
  return steady_clock::now() >= g_until;
}
constexpr auto kForever = milliseconds::max();

// Two threads hand one turn to and fro: a lost release stops both.
uint64_t PingPong(bool close) {
  Event a(false, false), b(false, false);
  uint64_t turns = 0;
  std::atomic<bool> stop{false};
  std::thread other([&] {
    for (;;) {
      CHECK(a.Wait(kForever));
      if (stop) return;
      b.Set();
    }
  });
  while (!Over()) {
    a.Set();
    CHECK(b.Wait(kForever));
    if (close && ++turns == 300) a.Close(), b.Close();
    turns += !close;
  }
  stop = true;
  a.Set();
  other.join();
  CHECK(a.idle(false) && b.idle(false));
  return turns;
}

// Many threads wait on one auto-reset event; each set releases one: as many wakes as sets, none twice.
uint64_t OneEach(int threads, bool close, uint32_t seed) {
  Event go(false, false), back(false, false);
  std::atomic<uint64_t> taken{0};
  std::atomic<bool> stop{false};
  std::vector<std::thread> pool;
  for (int i = 0; i < threads; ++i)
    pool.emplace_back([&, i] {
      std::mt19937 rng(seed + uint32_t(i));
      for (;;) {
        // (some with a time that may run out: a release must not be lost with them)
        const bool got = go.Wait(rng() % 4 ? kForever : milliseconds(1 + rng() % 2));
        if (stop) return;
        if (!got) continue;
        taken.fetch_add(1);
        back.Set();
      }
    });
  uint64_t sets = 0;
  while (!Over()) {
    go.Set();
    ++sets;
    CHECK(back.Wait(kForever));
    CHECK(taken.load() == sets);
    if (close && sets == 200) go.Close();
  }
  stop = true;
  for (auto& t : pool) (void)t;
  std::atomic<bool> joined{false};
  std::thread waker([&] {
    while (!joined) go.Set(), std::this_thread::yield();
  });
  for (auto& t : pool) t.join();
  joined = true;
  waker.join();
  go.Reset();
  CHECK(go.idle(false) && back.idle(false));
  return sets;
}

// A manual-reset event as a gate: every thread blocked when it is set goes, also when it is reset at once.
uint64_t Gate(int threads, bool close) {
  uint64_t rounds = 0;
  while (!Over()) {
    Event gate(true, false);
    std::atomic<int> through{0}, shut{0};
    std::vector<std::thread> pool;
    for (int i = 0; i < threads; ++i)
      pool.emplace_back([&] {
        for (int k = 0; k < 20; ++k) {
          CHECK(gate.Wait(kForever));
          through.fetch_add(1);
          while (shut.load() == k) std::this_thread::yield();  // (it stands open until it is reset)
        }
      });
    for (int k = 0; k < 20; ++k) {
      while (gate.blocked() != uint32_t(threads)) std::this_thread::yield();
      if (close && k == 7) gate.Close();
      gate.Set();
      gate.Reset();
      while (through.load() != threads * (k + 1)) std::this_thread::yield();
      shut = k + 1;
      ++rounds;
    }
    for (auto& t : pool) t.join();
    CHECK(gate.idle(false));
  }
  return rounds;
}

// Alertable waits: the flag, then the interrupt, against sets from a third thread. Nobody sleeps on a raised flag, no set lost.
uint64_t Interrupted() {
  uint64_t n = 0;
  std::mt19937 rng(5);
  while (!Over()) {
    Event e(false, false);
    std::atomic<bool> flag{false};
    std::atomic<int> got{0}, left{0};
    std::thread waiter([&] {
      while (left == 0) (e.Wait(kForever, &flag) ? got : left).fetch_add(1);
    });
    const int sets = int(rng() % 3);
    for (int i = 0; i < sets; ++i) {
      e.Set();
      for (int want = i + 1; got.load() < want;) std::this_thread::yield();
    }
    for (int spin = int(rng() % 200); spin; --spin) std::atomic_signal_fence(std::memory_order_seq_cst);
    flag = true;
    e.Interrupt();
    waiter.join();
    CHECK(got == sets && left == 1 && e.idle(false));
    ++n;
  }
  return n;
}

// A timeout: not early, not a minute late, and the thread is not counted afterwards.
void Timeouts() {
  for (int closed = 0; closed < 2; ++closed) {
    for (int ms : {1, 3, 20}) {
      Event e(ms & 1, false);
      if (closed) e.Close();
      const auto t0 = steady_clock::now();
      CHECK(!e.Wait(milliseconds(ms)));
      const auto took = steady_clock::now() - t0;
      CHECK(took >= milliseconds(ms) && took < milliseconds(ms + 2000));
      CHECK(e.idle(false));
      e.Set();
      CHECK(e.Wait(milliseconds(ms)) && e.idle(ms & 1));
    }
    // Closed in the middle of the sleep: the time goes on.
    Event e(false, false);
    const auto t0 = steady_clock::now();
    std::thread closer([&] {
      std::this_thread::sleep_for(milliseconds(10));
      e.Close();
    });
    CHECK(!e.Wait(milliseconds(40)));
    CHECK(steady_clock::now() - t0 >= milliseconds(40));
    closer.join();
    CHECK(e.idle(false));
  }
}

// ---- 4: without a reference (port 1674) ----------------------------------------------------------------------------------
// `threads` wait on the word of an event nobody but the setter knows; it is set (once for each, or once for all with manual
// reset), sometimes closed somewhere on the way, and its last reference given back at once: every thread is released.
uint64_t SetAndGone(uint32_t seed) {
  std::mt19937 rng(seed);
  uint64_t rounds = 0;
  while (!Over()) {
    const bool manual = rng() & 1;
    const int threads = 1 + int(rng() % 3), close_at = int(rng() % 6);
    Owned* const owned = new Owned(manual, false);
    EventWord& word = owned->event().word();  // (never freed: a lasting word)
    std::atomic<int> released{0};
    std::vector<std::thread> pool;
    for (int i = 0; i < threads; ++i)
      pool.emplace_back([&, ms = rng() % 2 ? kForever : milliseconds(30'000)] {
        CHECK(WaitOnWord(word, ms) == 1);
        released.fetch_add(1);
      });
    while (owned->event().blocked() != uint32_t(threads)) std::this_thread::yield();
    for (int spin = int(rng() % 4000); spin; --spin) YieldProcessor();  // (asleep in the kernel, or not yet)
    for (int i = 0; i < (manual ? 1 : threads); ++i) {
      if (close_at == i) owned->event().Close();
      owned->event().Set();
    }
    if (close_at == 4) owned->event().Close();
    owned->Release();
    for (auto& t : pool) t.join();
    CHECK(released == threads);
    int32_t wake;
    uint32_t seen;
    CHECK(!word.Set(&wake) && !word.TryTake() && word.Enter(&seen) == EventWord::Step::kClosed);
    CHECK(WaitOnWord(word, milliseconds(1)) == -1);
    ++rounds;
  }
  return rounds;
}
// Destroyed and never set: the time runs out as it should; a signal it was left with is still there for a thread blocked.
// (Port 1916: on a busy PC the first thread's time could be over before the second had begun, and this waited for ever for two
// threads asleep together, which looked like a lost wake-up. What did not happen within the first thread's time is done again.)
void GoneUnset() {
  for (int close = 0; close < 2;) {
    Owned* const owned = new Owned(false, false);
    EventWord& word = owned->event().word();
    const auto t0 = steady_clock::now();
    std::atomic<int> a{7}, b{7};
    std::thread one([&] { a = WaitOnWord(word, milliseconds(50)); });
    std::thread two([&] { b = WaitOnWord(word, milliseconds(60)); });
    while (owned->event().blocked() != 2 && a == 7) std::this_thread::yield();
    if (close) owned->event().Close();
    owned->event().Set();
    owned->Release();
    const bool in_time = steady_clock::now() - t0 < milliseconds(45);
    one.join(), two.join();
    if (!in_time) continue;
    CHECK(a + b == 1);
    CHECK(steady_clock::now() - t0 >= milliseconds(50));
    ++close;
  }
}
// Hand-overs through words alone, closed on the way: the thread goes on with a reference it takes then.
uint64_t PingPongUnheld() {
  uint64_t rounds = 0;
  std::mt19937 rng(3);
  while (!Over()) {
    Owned *const a = new Owned(false, false), *const b = new Owned(false, false);
    EventWord &wa = a->event().word(), &wb = b->event().word();
    const int turns = 400, close_a = int(rng() % turns), close_b = int(rng() % (2 * turns));
    std::thread other([&] {
      for (int i = 0; i < turns; ++i) {
        const int r = WaitOnWord(wa, kForever);
        CHECK(r == 1 || (r == -1 && a->event().Wait(kForever)));
        if (i == close_b) b->event().Close();
        b->event().Set();
      }
    });
    for (int i = 0; i < turns; ++i) {
      if (i == close_a) a->event().Close();
      a->event().Set();
      const int r = WaitOnWord(wb, kForever);
      CHECK(r == 1 || (r == -1 && b->event().Wait(kForever)));
    }
    other.join();
    CHECK(a->event().idle(false) && b->event().idle(false));
    a->Release(), b->Release();
    ++rounds;
  }
  return rounds;
}

// ---- 3: order -----------------------------------------------------------------------------------------------------------
uint64_t Dekker() {
  uint64_t rounds = 0;
  std::mt19937 rng(9);
  while (!Over()) {
    for (int kind = 0; kind < 4; ++kind) {
      Event e(true, kind & 1);
      std::atomic<int> x{0}, y{0}, ready{0};
      int saw_y = 0, saw_x = 0;
      auto step = [&](std::atomic<int>& mine, std::atomic<int>& other, int& saw) {
        ready.fetch_add(1);
        while (ready.load(std::memory_order_relaxed) != 2) {
        }
        mine.store(1, std::memory_order_relaxed);
        if (kind & 2)
          e.Set();
        else
          e.Reset();
        saw = other.load(std::memory_order_relaxed);
      };
      std::thread a([&] { step(x, y, saw_y); });
      step(y, x, saw_x);
      a.join();
      CHECK(saw_x || saw_y);
      ++rounds;
    }
  }
  return rounds;
}

}  // namespace

int main(int argc, char** argv) {
  const double seconds = argc > 1 ? std::atof(argv[1]) : 12;
  std::thread([] {
    for (uint64_t last = 0;;) {
      std::this_thread::sleep_for(std::chrono::seconds(20));
      const uint64_t now = g_progress.load();
      if (now == last) {
        std::printf("stopped: a wake-up was lost\n");
        std::fflush(stdout);
        std::_Exit(3);
      }
      last = now;
    }
  }).detach();
  for (uint32_t seed = 1; seed <= 8; ++seed) Steps(seed);
  Timeouts();
  GoneUnset();
  const auto part = duration_cast<steady_clock::duration>(duration<double>(seconds / 12));
  auto next = [&] { g_until = steady_clock::now() + part; };
  next();
  const uint64_t open = PingPong(false);
  next();
  const uint64_t closed = PingPong(true);
  uint64_t each[3];
  for (int i = 0; i < 3; ++i) next(), each[i] = OneEach(i == 0 ? 2 : 5, i == 2, 77u + uint32_t(i));
  next();
  uint64_t gate = Gate(4, false);
  next();
  gate += Gate(4, true);
  next();
  const uint64_t interrupted = Interrupted();
  next();
  const uint64_t dekker = Dekker();
  next();
  uint64_t gone = SetAndGone(1);
  next();
  gone += SetAndGone(2);
  next();
  const uint64_t unheld = PingPongUnheld();
  CHECK(g_gone_on.load() > 0 && g_kept_owner.load() > 0 && g_not_done.load() > 0);
  std::printf("without a reference: %llu events set and destroyed, %llu rounds of hand-overs, %llu threads took the owner's reference\n",
              (unsigned long long)gone, (unsigned long long)unheld, (unsigned long long)g_kept_owner.load());
  std::printf("event_word_test: ok (hand-overs %llu open, %llu closed; one each %llu %llu %llu; gate %llu; interrupts %llu; order %llu; "
              "%llu threads went on in the closed form)\n",
              (unsigned long long)open, (unsigned long long)closed, (unsigned long long)each[0], (unsigned long long)each[1],
              (unsigned long long)each[2], (unsigned long long)gate, (unsigned long long)interrupted, (unsigned long long)dekker,
              (unsigned long long)g_gone_on.load());
  return 0;
}
