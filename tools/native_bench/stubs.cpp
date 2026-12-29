// tabletennis-nx (2026-12-27): what the recompiled code asks of the running game and the bench (replay.cpp) does not have: the
// counters of the generated code's self-checks and their complaint functions. Everything else stays unresolved; a call of it
// ends as "the original cannot run here".
#include <cstdint>
#include <cstdio>

#define COUNTER(NAME) extern "C" { alignas(64) unsigned char NAME[1 << 16]; }
COUNTER(g_rex_call_fwd_checked)
COUNTER(g_rex_diet_census)
COUNTER(g_rex_flush_flow_checked)
COUNTER(g_rex_indirect_census)
COUNTER(g_rex_lr_write_checked)
COUNTER(g_rex_nx_census)
COUNTER(g_rex_promoted_calls)
COUNTER(g_rex_r1_checked)
COUNTER(g_rex_ro_checked)
COUNTER(g_rex_stack_fwd_checked)

namespace {
void Complain(const char* what) {
  static int said = 0;
  if (said++ < 8) std::fprintf(stderr, "  the original's self-check complains: %s\n", what);
}
}  // namespace
#define MISMATCH(NAME) extern "C" void NAME() { Complain(#NAME); }
MISMATCH(RexCallFwdMismatch)
MISMATCH(RexFlushFlowMismatch)
MISMATCH(RexLrWriteMismatch)
MISMATCH(RexPromotedMismatch)
MISMATCH(RexR1Mismatch)
MISMATCH(RexRoMismatch)
MISMATCH(RexStackFwdMismatch)
extern "C" void RexIndirectCensus() {}
extern "C" void RexNxCasCensus() {}
extern "C" void rex_spin_hint() {}
namespace rex::syscount {
void Census(unsigned int, unsigned long long) {}
void CensusDenormalSite(unsigned long long) {}
void CensusFpuRegionEnd(unsigned int) {}
void CensusSite(unsigned int) {}
}  // namespace rex::syscount

