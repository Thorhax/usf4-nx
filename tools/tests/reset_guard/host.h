#pragma once
#include <cstdint>
#include <cstdio>
#include <cstddef>
// Test memory: cards at 0..1 MB, 4 MB of physical memory seen through the views, 1 MB of heap at 0x40000000.
constexpr size_t kPhys = 0x400000, kHeap = 0x100000, kAll = 0x100000 + kPhys + kHeap;
inline size_t RgHost(uint32_t ea) {
  if (ea >= 0xA0000000u) return 0x100000 + ((ea & 0x1FFFFFFFu) + (ea >= 0xE0000000u ? 0x1000u : 0u));
  if (ea >= 0x7F000000u && ea < 0x80000000u) return 0x100000 + (ea - 0x7F000000u);
  return 0x100000 + kPhys + (ea - 0x40000000u);
}
#define REX_RG_HOST(ea) RgHost(ea)
#define REX_RG_LOG(...) ((void)0)
