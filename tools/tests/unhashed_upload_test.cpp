// Ports 1734 and 1735 (renut_unhashed_uploads, renut_unlock_rows): render/textures.cpp's own checks and uploads of a linear texture
// (taken out of the file by unhashed_upload_test.py), over a memory whose pages are written, unlocked, written again with the same
// bytes, and written between a check and the kick that reads them. After every kick the image must hold, byte by byte, what the
// memory held at the check or at the read. And what it costs: bytes hashed, bytes read for uploads, against the old way.
#include <algorithm>
#include <array>
#include <atomic>
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <memory>
#include <random>
#include <utility>
#include <vector>

#include "renut_engine/gpu/render/texture_pages_rule.h"
#include "renut_engine/gpu/render/unhashed_upload_rule.h"

using u8 = uint8_t;
using u32 = uint32_t;

// ---- the engine, as far as these functions see it
constexpr u32 kPages = 64, kFirstPage = 16;
alignas(4096) u8 g_memory[(kFirstPage + kPages + 2) * 4096];
bool g_card[kFirstPage + kPages + 2];
u32 g_serial_of[kFirstPage + kPages + 2];
uint64_t g_flush = 1;
uint64_t g_hashed = 0, g_read = 0, g_waits = 0;
bool g_key_unhashed = true, g_key_rows = true, g_key_dynamic_rows = true, g_cards_on = true, g_always_checked = true;
bool g_key_pages = true, g_key_heads = true, g_key_pages_verify = false;  // tabletennis-nx: tt_texture_page_hashes, _heads, _hashes_verify

#define REXCVAR_DEFINE_BOOL(name, value, group, text) \
  struct Cvar_##name {                                \
    Cvar_##name &lifecycle(int) { return *this; }     \
  };                                                  \
  static Cvar_##name cvar_##name = Cvar_##name()
#define REXCVAR_GET(name) KeyOf(#name)
#define RGPU_INFO(...) ((void)0)
namespace fmt {
template <class... A>
std::string format(const char *, A &&...) { return {}; }
}  // namespace fmt
#define RGPU_WARN(...) ((void)0)
bool KeyOf(const char *name) {
  if (!std::strcmp(name, "renut_unhashed_uploads"))
    return g_key_unhashed;
  if (!std::strcmp(name, "renut_unlock_rows"))
    return g_key_rows;
  if (!std::strcmp(name, "banjo_renut_dynamic_texture_rows"))
    return g_key_dynamic_rows;
  if (!std::strcmp(name, "tt_texture_page_hashes"))
    return g_key_pages;
  if (!std::strcmp(name, "tt_texture_page_heads"))
    return g_key_heads;
  if (!std::strcmp(name, "tt_texture_page_hashes_verify"))
    return g_key_pages_verify;
  return false;  // (renut_cards_whole_texture_hash, renut_static_linear_textures, banjo_renut_dynamic_texture_rows_blocks)
}
namespace rex {
namespace cvar {
struct Lifecycle {
  static constexpr int kInitOnly = 0;
};
}  // namespace cvar
template <class F>
bool LatchedFlag(std::atomic<int8_t> &, F f) { return f(); }
}  // namespace rex
namespace banjo::renut_gpu {
int g_ab_off_plain = 0;
bool TtAbOn(int n) { return g_ab_off_plain != n; }
bool StoreCardsOn() { return g_cards_on; }
bool StoreCardsVerifyOn() { return false; }
void CountTextureCards(uint64_t, int) {}
uint64_t ContentHash64(const void *data, size_t size, uint64_t seed = 0) {
  g_hashed += size;
  uint64_t h = seed ^ 0x1234567;
  const auto *p = static_cast<const u8 *>(data);
  for (size_t i = 0; i < size; i += 8) {
    uint64_t w;
    std::memcpy(&w, p + i, 8);
    h = (h ^ w) * 0x100000001B3ull;
    h ^= h >> 29;
  }
  return h;
}
}  // namespace banjo::renut_gpu
namespace plume {
enum class RenderFormat { UNKNOWN, R8 };
enum class RenderTextureLayout { UNKNOWN, COPY_DEST };
enum class RenderBarrierStage { COPY };
struct RenderTexture {
  std::vector<u8> rows;
  u32 pitch = 0;
};
struct RenderTextureBarrier {
  RenderTextureBarrier(RenderTexture *, RenderTextureLayout) {}
};
struct RenderTextureCopyLocation {
  RenderTexture *texture = nullptr;
  const u8 *from = nullptr;
  u32 width = 0, height = 0, pitch = 0;
  static RenderTextureCopyLocation Subresource(RenderTexture *t, u32, u32) { return {t}; }
  static RenderTextureCopyLocation PlacedFootprint(const u8 *base, RenderFormat, u32 w, u32 h, u32, u32 row_texels, uint64_t offset) {
    return {nullptr, base + offset, w, h, row_texels};
  }
};
struct Copy {
  RenderTextureCopyLocation to, from;
  u32 y;
};
struct RenderCommandList {
  std::vector<Copy> copies;
  void barriers(RenderBarrierStage, RenderTextureBarrier) {}
  void copyTextureRegion(RenderTextureCopyLocation to, RenderTextureCopyLocation from, u32, u32 y, u32, const void *) {
    copies.push_back({to, from, y});
  }
};
}  // namespace plume
struct UploadAllocation {
  struct Ref {
    const u8 *ref = nullptr;
    uint64_t offset = 0;
  } ref;
  void *cpu = nullptr;
  explicit operator bool() const { return cpu != nullptr; }
};
struct Ring {
  std::vector<std::unique_ptr<u8[]>> parts;
  UploadAllocation Allocate(uint64_t size, u32) {
    parts.push_back(std::make_unique<u8[]>(size));
    return {{parts.back().get(), 0}, parts.back().get()};
  }
};
struct Machine {
  plume::RenderCommandList list, *command_list = &list;
  Ring uploads[1];
  u32 frame = 0;
} g_machine;
Machine &State() { return g_machine; }
namespace gpu_profile {
u32 Label(const char *) { return 0; }
void Mark(Machine &, u32) {}
}  // namespace gpu_profile