// ---- the kernel: named, so that the bench can say what a function wanted (an exception of ours, reported by replay.cpp) -----
extern "C" __declspec(dllimport) void __stdcall RaiseException(unsigned long, unsigned long, unsigned long, const unsigned long long*);
extern "C" const char* tt_bench_missing = nullptr;
namespace {
[[noreturn]] void Missing(const char* what) {
  tt_bench_missing = what;
  RaiseException(0xE0545442, 0, 0, nullptr);
  __builtin_unreachable();
}
}  // namespace
#define KERNEL(NAME) extern "C" void __imp__##NAME() { Missing(#NAME); }
KERNEL(DbgBreakPoint)
KERNEL(DbgPrint)
KERNEL(ExCreateThread)
KERNEL(ExGetXConfigSetting)
KERNEL(ExRegisterTitleTerminateNotification)
KERNEL(ExTerminateThread)
KERNEL(HalReturnToFirmware)
KERNEL(KeBugCheck)
KERNEL(KeBugCheckEx)
KERNEL(KeDelayExecutionThread)
KERNEL(KeEnterCriticalRegion)
KERNEL(KeLeaveCriticalRegion)
KERNEL(KeLockL2)
KERNEL(KeQueryPerformanceFrequency)
KERNEL(KeQuerySystemTime)
KERNEL(KeResetEvent)
KERNEL(KeSetAffinityThread)
KERNEL(KeSetBasePriorityThread)
KERNEL(KeSetEvent)
KERNEL(KeTlsAlloc)
KERNEL(KeTlsFree)
KERNEL(KeTlsGetValue)
KERNEL(KeTlsSetValue)
KERNEL(KeUnlockL2)
KERNEL(KeWaitForSingleObject)
KERNEL(KfAcquireSpinLock)
KERNEL(KfReleaseSpinLock)
KERNEL(KiApcNormalRoutineNop)
KERNEL(MmAllocatePhysicalMemoryEx)
KERNEL(MmFreePhysicalMemory)
KERNEL(MmGetPhysicalAddress)
KERNEL(MmQueryAddressProtect)
KERNEL(MmQueryAllocationSize)
KERNEL(MmQueryStatistics)
KERNEL(NetDll_WSACleanup)
KERNEL(NetDll_WSAGetLastError)
KERNEL(NetDll_WSAStartup)
KERNEL(NetDll_XNetCleanup)
KERNEL(NetDll_XNetGetTitleXnAddr)
KERNEL(NetDll_XNetInAddrToXnAddr)
KERNEL(NetDll_XNetQosListen)
KERNEL(NetDll_XNetQosLookup)
KERNEL(NetDll_XNetQosRelease)
KERNEL(NetDll_XNetStartup)
KERNEL(NetDll_XNetXnAddrToInAddr)
KERNEL(NetDll_accept)
KERNEL(NetDll_bind)
KERNEL(NetDll_closesocket)
KERNEL(NetDll_connect)
KERNEL(NetDll_getsockname)
KERNEL(NetDll_inet_addr)
KERNEL(NetDll_ioctlsocket)
KERNEL(NetDll_listen)
KERNEL(NetDll_recv)
KERNEL(NetDll_recvfrom)
KERNEL(NetDll_send)
KERNEL(NetDll_sendto)
KERNEL(NetDll_setsockopt)
KERNEL(NetDll_socket)
KERNEL(NtAllocateVirtualMemory)
KERNEL(NtCancelTimer)
KERNEL(NtClearEvent)
KERNEL(NtClose)
KERNEL(NtCreateEvent)
KERNEL(NtCreateFile)
KERNEL(NtCreateMutant)
KERNEL(NtCreateSemaphore)
KERNEL(NtCreateTimer)
KERNEL(NtDuplicateObject)
KERNEL(NtFlushBuffersFile)
KERNEL(NtFreeVirtualMemory)
KERNEL(NtOpenFile)
KERNEL(NtQueryDirectoryFile)
KERNEL(NtQueryFullAttributesFile)
KERNEL(NtQueryInformationFile)
KERNEL(NtQueryVirtualMemory)
KERNEL(NtQueryVolumeInformationFile)
KERNEL(NtReadFile)
KERNEL(NtReleaseMutant)
KERNEL(NtReleaseSemaphore)
KERNEL(NtResumeThread)
KERNEL(NtSetEvent)
KERNEL(NtSetInformationFile)
KERNEL(NtSetTimerEx)
KERNEL(NtSuspendThread)
KERNEL(NtWaitForMultipleObjectsEx)
KERNEL(NtWaitForSingleObjectEx)
KERNEL(NtWriteFile)
KERNEL(NtYieldExecution)
KERNEL(ObDereferenceObject)
KERNEL(ObLookupThreadByThreadId)
KERNEL(ObOpenObjectByPointer)
KERNEL(ObReferenceObjectByHandle)
KERNEL(Refresh)
KERNEL(RtlCaptureContext)
KERNEL(RtlCompareMemoryUlong)
KERNEL(RtlFillMemoryUlong)
KERNEL(RtlImageXexHeaderField)
KERNEL(RtlInitAnsiString)
KERNEL(RtlInitializeCriticalSection)
KERNEL(RtlMultiByteToUnicodeN)
KERNEL(RtlNtStatusToDosError)
KERNEL(RtlRaiseException)
KERNEL(RtlUnwind)
KERNEL(VdCallGraphicsNotificationRoutines)
KERNEL(VdEnableDisableClockGating)
KERNEL(VdEnableRingBufferRPtrWriteBack)
KERNEL(VdGetCurrentDisplayGamma)
KERNEL(VdGetCurrentDisplayInformation)
KERNEL(VdGetGraphicsAsicID)
KERNEL(VdGetSystemCommandBuffer)
KERNEL(VdInitializeEDRAM)
KERNEL(VdInitializeEngines)
KERNEL(VdInitializeRingBuffer)
KERNEL(VdInitializeScalerCommandBuffer)
KERNEL(VdIsHSIOTrainingSucceeded)
KERNEL(VdPersistDisplay)
KERNEL(VdQueryVideoFlags)
KERNEL(VdQueryVideoMode)
KERNEL(VdRetrainEDRAM)
KERNEL(VdRetrainEDRAMWorker)
KERNEL(VdSetDisplayMode)
KERNEL(VdSetGraphicsInterruptCallback)
KERNEL(VdSetSystemCommandBufferGpuIdentifierAddress)
KERNEL(VdShutdownEngines)
KERNEL(VdSwap)
KERNEL(XAudioGetSpeakerConfig)
KERNEL(XAudioGetVoiceCategoryVolume)
KERNEL(XAudioGetVoiceCategoryVolumeChangeMask)
KERNEL(XAudioRegisterRenderDriverClient)
KERNEL(XAudioSubmitRenderDriverFrame)
KERNEL(XAudioUnregisterRenderDriverClient)
KERNEL(XGetLanguage)
KERNEL(XGetVideoMode)
KERNEL(XMACreateContext)
KERNEL(XMAReleaseContext)
KERNEL(XMsgCancelIORequest)
KERNEL(XMsgInProcessCall)
KERNEL(XMsgStartIORequest)
KERNEL(XMsgStartIORequestEx)
KERNEL(XNotifyGetNext)
KERNEL(XamAlloc)
KERNEL(XamContentClose)
KERNEL(XamContentCreate)
KERNEL(XamContentCreateEnumerator)
KERNEL(XamContentDelete)
KERNEL(XamContentSetThumbnail)
KERNEL(XamEnumerate)
KERNEL(XamFree)
KERNEL(XamGetExecutionId)
KERNEL(XamGetSystemVersion)
KERNEL(XamInputGetState)
KERNEL(XamInputSetState)
KERNEL(XamLoaderLaunchTitle)
KERNEL(XamLoaderTerminateTitle)
KERNEL(XamNotifyCreateListener)
KERNEL(XamSessionCreateHandle)
KERNEL(XamSessionRefObjByHandle)
KERNEL(XamShowAchievementsUI)
KERNEL(XamShowDeviceSelectorUI)
KERNEL(XamShowDirtyDiscErrorUI)
KERNEL(XamShowFriendsUI)
KERNEL(XamShowGamerCardUIForXUID)
KERNEL(XamShowMessageBoxUIEx)
KERNEL(XamShowPlayerReviewUI)
KERNEL(XamShowSigninUI)
KERNEL(XamUserAreUsersFriends)
KERNEL(XamUserCheckPrivilege)
KERNEL(XamUserCreateAchievementEnumerator)
KERNEL(XamUserCreateStatsEnumerator)
KERNEL(XamUserGetName)
KERNEL(XamUserGetSigninState)
KERNEL(XamUserGetXUID)
KERNEL(XamUserReadProfileSettings)
KERNEL(XamUserWriteProfileSettings)
KERNEL(XamVoiceClose)
KERNEL(XamVoiceCreate)
KERNEL(XamVoiceHeadsetPresent)
KERNEL(XamVoiceSubmitPacket)
KERNEL(XamWriteGamerTile)
KERNEL(XexCheckExecutablePrivilege)
KERNEL(__C_specific_handler)
KERNEL(_vsnprintf)
KERNEL(sprintf)

