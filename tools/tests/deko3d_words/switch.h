// A stand-in for libnx, just what plume's deko3d command list file and its headers name (host builds of the differential test).
#pragma once
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
typedef uint8_t u8; typedef uint16_t u16; typedef uint32_t u32; typedef uint64_t u64; typedef int32_t s32; typedef int64_t s64;
typedef u32 Result; typedef u32 Handle;
#define R_SUCCEEDED(r) ((r) == 0)
#define R_FAILED(r) ((r) != 0)
#define R_MODULE(r) ((r) & 0x1FF)
#define R_DESCRIPTION(r) (((r) >> 9) & 0x1FFF)
#define MAKERESULT(m, d) (((m) & 0x1FF) | ((d) & 0x1FFF) << 9)
enum { Module_LibnxNvidia = 348, LibnxNvidiaError_Timeout = 4 };
struct NvNotification { u64 timestamp; u32 info32; u16 info16; u16 status; };
struct NvError { u32 type; u32 info[31]; };
struct NvChannel { u32 fd; bool has_init; };
struct NvGpuChannel { NvChannel base; u32 num_entries; };
static inline Result nvGpuChannelGetErrorNotification(NvGpuChannel *, NvNotification *) { return 1; }
static inline Result nvGpuChannelGetErrorInfo(NvGpuChannel *, NvError *) { return 1; }
// (recorded: a clean or flush left out, or of another range, is seen only by the hardware)
void mockCache(int kind, const void *at, size_t bytes);
static inline void armDCacheFlush(void *p, size_t n) { mockCache(1, p, n); }
static inline void armDCacheClean(void *p, size_t n) { mockCache(2, p, n); }
struct NWindow { u32 slots_configured, format; };
static inline NWindow *nwindowGetDefault() { static NWindow w{}; return &w; }
static inline bool nwindowIsValid(NWindow *w) { return w != nullptr; }
static inline Result nwindowGetDimensions(NWindow *, u32 *w, u32 *h) { *w = 1280; *h = 720; return 0; }
static inline Result nwindowSetDimensions(NWindow *, u32, u32) { return 0; }
struct MemoryInfo { u64 addr, size; u32 type, attr, perm, device_refcount, ipc_refcount, padding; };
static inline Result svcQueryMemory(MemoryInfo *, u32 *, u64) { return 1; }