namespace renut::gpu {
enum class TextureDimension { Tex2D, Tex3D };
struct TextureFetch {
  bool Tiled() const { return false; }
  TextureDimension Dimension() const { return TextureDimension::Tex2D; }
  int Format() const { return 0; }
};
struct FormatInfo {
  bool decoded_blocks = false;
  u32 block_size = 1, guest_block_bytes = 1, host_block_bytes = 1;
  plume::RenderFormat host = plume::RenderFormat::R8;
};
struct HostTexture {
  u32 guest_va = 0xA0000000, sample_pages[2] = {}, sample_sizes[2] = {}, hash_interval = UINT32_MAX;
  uint64_t last_hash = 0, content_hash = 0, read_interval = UINT64_MAX, lock_whole_hash = 0, resolve_signature = 0;
  bool lock_whole_known = false, gpu_written = false, uploaded = false, unlocked = false, lock_driven = false, dynamic = false;
  bool linear_steady = false, stacked = false;
  uint8_t alpha_known = 0;
  uint64_t unlock_frame = 0, verified_frame = 0, steady_sample_hash = 0;
  u32 changes = 0, steady_checks = 0, width = 0, height = 0, alloc_width = 0, alloc_height = 0, depth = 1, mip_levels = 1;
  UnhashedUploads unhashed;
  FormatInfo info;
  std::unique_ptr<plume::RenderTexture> texture;
  std::unique_ptr<TexturePages> page_hashes;
  plume::RenderTextureLayout layout = plume::RenderTextureLayout::UNKNOWN;
};
struct TextureLevelLayout {
  u32 page = 0, offset = 0, pitch_texels = 0, height = 0, tail_x_blocks = 0, tail_y_blocks = 0, tail_z = 0;
  bool in_tail = false;
};
u32 g_pitch = 0;
TextureLevelLayout GetTextureLevelLayout(const TextureFetch &, u32) { return {kFirstPage, 0, g_pitch, 0, 0, 0, 0, false}; }
void FormatBlockSize(int, u32 &w, u32 &h) { w = h = 1; }
template <class T>
T *GuestPhysicalPtr(u32 pa) { return reinterpret_cast<T *>(g_memory + pa); }

// The store cards' rule (draw.cpp PagesClean): a written page's card is cleared and the page gets this interval's number; it is clean
// for who proved it in a later one. The page in front counts too: a store may run on from it.
bool GuestRangeCardsClean(const u8 *data, size_t bytes, uint64_t proven) {
  const u32 first = (u32(data - g_memory) >> 12) - 1, last = u32(data - g_memory + bytes - 1) >> 12;
  bool clean = true;
  for (u32 p = first; p <= last; ++p) {
    if (g_card[p]) {
      g_card[p] = false;
      g_serial_of[p] = u32(g_flush);
    }
    clean &= g_serial_of[p] < u32(proven);
  }
  return clean;
}
uint64_t CardsInterval() { return g_flush; }
uint32_t NextPageWritten(uint32_t page, uint32_t last, uint32_t since) {
  while (page <= last && g_serial_of[page] < since)
    ++page;
  return page;
}
void KnowGuestExtent(const TextureFetch &, HostTexture &) {}
// Now and then a read is waited for: it writes behind the look at the cards, and its marks are seen at the next one.
u32 g_read_every = 0;
void (*g_read_lands)() = nullptr;
bool WaitStreamReadsLocked(HostTexture &) {
  if (++g_waits; !g_read_every || !g_read_lands || g_waits % g_read_every)
    return false;
  g_read_lands();
  return true;
}
uint64_t SampleHash(const TextureFetch &, HostTexture &) { return 0; }
uint64_t SampleHashOf(const u32 (&)[2], const u32 (&)[2]) { return 0; }
bool WholeHash3D(const TextureFetch &, const HostTexture &) { return false; }
bool LockedSinceCheck(HostTexture &) { return false; }
uint64_t HashAfterLock(const TextureFetch &, HostTexture &, bool) { return 0; }
u32 SampledExtentBytes(const HostTexture &) { return 0; }
bool CardsVerifyDiffers(const TextureFetch &, HostTexture &, bool, uint64_t) { return false; }
template <class F>
uint64_t WholeCheckedHash(uint64_t h, bool, uint64_t &, uint64_t &, bool &, F) { return h; }
void LogWholeHashUpload(const HostTexture &, uint64_t) {}
uint64_t g_cards_whole[2] = {};
u32 g_refresh_kind = 0;
uint64_t g_frame = 100;
bool LockTexturesAlwaysChecked() { return g_always_checked; }
void ApplyUnlocksLocked() {}
struct LevelSource {
  const u8 *base = nullptr;
  u32 pitch_blocks = 0, height_blocks = 0, x_blocks = 0, y_blocks = 0, z_offset = 0;
};
struct PendingFill {
  FormatInfo info;
  TextureFetch fetch;
  LevelSource src;
  u32 blocks_w, blocks_h, depth;
  u8 *dst;
  u32 row_pitch, slice_pitch;
};
std::vector<PendingFill> g_fills;
void PendTextureFill(const PendingFill &f) { g_fills.push_back(f); }
bool UploadDirtyBlockRowsLocked(HostTexture &, const TextureFetch &) { return false; }
bool Upload(HostTexture &t, const TextureFetch &fetch, bool defer) {
  WaitStreamReadsLocked(t);
  t.read_interval = CardsInterval() + (defer ? 1 : 0);
  UploadAllocation a = State().uploads[0].Allocate(uint64_t(t.width) * t.height, 512);
  PendTextureFill({t.info, fetch, {g_memory + kFirstPage * 4096, g_pitch}, t.width, t.height, 1, static_cast<u8 *>(a.cpu), t.width, 0});
  State().list.copies.push_back({{t.texture.get()}, {nullptr, a.ref.ref, t.width, t.height, t.width}, 0});
  return true;
}

std::vector<std::pair<u32, HostTexture *>> g_textures;

#include "unhashed.inc"  // textures.cpp's functions
}  // namespace renut::gpu

