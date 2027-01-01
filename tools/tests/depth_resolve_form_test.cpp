// Port 1531 (app/src/renut_engine/gpu/render/depth_resolve_form.h): the form of a depth resolve, over every set of pipelines and
// wishes, against what ResolveDepth asked before (the reference below), and what must hold of any answer.
//   clang++ -std=c++20 -I app/src tools/tests/depth_resolve_form_test.cpp -o t && ./t
#include <cstdio>

#include "renut_engine/gpu/render/depth_resolve_form.h"

using namespace renut::gpu;

int main() {
  int wrong = 0, asked = 0;
  for (int i = 0; i < 128; ++i) {
    const bool words = i & 1, on = i & 2, one_on = i & 4, slice = i & 8;
    const DepthResolveHas has{(i & 16) != 0, (i & 32) != 0, (i & 64) != 0};
    // The code before it, for a single-sampled source (its one-target form had no switch but the pipeline: 'one_on').
    const bool w = words || !has.masked;
    const bool one = !w && has.float_only && has.one_target && one_on && on && !slice;
    const DepthResolveForm before = one                             ? DepthResolveForm::FloatAlone
                                    : !w && has.float_only && on ? DepthResolveForm::Float
                                    : w                            ? DepthResolveForm::Words
                                                                   : DepthResolveForm::Masked;
    const DepthResolveForm now = DepthResolveFormOf(words, has, on, one_on, slice);
    ++asked;
    bool ok = now == before;
    ok &= !words || now == DepthResolveForm::Words;                          // read words are always written
    ok &= now != DepthResolveForm::Masked || has.masked;                     // only pipelines that were made
    ok &= now != DepthResolveForm::Float || has.float_only;
    ok &= now != DepthResolveForm::FloatAlone || (has.one_target && !slice);  // a layer's framebuffer has two targets
    if (!ok) {
      ++wrong;
      std::printf("WRONG: case %d gives %d, before %d\n", i, int(now), int(before));
    }
  }
  std::printf("depth_resolve_form_test: %s (%d cases)\n", wrong ? "WRONG" : "all ok", asked);
  return wrong != 0;
}
