// tabletennis-nx (2026-12-27): the guest functions the game's renderer replaces (BANJO_RENUT_HOOK) and a benched function can reach.
// The game never runs their guest code, nor does the bench: each call is written to a log, which replay.cpp compares between the
// original and the native (same calls, same order, same arguments, same data behind the pointers). out/bench/hooks.py lists them.
#define REX_GUEST_TU 1
#include "renut_pch.h"

#include <cstdint>
#include <cstring>
#include <vector>

std::vector<uint32_t> g_bench_calls;  // id, arguments, data; replay.cpp clears it before each run

namespace {
uint8_t* At(uint8_t* base, uint32_t ea) { return base + ea + (ea >= 0xE0000000u ? 0x1000u : 0u); }
uint32_t Load(uint8_t* base, uint32_t ea) {
  uint32_t v;
  std::memcpy(&v, At(base, ea), 4);
  return __builtin_bswap32(v);
}
void Store(uint8_t* base, uint32_t ea, uint32_t v) {
  v = __builtin_bswap32(v);
  std::memcpy(At(base, ea), &v, 4);
}
void Log(std::initializer_list<uint32_t> words) { g_bench_calls.insert(g_bench_calls.end(), words); }
void Data(uint8_t* base, uint32_t ea, uint32_t words) {
  for (uint32_t i = 0; i < words && i < 4096; ++i) g_bench_calls.push_back(Load(base, ea + 4 * i));
}
}  // namespace

#define HOOK(ID) extern "C" void sub_##ID([[maybe_unused]] PPCContext& __restrict ctx, [[maybe_unused]] uint8_t* base)

// D3DDevice_Set{Vertex,Pixel}ShaderConstantB / I (device, start, data, count): one BOOL, or four ints, each.
HOOK(82358080) { Log({0x82358080u, ctx.r3.u32, ctx.r4.u32, ctx.r6.u32}), Data(base, ctx.r5.u32, ctx.r6.u32); }
HOOK(823580D8) { Log({0x823580D8u, ctx.r3.u32, ctx.r4.u32, ctx.r6.u32}), Data(base, ctx.r5.u32, ctx.r6.u32); }
HOOK(82358130) { Log({0x82358130u, ctx.r3.u32, ctx.r4.u32, ctx.r6.u32}), Data(base, ctx.r5.u32, 4 * ctx.r6.u32); }
HOOK(82358180) { Log({0x82358180u, ctx.r3.u32, ctx.r4.u32, ctx.r6.u32}), Data(base, ctx.r5.u32, 4 * ctx.r6.u32); }
// D3DDevice_SetTexture(device, sampler, texture)
HOOK(8235AE20) { Log({0x8235AE20u, ctx.r3.u32, ctx.r4.u32, ctx.r5.u32}); }
// A shader's Release (the count at +4): returns the new count. Only the last one is an event: a native may leave out a reference that is taken and
// given back while others are left, and the count is compared with the memory.
static void Release(uint32_t id, PPCContext& ctx, uint8_t* base) {
  const uint32_t n = Load(base, ctx.r3.u32 + 4) - 1u;
  if (n == 0) Log({id, ctx.r3.u32});
  Store(base, ctx.r3.u32 + 4, n);
  ctx.r3.u64 = n;
}
HOOK(823581D0) { Release(0x823581D0u, ctx, base); }
HOOK(82358288) { Release(0x82358288u, ctx, base); }
// D3DDevice_SetPixelShader(device, shader): the renderer keeps the shader where the game reads it (+12944).
HOOK(82358430) { Log({0x82358430u, ctx.r3.u32, ctx.r4.u32}), Store(base, ctx.r3.u32 + 12944u, ctx.r4.u32); }
// The vertex shader's bind (device, shader)
HOOK(82358720) { Log({0x82358720u, ctx.r3.u32, ctx.r4.u32}); }
// D3D::CDevice::KickOff(device), BlockOnFence(device, fence*): the GPU is always done here.
HOOK(8235BE60) { Log({0x8235BE60u, ctx.r3.u32}), ctx.r3.u64 = 0; }
HOOK(8235BF58) { Log({0x8235BF58u, ctx.r3.u32, ctx.r4.u32}), ctx.r3.u64 = 0; }