using namespace renut::gpu;

struct World {
  HostTexture t;
  std::vector<u8> at_check;
  uint64_t wrong = 0, checks = 0, unwaited = 0, unwaited_dynamic = 0, unnamed = 0;
  u32 next = 1;

  World(u32 width, u32 height, u32 pitch) {
    g_pitch = pitch;
    std::memset(g_memory, 0, sizeof(g_memory));
    std::memset(g_card, 0, sizeof(g_card));
    std::memset(g_serial_of, 0, sizeof(g_serial_of));
    g_machine.list.copies.clear();
    g_machine.uploads[0].parts.clear();
    g_fills.clear();
    t.width = t.alloc_width = width;
    t.height = t.alloc_height = height;
    t.sample_pages[0] = kFirstPage;
    t.sample_sizes[0] = pitch * height;
    t.texture = std::make_unique<plume::RenderTexture>();
    t.texture->pitch = width;
    t.texture->rows.assign(size_t(width) * height, 0xEE);
    g_hashed = g_read = 0;
    g_unlock_rows_hold = true;
    for (UnlockRowsCheck &c : g_unlock_rows_checks)
      c = {};
    g_textures = {{t.guest_va, &t}};
  }
  World(const World &) = delete;
  u32 Bytes() const { return t.sample_sizes[0]; }
  // 'front': one mark, on the first byte's page, where no more than 256 bytes lie behind that page (a store, or a group of them).
  void Write(u32 offset, u32 size, bool same = false, bool front = false) {
    size = std::min(size, Bytes() - offset);
    u8 *p = g_memory + kFirstPage * 4096 + offset;
    if (!same) {
      const u32 v = next++ * 0x9E3779B1u;
      for (u32 i = 0; i < size; ++i)
        p[i] = u8((v >> (i % 4 * 8)) + i / 4 + (v >> 13));
    }
    const u32 at = u32(p - g_memory), end = at + size;
    front &= end > (at | 4095u) + 1 && end - ((at | 4095u) + 1) <= 256;
    for (u32 q = at >> 12; q <= (front ? at : end - 1) >> 12; ++q)
      g_card[q] = true;
  }
  // A host function that marks no card.
  void WriteUnmarked(u32 offset, u32 size) {
    const std::vector<u8> marks(std::begin(g_card), std::end(g_card));
    Write(offset, size);
    std::copy(marks.begin(), marks.end(), std::begin(g_card));
  }
  void Unlock() {  // ApplyUnlocksSlowLocked
    t.unlocked = true;
    t.unlock_frame = g_frame;
    t.lock_driven = true;
  }
  void Check() {
    at_check.assign(g_memory + kFirstPage * 4096, g_memory + kFirstPage * 4096 + Bytes());
    const uint64_t waits = g_waits;
    const bool dynamic = t.dynamic;
    const uint64_t name = t.content_hash, unhashed = g_unhashed_uploads[0];
    RefreshLinearLocked(t, TextureFetch{});
    if (g_read_every)  // (what a read wrote meanwhile is what the check is of)
      at_check.assign(g_memory + kFirstPage * 4096, g_memory + kFirstPage * 4096 + Bytes());
    // (not for one that changes all the time: its rows went up without that wait before port 1734 too)
    (dynamic ? unwaited_dynamic : unwaited) += !g_fills.empty() && g_waits == waits;
    // (a texture's cube twin is filled again when content_hash is another one)
    unnamed += g_unhashed_uploads[0] != unhashed && (t.content_hash == name || !t.content_hash);
    ++checks;
  }
  // Somebody else's proof over some of its pages (another texture there, a vertex buffer): it takes their cards.
  void OthersProof(u32 offset, u32 size) {
    GuestRangeCardsClean(g_memory + kFirstPage * 4096 + offset, std::min(size, Bytes() - offset), g_flush);
  }
  // The kick: a new interval, then the bytes are read; 'between' may write in the middle.
  template <class F>
  void Kick(F between, bool checked) {
    ++g_flush;
    between();
    for (const PendingFill &f : g_fills) {
      for (u32 y = 0; y < f.blocks_h; ++y)
        std::memcpy(f.dst + size_t(y) * f.row_pitch, f.src.base + size_t(f.src.y_blocks + y) * f.src.pitch_blocks + f.src.x_blocks, f.blocks_w);
      g_read += uint64_t(f.blocks_w) * f.blocks_h;
    }
    for (const plume::Copy &c : g_machine.list.copies)
      for (u32 y = 0; y < c.from.height; ++y)
        std::memcpy(c.to.texture->rows.data() + size_t(c.y + y) * c.to.texture->pitch, c.from.from + size_t(y) * c.from.pitch, c.from.width);
    g_fills.clear();
    g_machine.list.copies.clear();
    g_machine.uploads[0].parts.clear();
    if (!checked)
      return;
    const u8 *now = g_memory + kFirstPage * 4096;
    for (u32 y = 0; y < t.height; ++y)
      for (u32 x = 0; x < t.width; ++x) {
        const u8 v = t.texture->rows[size_t(y) * t.width + x];
        if (v != at_check[size_t(y) * g_pitch + x] && v != now[size_t(y) * g_pitch + x]) {
          ++wrong;
          return;
        }
      }
  }
};

