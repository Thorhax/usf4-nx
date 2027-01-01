#!/usr/bin/env python3
"""Ports 724-727 (upstream ReXGlue v0.14.0's kernel fixes): each in place, behind its key, the old form kept for false.

    python tools/tests/rexglue_014_ports_test.py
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


def body(text, signature):
    i = text.find(signature)
    if i < 0:
        return ''
    j = text.find('\n}\n', i)
    return text[i:j + 3]


# ---- 724: physical heap
mem = read('sdk/src/system/xmemory.cpp')
check(re.search(r'REXCVAR_DEFINE_BOOL\(memory_physical_one_lock, true, "Memory"', mem), '724: the key, on')
for sig, parent_op in (('bool PhysicalHeap::Release(', 'parent_heap_->Release('),
                       ('bool PhysicalHeap::Decommit(', 'parent_heap_->Decommit('),
                       ('bool PhysicalHeap::Protect(', 'parent_heap_->Protect(')):
    fn = body(mem, sig)
    new = fn[:fn.find('  auto global_lock = global_critical_region_.Acquire();\n', fn.find('if (one_lock) {'))]
    trig = new.find('TriggerCallbacks(')
    lock = new.find('std::lock_guard<std::recursive_mutex> heap_lock(heap_mutex_);')
    parent = new.find(parent_op)
    child = new.find('return BaseHeap::')
    check(0 < trig < lock < parent < child, f'724 {sig}: callbacks, then both locks, then the parent, then the heap')
    check(new.find('AcquireHostPageReconcileLock()') < lock, f'724 {sig}: the global lock before heap_mutex_ (Alloc\'s order)')
    old = fn[len(new):]
    check(parent_op in old and 'TriggerCallbacks(' in old, f'724 {sig}: the old form kept for false')
alloc = body(mem, 'bool PhysicalHeap::Alloc(')
check(0 < alloc.find('AcquireHostPageReconcileLock()') < alloc.find('heap_lock(heap_mutex_)'), '724: Alloc takes the same two locks in that order')

# ---- 725: XAM task handles, IoDismountVolumeByFileHandle
task = read('sdk/src/kernel/xam/xam_task.cpp')
check(task.find('REXCVAR_DEFINE_BOOL(xam_task_handle_exact, true') < task.find('namespace rex {'),
      '725: the key at file scope (xboxkrnl_io.cpp declares it there)')
sched = body(task, 'u32 XamTaskSchedule_entry(')
check('if (!exact && handle_ptr) {\n    *handle_ptr = 12345;' in sched, '725: 12345 only with the key off')
check('*handle_ptr = thread->handle();' in sched and 'ReleaseHandle(thread->handle())' in sched,
      '725: the handle given, or closed when there is no pointer')
check(sched.find('*handle_ptr = 0;') < sched.find('return result;'), '725: a failed creation gives 0')
close = body(task, 'u32 XamTaskCloseHandle_entry(')
check('return REX_KERNEL_OBJECTS()->ReleaseHandle(handle);' in close, '725: XamTaskCloseHandle closes the handle')
io = read('sdk/src/kernel/xboxkrnl/xboxkrnl_io.cpp')
check(io.find('REXCVAR_DECLARE(bool, xam_task_handle_exact);') < io.find('namespace rex::kernel::xboxkrnl {'),
      '725: the declaration at file scope')
dis = body(io, 'u32 IoDismountVolumeByFileHandle_entry(')
check('X_STATUS_INVALID_HANDLE' in dis and 'X_STATUS_OBJECT_TYPE_MISMATCH' in dis, '725: the handle checked')

# ---- 726: VFS longest match
vfs = read('sdk/src/filesystem/virtual_file_system.cpp')
check(re.search(r'REXCVAR_DEFINE_BOOL\(vfs_longest_match, true, "Filesystem"', vfs), '726: the key, on')
check(vfs.count('FindMountName(') == 5, '726: links (twice) and devices (twice) through FindMountName')
check(not any(x in vfs for x in ('utf8_starts_with_case(path, s.first)', 'utf8_starts_with_case(result, s.first)',
                                   'utf8_starts_with_case(normalized_path, d->mount_path())',
                                   'utf8_starts_with_case(rooted, d->mount_path())')),
      '726: no lookup left on the first match')


# The C++ helper's rule, in Python (case-insensitive prefix, then the boundary and the longest).
def matches(path, name, components):
    if not path.lower().startswith(name.lower()):
        return False
    if not components or not name or len(path) == len(name):
        return True
    return name[-1] in '\\:' or path[len(name)] == '\\'


def find(names, path, longest):
    best = None
    for n in names:
        if not matches(path, n, longest):
            continue
        if not longest:
            return n
        if best is None or len(n) > len(best):
            best = n
    return best


devices = ['\\Device\\Cdrom0', '\\Device\\Cdrom01', '\\Device\\Harddisk0\\Partition1',
           '\\Device\\Harddisk0\\Partition1\\DLC']
cases = [('\\Device\\Cdrom01\\a.bin', '\\Device\\Cdrom0', '\\Device\\Cdrom01'),
         ('\\Device\\Harddisk0\\Partition1\\DLC\\x', '\\Device\\Harddisk0\\Partition1', '\\Device\\Harddisk0\\Partition1\\DLC'),
         ('\\Device\\Cdrom0\\default.xex', '\\Device\\Cdrom0', '\\Device\\Cdrom0'),
         ('\\device\\cdrom0', '\\Device\\Cdrom0', '\\Device\\Cdrom0')]
for path, old, new in cases:
    check(find(devices, path, False) == old, f'726 model, off: {path} -> {find(devices, path, False)}')
    check(find(devices, path, True) == new, f'726 model, on: {path} -> {find(devices, path, True)}')
links = ['game:', 'd:', 'update:', 'game:\\dlc']
for path, want in (('game:\\a', 'game:'), ('game:\\dlc\\b', 'game:\\dlc'), ('d:\\x', 'd:'), ('game:a', 'game:')):
    check(find(links, path, True) == want, f'726 model links: {path} -> {find(links, path, True)}')
# Where no two names overlap, the same answer either way.
for path in ('game:\\a', 'd:\\x', 'update:\\b', 'cache:\\c'):
    check(find(['game:', 'd:', 'update:'], path, True) == find(['game:', 'd:', 'update:'], path, False),
          f'726 model: {path} differs with no overlap')

# ---- 727: thread suspend tokens (Switch)
thr = read('sdk/src/core/threading_posix.cpp')
check(re.search(r'REXCVAR_DEFINE_BOOL\(thread_suspend_tokens, true, "Threading"', thr), '727: the key, on')
res = body(thr, '  bool Resume(uint32_t* out_previous_suspend_count = nullptr) {').replace('\n  }\n', '\n}\n')
res = thr[thr.find('  bool Resume(uint32_t* out_previous_suspend_count = nullptr) {'):thr.find('  bool Suspend(uint32_t* out_previous_suspend_count = nullptr) {')]
check('if (!tokens || token_owed_) {' in res and '(!tokens || svc_paused_)' in res, '727: the post and the svc resume owed only')
check(res.count('sem_post(suspend_sem_ptr());') == 2, '727: the Switch post and the other platforms\' post')
sus = thr[thr.find('  bool Suspend(uint32_t* out_previous_suspend_count = nullptr) {'):thr.find('  void Terminate(int exit_code) {')]
check(sus.find('token_owed_ = true;') < sus.find('WaitSuspended();'), '727: a self-suspension owes its token before it waits')
check('svc_paused_ = true;' in sus and sus.find('RexSwitchPauseThread(thread_) != 0') < sus.find('svc_paused_ = true;'),
      '727: svc_paused_ only after a pause that worked')
check('bool token_owed_ = false;' in thr and 'bool svc_paused_ = false;' in thr, '727: the two members')


# The Switch token rule, as a model: a thread created suspended, resumed, paused from outside, resumed, then
# suspending itself must stop (its wait finds no token).
def run(tokens):
    sem, count, owed, paused = 0, 1, False, False   # created suspended: count 1, waits on its state, not sem
    def resume():
        nonlocal sem, count, owed, paused
        count -= 1
        if count == 0:
            paused = False
            if not tokens or owed:
                owed = False
                sem += 1
    resume()                     # starts
    count += 1; paused = True    # paused from outside (svcSetThreadActivity)
    resume()
    count += 1; owed = True      # suspends itself: waits on sem
    stops = sem == 0             # it stops only if no token is waiting
    return stops
check(run(True), '727 model: on, a self-suspension stops')
check(not run(False), '727 model: off, the stale tokens let it run on (the bug)')

if FAILS:
    print('FAIL')
    for f in FAILS:
        print('  ' + f)
    sys.exit(1)
print('OK: ports 724-727 (ReXGlue v0.14.0)')
