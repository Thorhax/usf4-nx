#!/usr/bin/env python3
"""Ports 734-735 (ds2-nx 0.0.6 / 0.0.7): the audio after-frame hook, the guest wait observer, the region by language.

    python tools/tests/ds2_007_ports_test.py
"""
import os
import re
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..'))
FAILS = []


def read(rel):
    return open(os.path.join(ROOT, rel), 'rb').read().decode('utf-8').replace('\r\n', '\n')


def check(cond, what):
    if not cond:
        FAILS.append(what)


# 734: the hooks are declared, stored atomically, called only when set, and in the right place.
ah = read('sdk/include/rex/audio/audio_system.h')
check('using HookAfterFrame = void (*)(size_t client_index);' in ah and 'void SetHookAfterFrame(HookAfterFrame hook);' in ah,
      '734: HookAfterFrame declared')
ac = read('sdk/src/audio/audio_system.cpp')
# (since port 1682 in the one line every callback reads: EveryFrame's hook_after)
check('std::atomic<HookAfterFrame> hook_after{nullptr};' in ac and 'g_every_frame.hook_after.store(hook, std::memory_order_release);' in ac,
      '734: the after-frame hook stored atomically, none at first')
call = ac.find('if (const HookAfterFrame hook = g_every_frame.hook_after.load(std::memory_order_acquire))')
check(call > 0, '734: the after-frame hook called only when set')
check(ac.rfind('function_dispatcher_->Execute(thread->thread_state(), client_callback', 0, call) > 0 and
      ac.rfind('system::SetMutexReleasedDuringGuestWaits(nullptr);', 0, call) > 0,
      '734: the after-frame hook after the client callback and the guest lock')
th = read('sdk/include/rex/kernel/xboxkrnl/threading.h')
check('using GuestWaitObserver = void (*)(uint32_t guest_object);' in th, '734: GuestWaitObserver declared')
kt = read('sdk/src/kernel/xboxkrnl/xboxkrnl_threading.cpp')
check('std::atomic<GuestWaitObserver> g_guest_wait_observer{nullptr};' in kt, '734: the observer stored atomically')
single = kt[kt.find('u32 KeWaitForSingleObject_entry('):]
check(single.find('g_guest_wait_observer.load(std::memory_order_relaxed)') < single.find('uint64_t timeout ='),
      '734: KeWaitForSingleObject tells the observer first')
multi = kt[kt.find('u32 KeWaitForMultipleObjects_entry('):]
check('for (uint32_t n = 0; n < count && n < 64; n++)' in multi[:1200], '734: KeWaitForMultipleObjects bounded to 64 objects')

# 735: off by default; the mapping as ds2-nx's.
xi = read('sdk/src/kernel/xam/xam_info.cpp')
check(re.search(r'REXCVAR_DEFINE_BOOL\(xam_region_from_language, false, "Kernel"', xi), '735: the key, off')
fn = xi[xi.find('uint32_t xeXGetGameRegion() {'):]
fn = fn[:fn.find('\n}\n') + 3]
check(fn.find('if (!by_language) {\n    return 0xFFFFu;') > 0, '735: 0xFFFF with the key off')
for lang, region in (('kJapanese', '0x0101u'), ('kKorean', '0x01FFu'), ('kGerman', '0x02FEu'), ('kRussian', '0x02FEu')):
    i = fn.find(f'case rex::system::XLanguage::{lang}:')
    check(i > 0 and fn.find(f'return {region};', i) > 0, f'735: {lang} -> {region}')
check('default:\n      return 0xFFFFu;' in fn, '735: English, French, Spanish, Portuguese keep 0xFFFF')
check('#include <rex/system/xcontent.h>' in xi, '735: XLanguage included')

if FAILS:
    print('FAIL')
    for f in FAILS:
        print('  ' + f)
    sys.exit(1)
print('OK: ports 734-735 (ds2-nx 0.0.6 / 0.0.7)')
