// Port 1672: the program of event_imports_test.py (which puts xboxkrnl_threading.cpp's own functions in the marked place).
#include <atomic>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <string>

#include <rex/hot_data.h>
#include <rex/kernel/guest_block_hook.h>
#include <rex/system/util/handle_words.h>
#include <rex/types.h>

static int g_bad = 0;
static uint64_t g_checked = 0;
#define CHECK(x) do { ++g_checked; if (!(x)) { if (++g_bad < 30) std::printf("FAILED line %d: %s (%s)\n", __LINE__, #x, g_now.c_str()); } } while (0)
static std::string g_now;

struct PPCContext {
  static constexpr int kWaitGateSlot = 0, kHandleStripeSlot = 1;
  union Reg { uint64_t u64; uint32_t u32; };
  Reg r3{}, r4{}, r5{}, r6{}, r7{};
  uint32_t host_counters[4] = {};
};
alignas(16) static uint8_t g_memory[4096];
static const char* g_full = nullptr;  // the full call that was made

namespace rex {
template <typename T> struct TestBe {
  T v;
  TestBe& operator=(T x) { v = rex::byte_swap(x); return *this; }
  operator T() const { return rex::byte_swap(v); }
};
namespace memory {
template <typename P> P GuestPtr(uint8_t* base, uint32_t at) { return reinterpret_cast<P>(base + at); }
}
namespace ppc {
template <auto Entry> void HostToGuestFunction(PPCContext& ctx, uint8_t*) { Entry(ctx); }
}
namespace system {
constexpr uint32_t kXObjSignature = 0x52455800u;
}
}  // namespace rex
#define be TestBe  // (rex::be, in the functions under test)
using X_STATUS = uint32_t;
enum : uint32_t { X_STATUS_SUCCESS = 0, X_STATUS_ABANDONED_WAIT_0 = 0x80, X_STATUS_TIMEOUT = 0x102, X_STATUS_INVALID_HANDLE = 0xC0000008u };
// Port 1674: XObject's two waits on a word (their own rules: event_word_test.cpp, xobject.cpp).
static bool g_plain = false;
static uint32_t g_answer = 0, g_word_waits = 0, g_empty_polls = 0, g_hooks = 0;
static uint64_t g_timeout = 0;
static void* g_word = nullptr;
static int32_t g_woken = 0;
static int g_closed_sets = 0, g_closed_resets = 0;  // port 1914
static bool g_gone = false;
struct XObject {
  static bool WaitOnWord(rex::thread::EventWord& word, const uint64_t* timeout, X_STATUS* status) {
    if (!g_plain) return false;
    ++g_word_waits, g_word = &word, g_timeout = timeout ? *timeout : 1, *status = g_answer;
    return true;
  }
  static bool WaitOnWord(rex::thread::SemaphoreWord& word, const uint64_t* timeout, X_STATUS* status) {  // port 1677
    if (!g_plain) return false;
    ++g_word_waits, g_word = &word, g_timeout = timeout ? *timeout : 1, *status = g_answer;
    return true;
  }
  static bool ReleaseToBlocked(rex::thread::SemaphoreWord& word, uint32_t units, int32_t* previous) {
    return g_plain && word.GiveBlocked(units, previous, &g_woken) == rex::thread::SemaphoreWord::Give::kDone;
  }
  static bool ChangeClosedEvent(rex::thread::EventWord& word, bool set) {  // port 1914 (only a closed word may come here)
    if (!word.closed()) std::printf("FAILED: an open word handed on as closed\n"), ++g_bad;
    if (g_gone) return false;
    ++(set ? g_closed_sets : g_closed_resets);
    return true;
  }
  static bool EndEmptyPoll() { return g_plain && ++g_empty_polls; }
};
#define REX_TEST_FULL(name) static void name##_entry(PPCContext& ctx) { g_full = #name; ctx.r3.u64 = 0xF00; }
REX_TEST_FULL(NtSetEvent) REX_TEST_FULL(NtClearEvent) REX_TEST_FULL(KeSetEvent) REX_TEST_FULL(KeResetEvent)
REX_TEST_FULL(KeReleaseSemaphore) REX_TEST_FULL(KeWaitForSingleObject)
using rex::LoadPlain;
using rex::OneAddress;
template <auto Entry, uint32_t Nothing> static void FullWait(PPCContext& ctx, uint8_t*) { Entry(ctx); }
static std::atomic<void (*)(uint32_t)> g_guest_wait_observer{nullptr};
static void FullReleaseSemaphore(PPCContext& ctx, uint8_t*) { g_full = "NtRelease"; ctx.r3.u64 = 0xF00; }
static void ReleaseByTable(PPCContext& ctx, uint8_t*) { g_full = "table"; ctx.r3.u64 = 0xF00; }
static void FullWaitForSingleObjectEx(PPCContext& ctx, uint8_t*) { g_full = "NtWait"; ctx.r3.u64 = 0xF00; }
static void TakeByTableOrWait(PPCContext& ctx, uint8_t*) { g_full = "table"; ctx.r3.u64 = 0xF01; }

