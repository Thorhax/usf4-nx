# Ultimate Base Sync

- **Base repository:** `ChanseyIsTheBest/renut_nx_ultimate_base`
- **Base commit (LAST / NEWEST):** `4ed568fb` (Port 2099, 2026-12-29)
- **Port branch:** `rebase-ultimate-4ed568fb` (branched from `usf4-nx` v0.8.1, `30ffae0`)
- **Date:** 2026-12-29
- **Game:** Ultra Street Fighter IV (Xbox 360, title `434307FC`, XDK `2.0.21256`)

## Phase 1: Synced from `renut_nx_ultimate_base` (`4ed568fb`)

- `app/src/renut_engine/` — Full Renut renderer updated from `banjo-nx c319b29` to Port 2099 (includes `ultimate.cpp`, `renut_direct`, Table Tennis direct optimizations ports 2083–2094, `host_batch.h`, `stage_queue.h`, `dksh_write_queue.h`, FSR 3.1, TAA, CMAA2, dynamic frame generation, reworked menu).
- `app/thirdparty/` — All updated third-party libraries:
  - `uam` (updated from patch 8 → **patch 43**, incl. `PostRASchedule`, `dk_h2op` FP16 packed ops, `TEXS.F16`/`TLDS.F16`, `mul_zero_wins` FMZ, `dFdy` fix, Mesa/CFGIterator hang fix port 1759, `nv50_ir_pool`).
  - `plume` (deko3d backend massively upgraded + `plume_deko3d_program_end.h`, `plume_deko3d_swapchain_rules.h`, `plume_deko3d_raw_compute.*`).
  - `reblue-XenosRecomp` (updated with `renut_interpolators.h`, `renut_quad_gradients.h`, `container_0e.h`, `container_10.h`).
  - New: `cmaa2/`, `smaa/`, `lsfg-deko3d/`, `spirv-cross/`.
- `sdk/` — Full ReXGlue SDK + Horizon layer from the ultimate base (LTO/PGO ready, memory governor, 8 MB pooled guest stacks, fw 23.0.1 dock/undock fix).
- `tools/` — Merged all 472 tools from the ultimate base while preserving USF4-specific scripts (`usf4_renut_shader_dump.py`, `installer_recipe.py`, `make_icon.py`, `extract_game_shaders.py`, `tools/linux/`, `tools/win/`).

## Status of the 7 USF4-Specific Patches

| # | Patch | Status in `rebase-ultimate-4ed568fb` |
| --- | --- | --- |
| 1 | Maxwell smaller depth-target clipping fix (`render/draw.cpp`) | **Already built into base** (`DropUnusedDepthOn()` in `render/draw.cpp`). |
| 2 | `Usf4InitializeHardwareDevice` (`sub_82201978`) + dynamic `VdGlobalDevice` (`0x820007F4`/`0x820007F8`) + `kGlobalQwordVa` (`0x82AB4D40`) | **Reapplied** in `app/src/renut_engine/gpu/d3d/hooks/device.cpp`. |
| 3 | `Usf4EndTilingSegment_hook` (`sub_82204310`) + `usf4_single_tile` | **Reapplied** in `device.cpp` (`app/src/usf4_tiling.cpp` preserved). |
| 4 | USF4 D3D hook addresses (`sub_821F*` / `sub_8264*` / `sub_821E*`) | **Completed across all 5 hook files** (`state.cpp`: 255, `draw.cpp`: 8, `resource.cpp`: 1, `shader.cpp`: 5, `device.cpp`: 15; **273 unique active hooks, 0 duplicates**; Katamari-only hooks parked as `BANJO_RENUT_UNHOOKED_HOOK`). |
| 5 | `reblue-XenosRecomp` fixes (`FOG0`, missing interpolators → `TEXCOORDN`, constant-swizzle fetches) | **Already built into base** (`renut_interpolators.h`, `shader_recompiler.cpp` `readsFetch` / `printDstSwizzle01`). |
| 6 | `usf4_button_icons` upload hook (`render/textures.cpp`) + static linear textures | **`usf4_button_icons` reapplied** in `render/textures.cpp` (lines 1678–1694). `usf4_renut_static_linear_textures` intentionally superseded by base **store cards** (`card_reach.h` / `tt_texture_page_hashes`). |
| 7 | `usf4_late_input` / `NoteFrameLimiterSlack` (`backend/render_thread.{h,cpp}`) | **Reapplied** (`g_limiter_slack_us` + `NoteFrameLimiterSlack()`). |

## Manifests & Integrity

- `app/usf4_manifest.toml`: **untouched** (identical to `main`).
- `app/overrides.toml`: **untouched** (identical to `main`).
- Remaining Katamari-specific files inside `app/src/renut_engine/gpu/d3d/hooks/` (non-device files `draw.cpp`, `resource.cpp`, `shader.cpp`, `state.cpp`) must be remapped to USF4's XDK `2.0.21256` addresses before compiling against `app/generated/`.

## Phase 2 Progress (with USF4 `Default.xex`, Title ID `434307FC`)

