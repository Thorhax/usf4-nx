// Port 1028 (nfsmw-nx, 2026-12-26): where an .opcm stream's Opus packets are (opus_pcm.cpp), from the table of their sizes.
// Test: tools/tests/opus_packet_table_test.cpp.
#pragma once

#include <cstddef>
#include <cstdint>
#include <vector>

namespace rex::filesystem::opus_table {

// A file with more streams than this has its tables read at each stream's first use: music has a handful, a voice bank had
// 3,253 (one card read each at the open: 2.9 s, and 9 MB of offsets for voices never played).
constexpr uint32_t kTablesAtOpen = 16;

constexpr bool TablesAtOpen(bool on_use, uint32_t streams) { return !on_use || streams <= kTablesAtOpen; }

// `sizes`: two bytes a packet, low byte first. `out` gets one entry more than there are packets, absolute in the file. False
// (`out` empty): the packets would not end inside the file.
inline bool Offsets(const std::vector<uint8_t>& sizes, uint64_t packets_offset, uint64_t file_size,
                    std::vector<uint64_t>* out) {
  const size_t packets = sizes.size() / 2;
  out->assign(packets + 1, packets_offset);
  uint64_t at = packets_offset;
  for (size_t k = 0; k < packets; ++k) {
    at += uint64_t(sizes[2 * k]) | (uint64_t(sizes[2 * k + 1]) << 8);
    (*out)[k + 1] = at;
  }
  if (packets_offset <= file_size && at - packets_offset <= file_size - packets_offset) return true;
  out->clear();
  return false;
}

}  // namespace rex::filesystem::opus_table
