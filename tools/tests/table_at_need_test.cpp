// Port 1921: rex/table_at_need.h. The table is made once, with its elements' own first values, whichever of many threads asks first;
// no memory: null, asked for once only; and what one thread wrote before it published an element is what another reads.
// Build: clang++ -std=c++20 -O2 -static -I sdk/include tools/tests/table_at_need_test.cpp -o table_at_need_test.exe
#include <rex/table_at_need.h>

#include <atomic>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <thread>
#include <vector>
#if defined(_WIN32)
#include <malloc.h>
#endif

static std::atomic<int> g_made{0}, g_freed{0};
static std::atomic<bool> g_refuse{false};
void* operator new(std::size_t n, std::align_val_t a, const std::nothrow_t&) noexcept {
  if (g_refuse) return nullptr;
  ++g_made;
#if defined(_WIN32)
  void* p = _aligned_malloc(n, std::size_t(a));
#else
  void* p = std::aligned_alloc(std::size_t(a), (n + std::size_t(a) - 1) / std::size_t(a) * std::size_t(a));
#endif
  if (p) std::memset(p, 0xA5, n);  // (memory that held something before)
  return p;
}
void operator delete(void* p, std::align_val_t) noexcept {
  ++g_freed;
#if defined(_WIN32)
  _aligned_free(p);
#else
  std::free(p);
#endif
}

struct alignas(32) Slot {  // as the renderer's: no value of their own
  std::atomic<uint32_t> id;
  uint32_t key[6];
};
struct alignas(64) Object {
  uint32_t words[20] = {};
  uint64_t generation = 7;
  const void* copy = nullptr;
};

static int g_fails = 0;
static void Check(const char* what, bool ok) {
  if (!ok) ++g_fails, std::printf("FAIL: %s\n", what);
}

int main() {
  constexpr std::size_t kSlots = 4096, kObjects = 1024;
  int raced = 0;
  for (int round = 0; round < 200; ++round) {
    static rex::TableAtNeed<Slot, kSlots> s_slots[200];
    static rex::TableAtNeed<Object, kObjects> s_objects[200];
    auto& slots = s_slots[round];
    auto& objects = s_objects[round];
    if (slots.Made() || objects.Made()) Check("nothing before the first call", false);
    const int made = g_made, freed = g_freed;
    std::atomic<int> go{0}, next{0}, wrong{0};
    std::vector<std::thread> threads;
    Slot* got[4] = {};
    for (int t = 0; t < 4; ++t)
      threads.emplace_back([&, t] {
        ++go;
        while (go < 4) {}
        Slot* const s = slots.Get();
        Object* const o = objects.Get();
        got[t] = s;
        // every thread puts the same 200 keys in, or finds them there
        for (uint32_t k = 1; k <= 200; ++k) {
          Slot& slot = s[(k * 2654435761u) % kSlots];
          uint32_t id = slot.id.load(std::memory_order_acquire);
          if (id == 0 && slot.id.compare_exchange_strong(id, ~0u, std::memory_order_acquire, std::memory_order_acquire)) {
            const uint32_t n = uint32_t(next.fetch_add(1));
            if (o[n].generation != 7 || o[n].words[19] || o[n].copy) ++wrong;
            o[n].words[0] = k;
            slot.key[0] = k;
            slot.id.store(n + 1, std::memory_order_release);
            continue;
          }
          while (id == ~0u) id = slot.id.load(std::memory_order_acquire);
          if (slot.key[0] == k && o[id - 1].words[0] != k) ++wrong;
        }
      });
    for (std::thread& t : threads) t.join();
    Check("one table for all", got[0] && got[0] == got[1] && got[0] == got[2] && got[0] == got[3] && slots.Made() == got[0]);
    Check("whole elements", wrong == 0);
    Check("what lost the race was given back", (g_made - made) - (g_freed - freed) == 2);
    raced += g_freed - freed;
    if (reinterpret_cast<uintptr_t>(got[0]) % 64) Check("its alignment", false);
    for (std::size_t i = 0, used = 0; i < kSlots; ++i) {
      used += slots.Made()[i].id != 0;
      if (i == kSlots - 1) Check("the rest is empty", used > 0 && used <= 200);
    }
  }
  static rex::TableAtNeed<Object, 64> none;
  g_refuse = true;
  Check("no memory: null", none.Get() == nullptr);
  g_refuse = false;
  const int before = g_made;
  Check("and it is not tried again", none.Get() == nullptr && none.Made() == nullptr && g_made == before);
  static_assert(sizeof(none) == 16 && decltype(none)::kBytes == sizeof(Object) * 64);
  std::printf("table_at_need_test: %s (%d tables made twice at once)\n", g_fails ? "FAILED" : "ok", raced);
  return g_fails != 0;
}
