// Port 1401 (host code round, 2026-12-27): when the setters' short way may name the drawing device (app/src/renut_engine/gpu/d3d/
// plain_device_rule.h): each condition alone takes it away, and ApartSlots gives what Device::Dirty asked before it.
// Build: clang++ -std=c++20 -O2 -I app/src tools/tests/plain_device_test.cpp && ./a.out (exit 0: all pass)
#include "renut_engine/gpu/d3d/plain_device_rule.h"

#include <cstdio>
#include <functional>

using namespace renut::gpu::native;

namespace {
int g_fail = 0;
void Check(bool ok, const char *what) {
  if (!ok) {
    std::printf("FAIL: %s\n", what);
    ++g_fail;
  }
}
struct Hot {  // SetterHot's fields the rule reads
  bool on = true, fixed_states = true, fixed_samplers = true, touch_compare = true, tags_apart = true;
  uint8_t round3 = 127;
  uint32_t dev_va = 0x40123400, dev_slot = 21;
  uint32_t chain_tags_apart_slot = 21, chain_prefetch_slot = ~0u, log_slot = ~0u;
};
}  // namespace

int main() {
  const auto word = [](const Hot &h, bool usual = true) { return PlainDeviceWord(h, usual, 16, 127); };
  const Hot good;
  Check(uint32_t(word(good)) == good.dev_va && SlotOfMark(uint32_t(word(good) >> 32)) == good.dev_slot, "the usual case");
  Check(uint32_t(word(good) >> 32) == 64 + 21 * 64, "the mark's place");
  Check(word(good, false) == kNoPlainDevice, "not usual");
  const std::function<void(Hot &)> off[] = {
      [](Hot &h) { h.on = false; },
      [](Hot &h) { h.fixed_states = false; },
      [](Hot &h) { h.fixed_samplers = false; },
      [](Hot &h) { h.touch_compare = false; },
      [](Hot &h) { h.tags_apart = false; },
      [](Hot &h) { h.round3 = 126; },
      [](Hot &h) { h.dev_va = 0; },
      [](Hot &h) { h.dev_va = ~0u; },
      [](Hot &h) { h.dev_slot = h.chain_tags_apart_slot = 3; },   // a recording device's slot
      [](Hot &h) { h.dev_slot = h.chain_tags_apart_slot = 32; },  // no slot
      [](Hot &h) { h.chain_tags_apart_slot = ~0u; },              // its tags go into the device
      [](Hot &h) { h.chain_prefetch_slot = h.dev_slot; },
      [](Hot &h) { h.log_slot = h.dev_slot; },
  };
  for (const auto &change : off) {
    Hot h = good;
    change(h);
    Check(word(h) == kNoPlainDevice, "a condition alone takes it away");
    Check(uint32_t(word(h)) != good.dev_va, "and no device is at its address");
  }
  // Device::Dirty's test before port 1401.
  for (const bool apart : {false, true})
    for (uint32_t chain : {~0u, 0u, 1u, 15u, 16u, 31u})
      for (uint32_t slot = 0; slot < 32; ++slot)
        Check(((ApartSlots(apart, chain, 16) >> slot) & 1) == uint32_t(apart && (slot - 1 < 15 || slot == chain)), "ApartSlots");
  if (!g_fail)
    std::printf("plain_device_test: all pass\n");
  return g_fail ? 1 : 0;
}
