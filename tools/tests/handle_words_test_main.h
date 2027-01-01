// Port 1670: the program of handle_words_test.py (which puts object_table.cpp's own functions in the marked place).
#include <algorithm>
#include <atomic>
#include <chrono>
#include <cstdio>
#include <cstdlib>
#include <memory>
#include <mutex>
#include <random>
#include <thread>
#include <vector>

#include <rex/system/util/handle_words.h>
#include <rex/thread/lasting_words.h>
#include <rex/thread/semaphore_word.h>

using rex::thread::EventWord;
using rex::thread::SemaphoreWord;
using Words = rex::thread::LastingWords<SemaphoreWord, 1024>;
static std::atomic<int> g_bad{0};
#define CHECK(x) do { if (!(x)) { std::printf("FAILED line %d: %s\n", __LINE__, #x); ++g_bad; } } while (0)

using X_HANDLE = uint32_t;
struct XObject {
  static constexpr uint32_t kHandleBase = 0xF8000000u;
  SemaphoreWord* word = nullptr;
  std::vector<X_HANDLE> at;
  EventWord* event = nullptr;
  SemaphoreWord* fast_semaphore() const { return word; }
  EventWord* fast_event() const { return event; }
  std::vector<X_HANDLE>& handles() { return at; }
};

struct Region {
  std::recursive_mutex m;
  std::unique_lock<std::recursive_mutex> Acquire() { return std::unique_lock<std::recursive_mutex>(m); }
};

namespace rex::system::util {
struct ObjectTable {
  struct Entry { XObject* object = nullptr; };
  Region global_critical_region_;
  std::vector<Entry> table_;
  uint32_t table_capacity_;
  bool owns_handle_words_ = false;
  explicit ObjectTable(uint32_t n) : table_(n), table_capacity_(n) {}
  static uint32_t GetHandleSlot(X_HANDLE handle) { return (handle - XObject::kHandleBase) >> 2; }
  void SetHandleWord(uint32_t slot, XObject* object);
  void ClearHandleWord(uint32_t slot);
  void PublishWord(XObject* object);
  // AddHandle and RemoveHandleLocked, what matters of them here (the test's source part looks at the real ones).
  X_HANDLE Add(XObject* object, uint32_t slot) {
    auto lock = global_critical_region_.Acquire();
    table_[slot].object = object;
    SetHandleWord(slot, object);
    object->handles().push_back(XObject::kHandleBase + (slot << 2));
    return object->handles().back();
  }
  void Remove(X_HANDLE handle) {
    auto lock = global_critical_region_.Acquire();
    auto& entry = table_[GetHandleSlot(handle)];
    ClearHandleWord(GetHandleSlot(handle));
    std::erase(entry.object->handles(), handle);
    entry.object = nullptr;
  }
};
namespace {
std::atomic<bool> g_handle_words_owned{false};
}
//@PARTS@
}  // namespace rex::system::util
using namespace rex::system::util;

static void Rules() {
  ObjectTable t(8192), other(64);
  XObject a, b, plain, far, late;
  const X_HANDLE ha = t.Add(&a, 5);
  CHECK(!g_handle_words.SemaphoreOf(ha));  // no word yet
  a.word = Words::Make(2u, 3u, true);
  t.PublishWord(&a);
  CHECK(g_handle_words.SemaphoreOf(ha) == a.word && g_handle_words.SemaphoreOf(ha + 3) == a.word);
  CHECK(!g_handle_words.SemaphoreOf(ha + 4) && !g_handle_words.semaphores_elsewhere.load());
  const X_HANDLE second = t.Add(&a, 9);  // NtDuplicateObject
  CHECK(g_handle_words.SemaphoreOf(second) == a.word);
  t.Remove(ha);
  CHECK(!g_handle_words.SemaphoreOf(ha) && g_handle_words.SemaphoreOf(second) == a.word);
  t.Add(&plain, 5);  // the slot again, an event
  CHECK(!g_handle_words.SemaphoreOf(ha));
  t.PublishWord(&plain);
  CHECK(!g_handle_words.SemaphoreOf(ha));
  t.Remove(second);
  int32_t previous = -1;
  CHECK(a.word->TryTake() && a.word->TryGive(1, &previous) == SemaphoreWord::Give::kDone && previous == 1);
  a.word->Retire();
  CHECK(!a.word->TryTake() && a.word->TryGive(1, &previous) == SemaphoreWord::Give::kSlow);
  // published after its handle was closed: nothing is written
  const X_HANDLE hl = t.Add(&late, 6);
  t.Remove(hl);
  late.at.push_back(hl);
  late.word = Words::Make(0u, 1u, true);
  t.PublishWord(&late);
  CHECK(!g_handle_words.SemaphoreOf(hl) && !g_handle_words.semaphores_elsewhere.load());
  // past the array's end, not lasting, a second table: the imports are told to ask the table
  far.word = Words::Make(1u, 1u, true);
  const X_HANDLE hf = t.Add(&far, HandleWords::kHandles);
  CHECK(!g_handle_words.SemaphoreOf(hf) && g_handle_words.semaphores_elsewhere.exchange(false));
  t.Remove(hf);
  SemaphoreWord own(1, 1);
  b.word = &own;
  const X_HANDLE hb = t.Add(&b, 7);
  CHECK(!g_handle_words.SemaphoreOf(hb) && g_handle_words.semaphores_elsewhere.exchange(false));
  XObject c;
  c.word = Words::Make(1u, 1u, true);
  const X_HANDLE hc = other.Add(&c, 8);
  CHECK(!g_handle_words.SemaphoreOf(hc) && g_handle_words.semaphores_elsewhere.exchange(false));
  other.Remove(hc);
  CHECK(!g_handle_words.SemaphoreOf(0) && !g_handle_words.SemaphoreOf(0xFFFFFFFFu) && !g_handle_words.SemaphoreOf(0xFFFFFFFEu));
  t.owns_handle_words_ = false;
  g_handle_words_owned.store(false);
  // the room for lasting words ends
  int made = 0;
  while (SemaphoreWord* w = rex::thread::LastingWords<SemaphoreWord, 128>::Make(1u, 1u, true)) {
    CHECK(uintptr_t(w) % 64 == 0 && w->lasting());
    ++made;
  }
  CHECK(made == 128);
}

