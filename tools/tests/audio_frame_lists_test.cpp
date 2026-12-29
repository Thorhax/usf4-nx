// Test of sdk/include/rex/audio/frame_lists.h (port 1473) as SwitchAudioDriver uses it, against the std::queue and std::stack that were
// there: the same frames in the same order, the same count, every frame in exactly one place, nothing without end.
//   clang++ -std=c++20 -O2 -I sdk/include -o t tools/tests/audio_frame_lists_test.cpp && ./t
#include <algorithm>
#include <cstdio>
#include <memory>
#include <queue>
#include <random>
#include <vector>

#include <rex/audio/frame_lists.h>

struct Frame {
  Frame* next;
  uint32_t content;
  int seen = 0;
};

int main() {
  size_t buffers = 0, wrong = 0;
  for (uint32_t seed = 0; seed < 400; ++seed) {
    std::mt19937 r(seed);
    rex::audio::FrameLists<Frame> lists;
    std::vector<std::unique_ptr<Frame>> made;
    std::queue<uint32_t> model;
    uint32_t serial = 0;
    size_t most_queued = 0;
    const uint32_t cushion = 2 + r() % 31;  // audio_switch_frames_in_queue: 2 to 32
    const uint32_t late = 2 + r() % 30;
    const auto submit = [&] {
      Frame* frame = lists.spare();
      if (!frame) {
        made.push_back(std::make_unique<Frame>());
        frame = made.back().get();
      }
      frame->content = ++serial;
      lists.Queue(frame);
      model.push(serial);
      most_queued = std::max(most_queued, model.size());
    };
    for (int b = 0; b < 600; ++b, ++buffers) {
      if (r() % late) {
        for (int i = 0; i < 4 && lists.queued() <= cushion; ++i) submit();
        if (lists.queued() < 2) submit();
      }
      if (r() % 40 == 0) {  // DropOldestFrame
        if (lists.Drop() != !model.empty()) ++wrong;
        if (!model.empty()) model.pop();
      }
      uint32_t ahead = 0;  // port 1680: the frames asked for ahead are the first ones queued, in order, four at most
      lists.Look(4, [&](const Frame& frame) {
        if (model.empty() || frame.content != model.front() + ahead) ++wrong;
        ++ahead;
      });
      if (ahead != std::min<size_t>(4, model.size())) ++wrong;
      for (uint32_t frame = 0; frame < 4; ++frame) {
        if (r() % 50 == 0) submit();  // the game delivers while a buffer is mixed
        if (!lists.any_taken()) lists.Take(4 - frame);
        if (!lists.any_taken()) {
          if (!model.empty()) ++wrong;
          continue;
        }
        const Frame* const got = lists.NextTaken();
        if (model.empty() || got->content != model.front()) ++wrong;
        if (!model.empty()) model.pop();
        if (const Frame* const next = lists.next_taken(); next && (model.empty() || next->content != model.front())) ++wrong;  // port 1680
      }
      if (lists.any_taken()) ++wrong;  // a buffer uses up what it takes
      if (lists.any_mixed()) lists.Return();
      if (lists.queued() != model.size()) ++wrong;
      if (wrong) break;
    }
    // (six more than were ever queued: four on their way through a buffer, the spare one, and one)
    if (made.size() > most_queued + 6) ++wrong;
    size_t cleared = 0;
    lists.Clear([&](Frame* frame) {
      ++cleared;
      if (++frame->seen != 1) ++wrong;
    });
    if (cleared != made.size()) ++wrong;
    if (wrong) {
      std::printf("seed %u: wrong\n", seed);
      break;
    }
  }
  std::printf("%zu buffers, %zu wrong\n", buffers, wrong);
  return wrong ? 1 : 0;
}
