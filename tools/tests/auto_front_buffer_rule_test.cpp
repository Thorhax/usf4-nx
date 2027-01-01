// Port 951 (hydro-thunder-nx): d3d/auto_front_buffer_rule.h, renut_auto_front_buffer.
//  - a game that disables the automatic front buffer (every port so far) gets nothing, whatever the key and the size;
//  - a game that asks for one gets it (kMake) with the key on and an edge from 1 to 8192;
//  - the key off, an edge of 0 or one past the limit: kSkipped (the device goes on without one, as before the port).
// Every case is also a static_assert, so a syntax-only compile runs them.
//
// Build: clang++ -std=c++20 -O2 -static -I app/src tools/tests/auto_front_buffer_rule_test.cpp -o afb && ./afb
#include "renut_engine/gpu/d3d/auto_front_buffer_rule.h"

#include <cstdio>
#include <initializer_list>

using namespace renut::gpu::native;

static_assert(AutoFrontBufferRule(true, 1, 1280, 720) == AutoFrontBufferAction::kNone);
static_assert(AutoFrontBufferRule(false, 1, 1280, 720) == AutoFrontBufferAction::kNone);
static_assert(AutoFrontBufferRule(true, 1, 0, 0) == AutoFrontBufferAction::kNone);
static_assert(AutoFrontBufferRule(true, 0xFFFFFFFFu, 1280, 720) == AutoFrontBufferAction::kNone);
static_assert(AutoFrontBufferRule(true, 0, 1280, 720) == AutoFrontBufferAction::kMake);
static_assert(AutoFrontBufferRule(true, 0, 1, 1) == AutoFrontBufferAction::kMake);
static_assert(AutoFrontBufferRule(true, 0, kAutoFrontBufferMaxEdge, kAutoFrontBufferMaxEdge) == AutoFrontBufferAction::kMake);
static_assert(AutoFrontBufferRule(false, 0, 1280, 720) == AutoFrontBufferAction::kSkipped);
static_assert(AutoFrontBufferRule(true, 0, 0, 720) == AutoFrontBufferAction::kSkipped);
static_assert(AutoFrontBufferRule(true, 0, 1280, 0) == AutoFrontBufferAction::kSkipped);
static_assert(AutoFrontBufferRule(true, 0, kAutoFrontBufferMaxEdge + 1, 720) == AutoFrontBufferAction::kSkipped);
static_assert(AutoFrontBufferRule(true, 0, 1280, kAutoFrontBufferMaxEdge + 1) == AutoFrontBufferAction::kSkipped);
static_assert(AutoFrontBufferRule(true, 0, 0xFFFFFFFFu, 0xFFFFFFFFu) == AutoFrontBufferAction::kSkipped);

int main() {
  int failures = 0;
  auto check = [&](bool ok, const char *what) {
    if (!ok) {
      std::printf("FAIL: %s\n", what);
      ++failures;
    }
  };
  for (unsigned disabled : {0u, 1u})
    for (bool key : {false, true})
      for (unsigned w : {0u, 1u, 640u, 1280u, 8192u, 8193u})
        for (unsigned h : {0u, 1u, 720u, 8192u, 8193u}) {
          const auto a = AutoFrontBufferRule(key, disabled, w, h);
          const bool size_ok = w >= 1 && h >= 1 && w <= 8192 && h <= 8192;
          const auto expect = disabled ? AutoFrontBufferAction::kNone
                                       : (key && size_ok ? AutoFrontBufferAction::kMake : AutoFrontBufferAction::kSkipped);
          check(a == expect, "the rule over every combination");
        }
  std::printf(failures ? "auto_front_buffer_rule_test: %d FAILURE(S)\n" : "auto_front_buffer_rule_test: OK\n", failures);
  return failures ? 1 : 0;
}