// Port 1672: events in the same entries.
static void Events() {
  ObjectTable t(8192), other(64);
  XObject a, sem, far;
  EventWord word(false, true, false), second(true, false, false);
  const X_HANDLE ha = t.Add(&a, 5);
  CHECK(!g_handle_words.EventOf(ha));
  a.event = &word;
  t.PublishWord(&a);
  CHECK(g_handle_words.EventOf(ha) == &word && word.lasting() && !g_handle_words.SemaphoreOf(ha));
  const X_HANDLE dup = t.Add(&a, 9);
  CHECK(g_handle_words.EventOf(dup) == &word);
  t.Remove(ha);
  CHECK(!g_handle_words.EventOf(ha) && g_handle_words.EventOf(dup) == &word);
  sem.word = Words::Make(1u, 1u, true);
  t.Add(&sem, 5);  // the slot again: a semaphore, no event
  CHECK(!g_handle_words.EventOf(ha) && g_handle_words.SemaphoreOf(ha) == sem.word);
  t.Remove(ha);
  // through a header in the game's memory
  constexpr uint32_t kSignature = 0x52455800u;  // 'REX\0'
  const auto be = [](uint32_t v) { return rex::byte_swap(v); };
  uint32_t header[4] = {1, 0, be(kSignature), be(dup)};
  uint32_t type = 99;
  const HandleWords::Entry* e = g_handle_words.OfHeader(header, 0x1000, kSignature, &type);
  CHECK(e && type == 1 && e->event.load() == &word);
  header[0] = 0xFFFFFF05u;
  e = g_handle_words.OfHeader(header, 0x1000, kSignature, &type);
  CHECK(e && type == 5 && !e->semaphore.load());  // the caller asks for the semaphore of a type 5: there is none
  CHECK(!g_handle_words.OfHeader(header, 0, kSignature, &type) && !g_handle_words.OfHeader(header, 0x1002, kSignature, &type));
  header[2] = 0;  // not met yet
  CHECK(!g_handle_words.OfHeader(header, 0x1000, kSignature, &type));
  header[2] = be(kSignature), header[3] = 0;
  CHECK(!g_handle_words.OfHeader(header, 0x1000, kSignature, &type));
  t.Remove(dup);
  // where an event cannot be entered the imports just take the full way: semaphores_elsewhere says nothing about events
  far.event = &second;
  const X_HANDLE hf = t.Add(&far, HandleWords::kHandles);
  CHECK(!g_handle_words.EventOf(hf) && !g_handle_words.semaphores_elsewhere.load() && !second.lasting());
  t.Remove(hf);
  const X_HANDLE ho = other.Add(&far, 3);
  CHECK(!g_handle_words.EventOf(ho) && !g_handle_words.semaphores_elsewhere.load() && !second.lasting());
  other.Remove(ho);
  // the room for events ends; one that has its place keeps it
  std::vector<std::unique_ptr<EventWord>> all;
  uint32_t made = 1;
  for (uint32_t i = 0; i < HandleWords::kMostEvents + 5; ++i) {
    all.push_back(std::make_unique<EventWord>(false, false, false));
    XObject o;
    o.event = all.back().get();
    const X_HANDLE h = t.Add(&o, 20);
    CHECK((g_handle_words.EventOf(h) == o.event) == o.event->lasting());
    made += o.event->lasting();
    t.Remove(h);
  }
  CHECK(made == HandleWords::kMostEvents);
  const X_HANDLE again = t.Add(&a, 21);
  CHECK(g_handle_words.EventOf(again) == &word);
  t.Remove(again);
  t.owns_handle_words_ = false;
  g_handle_words_owned.store(false);
}