- Extracted `Default.xex` (`434307FC`, Media ID `7E76B603`, Version `0.0.0.5`, entry `0x82212AE0`, image size `0x00DD0000`) from `Ultra Street Fighter IV (World) (En,Ja,Fr,De,Es,It,Ko).iso`.
- Fixed Clang 22 / libstdc++ 12 `constexpr std::u16string` `static_assert` in `sdk/src/kernel/xam/xam_info.cpp` and built host `rexglue` (`sdk/out/linux-amd64/rexglue`).
- Ran `rexglue codegen` with `REXGLUE_DUMP_IMAGE=out/renut_image.bin` (305 files, 157 MB in `app/generated/default/`).
- Fixed `tools/leaf_dead_stores.py` (optional `app/src/cpu/hot/hand.txt`) and `tools/post_codegen.py` (`game_xex()` now checks `app/usf4_manifest.toml` so `ro_constants` passes `--xex`).
- Ran all **92 steps** of `tools/post_codegen.py --gen app/generated/default` (exit 0):
  - `ro_constants`: 561 import records in `Default.xex` preserved (77 kernel import loads protected vs. no `--xex`).
  - `indirect_calls`: 27,412 `bctrl` sites + 876 `bctr` tail calls.
  - `loop_barriers`: 10,510 / 32,009 loop headers freed.
  - `direct_calls`: 129,587 direct calls (393 hooked addresses respected).
  - `dead_lr_stores`: 13,816 unread return-address writes removed.
  - `guest_cas` (661), `guest_fences` (16 `sync`, 165 `lwsync`, 18 `eieio`), `flush_mode_flow` (6,401 proven), `vec_byteswap` (12,701), `float_loads` (16,152 + 524/257 any-mode), `loop_locals` (7,727 loops), `leaf_locals` (790 leaves), `inline_leaves` (6,070 tiny leaves → 3,440 inline copies), `store_cards` (155k+ cards, 121,811 stack stores + 1,286 unread-page stores left plain), `dot_merge` (293), `vec_unaligned_loads` (81), `vec_dcbz_zva` (82), `second_reads` (12,269).
- Built host tools:
  - `uam 1.1.0` (**patch 43**) → `out/deko3d_tools/dkp-uam-build/uam`
  - `glslangValidator` → `out/glslang/StandAlone/glslangValidator`
- Cleaned all 9 remaining active Katamari addresses in `app/src/renut_engine/gpu/d3d/hooks/{device,draw,resource}.cpp` (0 active leftover addresses remaining; `sub_824EFBC8`/`sub_824F0150` guarded with `#if 0`).
- Verification: `tools/tests/duplicate_hooks_test.py` → `ok (98 files, 12 hooked functions, 0 pairs in files not built together)`.

## Phase 3 Completed: Switch NRO Built with Renut + deko3d (`uam` patch 43, NO NVK)

- **Output artifacts:**
  - `out/nx/usf4.nro` (**50 MB**, `Ultra Street Fighter IV`, Author `Thorhax`, Version `0.8.1`, deko3d-only via `REXGLUE_SWITCH_NO_NVK=ON` + `PLUME_SWITCH_NVK_LINK=OFF`).
  - `out/nx/usf4` (**120 MB** unstripped ELF with `-g1 -gdwarf-4` for addr2line / console profiling).
  - `out/nx/usf4.nacp` (**16 KB**).
- **Toolchain & host tools built:**
  - devkitA64 GCC 16.1.0 + libnx (`/opt/devkitpro`).
  - `out/deko3d_tools/dkp-uam-build/uam` (**patch 43**).
  - `out/deko3d_tools/dkp-spirv-cross-build/spirv-cross` (CLI wrapper built from `app/thirdparty/spirv-cross` with `-DSPIRV_CROSS_COMPUTE_450=0`).
  - `out/glslang/StandAlone/glslangValidator`.
  - DXC (`/home/mark/tools/bin/dxc`) wired via `-DRENUT_DXC=...` (patched `app/src/renut_engine/gpu/gpu.cmake` to honor a pre-set `RENUT_DXC`).
  - `out/pyvenv` with `xxhash` for `gpu.cmake` Python tools.
