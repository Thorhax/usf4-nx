#!/usr/bin/env bash
# renut-ultimate (2026-12-11): builds counters_to_fdata (counters_to_fdata.cpp: BOLT's own profile writer for the
# Switch's dumps) on Linux x86-64 (WSL), from the LLVM source's bolt/runtime.
#   tools/switch/bolt/build_converter.sh LLVM_SRC [OUT_DIR]     (LLVM_SRC: the llvm-project-21.1.8.src folder)
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
ROOT="$(cd "$HERE/../../.." && pwd)"
SRC="$1"
OUT="${2:-$ROOT/out/bolt}"
RT="$SRC/bolt/runtime"
[ -f "$RT/instr.cpp" ] || { echo "no $RT/instr.cpp"; exit 1; }
GEN="$(mktemp -d)"
echo '#define HAVE_ELF_H' > "$GEN/config.h"
mkdir -p "$OUT"
# Freestanding like BOLT's runtime (it defines memcpy and its own system calls); static, not PIE; its own _start.
g++ -std=c++17 -O2 -ffreestanding -fno-exceptions -fno-rtti -fno-stack-protector -fno-builtin -fno-pie -no-pie \
    -nostdlib -static -mno-sse -mgeneral-regs-only -I "$GEN" -I "$RT" \
    "$HERE/counters_to_fdata.cpp" -o "$OUT/counters_to_fdata"
rm -rf "$GEN"
echo "$OUT/counters_to_fdata"
