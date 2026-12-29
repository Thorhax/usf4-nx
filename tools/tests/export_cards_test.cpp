// Port 1737, driven by export_cards_test.py: the hooks and exports as they stand in sdk/src (string.cpp whole; the functions of
// xboxkrnl_crypt.cpp and xam_net.cpp that fill a buffer, taken out by name), xmemory.h's card writers and xmemory.cpp's two
// MarkExportWrite. For each call: every page whose bytes changed has its card at zero, no page the call may not write has, and the
// bytes were final when the card was written.
#include <algorithm>
#include <atomic>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <random>
#include <string>
#include <utility>
#include <vector>

#include <rex/types.h>
#include <rex/memory/utils.h>
#include <rex/memory/ring_buffer.h>
#include <rex/audio/xma/output_rule.h>

// ---- the window: 1 MB of cards, 1 MB of the game's memory behind it (guest 0x00100000 to 0x001FFFFF)
static std::vector<uint8_t> g_window(0x200000 + 4096);
static uint8_t* g_base = nullptr;
static constexpr uint32_t kFirst = 0x100000, kEnd = 0x200000;
static bool g_key = true;
static std::vector<uint8_t> g_at_mark;
static void AtMark() { g_at_mark.assign(g_base + kFirst, g_base + kEnd); }

namespace rex::memory {
u8* g_store_cards = nullptr;
namespace detail {
constexpr u32 PhysicalHostOffset(u32) noexcept { return 0; }
}
void NoteHostStoreCards(u32, u32) noexcept {}
inline bool Latched() { return g_key; }
#include "cards.inc"
// (sdk/src/core/memory.cpp's, written out: that file needs the whole settings system)
void copy_and_swap_64_unaligned(void* to, const void* from, size_t count) {
  std::vector<uint64_t> v(count);
  std::memcpy(v.data(), from, count * 8);
  for (uint64_t& x : v) x = __builtin_bswap64(x);
  std::memcpy(to, v.data(), count * 8);
}
void copy_and_swap_64_aligned(void* to, const void* from, size_t count) { copy_and_swap_64_unaligned(to, from, count); }
}  // namespace rex::memory

#include "string.inc"

extern "C" {
#include "aes_128/aes.h"
}
#include "crypto/des/des.cpp"
#include "crypto/des/des.h"
#include "crypto/des/des3.h"
namespace rex::kernel::xboxkrnl {
using rex::memory::MarkExportWrite;
static bool GuestRandomOn() { return true; }
static void FillGuestRandom(void* out, size_t n) {
  for (size_t i = 0; i < n; ++i) static_cast<uint8_t*>(out)[i] = uint8_t(i * 7 + 1);
}
#include "crypt.inc"
}  // namespace rex::kernel::xboxkrnl

// ---- xam_net.cpp's receives: a socket that has `have` bytes for the caller
struct N_XSOCKADDR_IN { uint16_t sin_family = 0, sin_port = 0; uint32_t sin_addr = 0; char x_sin_zero[8]{}; };
struct XSOCKADDR_IN {
  rex::be_u16 sin_family, sin_port;
  rex::be_u32 sin_addr;
  char x_sin_zero[8];
  operator N_XSOCKADDR_IN() const { return {}; }
};
static int g_have = 0;
struct XSocket {
  static int Give(uint8_t* to, uint32_t n) {
    if (g_have < 0) return -1;
    const uint32_t k = std::min(uint32_t(g_have), n);
    for (uint32_t i = 0; i < k; ++i) to[i] = uint8_t(0x5A + i * 3);
    return int(k);
  }
  int Recv(void* to, uint32_t n, uint32_t) { return Give(static_cast<uint8_t*>(to), n); }
  int RecvFrom(void* to, uint32_t n, uint32_t, N_XSOCKADDR_IN*, uint32_t*) { return Give(static_cast<uint8_t*>(to), n); }
  int RecvFromNoWait(uint8_t* to, uint32_t n, N_XSOCKADDR_IN*) { return Give(to, n); }
  bool offline() const { return true; }
  int last_error() const { return 0; }
};
static XSocket g_socket;
struct Memory {
  template <typename T = uint8_t*> T TranslateVirtual(uint32_t a) { return reinterpret_cast<T>(g_base + a); }
} g_memory;
struct SocketPtr { XSocket* p; XSocket* get() const { return p; } XSocket* operator->() const { return p; } bool operator!() const { return !p; } };
#define REX_KERNEL_OBJECTS() (&g_objects)
#define REX_KERNEL_MEMORY() (&g_memory)
struct Objects { template <typename T> SocketPtr LookupObject(uint32_t) { return {&g_socket}; } } g_objects;
struct XThread { static void SetLastError(uint32_t) {} };
static bool SetHostSocketError(XSocket*) { return true; }
struct PendingRecv {
  uint32_t socket = 0;
  std::vector<std::pair<uint32_t, uint32_t>> buffers;
  uint32_t from = 0, from_len = 0, flags = 0;
};
namespace memory = rex::memory;
#include "net.inc"

