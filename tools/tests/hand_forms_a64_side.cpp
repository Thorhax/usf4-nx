// Port 1861 (2026-12-28): the hand natives' forms as the console's compiler makes them, for hand_forms_a64_test.py: each native's older form, the one that
// runs and the reference path under names of their own.
#define REX_GUEST_TU 1
#include "renut_pch.h"
#include "cpu/banjo_hot_guest.h"
#include <algorithm>
#include <atomic>
#include <cmath>
#include <cstddef>
#include <cstring>
#include <string>
#include <utility>
#include <fmt/format.h>
#include <rex/cvar.h>
#include <rex/latched_switch.h>
#include <rex/logging.h>
#include <rex/ppc/fma_single.h>
#include "me/me_verify.h"
#include "cpu/hot/banjo_hand_natives.h"

#define SIDE extern "C" [[gnu::used, gnu::noinline]]
namespace chain = banjo::hand::n_82277E70;
static chain::Entry ChainEntry(const PPCContext& ctx) { return {ctx.r3, ctx.r1, ctx.f11, ctx.f12, ctx.f13, ctx.lr}; }
SIDE uint64_t chain_old(PPCContext& ctx, uint8_t* base) { return chain::Registers<false>(ctx, base, ChainEntry(ctx)); }
SIDE uint64_t chain_new(PPCContext& ctx, uint8_t* base) { return chain::Runs(ctx, base, ChainEntry(ctx)); }
SIDE uint64_t chain_live_f() { return ::banjo::hand::HandLive<0x82277E70u>::f; }  // the float registers something reads afterwards
SIDE uint64_t chain_ref(PPCContext& ctx, uint8_t* base) { return chain::Reference(ctx, base, ChainEntry(ctx)), 1; }

// The exact single load (port 1862), from the bits and from a float register: the double's bits.
SIDE uint64_t lfs_bits(uint64_t bits) { return std::bit_cast<uint64_t>(rex::ppc::SingleToDoublePure(uint32_t(bits))); }
SIDE uint64_t lfs_float(uint64_t bits) { return std::bit_cast<uint64_t>(rex::ppc::SingleToDoublePureF(std::bit_cast<float>(uint32_t(bits)))); }

// Where the registers lie in the context: 0 to 31 r, 32 to 63 f, 64 to 95 v, 96 the whole size.
#define ALL32(p) \
  &c.p##0, &c.p##1, &c.p##2, &c.p##3, &c.p##4, &c.p##5, &c.p##6, &c.p##7, &c.p##8, &c.p##9, &c.p##10, &c.p##11, &c.p##12, &c.p##13, &c.p##14, &c.p##15, \
      &c.p##16, &c.p##17, &c.p##18, &c.p##19, &c.p##20, &c.p##21, &c.p##22, &c.p##23, &c.p##24, &c.p##25, &c.p##26, &c.p##27, &c.p##28, &c.p##29, &c.p##30, \
      &c.p##31
SIDE uint64_t context_at(PPCContext& c, uint64_t k) {
  const void* const at[96] = {ALL32(r), ALL32(f), ALL32(v)};
  return k < 96 ? uint64_t(static_cast<const char*>(at[k]) - reinterpret_cast<const char*>(&c)) : sizeof(PPCContext);
}
extern "C" uint8_t* guest_base;
[[gnu::used]] uint8_t* guest_base = nullptr;
SIDE void set_base(uint8_t* base) { guest_base = base; }  // for the cards' marks (hand_forms_a64_test.py's stubs)
// Whether a run came to a function outside this unit (a generated body): the driver leaves such a run of the reference path out.
extern "C" uint32_t reached;
[[gnu::used]] uint32_t reached = 0;
SIDE uint64_t was_reached() { return std::exchange(reached, 0u); }
