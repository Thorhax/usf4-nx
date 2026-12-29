// Port 1677: the program of semaphore_sleep_test.py (which puts multi_wait_test_main.h's beginning and threading_posix.cpp's own code
// before it, inside namespace rex::thread).
}  // namespace thread
}  // namespace rex

using namespace std::chrono;
using namespace rex::thread;
using Base = PosixConditionBase;
using Condition = PosixCondition<Semaphore>;
static std::atomic<uint64_t> g_progress{0};
static steady_clock::time_point g_until;
static bool Over() {
  g_progress.fetch_add(1, std::memory_order_relaxed);
  return steady_clock::now() >= g_until;
}
constexpr auto kForever = milliseconds::max();

// The kernel's object around it (XSemaphore): counted references, its word left behind when it goes.
struct Owner {
  std::unique_ptr<Condition> semaphore;
  SemaphoreWord* word;
  std::atomic<int> references{1};
  Owner(uint32_t count, uint32_t most) : semaphore(new Condition(count, most)), word(semaphore->fast_word()) {
    CHECK(word && word->lasting());
    word->SetOwner(this);
  }
  bool TryRetain() {
    int n = references.load();
    while (n > 0)
      if (references.compare_exchange_weak(n, n + 1)) return true;
    return false;
  }
  void Release() {
    if (references.fetch_sub(1) == 1) {
      WordOwners::Leave(*word, [this] { semaphore.reset(); });
      delete this;
    }
  }
};
static std::atomic<uint64_t> g_under_mutex{0};
// The import's wait (XObject::WaitOnWord), which knows the word alone, and its release (XObject::ReleaseToBlocked).
static UnheldWait WaitByWord(SemaphoreWord& word, milliseconds timeout) {
  if (word.TryTake()) return UnheldWait::kSuccess;
  return WaitUnheld<detail::HorizonArbiter, Owner>(word, timeout, 60'000'000'000,
                                                   [](Owner& owner, HeldStep at, uint32_t* seen, steady_clock::time_point deadline) {
                                                     g_under_mutex.fetch_add(1, std::memory_order_relaxed);
                                                     return owner.semaphore->StepUnderMutex(at, seen, deadline);
                                                   });
}
static bool ReleaseByWord(Owner& owner, uint32_t units, int32_t* previous) {
  int32_t wake = 0;
  if (owner.word->TryGive(units, previous) == SemaphoreWord::Give::kDone) return true;
  if (owner.word->GiveBlocked(units, previous, &wake) == SemaphoreWord::Give::kDone) {
    if (wake) detail::HorizonArbiter::Wake(owner.word->address(), wake);
    return true;
  }
  return owner.semaphore->Release(units, previous);
}

