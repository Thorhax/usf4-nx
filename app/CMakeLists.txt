# Ultra Street Fighter IV (Xbox 360): static recompilation host application.
#
# The game code is not in this repository: run the code generator first (tools/codegen.sh), which writes generated/
# from your own Default.xex together with the CMake glue (generated/rexglue.cmake, made by `rexglue codegen`).
#
# Stage 3, PC (Linux):
#   cmake -S app -B out/pc -G Ninja -DCMAKE_BUILD_TYPE=RelWithDebInfo -DCMAKE_C_COMPILER=clang \
#         -DCMAKE_CXX_COMPILER=clang++ -DCMAKE_C_FLAGS=-march=x86-64-v2 -DCMAKE_CXX_FLAGS=-march=x86-64-v2
#   cmake --build out/pc

cmake_minimum_required(VERSION 3.25)
project(usf4 LANGUAGES CXX)

set(CMAKE_CXX_STANDARD 23)
set(CMAKE_CXX_STANDARD_REQUIRED ON)

# banjo-nx (from peggle2-nx, 2026-10-13): devkitA64 GCC 16.1 -mearly-ra=all miscompiles AArch64 NEON tbl (vperm).
option(BANJO_SWITCH_EARLY_RA "Leave GCC's AArch64 early register allocation pass on (Switch; miscompiles)" OFF)
if(REXGLUE_PLATFORM_SWITCH AND NOT BANJO_SWITCH_EARLY_RA)
    add_compile_options(-mearly-ra=none)
    add_link_options(-mearly-ra=none)
endif()
option(BANJO_SWITCH_OUTLINE_ATOMICS "Switch: GCC's out-of-line atomic helpers (OFF writes them inline)" OFF)
if(REXGLUE_PLATFORM_SWITCH AND NOT BANJO_SWITCH_OUTLINE_ATOMICS)
    add_compile_options(-mno-outline-atomics)
endif()

# renut_nx_ultimate_base Switch CPU compile-time optimizations (ON by default in the base):
#   - REX_FPCR_ONE_MODE + REX_FPCR_SET_AT_START: keeps host FPCR flush mode on (eliminates 8,700 msr fpcr switches
#     and unlocks AArch64 fast float loads / REX_RO_TINY in usf4_pch.h and diet_ops.h; InitHost sets it at thread start).
#   - REX_VMX_FAST_ESTIMATES + REX_VMX_FUSED_MADD + REX_RSQRT_ONE_STEP: AArch64 NEON hardware estimates & 1-step rsqrt.
#   - REX_NX_SNAN_PASS: float copies keep sNaN bits like Xenon (no QuietSingleBits compare/select).
#   - REX_CARD_VIEWS_ONLY + REX_CARD_DIRECT + REX_CARD_BIT_TEST + REX_CARD_STRAIGHT + REX_QUIET_CARDS: fast store cards.
#   - REX_INDIRECT_SHARED: 2048-word fast indirect target table + shared slow path (RexSiteAnchor / rex_targets).
#   - REX_TEXT_ALL_QUIET: quiet assembly text loops.
if(REXGLUE_PLATFORM_SWITCH)
    option(BLUR_FPCR_ONE_MODE "All guest float code in flush mode (no FPCR switches)" ON)
    option(RENUT_FPCR_SET_AT_START "One flush mode: set at thread start only" ON)
    option(SASRT_VMX_FAST_ESTIMATES "VMX estimates as AArch64 NEON instructions" ON)
    option(SASRT_VMX_FUSED_MADD "VMX vmaddfp/vnmsubfp as single fused multiply-add" ON)
    option(RENUT_RSQRT_ONE_STEP "Switch: vrsqrtefp with one Newton step" ON)
    option(RENUT_SNAN_PASS "Float copies keep sNaN bits like Xenon" ON)
    option(BLUR_CARD_VIEWS_ONLY "Store cards only for Renut views" ON)
    option(RENUT_CARD_DIRECT "Store cards: direct test, no card runs" ON)
    option(RENUT_CARD_BIT_TEST "Store cards: address sign bit test" ON)
    option(RENUT_CARD_STRAIGHT "Store cards: straight card lookup" ON)
    option(RENUT_QUIET_CARDS "Switch: quiet assembly card mark" ON)
    option(RENUT_INDIRECT_SHARED "Switch: shared indirect call slow path + 2048-word cache" ON)
    option(RENUT_QUIET_TEXT "Switch: quiet assembly text loops" ON)
    option(USF4_INDIRECT_CENSUS_SWITCH "Temporary Switch indirect-call census" OFF)
    if(USF4_INDIRECT_CENSUS_SWITCH)
        add_compile_definitions(USF4_INDIRECT_CENSUS_SWITCH)
    endif()
    if(BLUR_FPCR_ONE_MODE)
        add_compile_definitions(REX_FPCR_ONE_MODE)
    endif()
    if(RENUT_FPCR_SET_AT_START)
        add_compile_definitions(REX_FPCR_SET_AT_START)
    endif()
    if(SASRT_VMX_FAST_ESTIMATES)
        add_compile_definitions(REX_VMX_FAST_ESTIMATES)
    endif()
    if(SASRT_VMX_FUSED_MADD)
        add_compile_definitions(REX_VMX_FUSED_MADD)
    endif()
    if(RENUT_RSQRT_ONE_STEP)
        add_compile_definitions(REX_RSQRT_ONE_STEP)
    endif()
    if(RENUT_SNAN_PASS)
        add_compile_definitions(REX_NX_SNAN_PASS)
    endif()
    if(BLUR_CARD_VIEWS_ONLY)
        add_compile_definitions(REX_CARD_VIEWS_ONLY)
    endif()
    if(RENUT_CARD_DIRECT)
        add_compile_definitions(REX_CARD_DIRECT)
    endif()
    if(RENUT_CARD_BIT_TEST)
        add_compile_definitions(REX_CARD_BIT_TEST)
    endif()
    if(RENUT_CARD_STRAIGHT)
        add_compile_definitions(REX_CARD_STRAIGHT)
    endif()
    if(RENUT_QUIET_CARDS)
        add_compile_definitions(REX_QUIET_CARDS)
    endif()
    if(RENUT_INDIRECT_SHARED)
        add_compile_definitions(REX_INDIRECT_SHARED)
    endif()
    if(RENUT_QUIET_TEXT)
        add_compile_definitions(REX_TEXT_ALL_QUIET)
    endif()
