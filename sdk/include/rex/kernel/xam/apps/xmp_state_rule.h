// Port 1031 (burnout-nx, 2026-12-26): what a pause or a continue of the title's music does. Burnout Revenge calls XMPContinue
// every frame on some screens and starts its next song at each XN_XMP_STATECHANGED that says idle: a call that changes nothing
// says nothing. Pure: tools/tests/xmp_state_rule_test.cpp.
#pragma once

#include <cstdint>

namespace rex::kernel::xam::apps {

enum class XmpState : uint32_t { kIdle = 0, kPlaying = 1, kPaused = 2 };

struct XmpChange {
  XmpState state;
  bool notify;
};

// pause: XMPPause, else XMPContinue. on_change (xmp_notify_on_change): false, every call is told, as before.
constexpr XmpChange PauseOrContinue(XmpState now, bool pause, bool on_change) {
  const XmpState from = pause ? XmpState::kPlaying : XmpState::kPaused;
  const XmpState to = pause ? XmpState::kPaused : XmpState::kPlaying;
  return {now == from ? to : now, now == from || !on_change};
}

}  // namespace rex::kernel::xam::apps
