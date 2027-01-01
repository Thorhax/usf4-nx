#!/usr/bin/env python3
"""Port 1885 (renut_direct_kick_here): a kick that ends no command list and finds none that waits leaves what it wrote of the upload memory to the next.

The program's own text of Video::KickLocked, SubmitPendingLocked, HandOffLocked, PublishAll (backend/video.cpp), RingCleaner::HandOver and the ring's
HandOff, HandOffBytes and Publish, over random frames: draws that write 0 to 6,000 bytes, a new chunk now and then, kicks with little and
with much behind them, a present. Each frame is run twice, with the leaving and without. Checked: whatever goes to the GPU, all that was written before its list
ended is clean by then; the same lists go to the GPU at the same kicks, with the same draws; fewer hand-offs; never 2 KB or more left.
Changed on purpose, four ways, it has to be noticed.
"""
import os, pathlib, re, shutil, subprocess, sys, tempfile

GPU = pathlib.Path(__file__).resolve().parents[2] / 'app/src/renut_engine/gpu'
CPP = r'''
#include <algorithm>
#include <atomic>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <functional>
#include <memory>
#include <random>
#include <vector>
#define PLUME_DEKO3D 1
struct World;
namespace plume {
struct RenderRange { uint64_t begin, end; RenderRange(uint64_t b, uint64_t e) : begin(b), end(e) {} };
struct RenderBuffer { std::vector<uint8_t> dirty; void unmap(int, const RenderRange *r) { for (uint64_t k = r->begin / 64; k * 64 < r->end; ++k) dirty[k] = 0; } };
struct RenderCommandFence {};
struct Need { std::vector<uint64_t> to; uint32_t draws = 0; };
struct RenderCommandList { Need need; bool open = false; void end() { open = false; } };
struct Queue;
int Deko3DCopyFence(RenderCommandFence *) { return 1; }
}
struct Ring {
  struct Chunk { std::unique_ptr<plume::RenderBuffer> buffer; uint64_t written = 256, published = 256; };
  struct Range { plume::RenderBuffer *buffer; uint64_t begin, end; };
  std::vector<Chunk> chunks_; size_t current_ = 0; bool host_cached_ = true;
  static constexpr uint64_t kSize = 1 << 20;
  void Grow() { if (current_ + 1 >= chunks_.size()) { chunks_.push_back({std::make_unique<plume::RenderBuffer>()}); chunks_.back().buffer->dirty.resize(kSize / 64); } if (chunks_.size() > 1) ++current_; }
  void Write(uint64_t n) { if (!n) return; if (chunks_.empty()) Grow(); if (chunks_[current_].written + n + 256 > kSize) Grow();
    Chunk &c = chunks_[current_]; const uint64_t at = (c.written + 63) & ~63ull; for (uint64_t k = at / 64; k * 64 < at + n; ++k) c.buffer->dirty[k] = 1; c.written = at + n; }
  void Reset() { current_ = 0; for (Chunk &c : chunks_) { c.written = c.published = 256; } }
  void HandOff(std::vector<Range> &out);
  void Publish();
  @BYTES@
};
using UploadRing = Ring;
struct Fence {};
namespace plume { struct Queue {
  std::unique_ptr<RenderCommandList> createCommandList() { return std::make_unique<RenderCommandList>(); }
  void executeCommandLists(const RenderCommandList *const *lists, uint32_t n, void *, int, void *, int, RenderCommandFence *);
}; struct Device { std::unique_ptr<RenderCommandFence> createCommandFence() { return std::make_unique<RenderCommandFence>(); } }; }
constexpr uint32_t kFramesInFlight = 2;
struct VideoState {
  static constexpr uint32_t kKickLists = 6;
  bool list_open = false; uint32_t frame = 0, list_draws = 0, frame_draws = 0, last_frame_draws = 0;
  uint32_t kick_lists_used[2] = {}; std::unique_ptr<plume::RenderCommandList> kick_lists[2][kKickLists], command_lists[2];
  plume::RenderCommandList *slot_list[2] = {}, *pending_list = nullptr, *command_list = nullptr; uint64_t pending_ticket = 0;
  Ring uploads[2]; std::unique_ptr<plume::Queue> queue = std::make_unique<plume::Queue>(); std::unique_ptr<plume::Device> device = std::make_unique<plume::Device>();
};
VideoState *g_s; VideoState &State() { return *g_s; }
bool IsDeko3D() { return true; }
int g_keys = 0;  // 1: the latency trim, 2: eager, 4: not progressive, 8: no kick submits, 16: no cleaner, 32: PublishAll as before
uint64_t g_hand_offs = 0; bool g_fault = false; std::vector<uint32_t> g_trace; uint32_t g_kick = 0;
void No(const char *what) { if (!g_fault) std::printf("FAIL: %s\n", what); g_fault = true; }
namespace banjo::renut_gpu {
std::atomic<int> g_ab_off{0}; int g_ab_off_plain = 0;
bool EagerKicksOn() { return g_keys & 2; } bool ProgressiveSubmitOn() { return !(g_keys & 4); } bool KickSubmitOn() { return !(g_keys & 8); } bool LatencyTrimOn() { return g_keys & 1; }
void NoteWorkloadSubmit() {} void CountKickSubmit(int) {} void CountRingPublished(uint64_t) {}
namespace record { void Drain() {} void Hand() {} template <class F> uint64_t StageCall(F, void *, size_t) { return 1; } }
}
namespace render_thread { void KickCopiesWait(uint64_t) {} uint64_t KickCopiesLastTicket() { return 0; } }
void plume::Queue::executeCommandLists(const RenderCommandList *const *lists, uint32_t n, void *, int, void *, int, RenderCommandFence *) {
  for (uint32_t k = 0; k < n; ++k) {
    g_trace.push_back(g_kick); g_trace.push_back(lists[k]->need.draws);
    const Ring &r = State().uploads[State().frame];
    for (size_t c = 0; c < lists[k]->need.to.size(); ++c)
      for (uint64_t l = 4; l * 64 < lists[k]->need.to[c]; ++l) if (r.chunks_[c].buffer->dirty[l]) return No("the GPU reads what is not clean yet");
  }
}
#define REXCVAR_GET(name) (name)
bool deadpool_publish_all_direct = true;
template <class F> bool LatchedSwitch(std::atomic<int8_t> &, F &&) { return !(g_keys & 32); }
namespace detail {
constexpr uint32_t kKickSubmitDraws = 200, kKickListsAFrame = 3, kEagerKickDraws = 100;
uint32_t PieceDraws(const VideoState &s) { return std::max(40u, s.last_frame_draws / 4); }
bool UseRingCleaner() { return !(g_keys & 16); }
struct RingCleaner {
  static RingCleaner &Instance() { static RingCleaner c; return c; }
  std::atomic<int32_t> jobs_{0}; uint64_t last_ticket_ = 0;
  std::vector<std::pair<uint64_t, UploadRing::Range>> queue_;
  static void Clean(const UploadRing::Range &r) { const plume::RenderRange range(r.begin, r.end); r.buffer->unmap(0, &range); }
  uint64_t Enqueue(const std::vector<UploadRing::Range> &ranges) { if (ranges.empty()) return jobs_ ? last_ticket_ : 0; for (auto &r : ranges) queue_.push_back({++last_ticket_, r}), ++jobs_; return last_ticket_; }
  void Some() { if (!queue_.empty()) { Clean(queue_.front().second); queue_.erase(queue_.begin()); --jobs_; } }
  void Wait(uint64_t ticket) { while (ticket && !queue_.empty() && queue_.front().first <= ticket) Some(); }
  static constexpr uint64_t kCleanHere = @HERE@;
  @HANDOVER@
};
struct LatencyTrim { uint32_t kick_submits[2] = {}; std::unique_ptr<plume::RenderCommandFence> kick_fences[2][VideoState::kKickLists]; int last_kick[2] = {}; bool sent[2] = {}; } g_trim;
void FirstGpuWorkLocked(uint32_t cur) { g_trim.sent[cur] = true; }
void NoteGpuDoneSeenLocked(uint32_t, bool) {} bool ReadbackEarlyOn() { return false; } void PublishReadbacksEarlyLocked(VideoState &) {}
void EndListTiming(VideoState &, bool) {} bool StageKickSubmitOn(VideoState &) { return false; } int StageKickCall = 0; uint64_t g_last_kick_call = 0;
struct StageKickArgs { plume::Queue *q; plume::RenderCommandList *l; uint64_t a, b; };
void Note(plume::RenderCommandList *l) { l->need.to.clear(); for (auto &c : State().uploads[State().frame].chunks_) l->need.to.push_back(c.written); l->need.draws = State().list_draws; }
void BeginListLocked(VideoState &s, plume::RenderCommandList *l) { l->open = true; s.command_list = l; s.list_open = true; s.list_draws = 0; }
@HANDOFF@
}
void UploadRing::Publish() @PUBLISH@
void UploadRing::HandOff(std::vector<Range> &out) @RINGHANDOFF@
@PENDING@
struct Video { static void KickLocked(bool leaves = false); };
@KICK@
std::vector<uint32_t> Run(uint32_t seed, bool leaves, uint64_t &hand_offs) {
  VideoState s; g_s = &s; g_trace.clear(); g_kick = 0; g_hand_offs = 0; std::minstd_rand r(seed); detail::g_trim = {};
  detail::RingCleaner::Instance().Wait(~0ull);
  s.command_lists[0] = s.queue->createCommandList(); s.command_lists[1] = s.queue->createCommandList();
  detail::RingCleaner &cleaner = detail::RingCleaner::Instance();
  uint32_t mode = seed;  // (what the cleaner's thread does is no part of the frame's own numbers)
  for (int f = 0; f < 12 && !g_fault; ++f) {
    const uint32_t cur = s.frame; Ring &ring = s.uploads[cur];
    ring.Reset(); s.kick_lists_used[cur] = 0; s.slot_list[cur] = nullptr; detail::g_trim.sent[cur] = false; detail::g_trim.kick_submits[cur] = 0;
    detail::BeginListLocked(s, s.command_lists[cur].get());
    const uint32_t kicks = r() % 14;
    for (uint32_t k = 0; k <= kicks; ++k) {
      const uint32_t draws = r() % 5 ? r() % 30 : r() % 300, big = r() % 4;
      for (uint32_t d = 0; d < draws; ++d) { ring.Write(big ? r() % 60 : r() % 6000); ++s.list_draws; ++s.frame_draws; }
      detail::Note(s.command_list);
      if (k == kicks) break;
      ++g_kick;
      Video::KickLocked(leaves);
      if (s.command_list->need.to.empty()) detail::Note(s.command_list);
      if (!(g_keys & 16) && ring.HandOffBytes() >= 2048) No("2 KB or more left at a kick");
      if ((mode = mode * 1103515245u + 12345u) >> 16 & 1) cleaner.Some();
    }
    ++g_kick;
    plume::RenderCommandList *current = detail::SlotList(s, cur); current->end(); s.list_open = false;
    detail::Note(current);
    detail::PublishAll(s, cur);
    const plume::RenderCommandList *lists[] = {s.pending_list ? s.pending_list : current, current};
    const uint32_t count = s.pending_list ? 2 : 1; s.pending_list = nullptr;
    s.queue->executeCommandLists(lists, count, nullptr, 0, nullptr, 0, nullptr);
    s.last_frame_draws = s.frame_draws; s.frame_draws = 0; s.frame = (cur + 1) % 2;
  }
  hand_offs += g_hand_offs;
  return g_trace;
}
int main() {
  uint64_t with = 0, without = 0, submits = 0;
  for (uint32_t seed = 1; seed <= 6000 && !g_fault; ++seed) {
    g_keys = seed % 3 ? int(seed % 2) : int(seed * 7 % 64);
    const auto a = Run(seed, false, without), b = Run(seed, true, with);
    if (!g_fault && a != b) No("other lists, or at other kicks");
    submits += a.size() / 2;
  }
  if (!g_fault && with * 10 > without * 9) No("not fewer hand-offs");
  std::printf("%s: %llu lists sent, %llu hand-offs without, %llu with\n", g_fault ? "FAIL" : "ok", (unsigned long long)submits, (unsigned long long)without, (unsigned long long)with);
  return g_fault;
}
'''


