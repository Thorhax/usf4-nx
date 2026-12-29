// tabletennis-nx (2026-12-27): the copies' door to the hand-written natives of hot/natives/ (one file each, tt_native_list.h).
// Included inside `namespace banjo::hand` at the end of banjo_hand_natives.h, after tabletennis_hand_natives.h.
//
// The natives themselves are compiled once, in cpu/tabletennis_natives.cpp: a copy that has one of them inlined asks the
// native with a call, so there is one body of each in the program, a profile names it, and it is built with its own options.
// All are `inexact` in hand.txt (they write nothing to their dead stack frame): they decline while the guard runs. What
// they are held against is the bench (tools/native_bench/README.md): real calls of a match and changed ones, every byte and
// register a caller can see. tabletennis_native_timing measures each against its machine copy inside one run.
namespace tt {
using NativeCall = bool(PPCContext& ctx, uint8_t* base);
#define TT_DECLARE(ID) NativeCall Call_##ID;
TT_NATIVES(TT_DECLARE)
#undef TT_DECLARE
}  // namespace tt

#define TT_DOOR(ID)                                                                                                   \
  namespace n_##ID {                                                                                                  \
  template <class S>                                                                                                  \
  [[gnu::always_inline]] inline bool Native(PPCContext& ctx, uint8_t* base, [[maybe_unused]] S& s) {                  \
    if (!tt::On(kN##ID) || !tt::Runs<S>()) [[unlikely]] return false;                                                 \
    return tt::Call_##ID(ctx, base);                                                                                  \
  }                                                                                                                   \
  }
TT_NATIVES(TT_DOOR)
#undef TT_DOOR