// ---- the harness
static int g_bad = 0;
static std::mt19937 g_rng(1737);
static uint32_t R(uint32_t n) { return g_rng() % n; }
static uint8_t* At(uint32_t a) { return g_base + a; }

using Ranges = std::vector<std::pair<uint32_t, uint32_t>>;
static bool In(const Ranges& ranges, uint32_t page) {
  for (const auto& [a, n] : ranges)
    if (n && a >> 12 <= page && (a + n - 1) >> 12 >= page) return true;
  return false;
}

// `may`: what the call fills. `also`: a state of fixed size it writes and does not mark.
template <typename F>
static void Call(const char* what, const Ranges& may, F&& f, const Ranges& also = {}) {
  static std::vector<uint8_t> before;
  std::memset(g_base, 1, kFirst);
  before.assign(g_base + kFirst, g_base + kEnd);
  g_at_mark.clear();
  f();
  const char* why = nullptr;
  if (std::memchr(g_base, 0, kFirst >> 12) || std::memchr(g_base + (kEnd >> 12), 0, kFirst - (kEnd >> 12)))
    why = "a page outside the memory it was given is marked";
  for (uint32_t page = kFirst >> 12; page < kEnd >> 12; ++page) {
    const bool zero = g_base[page] == 0;
    if (zero && !g_key) why = "marked with the key off";
    if (zero && !In(may, page)) why = "a page it does not write is marked";
    if (g_key && !zero && !In(also, page) && std::memcmp(before.data() + (size_t(page) << 12) - kFirst, g_base + (size_t(page) << 12), 4096))
      why = "a page it wrote is not marked";
  }
  if (g_key && !why && !g_at_mark.empty() && std::memcmp(g_at_mark.data(), g_base + kFirst, kEnd - kFirst))
    why = "marked before the last byte";
  if (why && ++g_bad <= 12) printf("%s: %s\n", what, why);
}

static void Fill() {
  for (uint32_t i = kFirst; i < kEnd; i += 4) {
    const uint32_t v = g_rng();
    std::memcpy(At(i), &v, 4);
  }
}
static void Text(uint32_t at, uint32_t n) {  // n letters and a 0
  for (uint32_t i = 0; i < n; ++i) At(at)[i] = uint8_t('a' + R(26));
  At(at)[n] = 0;
}
static void Wide(uint32_t at, uint32_t n) {
  for (uint32_t i = 0; i < n; ++i) At(at)[i * 2] = 0, At(at)[i * 2 + 1] = uint8_t('a' + R(26));
  At(at)[n * 2] = At(at)[n * 2 + 1] = 0;
}
static uint32_t Near(uint32_t base) { return base + 4096 - R(80); }  // (just before a page's end)

