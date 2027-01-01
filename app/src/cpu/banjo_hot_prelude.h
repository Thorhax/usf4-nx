// USF4-NX: minimal prelude for bulk localized copies (tools/localize_native.py --bulk).
// Runs in-place with NO guard overhead (BANJO_HOT_GUARD_FORMS = 0).
#pragma once

#define REX_GUEST_TU 1
#include "default/usf4_pch.h"

#define BANJO_HOT_GUARD_FORMS 0
#define BANJO_HOT_NATIVE_SPEC
#define BANJO_HOT_ROOT_SPEC
#define BANJO_HOT_ROOT_IN_SYMBOL 0

#include "cpu/banjo_hot_common.h"

#if __has_include("hot/banjo_hot_options.h")
#include "hot/banjo_hot_options.h"
#endif
#include "cpu/banjo_hot_card_runs.h"

// Export both Usf4Hot_<id> (called by __imp__sub_<id> fast-entry) and the strong sub_<id> symbol
// (overriding the weak alias for all indirect/vtable calls).
#define BANJO_HOT_HOOK_BULK(name, id, key, default_on, slot, desc)              \
  extern "C" void Usf4Hot_##id(PPCContext& __restrict ctx, uint8_t* base) {     \
    ::banjo::hot::n_##id::Entry(ctx, base);                                     \
  }                                                                             \
  extern "C" void name(PPCContext& __restrict ctx, uint8_t* base) {             \
    ::banjo::hot::n_##id::Entry(ctx, base);                                     \
  }
