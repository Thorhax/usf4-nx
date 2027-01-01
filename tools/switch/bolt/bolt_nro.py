#!/usr/bin/env python3
"""renut-ultimate (2026-12-11): a BOLT output ELF to a Switch NRO (docs/bolt-switch.md).

llvm-bolt writes into the room RENUT_SWITCH_BOLT's linker script reserves inside the NRO's three segments (code, read-only
data, data), so the ELF it writes still has exactly the three load segments elf2nro maps. This script checks that, and
for an instrumented ELF (one with BOLT's .bolt.instr.tables) it also
  - reads the descriptor the Switch runtime keeps right after __bolt_instr_start (BOLT writes that address into e_entry;
    tools/switch/bolt/bolt_rt_switch.S) and fills the app's renut_bolt_info block (app/src/renut_bolt.cpp) with the link
    addresses of BOLT's counters, its indirect-call slots and the runtime's handlers, and an id for the dumps: the
    SHA-256 of .bolt.instr.tables;
  - puts e_entry back (an NRO starts at offset 0 whatever it says; the ELF stays honest for the tools that read it);
then strips a copy and runs elf2nro with the build's NACP and icon.

  python tools/switch/bolt/bolt_nro.py BOLT_ELF OUT.nro [--build-dir app/out/switch-bolt] [--icon ICON] [--nacp NACP]
         [--check-only]

Writes OUT.nro, OUT.elf (the filled, unstripped ELF: give this one to counters_to_fdata) and OUT.json (the layout).
"""
import argparse
import hashlib
import json
import os
import shutil
import struct
import subprocess
import sys

PT_LOAD = 1
PF_X, PF_W, PF_R = 1, 2, 4
SHT_SYMTAB = 2

# app/src/renut_bolt.cpp's RenutBoltInfo (160 bytes).
INFO_SIZE = 160
DESC_MAGIC = b'RNBOLTD1'
DESC_FIELDS = ('counters', 'num_counters', 'num_ind_calls', 'num_ind_targets', 'num_funcs', 'ind_call_ptr',
               'ind_tailcall_ptr', 'ind_call_handler', 'ind_tailcall_handler', 'ind_table', 'ind_dropped',
               'ind_slots')


