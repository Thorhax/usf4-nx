#include <functional>
#include <malloc.h>
#include <new>
// The differential test of plume's deko3d command list (Port 1450): the file is compiled whole against a recorder in deko3d's place
// (dkmock.h), driven with random calls, and every command with all it points at, every texture's marks and the counters go into a hash.
#include "dkmock.h"
#include PLUME_COMMANDS
#include <random>
namespace plume {
static uint32_t g_noMemory = 0;  // port 2026: a block that could not be made was logged
void deko3dLog(const char *fmt, ...) { if (strstr(fmt, "no memory for another block")) { g_noMemory++; return; } mock::call("log"); }
DkImageFormat toDkFormat(RenderFormat f) { return DkImageFormat(uint32_t(f) + 1); }
#if !defined(PLUME_TEST_NEW_GLOBALS)
Deko3DStats g_deko3dStats; Deko3DOptions g_deko3dOptions; bool g_deko3dCounts = true;
void (*g_deko3dBeforeDestroyHook)(int) = nullptr;
#endif
std::atomic<int> g_deko3dProvisionalPipelines{0};
Deko3DGraphicsPipeline::Deko3DGraphicsPipeline() {}
Deko3DGraphicsPipeline::~Deko3DGraphicsPipeline() {}
Deko3DTexture::~Deko3DTexture() {}
std::unique_ptr<RenderTextureView> Deko3DTexture::createTextureView(const RenderTextureViewDesc &) const { return nullptr; }
void Deko3DTexture::setName(const std::string &) {}
DkImageView Deko3DTexture::defaultView() const { DkImageView v; dkImageViewDefaults(&v, &image); v.type = type; v.format = format; return v; }
Deko3DBuffer::Deko3DBuffer(Deko3DDevice *d, const RenderBufferDesc &desc) : device(d), desc(desc) {}
Deko3DBuffer::~Deko3DBuffer() {}
void *Deko3DBuffer::map(uint32_t, const RenderRange *) { return nullptr; }
void Deko3DBuffer::unmap(uint32_t, const RenderRange *) {}
std::unique_ptr<RenderBufferFormattedView> Deko3DBuffer::createBufferFormattedView(RenderFormat) { return nullptr; }
void Deko3DBuffer::setName(const std::string &) {}
uint64_t Deko3DBuffer::getDeviceAddress() const { return gpu; }
Deko3DDescriptorSet::Deko3DDescriptorSet(Deko3DDevice *d, const RenderDescriptorSetDesc &) { device = d; }
Deko3DDescriptorSet::~Deko3DDescriptorSet() {}
void Deko3DDescriptorSet::setBuffer(uint32_t, const RenderBuffer *, uint64_t, const RenderBufferStructuredView *, const RenderBufferFormattedView *) {}
void Deko3DDescriptorSet::setTexture(uint32_t, const RenderTexture *, RenderTextureLayout, const RenderTextureView *) {}
void Deko3DDescriptorSet::setSampler(uint32_t, const RenderSampler *) {}
void Deko3DDescriptorSet::setAccelerationStructure(uint32_t, const RenderAccelerationStructure *) {}
Deko3DQueryPool::Deko3DQueryPool(Deko3DDevice *d, uint32_t n) : device(d), results(n) {}
Deko3DQueryPool::~Deko3DQueryPool() {}
void Deko3DQueryPool::queryResults() {}
bool Deko3DQueryPool::queryResults(uint32_t) { return true; }
template <class P> static void giveReports(P &p) {  // port 1456: the pool keeps its block's addresses
    if constexpr (requires { p.gpu; }) { p.gpu = dkMemBlockGetGpuAddr(p.block); p.reports = static_cast<const volatile uint64_t *>(dkMemBlockGetCpuAddr(p.block)); }
}
static std::vector<std::pair<DkGpuAddr, mock::Block *>> g_blocks;
// Port 2026: a console short of memory (PLUME_TEST_SHORT): every third block of a list's own cannot be made, of the smaller ones every other;
// never two of a kind in a row that take the spare one. The words are to be those of a console with enough: a spare block of the draws' data
// gets the address the refused one would have had.
static bool g_short = false;
static uint32_t g_refused[4] = {};  // (whole, small, cached, transient)
static mock::Block *g_spare[2] = {};
static bool refused(uint32_t size, const char *what) {
    static uint32_t n = 1;
    static bool whole = false, taken[2] = {};
    n = n * 1664525 + 1013904223;
    const uint32_t dice = n >> 16;
    const bool transient = !strcmp(what, "transient data"), cached = strstr(what, "(cached)");
    if (!g_short || strstr(what, "(spare)") || (!transient && strncmp(what, "command memory", 14)))
        return false;
    if (cached) return dice % 3 == 0 && ++g_refused[2];
    if (strstr(what, "(small)")) { taken[0] = whole && dice % 2; whole = false; return taken[0] && ++g_refused[1]; }
    if (taken[transient] || !g_spare[transient] || dice % 3) { taken[transient] = false; return false; }
    if (!transient) { whole = true; return ++g_refused[0]; }
    taken[1] = true;
    for (auto &[g, b] : g_blocks) if (b == g_spare[1]) g = mock::nextGpu;
    g_spare[1]->gpu = mock::nextGpu; mock::nextGpu += (size + 0xFFFFull) & ~0xFFFFull;
    return ++g_refused[3];
}
static DkMemBlock spareBlock(uint32_t size, const char *what) {  // (it moves no other block's address)
    static uint64_t spares = 0x7000000000;
    mock::Block *b = mock::block(0); b->mem.assign(size, 0); b->size = size; b->commands = what[0] == 'c'; b->gpu = spares; spares += 1 << 20;
    g_spare[what[0] == 't'] = b; g_blocks.push_back({b->gpu, b});
    return reinterpret_cast<DkMemBlock>(b);
}
DkMemBlock Deko3DDevice::makeBlock(uint32_t size, uint32_t, const char *what, bool) { if (strstr(what, "(spare)")) return spareBlock(size, what); if (refused(size, what)) return nullptr; mock::Block *b = mock::block(size, !strncmp(what, "command memory", 14)); g_blocks.push_back({b->gpu, b}); return reinterpret_cast<DkMemBlock>(b); }
DkMemBlock Deko3DDevice::makeIsolatedBlock(uint32_t, uint32_t, const char *, const void **) { return nullptr; }
void Deko3DDevice::destroyBlock(DkMemBlock) {}
bool Deko3DDevice::findBuffer(DkGpuAddr a, DkGpuAddr &base, uint32_t &size, const uint8_t *&cpu) {
    for (auto &[g, b] : g_blocks) if (a >= g && a < g + b->size) { base = g; size = b->size; cpu = b->mem.data(); return true; }
    return false;
}
#if __has_include("plume_deko3d_words.h")
void Deko3DDevice::noteSubmission(const DkFence *) {}  // port 1666
#else
void Deko3DDevice::noteSubmission() {}
#endif
void Deko3DDevice::checkGuards() {}
void Deko3DDevice::collectRetired() {}
bool Deko3DTexelStepSize(uint32_t w, uint32_t h, uint32_t c, uint32_t hs, uint32_t out[2]) { out[0] = w * 3 + c; out[1] = h * 5 + hs; return true; }
uint32_t Deko3DRcpTableBits(uint32_t n) { return n * 2654435761u; }
#if defined(PLUME_TEST_EXTRA)
#include PLUME_TEST_EXTRA
#endif
}
extern "C" void RexSwitchPerfPresentQuiesce(NWindow *) {}
static uint64_t g_cacheCalls = 0;
void mockCache(int kind, const void *at, size_t n) {
    const uint8_t *p = static_cast<const uint8_t *>(at); g_cacheCalls++;
    for (const mock::Block *b : mock::blocks) if (p >= b->mem.data() && p < b->mem.data() + b->size) { if (b->commands) return mock::feeds(2, kind, b->gpu + uint64_t(p - b->mem.data()), n); mock::call("cache", kind, b->gpu + uint64_t(p - b->mem.data()), n); return; }
    mock::call("cache?", kind, n);
}
#if defined(PLUME_TEST_POISON)  // memory that is not zero, as on the console: every allocation is filled first, and what is given back too
static void *poisoned(size_t n, size_t a) { n = n ? n : 1; void *p = _aligned_malloc(n + 64, a < 16 ? 16 : a); if (!p) abort(); memset(p, PLUME_TEST_POISON, n); return p; }
void *operator new(size_t n) { return poisoned(n, 16); }
void *operator new[](size_t n) { return poisoned(n, 16); }
void *operator new(size_t n, std::align_val_t a) { return poisoned(n, size_t(a)); }
void operator delete(void *p) noexcept { _aligned_free(p); }
void operator delete[](void *p) noexcept { _aligned_free(p); }
void operator delete(void *p, size_t) noexcept { _aligned_free(p); }
void operator delete(void *p, std::align_val_t) noexcept { _aligned_free(p); }
void operator delete(void *p, size_t, std::align_val_t) noexcept { _aligned_free(p); }
#endif
using namespace plume;
using Rng = std::mt19937;
static_assert(sizeof(DkShader) == 128);
// The two trees' own forms of a pipeline's buffer masks and a set's table addresses.
static void giveMask(auto *p, int s, uint32_t ubo, uint32_t ssbo) {
    if constexpr (requires { p->uboMask[0]; }) { p->uboMask[s] = ubo; p->ssboMask[s] = ssbo; }
    else { p->uboSlots |= uint64_t(ubo) << (16 * s); p->ssboSlots |= uint64_t(ssbo) << (16 * s); }
}
void giveReach(auto *f) { if constexpr (requires { f->measure(); }) f->measure(); }
void giveBuffers(auto &set) { if constexpr (requires { set.listBuffers(); }) set.listBuffers(); }
static void giveSummary(auto *p) { if constexpr (requires { p->summarise(); }) p->summarise(); }
static void giveAddresses(auto *s) {
    if constexpr (requires { s->imageAddr; }) { s->imageAddr = s->imageBlock ? dkMemBlockGetGpuAddr(s->imageBlock) : 0; s->samplerAddr = s->samplerBlock ? dkMemBlockGetGpuAddr(s->samplerBlock) : 0; }
}
// Port 1660: a texture given to an image id; the list of what was sampled asked without being touched (a copy of it is).
#if __has_include("plume_deko3d_sample_marks.h")
static void giveTexture(Deko3DDescriptorSet &s, uint32_t id, const Deko3DTexture *t) { s.giveTexture(id, t, true); }
static void giveNames(Deko3DDescriptorSet &s) { Deko3DMarksGiving(s); s.imageNames.resize(s.imageTextures.size()); for (size_t k = 0; k < s.imageNames.size(); k++) s.imageNames[k] = s.imageTextures[k] ? s.imageTextures[k]->markName() : 0u; }
struct Answers {
    static inline Deko3DSampleMarks copy;
    Answers() { memcpy(static_cast<void *>(&copy), &Deko3DSampleMarksNow(), sizeof(copy)); }
    bool read(const Deko3DTexture *t) const { const uint32_t n = t->markName(); return copy.Read(n & 0x7FFFFFFFu, n >> 31); }
    bool used(const Deko3DTexture *t) const { const uint32_t n = t->markName(); return copy.Used(n & 0x7FFFFFFFu, n >> 31); }
};
static void giveMode(uint32_t mode) { g_deko3dOptions.sampleMarkList = uint8_t(mode); Deko3DSampleMarksNow().mode = uint8_t(mode); }
#else
static void giveTexture(Deko3DDescriptorSet &s, uint32_t id, const Deko3DTexture *t) { s.imageTextures[id] = t; }
static void giveNames(Deko3DDescriptorSet &) {}
struct Answers { bool read(const Deko3DTexture *) const { return false; } bool used(const Deko3DTexture *) const { return false; } };
static void giveMode(uint32_t) {}
#endif
// Port 1661: whether a list writes a draw's words itself (the mock finds them); a run's own choice, none of the random numbers.
static bool g_own = true;
#if __has_include("plume_deko3d_words.h")
static uint64_t roundItem(const Deko3DStats &, int i) { return Deko3DRoundCount(i); }  // port 1664
static uint32_t g_settle = 1;  // ports 1662, 1663: a run's own too
static void giveOwn() { g_deko3dOptions.ownWords = g_own; g_ownWordsProven = true; g_linesOf64 = true; g_deko3dOptions.stateWords = g_settle != 3; g_deko3dOptions.settledDraws = uint8_t(g_settle % 3); }
static bool settledWell() { fprintf(stderr, "%llu draws not prepared again\n", (unsigned long long)GetDeko3DStats().settledDraws.load()); return !GetDeko3DStats().settledWrong.load(); }
#else
static uint64_t roundItem(const auto &, int) { return 0; }
static uint32_t g_settle = 1;
static void giveOwn() {}
static bool settledWell() { return true; }
#endif
// Port 1662: the words kept for a shader and a pipeline's states (with the options now: which blend registers are written again).
static uint64_t roundCount(const auto &st, int i) { if constexpr (requires { st.sasrtRound; }) return st.sasrtRound[i].load(); else return roundItem(st, i); }
static void giveShader(auto &v) { if constexpr (requires { v.bindWords; }) Deko3DGiveShaderWords(nullptr, v); }
static void giveNumbers(auto &p) { if constexpr (requires { p.groupNumber; }) Deko3DGiveStateNumbers(nullptr, p); }
// Port 1666: constants as the guest has them. (The tree before it: turned round first, as the command stage did.)
static void pushSwapped(RenderCommandList *cl, uint64_t address, uint32_t ubo, uint32_t offset, const uint32_t *v, uint32_t size, bool flush) {
#if __has_include("plume_deko3d_words.h")
    Deko3DPushUniformSwapped(cl, address, ubo, offset, v, size, flush);
#else
    uint32_t turned[256];
    for (uint32_t k = 0; k < size / 4; k++) { turned[k] = __builtin_bswap32(v[k]); if (flush && (turned[k] & 0x7F800000u) == 0x7F800000u) turned[k] = 0; }
    Deko3DPushUniform(cl, address, ubo, offset, turned, size);
#endif
}
static uint64_t contentHash(const void *p, size_t n) { uint64_t h = 0xcbf29ce484222325ull; for (size_t i = 0; i < n; i++) h = (h ^ static_cast<const uint8_t *>(p)[i]) * 0x100000001b3ull; return h | 1; }
struct FakeDevice { alignas(16) uint8_t raw[sizeof(Deko3DDevice)]; };
struct World {
    Deko3DDevice *dev; Deko3DCommandQueue *queue;
    std::vector<std::unique_ptr<Deko3DTexture>> tex, alias;
    std::vector<std::unique_ptr<Deko3DFramebuffer>> fb;
    std::vector<std::unique_ptr<Deko3DShaderVariant>> sh;
    std::vector<std::unique_ptr<Deko3DGraphicsPipeline>> gp;
    std::vector<std::unique_ptr<Deko3DComputePipeline>> cp;
    std::vector<std::unique_ptr<Deko3DDescriptorSet>> set;
    std::vector<std::unique_ptr<Deko3DBuffer>> buf;
    std::unique_ptr<Deko3DQueryPool> pool;
    Deko3DPipelineLayout layout[2];
    std::unique_ptr<Deko3DCommandList> list[2];
    alignas(16) uint32_t shared[2048 / 4];
    template <class T> static void fill(Rng &r, T *p, size_t n) { std::vector<uint32_t> w((n * sizeof(T) + 3) / 4); for (auto &x : w) x = r(); memcpy(static_cast<void *>(p), w.data(), n * sizeof(T)); }
    void build(Rng &r) {
        static FakeDevice mem; memset(&mem, 0, sizeof(mem)); dev = reinterpret_cast<Deko3DDevice *>(&mem);  // (only fields of it are used)
        new (&dev->descriptorEpoch) std::atomic<uint64_t>(1); new (&dev->codeEpoch) std::atomic<uint64_t>(1);
        dev->pushAddr = 0x5000; dev->texSizeAddr = 0x6000; dev->zeroAddr = 0x7000; dev->queue = reinterpret_cast<DkQueue>(uintptr_t(16));
        queue = new Deko3DCommandQueue(dev, RenderCommandListType::DIRECT);
        const RenderFormat formats[] = {RenderFormat::R8G8B8A8_UNORM, RenderFormat::R16G16B16A16_FLOAT, RenderFormat::BC1_UNORM, RenderFormat::BC3_UNORM, RenderFormat::D32_FLOAT, RenderFormat::R32_FLOAT};
        const DkImageType types[] = {DkImageType_2D, DkImageType_2DMS, DkImageType_2DArray, DkImageType_3D, DkImageType_Cubemap};
        for (uint32_t i = 0; i < 24; i++) {
            auto t = std::make_unique<Deko3DTexture>(dev);
            const bool depth = i < 6, target = i < 14;
            const uint32_t id = 100 + i; memcpy(static_cast<void *>(&t->image), &id, 4);
            t->type = target ? (r() % 2 ? DkImageType_2DMS : DkImageType_2D) : types[r() % 5];
            t->format = DkImageFormat(1 + r() % 20);
            t->valid = r() % 20 != 0; t->compressed = r() % 2;
            t->desc.width = target ? (i % 3 ? 1280 : 640) : 1 + r() % 512; t->desc.height = target ? (i % 3 ? 720 : 360) : 1 + r() % 512;
            t->desc.depth = t->type == DkImageType_3D ? 1 + r() % 8 : 1; t->desc.mipLevels = target ? 1 : 1 + r() % 4; t->desc.arraySize = target ? 1 + (r() % 8 == 0) : 1 + r() % 6; if (t->type == DkImageType_2DMS) t->desc.arraySize = 1;
            t->desc.format = depth ? RenderFormat::D32_FLOAT : formats[r() % 6];
            t->desc.flags = depth ? RenderTextureFlag::DEPTH_TARGET : target ? RenderTextureFlag::RENDER_TARGET : RenderTextureFlag::NONE;
            t->desc.multisampling.sampleCount = t->type == DkImageType_2DMS ? RenderSampleCount::COUNT_4 : RenderSampleCount::COUNT_1;
            if (i > 20) t->aliasOf = tex[i - 16].get();
            tex.push_back(std::move(t));
        }
        for (uint32_t i = 0; i < 12; i++) {
            auto f = std::make_unique<Deko3DFramebuffer>();
            f->serial = i + 1;
            const uint32_t colours = i == 0 ? 0 : r() % 4 ? 1 : r() % 4;
            for (uint32_t c = 0; c < colours; c++) {
                Deko3DTexture *t = tex[6 + r() % 8].get(); f->colorTextures[c] = r() % 16 ? t : nullptr; f->colors[c] = t->defaultView(); f->srgb[c] = r() % 3 == 0;
                if (r() % 10 == 0) f->colors[c].mipLevelOffset = 1;
                f->colorCount++;
            }
            if (r() % 4 || !colours) { Deko3DTexture *t = tex[r() % 6].get(); f->depthTexture = r() % 16 ? t : nullptr; f->depth = t->defaultView(); f->hasDepth = true; f->depthCompressed = t->compressed; if (r() % 12 == 0) f->depth.layerOffset = 1; }
            f->width = f->colorCount && f->colorTextures[0] ? f->colorTextures[0]->desc.width : f->depthTexture ? f->depthTexture->desc.width : 1229; f->height = 720;
            giveReach(f.get()); fb.push_back(std::move(f));
        }
        for (uint32_t i = 0; i < 24; i++) { auto v = std::make_unique<Deko3DShaderVariant>(); fill(r, &v->shader, 1); memcpy(static_cast<void *>(&v->shader), &i, 4); v->vsInputs = r() % 3 ? r() : ~0u; v->valid = true; giveShader(*v); sh.push_back(std::move(v)); }
        // Few values of each group, so that pipelines share some.
        DkRasterizerState ra[3]; DkMultisampleState ms[3]; DkColorState co[3]; DkColorWriteState cw[3]; DkDepthStencilState ds[3];
        fill(r, ra, 3); fill(r, ms, 3); fill(r, co, 3); fill(r, cw, 3); fill(r, ds, 3);
        for (uint32_t i = 0; i < 40; i++) {
            auto p = std::make_unique<Deko3DGraphicsPipeline>();
            p->type = Deko3DPipeline::Type::Graphics; p->valid = r() % 24 != 0; p->boundTextures = r() % 4 != 0; p->textures = r() % 8 == 0; p->texturesUnknown = r() % 2;
            p->stencilEnabled = r() % 3 == 0; p->writesDepthStencil = r() % 2; p->noUserClip = r() % 2; p->dynamicDepthBias = r() % 4 == 0;
            const DkPrimitive prims[] = {DkPrimitive_Triangles, DkPrimitive_TriangleStrip, DkPrimitive_LineStrip, DkPrimitive_Points}; p->primitive = prims[r() % 4];
            p->stageShaders[0] = &sh[r() % 8]->shader; p->stageShaders[1] = r() % 6 ? nullptr : &sh[8 + r() % 4]->shader; p->stageShaders[2] = r() % 8 ? &sh[12 + r() % 12]->shader : nullptr;
            for (int s = 0; s < 3; s++) if (p->stageShaders[s]) p->shaders[p->shaderCount++] = p->stageShaders[s];
            const bool noVs = r() % 4 != 0;
            for (int s = 0; s < 3; s++) { const uint32_t u = r() & r() & 0xFFFF, b = r() & r() & r() & 0xFFFF; giveMask(p.get(), s, u, s || !noVs ? b : 0); }
            for (int s = 0; s < 3; s++) {
                const uint32_t n = s == 1 ? 0 : r() % 6 ? r() % 9 : r() % 40;
                for (uint32_t k = 0; k < n; k++) {
                    Deko3DShaderUsage::TexBinding b; b.textureWord = uint16_t(4 * (r() % 64)); b.samplerWord = r() % 5 ? uint16_t(4 * (64 + r() % 64)) : Deko3DShaderUsage::SamplerNone; b.samplerVariant = r() % 6 ? 0 : (r() % 3) << 20;
                    if (r() % 200 == 0) b.textureWord = 4000;
                    p->texBindings[s].push_back(b); p->texLines |= 1u << (b.textureWord / 64 & 31); if (b.samplerWord != Deko3DShaderUsage::SamplerNone) p->texLines |= 1u << (b.samplerWord / 64);
                }
                if (r() % 2) p->txqMask[s] = r() & r();
                if (s == 2 && r() % 3 == 0) p->tsxMask[s] = r() & r();
            }
            const auto pick = [&](int g, auto &dst, auto &src) { const uint32_t k = r() % 3; memcpy(static_cast<void *>(&dst), &src[k], sizeof(dst)); p->groupHash[g] = contentHash(&dst, sizeof(dst)); };  // (as createGraphicsPipeline: of what the state is, the same in every world)
            pick(0, p->rasterizer, ra); pick(1, p->multisample, ms); pick(2, p->color, co); pick(3, p->colorWrite, cw); pick(5, p->depthStencil, ds);
            p->blendCount = r() % 4; { Rng q(r() % 5); fill(q, p->blend, 8); fill(q, &p->blendWords[0][0], 56); p->blendWordsMask = q() & 0xFF; p->groupHash[4] = (uint64_t(q()) << 8 | 1ull << 40 | p->blendCount); }
            p->stencilReadMask = uint8_t(r() % 2 ? 0xFF : 0x0F); p->stencilWriteMask = uint8_t(r() % 2 ? 0xFF : 1); p->stencilReference = uint8_t(r() % 2); p->groupHash[6] = 1ull << 42 | p->stencilReadMask << 16 | p->stencilWriteMask << 8 | p->stencilReference;
            p->depthBias = float(r() % 3); p->depthBiasClamp = float(r() % 2); p->slopeScaledDepthBias = float(r() % 2); p->groupHash[7] = 1ull << 43 | uint32_t(p->depthBias) << 8 | uint32_t(p->depthBiasClamp) << 4 | uint32_t(p->slopeScaledDepthBias);
            { Rng q(r() % 5); fill(q, p->attribs, 32); p->attribCount = r() % 5 ? 1 + q() % 16 : 0; p->fetchedAttribs = q() & ((1u << p->attribCount) - 1); fill(q, p->vtxBuffers, 16); p->vtxBufferCount = p->attribCount ? 1 + q() % 6 : 0; p->groupHash[8] = q() | 1ull << 41 | uint64_t(p->attribCount) << 50; }
            giveSummary(p.get());
            giveNumbers(*p);
            uint64_t h = 7; for (uint64_t g : p->groupHash) h = (h ^ g) * 1099511628211ull; p->stateHash = h; p->name = "p" + std::to_string(i);
            gp.push_back(std::move(p));
        }
        for (uint32_t i = 0; i < 6; i++) { auto c = std::make_unique<Deko3DComputePipeline>(); c->type = Deko3DPipeline::Type::Compute; c->shader = &sh[r() % 24]->shader; c->valid = i != 5; c->textures = r() % 2; c->texturesUnknown = r() % 3 == 0; c->uboMask = r() & 0xFFFF; c->ssboMask = r() & 0xFFFF; cp.push_back(std::move(c)); }
        for (uint32_t i = 0; i < 6; i++) { auto b = std::make_unique<Deko3DBuffer>(dev, RenderBufferDesc{}); b->desc.size = 65536 << (i % 2); b->block = dev->makeBlock(uint32_t(b->desc.size), 0, ""); b->gpu = dkMemBlockGetGpuAddr(b->block); b->cpu = static_cast<uint8_t *>(dkMemBlockGetCpuAddr(b->block)); if (i == 5) b->block = nullptr; for (size_t k = 0; k < b->desc.size; k += 4) { const uint32_t w = r() % 5 ? r() % 40 : r(); memcpy(b->cpu + k, &w, 4); } buf.push_back(std::move(b)); }
        const RenderDescriptorRangeType kinds[] = {RenderDescriptorRangeType::CONSTANT_BUFFER, RenderDescriptorRangeType::CONSTANT_BUFFER_DYNAMIC, RenderDescriptorRangeType::STRUCTURED_BUFFER, RenderDescriptorRangeType::BYTE_ADDRESS_BUFFER, RenderDescriptorRangeType::TEXTURE, RenderDescriptorRangeType::READ_WRITE_STRUCTURED_BUFFER, RenderDescriptorRangeType::SAMPLER};
        for (auto &l : layout) {
            uint32_t slots[2] = {0, 0};  // numbered as createPipelineLayout does: one after the other
            for (int s = 0; s < 4; s++) { Deko3DPipelineLayout::Set x; uint32_t d = 0; const uint32_t n = r() % 4; for (uint32_t k = 0; k < n; k++) { Deko3DPipelineLayout::Range g; g.type = kinds[r() % 7]; g.count = 1 + r() % 3; g.descriptorIndex = d; d += g.count; { const bool c = isConstantRange(g.type); if (c || isStorageRange(g.type)) { g.slot = slots[c]; slots[c] += g.count; } } x.ranges.push_back(g); } giveBuffers(x); l.sets.push_back(x); }
            for (int k = 0; k < 2; k++) { RenderPushConstantRange g; g.offset = k * 64; g.size = 64; l.pushRanges.push_back(g); }
        }
        for (uint32_t i = 0; i < 4; i++) {
            auto s = std::make_unique<Deko3DDescriptorSet>(dev, RenderDescriptorSetDesc{});
            if (i != 3) { s->imageBlock = dev->makeBlock(4096, 0, ""); s->imageCount = 40; s->imageTextures.resize(40); s->imageSizes.resize(40); for (int k = 0; k < 40; k++) { s->imageTextures[k] = r() % 8 ? tex[r() % tex.size()].get() : nullptr; s->imageSizes[k] = {uint32_t(r() % 3) * 64, uint32_t(r() % 3) * 64, 1}; } }
            if (i != 2) { s->samplerBlock = dev->makeBlock(4096, 0, ""); s->samplerCount = 16; }
            for (uint32_t k = 0; k < i * 3; k++) s->buffers.push_back({0x100000ull + 0x1000 * (r() % 4), 256u << (r() % 2)});
            s->imageFirst = i;
            giveAddresses(s.get()); giveNames(*s);
            set.push_back(std::move(s));
        }
        pool = std::make_unique<Deko3DQueryPool>(dev, 32); pool->block = dev->makeBlock(4096, 0, ""); giveReports(*pool);
        for (auto &l : list) l = std::make_unique<Deko3DCommandList>(queue);
        for (auto &w : shared) w = r() % 5 ? r() % 40 : r();
    }
    void marks() {
        mock::settle(true);
        const uint64_t dropped = g_deko3dTexDropEpoch.load(), now = g_deko3dWaitEpoch.load();
        const Answers sampled{};  // port 1660: what a barrier would be told, not where it is written
        const auto open = [&](uint32_t n) { bool is = false; for (auto &l : list) if (l) for (uint32_t i = 0; i < l->condDraws.count; i++) is |= n && l->condDraws.open[i].number == n; return is; };
        for (auto &t : tex) { mock::word(t->depthPending); mock::view(t->depthPending ? &t->depthPendingView : nullptr); mock::word(t->sampledEpoch == dropped || sampled.read(t.get())); mock::word(t->usedWaitEpoch == now || sampled.used(t.get())); mock::word(t->writtenWaitEpoch); mock::word(open(t->condDraw)); mock::word(t->depthUnresolved); mock::word(t->hasSunkClears() ? t->sunk->held.count : 0u); }
        mock::word(g_deko3dWaitEpoch.load()); mock::word(g_deko3dTexDropEpoch.load()); mock::word(g_deko3dBindlessWaitEpoch.load()); mock::word(g_deko3dBindlessDropEpoch.load());
    }
};
static uint32_t g_sampleMode = 1;  // port 1660: a run's own, none of the random numbers
static bool g_sparesOn = true;  // port 2026
template <class O> static void giveSpares(O &o) { if constexpr (requires { o.commandSpares; }) o.commandSpares = g_sparesOn; }
static void options(Rng &r, uint32_t kind) {
    Deko3DOptions o; const auto b = [&] { return r() % 2 == 0; };
    if (kind) {  // what the renderer sets on the console, or anything
        o.mergeBarriers = o.leanBarriers = true; o.depthCompression = o.depthResolve = true; o.stripRestart = true; o.bindlessTracked = true;
        o.trackedImageInvalidate = o.trackedTargetWait = o.trackedReadWait = o.sameTargetsKept = o.leanBarrierSkip = o.preciseDepthResolve = o.vsInputMask = o.srgbRegisterKept = o.blendWordsNeeded = o.dataOnlyInvalidate = o.sunkClears = true;
    }
    if (kind != 1) {
        o.mergeBarriers = b(); o.leanBarriers = b(); o.copyRunBarriers = b(); o.stripRestart = b(); o.depthResolve = b(); o.depthResolveLazy = b(); o.preciseDepthResolve = b(); o.decompressMerge = b(); o.readbackMerge = b(); o.dataOnlyInvalidate = b();
        o.tiledCache = r() % 6 == 0; o.tiledPasses = r() % 3 ? 0 : 1 + r() % 3; o.sunkClears = b(); o.cachedCommands = b(); o.lazyDepthResolve = b(); o.sameTargetsKept = b(); o.freshComputeConstants = b(); o.leanBarrierSkip = b(); o.vsInputMask = b(); o.vtxStateChecked = r() % 3 == 0;
        o.trackedImageInvalidate = b(); o.trackedTargetWait = b(); o.trackedReadWait = b(); o.bindlessTracked = b(); o.commandSlack = b(); o.diagBarriers = r() % 4 == 0; o.blendWordsNeeded = b(); o.srgbRegisterKept = b(); o.zcull = b(); o.discardClears = b(); o.userClipEnable = int(r() % 4) - 1;
    }
    giveSpares(o); g_deko3dOptions = o; giveMode(g_sampleMode); giveOwn();
}
#if !defined(PLUME_SET_ABLATE)
#define PLUME_SET_ABLATE(v) (g_deko3dAblate = (v))
#endif
#if !defined(PLUME_SET_TRACE)
#define PLUME_SET_TRACE(v) (g_deko3dTrace = (v))
#endif
// Another texture where one was, its framebuffers kept (port 1458: the words caught for a bind are the other image's). Not where a
// framebuffer has the view alone: createFramebuffer always sets both.
static void replaceTexture(World &w, uint32_t i, uint32_t id) {
    Deko3DTexture *t = w.tex[i].get();
    for (const auto &f : w.fb) {
        if (f->hasDepth && f->depth.pImage == &t->image && !f->depthTexture) return;
        for (uint32_t c = 0; c < f->colorCount; c++) if (f->colors[c].pImage == &t->image && !f->colorTextures[c]) return;
    }
    Deko3DDevice *const device = t->device; const RenderTextureDesc desc = t->desc; const DkImageType type = t->type; const DkImageFormat format = t->format;
    const bool valid = t->valid, compressed = t->compressed;
    t->~Deko3DTexture(); new (t) Deko3DTexture(device);
    t->desc = desc; t->type = type; t->format = format; t->valid = valid; t->compressed = compressed; memcpy(static_cast<void *>(&t->image), &id, 4);
    // Its alias goes with it, as in the renderer (a row alias is its texture's own, a layer's lives as long as the array): another one is made.
    for (uint32_t k = 21; k < 24; k++) if (k - 16 == i) replaceTexture(w, k, id + 5000);
    for (uint32_t k = 21; k < 24; k++) w.tex[k]->aliasOf = w.tex[k - 16].get();
    for (auto &s : w.set) giveNames(*s);
}
static void renumber(World &w) { for (auto &p : w.gp) giveNumbers(*p); }  // (after other options)
static uint64_t run(uint32_t seed, uint32_t steps) {
    Rng r(seed); mock::hash = 14695981039346656037ull;
    mock::nextCommands = 0x4000000000; const uint64_t commandBytes = g_deko3dStats.commandBytes.load();
    static World *w; w = new World; w->build(r);  // (kept: the marks' epochs run on)
    const uint32_t kind = seed % 4 == 0 ? 0 : seed % 4 == 1 ? 2 : 1;
    g_own = seed % 3 != 0; mock::memory = 14695981039346656037ull;
    g_sampleMode = seed % 7 == 0 ? 0 : seed % 7 == 1 ? 2 : 1; g_settle = seed % 11 < 7 ? 1 : seed % 11 - 7; options(r, kind); renumber(*w);
    const bool diag = seed % 5 == 0;
    g_deko3dCounts = seed % 3 != 0; Deko3DSetVertexBufferDedupe(r() % 8 != 0); Deko3DSetTextureSkip(r() % 8 != 0); Deko3DSetMarkPrefetch(r() % 2);
    PLUME_SET_ABLATE(diag && r() % 2 ? r() & r() & r() : 0u); g_deko3dAblatePs = 0x100000; PLUME_SET_TRACE(diag && r() % 2); g_condPoison = r() % 8 == 0;
    Deko3DCommandList *l = w->list[0].get(); uint32_t at = 0; RenderCommandList *cl = l;
    cl->begin(); cl->setGraphicsPipelineLayout(&w->layout[0]); cl->setComputePipelineLayout(&w->layout[1]);
    const auto tex = [&](uint32_t from = 0, uint32_t n = 24) -> Deko3DTexture * { return w->tex[from + r() % n].get(); };
    const auto rectOf = [&] { const int x = int(r() % 700) - 40, y = int(r() % 400) - 40; return RenderRect(x, y, x + int(r() % 800) - 20, y + int(r() % 500) - 20); };
    for (uint32_t s = 0; s < steps; s++) {
        const uint32_t k = r() % 64;
        if (mock::text) { printf("\n-- %u: %u", s, k); }
        if (k < 14) cl->setPipeline(w->gp[r() % w->gp.size()].get());
        else if (k < 17) { RenderIndexBufferView v; v.buffer = RenderBufferReference(w->buf[r() % 5].get(), (r() % 4) * 64); v.format = r() % 3 ? RenderFormat::R16_UINT : r() % 2 ? RenderFormat::R32_UINT : RenderFormat::R8_UINT; cl->setIndexBuffer(r() % 30 ? &v : nullptr); }
        else if (k < 24) { const uint32_t prim = r() % 40; if (prim == 0) Deko3DDiscardNextDraw(cl); if (prim == 1) Deko3DSetNextPrimitive(cl, uint32_t(DkPrimitive_LineStrip)); cl->drawIndexedInstanced(3 + r() % 100, 1, r() % 10, int(r() % 5) - 2, r() % 50 ? r() % 2 : Deko3DCheckedDraw); }
        else if (k < 28) { if (r() % 3 == 0 && l->framebuffer) Deko3DCondDrawNext(cl, l->framebuffer->hasDepth ? l->framebuffer->depthTexture : l->framebuffer->colorTextures[0]); if (r() % 20 == 0) Deko3DDiscardNextDraw(cl); cl->drawInstanced(3 + r() % 6, 1 + r() % 2, r() % 4, r() % 2); }
        else if (k < 33) { RenderVertexBufferView v[6]; RenderInputSlot is[6]; const uint32_t n = r() % 7; for (uint32_t i = 0; i < n; i++) { v[i].buffer = RenderBufferReference(r() % 12 ? w->buf[r() % 6].get() : nullptr, (r() % 3) * 256); v[i].size = (r() % 3) * 100; is[i].stride = 4 * (r() % 4); } cl->setVertexBuffers(r() % 4 ? 0 : r() % 14, v, n, r() % 3 ? nullptr : is); }
        else if (k < 36) cl->setFramebuffer(r() % 30 ? w->fb[r() % w->fb.size()].get() : nullptr);
        else if (k < 41) {
            RenderTextureBarrier b[4]; const uint32_t n = r() % 10 ? 1 + r() % 3 : 0; const RenderTextureLayout ls[] = {RenderTextureLayout::GENERAL, RenderTextureLayout::SHADER_READ, RenderTextureLayout::SHADER_READ, RenderTextureLayout::DEPTH_READ, RenderTextureLayout::COLOR_WRITE, RenderTextureLayout::COLOR_WRITE, RenderTextureLayout::DEPTH_WRITE, RenderTextureLayout::DEPTH_WRITE, RenderTextureLayout::COPY_SOURCE, RenderTextureLayout::COPY_DEST, RenderTextureLayout::RESOLVE_SOURCE, RenderTextureLayout::RESOLVE_DEST, RenderTextureLayout::PRESENT, RenderTextureLayout::UNKNOWN};
            const bool writes = r() % 3 == 0;
            for (uint32_t i = 0; i < n; i++) { b[i].texture = r() % 20 ? tex() : nullptr; b[i].layout = writes ? ls[4 + r() % 4] : ls[r() % 14]; }
            RenderBufferBarrier bb[2]; const uint32_t m = r() % 5 ? 0 : 1 + r() % 2;
            const RenderBarrierStages st[] = {RenderBarrierStage::GRAPHICS, RenderBarrierStage::GRAPHICS, RenderBarrierStage::GRAPHICS, RenderBarrierStage::COMPUTE, RenderBarrierStage::COPY, RenderBarrierStage::ALL, RenderBarrierStage::NONE};
            static_cast<RenderCommandList *>(l)->barriers(st[r() % 7], bb, m, b, n);
        }
        else if (k == 41) { RenderRect q[3]; const uint32_t n = r() % 3; for (auto &x : q) x = rectOf(); const uint32_t a = r() % 2; if (l->framebuffer && a < l->framebuffer->colorCount) cl->clearColor(a, RenderColor(float(r() % 2), 0, float(r() % 3), 1), q, n); }
        else if (k == 42) { RenderRect q[3]; const uint32_t n = r() % 3; for (auto &x : q) x = rectOf(); if (l->framebuffer && l->framebuffer->hasDepth) cl->clearDepthStencil(r() % 4, r() % 2, float(r() % 2), r() % 300, q, n); }
        else if (k == 43) { RenderRect q[4]; for (auto &x : q) x = rectOf(); cl->setScissors(q, 1 + (r() % 8 ? 0 : r() % 4)); }
        else if (k == 44) { RenderViewport v[4]; for (auto &x : v) x = RenderViewport(float(r() % 9), float(r() % 9), float(r() % 900), float(int(r() % 900) - 300), 0.0f, float(r() % 2)); cl->setViewports(v, 1 + (r() % 8 ? 0 : r() % 4)); }
        else if (k == 45) { if (r() % 2) cl->setDepthBias(float(r() % 3), 0, float(r() % 3)); else cl->setStencilReference(r() % 256); }
        else if (k == 46) { const float c[4] = {float(r() % 2), 0, 0, 1}; Deko3DSetBlendConstant(cl, c); if (r() % 4 == 0) Deko3DSetSampleMask(cl, r() % 3 ? 0xFFFF : 0xF); }
        else if (k == 47) { cl->copyBufferRegion(RenderBufferReference(w->buf[r() % 5].get(), 64), RenderBufferReference(w->buf[r() % 5].get(), 0), 16 * (r() % 9)); if (r() % 4 == 0) cl->copyBuffer(w->buf[r() % 5].get(), w->buf[r() % 5].get()); }
        else if (k == 48) {
            const uint32_t how = r() % 3; Deko3DTexture *a = tex(), *b = tex(); const RenderBox box(int(r() % 40), int(r() % 40), int(40 + r() % 90), int(40 + r() % 90));
            const auto sub = [&](Deko3DTexture *t) { return RenderTextureCopyLocation::Subresource(t, r() % t->desc.mipLevels, r() % t->desc.arraySize); };
            const auto foot = [&] { return RenderTextureCopyLocation::PlacedFootprint(w->buf[r() % 5].get(), b->desc.format, 1 + r() % 64, 1 + r() % 64, 1, 64 + 32 * (r() % 3), 256 * (r() % 3)); };
            if (how == 0) cl->copyTextureRegion(sub(a), sub(b), r() % 50, r() % 50, 0, r() % 2 ? &box : nullptr);
            else if (how == 1) cl->copyTextureRegion(sub(b), foot(), r() % 50, r() % 50, r() % 2, nullptr);
            else cl->copyTextureRegion(foot(), sub(b), 0, 0, 0, r() % 2 ? &box : nullptr);
        }
        else if (k == 49) { Deko3DTexture *a = tex(), *b = tex(); const RenderRect q = rectOf(); switch (r() % 6) { case 0: cl->copyTexture(a, b); break; case 1: cl->resolveTexture(a, b); break; case 2: cl->resolveTextureRegion(a, r() % 40, r() % 40, b, r() % 3 ? &q : nullptr, RenderResolveMode::AVERAGE); break; case 3: Deko3DResolveLayer(cl, a, r() % 3, b); break; case 4: Deko3DBlitScaled(cl, a, b, r() % 900, r() % 900, r() % 900, r() % 900, r() % 2); break; default: cl->discardTexture(a); } }
        else if (k == 50) { uint32_t v[16]; for (auto &x : v) x = r() % 60; if (r() % 2) cl->setGraphicsPushConstants(r() % 3, v, 4 * (r() % 4), r() % 3 ? 4 * (1 + r() % 12) : 0); else cl->setComputePushConstants(r() % 3, v, 4 * (r() % 4), r() % 3 ? 4 * (1 + r() % 12) : 0); }
        else if (k == 51) { const uint32_t dyn[4] = {256, 512, 0, 256}; switch (r() % 3) { case 0: cl->setGraphicsDescriptorSet(w->set[r() % 4].get(), r() % 5); break; case 1: cl->setGraphicsDescriptorSetDynamic(w->set[r() % 4].get(), r() % 5, dyn, r() % 5); break; default: cl->setComputeDescriptorSet(w->set[r() % 4].get(), r() % 5); } }
        else if (k == 52) { cl->setPipeline(w->cp[r() % 6].get()); if (r() % 2) cl->dispatch(1 + r() % 9, 1, 1); }
        else if (k < 56) { Deko3DBindUniform(cl, r() % 2 ? 2 : r() % 16, r() % 3 ? w->buf[r() % 2]->gpu + 256 * (r() % 2) : 0x9000, 256 << (r() % 2)); }
        else if (k == 56) { switch (r() % 4) { case 0: Deko3DBindStorage(cl, r() % 15, 0x8000 + 256 * (r() % 3), r() % 600); break; case 1: Deko3DBindFetchData(cl, 0xA0000 + 64 * (r() % 3), 64 + r() % 300); break; case 2: Deko3DBindMemExport(cl, w->buf[r() % 6].get()); break; default: Deko3DBindComputeImage(cl, r() % 4, w->set[r() % 4].get(), r() % 45); } }
        else if (k < 59) { const uint32_t i = r() % 128; w->shared[i] = r() % 5 ? r() % 40 : r(); Deko3DSharedLinesWritten(cl, 1u << (i / 16)); if (r() % 3 == 0) w->dev->descriptorEpoch++; if (r() % 30 == 0) w->dev->codeEpoch++; }
        else if (k == 59) { Deko3DSetSharedWords(cl, r() % 5 ? w->shared : nullptr, r() % 6 ? 2048 : 300); }
        else if (k == 60) { uint32_t v[400]; for (auto &x : v) x = r() % 7 ? r() : r() % 2 ? 0x0000807Fu | r() << 16 : 0x000080FFu;
            if (r() % 3) Deko3DPushUniform(cl, 0x100000 + 4096 * (r() % 2), 4096, 16 * (r() % 9), v, r() % 4 ? 4 * (1 + r() % 60) : 1500);
            else pushSwapped(cl, 0x100000 + 4096 * (r() % 2), 4096, 16 * (r() % 9), v, 16 * (1 + r() % 64), r() % 4 != 0); }
        else if (k == 61) { const uint32_t ids[3] = {r() % 40, (r() % 40) | 3u << 20, r() % 40}; switch (r() % 5) { case 0: Deko3DBindFragmentTextures(cl, r() % 3, ids, 1 + r() % 3); break; case 1: Deko3DBufferWait(cl, r() % 2 ? uint32_t(DkInvalidateFlags_Image) : Deko3DGlobalDataInvalidate, r() % 2); break; case 2: Deko3DFlushL2(cl); break; case 3: Deko3DInvalidateZcull(cl); break; default: Deko3DReportCounter(cl, w->pool.get(), r() % 33, uint32_t(r() % 2 ? DkCounter_Timestamp : DkCounter_SamplesPassed)); } }
        else if (k == 62) { if (r() % 2) Deko3DCondDrawOverwritten(cl, tex(0, 14)); else cl->writeTimestamp(w->pool.get(), r() % 33); }
        else if (const uint32_t what = r() % 12; what > 5) {  // port 1660: an image id gets another texture between two commands
            auto &s = *w->set[r() % 3]; const uint32_t id = r() % uint32_t(s.imageTextures.size()); giveTexture(s, id, r() % 6 ? tex() : nullptr);
            s.imageSizes[id] = {uint32_t(r() % 3) * 64, uint32_t(r() % 3) * 64, 1}; if (r() % 4) w->dev->descriptorEpoch++;
        }
        else if (what == 0) {
            cl->end(); const RenderCommandList *subs[1] = {cl}; w->queue->executeCommandLists(subs, 1, nullptr, 0, nullptr, 0, nullptr);
            at ^= 1; l = w->list[at].get(); cl = l; if (r() % 4 == 0) { options(r, kind); renumber(*w); } if (r() % 3 == 0) replaceTexture(*w, r() % 14, 1000 + s);
            cl->begin(); cl->setGraphicsPipelineLayout(&w->layout[0]); cl->setComputePipelineLayout(&w->layout[1]); mock::settle(true); mock::word(Deko3DBufferWaits(cl));  // (the words plume wrote itself first: they come before the answer)
        }
        w->marks();
    }
    cl->end(); w->marks();
    if (g_deko3dTrace) { const std::string t = Deko3DTraceTake(); mock::bytes(t.data(), t.size()); PLUME_SET_TRACE(false); }
    // The counters.
    const Deko3DStats &st = g_deko3dStats;
    const std::atomic<uint64_t> *const all[] = {&st.pipelineBinds, &st.stateBinds, &st.draws, &st.windowDraws, &st.textureRuns, &st.textureSkips, &st.barriersPrimitives, &st.barriersFragments, &st.barriersFull, &st.barriersImageInvalidate, &st.copyBuffer, &st.copyUpload, &st.copyReadback, &st.copyImage, &st.copyResolve, &st.copyBlit, &st.stripRestartDraws, &st.depthResolvesBound, &st.depthResolvesDeferred, &st.depthResolvesLater, &st.clearsHeld, &st.clearsDropped, &st.clearsSent, &st.clearsSentAlone, &st.diagDescInvalidates, &st.diagCodeInvalidates, &st.diagFramebufferBinds, &st.diagDepthChanges, &st.diagListEnds, &st.diagDispatches, &st.diagClears, &st.discardClears};
    mock::feeds(st.commandBytes.load() - commandBytes);  // (how much command memory: a number of its own, as its addresses)
    for (const auto *c : all) mock::word(c->load());
    for (const auto &m : st.barrierWhy) for (const auto &c : m) mock::word(c.load());
    for (int i = 0; i < 64; i++) mock::word(roundCount(st, i));
    uint64_t a, b; Deko3DCondDrawStats(a, b); mock::word(a); mock::word(b); Deko3DCheckedDraws(a, b); mock::word(a); mock::word(b);
    PLUME_SET_ABLATE(0u);
    return mock::hash;
}
#include "cross.h"
// Port 1532 (Deko3DOptions::diagOpaqueBlendOff): after every bind the colour state is the pipeline's own, less the blending of target 0
// where it writes depth and blends by its source's alpha; with the option off always its own.
static int opaqueBlend() {
    int wrong = 0, without = 0;
    Rng r(11);
    World &w = *new World;
    w.build(r);
    for (auto &p : w.gp) {  // few colour states, shared by pipelines that write depth and that do not
        const uint32_t c = r() % 3;
        dkColorStateDefaults(&p->color);
        p->color.blendEnableMask = c == 0 ? 0 : c == 1 ? 1 : 3;
        p->groupHash[2] = 100 + c;
        dkDepthStencilStateDefaults(&p->depthStencil);
        p->depthStencil.depthWriteEnable = r() % 2;
        p->groupHash[5] = 200 + p->depthStencil.depthWriteEnable;
        p->blendCount = 1;
        dkBlendStateDefaults(&p->blend[0]);
        const bool over = r() % 2;
        if (over) { p->blend[0].srcColorBlendFactor = DkBlendFactor_SrcAlpha; p->blend[0].dstColorBlendFactor = DkBlendFactor_InvSrcAlpha; }
        else { p->blend[0].srcColorBlendFactor = DkBlendFactor_One; p->blend[0].dstColorBlendFactor = DkBlendFactor_One; }
        p->groupHash[4] = 300 + over;
        p->valid = true;
        giveSummary(p.get()); giveNumbers(*p);
        uint64_t h = 7; for (uint64_t g : p->groupHash) h = (h ^ g) * 1099511628211ull; p->stateHash = h;
    }
    Deko3DCommandList *l = w.list[0].get();
    for (int k = 0; k < 2000; k++) {
        l->begin();
        g_deko3dOptions.diagOpaqueBlendOff = k % 4 != 0;
        for (int i = 0; i < 40; i++) {
            const Deko3DGraphicsPipeline *p = w.gp[r() % w.gp.size()].get();
            l->setPipeline(p);
            const bool off = g_deko3dOptions.diagOpaqueBlendOff && (p->color.blendEnableMask & 1) && p->depthStencil.depthWriteEnable &&
                             p->blend[0].srcColorBlendFactor == DkBlendFactor_SrcAlpha;
            without += off;
            wrong += g_lastColor.blendEnableMask != (off ? p->color.blendEnableMask & ~1u : p->color.blendEnableMask);
        }
        l->end();
    }
    printf("%d binds with another colour state than theirs, %d without blending\n", wrong, without);
    return wrong != 0 || !without;
}
// Port 1538 (Deko3DNextDrawBehind): that one draw is tested against the depth bound (less, nothing written, no stencil), every other
// one has its pipeline's own state, whatever is bound or asked in between, and none is left over for the next list.
static int testedBehind() {
    int wrong = 0, tested = 0;
    Rng r(13);
    World &w = *new World;
    w.build(r);
    for (auto &p : w.gp) {
        dkDepthStencilStateDefaults(&p->depthStencil);
        p->depthStencil.depthWriteEnable = r() % 2;
        p->depthStencil.stencilTestEnable = r() % 2;
        p->depthStencil.depthCompareOp = DkCompareOp(DkCompareOp_Never + r() % 8);
        uint32_t words[(sizeof(DkDepthStencilState) + 3) / 4] = {}; memcpy(words, &p->depthStencil, sizeof(p->depthStencil));
        uint64_t s = 5; for (uint32_t v : words) s = (s ^ v) * 1099511628211ull;
        p->groupHash[5] = s;
        p->valid = true;
        giveSummary(p.get()); giveNumbers(*p);
        uint64_t h = 7; for (uint64_t g : p->groupHash) h = (h ^ g) * 1099511628211ull; p->stateHash = h;
    }
    std::vector<DkDepthStencilState> drawn;
    g_drawnDepths = &drawn;
    for (int k = 0; k < 3000; k++) {
        Deko3DCommandList *l = w.list[0].get(); RenderCommandList *q = l;
        base(w, l);
        const Deko3DGraphicsPipeline *p = w.gp[0].get();
        bool behind = false;
        for (int i = 0; i < 24; i++) {
            const uint32_t what = r() % 10;
            if (what < 3) q->setPipeline((p = w.gp[r() % w.gp.size()].get()));
            else if (what == 3) q->setFramebuffer(w.fb[r() % 2].get());
            else if (what < 6) { Deko3DNextDrawBehind(l); behind = true; }
            else if (what == 6 && !behind) Deko3DDiscardNextDraw(l);
            else {
                drawn.clear();
                if (r() % 2) q->drawInstanced(3 + r() % 4, 1, 0, 0); else q->drawIndexedInstanced(6, 1, 0, 0, 0);
                mock::settle(true);
                for (const DkDepthStencilState &s : drawn) {
                    const bool as = s.depthTestEnable && !s.depthWriteEnable && !s.stencilTestEnable && s.depthCompareOp == DkCompareOp_Less;
                    wrong += behind ? !as : memcmp(&s, &p->depthStencil, sizeof(s)) != 0;
                    tested += behind;
                }
                wrong += drawn.empty();
                behind = false;
            }
        }
        l->end();  // (one asked for and not drawn is forgotten)
    }
    g_drawnDepths = nullptr;
    printf("%d draws with another depth state than theirs, %d tested behind\n", wrong, tested);
    return wrong != 0 || tested < 1000;
}
// Port 2060 (Deko3DNextDrawIndirect): that one draw takes its numbers from the address, once, with what is bound for it as for any other; every other draw
// has its own, and none is left over for the next list. An address that is none, or not of a word, asks for nothing.
static int fromMemory() {
    int wrong = 0, taken = 0, left = 0;
    Rng r(17);
    World &w = *new World;
    w.build(r);
    // (some pipelines are not valid: their draws are left out, and what was asked for them with them)
    std::vector<DkGpuAddr> drawn;
    g_drawnFrom = &drawn;
    for (int k = 0; k < 3000; k++) {
        Deko3DCommandList *l = w.list[0].get(); RenderCommandList *q = l;
        base(w, l);
        DkGpuAddr want = 0;
        const Deko3DGraphicsPipeline *p = w.gp[0].get();
        q->setPipeline(p);
        for (int i = 0; i < 24; i++) {
            const uint32_t what = r() % 10;
            if (what < 2) q->setPipeline((p = w.gp[r() % w.gp.size()].get()));
            else if (what == 2) q->setFramebuffer(w.fb[r() % 2].get());
            else if (what < 5) Deko3DNextDrawIndirect(l, want = 0x40000000u + (r() % 4096) * 16);
            else if (what == 5) Deko3DNextDrawIndirect(l, r() % 2 ? 0 : 0x40000002u);
            else {
                drawn.clear();
                q->drawInstanced(3 + r() % 4, 1, 0, 0);
                mock::settle(true);
                wrong += p->valid ? drawn.size() != 1 || drawn[0] != want : !drawn.empty();
                taken += p->valid && want != 0, left += !p->valid && want != 0;
                want = 0;
            }
        }
        l->end();
    }
    g_drawnFrom = nullptr;
    printf("%d draws with other numbers than theirs, %d from memory, %d of these left out\n", wrong, taken, left);
    return wrong != 0 || taken < 1000 || left < 100;
}
int main(int argc, char **argv) {
    if (argc > 1 && !strcmp(argv[1], "indirect")) return fromMemory();
    if (argc > 1 && !strcmp(argv[1], "behind")) return testedBehind();
    if (argc > 1 && !strcmp(argv[1], "opaque")) return opaqueBlend();
    if (argc > 1 && !strcmp(argv[1], "cross")) { for (int s = atoi(argv[2]); s <= atoi(argv[3]); s++) cross(uint32_t(s)); fprintf(stderr, "%llu commands, %llu cache calls\n", (unsigned long long)mock::calls, (unsigned long long)g_cacheCalls); return 0; }
    const char *shortOf = getenv("PLUME_TEST_SHORT");  // port 2026: 1 with the spare blocks, 0 without
    g_short = shortOf; g_sparesOn = !shortOf || *shortOf != '0';
    const uint32_t first = argc > 1 ? uint32_t(atoi(argv[1])) : 1, last = argc > 2 ? uint32_t(atoi(argv[2])) : 200, steps = argc > 3 ? uint32_t(atoi(argv[3])) : 3000;
    mock::text = argc > 4;
    for (uint32_t s = first; s <= last; s++) { const uint64_t h = run(s, steps); printf("%s%u %016llx %016llx\n", mock::text ? "\n" : "", s, (unsigned long long)h, (unsigned long long)(g_own ? 0 : mock::memory)); }
    if (g_short) fprintf(stderr, "not made: %u whole blocks, %u small ones, %u cached, %u of the draws' data; ", g_refused[0], g_refused[1], g_refused[2], g_refused[3]);
    if (g_short && !(g_refused[0] && g_refused[1] && g_refused[2] && g_refused[3] && g_noMemory)) return 2;
    fprintf(stderr, "%llu commands (%llu written without a call)\n", (unsigned long long)mock::calls, (unsigned long long)mock::own);
    if (mock::replays) fprintf(stderr, "%zu target binds caught, %llu copied\n", mock::tapes.size(), (unsigned long long)mock::replays);
    if (!settledWell()) { fprintf(stderr, "a draw taken as settled was not\n"); return 1; }
}
