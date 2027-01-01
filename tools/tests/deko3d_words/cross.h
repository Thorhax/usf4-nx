// Every ordered triple of operations on a fresh list: base state, a draw, a, a draw, b, c, a draw (and a dispatch every fourth), end, submit.
// (hardware check of ports 1450-1453: first draw after a new list, a clear, a shader or target change, an index buffer change, every layout.)
static std::vector<std::pair<std::string, std::function<void(World &, Deko3DCommandList *)>>> crossOps(World &w) {
    std::vector<std::pair<std::string, std::function<void(World &, Deko3DCommandList *)>>> ops;
    const auto add = [&](std::string n, auto f) { ops.push_back({std::move(n), f}); };
    using L = Deko3DCommandList *; using C = RenderCommandList *;
    for (int i : {0, 1, 2, 3, 5, 8}) add("pipe" + std::to_string(i), [i](World &w, L l) { C(l)->setPipeline(w.gp[i].get()); });
    add("pipeInvalid", [](World &w, L l) { for (auto &p : w.gp) if (!p->valid) return C(l)->setPipeline(p.get()); });
    add("compute", [](World &w, L l) { C(l)->setPipeline(w.cp[1].get()); C(l)->dispatch(2, 1, 1); });
    for (int i : {0, 1, 4}) add("target" + std::to_string(i), [i](World &w, L l) { C(l)->setFramebuffer(w.fb[i].get()); });
    add("targetNone", [](World &, L l) { C(l)->setFramebuffer(nullptr); });
    add("index", [](World &w, L l) { RenderIndexBufferView v; v.buffer = RenderBufferReference(w.buf[1].get(), 128); v.format = RenderFormat::R32_UINT; C(l)->setIndexBuffer(&v); });
    add("index2", [](World &w, L l) { RenderIndexBufferView v; v.buffer = RenderBufferReference(w.buf[2].get(), 64); v.format = RenderFormat::R16_UINT; C(l)->setIndexBuffer(&v); });
    add("vertex", [](World &w, L l) { RenderVertexBufferView v[2]; RenderInputSlot s[2]; for (int i = 0; i < 2; i++) { v[i].buffer = RenderBufferReference(w.buf[i + 1].get(), 256); v[i].size = 4096; s[i].index = i; s[i].stride = 16; } C(l)->setVertexBuffers(0, v, 2, s); });
    add("clearC", [](World &, L l) { if (l->framebuffer && l->framebuffer->colorCount) C(l)->clearColor(0, RenderColor(1, 0, 0, 1), nullptr, 0); });
    add("clearD", [](World &, L l) { if (l->framebuffer && l->framebuffer->hasDepth) C(l)->clearDepthStencil(true, true, 1.0f, 0, nullptr, 0); });
    add("clearRect", [](World &, L l) { const RenderRect q(8, 8, 64, 64); if (l->framebuffer && l->framebuffer->colorCount) C(l)->clearColor(0, RenderColor(0, 0, 0, 1), &q, 1); });
    for (int i : {0, 1}) add("set" + std::to_string(i), [i](World &w, L l) { C(l)->setGraphicsDescriptorSet(w.set[i].get(), i); });
    add("setDyn", [](World &w, L l) { const uint32_t d[2] = {256, 512}; C(l)->setGraphicsDescriptorSetDynamic(w.set[2].get(), 1, d, 2); });
    add("uniform", [](World &w, L l) { Deko3DBindUniform(l, 2, w.buf[0]->gpu + 256, 512); });
    add("storage", [](World &, L l) { Deko3DBindStorage(l, 3, 0x8000, 256); });
    add("uniform2", [](World &w, L l) { Deko3DBindUniform(l, 2, w.buf[1]->gpu + 512, 512); });
    add("storage2", [](World &, L l) { Deko3DBindStorage(l, 3, 0x9000, 256); });
    for (int i = 0; i < 4; i++) add("layout" + std::to_string(i), [i](World &w, L l) {
        const RenderTextureLayout to[] = {RenderTextureLayout::SHADER_READ, RenderTextureLayout::COPY_SOURCE, RenderTextureLayout::COLOR_WRITE, RenderTextureLayout::DEPTH_READ};
        RenderTextureBarrier b; b.texture = l->framebuffer && l->framebuffer->colorCount && l->framebuffer->colorTextures[0] ? const_cast<Deko3DTexture *>(l->framebuffer->colorTextures[0]) : w.tex[8].get(); b.layout = to[i];
        C(l)->barriers(RenderBarrierStage::GRAPHICS, nullptr, 0, &b, 1); });
    add("descriptor", [](World &w, L) { w.dev->descriptorEpoch++; });
    add("code", [](World &w, L) { w.dev->codeEpoch++; });
    add("shared", [](World &w, L l) { w.shared[3] ^= 5; Deko3DSharedLinesWritten(l, 1u); });
    add("sharedOther", [](World &w, L l) { Deko3DSetSharedWords(l, w.shared, 300); });
    // A set made with few images that got more (Deko3DApplyImageTrack's growth: both tables of one size).
    add("grown", [](World &w, L l) { auto &s = *w.set[0]; const size_t n = s.imageTextures.size() < 60 ? 60 : 40; s.imageTextures.resize(n, nullptr); s.imageSizes.resize(n); if (n == 60) { s.imageTextures[39] = w.tex[7].get(); s.imageSizes[39] = {77, 33, 1}; } giveNames(s); w.dev->descriptorEpoch++; });
    add("copy", [](World &w, L l) { C(l)->copyBufferRegion(RenderBufferReference(w.buf[1].get(), 64), RenderBufferReference(w.buf[2].get(), 0), 256); });
    add("copyTex", [](World &w, L l) { C(l)->copyTexture(w.tex[8].get(), w.tex[9].get()); });
    add("resolve", [](World &w, L l) { C(l)->resolveTexture(w.tex[10].get(), w.tex[11].get()); });
    add("viewport", [](World &, L l) { const RenderViewport v(0.0f, 0.0f, 640.0f, 360.0f, 0.0f, 1.0f); C(l)->setViewports(&v, 1); });
    add("scissor", [](World &, L l) { const RenderRect q(1, 2, 300, 200); C(l)->setScissors(&q, 1); });
    add("push", [](World &, L l) { const uint32_t v[4] = {1, 2, 3, 4}; C(l)->setGraphicsPushConstants(0, v, 0, 16); });
    add("discard", [](World &, L l) { Deko3DDiscardNextDraw(l); });
    add("primitive", [](World &, L l) { Deko3DSetNextPrimitive(l, uint32_t(DkPrimitive_LineStrip)); });
    add("condDraw", [](World &, L l) { if (l->framebuffer) Deko3DCondDrawNext(l, l->framebuffer->hasDepth ? l->framebuffer->depthTexture : l->framebuffer->colorTextures[0]); });
    add("condOver", [](World &w, L l) { Deko3DCondDrawOverwritten(l, w.tex[1].get()); });
    add("bufferWait", [](World &, L l) { Deko3DBufferWait(l, uint32_t(DkInvalidateFlags_Image), true); });
    add("stencil", [](World &, L l) { C(l)->setStencilReference(9); });
    add("bias", [](World &, L l) { C(l)->setDepthBias(1.0f, 0, 2.0f); });
    add("time", [](World &w, L l) { C(l)->writeTimestamp(w.pool.get(), 3); });
    (void)w; return ops;
}
static void base(World &w, Deko3DCommandList *l) {
    RenderCommandList *c = l; c->begin(); c->setGraphicsPipelineLayout(&w.layout[0]); c->setComputePipelineLayout(&w.layout[1]);
    c->setFramebuffer(w.fb[1].get()); c->setPipeline(w.gp[0].get()); Deko3DSetSharedWords(l, w.shared, 2048);
    RenderIndexBufferView v; v.buffer = RenderBufferReference(w.buf[0].get(), 0); v.format = RenderFormat::R16_UINT; c->setIndexBuffer(&v); c->setGraphicsDescriptorSet(w.set[0].get(), 0);
}
static void finish(World &w, uint32_t &at) {
    RenderCommandList *c = w.list[at].get(); c->end(); const RenderCommandList *subs[1] = {c}; w.queue->executeCommandLists(subs, 1, nullptr, 0, nullptr, 0, nullptr); at ^= 1; w.marks();
}
static void cross(uint32_t seed) {
    Rng r(seed); World *w = new World; w->build(r); g_sampleMode = 1; g_own = true; options(r, seed % 3); renumber(*w); mock::hash = 14695981039346656037ull;
    g_deko3dCounts = true; Deko3DSetVertexBufferDedupe(true); Deko3DSetTextureSkip(true); Deko3DSetMarkPrefetch(false); PLUME_SET_ABLATE(0u); PLUME_SET_TRACE(false);
    uint32_t at = 0; const auto ops = crossOps(*w); const size_t n = ops.size();
    for (size_t a = 0; a < n; a++) {
        for (size_t b = 0; b < n; b++) for (size_t c = 0; c < n; c++) {
            Deko3DCommandList *l = w->list[at].get(); RenderCommandList *q = l; base(*w, l);
            if ((a + b + c) % 2) q->drawIndexedInstanced(6, 1, 0, 0, 0);
            ops[a].second(*w, l); if ((a + b) % 3) q->drawIndexedInstanced(9, 1, 3, 1, 0); else q->drawInstanced(3, 1, 0, 0);
            ops[b].second(*w, l); ops[c].second(*w, l); q->drawIndexedInstanced(12, 1, 0, 0, 0); q->drawInstanced(4, 1, 0, 0);
            finish(*w, at);
        }
        printf("cross %u %s %016llx\n", seed, ops[a].first.c_str(), (unsigned long long)mock::hash);
    }
    // Every pair of layouts, every stage, on a colour, a depth and a plain texture that the draw before wrote or sampled.
    const RenderTextureLayout ls[] = {RenderTextureLayout::UNKNOWN, RenderTextureLayout::GENERAL, RenderTextureLayout::SHADER_READ, RenderTextureLayout::COLOR_WRITE, RenderTextureLayout::DEPTH_WRITE, RenderTextureLayout::DEPTH_READ, RenderTextureLayout::COPY_SOURCE, RenderTextureLayout::COPY_DEST, RenderTextureLayout::RESOLVE_SOURCE, RenderTextureLayout::RESOLVE_DEST, RenderTextureLayout::PRESENT};
    const RenderBarrierStages st[] = {RenderBarrierStage::NONE, RenderBarrierStage::GRAPHICS, RenderBarrierStage::COMPUTE, RenderBarrierStage::COPY, RenderBarrierStage::ALL, RenderBarrierStage::GRAPHICS | RenderBarrierStage::COPY, RenderBarrierStage::GRAPHICS | RenderBarrierStage::COMPUTE};
    for (const auto stage : st) for (const auto x : ls) for (const auto y : ls) for (uint32_t kind = 0; kind < 12; kind++) {
        Deko3DCommandList *l = w->list[at].get(); RenderCommandList *q = l; base(*w, l); const Deko3DFramebuffer *f = w->fb[1 + kind % 4].get();
        q->setFramebuffer(f); if (kind & 1) q->drawIndexedInstanced(6, 1, 0, 0, 0);
        RenderTextureBarrier tb[3]; tb[0].texture = f->colorCount ? const_cast<Deko3DTexture *>(f->colorTextures[0]) : w->tex[6].get(); tb[0].layout = x; tb[1].texture = f->hasDepth ? const_cast<Deko3DTexture *>(f->depthTexture) : w->tex[2].get(); tb[1].layout = y; tb[2].texture = w->tex[15 + kind % 8].get(); tb[2].layout = x;
        RenderBufferBarrier bb; bb.buffer = w->buf[1].get();
        q->barriers(stage, &bb, kind == 5 || kind == 10, tb, 1 + kind % 3); q->drawIndexedInstanced(6, 1, 0, 0, 0);
        std::swap(tb[0].layout, tb[1].layout); q->barriers(stage, nullptr, 0, tb, 2); if (kind & 2) q->setFramebuffer(w->fb[0].get()); q->drawInstanced(3, 1, 0, 0); finish(*w, at);
    }
    printf("layouts %u %016llx\n", seed, (unsigned long long)mock::hash);
}
