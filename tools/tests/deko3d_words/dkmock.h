// deko3d as a recorder: every command and its arguments (what they point at, too) go into one running hash, and, asked for, into a text.
#pragma once
#include <deko3d.h>
#include <cmath>
#include <cstdarg>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <map>
#include <string>
#include <vector>
namespace mock {
inline uint64_t hash = 14695981039346656037ull;
inline bool text = false;
inline uint64_t calls = 0;
inline std::map<std::string, uint64_t> counts;
// A capture (dkCmdBufBeginCaptureCmds): what the commands would have recorded, kept; its words are only a number for it, and a replay records it then.
inline std::string *tape = nullptr;
inline std::vector<std::string> tapes;
struct Caught { bool color = false, depth = false; DkColorState c; DkDepthStencilState d; };  // (the states among them, for the tests that ask)
inline std::vector<Caught> caught;
inline uint32_t *tapeWords = nullptr;
inline uint64_t replays = 0;
constexpr uint32_t kTape = 0xCA97E000u;
inline void bytes(const void *p, size_t n) { if (tape) { tape->append(static_cast<const char *>(p), n); return; } const uint8_t *b = static_cast<const uint8_t *>(p); for (size_t i = 0; i < n; i++) hash = (hash ^ b[i]) * 1099511628211ull; if (text) { for (size_t i = 0; i < n; i += 4) { uint32_t w = 0; memcpy(&w, b + i, n - i < 4 ? n - i : 4); printf(" %x", w); } } }
template <class T> void word(T v) { uint64_t x = 0; memcpy(&x, &v, sizeof(v)); bytes(&x, 8); }
void settle(bool viewports);  // port 1661 (below)
inline void name(const char *s) { if (tape) { tape->append(s); return; } settle(true); ++calls; if (text) printf("\n%s", s); bytes(s, 0); for (; *s; ++s) hash = (hash ^ uint8_t(*s)) * 1099511628211ull; }
template <class... A> void call(const char *s, A... a) { name(s); (word(a), ...); }
inline uint32_t imageId(const DkImage *i) { uint32_t v = 0; if (i) memcpy(&v, i, 4); return v; }
inline void view(const DkImageView *v) {
    if (!v) { word(0xDEADu); return; }
    word(imageId(v->pImage)); word(uint32_t(v->type)); word(uint32_t(v->format)); for (int i = 0; i < 4; i++) word(uint32_t(v->swizzle[i]));
    word(uint32_t(v->dsSource)); word(v->layerOffset); word(v->layerCount); word(v->mipLevelOffset); word(v->mipLevelCount);
}
inline void rect(const DkImageRect *r) { if (!r) { word(0xBEEFu); return; } word(r->x); word(r->y); word(r->z); word(r->width); word(r->height); word(r->depth); }
struct Block { std::vector<uint8_t> mem; uint64_t gpu; uint32_t size; bool commands = false; };
inline uint64_t nextGpu = 0x1000000;
inline uint64_t nextCommands = 0x4000000000;  // (command memory's own addresses: how much of it a list takes moves no buffer)
inline std::vector<Block *> blocks;
inline Block *block(uint32_t size, bool commands = false) { Block *b = new Block; uint64_t &next = commands ? nextCommands : nextGpu; b->mem.assign(size, 0); b->gpu = next; b->size = size; b->commands = commands; next += (size + 0xFFFFull) & ~0xFFFFull; blocks.push_back(b); return b; }
// What the GPU will find there (a dispatch's push constants).
inline void content(uint64_t gpu, uint32_t n) { for (Block *b : blocks) if (gpu >= b->gpu && gpu + n <= b->gpu + b->size) return bytes(b->mem.data() + (gpu - b->gpu), n); }
inline Block *B(DkMemBlock m) { return reinterpret_cast<Block *>(m); }
// (deko3d's own places for the next word and the block's end: port 1661 reads both. 'seen': up to where the commands are written down.)
// Port 1662: what the vertex attributes' and buffers' registers hold, from the words (a bind may leave out what is there already): written down at
// every draw, not at the binds. A list starts with what no bind leaves.
struct Vertex { uint32_t attribs[32], buffers[16][3]; Vertex() { memset(static_cast<void *>(this), 0xD7, sizeof(*this)); } };
struct Cmd { uint8_t pad[112]; uint8_t *pos, *end; DkCmdBufAddMemFunc add; void *user; uint8_t *seen; Vertex vertex; };
inline std::vector<Cmd *> cmds;
inline Cmd *current = nullptr;  // the one whose command is written down
// Where the command memory's blocks end and what is cleaned of them: a number of its own, not the same when words are written in place.
inline uint64_t memory = 14695981039346656037ull;
template <class... A> void feeds(A... a) { ((memory = (memory ^ uint64_t(a)) * 1099511628211ull), ...); }
inline Cmd *C(DkCmdBuf c) { return reinterpret_cast<Cmd *>(c); }
// Some room is used by every command, so that the memory callback runs.
inline void room(DkCmdBuf c, uint32_t n = 24) { Cmd *k = C(c); settle(true); current = k; if (k->pos + n > k->end) k->add(k->user, c, n); k->pos += n; k->seen = k->pos; }
// Port 1661: the commands as plume may write them itself (plume_deko3d_words.h), found again in the words between two calls, and written down
// as the calls they stand for. A viewport is held back until the next command: its transform may be written again (flipped).
struct Held { uint32_t index, w[12]; };
inline std::vector<Held> viewports;
inline void range(uint32_t slot, uint64_t from, uint32_t size) { call("VtxBuf", slot, size ? from : 0x1000u, size); }
// Port 1668: a scissor is written down when it differs from what the register holds (a list may leave out what it has set already).
inline uint32_t scissorHeld[16][2];
inline void scissor(uint32_t i, uint32_t x, uint32_t y) { if (scissorHeld[i][0] == x && scissorHeld[i][1] == y) return; scissorHeld[i][0] = x; scissorHeld[i][1] = y; call("Scissor", i, x, y); }
inline void push(uint64_t a, uint32_t us, uint32_t o, uint32_t n, const void *d) { call("Push", a, (us + 255u) & ~255u, o, n); bytes(d, n); }
inline void handles(uint32_t stage, uint32_t f, uint32_t n, const void *h) { call("Tex", stage, f, n); bytes(h, n * 4); }
void draw(uint32_t p, uint32_t a, uint32_t b, uint32_t c, uint32_t d);
void drawIndexed(uint32_t p, uint32_t a, uint32_t b, uint32_t c, int32_t d, uint32_t e);
void replay(const uint32_t *w, uint32_t n);
inline uint64_t own = 0;
// Port 1665: a barrier that is not a Full one as the words it stands for, one by one (two in a row and one that is both are the same words).
inline void bar(uint32_t w) { call("Bar", w); }
inline void barrier(uint32_t mode, uint32_t flags) {
    static const uint32_t first[4] = {0, 0x800003DFu, 0x80000378u, 0x80000044u}, image[4] = {0x800004A2u, 0x800003DDu, 0x800003DDu, 0x800004A2u};
    if (mode) bar(first[mode]);
    if (flags & DkInvalidateFlags_Image) bar(image[mode]);
    if (flags & DkInvalidateFlags_Shader) bar(0x90110369u);
    if (flags & DkInvalidateFlags_Descriptors) { bar(0x8000050Au); bar(0x80000509u); }
    if (flags & DkInvalidateFlags_Zcull) bar(0x800004B2u);
    if (flags & DkInvalidateFlags_L2Cache) for (uint32_t w : {0x2001C00Bu, 0x80000000u, 0x2001C00Bu, 0x70000000u}) bar(w);
}
inline void uniform(uint32_t stage, uint32_t slot, uint64_t a, uint32_t size) { call("Ubo", stage, slot, size ? a : 0, (size + 255u) & ~255u); }
inline void storage(uint32_t stage, uint32_t slot, uint64_t a, uint32_t size) { call("Ssbo", stage, slot, a, size); }
[[noreturn]] inline void strange(const uint32_t *w) { fprintf(stderr, "words nobody knows: %08x %08x %08x %08x\n", w[0], w[1], w[2], w[3]); abort(); }
inline const uint32_t *decode(const uint32_t *w, const uint32_t *end) {
    const auto wide = [](const uint32_t *p) { return uint64_t(p[0]) << 32 | p[1]; };
    const uint32_t h = w[0], count = h >> 16 & 0x1FFF, method = h & 0x1FFF; ++own;
    if (h == kTape) { replay(w, 2); return w + 2; }
    if (h == 0x200408E0u) { if (w[5] != 0x8000068Bu || (w[6] & 0xE000FFFFu) != 0x600008E4u) strange(w + 4); const uint32_t n = w[6] >> 16 & 0x1FFF; push(wide(w + 2), w[1], w[4], n * 4, w + 7); return w + 7 + n; }
    if (h >> 29 == 4 && method == 0xE06 && w[1] == 0x8000068Bu) { const uint32_t n = w[2] >> 16 & 0x1FFF; if ((w[2] & 0xE000FFFFu) != 0x600008E4u) strange(w); handles((count - 4) / 104, (count - 4) % 104, n, w + 3); return w + 3 + n; }
    for (uint32_t x : {0x800003DFu, 0x800003DDu, 0x80000378u, 0x80000044u, 0x800004A2u, 0x90110369u, 0x8000050Au, 0x80000509u, 0x800004B2u}) if (h == x) { bar(h); return w + 1; }
    if (h == 0x2001C00Bu) { bar(h); bar(w[1]); return w + 2; }
    if (h >> 29 == 4 && method == 0x369) { replay(w, 1); return w + 1; }
    if (h == 0x200308E0u) { const uint32_t v = w[4] >> 16 & 0x1FFF, m = w[4] & 0x1FFF; if (w[4] >> 29 != 4 || m < 0x904 || m > 0x924 || m % 8 != 4 || !(v & 1)) strange(w); uniform((m - 0x904) / 8, (v >> 4) - 2, wide(w + 2), w[1]); return w + 5; }
    if (h >> 29 == 4 && method >= 0x904 && method <= 0x924 && method % 8 == 4 && !(count & 1)) { uniform((method - 0x904) / 8, (count >> 4) - 2, 0, 0); return w + 1; }
    if (h >> 29 == 4 && method == 0xE06 && w[1] == 0x600408E4u) { uint64_t a; memcpy(&a, w + 2, 8); storage((count - 44) / 104, (count - 44) % 104 / 4, a, w[4]); return w + 6; }
    if (h == 0x2003055Du || h == 0x20030557u) { if (w[4] != h + 0x2000 || w[1] != w[5] || w[2] != w[6] || w[3] != w[7]) strange(w); call(h == 0x2003055Du ? "ImgSet" : "SmpSet", wide(w + 1), w[3] + 1); return w + 8; }
    const bool based = h == 0x80000E06u; const uint32_t *d = w + based;
    if (d[0] == 0xA0060E02u) { if (based != ((d[5] | d[6]) != 0)) strange(w); drawIndexed(d[1], d[2], d[3], d[4], int32_t(d[5]), d[6]); return d + 7; }
    if (d[0] == 0xA0050E00u) { if (based != (d[5] != 0)) strange(w); draw(d[1], d[2], d[3], d[4], d[5]); return d + 6; }
    if (h >> 29 == 1 && count == 2 && method >= 0x701 && method <= 0x73D && method % 4 == 1) {
        const uint32_t slot = (method - 0x701) / 4; if (w[3] != (0x20020000u | (0x7C0u + 2 * slot))) strange(w);
        const uint64_t from = wide(w + 1), last = wide(w + 4); range(slot, from, last == 0xFFF ? 0u : uint32_t(last - from + 1)); return w + 6;
    }
    if (h == 0x200205F2u) { if ((w[3] & 0xE000FFFFu) != 0x800005F6u) strange(w); call("Idx", w[3] >> 16 & 0x1FFF, wide(w + 1)); return w + 4; }
    if (h >> 29 == 1 && count == 2 && method >= 0x381 && method <= 0x3BD && method % 4 == 1) { scissor((method - 0x381) / 4, w[1], w[2]); return w + 3; }
    if (h >> 29 == 1 && count == 6 && method >= 0x280 && method < 0x300) { viewports.push_back({(method - 0x280) / 8, {}}); memcpy(viewports.back().w, w, 48); return w + 12; }
    if (h == 0x200406C0u) { if (w[3] || w[4] != 0x0000F002u || w[5] != 0x800003E0u) strange(w); call("Report", uint32_t(DkCounter_Timestamp), wide(w + 1)); return w + 6; }
    if (h >> 29 == 1 && method == 0x458) { if (!count || count > 32) strange(w); memcpy(current->vertex.attribs, w + 1, count * 4); return w + 1 + count; }
    if (h >> 29 == 4 && method >= 0x700 && method < 0x740 && method % 4 == 0) { current->vertex.buffers[(method - 0x700) / 4][0] = count; return w + 1; }
    if (h >> 29 == 4 && method >= 0x620 && method < 0x630) { current->vertex.buffers[method - 0x620][1] = count; return w + 1; }
    if (h >> 29 == 1 && count == 1 && method >= 0x700 && method < 0x740 && method % 4 == 3) { current->vertex.buffers[(method - 0x703) / 4][2] = w[1]; return w + 2; }
    if (h >> 29 == 4 && method >= 0x810 && method <= 0x850 && method % 16 == 0 && count == method - 0x800) { call("NoShader", count / 16 - 1); return w + 1; }
    if (h == 0x8000047Cu) { call("NoLayer"); return w + 1; }
    if (h >> 29 == 1 && count == 1) { replay(w, 2); return w + 2; }
    (void)end; strange(w);
}
inline void settle(bool flush) {
    static bool within = false;
    if (within || tape) return;
    within = true;
    const auto held = [] { std::vector<Held> v; v.swap(viewports); for (const Held &h : v) { call("Viewport", h.index); bytes(h.w, 48); } };
    for (Cmd *c : cmds) while (c->seen < c->pos) {
        const uint8_t *const from = c->seen;
        const bool again = !viewports.empty() && reinterpret_cast<const uint32_t *>(from)[0] == (0x20010281u + 8 * viewports.back().index);
        if (!again) held();
        current = c;
        c->seen = reinterpret_cast<uint8_t *>(const_cast<uint32_t *>(decode(reinterpret_cast<const uint32_t *>(from), reinterpret_cast<const uint32_t *>(c->pos))));
        if (c->seen > c->pos) { fprintf(stderr, "words end within a command\n"); abort(); }
    }
    if (flush) held();
    within = false;
}
}
#define REC(fn, ...) (mock::room(obj), mock::call(#fn, ##__VA_ARGS__))
extern "C" {
void *dkMemBlockGetCpuAddr(DkMemBlock o) { return mock::B(o)->mem.data(); }
DkGpuAddr dkMemBlockGetGpuAddr(DkMemBlock o) { return mock::B(o)->gpu; }
uint32_t dkMemBlockGetSize(DkMemBlock o) { return mock::B(o)->size; }
DkResult dkFenceWait(DkFence *, int64_t) { mock::call("dkFenceWait"); return DkResult_Success; }
DkCmdBuf dkCmdBufCreate(DkCmdBufMaker const *m) { auto *c = new mock::Cmd{}; c->add = m->cbAddMem; c->user = m->userData; mock::cmds.push_back(c); return reinterpret_cast<DkCmdBuf>(c); }
void dkCmdBufDestroy(DkCmdBuf o) { std::erase(mock::cmds, mock::C(o)); delete mock::C(o); }
void dkCmdBufAddMemory(DkCmdBuf o, DkMemBlock m, uint32_t at, uint32_t size) { mock::settle(false); mock::feeds(1, at, size, mock::B(m)->gpu); mock::B(m)->commands = true; auto *c = mock::C(o); c->pos = c->seen = mock::B(m)->mem.data() + at; c->end = c->pos + (size < 4096 ? size : 4096); }
DkCmdList dkCmdBufFinishList(DkCmdBuf) { mock::call("finish"); return 1; }
void dkCmdBufClear(DkCmdBuf o) { mock::call("clear"); mock::C(o)->vertex = mock::Vertex(); memset(mock::scissorHeld, 0xD7, sizeof(mock::scissorHeld)); }
void dkCmdBufBeginCaptureCmds(DkCmdBuf o, uint32_t *w, uint32_t n) {
    static uint8_t room[1 << 16];
    mock::settle(true);
    if (mock::tape || n < 105) abort();  // (deko3d asks for room for 104 words and wants one more)
    auto *c = mock::C(o); c->pos = c->seen = room; c->end = room + sizeof(room);
    mock::tapes.emplace_back(); mock::caught.emplace_back(); mock::tape = &mock::tapes.back(); mock::tapeWords = w;
}
uint32_t dkCmdBufEndCaptureCmds(DkCmdBuf o) {
    auto *c = mock::C(o); c->pos = c->end = c->seen = nullptr;
    mock::tapeWords[0] = mock::kTape; mock::tapeWords[1] = uint32_t(mock::tapes.size() - 1); mock::tape = nullptr; return 2;
}
extern DkColorState g_lastColor; extern DkDepthStencilState g_lastDepth;
} void mock::replay(const uint32_t *w, uint32_t n) {
    if (n == 2 && w[0] == mock::kTape) { const std::string &t = mock::tapes[w[1]]; ++mock::replays; mock::settle(true); ++mock::calls; mock::bytes(t.data(), t.size()); const mock::Caught &c = mock::caught[w[1]]; if (c.color) g_lastColor = c.c; if (c.depth) g_lastDepth = c.d; return; }
    if (n == 2 && !mock::viewports.empty() && w[0] == 0x20010281u + 8 * mock::viewports.back().index) { mock::viewports.back().w[2] = w[1]; return; }
    if (n == 2 && !mock::viewports.empty()) for (auto &h : mock::viewports) if (w[0] == 0x20010281u + 8 * h.index) { h.w[2] = w[1]; return; }
    mock::call("Replay", n); mock::bytes(w, n * 4); }