static void Strings() {
  using namespace rex::kernel::crt;
  const auto c = [](uint32_t a) { return reinterpret_cast<char*>(At(a)); };
  const auto w = [](uint32_t a) { return reinterpret_cast<int16_t*>(At(a)); };
  for (int k = 0; k < 40; ++k) {
    const uint32_t s = 0x110000 + R(4096), d = Near(0x130000), n = R(5) ? R(200) : 4000 + R(9000);
    Text(s, n);
    const uint32_t room = R(2) ? n + 1 + R(9000) : 1 + R(n + 1);
    Call("strncpy", {{d, room}}, [&] { native_strncpy(c(d), c(s), room); });
    Call("strcpy_s", {{d, room}}, [&] { native_strcpy_s(c(d), room, c(s)); });
    Call("strcpy_s without a source", {{d, 1}}, [&] { native_strcpy_s(c(d), room, nullptr); });
    Call("lstrcpyA", {{d, n + 1}}, [&] { native_lstrcpyA(c(d), c(s)); });
    Call("lstrcpynA", {{d, room}}, [&] { native_lstrcpynA(c(d), c(s), int(room)); });
    Call("lstrcpynA of 0", {}, [&] { native_lstrcpynA(c(d), c(s), 0); });
    const uint32_t head = R(6000);
    Text(d, head);
    Call("lstrcatA", {{d + head, n + 1}}, [&] { native_lstrcatA(c(d), c(s)); });
    Wide(s & ~1u, n);
    const uint32_t e = d & ~1u, t = s & ~1u;
    Call("wcscpy", {{e, n * 2 + 2}}, [&] { native_wcscpy(w(e), w(t)); });
    const uint32_t count = R(2) ? n + 1 + R(5000) : R(n + 1);
    Call("wcsncpy", {{e, count * 2}}, [&] { native_wcsncpy(w(e), w(t), int(count)); });
    Call("wcsncpy_s", {{e, room * 2}}, [&] { native_wcsncpy_s(w(e), room, w(t), R(2) ? n : R(n + 1)); });
    Call("wcsncpy_s, cut", {{e, room * 2}}, [&] { native_wcsncpy_s(w(e), room, w(t), R(2) ? 0xFFFFFFFFu : n); });
    Call("wcsncpy_s without a source", {{e, 2}}, [&] { native_wcsncpy_s(w(e), room, nullptr, 5); });
    // The closing 0 alone on its page.
    const uint32_t few = 2 + 2 * R(100), last = 0x150000 - few, wide = 0x150000 - few * 2;
    Text(s, few);
    std::memset(At(0x150000), 0xEE, 64);
    Call("strcpy_s, its 0 on the next page", {{last, few + 1}}, [&] { native_strcpy_s(c(last), 9000, c(s)); });
    std::memset(At(0x150000), 0xEE, 64);
    Call("lstrcpyA, its 0 on the next page", {{last, few + 1}}, [&] { native_lstrcpyA(c(last), c(s)); });
    std::memset(At(0x150000), 0xEE, 64);
    Call("lstrcpynA, its 0 on the next page", {{last, few + 1}}, [&] { native_lstrcpynA(c(last), c(s), int(few + 1)); });
    Wide(t, few);
    std::memset(At(0x150000), 0xEE, 64);
    Call("wcscpy, its 0 on the next page", {{wide, few * 2 + 2}}, [&] { native_wcscpy(w(wide), w(t)); });
    std::memset(At(0x150000), 0xEE, 64);
    Call("wcsncpy_s, its 0 on the next page", {{wide, few * 2 + 2}}, [&] { native_wcsncpy_s(w(wide), 9000, w(t), few); });
    Text(d, 9000);
    for (uint32_t i = 0; i < 9000; i += 1 + R(6000)) At(d)[i] = ',';
    for (char* p = c(d); p; p = nullptr)
      for (int i = 0; i < 5; ++i)
        Call("strtok", {{d, 9001}}, [&] { native_strtok(i ? nullptr : p, ","); });
  }
}