endif()

# The SDK is built from source in this repository unless another tree is given.
set(REXSDK_DIR "${CMAKE_CURRENT_SOURCE_DIR}/../sdk" CACHE PATH "Path to the ReXGlue SDK source tree")

if(NOT EXISTS "${CMAKE_CURRENT_SOURCE_DIR}/generated/rexglue.cmake")
    message(FATAL_ERROR "app/generated/rexglue.cmake is missing: run tools/codegen.sh first")
endif()
include(generated/rexglue.cmake)

# The build re-runs the generator by itself whenever an input in codegen.d changes (manifest, toml, xex, the generator
# binary). That rewrites app/generated and would silently drop the codegen flavour's post-codegen steps (no-volatile
# pch + loop barriers, direct calls): they are appended to the same command (sa2-nx). The Switch cross build has no
# generator target, so this only applies on the PC.
if(TARGET usf4_codegen)
    find_package(Python3 COMPONENTS Interpreter REQUIRED)
    add_custom_command(OUTPUT "${CMAKE_CURRENT_SOURCE_DIR}/generated/default/codegen.build.stamp" APPEND
        COMMAND "${CMAKE_COMMAND}" -E env "REXSDK_DIR=${REXSDK_DIR}"
                "${Python3_EXECUTABLE}" "${CMAKE_CURRENT_SOURCE_DIR}/../tools/post_codegen.py")
endif()

