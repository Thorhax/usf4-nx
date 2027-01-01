#!/usr/bin/env bash
# renut-ultimate (2026-12-11): builds libbolt_rt_instr_switch.a, the Switch's BOLT instrumentation runtime
# (bolt_rt_switch.S / .c; docs/bolt-switch.md), with devkitA64. Git Bash or any POSIX shell with devkitA64 on hand.
#   tools/switch/bolt/build_runtime.sh [OUT_DIR]      (default: out/bolt)
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
ROOT="$(cd "$HERE/../../.." && pwd)"
OUT="${1:-$ROOT/out/bolt}"
DKA64="${DEVKITA64:-/c/devkitPro/devkitA64}"
[ -x "$DKA64/bin/aarch64-none-elf-gcc" ] || [ -x "$DKA64/bin/aarch64-none-elf-gcc.exe" ] || DKA64="/opt/devkitpro/devkitA64"
CC="$DKA64/bin/aarch64-none-elf-gcc"
AR="$DKA64/bin/aarch64-none-elf-ar"
mkdir -p "$OUT"
# -fno-pic: plain ADRP/ADD addressing, which BOLT's linker (JITLink) resolves; no GOT, no unwind tables, no stack
# protector, no libc; -mgeneral-regs-only because BOLT's handler saves only the general registers.
FLAGS=(-O2 -march=armv8-a -mtune=cortex-a57 -ffreestanding -fno-pic -fno-pie -mgeneral-regs-only
       -mno-outline-atomics -fno-asynchronous-unwind-tables -fno-unwind-tables -fno-stack-protector
       -fno-common -Wall -Wextra -Werror)
"$CC" "${FLAGS[@]}" -c "$HERE/bolt_rt_switch.c" -o "$OUT/bolt_rt_switch_c.o"
"$CC" -march=armv8-a -c "$HERE/bolt_rt_switch.S" -o "$OUT/bolt_rt_switch_s.o"
# One object (ld -r): BOLT links each archive member on its own, in order, and a reference from the first to a symbol
# of the second (the descriptor's renut_bolt_ind_table) resolved to 0 (the probe, 2026-12-12).
"$DKA64/bin/aarch64-none-elf-ld" -r "$OUT/bolt_rt_switch_s.o" "$OUT/bolt_rt_switch_c.o" -o "$OUT/bolt_rt_switch.o"
rm -f "$OUT/libbolt_rt_instr_switch.a"
"$AR" rcs "$OUT/libbolt_rt_instr_switch.a" "$OUT/bolt_rt_switch.o"
echo "$OUT/libbolt_rt_instr_switch.a"
