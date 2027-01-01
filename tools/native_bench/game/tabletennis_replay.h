// tabletennis-nx (2026-12-27): recorded calls of the hand-written natives, replayed inside the game's own program before the game
// starts (tabletennis_replay.cpp): the Switch's code, which the PC bench (tools/native_bench) cannot run.
#pragma once

#include <cstdint>

struct PPCContext;

namespace banjo::hand::tt {

// Both are entered as the game's own functions are (rex::ppc::CallGuest: on the Switch the registers' address is in x27).
struct ReplayEntry {
  uint32_t id;
  void (*native)(PPCContext&, uint8_t*);  // g_replay_declined: it left the call to the copy
  void (*copy)(PPCContext&, uint8_t*);    // the machine copy, no native of the list anywhere under it
};
extern bool g_replay_declined;
extern bool g_replaying;  // the renderer's KickOff and BlockOnFence hooks do nothing then: the GPU is always done, as in the bench
const ReplayEntry* ReplayEntries(uint32_t& count);  // tabletennis_natives.cpp

// tabletennis_replay names a folder: every *.ttr in it is replayed, the results go to the log and to result.txt there, and the
// program ends. Empty (the default): nothing.
void ReplayIfAsked(uint8_t* base);

}  // namespace banjo::hand::tt