//@PART@
#undef be

using rex::system::util::g_handle_words;
using rex::system::util::HandleWords;
using rex::thread::EventWord;
using rex::thread::SemaphoreWord;
constexpr uint32_t kHeader = 0x100, kOut = 0x200, kEventHandle = HandleWords::kFirstHandle + 12, kSemaphoreHandle = kEventHandle + 4;
static void Hook() {}
static void Observe(uint32_t) {}

static void Header(uint32_t type, bool met, uint32_t handle) {
  uint32_t h[4] = {type | 0xABCD00u, 0, met ? rex::byte_swap(rex::system::kXObjSignature) : 0u, rex::byte_swap(handle)};
  std::memcpy(g_memory + kHeader, h, sizeof(h));
}

int main() {
  using namespace rex::kernel;
  auto open_gate = [](uint32_t reasons) { g_wait_gate.store(1u | reasons); };
  for (int manual = 0; manual < 2; ++manual)
    for (int signalled = 0; signalled < 2; ++signalled)
      for (int blocked = 0; blocked < 3; ++blocked)
        for (int closed = 0; closed < 2; ++closed)
          for (int known = 0; known < 2; ++known)
            for (uint32_t reason : {0u, uint32_t(kWaitGateNotReady), uint32_t(kWaitGateCensus), uint32_t(kWaitGateNotes),
                                    uint32_t(kWaitGateEventWordsOff), uint32_t(kWaitGateTerminate), uint32_t(kWaitGateCallbacks)})
              for (int way = 0; way < 11; ++way) {
               for (int gone = 0; gone <= closed; ++gone) {  // port 1914
                g_gone = gone, g_closed_sets = g_closed_resets = 0;
                if (blocked && signalled && !manual) continue;  // (nobody stays blocked on a signalled event)
                EventWord word(manual, false, false);
                uint32_t seen;
                for (int i = 0; i < blocked; ++i) word.Enter(&seen);
                if (signalled) {
                  int32_t w;
                  word.Set(&w);
                  for (int i = 0; i < blocked; ++i) word.Resume(&seen, false);
                }
                if (closed) word.Close();
                g_handle_words.entry[3].event.store(known ? &word : nullptr);
                open_gate(reason);
                const bool by_header = way >= 2;
                PPCContext ctx;
                ctx.host_counters[PPCContext::kWaitGateSlot] = way == 7 ? 0u : 1u;
                ctx.r3.u64 = by_header ? kHeader : kEventHandle;
                const bool with_out = way == 0;
                ctx.r4.u64 = with_out ? kOut : 0;
                std::memset(g_memory + kOut, 0x77, 4);
                Header(way == 4 ? 2 : uint32_t(!manual), way != 5, kEventHandle);
                g_kernel_fast.hook.store(way == 8 ? Hook : nullptr);
                g_guest_wait_observer.store(way == 9 ? Observe : nullptr);
                ctx.r6.u64 = way == 10;  // alertable
                g_now = "manual " + std::to_string(manual) + " signalled " + std::to_string(signalled) + " blocked " +
                        std::to_string(blocked) + " closed " + std::to_string(closed) + " known " + std::to_string(known) + " way " +
                        std::to_string(way) + " reason " + std::to_string(reason >> 24);
                const uint64_t before = word.State();
                g_full = nullptr;
                const bool usual = known && !closed && way != 4 && way != 5;
                const bool shut = known && closed && !gone && way != 4 && way != 5;  // port 1914: the event itself is asked
                const bool gate_ok = (reason & ~(kWaitGateTerminate | kWaitGateCallbacks)) == 0;
                int32_t wake;
                if (way < 6) {
                  // set, then clear, by handle (0, 1) or header (2 to 5)
                  if (by_header) KeSetEvent_raw(ctx, g_memory); else NtSetEvent_raw(ctx, g_memory);
                  if (usual && gate_ok) {
                    CHECK(!g_full && ctx.r3.u32 == (by_header ? 1u : 0u));
                    CHECK(word.State() == EventWord::AfterSet(before, &wake));
                    uint32_t out;
                    std::memcpy(&out, g_memory + kOut, 4);
                    CHECK(out == (with_out ? 0x01000000u : 0x77777777u));
                  } else if (shut && gate_ok) {
                    uint32_t out;
                    std::memcpy(&out, g_memory + kOut, 4);
                    CHECK(!g_full && ctx.r3.u32 == (by_header ? 1u : 0u) && word.State() == before && g_closed_sets == 1);
                    CHECK(out == (with_out ? 0x01000000u : 0x77777777u));
                  } else {
                    CHECK(g_full && ctx.r3.u32 == 0xF00 && word.State() == before);
                    CHECK(std::string(g_full) == (by_header ? "KeSetEvent" : "NtSetEvent"));
                  }
                  const uint64_t then = word.State();
                  g_full = nullptr;
                  ctx.r3.u64 = by_header ? kHeader : kEventHandle;
                  if (by_header) KeResetEvent_raw(ctx, g_memory); else NtClearEvent_raw(ctx, g_memory);
                  if (usual && gate_ok) {
                    CHECK(!g_full && ctx.r3.u32 == (by_header ? 1u : 0u) && word.State() == (then & ~EventWord::kSignal));
                  } else if (shut && gate_ok) {
                    CHECK(!g_full && ctx.r3.u32 == (by_header ? 1u : 0u) && word.State() == then && g_closed_resets == 1);
                  } else {
                    CHECK(g_full && std::string(g_full) == (by_header ? "KeResetEvent" : "NtClearEvent") && word.State() == then);
                  }
                } else {
                  KeWaitForSingleObject_raw(ctx, g_memory);
                  if (usual && reason == 0 && way == 6 && signalled) {
                    CHECK(!g_full && ctx.r3.u32 == 0 && word.State() == EventWord::AfterTake(before));
                  } else {
                    CHECK(g_full && ctx.r3.u32 == 0xF00 && word.State() == before);
                  }
                }
               }
              }
  // semaphores in the game's memory
  for (uint32_t count : {0u, 1u, 5u})
    for (uint32_t most : {5u, 8u})
      for (uint32_t units : {0u, 1u, 3u, 0x7FFFFFFFu, 0x80000000u, 0xFFFFFFFFu})
        for (uint32_t type : {0u, 5u})
          for (int slow = 0; slow < 2; ++slow) {
            SemaphoreWord word(count, most, true);
            if (slow) word.Enter();
            g_handle_words.entry[4].semaphore.store(&word);
            Header(type, true, kSemaphoreHandle);
            g_kernel_fast.hook.store(nullptr);
            g_guest_wait_observer.store(nullptr);
            open_gate(0);
            PPCContext ctx;
            ctx.host_counters[PPCContext::kWaitGateSlot] = 1;
            g_now = "count " + std::to_string(count) + " most " + std::to_string(most) + " units " + std::to_string(units) + " type " +
                    std::to_string(type) + " slow " + std::to_string(slow);
            ctx.r3.u64 = kHeader, ctx.r5.u64 = units;
            g_full = nullptr;
            KeReleaseSemaphore_raw(ctx, g_memory);
            uint32_t now = count;
            if (type == 5 && !slow && units >= 1 && units <= most - count) {
              CHECK(!g_full && ctx.r3.u64 == count);
              now += units;
            } else {
              CHECK(g_full && std::string(g_full) == "KeReleaseSemaphore");
            }
            CHECK(word.Count() == now);
            ctx.r3.u64 = kHeader, ctx.r6.u64 = 0;
            g_full = nullptr;
            KeWaitForSingleObject_raw(ctx, g_memory);
            // (TryTake answers a word with a slow section open: Peek's rule, as NtWaitForSingleObjectEx)
            if (type == 5 && now && !g_full) {
              CHECK(ctx.r3.u64 == 0 && word.Count() == now - 1);
            } else {
              CHECK(g_full && word.Count() == now && (type != 5 || !now || slow));
            }
          }
  // Port 1674: a wait by handle or header that finds nothing: on the word it has, or a poll that ends at once.
  g_plain = true;
  open_gate(0);
  g_kernel_fast.hook.store(nullptr);
  g_guest_wait_observer.store(nullptr);
  constexpr uint32_t kTime = 0x300;
  for (int event = 0; event < 2; ++event)
    for (int by_header = 0; by_header < 2; ++by_header)
      for (int there = 0; there < 2; ++there)
        for (int time = 0; time < 3; ++time)  // none, zero, some
          for (uint32_t answer : {uint32_t(X_STATUS_SUCCESS), uint32_t(X_STATUS_TIMEOUT)})
            for (int off = 0; off < 2; ++off)
              for (int busy = 0; busy < 2; ++busy) {  // (a semaphore with a slow section open)
                EventWord word(false, there, false);
                SemaphoreWord units(there, 5, true);
                if (busy && !event) units.Enter();
                g_handle_words.entry[3].event.store(event ? &word : nullptr);
                g_handle_words.entry[3].semaphore.store(event ? nullptr : &units);
                Header(event ? 1 : 5, true, kEventHandle);
                g_kernel_fast.off.store(off ? uint32_t(kKernelOffWordWaits | kKernelOffSemaphoreSleeps) : 0u);
                g_kernel_fast.hook.store(by_header ? nullptr : +[] { ++g_hooks; });
                const uint64_t t = time == 2 ? rex::byte_swap(uint64_t(-250'000)) : 0;
                std::memcpy(g_memory + kTime, &t, 8);
                g_answer = answer;
                g_word_waits = g_empty_polls = g_hooks = 0, g_word = nullptr, g_full = nullptr;
                PPCContext ctx;
                ctx.host_counters[PPCContext::kWaitGateSlot] = 1;
                ctx.r3.u64 = by_header ? kHeader : kEventHandle;
                (by_header ? ctx.r7 : ctx.r6).u64 = time ? kTime : 0;
                g_now = "event " + std::to_string(event) + " header " + std::to_string(by_header) + " there " + std::to_string(there) +
                        " time " + std::to_string(time) + " answer " + std::to_string(answer) + " off " + std::to_string(off) + " busy " +
                        std::to_string(busy);
                if (by_header) KeWaitForSingleObject_raw(ctx, g_memory); else TakeOrWait(ctx, g_memory);
                if (there && !(busy && !event)) {
                  CHECK(!g_full && ctx.r3.u64 == 0 && !g_word_waits && !g_empty_polls && !g_hooks);
                } else if (off || (!event && !by_header && time == 1 && there)) {
                  CHECK(g_full && ctx.r3.u32 == 0xF00 && !g_word_waits && !g_empty_polls && !g_hooks);
                } else if (event || by_header || time != 1) {  // (port 1677: a semaphore's likewise)
                  CHECK(!g_full && g_word_waits == 1 && g_word == (event ? static_cast<void*>(&word) : &units) && ctx.r3.u64 == answer);
                  CHECK(g_timeout == (time == 0 ? 1u : time == 1 ? 0u : uint64_t(-250'000)));
                  // (a poll that finds nothing publishes the draw run, port 673; for a KEVENT the usual way has no hook)
                  CHECK(g_hooks == uint32_t(!by_header && time == 1 && answer != 0));
                } else {
                  CHECK(!g_full && g_empty_polls == 1 && g_hooks == 1 && ctx.r3.u64 == X_STATUS_TIMEOUT);
                }
              }
  // Port 1677: a release that finds threads asleep on the word, and one with a wait on several objects under way.
  g_kernel_fast.off.store(0);
  g_kernel_fast.hook.store(nullptr);
  for (int plain = 0; plain < 2; ++plain)
    for (int by_header = 0; by_header < 2; ++by_header)
      for (int slow = 0; slow < 2; ++slow)
        for (uint32_t asleep : {0u, 1u, 2u, 4u})
          for (uint32_t units : {0u, 1u, 3u, 5u, 6u, 0x80000000u})
            for (int out = 0; out < 2; ++out) {
              SemaphoreWord word(0, 5, true);
              uint32_t seen = 0;
              for (uint32_t i = 0; i < asleep; ++i) CHECK(word.Enter(&seen, false) == rex::thread::SemaphoreStep::kBlocked);
              if (slow) word.Enter();
              const uint32_t before = word.address()->load();
              g_plain = plain != 0;
              g_handle_words.entry[4].semaphore.store(&word);
              Header(5, true, kSemaphoreHandle);
              g_now = "asleep " + std::to_string(asleep) + " units " + std::to_string(units) + " slow " + std::to_string(slow);
              PPCContext ctx;
              ctx.r3.u64 = by_header ? kHeader : kSemaphoreHandle;
              (by_header ? ctx.r5 : ctx.r4).u64 = units;
              if (!by_header) ctx.r5.u64 = out ? kOut : 0;
              const uint32_t mark = 0x11223344;
              std::memcpy(g_memory + kOut, &mark, 4);
              g_full = nullptr, g_woken = 0;
              if (by_header) KeReleaseSemaphore_raw(ctx, g_memory); else NtReleaseSemaphore_raw(ctx, g_memory);
              uint32_t written;
              std::memcpy(&written, g_memory + kOut, 4);
              const bool done = units >= 1 && units <= 5 && !slow && (asleep == 0 || plain);
              CHECK((g_full == nullptr) == done && ctx.r3.u32 == (done ? 0u : 0xF00u) && word.Count() == (done ? units : 0));
              CHECK(written == (done && out && !by_header ? 0 : mark));
              CHECK(g_woken == int32_t(done ? std::min(units, asleep) : 0));
              CHECK((word.address()->load() != before) == (done && asleep != 0));
            }
  std::printf("%llu checks\n", (unsigned long long)g_checked);
  return g_bad ? 1 : 0;
}
