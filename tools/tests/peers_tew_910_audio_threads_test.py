#!/usr/bin/env python3
"""Port 910 (evil_within-nx dbd9f88a): audio_guest_threads_system_core.

Source checks (no build here): the key exists, off by default, kInitOnly; one function decides; both entry points call it;
without a system core, or for the main thread, or with the key off, it returns before touching anything.
Run: python tools/tests/peers_tew_910_audio_threads_test.py
"""
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
failures = 0


def check(ok, what):
    global failures
    if not ok:
        print('FAIL:', what)
        failures += 1


def src(p):
    return open(os.path.join(ROOT, p), encoding='utf-8').read().replace('\r\n', '\n')


a = src('sdk/src/kernel/xboxkrnl/xboxkrnl_audio.cpp')
x = src('sdk/src/audio/xma_decoder.cpp')
check(re.search(r'REXCVAR_DEFINE_BOOL\(audio_guest_threads_system_core, false,', a), 'key defined, default false')
check('kInitOnly' in a[a.index('audio_guest_threads_system_core'):a.index('audio_guest_threads_system_core') + 900], 'kInitOnly')
door = a[a.index('extern "C" void RexAudioPromoteGuestThread(const char* what) {'):]
check('if (AudioThreadsMove()) [[unlikely]] PromoteGuestThread(what);' in door[:door.index('\n}\n')], 'the door asks both keys')
asks = a[a.index('static inline bool AudioThreadsMove() {'):]
check(all(k in asks[:asks.index('\n}\n')] for k in ('audio_xma_kick_thread_priority) > 0 ||', 'audio_guest_threads_system_core)')), 'both keys')
body = a[a.index('static void PromoteGuestThread(const char* what) {'):]  # (port 1466: out of line)
body = body[:body.index('\n}\n')]
i_key, i_sc, i_main, i_move = (body.index(s) for s in ('REXCVAR_GET(audio_guest_threads_system_core)',
                                                       'RexSwitchSystemCore() < 0', 'main_thread()',
                                                       'RexSwitchMoveCurrentThreadToSystemCore'))
check(i_key < i_sc < i_main < i_move, 'guards in order: key, system core, main thread, then the move')
check('SetCurrentThreadPriority' not in body, 'no priority change without the move (the peer raised it without a system core)')
check('thread_local bool done' in body, 'once a thread')
check('RexAudioPromoteGuestThread("XAudio submit")' in a, 'submit entry calls it')
check('RexAudioPromoteGuestThread("XMA kick")' in x, 'XMA kick calls it')
check(len(re.findall(r'Move.*ToSystemCore\(', a)) == 2, 'one move call (+ its declaration)')
check('extern "C" void RexAudioPromoteGuestThread(const char*) {}' in a, 'non-Switch stub')
if failures == 0:
    print('peers_tew_910_audio_threads_test: ok')
sys.exit(1 if failures else 0)
