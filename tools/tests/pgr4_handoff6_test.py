#!/usr/bin/env python3
"""Ports 728-731 (pgr4-nx's hand-off 6): the base's names, the port's own LSFG folder, the menu rows, the link form.

    python tools/tests/pgr4_handoff6_test.py
"""
import os
import re
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..'))
FAILS = []


def read(rel):
    return open(os.path.join(ROOT, rel), 'rb').read().decode('utf-8', errors='replace').replace('\r\n', '\n')


def check(cond, what):
    if not cond:
        FAILS.append(what)


code_files = ['app/src/game_menu.cpp', 'app/src/renut_engine/gpu/backend/lsfg_present.cpp',
              'app/src/renut_engine/gpu/backend/present.cpp', 'app/src/renut_engine/gpu/banjo_renut_tuning.cpp',
              'app/src/renut_engine/gpu/render/draw.cpp', 'app/src/renut_engine/gpu/render/ui_scale.cpp', 'app/CMakeLists.txt']
for rel in code_files:
    t = read(rel)
    # Code only: comments may name pgr4-nx as the source.
    code = '\n'.join(l.split('//')[0] for l in t.split('\n') if not l.lstrip().startswith('#'))
    check(not re.search(r'\bpgr4_\w+|\bPGR4_\w+|g_pgr4_', code), f'{rel}: a pgr4 name left in code')
    check('sdmc:/switch/pgr4-nx' not in code, f'{rel}: pgr4-nx\'s SD folder in code')

lsfg = read('app/src/renut_engine/gpu/backend/lsfg_present.cpp')
check('GetExecutableFolder()' in lsfg and 'dirs.push_back(PortFolder() + "/lsfg/Cache" + mode);' in lsfg,
      '731: the port\'s own lsfg/Cache, the fallback')
# Port 732: sdmc:/config/lsfg first (one copy for every port and emulator), the port's own folder after it.
check(re.search(r'REXCVAR_DEFINE_STRING\(renut_lsfg_folder, "sdmc:/config/lsfg", "Renut"', lsfg), '732: the shared folder key')
cd = lsfg[lsfg.find('std::vector<std::string> CacheDirectories('):]
check(0 < cd.find('dirs.push_back(shared + "/Cache/Deko3D" + mode);') < cd.find('dirs.push_back(PortFolder()'),
      '732-733: the shared folder\'s Cache/Deko3D first')
check('for (const std::string &dir : CacheDirectories(performance))' in lsfg, '732: each folder tried')
check(re.search(r'REXCVAR_DEFINE_INT32\(renut_lsfg_mode, 0, "Renut"', lsfg), '731: renut_lsfg_mode, off, group Renut')
check('"[lsfg] unavailable: {} (real frames only)"' in lsfg, '731: no cache: real frames only')
cm = read('app/CMakeLists.txt')
check('"$<LINK_ONLY:lsfg_deko3d>"' in cm, '731: lsfg_deko3d linked into the game as LINK_ONLY')
check('RENUT_LSFG=1' in cm, '731: RENUT_LSFG')
pres = read('app/src/renut_engine/gpu/backend/present.cpp')
check('defined(RENUT_LSFG)' in pres, '731: the present path\'s LSFG hooks under RENUT_LSFG')

menu = read('app/src/game_menu.cpp')
check('"renut_aa_handheld"' in menu and '"renut_aa_docked"' in menu, '728: the AA rows')
check('C("FSR Full", "2", "2")' in menu and 'C("FSR Lite", "5", "5")' in menu and 'C("Nearest", "3", "3")' in menu,
      '728: the upscaling row\'s choices')
check('add(T_SMAA, "banjo_renut_smaa"' in menu, '728: the SMAA row kept for a build without the AA keys')
check('"renut_lsfg_mode"' in menu and '"renut_lsfg_performance"' in menu, '731: the LSFG rows')
check('for (int fps = 30; fps <= 60; fps += 5)' in menu, '731: the frame cap in steps of 5')
text = read('app/src/game_menu_text.h')
for name in ('T_AA_HANDHELD', 'T_AA_DOCKED', 'T_UPSCALE', 'T_LSFG', 'T_LSFGQ', 'H_LSFG', 'C_LSFG_PERF'):
    check(name in text, f'menu text: {name}')

draw = read('app/src/renut_engine/gpu/render/draw.cpp')
i = draw.find('record::ResolveLayer(cmd')
check(i > 0 and draw.rfind('#if defined(PLUME_DEKO3D)', 0, i) > draw.rfind('#endif', 0, i), '730: ResolveLayer guarded for PC')
check(re.search(r'REXCVAR_DEFINE_BOOL\(renut_ms_layer_resolve, true', draw), '730: renut_ms_layer_resolve, on')
tun = read('app/src/renut_engine/gpu/banjo_renut_tuning.cpp')
check('case 2: return "FSR 1 Full";' in tun and 'case 5: return "FSR 1 Lite";' in tun, '728: the upscale line names each filter')
check(re.search(r'REXCVAR_DEFINE_BOOL\(renut_fxaa_fused, false', tun) and re.search(r'REXCVAR_DEFINE_BOOL\(renut_smaa_fused, false', tun),
      '728: the folded (slower) forms off')

uam = read('app/thirdparty/uam/PATCHES.md')
check(re.search(r'^15\. \*\*Packed half precision\*\*', uam, re.M), '729: uam patch 15 numbered after the base\'s 12-14')
notices = read('THIRD_PARTY_NOTICES.md')
check('lsfg-deko3d' in notices, '731: the third-party notice')

# The installer (a sibling repository): its LSFG files only under lsfg/Cache/<Mode>/.
inst = os.path.join(ROOT, '..', 'installer', 'lib', 'install.js')
if os.path.exists(inst):
    js = open(inst, encoding='utf-8').read()
    m = re.search(r"if \(!(/\^lsfg.*?/)\.test", js)
    check(m is not None, 'installer: the LSFG path check')
    if m:
        rx = re.compile(m.group(1)[1:-1].replace('\\/', '/'))
        for good in ('lsfg/Cache/Performance/0001.dksh', 'lsfg/Cache/Quality/x.dksh'):
            check(rx.search(good), f'installer: {good} refused')
        for bad in ('Lossless.dll', 'lsfg/Lossless.dll', 'lsfg/Cache/Performance/../x', 'game_root/default.xex',
                    'lsfg/Cache/Other/x.dksh'):
            check(not rx.search(bad), f'installer: {bad} accepted')
    check("await zip.addBytes(`config/lsfg/Cache/Deko3D/${f.path.slice('lsfg/Cache/'.length)}`, f.data);" in js,
          '733: the installer writes the cache to config/lsfg/Cache/Deko3D')

if FAILS:
    print('FAIL')
    for f in FAILS:
        print('  ' + f)
    sys.exit(1)
print('OK: ports 728-733 (pgr4-nx hand-off 6, the shared LSFG folder)')
