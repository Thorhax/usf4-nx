#!/usr/bin/env python3
"""BOLT on the Switch (docs/bolt-switch.md): the pieces agree with each other.

    python tools/tests/bolt_switch_test.py
"""
import os
import re
import struct
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..'))
sys.path.insert(0, os.path.join(ROOT, 'tools', 'switch', 'bolt'))
FAILS = []


def read(rel):
    return open(os.path.join(ROOT, rel), 'rb').read().decode('utf-8').replace('\r\n', '\n')


def check(cond, what):
    if not cond:
        FAILS.append(what)


import bolt_nro  # noqa: E402
import counters_to_fdata  # noqa: E402

cm = read('app/CMakeLists.txt')
check('option(RENUT_SWITCH_BOLT "Switch: link for LLVM BOLT (docs/bolt-switch.md)" OFF)' in cm, 'the option, off')
check('add_compile_options(-fno-reorder-blocks-and-partition)' in cm, 'the hot/cold split off in BOLT builds')
check('"LINKER:--emit-relocs"' in cm and 'renut.bolt-input.elf' in cm, 'relocations kept, the input ELF kept')
for sym in ('__bolt_reserved_start', '__bolt_reserved_end', '__bolt_reserved_rw_start', '__bolt_reserved_rw_end'):
    check(sym in cm, f'the linker script defines {sym}')
check('src/renut_bolt.cpp' in cm, 'renut_bolt.cpp in the Switch sources')

# The info block: renut_bolt.cpp's struct and bolt_nro.py's packing.
cpp = read('app/src/renut_bolt.cpp')
body = cpp[cpp.index('struct RenutBoltInfo {'):cpp.index('static_assert(sizeof(RenutBoltInfo) == 160')]
fields = re.findall(r'^\s+(?:char|uint64_t|uint8_t) (\w+)(?:\[(\d+)\])?;', body, re.M)
names = [f for f, _ in fields]
check(names[:2] == ['magic', 'version'] and names[-2:] == ['elf_id', 'reserved'], f'info block fields: {names}')
size = sum((int(n) if n else 8) for f, n in fields if f not in ('magic', 'elf_id', 'reserved')) + 8 + 32 + 8
check(size == bolt_nro.INFO_SIZE == 160, f'info block size {size}')
order = ['self', 'counters', 'num_counters', 'ind_call_ptr', 'ind_tailcall_ptr', 'ind_call_handler',
         'ind_tailcall_handler', 'ind_table', 'ind_slots', 'ind_dropped', 'num_ind_calls', 'num_ind_targets', 'num_funcs']
check(names[2:-2] == order, f'info block order {names[2:-2]}')
py = read('tools/switch/bolt/bolt_nro.py')
packed = re.search(r"'<14Q', 1, info_addr, ([^)]*)\)", py, re.S)
check(packed is not None, 'bolt_nro.py packs 14 values after the magic')
if packed:
    args = [a.strip().replace("at['", '').replace("values['", '').replace("']", '') for a in packed.group(1).split(',')]
    check(args == order[1:], f'bolt_nro.py packing order {args}')
check("{'R', 'N', 'B', 'O', 'L', 'T', 'I', '0'}" in cpp and b'RNBOLTI1' in py.encode(), 'the magic, unfilled and filled')

# The runtime descriptor: bolt_rt_switch.S's .quad list and bolt_nro.py's DESC_FIELDS.
asm = read('tools/switch/bolt/bolt_rt_switch.S')
desc = re.findall(r'\.quad\s+(\w+) - __renut_bolt_desc', asm)
sym_of = {'counters': '__bolt_instr_locations', 'num_counters': '__bolt_num_counters',
          'num_ind_calls': '__bolt_instr_num_ind_calls', 'num_ind_targets': '__bolt_instr_num_ind_targets',
          'num_funcs': '__bolt_instr_num_funcs', 'ind_call_ptr': '__bolt_ind_call_counter_func_pointer',
          'ind_tailcall_ptr': '__bolt_ind_tailcall_counter_func_pointer',
          'ind_call_handler': '__bolt_instr_indirect_call', 'ind_tailcall_handler': '__bolt_instr_indirect_tailcall',
          'ind_table': 'renut_bolt_ind_table', 'ind_dropped': 'renut_bolt_ind_dropped',
          'ind_slots': 'renut_bolt_ind_slots'}
check(desc == [sym_of[f] for f in bolt_nro.DESC_FIELDS], f'descriptor order {desc}')
check('.ascii  "RNBOLTD1"' in asm and bolt_nro.DESC_MAGIC == b'RNBOLTD1', 'descriptor magic')
check(re.search(r'__bolt_instr_start:\n(?:\s*//[^\n]*\n)*\s+adrp[^\n]*\n\s+add[^\n]*\n\s+br[^\n]*\n\s+\.word\s+0\n', asm),
      'the descriptor at e_entry + 16 (three instructions and a pad word)')
check(asm.count('ldp     x0, x1, [sp, #288]') == 2, 'both handlers read the pushed pair at +288 (BOLT\'s layout)')
c = re.sub(r'[ \t]*//[^\n]*', '', read('tools/switch/bolt/bolt_rt_switch.c'))  # the fields without their comments
check('RenutBoltIndSlot renut_bolt_ind_table[' in c and 'uint64_t target;\n  uint32_t site;\n  uint32_t state;\n'
      '  uint64_t count;' in c, 'the slot layout')
