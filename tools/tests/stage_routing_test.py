#!/usr/bin/env python3
"""Port 426 (2026-11-30; Theft4-NX's tools/regress/selftest_stage_routing.py, its U32, GPL-3.0): the deko3d command
stage's routing check. With banjo_deko3d_command_stage on, the renderer's
command list is the stage's recorder (banjo_renut_record.cpp, g_proxy), not a plume::Deko3DCommandList; a plume
deko3d call that takes the list and casts it must go through record:: (banjo_renut_record.h), which records it for the
stage. U31 B crashed at the first EDRAM depth restore: plume::Deko3DInvalidateZcull(cmd) called on the proxy read a
command buffer that is not there (rex_crash.log: dkCmdBufBarrier <- RestoreDepthFromColorLocked, far 0x80).
Checks: (1) no source of the app outside banjo_renut_record.* calls such a plume function directly (one allowed:
backend.cpp's blend constant, which asks record::SetBlendConstants first); (2) every op of the recorder has its case
in Play. Exit 0 pass, 1 fail. Standard library only."""
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2] / 'app'  # port 426: the base's app/ (tools/tests/ -> the repository)
PLUME_H = ROOT / 'thirdparty' / 'plume' / 'plume_deko3d.h'
SRC = ROOT / 'src'
RECORD = SRC / 'renut_engine' / 'gpu' / 'banjo_renut_record.cpp'
ALLOWED = {('backend.cpp', 'Deko3DSetBlendConstant')}


def main():
    fails = []
    decls = set(re.findall(r'\b(Deko3D\w+)\(\s*(?:const\s+)?RenderCommandList\s*\*', PLUME_H.read_text(encoding='utf-8')))
    if 'Deko3DInvalidateZcull' not in decls:
        fails.append('plume_deko3d.h: the list functions were not found (parse)')
    calls = 0
    for p in SRC.rglob('*'):
        if p.suffix not in ('.cpp', '.h', '.inc') or p.name.startswith('banjo_renut_record'):
            continue
        for n, line in enumerate(p.read_text(encoding='utf-8', errors='replace').splitlines(), 1):
            for name in re.findall(r'plume::(Deko3D\w+)\(', line):
                if name in decls:
                    calls += 1
                    if (p.name, name) not in ALLOWED:
                        fails.append(f'{p.relative_to(SRC)}:{n}: plume::{name} called directly (use record::)')
    text = RECORD.read_text(encoding='utf-8')
    enum = re.search(r'enum Op : uint16_t \{(.*?)kOpCount', text, re.S)
    ops = re.findall(r'\b(k\w+)\b', re.sub(r'//[^\n]*', '', enum.group(1))) if enum else []
    if len(ops) < 40:
        fails.append('banjo_renut_record.cpp: the Op enum was not found (parse)')
    for op in ops:
        if not re.search(r'case ' + op + r'\b', text):
            fails.append(f'banjo_renut_record.cpp: op {op} has no case in Play')
    for f in fails:
        print('FAIL:', f)
    print(f'stage_routing_test: {"FAIL" if fails else "PASS"} ({len(decls)} plume list functions, {calls} direct '
          f'calls checked, {len(ops)} recorder ops)')
    return 1 if fails else 0


if __name__ == '__main__':
    sys.exit(main())
