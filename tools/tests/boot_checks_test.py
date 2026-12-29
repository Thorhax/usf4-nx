#!/usr/bin/env python3
"""Ports 1258 (tekken6-nx) and 1259 (kanelynch-nx, gracemeria-nx, BAO-NX), source checks:
 - "No config file" is said only when there is none (the else of the exists() test, not of the data roots' line);
 - the loaded XEX's entry point is checked before the port patches or runs it, and the base's own check says nothing;
 - the keys for a title that looks at the disk are off or as before, and r2 is set where a thread's registers are.
Run: python tools/tests/boot_checks_test.py
"""
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
fails = 0


def check(ok, what):
    global fails
    if not ok:
        print('FAIL:', what)
        fails += 1


def read(path):
    return open(os.path.join(ROOT, path), encoding='utf-8').read()


app = re.sub(r'//[^\n]*', '', read('sdk/src/ui/rex_app.cpp'))
check(re.search(r'else if \(!rex::filesystem::Missing\(config_path_\)\)\s+REXLOG_INFO\("Loaded config[^;]*;\s+else\s+'
                r'REXLOG_INFO\("No config file', app), 'the else of the exists() test')
check(re.search(r'if \(!toml_roots_said\.empty\(\)\)\s+REXLOG_INFO\("Data roots[^;]*;\s+(?!else)', app), 'the data roots have none')
load, wrong, post = (app.find(s) for s in ('runtime_->LoadXexImage(xex_image)', 'ValidateXexEntryPoint(', 'OnPostLoadXexImage();'))
check(0 < load < wrong < post, 'loaded, checked, then handed to the port')
check(re.search(r'virtual std::string ValidateXexEntryPoint\(uint32_t entry_point\) const \{\s+\(void\)entry_point;\s+return \{\};',
                read('sdk/include/rex/rex_app.h')), 'the base takes every XEX')

check('REXCVAR_DEFINE_INT32(filesystem_null_device_sectors, 0x80,' in read('sdk/src/filesystem/devices/null_device.cpp'), '0x80 sectors')
io = read('sdk/src/kernel/xboxkrnl/xboxkrnl_io.cpp')
check('REXCVAR_DEFINE_BOOL(io_image_mount_probe, false,' in io, 'the probe is off')
check('io_control_code == 0x24400 && REXCVAR_GET(io_image_mount_probe)' in io, 'and behind its key')
state = read('sdk/src/system/thread_state.cpp')
check('REXCVAR_DEFINE_BOOL(kernel_initial_r2, true,' in state and
      'if (REXCVAR_GET(kernel_initial_r2)) context_->r2.u64 = 0x20000000;' in state, 'r2')

if fails:
    sys.exit(1)
print('boot_checks_test: ok')