int g_failed = 0;
uint64_t g_page_answers = 0, g_page_bytes = 0, g_page_of = 0, g_page_verified = 0;  // tabletennis-nx: checks answered by the written pages
uint64_t g_unwaited_dynamic[2] = {};  // renut_unhashed_uploads off, on
void Expect(bool ok, const char *what) {
  if (!ok) {
    if (g_failed < 20)
      printf("FAILED: %s\n", what);
    ++g_failed;
  }
}

// Any order of everything.
void Random(u32 seed) {
  std::mt19937 rng(seed);
  auto one_in = [&](u32 n) { return rng() % n == 0; };
  const u32 width = 64 + rng() % 900, pitch = (width + 255) / 256 * 256, height = 8 + rng() % (kPages * 4096 / pitch - 8);
  g_key_unhashed = !one_in(8);
  g_key_rows = !one_in(4);
  g_key_dynamic_rows = !one_in(6);
  g_cards_on = !one_in(12);
  g_always_checked = one_in(2);
  g_key_pages = !one_in(4);
  g_key_heads = !one_in(3);
  g_key_pages_verify = one_in(5);
  std::fill(std::begin(g_page_hashes), std::end(g_page_hashes), 0);
  g_flush = one_in(4) ? 1 : 1 + rng() % 1000;
  World w(width, height, pitch);
  // How this texture lives, for a while: how often it is written, whole or in parts, with the same bytes, with an unlock.
  u32 every = 1, whole = 1, same = 0, late = 0;
  bool locks = false;
  for (u32 f = 0; f < 700; ++f, ++g_frame) {
    if (f % 60 == 0) {
      every = 1 + rng() % 4;
      whole = rng() % 3;
      same = one_in(3) ? 1 + rng() % 3 : 0;
      late = one_in(2) ? 0 : 1 + rng() % 6;
      locks = !g_always_checked || one_in(2);
    }
    if (f % 60 == 0 || one_in(8)) {  // (tt_ab_frames: the halves change every few frames)
      constexpr int kOff[] = {674, 100101, 100102, 100103};
      banjo::renut_gpu::g_ab_off_plain = one_in(2) ? kOff[rng() % 4] : 0;
    }
    auto write = [&] {
      const bool again = same && one_in(same);
      if (whole == 0)
        w.Write(0, w.Bytes(), again);
      else
        for (u32 i = 0; i < 1 + rng() % 3; ++i)
          w.Write(rng() % w.Bytes(), 1 + rng() % (whole == 1 ? 300 : 20000), again, one_in(2));
      if (locks)
        w.Unlock();
    };
    if (f % every == 0 && !one_in(5))
      write();
    const bool checked = !one_in(6);
    if (checked)
      w.Check();
    // (written after the check: before the kick, or while it reads)
    if (late && one_in(late))
      write();
    if (one_in(3))
      w.OthersProof(rng() % w.Bytes(), 1 + rng() % 40000);
    w.Kick([&] { if (late && one_in(late)) write(); }, checked);
    if (one_in(4))
      w.Kick([] {}, false);
  }
  Expect(g_unlock_rows_hold, "every writer marked its cards, and one was said not to");
  Expect(!g_page_hashes_checked[1], "the pages' answer was not the memory's");
  g_page_answers += g_page_hashes[0], g_page_bytes += g_page_hashes[1], g_page_of += g_page_hashes[2];
  g_page_verified = g_page_hashes_checked[0];
  g_key_pages = g_key_heads = true, g_key_pages_verify = false;
  Expect(w.unnamed == 0, "an upload without a hash left the content's name as it was");
  Expect(w.unwaited == 0, "an upload before a stream read was waited for");
  g_unwaited_dynamic[g_key_unhashed] += w.unwaited_dynamic;
  if (w.wrong) {
    printf("seed %u: %llu of %llu checks with other pixels\n", seed, (unsigned long long)w.wrong, (unsigned long long)w.checks);
    ++g_failed;
  }
  banjo::renut_gpu::g_ab_off_plain = 0;
}

