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

## Remaining Steps (Phases 3–4)

1. Build host `spirv-cross` (`out/deko3d_tools/dkp-spirv-cross-build/spirv-cross`) and full PC/Switch NRO build (`USF4_RENUT_RENDERER=ON`).
2. Extract full game assets if needed for shaders (`usf4_renut_shader_dump.py` / `extract_game_shaders.py`), regenerate `deko3d_glsl.bin` and DKSH v2 cache (`tools/deko3d_variant_cache.py` + `deko3d_dksh_dict.py`).
3. Run `tools/natives_find.py` against `Default.xex` (XDK `2.0.21256`) and integrate qualifying natives (≤ 80 % cycles via `llvm-mca`).
4. Run verification suite (`renut_direct_verify`, `tt_*_verify`, `banjo_renut_store_cards_verify`) and console A/B (`renut_direct = true` vs `false`) at **stock clocks** (handheld & docked); configure dynamic resolution / FSR 3.1 default for handheld stock clocks.
