#!/usr/bin/env python3
"""Port 1015: the wiring around rex/filesystem/rename_rule.h (whose rule rename_rule_test.cpp tests).
 - NtSetInformationFile reads ReplaceIfExists as the byte it is, not as a word with three bytes nobody set;
 - the flag reaches the host rename, through every Rename of the chain; MoveFileA never replaces;
 - the replaced entry leaves the tree and can no longer delete the file that took its name;
 - a cut-off replacement is put back at the mount of a writable folder.
Run: python tools/tests/rename_replace_wiring_test.py
"""
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
fails = 0


def read(path):
    return open(os.path.join(ROOT, path), encoding='utf-8').read().replace('\r\n', '\n')


def check(ok, what):
    global fails
    if not ok:
        print('FAIL:', what)
        fails += 1


info = read('sdk/src/kernel/xboxkrnl/xboxkrnl_io_info.cpp')
check('*info_ptr.as<const uint8_t*>() != 0' in info and 'info->replace_existing' not in info, 'the flag is one byte')
check('file->Rename(target_file_path, replace_existing)' in info, 'and is handed on')
check('/*replace_existing=*/false' in read('sdk/src/kernel/crt/file.cpp'), 'MoveFileA never replaces')
entry = read('sdk/src/filesystem/entry.cpp')
check('REXCVAR_DEFINE_BOOL(filesystem_rename_replace, true, "Filesystem"' in entry, 'the key, on by default')
body = entry[entry.index('X_STATUS Entry::Rename('):entry.index('std::unique_ptr<Entry> Entry::TakeChild')]
check('RenameEntryInternal(path_parts, replace_existing)' in body, 'the flag reaches the device')
check(body.index('RenameEntryInternal(') < body.index('RetireChild(target)'), 'the old entry goes only after a rename that worked')
check('entry->replaced_' in entry[entry.index('bool Entry::Delete(Entry* entry)'):entry.index('bool Entry::Delete() {')],
      'a replaced entry deletes nothing')
host = read('sdk/src/filesystem/devices/host_path_entry.cpp')
check('ReplaceByRename(' in host and 'X_STATUS_OBJECT_NAME_COLLISION' in host, 'the host side')
device = read('sdk/src/filesystem/devices/host_path_device.cpp')
populate = device[device.index('void HostPathDevice::PopulateEntry('):]
check(re.search(r'if \(quick\) \{.*?kReplacedSuffix.*?SortAnswers\(', populate, re.S), 'put back at a writable mount only')
if not fails:
    print('rename_replace_wiring_test: ok')
sys.exit(1 if fails else 0)