set(USF4_SOURCES
    src/main.cpp
    # Linux: logs fatal host signals the SDK does not report (illegal instruction, ...) with the executable offset.
    src/usf4_crash_log.cpp
    # Still snapshots of the game image for testing (cvar usf4_snapshot_s).
    src/usf4_snapshot.cpp
    # Scripted gamepad on player 1 for automated tests (cvars usf4_input_script, usf4_input_script_file).
    src/usf4_script_input.cpp
    # Presented frames per second in the log (hook on the game's Direct3D swap, sub_821FAA00).
    src/usf4_frame_counter.cpp
    # Recordings of the game image for frame-by-frame comparisons (sa2-nx's recorder: sa2_video_s, lockstep).
    src/sa2_capture.cpp
    # CPU cycles per thread over a lockstep capture (PC; an empty function elsewhere; from sa2-nx).
    src/profiler/sa2_thread_cycles_pc.cpp
    # Stage 4: the native renderer (src/me, sa2-nx's copy of masseffect-nx's PM4-ring Vulkan renderer as adapted by
    # banjo-nx; files kept as in sa2-nx so its fixes can be taken over). It replaces the emulated Xenos GPU with
    # sa2_renderer_native = true; off by default until it draws USF4 right.
    src/me/me_native_system.cpp
    src/me/me_ring_wait.cpp
    src/me/me_renderdoc.cpp
    src/me/native/sa2_native_draws.cpp
    src/me/native/sa2_deferred_recording.cpp
    src/me/native/sa2_native_targets.cpp
    src/me/native/sa2_native_shaders.cpp
    src/me/native/sa2_native_textures_pool.cpp
    src/me/native/sa2_shader_library.cpp
    src/me/native/sa2_native_glue.cpp
    # USF4's Direct3D addresses (shader load, Draw*) and the shader container dump (usf4_dump_shaders).
    src/me/usf4_me_hooks.cpp
    # Mid-function hooks of overrides.toml ([[midasm_hook]]): one tile instead of predicated tiling (usf4_single_tile).
    src/usf4_tiling.cpp
    src/usf4_gpu_wait.cpp
    src/usf4_job_pop_yield.cpp
    src/usf4_job_wait.cpp
    # Switch button icons in place of the Xbox ones, for both renderers (usf4_button_icons).
    src/usf4_button_icons.cpp
    # ...and Switch button names on the controller settings screen (the game's string tables, at inflate).
    src/usf4_button_names.cpp
    # Late input for the native renderer (usf4_late_input; Renut has its own).
    src/usf4_late_input.cpp
    src/usf4_native_copy.cpp
    # The SA2-only parts of the renderer glue that are not ported (native Direct3D layer, census): off.
    src/me/usf4_api_stubs.cpp
    # Render resolution per console mode (docked / handheld) and MSAA: sa2_render_height_*, sa2_msaa.
    src/me/sa2_render_mode.cpp
    # Switchable enhancements (sa2-nx docs/enhancements.md): masters sa2_cpu_enhancements / sa2_noncpu_enhancements.
    src/cpu/sa2_enhancements.cpp
    src/cpu/usf4_indirect_census.cpp
    src/cpu/sa2_gpu_boost.cpp
    # Bridge symbols for renut_nx_ultimate_base (4ed568fb) on USF4.
    src/usf4_ultimate_bridge.cpp
)
if(NOT REXGLUE_PLATFORM_SWITCH)
    # Switch profiler counters the native renderer calls (no-ops on PC).
    list(APPEND USF4_SOURCES src/me/me_pc_stubs.cpp)
    # Sampling CPU profiler for PC tests (from nfsmw-nx via banjo-nx and sa2-nx).
    list(APPEND USF4_SOURCES src/profiler/sa2_cpu_profile_pc.cpp)
endif()

# Diagnostic builds only (temporary hooks generated under out/diag): extra sources, empty by default.
set(USF4_EXTRA_SOURCES "" CACHE STRING "Extra source files for diagnostic builds (empty for normal builds)")
if(USF4_EXTRA_SOURCES)
    list(APPEND USF4_SOURCES ${USF4_EXTRA_SOURCES})
endif()

if(WIN32)
    add_executable(usf4 WIN32 ${USF4_SOURCES})
else()
    add_executable(usf4 ${USF4_SOURCES})
endif()

# The Thorhax intro video at startup (app/thorhax_intro; plays on the Switch only).
include(thorhax_intro/thorhax_intro.cmake)
thorhax_intro_add(usf4)

# The codegen flavour (tools/codegen.sh --flavor) names the build in the first "[enh]" log line (sa2-nx).
set(USF4_FLAVOR_FILE "${CMAKE_CURRENT_SOURCE_DIR}/generated/codegen_flavor.txt")
set(USF4_BUILD_FLAVOR "classic codegen")
if(EXISTS "${USF4_FLAVOR_FILE}")
    file(READ "${USF4_FLAVOR_FILE}" USF4_BUILD_FLAVOR)
    string(STRIP "${USF4_BUILD_FLAVOR}" USF4_BUILD_FLAVOR)
    set_property(DIRECTORY APPEND PROPERTY CMAKE_CONFIGURE_DEPENDS "${USF4_FLAVOR_FILE}")