check('uint64_t target;\n  uint32_t site;\n  uint32_t state;\n  uint64_t count;' in cpp, 'renut_bolt.cpp reads the same slots')
check('-mgeneral-regs-only' in read('tools/switch/bolt/build_runtime.sh'), 'the runtime never touches vector registers')

# The dump header: renut_bolt.cpp writes it, counters_to_fdata.py reads it.
check(counters_to_fdata.HEADER.size == 112, f'dump header fields {counters_to_fdata.HEADER.size} bytes')
check('header.resize(128, 0);' in cpp and "header_size != 128" in read('tools/switch/bolt/counters_to_fdata.py'),
      'the dump header is 128 bytes both sides')
conv = read('tools/switch/bolt/counters_to_fdata.cpp')
check('dump_size != 40 + num_counters * 8 + num_records * 24' in conv and
      "struct.pack('<QQIIII'" in read('tools/switch/bolt/counters_to_fdata.py'), 'the merged dump layout both sides')

# The patch: the three changes this base needs.
patch = read('tools/switch/bolt/bolt-switch-llvm21.patch')
check('"aarch64-instr-no-lse"' in patch and 'AArch64::LDRXui' in patch, 'the LSE-free counters')
check('getBOLTReservedRWStart' in patch and 'BOLTReservedRW' in patch, 'the writable reserve')
check('if (opts::Instrument && BC->BOLTReserved.empty())' in patch, 'no new program headers in reserved mode')
check('Section->hasSectionRef() && Section->getSize()' in patch, "FNV-NX's sections at address 0")
check('getFileOffsetForAddress(RelOffset)' in patch, 'RELR addends written at file offsets, not addresses')
check('BOLTReservedRWNext' in patch, 'one writable-reserve cursor across the mapping rounds')
rb = read('tools/switch/bolt/run_bolt.sh')
check('skip=_start,__libnx_exception_entry,RexExceptionReturnEntry,rex_fiber_swap,rex_fiber_entry' in rb and
      '-skip-funcs="$skip"' in rb, 'crt0 at 0 and the SDK\'s hand-written entries untouched in every pass')
for name in ('__libnx_exception_entry', 'RexExceptionReturnEntry'):
    check(name + ':' in read('sdk/src/core/exception_handler_switch.cpp'), f'{name} still the SDK\'s name')
for name in ('rex_fiber_swap', 'rex_fiber_entry'):
    check(name + ':' in read('sdk/src/core/fiber_switch.cpp'), f'{name} still the SDK\'s name')
check('if (!RWStartBD != !RWEndBD)' in patch and 'if (RWStartBD) {' in patch,
      'BOLT takes a layout without the writable reserve (an optimise-only final link)')

# Reserves sized to BOLT's use (the user, 2026-12-12): a data reserve of 0 leaves the section out, the NRO's final link
# takes bolt_nro.py's sizes, and the LTO relink keeps its LTRANS code.
check('if(RENUT_SWITCH_BOLT_RW_RESERVE_MB GREATER 0)' in cm, 'a data reserve of 0 leaves .bolt.reserve.rw out')
check('RENUT_SWITCH_BOLT_RESERVE_MB LESS 1' in cm, 'the code reserve is 1 MB or more')
check('-flto-incremental=' in cm and 'RENUT_SWITCH_BOLT_LTO_CACHE' in cm, 'the LTO relink keeps its LTRANS code')
names = [r[0] for r in bolt_nro.RESERVES]
check(names == ['code', 'data'] and [r[4] for r in bolt_nro.RESERVES] ==
      ['RENUT_SWITCH_BOLT_RESERVE_MB', 'RENUT_SWITCH_BOLT_RW_RESERVE_MB'], 'bolt_nro.py names the CMake options')
check(all(r[4] in cm for r in bolt_nro.RESERVES), 'the options bolt_nro.py names exist in the CMake file')


class FakeElf:
    """Two reserves, BOLT's sections in the code one: the use runs to the end of the last section."""
    def __init__(self, sections, symbols):
        self.sections, self.symbols = sections, symbols

    def symbol(self, name):
        return (self.symbols[name], 0) if name in self.symbols else None


MBv = 1048576
fake = FakeElf([dict(name='.bolt.reserve', addr=0x100000, size=0xC5000, flags=2),
                dict(name='.text', addr=0x200000, size=3 * MBv + 5, flags=6),
                dict(name='.debug_info', addr=0, size=99, flags=0),
                dict(name='.bolt.reserve.rw', addr=0x9000000, size=48 * MBv, flags=3)],
               {'__bolt_reserved_start': 0x100000, '__bolt_reserved_end': 0x100000 + 128 * MBv,
                '__bolt_reserved_rw_start': 0x9000000, '__bolt_reserved_rw_end': 0x9000000 + 48 * MBv})
use = bolt_nro.reserve_use(fake)
check(use['code']['used'] == 0x100000 + 3 * MBv + 5 and use['code']['final_mb'] == 6,
      f"code reserve use {use['code']}")
check(use['data']['used'] == 0 and use['data']['final_mb'] == 0, f"data reserve use {use['data']}")
check(bolt_nro.reserve_use(FakeElf([], {}))['code'] is None, 'no reserve symbols: no reserve')

if FAILS:
    print('FAIL')
    for f in FAILS:
        print('  ' + f)
    sys.exit(1)
print('OK: BOLT on the Switch (layout, runtime, info block, dumps, patch)')