// Every way to give and to take at once, on two semaphores: each unit given is taken once or left at the end.
static void Units(uint32_t seed, bool several) {
  constexpr uint32_t kMost = 40;
  Owner& a = *new Owner(3, kMost);
  Owner& b = *new Owner(0, kMost);
  Condition never(0, 1);
  std::atomic<uint64_t> given{3}, taken{0}, kinds[8] = {};
  std::atomic<bool> stop{false}, all_done{false};
  std::atomic<int> running{0};
  std::vector<std::thread> givers, takers;
  for (uint32_t p = 0; p < 3; ++p)
    givers.emplace_back([&, p] {
      std::mt19937 rng(seed + p);
      while (!Over()) {
        Owner& owner = rng() % 4 ? a : b;
        const uint32_t n = 1 + rng() % 3;
        int32_t previous = -1;
        // (counted first: a taker may be faster)
        given.fetch_add(n);
        if (rng() % 2 ? ReleaseByWord(owner, n, &previous) : owner.semaphore->Release(n, &previous)) {
          CHECK(previous >= 0 && uint32_t(previous) + n <= kMost);
        } else {
          given.fetch_sub(n);
          std::this_thread::yield();
        }
        if (rng() % 32 == 0) std::this_thread::sleep_for(microseconds(rng() % 300));
        // A/B 1174: the two ways of waiting change places while threads wait in both
        if (p == 0 && rng() % 512 == 0) rex::kernel::SetKernelFastOff(rng() % 3 == 0 ? rex::kernel::kKernelOffSemaphoreSleeps : 0u);
      }
    });
  for (uint32_t c = 0; c < 7; ++c) {
    ++running;
    takers.emplace_back([&, c] {
      std::mt19937 rng(seed + 100 + c);
      while (!stop.load()) {
        g_progress.fetch_add(1, std::memory_order_relaxed);
        Owner& owner = rng() % 4 ? a : b;
        const uint32_t kind = rng() % (several ? 8 : 5);
        const milliseconds time = rng() % 3 ? kForever : milliseconds(1 + rng() % 3);
        uint64_t got = 0;
        std::atomic<bool> flag{false};
        Base* pair[2] = {rng() & 1 ? static_cast<Base*>(&never) : a.semaphore.get(), b.semaphore.get()};
        WakePoint wake;
        switch (kind) {
          case 0:
          case 1: got = WaitByWord(*owner.word, time) == UnheldWait::kSuccess; break;
          case 2: got = owner.semaphore->Wait(time) == WaitResult::kSuccess; break;
          case 3: got = owner.semaphore->Wait(milliseconds(0)) == WaitResult::kSuccess; break;
          case 4: got = owner.semaphore->Wait(time, &flag) == WaitResult::kSuccess; break;
          case 5: got = Base::WaitMultiple(pair, 2, false, milliseconds(rng() % 3), &wake).first == WaitResult::kSuccess; break;
          case 6: got = Base::WaitMultiple(pair, 2, false, kForever, &wake).first == WaitResult::kSuccess; break;
          default:
            pair[0] = a.semaphore.get();
            got = Base::WaitMultiple(pair, 2, true, milliseconds(rng() % 3), &wake).first == WaitResult::kSuccess ? 2 : 0;
        }
        taken.fetch_add(got);
        kinds[kind].fetch_add(got, std::memory_order_relaxed);
      }
      --running;
    });
  }
  for (auto& t : givers) t.join();
  rex::kernel::SetKernelFastOff(0);
  stop = true;
  while (running.load() != 0) {  // (whoever waits without an end)
    for (Owner* o : {&a, &b}) {
      given.fetch_add(1);
      if (!o->semaphore->Release(1, nullptr)) given.fetch_sub(1);
    }
    std::this_thread::sleep_for(microseconds(200));
  }
  for (auto& t : takers) t.join();
  uint64_t left = 0;
  for (Owner* o : {&a, &b}) {
    CHECK(o->word->address()->load() == 0);  // idle: nobody counted, the number back to 0
    while (o->word->TryTake()) ++left;
    CHECK(o->semaphore->multi_count() == 0);
  }
  CHECK(given.load() == taken.load() + left);
  for (uint32_t k = 0; k < (several ? 8u : 5u); ++k) CHECK(kinds[k].load() != 0);
  std::printf("units%s: %llu given, %llu left; by word %llu, held %llu, polls %llu, alertable %llu; several %llu %llu %llu; %llu steps under the mutex\n",
              several ? " with waits on several" : "", (unsigned long long)given.load(), (unsigned long long)left,
              (unsigned long long)(kinds[0] + kinds[1]), (unsigned long long)kinds[2], (unsigned long long)kinds[3],
              (unsigned long long)kinds[4], (unsigned long long)kinds[5], (unsigned long long)kinds[6], (unsigned long long)kinds[7],
              (unsigned long long)g_under_mutex.load());
  a.Release();
  b.Release();
}

// n units for n threads asleep: all of them run.
static void Several() {
  uint64_t rounds = 0;
  Owner& s = *new Owner(0, 100);
  while (!Over()) {
    const int n = 2 + int(rounds % 5);
    std::atomic<int> through{0};
    std::vector<std::thread> pool;
    for (int i = 0; i < n; ++i)
      pool.emplace_back([&, i] {
        if (i & 1)
          CHECK(s.semaphore->Wait(kForever) == WaitResult::kSuccess);
        else
          CHECK(WaitByWord(*s.word, kForever) == UnheldWait::kSuccess);
        ++through;
      });
    while (SemaphoreWord::Blocked(uint64_t(s.word->address()->load()) << 32) != uint32_t(n)) std::this_thread::yield();
    if (rounds & 1) std::this_thread::sleep_for(microseconds(300));
    int32_t previous = -1;
    CHECK(ReleaseByWord(s, uint32_t(n), &previous) && previous == 0);
    for (auto& t : pool) t.join();
    CHECK(through == n && s.word->Empty() && s.word->address()->load() == 0);
    ++rounds;
  }
  s.Release();
  std::printf("several: %llu rounds\n", (unsigned long long)rounds);
}

// An alertable wait's flag and its interrupt, at every moment around the thread's going to sleep.
static void Interrupts() {
  Condition s(0, 5);
  uint64_t rounds = 0;
  std::mt19937 rng(5);
  while (!Over()) {
    std::atomic<bool> flag{false}, bystander_through{false};
    std::thread waiter([&] {
      for (uint64_t i = rounds % 7; i != 0; --i) StandStill();  // (its seventh stand is the long one: here, or before it sleeps)
      CHECK(s.Wait(kForever, &flag) == WaitResult::kTimeout);
    });
    std::thread bystander;
    if (rounds % 4 == 0) bystander = std::thread([&] { CHECK(s.Wait(kForever) == WaitResult::kSuccess); bystander_through = true; });
    for (const auto t = steady_clock::now() + microseconds(rng() % 120); steady_clock::now() < t;) YieldProcessor();
    flag.store(true, std::memory_order_release);
    s.InterruptWaiters();
    waiter.join();
    if (bystander.joinable()) {
      CHECK(!bystander_through);
      CHECK(s.Release(1, nullptr));
      bystander.join();
    }
    ++rounds;
  }
  std::printf("interrupts: %llu rounds\n", (unsigned long long)rounds);
}

