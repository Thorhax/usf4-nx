#!/usr/bin/env python3
"""Port 911 (evil_within-nx dbd9f88a): vfs_open_miss_resolve (default true) in VirtualFileSystem::OpenFile.
Source checks: the key, the lookup after the child's miss only, and its four guards.
Run: python tools/tests/peers_tew_911_vfs_miss_test.py
"""
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
s = open(os.path.join(ROOT, 'sdk/src/filesystem/virtual_file_system.cpp'), encoding='utf-8').read().replace('\r\n', '\n')
fails = 0


def check(ok, what):
    global fails
    if not ok:
        print('FAIL:', what)
        fails += 1


check('REXCVAR_DEFINE_BOOL(vfs_open_miss_resolve, true, "Filesystem"' in s, 'key, default true')
m = re.search(r'entry = parent_entry->GetChild\(file_name\);\n(.*?)\n  \} else \{', s, re.S)
check(m is not None, 'lookup sits right after the child lookup, inside the parent branch')
if m:
    blk = m.group(1)
    for g in ('!entry', 'miss_resolve', '!root_entry', '!parent_entry->is_read_only()', '!file_name.empty()', 'ResolvePath(open_path)'):
        check(g in blk, 'guard/call ' + g)
check(s.count('ResolvePath(open_path)') == 2, 'the else branch is unchanged (one more use)')
if not fails:
    print('peers_tew_911_vfs_miss_test: ok')
sys.exit(1 if fails else 0)
