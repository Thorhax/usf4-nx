#!/usr/bin/env python3
"""Port 1271: which folders ask for a file by its plain name only (HostPathDevice::AskPlainNamesOnly).
 - the saves and the utility partition, never a DLC folder (writable too, and an installer packs its files);
 - with the key, on by default; the listing that follows a miss still knows every name.
Run: python tools/tests/save_plain_names_test.py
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
    return open(os.path.join(ROOT, path), encoding='utf-8').read().replace('\r\n', '\n')


device = read('sdk/src/filesystem/devices/host_path_device.cpp')
check('REXCVAR_DEFINE_BOOL(filesystem_save_plain_names, true, "Filesystem"' in device, 'the key, on by default')
loop = device[device.index('for (const std::string_view suffix :'):]
loop = loop[:loop.index('SortAnswers(')]
check(loop.index('if (plain_only && !suffix.empty()) continue;') < loop.index('GetInfo('), 'the other names are not asked for')
check('ListFiles(current_entry->host_path())' in loop, 'a miss lists the folder, as before')
content = read('sdk/src/system/xam/content_manager.cpp')
check('if (data.content_type == XContentType::kSavedGame) device->AskPlainNamesOnly();' in content, 'saves only')
callers = []
for folder in ('sdk/src', 'app/src'):
    for at, _, names in os.walk(os.path.join(ROOT, folder)):
        for name in names:
            if name.endswith(('.cpp', '.h')):
                text = open(os.path.join(at, name), encoding='utf-8', errors='ignore').read()
                callers += [name] * len(re.findall(r'->AskPlainNamesOnly\(\)', text))
check(sorted(callers) == ['content_manager.cpp', 'xboxkrnl_io.cpp'], f'two callers: {callers}')
print('save_plain_names_test:', 'FAILED' if fails else 'ok')
sys.exit(1 if fails else 0)
