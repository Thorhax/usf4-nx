/**
 * Port 1681 (host code round 2, 2026-12-27): celt_short.cpp's counts.
 */
#pragma once

#include <rex/audio/sound_ways.h>

namespace rex::audio::celt_short {

// (Only for the report: where two threads decode at once, as rr6-nx's file readers may, a count can be lost.)
struct Counts {
  WayCount usual;   // packets decoded by celt_short.cpp
  WayCount others;  // packets left to the library: another length, silence, a lost one, ...
};
extern Counts g_counts;

}  // namespace rex::audio::celt_short