endif()
set_source_files_properties(src/cpu/sa2_enhancements.cpp PROPERTIES
    COMPILE_DEFINITIONS "SA2_BUILD_FLAVOR=\"${USF4_BUILD_FLAVOR}\"")

# Link the SDK. Stage 3 draws with ReXGlue's Xenos GPU emulation; the native renderer replaces it in stage 4.
rexglue_setup_target(usf4 GPU_PLUGINS xenos)
# An emulator (Ryujinx) starts NROs without argv[0]: the SDK then takes the NRO's usual place on the SD for its folder
# (sdk/src/core/filesystem_posix.cpp, from sa2-nx and banjo-nx). hbloader on the console always passes argv[0].
if(REXGLUE_PLATFORM_SWITCH AND TARGET rexcore)
    target_compile_definitions(rexcore PRIVATE REX_SWITCH_FALLBACK_EXE="/switch/usf4-nx/usf4.nro")
endif()

# Renut's Direct3D-level renderer (reNut by masterspike52, through banjo-nx and sa2-nx; docs/renut-census.md): no PM4
# ring, no EDRAM; plume's Vulkan back end on the PC and banjo-nx's deko3d back end on the Switch. Linked in with this
# option, chosen at boot with sa2_renderer = "renut". Off until it draws USF4 (the Switch build needs its deko3d tools).
option(USF4_RENUT_RENDERER "Link Renut's Direct3D-level renderer (sa2_renderer = renut)" OFF)
if(USF4_RENUT_RENDERER)
    include("${CMAKE_CURRENT_SOURCE_DIR}/cmake/sa2_renut_gpu.cmake")
endif()

# SPIR-V initializers of the native renderer's EDRAM transfer / utility shaders (src/me/native/shaders), compiled
# on the host with glslangValidator (built from the SDK's glslang into out/glslang: cmake -S sdk/thirdparty/glslang -B out/glslang, target glslangValidator). The Switch build
# uses the same host tool: SPIR-V is platform independent.
set(SA2_GLSLANG_VALIDATOR "${CMAKE_CURRENT_SOURCE_DIR}/../out/glslang/StandAlone/glslangValidator${CMAKE_EXECUTABLE_SUFFIX}"
    CACHE FILEPATH "Host glslangValidator")
set(SA2_GENERATED_SHADER_DIR "${CMAKE_CURRENT_BINARY_DIR}/generated-shaders")
set(SA2_EDRAM_SHADER_INCLUDES)
foreach(_shader sa2_edram_7e3_to_rgba8 sa2_edram_rgba8_to_7e3 sa2_edram_16f_to_16f me_resolve_exp_bias me_edram_depth_to_rgba8 me_edram_depth_to_16f me_edram_import me_edram_color_to_depth me_edram_depth_to_depth me_edram_depth_to_stencil me_edram_color_to_stencil me_edram_depth_to_depth_msaa2 me_edram_depth_msaa2_to_depth_1x me_edram_depth_to_stencil_msaa2 me_edram_depth_msaa2_to_stencil_1x me_edram_raw64_to_rgba8 me_edram_rgba8_to_raw64 me_edram_raw64_to_16f me_edram_16f_to_raw64 me_edram_raw64_to_raw64 me_edram_depth_to_raw64 me_edram_raw64_to_depth me_depth_resolve_guestspace me_depth_resolve_guestspace_msaa2 me_edram_stencil_to_buffer me_edram_stencil_msaa2_to_buffer me_edram_color_stencil_to_buffer me_edram_color_to_color me_edram_r64_to_r64 sa2_resolve_copy sa2_depth_resolve_ms)
    set(_extension comp)
    if(_shader STREQUAL "me_edram_import")
        set(_extension vert)
    elseif(_shader MATCHES "^me_edram_(color_to_depth|depth_to_depth|depth_to_stencil|color_to_stencil|depth_to_depth_msaa2|depth_msaa2_to_depth_1x|depth_to_stencil_msaa2|depth_msaa2_to_stencil_1x|raw64_to_depth|color_to_color|r64_to_r64)$" OR _shader STREQUAL "sa2_resolve_copy" OR
           _shader STREQUAL "sa2_depth_resolve_ms")
        set(_extension frag)
    endif()
    set(_source "${CMAKE_CURRENT_SOURCE_DIR}/src/me/native/shaders/${_shader}.${_extension}")
    set(_output "${SA2_GENERATED_SHADER_DIR}/${_shader}.inc")
    set(_target_flags)
    if(_shader MATCHES "^me_edram_(stencil_to_buffer|color_stencil_to_buffer|stencil_msaa2_to_buffer|depth_to_depth_msaa2|depth_msaa2_to_depth_1x|depth_to_stencil_msaa2|depth_msaa2_to_stencil_1x)$" OR _shader STREQUAL "me_depth_resolve_guestspace_msaa2")
        set(_target_flags --target-env vulkan1.2)
        set(_output "${SA2_GENERATED_SHADER_DIR}/${_shader}_generated.inc")
    endif()
    add_custom_command(OUTPUT "${_output}"
        COMMAND "${CMAKE_COMMAND}" -E make_directory "${SA2_GENERATED_SHADER_DIR}"
        COMMAND "${SA2_GLSLANG_VALIDATOR}" -V ${_target_flags} -x -o "${_output}" "${_source}"
        DEPENDS "${_source}" VERBATIM)
    list(APPEND SA2_EDRAM_SHADER_INCLUDES "${_output}")