// ---- states (device, value), sampler states (device, sampler, value), the questions (answered with 0) and the binds: made from the
// renderer's own list of hooks -----
HOOK(82354F10) { Log({0x82354F10u, ctx.r3.u32, ctx.r4.u32}); }  // D3DDevice_SetRenderState_CullMode
HOOK(82354F38) { Log({0x82354F38u, ctx.r3.u32}), ctx.r3.u64 = 0; }  // D3DDevice_GetRenderState_CullMode
HOOK(82354F48) { Log({0x82354F48u, ctx.r3.u32, ctx.r4.u32}); }  // D3DDevice_SetRenderState_FillMode
HOOK(82354F70) { Log({0x82354F70u, ctx.r3.u32}), ctx.r3.u64 = 0; }  // D3DDevice_GetRenderState_FillMode
HOOK(82354F80) { Log({0x82354F80u, ctx.r3.u32, ctx.r4.u32}); }  // D3DDevice_SetRenderState_AlphaTestEnable
HOOK(82354FB8) { Log({0x82354FB8u, ctx.r3.u32}), ctx.r3.u64 = 0; }  // D3DDevice_GetRenderState_AlphaTestEnable
HOOK(82354FC8) { Log({0x82354FC8u, ctx.r3.u32, ctx.r4.u32}); }  // D3DDevice_SetRenderState_AlphaBlendEnable
HOOK(82355058) { Log({0x82355058u, ctx.r3.u32}), ctx.r3.u64 = 0; }  // D3DDevice_GetRenderState_AlphaBlendEnable
HOOK(82355068) { Log({0x82355068u, ctx.r3.u32, ctx.r4.u32}); }  // D3DDevice_SetRenderState_BlendOp
HOOK(823550F0) { Log({0x823550F0u, ctx.r3.u32}), ctx.r3.u64 = 0; }  // D3DDevice_GetRenderState_BlendOp
HOOK(82355100) { Log({0x82355100u, ctx.r3.u32, ctx.r4.u32}); }  // D3DDevice_SetRenderState_SrcBlend
HOOK(82355188) { Log({0x82355188u, ctx.r3.u32}), ctx.r3.u64 = 0; }  // D3DDevice_GetRenderState_SrcBlend
HOOK(82355198) { Log({0x82355198u, ctx.r3.u32, ctx.r4.u32}); }  // D3DDevice_SetRenderState_DestBlend
HOOK(82355220) { Log({0x82355220u, ctx.r3.u32}), ctx.r3.u64 = 0; }  // D3DDevice_GetRenderState_DestBlend
HOOK(82355230) { Log({0x82355230u, ctx.r3.u32, ctx.r4.u32}); }  // D3DDevice_SetRenderState_BlendOpAlpha
HOOK(82355298) { Log({0x82355298u, ctx.r3.u32}), ctx.r3.u64 = 0; }  // D3DDevice_GetRenderState_BlendOpAlpha
HOOK(823552A8) { Log({0x823552A8u, ctx.r3.u32, ctx.r4.u32}); }  // D3DDevice_SetRenderState_SrcBlendAlpha
HOOK(82355310) { Log({0x82355310u, ctx.r3.u32}), ctx.r3.u64 = 0; }  // D3DDevice_GetRenderState_SrcBlendAlpha
HOOK(82355320) { Log({0x82355320u, ctx.r3.u32, ctx.r4.u32}); }  // D3DDevice_SetRenderState_DestBlendAlpha
HOOK(82355388) { Log({0x82355388u, ctx.r3.u32}), ctx.r3.u64 = 0; }  // D3DDevice_GetRenderState_DestBlendAlpha
HOOK(82355398) { Log({0x82355398u, ctx.r3.u32, ctx.r4.u32}); }  // D3DDevice_SetRenderState_SeparateAlphaBlendEnable
HOOK(82355428) { Log({0x82355428u, ctx.r3.u32}), ctx.r3.u64 = 0; }  // D3DDevice_GetRenderState_SeparateAlphaBlendEnable
HOOK(82355438) { Log({0x82355438u, ctx.r3.u32, ctx.r4.u32}); }  // D3DDevice_SetRenderState_AlphaRef
HOOK(82355478) { Log({0x82355478u, ctx.r3.u32}), ctx.r3.u64 = 0; }  // D3DDevice_GetRenderState_AlphaRef
HOOK(823554A8) { Log({0x823554A8u, ctx.r3.u32, ctx.r4.u32}); }  // D3DDevice_SetRenderState_AlphaFunc
HOOK(823554D0) { Log({0x823554D0u, ctx.r3.u32}), ctx.r3.u64 = 0; }  // D3DDevice_GetRenderState_AlphaFunc
HOOK(823554E0) { Log({0x823554E0u, ctx.r3.u32, ctx.r4.u32}); }  // D3DDevice_SetRenderState_BlendFactor
HOOK(82355580) { Log({0x82355580u, ctx.r3.u32}), ctx.r3.u64 = 0; }  // D3DDevice_GetRenderState_BlendFactor
HOOK(82355600) { Log({0x82355600u, ctx.r3.u32, ctx.r4.u32}); }  // D3DDevice_SetRenderState_ZEnable
HOOK(82355648) { Log({0x82355648u, ctx.r3.u32}), ctx.r3.u64 = 0; }  // D3DDevice_GetRenderState_ZEnable
HOOK(82355650) { Log({0x82355650u, ctx.r3.u32, ctx.r4.u32}); }  // D3DDevice_SetRenderState_ZWriteEnable
HOOK(82355678) { Log({0x82355678u, ctx.r3.u32}), ctx.r3.u64 = 0; }  // D3DDevice_GetRenderState_ZWriteEnable
HOOK(82355688) { Log({0x82355688u, ctx.r3.u32, ctx.r4.u32}); }  // D3DDevice_SetRenderState_ZFunc
HOOK(823556C0) { Log({0x823556C0u, ctx.r3.u32}), ctx.r3.u64 = 0; }  // D3DDevice_GetRenderState_ZFunc
HOOK(823556D0) { Log({0x823556D0u, ctx.r3.u32, ctx.r4.u32}); }  // D3DDevice_SetRenderState_StencilEnable
HOOK(82355718) { Log({0x82355718u, ctx.r3.u32}), ctx.r3.u64 = 0; }  // D3DDevice_GetRenderState_StencilEnable
HOOK(82355720) { Log({0x82355720u, ctx.r3.u32, ctx.r4.u32}); }  // D3DDevice_SetRenderState_TwoSidedStencilMode
HOOK(82355758) { Log({0x82355758u, ctx.r3.u32}), ctx.r3.u64 = 0; }  // D3DDevice_GetRenderState_TwoSidedStencilMode
HOOK(82355768) { Log({0x82355768u, ctx.r3.u32, ctx.r4.u32}); }  // D3DDevice_SetRenderState_StencilFunc
HOOK(82355790) { Log({0x82355790u, ctx.r3.u32}), ctx.r3.u64 = 0; }  // D3DDevice_GetRenderState_StencilFunc
HOOK(823557A0) { Log({0x823557A0u, ctx.r3.u32, ctx.r4.u32}); }  // D3DDevice_SetRenderState_StencilFail
HOOK(823557D8) { Log({0x823557D8u, ctx.r3.u32}), ctx.r3.u64 = 0; }  // D3DDevice_GetRenderState_StencilFail
HOOK(823557E8) { Log({0x823557E8u, ctx.r3.u32, ctx.r4.u32}); }  // D3DDevice_SetRenderState_StencilZFail
HOOK(82355820) { Log({0x82355820u, ctx.r3.u32}), ctx.r3.u64 = 0; }  // D3DDevice_GetRenderState_StencilZFail
HOOK(82355830) { Log({0x82355830u, ctx.r3.u32, ctx.r4.u32}); }  // D3DDevice_SetRenderState_StencilPass
HOOK(82355858) { Log({0x82355858u, ctx.r3.u32}), ctx.r3.u64 = 0; }  // D3DDevice_GetRenderState_StencilPass
HOOK(82355868) { Log({0x82355868u, ctx.r3.u32, ctx.r4.u32}); }  // D3DDevice_SetRenderState_CCWStencilFunc
HOOK(82355890) { Log({0x82355890u, ctx.r3.u32}), ctx.r3.u64 = 0; }  // D3DDevice_GetRenderState_CCWStencilFunc
HOOK(823558A0) { Log({0x823558A0u, ctx.r3.u32, ctx.r4.u32}); }  // D3DDevice_SetRenderState_CCWStencilFail
HOOK(823558D8) { Log({0x823558D8u, ctx.r3.u32}), ctx.r3.u64 = 0; }  // D3DDevice_GetRenderState_CCWStencilFail
HOOK(823558E8) { Log({0x823558E8u, ctx.r3.u32, ctx.r4.u32}); }  // D3DDevice_SetRenderState_CCWStencilZFail
HOOK(82355920) { Log({0x82355920u, ctx.r3.u32}), ctx.r3.u64 = 0; }  // D3DDevice_GetRenderState_CCWStencilZFail
HOOK(82355930) { Log({0x82355930u, ctx.r3.u32, ctx.r4.u32}); }  // D3DDevice_SetRenderState_CCWStencilPass
HOOK(82355958) { Log({0x82355958u, ctx.r3.u32}), ctx.r3.u64 = 0; }  // D3DDevice_GetRenderState_CCWStencilPass
HOOK(82355968) { Log({0x82355968u, ctx.r3.u32, ctx.r4.u32}); }  // D3DDevice_SetRenderState_StencilRef
HOOK(82355988) { Log({0x82355988u, ctx.r3.u32}), ctx.r3.u64 = 0; }  // D3DDevice_GetRenderState_StencilRef
HOOK(82355990) { Log({0x82355990u, ctx.r3.u32, ctx.r4.u32}); }  // D3DDevice_SetRenderState_StencilMask
HOOK(823559B0) { Log({0x823559B0u, ctx.r3.u32}), ctx.r3.u64 = 0; }  // D3DDevice_GetRenderState_StencilMask
HOOK(823559B8) { Log({0x823559B8u, ctx.r3.u32, ctx.r4.u32}); }  // D3DDevice_SetRenderState_StencilWriteMask
HOOK(823559D8) { Log({0x823559D8u, ctx.r3.u32}), ctx.r3.u64 = 0; }  // D3DDevice_GetRenderState_StencilWriteMask
HOOK(823559E0) { Log({0x823559E0u, ctx.r3.u32, ctx.r4.u32}); }  // D3DDevice_SetRenderState_CCWStencilRef
HOOK(82355A00) { Log({0x82355A00u, ctx.r3.u32}), ctx.r3.u64 = 0; }  // D3DDevice_GetRenderState_CCWStencilRef
HOOK(82355A08) { Log({0x82355A08u, ctx.r3.u32, ctx.r4.u32}); }  // D3DDevice_SetRenderState_CCWStencilMask
HOOK(82355A28) { Log({0x82355A28u, ctx.r3.u32}), ctx.r3.u64 = 0; }  // D3DDevice_GetRenderState_CCWStencilMask
HOOK(82355A30) { Log({0x82355A30u, ctx.r3.u32, ctx.r4.u32}); }  // D3DDevice_SetRenderState_CCWStencilWriteMask
HOOK(82355A50) { Log({0x82355A50u, ctx.r3.u32}), ctx.r3.u64 = 0; }  // D3DDevice_GetRenderState_CCWStencilWriteMask
HOOK(82355A58) { Log({0x82355A58u, ctx.r3.u32, ctx.r4.u32}); }  // D3DDevice_SetRenderState_ClipPlaneEnable
HOOK(82355A88) { Log({0x82355A88u, ctx.r3.u32}), ctx.r3.u64 = 0; }  // D3DDevice_GetRenderState_ClipPlaneEnable
HOOK(82355A98) { Log({0x82355A98u, ctx.r3.u32, ctx.r4.u32}); }  // D3DDevice_SetRenderState_ScissorTestEnable
HOOK(82355AA8) { Log({0x82355AA8u, ctx.r3.u32}), ctx.r3.u64 = 0; }  // D3DDevice_GetRenderState_ScissorTestEnable
HOOK(82355AB0) { Log({0x82355AB0u, ctx.r3.u32, ctx.r4.u32}); }  // D3DDevice_SetRenderState_SlopeScaleDepthBias
HOOK(82355B50) { Log({0x82355B50u, ctx.r3.u32}), ctx.r3.u64 = 0; }  // D3DDevice_GetRenderState_SlopeScaleDepthBias
HOOK(82355B70) { Log({0x82355B70u, ctx.r3.u32, ctx.r4.u32}); }  // D3DDevice_SetRenderState_DepthBias
HOOK(82355C08) { Log({0x82355C08u, ctx.r3.u32}), ctx.r3.u64 = 0; }  // D3DDevice_GetRenderState_DepthBias
HOOK(82355C18) { Log({0x82355C18u, ctx.r3.u32, ctx.r4.u32}); }  // D3DDevice_SetRenderState_MultiSampleAntiAlias
HOOK(82355C40) { Log({0x82355C40u, ctx.r3.u32}), ctx.r3.u64 = 0; }  // D3DDevice_GetRenderState_MultiSampleAntiAlias
HOOK(82355C50) { Log({0x82355C50u, ctx.r3.u32, ctx.r4.u32}); }  // D3DDevice_SetRenderState_MultiSampleMask
HOOK(82355C78) { Log({0x82355C78u, ctx.r3.u32}), ctx.r3.u64 = 0; }  // D3DDevice_GetRenderState_MultiSampleMask
HOOK(82355C80) { Log({0x82355C80u, ctx.r3.u32, ctx.r4.u32}); }  // D3DDevice_SetRenderState_ColorWriteEnable
HOOK(82355CC0) { Log({0x82355CC0u, ctx.r3.u32}), ctx.r3.u64 = 0; }  // D3DDevice_GetRenderState_ColorWriteEnable
HOOK(82355CC8) { Log({0x82355CC8u, ctx.r3.u32, ctx.r4.u32}); }  // D3DDevice_SetRenderState_ColorWriteEnable1
HOOK(82355D08) { Log({0x82355D08u, ctx.r3.u32}), ctx.r3.u64 = 0; }  // D3DDevice_GetRenderState_ColorWriteEnable1
HOOK(82355D10) { Log({0x82355D10u, ctx.r3.u32, ctx.r4.u32}); }  // D3DDevice_SetRenderState_ColorWriteEnable2
HOOK(82355D50) { Log({0x82355D50u, ctx.r3.u32}), ctx.r3.u64 = 0; }  // D3DDevice_GetRenderState_ColorWriteEnable2
HOOK(82355D58) { Log({0x82355D58u, ctx.r3.u32, ctx.r4.u32}); }  // D3DDevice_SetRenderState_ColorWriteEnable3
HOOK(82355D98) { Log({0x82355D98u, ctx.r3.u32}), ctx.r3.u64 = 0; }  // D3DDevice_GetRenderState_ColorWriteEnable3
HOOK(82355DA0) { Log({0x82355DA0u, ctx.r3.u32, ctx.r4.u32}); }  // D3DDevice_SetRenderState_PointSpriteEnable
HOOK(82355DA8) { Log({0x82355DA8u, ctx.r3.u32}), ctx.r3.u64 = 0; }  // D3DDevice_GetRenderState_PointSpriteEnable
HOOK(82355DB0) { Log({0x82355DB0u, ctx.r3.u32, ctx.r4.u32}); }  // D3DDevice_SetRenderState_PointSize
HOOK(82355DF8) { Log({0x82355DF8u, ctx.r3.u32}), ctx.r3.u64 = 0; }  // D3DDevice_GetRenderState_PointSize
HOOK(82355E08) { Log({0x82355E08u, ctx.r3.u32, ctx.r4.u32}); }  // D3DDevice_SetRenderState_PointSizeMin
HOOK(82355E48) { Log({0x82355E48u, ctx.r3.u32}), ctx.r3.u64 = 0; }  // D3DDevice_GetRenderState_PointSizeMin
HOOK(82355E58) { Log({0x82355E58u, ctx.r3.u32, ctx.r4.u32}); }  // D3DDevice_SetRenderState_PointSizeMax
HOOK(82355E98) { Log({0x82355E98u, ctx.r3.u32}), ctx.r3.u64 = 0; }  // D3DDevice_GetRenderState_PointSizeMax
HOOK(82355EA8) { Log({0x82355EA8u, ctx.r3.u32, ctx.r4.u32}); }  // D3DDevice_SetRenderState_Wrap0
HOOK(82355ED8) { Log({0x82355ED8u, ctx.r3.u32, ctx.r4.u32}); }  // D3DDevice_SetRenderState_Wrap1
HOOK(82355F08) { Log({0x82355F08u, ctx.r3.u32, ctx.r4.u32}); }  // D3DDevice_SetRenderState_Wrap2
HOOK(82355F38) { Log({0x82355F38u, ctx.r3.u32, ctx.r4.u32}); }  // D3DDevice_SetRenderState_Wrap3
HOOK(82355F68) { Log({0x82355F68u, ctx.r3.u32, ctx.r4.u32}); }  // D3DDevice_SetRenderState_Wrap4
HOOK(82355F98) { Log({0x82355F98u, ctx.r3.u32, ctx.r4.u32}); }  // D3DDevice_SetRenderState_Wrap5
HOOK(82355FC8) { Log({0x82355FC8u, ctx.r3.u32, ctx.r4.u32}); }  // D3DDevice_SetRenderState_Wrap6
HOOK(82355FF8) { Log({0x82355FF8u, ctx.r3.u32, ctx.r4.u32}); }  // D3DDevice_SetRenderState_Wrap7
HOOK(82356020) { Log({0x82356020u, ctx.r3.u32, ctx.r4.u32}); }  // D3DDevice_SetRenderState_Wrap8
HOOK(82356050) { Log({0x82356050u, ctx.r3.u32, ctx.r4.u32}); }  // D3DDevice_SetRenderState_Wrap9
HOOK(82356080) { Log({0x82356080u, ctx.r3.u32, ctx.r4.u32}); }  // D3DDevice_SetRenderState_Wrap10
HOOK(823560B0) { Log({0x823560B0u, ctx.r3.u32, ctx.r4.u32}); }  // D3DDevice_SetRenderState_Wrap11
HOOK(823560E0) { Log({0x823560E0u, ctx.r3.u32, ctx.r4.u32}); }  // D3DDevice_SetRenderState_Wrap12
HOOK(82356110) { Log({0x82356110u, ctx.r3.u32, ctx.r4.u32}); }  // D3DDevice_SetRenderState_Wrap13
HOOK(82356140) { Log({0x82356140u, ctx.r3.u32, ctx.r4.u32}); }  // D3DDevice_SetRenderState_Wrap14
HOOK(82356170) { Log({0x82356170u, ctx.r3.u32, ctx.r4.u32}); }  // D3DDevice_SetRenderState_Wrap15
HOOK(82356198) { Log({0x82356198u, ctx.r3.u32}), ctx.r3.u64 = 0; }  // D3DDevice_GetRenderState_Wrap0
HOOK(823561A8) { Log({0x823561A8u, ctx.r3.u32}), ctx.r3.u64 = 0; }  // D3DDevice_GetRenderState_Wrap1
HOOK(823561B8) { Log({0x823561B8u, ctx.r3.u32}), ctx.r3.u64 = 0; }  // D3DDevice_GetRenderState_Wrap2
HOOK(823561C8) { Log({0x823561C8u, ctx.r3.u32}), ctx.r3.u64 = 0; }  // D3DDevice_GetRenderState_Wrap3
HOOK(823561D8) { Log({0x823561D8u, ctx.r3.u32}), ctx.r3.u64 = 0; }  // D3DDevice_GetRenderState_Wrap4
HOOK(823561E8) { Log({0x823561E8u, ctx.r3.u32}), ctx.r3.u64 = 0; }  // D3DDevice_GetRenderState_Wrap5
HOOK(823561F8) { Log({0x823561F8u, ctx.r3.u32}), ctx.r3.u64 = 0; }  // D3DDevice_GetRenderState_Wrap6
HOOK(82356208) { Log({0x82356208u, ctx.r3.u32}), ctx.r3.u64 = 0; }  // D3DDevice_GetRenderState_Wrap7
HOOK(82356218) { Log({0x82356218u, ctx.r3.u32}), ctx.r3.u64 = 0; }  // D3DDevice_GetRenderState_Wrap8
HOOK(82356228) { Log({0x82356228u, ctx.r3.u32}), ctx.r3.u64 = 0; }  // D3DDevice_GetRenderState_Wrap9
HOOK(82356238) { Log({0x82356238u, ctx.r3.u32, ctx.r4.u32}); }  // rr6-nx:
HOOK(82356250) { Log({0x82356250u, ctx.r3.u32}), ctx.r3.u64 = 0; }  // rr6-nx:
HOOK(82356258) { Log({0x82356258u, ctx.r3.u32, ctx.r4.u32}); }  // D3DDevice_SetRenderState_ViewportEnable
HOOK(823562A8) { Log({0x823562A8u, ctx.r3.u32}), ctx.r3.u64 = 0; }  // D3DDevice_GetRenderState_ViewportEnable
HOOK(823562B8) { Log({0x823562B8u, ctx.r3.u32, ctx.r4.u32}); }  // D3DDevice_SetRenderState_HighPrecisionBlendEnable
HOOK(82356368) { Log({0x82356368u, ctx.r3.u32}), ctx.r3.u64 = 0; }  // D3DDevice_GetRenderState_HighPrecisionBlendEnable
HOOK(82356370) { Log({0x82356370u, ctx.r3.u32, ctx.r4.u32}); }  // D3DDevice_SetRenderState_HighPrecisionBlendEnable1
HOOK(82356420) { Log({0x82356420u, ctx.r3.u32}), ctx.r3.u64 = 0; }  // D3DDevice_GetRenderState_HighPrecisionBlendEnable1
HOOK(82356428) { Log({0x82356428u, ctx.r3.u32, ctx.r4.u32}); }  // D3DDevice_SetRenderState_HighPrecisionBlendEnable2
HOOK(823564D8) { Log({0x823564D8u, ctx.r3.u32}), ctx.r3.u64 = 0; }  // D3DDevice_GetRenderState_HighPrecisionBlendEnable2
HOOK(823564E0) { Log({0x823564E0u, ctx.r3.u32, ctx.r4.u32}); }  // D3DDevice_SetRenderState_HighPrecisionBlendEnable3
HOOK(82356590) { Log({0x82356590u, ctx.r3.u32}), ctx.r3.u64 = 0; }  // D3DDevice_GetRenderState_HighPrecisionBlendEnable3
HOOK(82356598) { Log({0x82356598u, ctx.r3.u32, ctx.r4.u32}); }  // D3DDevice_SetRenderState_MinTessellationLevel
HOOK(823565B8) { Log({0x823565B8u, ctx.r3.u32}), ctx.r3.u64 = 0; }  // D3DDevice_GetRenderState_MinTessellationLevel
HOOK(823565C8) { Log({0x823565C8u, ctx.r3.u32, ctx.r4.u32}); }  // D3DDevice_SetRenderState_MaxTessellationLevel
HOOK(823565E8) { Log({0x823565E8u, ctx.r3.u32}), ctx.r3.u64 = 0; }  // D3DDevice_GetRenderState_MaxTessellationLevel
HOOK(823565F8) { Log({0x823565F8u, ctx.r3.u32, ctx.r4.u32}); }  // D3DDevice_SetRenderState_TessellationMode
HOOK(82356618) { Log({0x82356618u, ctx.r3.u32}), ctx.r3.u64 = 0; }  // D3DDevice_GetRenderState_TessellationMode
HOOK(82356628) { Log({0x82356628u, ctx.r3.u32, ctx.r4.u32}); }  // D3DDevice_SetRenderState_HalfPixelOffset
HOOK(82356650) { Log({0x82356650u, ctx.r3.u32}), ctx.r3.u64 = 0; }  // D3DDevice_GetRenderState_HalfPixelOffset
HOOK(82356660) { Log({0x82356660u, ctx.r3.u32, ctx.r4.u32}); }  // D3DDevice_SetRenderState_PrimitiveResetEnable
HOOK(82356688) { Log({0x82356688u, ctx.r3.u32}), ctx.r3.u64 = 0; }  // D3DDevice_GetRenderState_PrimitiveResetEnable
HOOK(82356698) { Log({0x82356698u, ctx.r3.u32, ctx.r4.u32}); }  // D3DDevice_SetRenderState_PrimitiveResetIndex
HOOK(823566B8) { Log({0x823566B8u, ctx.r3.u32}), ctx.r3.u64 = 0; }  // D3DDevice_GetRenderState_PrimitiveResetIndex
HOOK(823566C0) { Log({0x823566C0u, ctx.r3.u32, ctx.r4.u32}); }  // D3DDevice_SetRenderState_AlphaToMaskEnable
HOOK(823566E8) { Log({0x823566E8u, ctx.r3.u32}), ctx.r3.u64 = 0; }  // D3DDevice_GetRenderState_AlphaToMaskEnable
HOOK(823566F8) { Log({0x823566F8u, ctx.r3.u32, ctx.r4.u32}); }  // D3DDevice_SetRenderState_AlphaToMaskOffsets
HOOK(82356720) { Log({0x82356720u, ctx.r3.u32}), ctx.r3.u64 = 0; }  // D3DDevice_GetRenderState_AlphaToMaskOffsets
HOOK(82356738) { Log({0x82356738u, ctx.r3.u32, ctx.r4.u32}); }  // D3DDevice_SetRenderState_GuardBand_X
HOOK(82356760) { Log({0x82356760u, ctx.r3.u32}), ctx.r3.u64 = 0; }  // D3DDevice_GetRenderState_GuardBand_X
HOOK(82356768) { Log({0x82356768u, ctx.r3.u32, ctx.r4.u32}); }  // D3DDevice_SetRenderState_GuardBand_Y
HOOK(82356790) { Log({0x82356790u, ctx.r3.u32}), ctx.r3.u64 = 0; }  // D3DDevice_GetRenderState_GuardBand_Y
HOOK(82356798) { Log({0x82356798u, ctx.r3.u32, ctx.r4.u32}); }  // D3DDevice_SetRenderState_DiscardBand_X
HOOK(823567C0) { Log({0x823567C0u, ctx.r3.u32}), ctx.r3.u64 = 0; }  // D3DDevice_GetRenderState_DiscardBand_X
HOOK(823567C8) { Log({0x823567C8u, ctx.r3.u32, ctx.r4.u32}); }  // D3DDevice_SetRenderState_DiscardBand_Y
HOOK(823567F0) { Log({0x823567F0u, ctx.r3.u32}), ctx.r3.u64 = 0; }  // D3DDevice_GetRenderState_DiscardBand_Y
HOOK(823567F8) { Log({0x823567F8u, ctx.r3.u32, ctx.r4.u32}); }  // D3DDevice_SetRenderState_HiStencilEnable
HOOK(82356820) { Log({0x82356820u, ctx.r3.u32}), ctx.r3.u64 = 0; }  // D3DDevice_GetRenderState_HiStencilEnable
HOOK(82356830) { Log({0x82356830u, ctx.r3.u32, ctx.r4.u32}); }  // D3DDevice_SetRenderState_HiStencilWriteEnable
HOOK(82356858) { Log({0x82356858u, ctx.r3.u32}), ctx.r3.u64 = 0; }  // D3DDevice_GetRenderState_HiStencilWriteEnable
HOOK(82356868) { Log({0x82356868u, ctx.r3.u32, ctx.r4.u32}); }  // D3DDevice_SetRenderState_HiStencilFunc
HOOK(82356890) { Log({0x82356890u, ctx.r3.u32}), ctx.r3.u64 = 0; }  // D3DDevice_GetRenderState_HiStencilFunc
HOOK(823568A0) { Log({0x823568A0u, ctx.r3.u32, ctx.r4.u32}); }  // D3DDevice_SetRenderState_HiStencilRef
HOOK(823568C0) { Log({0x823568C0u, ctx.r3.u32}), ctx.r3.u64 = 0; }  // D3DDevice_GetRenderState_HiStencilRef
HOOK(823568C8) { Log({0x823568C8u, ctx.r3.u32, ctx.r4.u32}); }  // D3DDevice_SetRenderState_PresentInterval
HOOK(823568D0) { Log({0x823568D0u, ctx.r3.u32}), ctx.r3.u64 = 0; }  // D3DDevice_GetRenderState_PresentInterval
HOOK(823568D8) { Log({0x823568D8u, ctx.r3.u32, ctx.r4.u32}); }  // D3DDevice_SetRenderState_PresentImmediateThreshold
HOOK(823568E8) { Log({0x823568E8u, ctx.r3.u32}), ctx.r3.u64 = 0; }  // D3DDevice_GetRenderState_PresentImmediateThreshold
HOOK(823568F8) { Log({0x823568F8u, ctx.r3.u32, ctx.r4.u32, ctx.r5.u32}); }  // D3DDevice_SetSamplerState_MinFilter
HOOK(823569F0) { Log({0x823569F0u, ctx.r3.u32, ctx.r4.u32, ctx.r5.u32}); }  // D3DDevice_SetSamplerState_MinFilterZ
HOOK(82356A88) { Log({0x82356A88u, ctx.r3.u32, ctx.r4.u32, ctx.r5.u32}); }  // D3DDevice_SetSamplerState_MagFilter
HOOK(82356B80) { Log({0x82356B80u, ctx.r3.u32, ctx.r4.u32, ctx.r5.u32}); }  // D3DDevice_SetSamplerState_MagFilterZ
HOOK(82356C18) { Log({0x82356C18u, ctx.r3.u32, ctx.r4.u32, ctx.r5.u32}); }  // D3DDevice_SetSamplerState_MipFilter
HOOK(82356C70) { Log({0x82356C70u, ctx.r3.u32, ctx.r4.u32, ctx.r5.u32}); }  // D3DDevice_SetSamplerState_SeparateZFilterEnable
HOOK(82356D08) { Log({0x82356D08u, ctx.r3.u32, ctx.r4.u32, ctx.r5.u32}); }  // D3DDevice_SetSamplerState_MaxAnisotropy
HOOK(82356D80) { Log({0x82356D80u, ctx.r3.u32, ctx.r4.u32, ctx.r5.u32}); }  // D3DDevice_SetSamplerState_AnisotropyBias
HOOK(82356E28) { Log({0x82356E28u, ctx.r3.u32, ctx.r4.u32, ctx.r5.u32}); }  // D3DDevice_SetSamplerState_MipMapLodBias
HOOK(82356EC8) { Log({0x82356EC8u, ctx.r3.u32, ctx.r4.u32, ctx.r5.u32}); }  // D3DDevice_SetSamplerState_MaxMipLevel
HOOK(82356F48) { Log({0x82356F48u, ctx.r3.u32, ctx.r4.u32, ctx.r5.u32}); }  // D3DDevice_SetSamplerState_MinMipLevel
HOOK(82356FC8) { Log({0x82356FC8u, ctx.r3.u32, ctx.r4.u32, ctx.r5.u32}); }  // D3DDevice_SetSamplerState_BorderColor
HOOK(82357038) { Log({0x82357038u, ctx.r3.u32, ctx.r4.u32, ctx.r5.u32}); }  // D3DDevice_SetSamplerState_AddressU
HOOK(82357088) { Log({0x82357088u, ctx.r3.u32, ctx.r4.u32, ctx.r5.u32}); }  // D3DDevice_SetSamplerState_AddressV
HOOK(823570D8) { Log({0x823570D8u, ctx.r3.u32, ctx.r4.u32, ctx.r5.u32}); }  // D3DDevice_SetSamplerState_AddressW
HOOK(82357128) { Log({0x82357128u, ctx.r3.u32, ctx.r4.u32, ctx.r5.u32}); }  // D3DDevice_SetSamplerState_TrilinearThreshold
HOOK(82357180) { Log({0x82357180u, ctx.r3.u32, ctx.r4.u32, ctx.r5.u32}); }  // D3DDevice_SetSamplerState_HGradientExpBias
HOOK(823571D8) { Log({0x823571D8u, ctx.r3.u32, ctx.r4.u32, ctx.r5.u32}); }  // D3DDevice_SetSamplerState_VGradientExpBias
HOOK(82357230) { Log({0x82357230u, ctx.r3.u32, ctx.r4.u32, ctx.r5.u32}); }  // D3DDevice_SetSamplerState_WhiteBorderColorW
HOOK(82357288) { Log({0x82357288u, ctx.r3.u32, ctx.r4.u32, ctx.r5.u32}); }  // D3DDevice_SetSamplerState_PointBorderEnable
HOOK(823575F8) { Log({0x823575F8u, ctx.r3.u32, ctx.r4.u32, ctx.r5.u32, ctx.r6.u32, ctx.r7.u32}); }  // D3DDevice_SetStreamSource
HOOK(823576F0) { Log({0x823576F0u, ctx.r3.u32, ctx.r4.u32}); }  // D3DDevice_SetIndices
HOOK(823588E0) { Log({0x823588E0u, ctx.r3.u32, ctx.r4.u32}); }  // D3DDevice_SetVertexDeclaration
HOOK(82358878) { Log({0x82358878u, ctx.r3.u32, ctx.r4.u32}); }  // D3DDevice_SetVertexShader