// One thread: a critical section that nobody else holds. The game's own (sdk) moves lock_count (+16), recursion_count (+20) and
// owning_thread (+24, the guest thread id at r13 + 0x100 -> +0x14C... not known here): entering and leaving restore each other.
extern "C" void __imp__RtlEnterCriticalSection() {}
extern "C" void __imp__RtlLeaveCriticalSection() {}

// The game's threads are title threads: X_PROCTYPE_USER.
extern "C" void __imp__KeGetCurrentProcessType(unsigned long long* ctx, unsigned char*) { ctx[0] = 1; }  // PPCContext begins with r3

// One thread, so nothing to keep out: the level is 0 before a raise, a spin lock is free, and taking and leaving it restore each
// other (the lock's word is not written; the game's own writes it back to 0).
extern "C" void __imp__KeRaiseIrqlToDpcLevel(unsigned long long* ctx, unsigned char*) { ctx[0] = 0; }
extern "C" void __imp__KfLowerIrql() {}
extern "C" void __imp__KeAcquireSpinLockAtRaisedIrql() {}
extern "C" void __imp__KeReleaseSpinLockFromRaisedIrql() {}
extern "C" void __imp__KeTryToAcquireSpinLockAtRaisedIrql(unsigned long long* ctx, unsigned char*) { ctx[0] = 1; }