endforeach()
add_custom_target(sa2_edram_shaders DEPENDS ${SA2_EDRAM_SHADER_INCLUDES})
add_dependencies(usf4 sa2_edram_shaders)
target_include_directories(usf4 PRIVATE
    "${SA2_GENERATED_SHADER_DIR}"
    src
    generated
    generated/default
    src/me
    src/me/native
    src/me/native/shaders
    "${REXSDK_DIR}/src/core"
    # Precompiled SPIR-V of the SDK presenter (vulkan_spirv/guest_output_*): the renderer draws into its output.
    "${REXSDK_DIR}/src/ui/shaders")

# CPU-only SDK sources the native renderer reuses (draw-extent estimation, shader microcode interpretation): the
# GPU plugin's private symbols cannot satisfy application-side use.
target_sources(usf4 PRIVATE
    "${REXSDK_DIR}/src/graphics/register_file.cpp"
    "${REXSDK_DIR}/src/graphics/format/ucode.cpp"
    "${REXSDK_DIR}/src/graphics/pipeline/shader/interpreter.cpp")
if(REXGLUE_PLATFORM_SWITCH)
    target_sources(usf4 PRIVATE src/profiler/cpu_profiler_switch.cpp)
endif()
target_sources(usf4 PRIVATE src/usf4_native_math.cpp)
if(REXGLUE_PLATFORM_SWITCH AND EXISTS "${CMAKE_CURRENT_SOURCE_DIR}/generated/hot/banjo_hot_bulk_0.inc")
    set(USF4_HOT_SHARDS)
    foreach(_k RANGE 0 11)
        list(APPEND USF4_HOT_SHARDS "src/cpu/banjo_hot_shard_${_k}.cpp")
    endforeach()
    target_sources(usf4 PRIVATE ${USF4_HOT_SHARDS})
    set_source_files_properties(${USF4_HOT_SHARDS} PROPERTIES
        COMPILE_OPTIONS "-O3;-ffp-contract=off;-fno-strict-aliasing")
endif()

# The renderer includes xxhash.h and renderdoc_app.h directly; when the SDK is built from source they are private to
# its libraries.
foreach(_dep xxhash renderdoc)
    if(TARGET ${_dep})
        target_include_directories(usf4 PRIVATE $<TARGET_PROPERTY:${_dep},INTERFACE_INCLUDE_DIRECTORIES>)
    endif()
endforeach()

# Settings template next to the executable, only when there is none yet (the copy there is the user's to edit).
if(NOT REXGLUE_PLATFORM_SWITCH)  # the Switch writes its usf4.toml itself (DefaultConfigFile)
    add_custom_command(TARGET usf4 POST_BUILD
        COMMAND "${CMAKE_COMMAND}" -DSRC=${CMAKE_CURRENT_SOURCE_DIR}/usf4.toml -DDST=$<TARGET_FILE_DIR:usf4>/usf4.toml
                -P "${CMAKE_CURRENT_SOURCE_DIR}/cmake/copy_if_missing.cmake"
        VERBATIM)
