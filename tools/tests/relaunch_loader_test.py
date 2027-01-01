#!/usr/bin/env python3
"""Port 935 (mua2-nx d16a208d): the relaunch to the homebrew loader pauses every host thread and undoes the code blocks' swap first.

Source checks (nothing here runs on a console): the two keys (both on); in XamLoaderLaunchTitle the order is: guest threads paused, the log
flushed, host threads paused (key), swap undone (key), _exit; RexCodeBlocksRestore allocates nothing and writes no global but g_swapped
(the other threads are paused, one perhaps inside malloc), refuses a stack in the data segment, does nothing when no swap was made, and
undoes only on success; the stub's page is set aside at the swap; the pause skips the caller and zero handles and takes no lock.

    python tools/tests/relaunch_loader_test.py
"""
import os, re, sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..'))
FAILS = []


def read(rel):
    return open(os.path.join(ROOT, rel), 'rb').read().decode('utf-8').replace('\r\n', '\n')


def check(cond, what):
    if not cond:
        FAILS.append(what)
        print('FAIL:', what)


x = read('sdk/src/kernel/xam/xam_info.cpp')
for key in ('xam_relaunch_pause_host_threads', 'xam_relaunch_restore_code_blocks'):
    check(re.search(r'REXCVAR_DEFINE_BOOL\(%s, true, "Kernel"' % key, x), key + ': defined, on')
i = x.find('paused {} threads, loading the NRO again')
tail = x[i:i + 900]
order = [tail.find(s) for s in ('rex::FlushLogging();', 'if (REXCVAR_GET(xam_relaunch_pause_host_threads)) RexSwitchPauseOtherThreads();',
                                'if (REXCVAR_GET(xam_relaunch_restore_code_blocks)) RexCodeBlocksRestore();', '_exit(0);')]
check(all(o >= 0 for o in order) and order == sorted(order), 'order: flush, host threads, swap back, _exit: %r' % order)
check('REXKRNL_INFO' not in tail[order[1]:order[3]], 'nothing logged after the host threads are paused')

c = read('sdk/src/ui/switch_code_blocks.cpp')
j = c.find('static unsigned int Restore(int ordered) {')
check('unsigned int RexCodeBlocksRestore(void) { return Restore(0); }' in c, 'port 935 as it was with the ordered exit off')
fn = c[j:c.find('\n}\n', j) + 3]
check(j > 0, 'RexCodeBlocksRestore exists')
check('if (!g_swapped) return 0;' in fn, 'no swap made: nothing to undo')
check('if (sp >= d.va && sp < d.va + d.size) return 1;' in fn, 'a stack in the data segment: refused')
check('if (!g_back_page) return 2;' in fn, 'no page set aside: refused')
code = re.sub(r'//[^\n]*', '', fn)
for bad in ('malloc', 'memalign', 'new ', 'snprintf', 'REXLOG', 'std::string', 'free('):
    check(bad not in code, 'Restore allocates or logs nothing (%s)' % bad)
check('if (rc == 0) g_swapped = false;' in fn, 'the flag clears only when the swap back worked')
check(fn.find('memcpy(reinterpret_cast<void*>(d.old_src)') < fn.find('(stub_va)(&back)'), 'the data copied back right before the swap back')
check('g_back_page = memalign(kPage, kPage);' in c and c.find('g_swapped = true;') < c.find('g_back_page = memalign'), 'the stub page is set aside at the swap')
# Port 1214 (fh1-nx): the loader's copy of the code may have been in use as memory: written back from the running code, before the data.
check(0 < fn.find('if (g_old_next) {') < fn.find('memcpy(reinterpret_cast<void*>(s.old_src), reinterpret_cast<const void*>(s.va), s.size);')
      < fn.find('memcpy(reinterpret_cast<void*>(d.old_src)'), 'the code goes back to a copy that was reused, before the data')
check('if (static_cast<int>(i) == g_swap_data) continue;' in fn, 'the data has its own copy')
take = c[c.find('extern "C" void* RexCodeBlocksTakeOldCopy('):]
check('if (!g_swapped) return nullptr;' in take and 'info.perm == Perm_Rw && info.attr == 0' in take,
      'nothing is handed out without a swap, or that the kernel does not call plain heap')

p = read('sdk/src/ui/switch_perf.cpp')
j = p.find('unsigned int RexSwitchPauseOtherThreads(void) {')
fn = p[j:p.find('\n}\n', j) + 3]
check(j > 0 and 'h != self' in fn and 'h && ' in fn, 'the pause skips the caller and empty handles')
check('lock' not in fn and 'malloc' not in fn and 'new ' not in fn, 'the pause takes no lock and allocates nothing')
check('pause(g_thread.handle);' in fn and 'for (auto& s : g_slots)' in fn, 'the profiler thread and every slot')