// ---- the port's own helpers inside game functions (renut_engine/gpu/d3d/hooks/state.cpp): the same registers set, the calls logged -----
using R = PPCRegister;
void TtSkipThreadOwner() {}
void TtSkipBeginZPass() {}
void TtUnbindIndicesStreams(R& r3, R& r4, R& r10, R& r11, R& r29, R& r30, R& r31) {
  Log({0x82350001u, r30.u32, r11.u32, r10.u32});
  r29.u64 = r30.u32 + 12580, r31.u64 = 0, r11.u64 = 0x82630000u, r3.u64 = 0x82628240u, r4.u64 = 0;
}
void TtUnbindStream1(R& r31) { Log({0x82350002u, r31.u32}); }
// A pass's states, and their defaults (state.cpp says what an item is): each logged as its setter, by the device's own table. Every third
// is left to the native, which has to set it by itself.
static bool State(uint8_t* base, uint32_t device, uint32_t item, uint32_t table, uint32_t one, uint32_t value) {
  if (item % 3 == 2) return false;
  if (const uint32_t setter = Load(base, device + table + (one & 0xFFFFu)); table == 96u) Log({setter, device, value});
  else Log({setter, device, one >> 16, value});
  return true;
}
uint32_t TtPassStates(uint8_t* base, uint32_t device, const uint8_t* render, const uint8_t* samplers, uint32_t from) {
  const auto word = [](const uint8_t* p) { return __builtin_bswap32(*reinterpret_cast<const uint32_t*>(p)); };
  const uint32_t first = word(render + 16), items = first + word(samplers + 128);
  for (uint32_t k = from; k < items; ++k) {
    const uint8_t* const one = k < first ? render + 20 + 8 * k : samplers + 132 + 8 * (k - first);
    if (!State(base, device, k, k < first ? 96u : 484u, word(one), word(one + 4))) return k;
  }
  return items;
}
uint32_t TtPassDefaults(uint8_t* base, uint32_t device, const uint8_t* state, const uint8_t* render, const uint8_t* samplers, uint32_t from) {
  const auto word = [](const uint8_t* p) { return __builtin_bswap32(*reinterpret_cast<const uint32_t*>(p)); };
  for (uint32_t k = from; k < 1152u; ++k) {
    if (!(word(state + 692) & (k < 128u ? 1u : 2u)) || !(word(state + (k < 128u ? 320 : 368) + k / 32 * 4) >> (31 - k % 32) & 1)) continue;
    const uint8_t* const one = k < 128u ? render + 8 * k : samplers + 8 * (k % 32);
    if (!State(base, device, k, k < 128u ? 96u : 484u, k < 128u ? word(one) : ((k - 128) / 32) << 16 | (word(one) & 0xFFFFu), word(one + 4)))
      return k;
  }
  return 1152u;
}
// An effect's textures: each logged as its SetTexture; every third is left to the native.
uint32_t TtSetTextures(uint8_t*, uint32_t device, const uint32_t* textures, uint32_t count, uint32_t from) {
  for (; from < count && from % 3 != 2; ++from) Log({0x8235AE20u, device, textures[2 * from], textures[2 * from + 1]});
  return from;
}
// Every other time it declines, so that the old way is tested too.
bool TtSamplersAnew(uint8_t* base, uint32_t device, uint32_t bias) {
  static uint32_t calls = 0;
  if (++calls % 2 == 0) return false;
  constexpr uint32_t kStates[9][2] = {{24, 0}, {16, 4}, {20, 4}, {36, 2}, {0, 0}, {4, 0}, {8, 0}, {28, 0}, {56, 3}};
  for (uint32_t s = 0; s < 16; ++s)
    for (const auto& [offset, value] : kStates) Log({Load(base, device + 484u + offset), device, s, offset == 28u ? bias : value});
  return true;
}
void TtUnbindTextures(R& r11, R& r27, R& r30) { Log({0x82350003u, r11.u32}), r27.u64 = 0x80000u, r30.u64 = 12736; }
void TtGetDepthStencil(R& r9) { r9.u64 = 0; }
void TtGetRenderTarget(R& r9, R&) { r9.u64 = 0; }
void TtOwnerIsCaller(R& r3, R& r9) { r9.u64 = r3.u32; }

// ---- draws and targets -----
HOOK(82359010) { Log({0x82359010u, ctx.r3.u32, ctx.r4.u32, ctx.r5.u32, ctx.r6.u32, ctx.r7.u32}); }  // DrawIndexedVertices
HOOK(82358DD0) { Log({0x82358DD0u, ctx.r3.u32, ctx.r4.u32, ctx.r5.u32, ctx.r6.u32}); }              // DrawVertices
HOOK(823573B0) { Log({0x823573B0u, ctx.r3.u32}), Data(base, ctx.r4.u32, 6); }                       // SetViewport
HOOK(82357770) { Log({0x82357770u, ctx.r3.u32, ctx.r4.u32, ctx.r5.u32}); }                          // SetRenderTarget
HOOK(82357AD8) { Log({0x82357AD8u, ctx.r3.u32, ctx.r4.u32}); }                                      // SetDepthStencilSurface