static void Threads(int seconds) {
  using Store = rex::thread::LastingWords<SemaphoreWord, 65536>;
  constexpr uint32_t kSlots = 6;
  ObjectTable t(64);
  std::atomic<bool> stop{false};
  std::atomic<uint64_t> ops{0};
  std::vector<std::thread> threads;
  for (int n = 0; n < 5; ++n)
    threads.emplace_back([&, n] {
      std::mt19937 r(100 + n);
      uint64_t done = 0;
      while (!stop.load(std::memory_order_relaxed)) {
        const uint32_t s = r() % kSlots;
        const uint32_t handle = XObject::kHandleBase + (s << 2);
        for (int i = 0; i < 32; ++i) {
          if (SemaphoreWord* w = g_handle_words.SemaphoreOf(handle)) {
            if (r() & 1)
              w->TryTake();
            else
              w->TryGive(1 + (r() & 1), nullptr);
          }
          ++done;
        }
      }
      ops += done;
    });
  std::mt19937 r(5);
  uint64_t rounds = 0;
  const auto end = std::chrono::steady_clock::now() + std::chrono::seconds(seconds);
  std::vector<SemaphoreWord*> gone;
  XObject objects[kSlots];
  auto make = [&](uint32_t s) {
    objects[s] = XObject();
    t.Add(&objects[s], s);
    objects[s].word = Store::Make(3u, 100u, true);
    if (!objects[s].word) return false;
    t.PublishWord(&objects[s]);
    return true;
  };
  bool room = true;
  for (uint32_t s = 0; s < kSlots; ++s) make(s);
  while (room && std::chrono::steady_clock::now() < end) {
    const uint32_t s = r() % kSlots;
    SemaphoreWord* const w = objects[s].word;
    t.Remove(XObject::kHandleBase + (s << 2));
    CHECK(!g_handle_words.SemaphoreOf(XObject::kHandleBase + (s << 2)));
    w->Retire();
    gone.push_back(w);
    if ((r() & 7) == 0) std::this_thread::yield();
    room = make(s);
    ++rounds;
    if ((rounds & 63) == 0) std::this_thread::sleep_for(std::chrono::microseconds(200));
  }
  stop = true;
  for (auto& th : threads) th.join();
  for (uint32_t s = 0; s < kSlots; ++s) t.ClearHandleWord(s);
  t.owns_handle_words_ = false;
  g_handle_words_owned.store(false);
  for (SemaphoreWord* w : gone) {
    CHECK(!w->TryTake() && w->Count() <= 100);  // refused, and never past the maximum
  }
  std::printf("threads: %llu looks, %llu semaphores closed under them\n", (unsigned long long)ops.load(), (unsigned long long)rounds);
}

// Units: two threads give, two take, through the handle, while a third closes and creates another semaphore in the slot.
static void Units(int seconds) {
  using Store = rex::thread::LastingWords<SemaphoreWord, 65536>;
  ObjectTable t(64);
  std::atomic<bool> stop{false};
  constexpr uint32_t kHandle = XObject::kHandleBase + (3 << 2);
  using Net = std::vector<std::pair<SemaphoreWord*, int64_t>>;
  Net nets[4];
  std::vector<std::thread> threads;
  for (int n = 0; n < 4; ++n)
    threads.emplace_back([&, n] {
      Net& net = nets[n];
      while (!stop.load(std::memory_order_relaxed)) {
        SemaphoreWord* const w = g_handle_words.SemaphoreOf(kHandle);
        if (!w) continue;
        const bool ok = n < 2 ? w->TryGive(1, nullptr) == SemaphoreWord::Give::kDone : w->TryTake();
        if (!ok) continue;
        if (net.empty() || net.back().first != w) net.emplace_back(w, 0);
        net.back().second += n < 2 ? 1 : -1;
      }
    });
  std::vector<SemaphoreWord*> words;
  XObject object;
  const auto end = std::chrono::steady_clock::now() + std::chrono::seconds(seconds);
  while (std::chrono::steady_clock::now() < end) {
    object = XObject();
    t.Add(&object, 3);
    object.word = Store::Make(7u, 1000u, true);
    if (!object.word) break;
    words.push_back(object.word);
    t.PublishWord(&object);
    for (int i = 0; i < 40; ++i) std::this_thread::yield();
    t.Remove(kHandle);
    object.word->Retire();
  }
  stop = true;
  for (auto& th : threads) th.join();
  std::vector<std::pair<SemaphoreWord*, int64_t>> all;
  for (Net& n : nets) all.insert(all.end(), n.begin(), n.end());
  std::sort(all.begin(), all.end());
  size_t i = 0;
  std::sort(words.begin(), words.end());
  int64_t changes = 0;
  for (SemaphoreWord* w : words) {
    int64_t net = 7;
    for (; i < all.size() && all[i].first == w; ++i) net += all[i].second, ++changes;
    CHECK(net == int64_t(w->Count()));  // every unit given is in the word or was taken, whoever closed the handle meanwhile
  }
  CHECK(i == all.size());
  std::printf("units: %zu semaphores one after the other, %lld runs of changes\n", words.size(), (long long)changes);
}

int main(int argc, char** argv) {
  const int seconds = argc > 1 ? std::atoi(argv[1]) : 2;
  Rules();
  Events();
  Threads(seconds);
  Units(seconds);
  return g_bad ? 1 : 0;
}