extern "C" {
void dkCmdBufReplayCmds(DkCmdBuf obj, const uint32_t *w, uint32_t n) {
    mock::settle(false); auto *k = mock::C(obj); if (k->pos + 24 > k->end) k->add(k->user, obj, 24); k->pos += 24; k->seen = k->pos;
    mock::replay(w, n); }
void dkCmdBufWaitFence(DkCmdBuf obj, DkFence *) { REC(WaitFence); }
void dkCmdBufSignalFence(DkCmdBuf obj, DkFence *, bool f) { REC(SignalFence, f); }
void dkCmdBufBarrier(DkCmdBuf obj, DkBarrier m, uint32_t f) { if (m == DkBarrier_Full) { REC(Barrier, uint32_t(m), f); return; } mock::room(obj); mock::barrier(m, f); }
DkStage dkShaderGetStage(DkShader const *s) { const uint32_t id = *reinterpret_cast<const uint32_t *>(s); return id < 8 ? DkStage_Vertex : id < 12 ? DkStage_Geometry : DkStage_Fragment; }  // (as the driver makes them)
void dkCmdBufBindShaders(DkCmdBuf obj, uint32_t mask, DkShader const *const s[], uint32_t n) {
    mock::room(obj);
    if (mask & DkStageFlag_Compute) { mock::call("BindShaders", mask, n); for (uint32_t i = 0; i < n; i++) mock::word(*reinterpret_cast<const uint32_t *>(s[i])); return; }
    // (stage by stage, as it writes them; then the stages without one)
    for (uint32_t i = 0; i < n; i++) { const uint32_t st = dkShaderGetStage(s[i]); if (!(mask >> st & 1)) continue; mock::call("Shader", st, *reinterpret_cast<const uint32_t *>(s[i])); mask &= ~(1u << st); }
    for (uint32_t st = 1; st < 5; st++) if (mask >> st & 1) mock::call("NoShader", st);
    if (mask & 8) mock::call("NoLayer");
}
} static void ext(DkBufExtents const *b, uint32_t n) { for (uint32_t i = 0; i < n; i++) { mock::word(b[i].addr); mock::word(b[i].size); } }
extern "C" {
void dkCmdBufBindUniformBuffers(DkCmdBuf obj, DkStage st, uint32_t f, DkBufExtents const b[], uint32_t n) { mock::room(obj); for (uint32_t i = 0; i < n; i++) mock::uniform(st, f + i, b[i].addr, b[i].size); if (st == DkStage_Compute && f == 5) mock::content(b->addr, b->size); }
void dkCmdBufBindStorageBuffers(DkCmdBuf obj, DkStage st, uint32_t f, DkBufExtents const b[], uint32_t n) { mock::room(obj); for (uint32_t i = 0; i < n; i++) mock::storage(st, f + i, b[i].addr, b[i].size); }
void dkCmdBufBindTextures(DkCmdBuf obj, DkStage st, uint32_t f, DkResHandle const h[], uint32_t n) { mock::room(obj); mock::handles(uint32_t(st), f, n, h); }
void dkCmdBufBindImages(DkCmdBuf obj, DkStage st, uint32_t f, DkResHandle const h[], uint32_t n) { REC(Img, uint32_t(st), f, n); mock::bytes(h, n * 4); }
void dkCmdBufBindImageDescriptorSet(DkCmdBuf obj, DkGpuAddr a, uint32_t n) { REC(ImgSet, a, n); }
void dkCmdBufBindSamplerDescriptorSet(DkCmdBuf obj, DkGpuAddr a, uint32_t n) { REC(SmpSet, a, n); }
void dkCmdBufBindRenderTargets(DkCmdBuf obj, DkImageView const *const c[], uint32_t n, DkImageView const *d) { REC(Targets, n); for (uint32_t i = 0; i < n; i++) mock::view(c[i]); mock::view(d); }
} template <class T> static void state(const char *s, DkCmdBuf obj, const T *p, uint32_t n) { mock::room(obj); mock::call(s, n); mock::bytes(p, sizeof(T) * n); }
extern "C" {
void dkCmdBufBindRasterizerState(DkCmdBuf obj, DkRasterizerState const *s) { state("Raster", obj, s, 1); }
void dkCmdBufBindMultisampleState(DkCmdBuf obj, DkMultisampleState const *s) { state("Msaa", obj, s, 1); }
DkColorState g_lastColor;  // (opaqueBlend below looks at it: port 1532)
void dkCmdBufBindColorState(DkCmdBuf obj, DkColorState const *s) { mock::settle(true); if (mock::tape) { mock::caught.back().color = true; mock::caught.back().c = *s; } else g_lastColor = *s; state("Color", obj, s, 1); }
void dkCmdBufBindColorWriteState(DkCmdBuf obj, DkColorWriteState const *s) { state("ColorWrite", obj, s, 1); }
void dkCmdBufBindBlendStates(DkCmdBuf obj, uint32_t f, DkBlendState const s[], uint32_t n) { state("Blend", obj, s, n); mock::word(f); }
DkDepthStencilState g_lastDepth;  // (what a draw is recorded with: port 1538's testedBehind)
std::vector<DkDepthStencilState> *g_drawnDepths = nullptr;
std::vector<DkGpuAddr> *g_drawnFrom = nullptr;  // port 2060: a draw's numbers' address; 0: its own
} static void vertexState() { mock::bytes(&mock::current->vertex, sizeof(mock::Vertex)); }
void mock::draw(uint32_t p, uint32_t a, uint32_t b, uint32_t c, uint32_t d) { if (g_drawnDepths) g_drawnDepths->push_back(g_lastDepth); if (g_drawnFrom) g_drawnFrom->push_back(0); mock::call("Draw", p, a, b, c, d); vertexState(); }
void mock::drawIndexed(uint32_t p, uint32_t a, uint32_t b, uint32_t c, int32_t d, uint32_t e) { if (g_drawnDepths) g_drawnDepths->push_back(g_lastDepth); if (g_drawnFrom) g_drawnFrom->push_back(0); mock::call("DrawIndexed", p, a, b, c, d, e); vertexState(); }
extern "C" {
void dkCmdBufBindDepthStencilState(DkCmdBuf obj, DkDepthStencilState const *s) { mock::settle(true); if (mock::tape) { mock::caught.back().depth = true; mock::caught.back().d = *s; } else g_lastDepth = *s; state("Depth", obj, s, 1); }
void dkCmdBufBindVtxAttribState(DkCmdBuf obj, DkVtxAttribState const a[], uint32_t n) { mock::room(obj); auto &v = mock::current->vertex.attribs; for (uint32_t i = 0; i < 32; i++) { v[i] = 0x3A400040u; if (i < n) memcpy(&v[i], &a[i], 4); } }
void dkCmdBufBindVtxBufferState(DkCmdBuf obj, DkVtxBufferState const b[], uint32_t n) { mock::room(obj); auto &v = mock::current->vertex.buffers; for (uint32_t i = 0; i < 16; i++) { if (i >= n) { v[i][0] = 0; continue; } v[i][0] = 0x1000u | (b[i].stride & 0xFFFu); v[i][1] = b[i].divisor != 0; if (b[i].divisor) v[i][2] = b[i].divisor; } }
void dkCmdBufBindVtxBuffers(DkCmdBuf obj, uint32_t f, DkBufExtents const b[], uint32_t n) { mock::room(obj); for (uint32_t i = 0; i < n; i++) mock::range(f + i, b[i].addr, b[i].size); }
void dkCmdBufBindIdxBuffer(DkCmdBuf obj, DkIdxFormat f, DkGpuAddr a) { REC(Idx, uint32_t(f), a); }
void dkCmdBufSetViewports(DkCmdBuf obj, uint32_t f, DkViewport const v[], uint32_t n) {
    mock::room(obj);
    for (uint32_t i = 0; i < n; i++) {
        const DkViewport &p = v[i]; const uint32_t x = uint32_t(p.x > 0 ? p.x : 0), y = uint32_t(p.y > 0 ? p.y : 0);
        const auto whole = [](float e) { return e > 0 ? uint32_t(e) : 0u; };
        const float t[6] = {p.width / 2, -(p.height / 2), p.far - p.near, p.x + p.width / 2, p.y + p.height / 2, p.near}, d[2] = {p.far - p.near >= 0 ? p.near : p.far, p.far - p.near >= 0 ? p.far : p.near};
        mock::Held h{f + i, {}}; h.w[0] = 0x20060280u + 8 * (f + i); memcpy(h.w + 1, t, 24); h.w[7] = 0x20040300u + 4 * (f + i);
        h.w[8] = x | whole(std::ceil(p.x + p.width) - float(x)) << 16; h.w[9] = y | whole(std::ceil(p.y + p.height) - float(y)) << 16; memcpy(h.w + 10, d, 8);
        mock::viewports.push_back(h);
    } }
void dkCmdBufSetScissors(DkCmdBuf obj, uint32_t f, DkScissor const v[], uint32_t n) { mock::room(obj); for (uint32_t i = 0; i < n; i++) mock::scissor(f + i, v[i].x | (v[i].x + v[i].width) << 16, v[i].y | (v[i].y + v[i].height) << 16); }
void dkCmdBufSetDepthBias(DkCmdBuf obj, float a, float b, float c) { REC(DepthBias, a, b, c); }
void dkCmdBufSetSampleMask(DkCmdBuf obj, uint32_t m) { REC(SampleMask, m); }
void dkCmdBufSetBlendConst(DkCmdBuf obj, float a, float b, float c, float d) { REC(BlendConst, a, b, c, d); }
void dkCmdBufSetStencil(DkCmdBuf obj, DkFace f, uint8_t a, uint8_t b, uint8_t c) { REC(Stencil, uint32_t(f), a, b, c); }
void dkCmdBufSetPrimitiveRestart(DkCmdBuf obj, bool e, uint32_t i) { REC(Restart, e, i); }
void dkCmdBufSetTileSize(DkCmdBuf obj, uint32_t w, uint32_t h) { REC(TileSize, w, h); }
void dkCmdBufTiledCacheOp(DkCmdBuf obj, DkTiledCacheOp op) { REC(TileOp, uint32_t(op)); }
void dkCmdBufClearColor(DkCmdBuf obj, uint32_t t, uint32_t m, const void *d) { REC(ClearColor, t, m); mock::bytes(d, 16); }
void dkCmdBufClearDepthStencil(DkCmdBuf obj, bool d, float v, uint8_t m, uint8_t s) { REC(ClearDepth, d, v, m, s); }
void dkCmdBufResolveDepthValues(DkCmdBuf obj) { REC(ResolveDepth); }
void dkCmdBufDraw(DkCmdBuf obj, DkPrimitive p, uint32_t a, uint32_t b, uint32_t c, uint32_t d) { mock::room(obj); mock::draw(uint32_t(p), a, b, c, d); }
void dkCmdBufDrawIndirect(DkCmdBuf obj, DkPrimitive p, DkGpuAddr a) { REC(DrawIndirect, uint32_t(p), a); if (g_drawnFrom) g_drawnFrom->push_back(a); vertexState(); }
void dkCmdBufDrawIndexed(DkCmdBuf obj, DkPrimitive p, uint32_t a, uint32_t b, uint32_t c, int32_t d, uint32_t e) { mock::room(obj); mock::drawIndexed(uint32_t(p), a, b, c, d, e); }
void dkCmdBufDispatchCompute(DkCmdBuf obj, uint32_t x, uint32_t y, uint32_t z) { REC(Dispatch, x, y, z); }
void dkCmdBufPushConstants(DkCmdBuf obj, DkGpuAddr a, uint32_t us, uint32_t o, uint32_t n, const void *d) { mock::room(obj); mock::push(a, us, o, n, d); }
void dkCmdBufCopyBuffer(DkCmdBuf obj, DkGpuAddr s, DkGpuAddr d, uint32_t n) { REC(CopyBuffer, s, d, n); }
void dkCmdBufCopyImage(DkCmdBuf obj, DkImageView const *s, DkImageRect const *sr, DkImageView const *d, DkImageRect const *dr, uint32_t f) { REC(CopyImage, f); mock::view(s); mock::rect(sr); mock::view(d); mock::rect(dr); }
void dkCmdBufBlitImage(DkCmdBuf obj, DkImageView const *s, DkImageRect const *sr, DkImageView const *d, DkImageRect const *dr, uint32_t f, uint32_t k) { REC(Blit, f, k); mock::view(s); mock::rect(sr); mock::view(d); mock::rect(dr); }
void dkCmdBufResolveImage(DkCmdBuf obj, DkImageView const *s, DkImageView const *d) { REC(Resolve); mock::view(s); mock::view(d); }
} static void cbuf(DkCopyBuf const *b) { mock::word(b->addr); mock::word(b->rowLength); mock::word(b->imageHeight); }
extern "C" {
void dkCmdBufCopyBufferToImage(DkCmdBuf obj, DkCopyBuf const *s, DkImageView const *d, DkImageRect const *r, uint32_t f) { REC(Upload, f); cbuf(s); mock::view(d); mock::rect(r); }
void dkCmdBufCopyImageToBuffer(DkCmdBuf obj, DkImageView const *s, DkImageRect const *r, DkCopyBuf const *d, uint32_t f) { REC(Readback, f); mock::view(s); mock::rect(r); cbuf(d); }
void dkCmdBufReportCounter(DkCmdBuf obj, DkCounter t, DkGpuAddr a) { REC(Report, uint32_t(t), a); }
bool dkQueueIsInErrorState(DkQueue) { return false; }
void dkQueueWaitFence(DkQueue, DkFence *) { mock::call("QueueWaitFence"); }
void dkQueueSignalFence(DkQueue, DkFence *, bool f) { mock::call("QueueSignalFence", f); }
void dkQueueSubmitCommands(DkQueue, DkCmdList l) { mock::call("Submit", l); }
void dkQueueFlush(DkQueue) { mock::call("Flush"); }
void dkQueueWaitIdle(DkQueue) { mock::call("WaitIdle"); }
int dkQueueAcquireImage(DkQueue, DkSwapchain) { return 0; }
void dkQueuePresentImage(DkQueue, DkSwapchain, int i) { mock::call("Present", i); }
void dkImageLayoutInitialize(DkImageLayout *, DkImageLayoutMaker const *) {}
uint64_t dkImageLayoutGetSize(DkImageLayout const *) { return 4096; }
uint32_t dkImageLayoutGetAlignment(DkImageLayout const *) { return 512; }
void dkImageInitialize(DkImage *, DkImageLayout const *, DkMemBlock, uint32_t) {}
DkSwapchain dkSwapchainCreate(DkSwapchainMaker const *) { return nullptr; }
void dkSwapchainDestroy(DkSwapchain) {}
void dkSwapchainAcquireImage(DkSwapchain, int *s, DkFence *) { *s = -1; }
void dkSwapchainSetSwapInterval(DkSwapchain, uint32_t) {}
}
