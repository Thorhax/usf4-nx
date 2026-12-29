#!/usr/bin/env bash
# renut-ultimate (2026-12-11): llvm-bolt's three passes for a RENUT_SWITCH_BOLT input ELF (docs/bolt-switch.md). Linux
# (WSL); paths may be /mnt/d/... Output is an ELF for tools/switch/bolt/bolt_nro.py.
#   run_bolt.sh plain      INPUT.elf OUT.elf             # no profile: every function rewritten, nothing reordered
#   run_bolt.sh instrument INPUT.elf OUT.elf RUNTIME.a   # counters (libbolt_rt_instr_switch.a)
#   run_bolt.sh optimize   INPUT.elf OUT.elf PROF.fdata  # the profile's layout
# BOLT (env, default /root/bolt/build/bin/llvm-bolt) is the patched one (tools/switch/bolt/bolt-switch-llvm21.patch).
# Extra llvm-bolt options after the mode's arguments go through.
set -euo pipefail
BOLT="${BOLT:-/root/bolt/build/bin/llvm-bolt}"
mode="$1"; in="$2"; out="$3"; shift 3
# -skip-funcs: libnx's crt0 (_start) stays at 0, where an NRO starts and where crt0 takes the load address from its
# own place; its calls are pointed at the moved functions. The SDK's hand-written entries stay as they are too: the
# exception entry (crt0 reaches it with a b of 128 MB, and it reads the faulting registers before it saves them: pgr4-nx
# found a linker veneer there overwrite x16), its return path, and the fiber switch (it changes sp). BOLT's counters
# push registers and flags, and a moved copy may be out of crt0's reach. Nothing to gain: none of them is hot.
# A function list (-funcs*) selects instead, and llvm-bolt takes only one kind of selection: none of these is on it.
skip=_start,__libnx_exception_entry,RexExceptionReturnEntry,rex_fiber_swap,rex_fiber_entry
common=(-thread-count="${BOLT_THREADS:-3}" -v=1 -skip-funcs="$skip")
for a in "$@"; do
  case "$a" in -funcs*|--funcs*) common=(-thread-count="${BOLT_THREADS:-3}" -v=1) ;; esac
done
case "$mode" in
  plain)
    # The toolchain check: the whole program through BOLT with nothing changed but the addresses.
    exec "$BOLT" "$in" -o "$out" "${common[@]}" -reorder-blocks=none -reorder-functions=none -split-functions=0 \
      -lite=0 "$@" ;;
  instrument)
    rt="$1"; shift
    # --aarch64-instr-no-lse: the A57 has no LDADD. -instrumentation-sleep-time only satisfies BOLT's check for a
    # static executable: the Switch runtime never sleeps or forks (the app writes the counters).
    exec "$BOLT" "$in" -o "$out" "${common[@]}" -instrument --aarch64-instr-no-lse \
      --runtime-instrumentation-lib="$rt" -instrumentation-sleep-time=1 "$@" ;;
  optimize)
    fdata="$1"; shift
    exec "$BOLT" "$in" -o "$out" "${common[@]}" -data="$fdata" -reorder-blocks=ext-tsp -reorder-functions=cdsort \
      -split-functions -split-all-cold -split-eh -dyno-stats "$@" ;;
  *)
    echo "usage: run_bolt.sh plain|instrument|optimize INPUT.elf OUT.elf [RUNTIME.a|PROF.fdata] [llvm-bolt options]"
    exit 2 ;;
esac