template <typename T>
static rex::MappedPtr<T> P(uint32_t a) { return rex::MappedPtr<T>(reinterpret_cast<T*>(At(a)), a); }
static mapped_void V(uint32_t a) { return mapped_void(static_cast<void*>(At(a)), a); }

static void Crypt() {
  using namespace rex::kernel::xboxkrnl;
  constexpr uint32_t kKey = 0x101000, kState = 0x103000, kFeed = 0x105000;
  for (int k = 0; k < 24; ++k) {
    Fill();
    const uint32_t in = 0x110000 + 16 * R(200), inplace = R(2), out = inplace ? in : 0x140000 + 16 * R(255), n = R(4) ? R(3000) : 9000 + R(20000);
    const uint32_t blocks8 = n & ~7u, blocks16 = n & ~15u;
    const Ranges feed{{kFeed, 16}}, state{{kState, 0x180}};
    Call("RC4", {{in, n}}, [&] { XeCryptRc4_entry(V(kKey), 16, V(in), n); });
    Call("RC4 state", {}, [&] { XeCryptRc4Key_entry(P<XECRYPT_RC4_STATE>(kState), V(kKey), 16); }, state);
    Call("RC4 by a state", {{in, n}}, [&] { XeCryptRc4Ecb_entry(P<XECRYPT_RC4_STATE>(kState), V(in), n); }, state);
    Call("swap", {{out, blocks8}}, [&] { XeCryptBnQw_SwapDwQwLeBe_entry(P<uint64_t>(in), P<uint64_t>(out), blocks8 / 8); });
    Call("random", {{out, n}}, [&] { XeCryptRandom_entry(V(out), n); });
    XeCryptAesKey_entry(P<XECRYPT_AES_STATE>(kState), V(kKey));
    for (uint32_t way = 0; way < 2; ++way) {
      Call("AES ECB", {{out, 16}}, [&] { XeCryptAesEcb_entry(P<XECRYPT_AES_STATE>(kState), V(in), V(out), way); });
      Call("AES CBC", {{out, blocks16}}, [&] { XeCryptAesCbc_entry(P<XECRYPT_AES_STATE>(kState), V(in), blocks16, V(out), V(kFeed), way); }, feed);
    }
    XeCryptDes3Key_entry(P<XECRYPT_DES3_STATE>(kState), P<rex::be_u64>(kKey));
    for (uint32_t way = 0; way < 2; ++way) {
      Call("DES3 ECB", {{out, 8}}, [&] { XeCryptDes3Ecb_entry(P<XECRYPT_DES3_STATE>(kState), P<rex::be_u64>(in), P<rex::be_u64>(out), way); });
      Call("DES3 CBC", {{out, blocks8}}, [&] {
        XeCryptDes3Cbc_entry(P<XECRYPT_DES3_STATE>(kState), P<rex::be_u64>(in), blocks8, P<rex::be_u64>(out), P<rex::be_u64>(kFeed), way); }, feed);
    }
  }
}

static void Net() {
  for (int k = 0; k < 200; ++k) {
    const uint32_t to = Near(0x120000), n = 1 + R(9000), other = Near(0x150000), m = 1 + R(9000);
    std::memset(At(0x120000), 0, 0x50000);
    g_have = int(R(4) ? R(12000) : 0) - int(R(5) == 0 ? 20000 : 0);
    const uint32_t got = g_have < 0 ? 0 : std::min<uint32_t>(uint32_t(g_have), n);
    Call("recv", {{to, got}}, [&] { NetDll_recv_entry(0, 1, V(to), n, 0); });
    std::memset(At(0x120000), 0, 0x50000);
    Call("recvfrom", {{to, got}}, [&] { NetDll_recvfrom_entry(0, 1, V(to), n, 0, rex::MappedPtr<XSOCKADDR_IN>(), mapped_u32()); });
    std::memset(At(0x120000), 0, 0x50000);
    PendingRecv call;
    call.buffers = {{to, n}, {other, m}};
    const uint32_t rest = g_have > int(n) ? std::min<uint32_t>(uint32_t(g_have) - n, m) : 0;
    Call("a datagram in two buffers", {{to, got}, {other, rest}}, [&] { TakeDatagram(&g_socket, call); });
  }
}