class Elf:
    def __init__(self, data):
        if data[:4] != b'\x7fELF' or data[4] != 2 or data[5] != 1:
            raise SystemExit('not a little-endian ELF64 file')
        self.data = bytearray(data)
        (self.e_type, self.e_machine, _, self.e_entry, self.e_phoff, self.e_shoff, _, _, self.e_phentsize,
         self.e_phnum, self.e_shentsize, self.e_shnum, self.e_shstrndx) = struct.unpack_from('<HHIQQQIHHHHHH', data, 16)
        self.phdrs = []
        for i in range(self.e_phnum):
            p_type, p_flags, p_offset, p_vaddr, _, p_filesz, p_memsz, p_align = struct.unpack_from(
                '<IIQQQQQQ', data, self.e_phoff + i * self.e_phentsize)
            self.phdrs.append(dict(type=p_type, flags=p_flags, offset=p_offset, vaddr=p_vaddr, filesz=p_filesz,
                                   memsz=p_memsz, align=p_align))
        self.sections = []
        for i in range(self.e_shnum):
            (sh_name, sh_type, sh_flags, sh_addr, sh_offset, sh_size, sh_link, _, _, sh_entsize) = struct.unpack_from(
                '<IIQQQQIIQQ', data, self.e_shoff + i * self.e_shentsize)
            self.sections.append(dict(name_off=sh_name, type=sh_type, flags=sh_flags, addr=sh_addr, offset=sh_offset,
                                      size=sh_size, link=sh_link, entsize=sh_entsize))
        shstr = self.sections[self.e_shstrndx]
        for s in self.sections:
            s['name'] = self.cstr(shstr['offset'] + s['name_off'])

    def cstr(self, off):
        end = self.data.index(0, off)
        return self.data[off:end].decode('utf-8', 'replace')

    def section(self, name):
        found = [s for s in self.sections if s['name'] == name]
        return found[0] if len(found) == 1 else None

    def symbol(self, name):
        for s in self.sections:
            if s['type'] != SHT_SYMTAB:
                continue
            strtab = self.sections[s['link']]
            for i in range(s['size'] // 24):
                st_name, _, _, _, st_value, st_size = struct.unpack_from('<IBBHQQ', self.data, s['offset'] + i * 24)
                if st_name and self.cstr(strtab['offset'] + st_name) == name:
                    return st_value, st_size
        return None

    def loads(self):
        return [p for p in self.phdrs if p['type'] == PT_LOAD]

    def file_offset(self, vaddr, size=1):
        for p in self.loads():
            if p['vaddr'] <= vaddr and vaddr + size <= p['vaddr'] + p['filesz']:
                return p['offset'] + vaddr - p['vaddr']
        raise SystemExit(f'0x{vaddr:x} (+{size}) is not in the file image of any load segment')

    def read(self, vaddr, size):
        off = self.file_offset(vaddr, size)
        return bytes(self.data[off:off + size])

    def write(self, vaddr, blob):
        off = self.file_offset(vaddr, len(blob))
        self.data[off:off + len(blob)] = blob


def check_segments(elf):
    loads = elf.loads()
    want = [('code', PF_R | PF_X), ('read-only data', PF_R), ('data', PF_R | PF_W)]
    if len(loads) != 3:
        detail = ', '.join(f"0x{p['vaddr']:x}+0x{p['memsz']:x} flags {p['flags']}" for p in loads)
        raise SystemExit(f'{len(loads)} load segments ({detail}): an NRO has three. BOLT wrote outside the reserved '
                         'room (no __bolt_reserved_* symbols in its input, or this BOLT lacks tools/switch/bolt\'s patch)')
    for p, (what, flags) in zip(loads, want):
        if p['flags'] != flags:
            raise SystemExit(f"the {what} segment has flags {p['flags']}, not {flags}")
    if loads[0]['vaddr'] != 0:
        raise SystemExit('the code segment does not start at 0')
    return loads


SHF_ALLOC = 2
MB = 1048576
RESERVES = (('code', '__bolt_reserved_start', '__bolt_reserved_end', '.bolt.reserve', 'RENUT_SWITCH_BOLT_RESERVE_MB'),
            ('data', '__bolt_reserved_rw_start', '__bolt_reserved_rw_end', '.bolt.reserve.rw',
             'RENUT_SWITCH_BOLT_RW_RESERVE_MB'))


def reserve_use(elf):
    """What BOLT's output fills of each reserve: from the reserve's start to the end of the last section BOLT put in it
    (its own shrunken .bolt.reserve* left out), and the size a final link needs for this output (docs/bolt-switch.md,
    "Sizing the reserves"): the code reserve 1 MB over the use, the data reserve 0 when BOLT put nothing there."""
    use = {}
    for kind, start_sym, end_sym, own, option in RESERVES:
        lo, hi = elf.symbol(start_sym), elf.symbol(end_sym)
        if not lo or not hi:
            use[kind] = None
            continue
        lo, hi = lo[0], hi[0]
        used = 0
        for s in elf.sections:
            if s['name'] == own or not s['size'] or not s['flags'] & SHF_ALLOC:
                continue
            if lo <= s['addr'] < hi:
                used = max(used, s['addr'] + s['size'] - lo)
        need = 0 if used == 0 and kind == 'data' else -(-used // MB) + 1
        use[kind] = {'start': lo, 'size': hi - lo, 'used': used, 'option': option, 'final_mb': need}
    return use


def fill_info(elf, report):
    tables = elf.section('.bolt.instr.tables')
    if not tables:
        return False
    desc = elf.e_entry + 16
    if elf.read(desc, 8) != DESC_MAGIC:
        raise SystemExit(f'no {DESC_MAGIC.decode()} descriptor at e_entry + 16 (0x{desc:x}): was the instrumented ELF '
                         'linked with libbolt_rt_instr_switch.a (--runtime-instrumentation-lib)?')
    deltas = struct.unpack('<12q', elf.read(desc + 8, 96))
    at = {name: (desc + d) & 0xFFFFFFFFFFFFFFFF for name, d in zip(DESC_FIELDS, deltas)}
    values = {
        'num_counters': struct.unpack('<I', elf.read(at['num_counters'], 4))[0],
        'num_ind_calls': struct.unpack('<I', elf.read(at['num_ind_calls'], 4))[0],
        'num_ind_targets': struct.unpack('<I', elf.read(at['num_ind_targets'], 4))[0],
        'num_funcs': struct.unpack('<I', elf.read(at['num_funcs'], 4))[0],
        'ind_slots': struct.unpack('<Q', elf.read(at['ind_slots'], 8))[0],
    }
    # The counters must sit in the data segment (the only writable one), with room for all of them.
    data_seg = elf.loads()[2]
    span = values['num_counters'] * 8
    if not (data_seg['vaddr'] <= at['counters'] and at['counters'] + span <= data_seg['vaddr'] + data_seg['memsz']):
        raise SystemExit(f"BOLT's counters (0x{at['counters']:x}, {span} bytes) are not in the data segment")
    elf_id = hashlib.sha256(bytes(elf.data[tables['offset']:tables['offset'] + tables['size']])).digest()
    sym = elf.symbol('renut_bolt_info')
    if not sym or sym[1] != INFO_SIZE:
        raise SystemExit('no renut_bolt_info of 160 bytes in the symbol table (app/src/renut_bolt.cpp)')
    info_addr = sym[0]
    old = elf.read(info_addr, 8)
    if old not in (b'RNBOLTI0', b'RNBOLTI1'):
        raise SystemExit(f'renut_bolt_info at 0x{info_addr:x} starts {old!r}, not RNBOLTI0')
    blob = b'RNBOLTI1' + struct.pack(
        '<14Q', 1, info_addr, at['counters'], values['num_counters'], at['ind_call_ptr'], at['ind_tailcall_ptr'],
        at['ind_call_handler'], at['ind_tailcall_handler'], at['ind_table'], values['ind_slots'], at['ind_dropped'],
        values['num_ind_calls'], values['num_ind_targets'], values['num_funcs'])
    blob += elf_id + bytes(8)
    assert len(blob) == INFO_SIZE, len(blob)
    elf.write(info_addr, blob)
    start = elf.symbol('_start')
    new_entry = start[0] if start else 0
    struct.pack_into('<Q', elf.data, 24, new_entry)
    report.update(instrumented=True, info_address=info_addr, elf_id=elf_id.hex(), entry_was=elf.e_entry,
                  entry_now=new_entry, **{('addr_' + k if k in values else k): v for k, v in at.items()}, **values)
    return True


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('elf')
    ap.add_argument('out', help='the NRO to write')
    ap.add_argument('--build-dir', default=None, help='the RENUT_SWITCH_BOLT build folder (renut.nacp in it)')
    ap.add_argument('--icon', default=None)
    ap.add_argument('--nacp', default=None)
    ap.add_argument('--check-only', action='store_true')
    a = ap.parse_args()

    elf = Elf(open(a.elf, 'rb').read())
    loads = check_segments(elf)
    report = {'input': os.path.abspath(a.elf), 'instrumented': False,
              'segments': [{k: p[k] for k in ('vaddr', 'offset', 'filesz', 'memsz', 'flags')} for p in loads]}
    if fill_info(elf, report):
        print(f"instrumented: {report['num_counters']} counters at 0x{report['counters']:x}, "
              f"{report['num_ind_calls']} indirect call sites, {report['num_funcs']} functions; "
              f"renut_bolt_info at 0x{report['info_address']:x} filled; id {report['elf_id'][:16]}")
    else:
        print('not instrumented (no .bolt.instr.tables): packaged as it is')
        if elf.e_entry != 0 and elf.symbol('_start') and elf.symbol('_start')[0] != elf.e_entry:
            print(f'note: e_entry 0x{elf.e_entry:x} is not _start; the NRO starts at 0 regardless')
    for p in loads:
        print(f"  segment 0x{p['vaddr']:09x} file 0x{p['filesz']:x} memory 0x{p['memsz']:x} flags {p['flags']}")
    report['reserves'] = reserve_use(elf)
    final = []
    for kind, r in report['reserves'].items():
        if r is None:
            print(f'  {kind} reserve: none in this layout')
            continue
        print(f"  {kind} reserve: {r['used'] / MB:.2f} of {r['size'] / MB:.2f} MB used by BOLT")
        final.append(f"-D{r['option']}={r['final_mb']}")
    code = report['reserves'].get('code')
    if final and not report['instrumented'] and code and code['used']:  # an input that BOLT has not written: nothing
        print('  a final link sized to this output: ' + ' '.join(final) + ' (then BOLT again with the same profile)')
    if a.check_only:
        return

    base, _ = os.path.splitext(a.out)
    out_elf = base + '.elf'
    open(out_elf, 'wb').write(elf.data)
    # Not stripped first, unlike the normal build: BOLT ends its shrunken .bolt.reserve where its new code starts, so
    # no section covers the rest of the reserve, and strip cuts the code segment's file size back to the last section
    # (the probe: 0x41c000 to 0x2249a4), leaving a gap before the read-only segment that Ryujinx refuses. elf2nro reads
    # only the program headers, so the unstripped ELF gives the same NRO the segments describe.
    tools_bin = os.path.join(os.environ.get('DEVKITPRO', 'C:/devkitPro'), 'tools', 'bin')
    if not os.path.isdir(tools_bin):
        tools_bin = 'C:/devkitPro/tools/bin'
    elf2nro = shutil.which('elf2nro', path=tools_bin) or 'elf2nro'
    build = a.build_dir
    nacp = a.nacp or (os.path.join(build, 'renut.nacp') if build else None)
    icon = a.icon
    cmd = [elf2nro, out_elf, a.out]
    if nacp:
        cmd.append(f'--nacp={nacp}')
    if icon:
        cmd.append(f'--icon={icon}')
    subprocess.check_call(cmd)
    report['nro'] = os.path.abspath(a.out)
    report['elf'] = os.path.abspath(out_elf)
    with open(base + '.json', 'w') as f:
        json.dump(report, f, indent=1)
    print(f'{a.out} ({os.path.getsize(a.out) / 1048576:.1f} MB); {out_elf}; {base}.json')


if __name__ == '__main__':
    main()
