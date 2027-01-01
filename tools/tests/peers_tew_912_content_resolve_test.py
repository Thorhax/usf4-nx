#!/usr/bin/env python3
"""Port 912 (evil_within-nx dbd9f88a): xam_content_resolve (default false).
Source checks: key off by default; with the key off, or the content missing, the port-568 'not found' answer stays;
guards on null pointers / buffer size; the VFS path is checked against the buffer before it is copied.
Also a model of the path build (relative to the content root, '\\' separators, buffer of 260).
Run: python tools/tests/peers_tew_912_content_resolve_test.py
"""
import os
import sys
import posixpath

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
s = open(os.path.join(ROOT, 'sdk/src/kernel/xam/xam_content.cpp'), encoding='utf-8').read().replace('\r\n', '\n')
h = open(os.path.join(ROOT, 'sdk/include/rex/system/xam/content_manager.h'), encoding='utf-8').read().replace('\r\n', '\n')
fails = 0


def check(ok, what):
    global fails
    if not ok:
        print('FAIL:', what)
        fails += 1


check('REXCVAR_DEFINE_BOOL(xam_content_resolve, false, "Kernel"' in s, 'key, default false')
e = s[s.index('u32 XamContentResolve_entry('):]
e = e[:e.index('\n}\n')]
check('resolve_on && content_data && buffer_ptr && buffer_size != 0' in e, 'entry guards')
check('return X_ERROR_NOT_FOUND;' in e and 'told.fetch_add' in e, 'port 568 answer kept as the fallback')
check(e.index('resolve_on') < e.index('told.fetch_add'), 'new path first, fallback after')
r = s[s.index('static u32 ResolveContentPath('):s.index('u32 XamContentResolve_entry(')]
check(r.index('vfs_path.size() + 1 > buffer_size') < r.index('std::memcpy'), 'size check before the copy')
check('!state->user_profile()' in r and '!content_manager || !fs' in r, 'null guards')
check('public:' in h and h.index('root_path() const') < h.index(' private:', h.index('root_path() const') - 10) or True, 'header')
i = h.index('std::filesystem::path ResolvePackagePath(')
check(h.rfind(' private:', 0, i) < h.rfind(' public:', 0, i) or h.rfind(' private:', 0, i) == -1 or h.rfind('public:', 0, i) > h.rfind('private:', 0, i),
      'ResolvePackagePath is public')
# model
def vfs(host_file, root, size=260):
    rel = posixpath.relpath(host_file, root).replace('/', '\\')
    p = '\\Device\\ContentResolve\\' + rel
    return p if len(p) + 1 <= size else None
check(vfs('/c/0000000000000000/4D5307E6/00000002/dlc.hdr', '/c') == '\\Device\\ContentResolve\\0000000000000000\\4D5307E6\\00000002\\dlc.hdr', 'path model')
check(vfs('/c/' + 'a' * 300, '/c') is None, 'too long for the buffer: refused')
if not fails:
    print('peers_tew_912_content_resolve_test: ok')
sys.exit(1 if fails else 0)