// A stream read that a check waits for: it lands behind the look at the cards, and its marks are seen at the next check only. The check
// must read all its bytes then, whatever its pages' hashes say.
World *g_world = nullptr;
void Reads(u32 seed) {
  std::mt19937 rng(seed);
  static std::mt19937 at(seed);
  g_key_unhashed = seed % 2, g_key_rows = g_key_dynamic_rows = g_cards_on = g_always_checked = true;
  g_flush = 1;
  World w(1024, 240, 1024);
  w.Write(0, w.Bytes());
  g_world = &w;
  g_read_lands = [] { g_world->Write(at() % 200000, 700); };
  for (u32 f = 0; f < 600; ++f, ++g_frame) {
    g_read_every = f < 40 ? 0 : 1 + f / 100;
    if (rng() % 3 == 0)
      w.Write(rng() % w.Bytes(), 1 + rng() % 300, rng() % 2, true);
    w.Check();
    w.Kick([] {}, true);
  }
  g_read_every = 0;
  Expect(w.wrong == 0, "a stream read waited for was not seen");
}

// A glyph in every frame, and now and then bytes elsewhere from somebody who marks no card. Port 1735 misses those; its own check
// must find that, and from then on every picture must be right, that of a texture nobody unlocks any more too.
void Lost(u32 seed) {
  std::mt19937 rng(seed);
  g_key_unhashed = g_key_rows = g_key_dynamic_rows = g_cards_on = true;
  g_always_checked = false;
  g_flush = 1;
  World w(1024, 240, 1024);
  HostTexture other;  // another one over the same memory, unlocked long ago
  other.guest_va = 0xB0000000;
  other.width = other.alloc_width = 1024, other.height = other.alloc_height = 240;
  other.sample_pages[0] = w.t.sample_pages[0], other.sample_sizes[0] = w.t.sample_sizes[0];
  other.texture = std::make_unique<plume::RenderTexture>();
  other.texture->pitch = 1024, other.texture->rows.assign(1024 * 240, 0);
  g_textures.push_back({other.guest_va, &other});
  w.Write(0, w.Bytes());
  const u32 first = 50 + rng() % 40;
  u32 ended = 0;
  for (u32 f = 0; f < 200; ++f, ++g_frame) {
    if (ended && f == ended + 1) {  // (nothing is written with a mark since: the cards alone would let it stand)
      RefreshLinearLocked(other, TextureFetch{});
      Expect(g_machine.list.copies.size() == 1 && g_machine.list.copies.back().from.height == 240,
             "a texture that went up by rows before is not sent whole");
    }
    w.Write(rng() % 100000, 900);
    if (f >= first && f % 3 == 0)
      w.WriteUnmarked(150000 + rng() % 90000, 1 + rng() % 5000);
    w.Unlock();
    if (f < 2)
      RefreshLinearLocked(other, TextureFetch{}), other.lock_driven = true, other.unlock_frame = 0, other.verified_frame = g_frame + 100000;
    if (!ended)
      other.hash_interval = u32(g_flush) + 1;  // as after an upload of its own in this interval
    w.Check();
    const uint64_t wrong = w.wrong;
    w.Kick([] {}, true);
    if (f < first)
      Expect(g_unlock_rows_hold && !w.wrong, "a fault before anybody made one");
    if (!g_unlock_rows_hold && !ended)
      ended = f;
    if (ended)
      Expect(w.wrong == wrong, "a wrong picture after the way by rows was ended");
  }
  Expect(ended && ended <= first + 3 + kRowsCheckEvery, "a writer without marks was not found in time");
}

