#!/usr/bin/env bash
# renut-ultimate (2026-12-12): builds the BOLT probe (probe.c) with the RENUT_SWITCH_BOLT layout: libnx's linker script
# with .nx-start and the two reserves (small here), --emit-relocs. Git Bash with devkitPro.
#   tools/switch/bolt/probe/build_probe.sh [OUT_DIR]     (default: out/bolt/probe) -> probe.bolt-input.elf, probe.nro
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
ROOT="$(cd "$HERE/../../../.." && pwd)"
OUT="${1:-$ROOT/out/bolt/probe}"
DKP="${DEVKITPRO_WIN:-C:/devkitPro}"
BIN="/c/devkitPro/devkitA64/bin"
mkdir -p "$OUT"
python - "$DKP" "$OUT" <<'EOF'
import re, sys
dkp, out = sys.argv[1], sys.argv[2]
ld = open(f'{dkp}/libnx/switch.ld', encoding='utf-8').read()
start = re.compile(r'\.text[ \t\r\n]*:[ \t\r\n]*\{[ \t\r\n]*KEEP \(\*\(\.crt0\)\)')
assert start.search(ld)
ld = start.sub('.nx-start : { KEEP (*(.crt0)) } :code\n\t.text :\n\t{', ld, count=1)
rodata = '/* =========== RODATA section =========== */'
ld = ld.replace(rodata, '.bolt.reserve ALIGN(0x1000) :\n\t{\n\t\t__bolt_reserved_start = .;\n\t\tBYTE(0)\n'
                '\t\t. += 0x3FFFFF;\n\t\t__bolt_reserved_end = .;\n\t} :code\n\n\t' + rodata)
ld = ld.replace('.tdata :', '.bolt.reserve.rw ALIGN(0x1000) :\n\t{\n\t\t__bolt_reserved_rw_start = .;\n\t\tBYTE(0)\n'
                '\t\t. += 0x7FFFFF;\n\t\t__bolt_reserved_rw_end = .;\n\t} :data\n\t.tdata :')
open(f'{out}/probe-bolt.ld', 'w', newline='\n').write(ld)
specs = open(f'{dkp}/libnx/switch.specs', encoding='utf-8').read()
specs = specs.replace('%:getenv(DEVKITPRO /libnx/switch.ld)', f'{out}/probe-bolt.ld')
assert 'probe-bolt.ld' in specs
open(f'{out}/probe-bolt.specs', 'w', newline='\n').write(specs)
EOF
"$BIN/aarch64-none-elf-gcc" -march=armv8-a+crc+crypto -mtune=cortex-a57 -mtp=soft -fPIE -O2 -ffunction-sections \
  -fdata-sections -fno-reorder-blocks-and-partition -D__SWITCH__ -I "$DKP/libnx/include" \
  "-specs=$OUT/probe-bolt.specs" -L "$DKP/libnx/lib" -Wl,--gc-sections -Wl,--no-relax -Wl,--emit-relocs \
  "$HERE/probe.c" -lnx -o "$OUT/probe.bolt-input.elf"
/c/devkitPro/tools/bin/nacptool --create "BOLT probe" "renut-ultimate" "1.0.0" "$OUT/probe.nacp"
echo "$OUT/probe.bolt-input.elf"