// The decoder's ring: what RingBuffer::Write changed is what WrittenParts names, for a ring anywhere in physical memory.
static void Xma() {
  std::vector<uint8_t> pcm(256 * 64);
  for (int k = 0; k < 4000; ++k) {
    const uint32_t blocks = 1 + R(31), capacity = blocks * 256, ring = 0x04000000u + R(0x100000) * 256;
    std::vector<uint8_t> bytes(capacity, 0);
    rex::memory::RingBuffer rb(bytes.data(), capacity);
    const uint32_t start = R(blocks) * 256;
    rb.set_read_offset(R(3) ? R(blocks) * 256 : start);
    rb.set_write_offset(start);
    const uint32_t before = rb.write_offset(), room = rb.write_count() / 256, n = R(room + 1);
    for (auto& b : pcm) b = uint8_t(1 + R(255));
    for (uint32_t left = n; left;) {
      const uint32_t part = 1 + R(left);
      rb.Write(pcm.data(), size_t(part) * 256);
      left -= part;
    }
    std::memset(g_base, 1, kFirst);
    std::vector<uint8_t> named(capacity, 0);
    rex::audio::WrittenParts(rb.capacity(), before, rb.write_offset(), n != 0, [&](uint32_t at, uint32_t len) {
      for (uint32_t i = 0; i < len; ++i) ++named.at(at + i);
      rex::memory::MarkExportWritePhysical((R(2) ? 0xC0000000u : 0u) + ring + at, len);
    });
    bool ok = true;
    for (uint32_t i = 0; i < capacity; ++i) ok &= named[i] == (bytes[i] != 0);
    const uint32_t low = 0xA0000 + (ring >> 12), high = 0xA0000 + ((ring + capacity - 1) >> 12);
    ok &= !std::memchr(g_base, 0, low) && !std::memchr(g_base + high + 1, 0, kFirst - high - 1);
    for (uint32_t page = low; page <= high; ++page) {
      bool wrote = false;
      for (uint32_t i = 0; i < capacity; ++i) wrote |= bytes[i] && 0xA0000 + ((ring + i) >> 12) == page;
      ok &= (g_base[page] == 0) == (wrote && g_key);
    }
    if (!ok && ++g_bad <= 12) printf("XMA: the ring's written blocks and the marked ones differ\n");
  }
  std::memset(g_base, 1, kFirst);
  rex::memory::MarkExportWritePhysical(0x1FFFF000u, 0x3000);  // the end of physical memory
  if (g_key && (g_base[0xBFFFF] || !g_base[0xC0000])) ++g_bad, printf("the end of physical memory\n");
}

int main() {
  g_base = reinterpret_cast<uint8_t*>((reinterpret_cast<uintptr_t>(g_window.data()) + 4095) & ~uintptr_t(4095));
  rex::memory::g_store_cards = g_base;
  for (int off = 0; off < 2; ++off) {
    g_key = !off;
    Fill();
    Strings();
    Crypt();
    Net();
    Xma();
  }
  uint8_t outside[8] = {};  // a pointer that is not the game's
  g_key = true;
  std::memset(g_base, 1, kFirst);
  rex::memory::MarkExportWrite(outside, sizeof(outside));
  rex::memory::MarkExportWrite(nullptr, 8);
  rex::memory::MarkExportWrite(g_base + kFirst, 0);
  for (uint32_t i = 0; i < kFirst; ++i) g_bad += g_base[i] == 0;
  printf("export_cards_test (calls): %s\n", g_bad ? "FAILED" : "ok");
  return g_bad != 0;
}
