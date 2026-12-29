#!/usr/bin/env python3
"""Port 1013: the guest file system's own lock (rex/filesystem/fs_lock.h), and no file work under the kernel's global
critical region. Source checks, over all of sdk/src and sdk/include:
 - nothing of the file system names the global region, except the choice in entry.cpp (so the order is always region
   first, file system second);
 - the key, on by default, and the one mutex behind it;
 - in sdk/src/system and sdk/src/kernel no block that holds the region does file work (a brace-scope scan from each
   Acquire to the end of its block, or to its unlock()).
Run: python tools/tests/fs_own_lock_test.py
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


def strip(text):
    """The code without comments and string contents (same length and line breaks)."""
    def blank(m):
        return re.sub(r'[^\n]', ' ', m.group(0))
    return re.sub(r'//[^\n]*|/\*.*?\*/|"(?:\\.|[^"\\\n])*"', blank, text, flags=re.S)


def sources(*folders):
    for folder in folders:
        for base, _, names in os.walk(os.path.join(ROOT, folder)):
            for n in names:
                if n.endswith(('.cpp', '.h')):
                    p = os.path.join(base, n)
                    yield os.path.relpath(p, ROOT).replace(os.sep, '/'), strip(open(p, encoding='utf-8', errors='replace').read())


# 1. The file system never takes the region itself.
for path, code in sources('sdk/src/filesystem', 'sdk/include/rex/filesystem'):
    uses = re.findall(r'global_critical_region', code)
    if path == 'sdk/src/filesystem/entry.cpp':
        check(len(uses) == 1 and 'rex::thread::global_critical_region::mutex()' in code, 'entry.cpp: only the choice names the region')
    else:
        check(not uses, path + ' names the global critical region')

entry = open(os.path.join(ROOT, 'sdk/src/filesystem/entry.cpp'), encoding='utf-8').read()
check('REXCVAR_DEFINE_BOOL(filesystem_own_lock, true, "Filesystem"' in entry, 'the key, on by default')
check(re.search(r'static std::recursive_mutex& chosen =\s+REXCVAR_GET\(filesystem_own_lock\) \? own :', entry), 'one mutex, chosen once')

# 2. No file work with the region held.
ACQUIRE = re.compile(r'auto (\w+) = (?:\w+(?:->|\.))?(?:global_critical_region_\.Acquire|(?:rex::thread::)?global_critical_region::AcquireDirect)\(\);')
FILE_WORK = re.compile(r'std::filesystem::(?:exists|remove|remove_all|rename|create_director\w+|is_regular_file|is_directory|status|file_size|copy\w*)\('
                       r'|\bOpenFile\(|\bListFiles(?:Quick)?\(|\bReadSync\(|\bWriteSync\(|->ResolvePath\(|\bGetInfo\(|\bfopen\(|\bfread\(|\bfwrite\('
                       r'|\bReadContentHeaderFile\(|\bResolveModulePath\(|->GetModule\(|\bLoadFromFile\(|\bRemoveTree\('
                       # Port 1031: the music player: it opens a song, or takes its own lock (which comes before the region).
                       r'|\bPlayActiveSong\(|\bXMPStop\(|player->(?:Play|Stop)\(')


def held_blocks(code):
    for m in ACQUIRE.finditer(code):
        depth, i = 0, m.end()
        while i < len(code):
            if code[i] == '{':
                depth += 1
            elif code[i] == '}':
                depth -= 1
                if depth < 0:
                    break
            i += 1
        block = code[m.end():i]
        unlock = block.find(m.group(1) + '.unlock()')
        yield m.start(), block if unlock < 0 else block[:unlock]


held = 0
for path, code in sources('sdk/src/system', 'sdk/src/kernel'):
    for at, block in held_blocks(code):
        held += 1
        for w in FILE_WORK.finditer(block):
            line = code.count('\n', 0, at) + 1
            check(False, '%s:%d holds the global region over %s' % (path, line, w.group(0)))
check(held > 60, 'the scan found the places that take the region (%d)' % held)

# The scan itself: it sees file work in the block and not after it.
probe = 'void f() { { auto g = global_critical_region_.Acquire(); a(); } fopen(x); auto h = global_critical_region_.Acquire(); fopen(y); }'
hits = [bool(FILE_WORK.search(b)) for _, b in held_blocks(probe)]
check(hits == [False, True], 'the scan: %r' % hits)

if not fails:
    print('fs_own_lock_test: ok (%d places that take the region)' % held)
sys.exit(1 if fails else 0)
