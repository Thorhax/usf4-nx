// Bridge definitions for symbols expected by renut_nx_ultimate_base (4ed568fb) in USF4.
#include <atomic>
#include <chrono>
#include <cstddef>
#include <cstdint>
#include <string>

#include <rex/cvar.h>

#include "cpu/banjo_enhancements.h"
#include "cpu/cast_sites.h"
#include "profiler/profiler.h"
#include "profiler/switch_cpu_profiler.h"

// Global state symbols referenced by Renut base modules.
std::atomic<uint64_t> g_banjo_game_frames{0};
extern "C" {
uint32_t g_banjo_store_cards = 0;
uint32_t g_banjo_card_groups = 0;
}
std::atomic<int> g_renut_lsfg_hold_fps{0};

// Legacy cvars referenced by banjo_renut_tuning.cpp / wake_boost.h.
REXCVAR_DEFINE_INT32(renut_wake_priority, 0, "Renut", "Wake boost priority");
REXCVAR_DEFINE_INT32(banjo_ring_core, 1, "Banjo", "Ring thread core");
REXCVAR_DEFINE_INT32(banjo_background_compile_core, 2, "Banjo", "Background shader compile core");
REXCVAR_DEFINE_INT32(banjo_prewarm_threads, 1, "Banjo", "Prewarm thread count");
REXCVAR_DEFINE_BOOL(banjo_gpu_nvk_draw_contract, true, "Banjo", "NVK draw contract");
REXCVAR_DEFINE_BOOL(masseffect_native_nvk_emission, true, "MASSEFFECT", "NVK emission");
REXCVAR_DEFINE_BOOL(masseffect_native_nvk_cbufs, true, "MASSEFFECT", "NVK cbufs");
REXCVAR_DEFINE_BOOL(masseffect_native_nvk_dynamic, true, "MASSEFFECT", "NVK dynamic state");
REXCVAR_DEFINE_BOOL(masseffect_native_nvk_preload, true, "MASSEFFECT", "NVK preload");
REXCVAR_DEFINE_INT32(masseffect_native_nvk_measure, 64, "MASSEFFECT", "NVK measure");
REXCVAR_DEFINE_BOOL(masseffect_native_set4_differences, true, "MASSEFFECT", "Set4 differences");
REXCVAR_DEFINE_BOOL(banjo_gpu_bool_spec, true, "Banjo", "Bool specialization");
REXCVAR_DEFINE_BOOL(banjo_gpu_blend_skip, true, "Banjo", "Blend skip");
REXCVAR_DEFINE_BOOL(banjo_gpu_tess_grid, true, "Banjo", "Tess grid");
REXCVAR_DEFINE_BOOL(banjo_cpu_profiler, false, "Banjo", "Switch 500Hz CPU sampling profiler");

namespace banjo {
bool EnhancementActive(EnhancementGroup, bool default_value) { return default_value; }
void CodegenChecksReport(int) {}
namespace hot {
void Report() {}
}  // namespace hot
namespace profiler {
void FrameBoundaryAtSwap(std::chrono::steady_clock::time_point) {}
void SetGpuFrameMs(double) {}
void SetRenderThreadMs(double) {}
void RecordHostPresent() {}
ProcessCpuUsage QueryProcessCpuUsage() { return {}; }
std::string ThreadCpuUsage() { return {}; }
}  // namespace profiler
}  // namespace banjo

#if defined(__SWITCH__)
extern "C" {
void RexSwitchAppThreadCreated(uint32_t handle) {
  os::switch_cpu_profiler::RegisterThread(handle, "thread");
}
void RexSwitchAppThreadNamed(uint32_t handle, const char* name) {
  os::switch_cpu_profiler::RegisterThread(handle, name);
}
void RexSwitchAppThreadClosed(uint32_t handle) {
  os::switch_cpu_profiler::UnregisterThread(handle);
}
}  // extern "C"

namespace usf4 {
void StartSwitchCpuProfiler() {
  os::switch_cpu_profiler::RegisterCurrentThread("main");
  os::switch_cpu_profiler::Start(REXCVAR_GET(banjo_cpu_profiler));
}
}  // namespace usf4
#else
namespace os::switch_cpu_profiler {
size_t CopyThreads(ThreadInfo*, size_t) { return 0; }
uint32_t CurrentThreadHandle() { return 0; }
uint64_t CurrentThreadTicks() { return 0; }
uint64_t ThreadTicksOfHandle(uint32_t) { return 0; }
uint64_t TotalThreadTicks() { return 0; }
}  // namespace os::switch_cpu_profiler
#endif

namespace renut::cast_sites {
void Apply(bool) {}
}  // namespace renut::cast_sites

namespace ssasr_alloc_census {
std::atomic<bool> g_on{false};
std::string Report(double) { return {}; }
}  // namespace ssasr_alloc_census

double BlurFrameCapNow() { return 0.0; }
double renutFrameLimit() { return 0.0; }

extern "C" void RexSwitchHoldOutput() {}
extern "C" void RexSwitchReleaseOutput() {}