endif()

# The SDK compiles itself with these (directory scope), but they do not reach the generated game code, which is
# built in this directory. Fused multiply-add from separate PPC fmul/fadd drifts from the Xbox 360's results, and
# strict aliasing is unsafe for recompiled code (as in sa2-nx).
if(CMAKE_CXX_COMPILER_ID MATCHES "GNU|Clang")
    foreach(target usf4 usf4_recomp)
        if(TARGET ${target})
            target_compile_options(${target} PRIVATE -ffp-contract=off -fno-strict-aliasing)
        endif()
    endforeach()
endif()

# --- Nintendo Switch (stage 5) ------------------------------------------------------------------------------------
# Configure with the devkitA64 toolchain and the Mesa Horizon SDK (docs/building.md, "Switch"):
#   cmake -S app -B out/nx -G Ninja -DCMAKE_BUILD_TYPE=Release
#         -DCMAKE_TOOLCHAIN_FILE=tools/switch/cmake/switch-devkitA64.cmake
#         -DREXGLUE_SWITCH_NVK_SDK=<mesa-...-horizon-sdk>/opt/devkitpro/portlibs/switch -DSA2_GLSLANG_VALIDATOR=<host tool>
# Ported from sa2-nx's app/CMakeLists.txt (the parts that apply: no stage DLL, no PGO profile and no hot-function
# order for USF4 yet).
if(REXGLUE_PLATFORM_SWITCH)
    # usf4_register.cpp is one generated function of ~40,000 SetFunction calls that runs once at startup: GCC -O3
    # spends many minutes on it for nothing measurable (sa2-nx, from sasrt-nx).
    set_property(SOURCE "${CMAKE_CURRENT_SOURCE_DIR}/generated/default/usf4_register.cpp" APPEND PROPERTY
                 COMPILE_OPTIONS -O0)

    # Link-time optimisation of the game code and the app (sa2-nx: nfsmw-nx / UnleashedRecomp-NX's set). The link
    # repeats -ffp-contract=off and -fno-strict-aliasing; xxHash without its aliasing-unsafe default under LTO.
    option(USF4_SWITCH_LTO "Link-time optimisation of the game code and the app (Switch)" ON)
    option(USF4_SWITCH_SELECTIVE_LTO "Selective LTO on only the hottest USF4 TUs and native math (Switch, fast build)" ON)
    set(USF4_SWITCH_LTO_JOBS "4" CACHE STRING "Parallel LTRANS jobs of the Switch LTO link")
    target_compile_definitions(usf4 PRIVATE XXH_FORCE_MEMORY_ACCESS=0)
    if(USF4_SWITCH_LTO)
        foreach(target usf4_recomp usf4)
            if(TARGET ${target})
                target_compile_options(${target} PRIVATE -flto -fno-fat-lto-objects -fipa-pta)
            endif()
        endforeach()
        target_link_options(usf4 PRIVATE -flto=${USF4_SWITCH_LTO_JOBS} -flto-partition=balanced -fipa-pta
                            -ffp-contract=off -fno-strict-aliasing)
        message(STATUS "usf4: Switch LTO on (${USF4_SWITCH_LTO_JOBS} LTRANS jobs)")
    elseif(USF4_SWITCH_SELECTIVE_LTO)
        # Measured hottest Main XThread TUs + native NEON math helpers (banjo_profiler.log combat report):
        # keeps link time fast while inlining Usf4NativeMath_*, __savegprlr_*/__restgprlr_*, and hot cross-TU calls.
        set(USF4_SELECTIVE_LTO_SOURCES
            "${CMAKE_CURRENT_SOURCE_DIR}/src/usf4_native_math.cpp"
            "${CMAKE_CURRENT_SOURCE_DIR}/src/usf4_native_copy.cpp"
        )
        foreach(_idx 2 6 7 10 16 17 20 22 27 28 31 37 43 44 45 50 52 54 56 57 62 69 74 76 80 88 92 93 95 96 97 100 101 103 104 106 112 114 115 117 119 121 123 124 127 131 132 135 138 139 141 143)
            set(_recomp_src "${CMAKE_CURRENT_SOURCE_DIR}/generated/default/usf4_recomp.${_idx}.cpp")
            if(EXISTS "${_recomp_src}")
                list(APPEND USF4_SELECTIVE_LTO_SOURCES "${_recomp_src}")
            endif()
        endforeach()
        set_property(SOURCE ${USF4_SELECTIVE_LTO_SOURCES} APPEND PROPERTY
            COMPILE_OPTIONS -flto -fno-fat-lto-objects)
        target_link_options(usf4 PRIVATE -flto=${USF4_SWITCH_LTO_JOBS} -flto-partition=balanced
                            -ffp-contract=off -fno-strict-aliasing)
        list(LENGTH USF4_SELECTIVE_LTO_SOURCES _num_lto_sources)
        message(STATUS "usf4: Switch selective LTO on (${_num_lto_sources} hot TUs, ${USF4_SWITCH_LTO_JOBS} LTRANS jobs)")
    endif()
    # Line tables for the app's own code, so console crash and profile addresses map to source lines (addr2line on
    # the archived ELF); DWARF 4, as sa2-nx found DWARF 5 mixed up files under LTO. The game code stays without.
    target_compile_options(usf4 PRIVATE -g1 -gdwarf-4)
    target_link_options(usf4 PRIVATE -g1 -gdwarf-4)

    # Fixed settings compiled in, and the player's usf4.toml written next to the NRO when missing.
    file(READ "${CMAKE_CURRENT_SOURCE_DIR}/usf4_switch_defaults.toml" USF4_BUILTIN_CONFIG)
    file(READ "${CMAKE_CURRENT_SOURCE_DIR}/usf4_switch.toml" USF4_PLAYER_CONFIG)
    # Renut (2026-10-23): 720p in both modes. It has no 540p (render scale codes 0-7 are all used); on the console a
    # Training fight is 59.9 fps at 720p docked with the GPU at 845 MHz (~9 ms a frame), and handheld players are taken
    # to run the GPU at 768 MHz or more (~10 ms). The NVK build keeps 540.
    if(USF4_RENUT_RENDERER)
        foreach(var USF4_BUILTIN_CONFIG USF4_PLAYER_CONFIG)
            string(REGEX REPLACE "(sa2_render_height_(handheld|docked) = )540" "\\1720" ${var} "${${var}}")
        endforeach()
        # Renut on deko3d is this build's renderer (2026-10-23 console A/B: 720p 60 fps with GPU 8.4 ms, render thread
        # 2.8 ms, CPU 110 %, against the native renderer's 53 fps at 720p). The core layout stays off (it made the game
        # thread stall more in Ryujinx).
        string(APPEND USF4_BUILTIN_CONFIG "\n# Renut build (app/CMakeLists.txt): Renut's renderer on deko3d.\nsa2_renderer = \"renut\"\nrenut_gpu_backend = \"deko3d\"\nsa2_renut_core_layout = false\n")
    endif()
    set_property(DIRECTORY APPEND PROPERTY CMAKE_CONFIGURE_DEPENDS
                 "${CMAKE_CURRENT_SOURCE_DIR}/usf4_switch_defaults.toml" "${CMAKE_CURRENT_SOURCE_DIR}/usf4_switch.toml")
    configure_file("${CMAKE_CURRENT_SOURCE_DIR}/src/usf4_builtin_config.h.in"
                   "${CMAKE_CURRENT_BINARY_DIR}/builtin_config/usf4_builtin_config.h" @ONLY)
    target_include_directories(usf4 PRIVATE "${CMAKE_CURRENT_BINARY_DIR}/builtin_config")
    target_compile_definitions(usf4 PRIVATE USF4_BUILTIN_CONFIG=1)

    # The homebrew menu's entry (app/icon.jpg: an original 256x256 JPEG made for this port by tools/make_icon.py, no game artwork). A personal
    # app/icon_local.jpg (256x256 JPEG, git-ignored: it may be game artwork) replaces it when present.
    set(USF4_NRO_ICON "${CMAKE_CURRENT_SOURCE_DIR}/icon.jpg")
    if(EXISTS "${CMAKE_CURRENT_SOURCE_DIR}/icon_local.jpg")
        set(USF4_NRO_ICON "${CMAKE_CURRENT_SOURCE_DIR}/icon_local.jpg")
    endif()
    rexglue_switch_add_nro(usf4
        NAME "Ultra Street Fighter IV"
        AUTHOR "Thorhax"
        VERSION "0.8.1"
        ICON "${USF4_NRO_ICON}")
endif()