// Released and destroyed at once: the threads the units were for get them; those left over wait their time out.
static void Gone() {
  uint64_t rounds = 0;
  while (!Over() && rounds < 6000) {
    Owner* const s = new Owner(0, 10);
    SemaphoreWord& word = *s->word;
    std::atomic<int> got{0}, over{0};
    std::thread one([&] { WaitByWord(word, kForever) == UnheldWait::kSuccess ? ++got : ++over; });
    std::thread two([&] { WaitByWord(word, milliseconds(4)) == UnheldWait::kSuccess ? ++got : ++over; });
    for (;;) {  // (the second's time may be over before the first is there)
      const uint32_t blocked = SemaphoreWord::Blocked(uint64_t(word.address()->load()) << 32);
      if (blocked == 2 || (blocked == 1 && over.load() == 1)) break;
      std::this_thread::yield();
    }
    if (rounds % 3 == 0) {  // (a wait on several objects in between, which has the say over the units)
      Base* pair[2] = {s->semaphore.get(), s->semaphore.get()};
      CHECK(Base::WaitMultiple(pair, 2, false, milliseconds(0)).first == WaitResult::kTimeout);
    }
    int32_t previous = -1;
    CHECK(ReleaseByWord(*s, 2, &previous) && previous == 0);
    s->Release();
    one.join();
    two.join();
    CHECK(got >= 1 && got + over == 2);
    uint32_t seen;
    CHECK(!word.TryTake() && word.Enter(&seen, false) == SemaphoreStep::kRefused);
    ++rounds;
  }
  std::printf("gone: %llu rounds\n", (unsigned long long)rounds);
}

static void Times() {
  Condition s(0, 5);
  for (int ms : {1, 5, 30}) {
    auto t0 = steady_clock::now();
    CHECK(s.Wait(milliseconds(ms)) == WaitResult::kTimeout);
    CHECK(steady_clock::now() - t0 >= milliseconds(ms) && steady_clock::now() - t0 < milliseconds(ms + 2000));
    CHECK(s.fast_word()->address()->load() == 0);
  }
  // a wait on several objects that lasts: units given meanwhile, and a time that ends
  Condition other(0, 1);
  std::thread several([&] {
    WakePoint wake;
    Base* pair[2] = {&s, &other};
    CHECK(Base::WaitMultiple(pair, 2, true, kForever, &wake).first == WaitResult::kSuccess);
  });
  while (s.multi_count() == 0) std::this_thread::yield();
  CHECK(s.Wait(milliseconds(5)) == WaitResult::kTimeout);
  CHECK(s.Release(1, nullptr) && s.Wait(milliseconds(5)) == WaitResult::kSuccess);
  CHECK(s.Wait(milliseconds(5)) == WaitResult::kTimeout);
  CHECK(s.Release(1, nullptr) && other.Release(1, nullptr));
  several.join();
  CHECK(s.fast_word()->address()->load() == 0 && s.fast_word()->Empty());
  // the limit, with and without a thread asleep
  int32_t previous = -1;
  CHECK(s.Release(5, &previous) && previous == 0 && !s.Release(1, &previous));
  while (s.Wait(milliseconds(0)) == WaitResult::kSuccess) {
  }
  std::thread sleeper([&] { CHECK(s.Wait(kForever) == WaitResult::kSuccess); });
  while (s.fast_word()->address()->load() == 0) std::this_thread::yield();
  CHECK(!s.Release(6, &previous) && s.Release(1, &previous) && previous == 0);
  sleeper.join();
}

int main(int argc, char** argv) {
  const double seconds_ = argc > 1 ? std::atof(argv[1]) : 8;
  std::thread([] {
    for (uint64_t last = 0;;) {
      std::this_thread::sleep_for(std::chrono::seconds(12));
      const uint64_t now = g_progress.load();
      if (now == last) {
        std::printf("stopped: a wake-up was lost\n");
        std::fflush(stdout);
        std::_Exit(3);
      }
      last = now;
    }
  }).detach();
  const auto part = [&](double share) { g_until = steady_clock::now() + duration_cast<steady_clock::duration>(duration<double>(seconds_ * share)); };
  Times();
  part(0.15), Several();
  part(0.15), Interrupts();
  part(0.15), Gone();
  part(0.25), Units(1, false);
  part(0.30), Units(1000, true);
  std::fflush(stdout);
  std::_Exit(0);
}