# Port 1018 (sims3-nx): the restart through the system comes first; the loader's way is what is left when it returns.
check('REXCVAR_DEFINE_BOOL(xam_relaunch_by_system, false, "Kernel"' in x, 'xam_relaunch_by_system: defined, off')
check('REXCVAR_DEFINE_INT32(xam_relaunch_test, 0, "Kernel"' in x, 'the test start is off')
code_x = re.sub(r'//[^\n]*', '', x)
loads = len(re.findall(r'\n +envSetNextLoad\(__system_argv', code_x))
asked = len(re.findall(r'\n +RestartThroughSystem\(\); *\n +envSetNextLoad\(__system_argv', code_x))
check(loads == asked == 1, 'the system is asked right before the loader: %d of %d' % (asked, loads))
k = code_x.find('void RestartThroughSystem() {')
fn = code_x[k:code_x.find('\n}\n', k)]
check(fn.count('RexSwitchLeaveThroughSystem(') == 1 and 'RexSwitchLeaveThroughSystem(0)' not in fn,
      'a refused start leaves the program running (the loader follows)')
check(code_x.find('RexSwitchRememberForwarder(OwnNro())') > code_x.find('if (REXCVAR_GET(xam_relaunch_by_system)) {') > 0,
      'forwarder_id.txt is written only with the key')
r = read('sdk/src/ui/switch_restart.cpp')
fn = re.sub(r'//[^\n]*', '', r[r.find('RexSwitchLeaveThroughSystem(unsigned long long target) {'):])
order = [fn.find(t) for t in ('appletLockExit();', 'appletRequestLaunchApplication(', 'RexSwitchPauseOtherThreads();',
                              'appletUnlockExit();\n  Leave(')]
check(all(o >= 0 for o in order) and order == sorted(order), 'order: exit held, start asked, threads paused, exit let go: %r' % order)
leave = re.sub(r'//[^\n]*', '', r[r.find('[[noreturn]] void Leave'):r.find('}  // namespace')])
for bad in ('malloc', 'printf', 'fopen', 'REXLOG', 'std::', '__libnx_exit', '_exit('):
    check(bad not in leave, "nothing that may take a paused thread's lock at the end (%s)" % bad)
check('switch_restart.cpp' in read('sdk/cmake/rexglue_switch.cmake'), 'switch_restart.cpp is built')

# Port 1275 (MPayne3-nx): the ordered exit.
check('REXCVAR_DEFINE_BOOL(xam_relaunch_ordered_exit, true, "Kernel"' in x, 'xam_relaunch_ordered_exit: defined, on')
k = code_x.find('if (REXCVAR_GET(xam_relaunch_ordered_exit)) {')
block = code_x[k:code_x.find('uint32_t paused = 0;', k)]
order = [block.find(t) for t in ('guest.push_back(handle)', 'REXKRNL_INFO(', 'rex::FlushLogging();', 'RexSwitchLeaveToLoader(guest.data()')]
check(k > code_x.find('envSetNextLoad(__system_argv') > 0 and all(o >= 0 for o in order) and order == sorted(order),
      'the handles, the log and its flush, then the exit: %r' % order)
check('svcSetThreadActivity' not in block, 'nothing is paused before the locks are taken')
fn = re.sub(r'//[^\n]*', '', r[r.find('void RexSwitchLeaveToLoader('):])
fn = fn[:fn.find('\n}\n')]
order = [fn.find(t) for t in ('virtmemLock();', '__malloc_lock(_REENT);', 'fsdevUnmountAll();', 'svcSetThreadActivity(guest[i], ThreadActivity_Paused)',
                              'RexSwitchPauseOtherThreads();', 'RexCodeBlocksRestoreOrdered();', '_exit(0);')]
check(all(o >= 0 for o in order) and order == sorted(order), 'order: both locks, the card, the pauses, the swap, _exit: %r' % order)
check('nlock' not in fn, 'no lock is given back (it would go to a paused thread)')
fn = c[c.find('static unsigned int Restore(int ordered) {'):]
fn = re.sub(r'//[^\n]*', '', fn[:fn.find('\n}\n')])
check(fn.count('if (!ordered) virtmemLock();') == fn.count('virtmemLock();') == 1, 'the lock its caller holds is not taken again')
check('CanMove(s.va, ' in fn and 'CanTake(s.old_src, ' in fn, 'both the running pages and the loader\'s are looked at')
check(0 < fn.find('if (!free_now) return 5;') < fn.find('svcMapProcessCodeMemory('), 'every segment is looked at before one moves')

if FAILS:
    sys.exit(1)
print('relaunch_loader_test: OK')