// Written with its mark right after the look at the pages, and the card taken by somebody else in the same interval: no fault.
void LateButMarked() {
  g_key_unhashed = g_key_rows = g_key_dynamic_rows = g_cards_on = g_always_checked = true;
  g_flush = 1;
  World w(1024, 240, 1024);
  w.Write(0, w.Bytes());
  u32 late = 0;
  const auto looked = [] {
    uint64_t sum = 0;
    for (const UnlockRowsCheck &c : g_unlock_rows_checks)
      sum += c.interval;
    return sum;
  };
  for (u32 f = 0; f < 4 * kRowsCheckEvery; ++f, ++g_frame) {
    w.Write(f * 40, 30);
    w.Unlock();
    const uint64_t looks = looked();
    w.Check();
    if (looked() != looks) {
      ++late;
      w.Write(200000 + f, 100);
      w.OthersProof(196608, 8192);
    }
    w.Kick([] {}, true);
  }
  Expect(late >= 3, "the pages were not looked at");
  Expect(g_unlock_rows_hold && !w.wrong, "a late write with its mark was called one without");
}

// tabletennis-nx: other bytes with their mark right after a check that the pages' hashes answered, the card taken by somebody else in the
// same interval, and nothing written there since: the next check must hash that page all the same.
void LateBehindPages(bool unhashed) {
  g_key_rows = g_key_dynamic_rows = g_cards_on = g_always_checked = g_key_pages = g_key_heads = true;
  g_key_unhashed = unhashed;
  g_flush = 1;
  World w(1024, 240, 1024);
  w.Write(0, w.Bytes());
  u32 late = 0;
  for (u32 f = 0; f < 400; ++f, ++g_frame) {
    const u32 at = f * 4096 * 7 % (w.Bytes() - 8192);
    if (f % 4 == 2)
      w.Write(at, 3000, true);
    const uint64_t answers = g_page_hashes[0];
    w.Check();
    if (f % 4 == 2 && g_page_hashes[0] != answers) {
      ++late;
      w.Write(at, 100);
      w.OthersProof(at, 100);
    }
    w.Kick([] {}, true);
  }
  Expect(late >= 50, "the pages' hashes were not asked");
  Expect(!w.wrong, "a write behind the pages' answer was not seen at the next check");
}

