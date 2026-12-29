#!/usr/bin/env python3
"""Port 832 (pes13-nx): the self process handle without a loader stays behind its build key and cannot hang the start.

    python tools/tests/self_handle_test.py
"""
import os
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..'))
FAILS = []


def read(rel):
    return open(os.path.join(ROOT, rel), 'rb').read().decode('utf-8').replace('\r\n', '\n')


def check(cond, what):
    if not cond:
        FAILS.append(what)


src = read('sdk/src/core/guest_memory_switch.cpp')
hdr = read('sdk/src/core/guest_memory_switch.h')
check('#ifndef REX_GM_SELF_HANDLE\n#define REX_GM_SELF_HANDLE 0\n#endif' in src, 'off by default (not tested on every emulator)')
check('#if REX_GM_SELF_HANDLE' in src and '#else\nvoid InitSelfHandle() {}' in src, 'the key off: the empty form')
# Only without a loader: a loader's handle is used as it is.
check('if (envGetOwnProcessHandle() != INVALID_HANDLE) { g_self_handle_rc = 0; return; }' in src, 'loader handle first')
# The fallback to the pseudo-handle stays.
check('return g_self_handle != INVALID_HANDLE ? g_self_handle : CUR_PROCESS_HANDLE;' in src, 'the pseudo-handle fallback')
# No unbounded wait: the server's wait has a timeout, and the client is closed before the thread is waited for.
check('svcReplyAndReceive(&idx, &ctx->server, 1, INVALID_HANDLE, kSelfHandleWaitNs)' in src, 'finite server wait')
check('UINT64_MAX' not in src[src.index('SelfHandleServerMain'):src.index('void InitSelfHandle')], 'no infinite wait in the server')
a = src.index('svcCloseHandle(client);  /* also when the send failed')
b = src.index('threadWaitForExit(&t);', a)
check(0 < b - a < 400, 'client closed before the join')
check('InitSelfHandle();  /* port 832: before virtmemLock' in src, 'called before virtmemLock')
check('uint32_t RexGmSelfHandleResult(void);' in hdr and 'uint32_t RexGmSelfHandleResult(void) {' in src, 'result accessor')
if FAILS:
    print('self_handle_test FAILED:')
    for f in FAILS:
        print('  -', f)
    sys.exit(1)
print('self_handle_test: ok')