- **Fixes applied to build cleanly against `renut_nx_ultimate_base 4ed568fb`:**
  - `app/cmake/sa2_renut_gpu.cmake`: added `PLUME_SWITCH_NVK_LINK=OFF` under `REXGLUE_SWITCH_NO_NVK`, and enabled **`KATAMARI_RENUT_HOOKS=1`** so all 273 USF4 D3D hooks and `BANJO_RENUT_HOOK_SHARED` exports are active.
  - Restored `app/src/renut_engine/gpu/sa2_renut_yield.h` and `app/src/renut_engine/gpu/banjo_shared_hooks.h` from `main`.
  - Copied base headers `app/src/banjo_switch_default.h`, `app/src/cpu/{banjo_enhancements,cast_sites,card_reach}.h`, `app/src/profiler/{profiler,switch_cpu_profiler}.h`, `app/src/me/masseffect/banjo_pmull_fingerprint.h`.
  - Added `app/src/usf4_ultimate_bridge.cpp` (cvars & profiling/stats/output bridge definitions) and registered it in `app/CMakeLists.txt`.
  - Fixed `device.cpp` (`RingSinkSize()`, shared hooks `sub_821FAA00`/`sub_821F54E0`), `draw.cpp` (shared hooks `sub_821F4B88`/`sub_821F4FA0`/`sub_821F40A0`), `state.cpp` (removed duplicate `UNHOOKED_HOOK` declarations for `sub_82B96538`/`sub_8264D8C8`), `resource.cpp` (temporary `GameXMemFree` no-op with `TODO(usf4)`).
  - Compatibility guards in `usf4_frame_counter.cpp` (`wait_watch.h`, `SetCpuGpuOverride`), `usf4_late_input.cpp` (`rex/input/read_hook.h`), `me_native_system.cpp`, and `sa2_native_draws.cpp`.
- **Native discovery:** `tools/natives_find.py out/renut_image.bin --xdk 2.0.21256 --csv out/natives_found.csv` found **85 candidates**, including exact matches for `SetVertexShaderConstantF` (`821E5610`), `SetPixelShaderConstantF` (`821E56E8`), `state flush` (`821FF310`), and 5 `ChunkCopy` variants (`82213020`, `82213344`, `82213810`, `82213BA0`, `822140C0`).

## Phase 4 Completed: Console Verification & Stock-Clock Optimization

- **D3D/Renut USF4 fixes:**
  - Wired `GameXMemFree` in `app/src/renut_engine/gpu/d3d/hooks/resource.cpp` to USF4's real `XMemFree` (`sub_8221AC98`).
  - Remapped `d3d.h`, `d3d_native.h`, `d3d_native_setters.h`, `d3d_native_state.cpp`, and `backend/queued.cpp` (`kDeltaReadChunks.count == 38`) to USF4 XDK `2.0.21256` offsets.
  - Disabled colliding N&B/Katamari state-setter hook table in `app/src/renut_engine/gpu/d3d/hooks/state.cpp` (`#if 0`) while keeping shared occlusion/diagnostic helpers compiled.
- **Switch SDK fixes:**
  - `sdk/src/filesystem/devices/host_path_device.cpp`: short-circuit missing exact lookups in plain-names-only writable folders on Switch (`O(N^2)` save-creation stall fix for USF4's 314 save files).
  - `sdk/include/rex/input/device_places.h`: allow devices sharing the same `player_number` (Switch Handheld + `No1`) to merge onto Player 1 while `No2` becomes Player 2.
- **CPU optimizations & profiler:**
  - `app/src/usf4_native_math.cpp`: native NEON/host replacements for USF4's hottest 4x4 matrix, vec3 transform, and `sin`/`cos`/`sincosf` routines.
  - `app/indirect_promotions.txt`: 459 promoted indirect call sites (85.5% coverage), plus `app/src/cpu/usf4_indirect_census.cpp` (behind `USF4_INDIRECT_CENSUS_SWITCH`).
  - `app/src/cpu/hot/localized_bulk.txt` + guarded `app/src/cpu/banjo_hot_shard_0..11.cpp` (and `CMakeLists.txt` guard so clean checkouts without `app/generated/hot/` build).
  - `app/src/profiler/cpu_profiler_switch.cpp`: 500 Hz Switch CPU sampling profiler (`banjo_cpu_profiler = false` by default).
  - `USF4_SWITCH_SELECTIVE_LTO` and `thread_event_pulse_exact = true`.
- **Measured Switch hardware results (zero CPU overclock, `1020 MHz`):**
  - **Handheld (`460.8 MHz` GPU / `1331.2 MHz` RAM):** `648p` internal 3D → **MAKO Scaler** (`1.0`, `AA Off`) → `720p` with native `720p` HUD holds **60 FPS** in combat at **`12.46–13.27 ms` GPU** (`~3.5–3.8 ms` headroom). Phase 2 clean Deko3D flags (`renut_resolve_cond_copy`, `renut_copy_shared_image`, `renut_clear_repeat_keeps_zcull`, `renut_zcull_clear_at_bind`, alongside `ssasr_handover_pingpong` and `sasrt_gpu_lazy_depth_resolve`) saved **`-0.91 ms` GPU** vs Phase 1; `renut_deko3d_tiled_passes = 0` (`+0.35 ms` regression when `8`) and `renut_unseen_passes = false` (`0` hits) are kept off.
  - **Docked (`768 MHz` GPU / `1600 MHz` RAM):** fixed `720p` internal 3D → **MAKO Scaler** (`1.0`, `AA Off`) → `1080p` with native `1080p` HUD.
  - **Offline DKSH shader cache:** `9,565` pipeline variants precompiled offline with PC `uam` (`deko3d_variant_predict.py` + `deko3d_variant_cache.py`), loading in **`13–14 ms`** with **`0 ms`** blocking shader compiles.
