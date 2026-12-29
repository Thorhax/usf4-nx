// renut-ultimate (2026-12-11): LLVM BOLT's instrumentation runtime for the Nintendo Switch (docs/bolt-switch.md).
//
// llvm-bolt -instrument links a runtime library into the binary it writes. BOLT's own (bolt/runtime/instr.cpp) is
// written for Linux and macOS: it starts from the ELF entry point, maps its counters with mmap, forks a process to
// write the profile and reads its tables from /proc/self/exe. None of that exists on the Switch, and an NRO starts at
// offset 0 whatever e_entry says. So this runtime does almost nothing itself:
//  - the symbols BOLT requires (__bolt_instr_start, __bolt_instr_fini), which only continue to the original code;
//  - the indirect-call handlers (__bolt_instr_indirect_call / _tailcall), which record each (call site, target) in a
//    table (bolt_rt_switch.c);
//  - a descriptor right after __bolt_instr_start (BOLT writes that address into e_entry) with the places of BOLT's
//    counters and tables, which tools/switch/bolt/bolt_nro.py copies into the app's renut_bolt_info block. The app
//    (app/src/renut_bolt.cpp) turns the indirect handlers on and writes the counters to the SD card; the counters are
//    turned into BOLT's .fdata on the PC (tools/switch/bolt/counters_to_fdata.cpp, BOLT's own profile writer).
//
// Built by tools/switch/bolt/build_runtime.sh with devkitA64 into libbolt_rt_instr_switch.a; llvm-bolt takes it with
// --runtime-instrumentation-lib.

        .text

        .p2align 3
        .globl  __bolt_instr_start
        .type   __bolt_instr_start, %function
__bolt_instr_start:
        // Never reached on the Switch (the NRO starts at offset 0); BOLT's own runtime goes on the same way.
        adrp    x16, __bolt_start_trampoline
        add     x16, x16, :lo12:__bolt_start_trampoline
        br      x16
        .word   0
        // The descriptor: e_entry + 16. Each entry the distance from the descriptor's start to a symbol
        // (R_AARCH64_PREL64, resolved by BOLT's linker), so bolt_nro.py reads link addresses without a symbol table.
__renut_bolt_desc:
        .ascii  "RNBOLTD1"
        .quad   __bolt_instr_locations - __renut_bolt_desc
        .quad   __bolt_num_counters - __renut_bolt_desc
        .quad   __bolt_instr_num_ind_calls - __renut_bolt_desc
        .quad   __bolt_instr_num_ind_targets - __renut_bolt_desc
        .quad   __bolt_instr_num_funcs - __renut_bolt_desc
        .quad   __bolt_ind_call_counter_func_pointer - __renut_bolt_desc
        .quad   __bolt_ind_tailcall_counter_func_pointer - __renut_bolt_desc
        .quad   __bolt_instr_indirect_call - __renut_bolt_desc
        .quad   __bolt_instr_indirect_tailcall - __renut_bolt_desc
        .quad   renut_bolt_ind_table - __renut_bolt_desc
        .quad   renut_bolt_ind_dropped - __renut_bolt_desc
        .quad   renut_bolt_ind_slots - __renut_bolt_desc
        .size   __bolt_instr_start, . - __bolt_instr_start

        .p2align 2
        .globl  __bolt_instr_fini
        .type   __bolt_instr_fini, %function
__bolt_instr_fini:
        // BOLT points the first .fini_array entry here: on to the function it replaced.
        adrp    x16, __bolt_fini_trampoline
        add     x16, x16, :lo12:__bolt_fini_trampoline
        br      x16
        .size   __bolt_instr_fini, . - __bolt_instr_fini

// BOLT's AArch64 indirect-call instrumentation (bolt/lib/Target/AArch64/AArch64MCPlusBuilder.cpp,
// createInstrumentedIndirectCall / createInstrumentedIndCallHandlerEntryBB) reaches these through
// __bolt_ind_call_counter_func_pointer with the call's target and its call site's index pushed 288 bytes above the
// stack once every general register is saved here, as BOLT's own runtime (instr.cpp, sys_aarch64.h) reads them. The
// flags are saved by BOLT's handler; the C code is built with -mgeneral-regs-only, so the vector registers the game's
// code lives in are never touched.
.macro  RENUT_SAVE_ALL
        stp     x0, x1, [sp, #-16]!
        stp     x2, x3, [sp, #-16]!
        stp     x4, x5, [sp, #-16]!
        stp     x6, x7, [sp, #-16]!
        stp     x8, x9, [sp, #-16]!
        stp     x10, x11, [sp, #-16]!
        stp     x12, x13, [sp, #-16]!
        stp     x14, x15, [sp, #-16]!
        stp     x16, x17, [sp, #-16]!
        stp     x18, x19, [sp, #-16]!
        stp     x20, x21, [sp, #-16]!
        stp     x22, x23, [sp, #-16]!
        stp     x24, x25, [sp, #-16]!
        stp     x26, x27, [sp, #-16]!
        stp     x28, x29, [sp, #-16]!
        str     x30, [sp, #-16]!
.endm
.macro  RENUT_RESTORE_ALL
        ldr     x30, [sp], #16
        ldp     x28, x29, [sp], #16
        ldp     x26, x27, [sp], #16
        ldp     x24, x25, [sp], #16
        ldp     x22, x23, [sp], #16
        ldp     x20, x21, [sp], #16
        ldp     x18, x19, [sp], #16
        ldp     x16, x17, [sp], #16
        ldp     x14, x15, [sp], #16
        ldp     x12, x13, [sp], #16
        ldp     x10, x11, [sp], #16
        ldp     x8, x9, [sp], #16
        ldp     x6, x7, [sp], #16
        ldp     x4, x5, [sp], #16
        ldp     x2, x3, [sp], #16
        ldp     x0, x1, [sp], #16
.endm

        .p2align 2
        .globl  __bolt_instr_indirect_call
        .type   __bolt_instr_indirect_call, %function
__bolt_instr_indirect_call:
        RENUT_SAVE_ALL
        ldp     x0, x1, [sp, #288]
        bl      renut_bolt_rt_record
        RENUT_RESTORE_ALL
        ret
        .size   __bolt_instr_indirect_call, . - __bolt_instr_indirect_call

        .p2align 2
        .globl  __bolt_instr_indirect_tailcall
        .type   __bolt_instr_indirect_tailcall, %function
__bolt_instr_indirect_tailcall:
        RENUT_SAVE_ALL
        ldp     x0, x1, [sp, #288]
        bl      renut_bolt_rt_record
        RENUT_RESTORE_ALL
        ret
        .size   __bolt_instr_indirect_tailcall, . - __bolt_instr_indirect_tailcall

        .section .note.GNU-stack,"",%progbits