def piece(text, start, end='\n}\n'):
    i = text.index(start)
    return text[i:text.index(end, i) + len(end)]


def block(text, start):
    """From the { of the function that begins at 'start' to its }."""
    s = piece(text, start)
    return s[s.index('{\n'):]


def main():
    cxx = os.environ.get('CXX') or shutil.which('clang++') or shutil.which('g++')
    if not cxx:
        print('SKIP: no host C++ compiler')
        return 0
    video = (GPU / 'backend/video.cpp').read_text(encoding='utf-8')
    ring = (GPU / 'render/upload_ring.cpp').read_text(encoding='utf-8')
    head = (GPU / 'render/upload_ring.h').read_text(encoding='utf-8')
    hand_off = piece(video, 'constinit std::vector<UploadRing::Range> g_hand_off;') + piece(video, 'void PublishAll(VideoState &s, uint32_t slot) {') + \
        piece(video, 'plume::RenderCommandList *SlotList(VideoState &s, uint32_t slot) {')
    parts = {
        'BYTES': piece(head, '  uint64_t HandOffBytes() const {', '\n  }\n'),
        'HERE': re.search(r'kCleanHere = (\d+);', video)[1],
        'HANDOVER': piece(video, '  uint64_t HandOver(const std::vector<UploadRing::Range> &ranges) {', '\n  }\n'),
        'HANDOFF': hand_off.replace('  s.uploads[slot].HandOff(g_hand_off);\n', '  s.uploads[slot].HandOff(g_hand_off);\n  ++g_hand_offs;\n', 1),
        'PUBLISH': block(ring, 'void UploadRing::Publish() {'),
        'RINGHANDOFF': block(ring, 'void UploadRing::HandOff(std::vector<Range> &out) {'),
        'PENDING': piece(video, '[[gnu::noinline]] static void SubmitPendingLocked(VideoState &s, uint32_t cur, bool fenced) {'),
        'KICK': piece(video, 'void Video::KickLocked(bool leaves) {'),
    }
    program = CPP
    for k, v in parts.items():
        assert '@%s@' % k in program, k
        program = program.replace('@%s@' % k, v)
    leave = 'if (leaves && !ends && !s.pending_list && s.uploads[cur].HandOffBytes() < detail::kLeftAtKick) [[likely]]'
    assert program.count(leave) == 1
    mutants = [(leave, leave.replace('!ends && ', '')), (leave, leave.replace('!s.pending_list && ', '')), (leave, leave.replace('kLeftAtKick', 'kLeftAtKick * 4')),
               ('    ticket = detail::HandOffLocked(s, cur);\n', '    ticket = 0;\n')]
    bad = 0
    with tempfile.TemporaryDirectory() as d:
        for n, (a, b) in enumerate([('', '')] + mutants):
            assert not a or program.count(a) == 1, a
            src, exe = os.path.join(d, 't%d.cpp' % n), os.path.join(d, 't%d.exe' % n)
            open(src, 'w', encoding='utf-8').write(program.replace(a, b) if a else program)
            r = subprocess.run([cxx, '-std=c++20', '-O1', '-w', '-o', exe, src] + (['-static'] if os.name == 'nt' else []), capture_output=True, text=True)
            if r.returncode:
                print(r.stderr[:4000])
                return 1
            p = subprocess.run([exe], capture_output=True, text=True, timeout=110)
            print('%s%s' % ('changed on purpose, %d: ' % n if n else '', p.stdout.strip().split('\n')[0]))
            bad += (p.returncode != 0) != (n != 0)
    print('FAIL' if bad else 'all passed')
    return bad != 0


if __name__ == '__main__':
    sys.exit(main())