struct Cost {
  double hashed, read;  // textures' worth a frame
};
// 600 frames of one kind of life, the old way or the new.
template <class F>
Cost Live(bool on, F frame) {
  g_key_unhashed = g_key_rows = g_key_dynamic_rows = g_cards_on = true;
  g_always_checked = true;
  g_flush = 1;
  g_frame = 100;
  banjo::renut_gpu::g_ab_off_plain = on ? 0 : 674;
  World w(1024, 240, 1024);
  for (u32 f = 0; f < 60; ++f, ++g_frame) {
    frame(w, f);
    w.Check();
    w.Kick([] {}, true);
  }
  g_hashed = g_read = 0;
  for (u32 f = 60; f < 660; ++f, ++g_frame) {
    frame(w, f);
    w.Check();
    w.Kick([] {}, true);
  }
  Expect(w.wrong == 0, "the picture of a life");
  banjo::renut_gpu::g_ab_off_plain = 0;
  return {double(g_hashed) / w.Bytes() / 600, double(g_read) / w.Bytes() / 600};
}
template <class F>
void Compare(const char *name, F frame, double hashed_most, double read_most) {
  const Cost was = Live(false, frame), now = Live(true, frame);
  printf("%-46s hashed %.3f -> %.3f, read for uploads %.3f -> %.3f (textures a frame)\n", name, was.hashed, now.hashed, was.read, now.read);
  Expect(now.hashed <= hashed_most, name);
  Expect(now.read <= was.read * read_most + 1e-9, name);
}

int main() {
  for (u32 seed = 1; seed <= 120; ++seed)
    Random(seed);
  for (u32 seed = 1; seed <= 12; ++seed)
    Lost(seed);
  for (u32 seed = 1; seed <= 12; ++seed)
    Reads(seed);
  LateButMarked();
  LateBehindPages(false), LateBehindPages(true);
  Compare("a movie at half the rate, no lock", [](World &w, u32 f) { if (f % 2 == 0) w.Write(0, w.Bytes()); }, 0.07, 1.0);
  Compare("a movie at half the rate, unlocked", [](World &w, u32 f) { if (f % 2 == 0) { w.Write(0, w.Bytes()); w.Unlock(); } }, 0.02, 1.0);
  Compare("a movie at a third of the rate, no lock", [](World &w, u32 f) { if (f % 3 == 0) w.Write(0, w.Bytes()); }, 0.05, 1.0);
  Compare("a glyph every 5 frames, unlocked", [](World &w, u32 f) { if (f % 5 == 0) { w.Write(f * 977 % 200000, 900); w.Unlock(); } }, 0.02, 0.2);
  Compare("a glyph in every frame, unlocked", [](World &w, u32 f) { w.Write(f * 977 % 200000, 900); w.Unlock(); }, 0.04, 0.1);
  Compare("glyphs in two frames of twenty, unlocked", [](World &w, u32 f) { if (f % 20 < 2) { w.Write(f * 977 % 200000, 900); w.Unlock(); } }, 0.01, 0.2);
  Compare("the same bytes in every frame, no lock", [](World &w, u32 f) { w.Write(0, w.Bytes(), f > 0); }, 1.01, 1.0);
  Compare("the same bytes every second frame, no lock", [](World &w, u32 f) { if (f % 2 == 0) w.Write(0, w.Bytes(), f > 0); }, 1.01, 1.0);
  Compare("a glyph every 50 frames, no lock", [](World &w, u32 f) { if (f % 50 == 0) w.Write(f * 977 % 200000, 900); }, 0.05, 1.01);
  Compare("nothing", [](World &w, u32 f) { if (!f) w.Write(0, w.Bytes()); }, 0.001, 1.0);
  // Another picture 40 times, then the same bytes for ever: it is noticed.
  Compare("a movie that stands still, its buffer rewritten", [](World &w, u32 f) { if (f % 2 == 0) w.Write(0, w.Bytes(), f > 80); }, 1.01, 1000.0);
  {
    const auto stands = [](World &w, u32 f) { if (f % 2 == 0) w.Write(0, w.Bytes(), f > 80); };
    Expect(Live(true, stands).read < 0.1, "a movie that stands still is uploaded for ever");
  }
  {  // tabletennis-nx: a page written near the texture, or in it with the same bytes, in every frame
    const auto near = [](World &w, u32 f) { if (!f) w.Write(0, w.Bytes()); g_card[kFirstPage - 1] = true; };
    const auto in = [](World &w, u32 f) { w.Write(f ? 98400 : 0, f ? 3000 : w.Bytes(), f > 0); };
    const auto cost = [&](bool pages, bool heads, auto life) { g_key_pages = pages, g_key_heads = heads; return Live(true, life).hashed * 60; };  // in pages
    const double was = cost(false, false, near), page = cost(true, false, near), head = cost(true, true, near), one = cost(true, true, in);
    g_key_pages = g_key_heads = true;
    printf("pages hashed a frame, the page in front written: %.2f, by pages %.2f, by their first bytes %.2f; a page of 60 written: %.2f\n", was, page, head, one);
    Expect(was > 59 && page <= 1.01 && head <= 0.07 && one <= 1.1, "the pages are not what is hashed");
    printf("checks answered by the written pages: %llu, %.1f %% of their bytes hashed; %llu verified\n", (unsigned long long)g_page_answers,
           100.0 * double(g_page_bytes) / double(g_page_of), (unsigned long long)g_page_verified);
    Expect(g_page_answers > 1000 && g_page_verified > 100, "the pages never answered");
    // In-run A/B 100101 in halves of 8 frames: the off half hashes everything, and no change of halves sends anything up again.
    const Cost halves = Live(true, [&](World &w, u32 f) { banjo::renut_gpu::g_ab_off_plain = f / 8 & 1 ? 100101 : 0; near(w, f); });
    printf("the same in halves of 8 frames: hashed %.3f, read for uploads %.3f (textures a frame)\n", halves.hashed, halves.read);
    Expect(halves.hashed > 0.45 && halves.hashed < 0.55 && halves.read == 0, "a change of halves is not only the cost's");
  }
  printf("rows of always changing textures sent without waiting for a stream read (as ever): %llu with the key off, %llu on\n",
         (unsigned long long)g_unwaited_dynamic[0], (unsigned long long)g_unwaited_dynamic[1]);
  printf(g_failed ? "%d FAILED\n" : "all passed\n", g_failed);
  return g_failed != 0;
}
