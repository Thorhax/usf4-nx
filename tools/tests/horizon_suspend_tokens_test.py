#!/usr/bin/env python3
"""Port 930 (mua2-nx d16a208d): thread_suspend_tokens in threading_posix_horizon_waits.cpp (port 727's rule, as threading_posix.cpp has it).

The rule, modelled here: a Resume to 0 posts the suspend semaphore only for a thread that suspended itself on it (token_owed_), and resumes
with svcSetThreadActivity only a thread paused that way (svc_paused_). With the key false both happen on every resume to 0 (the old form).
The source is checked for the key (on), the two flags set at the two suspension paths, the old form behind !tokens, and the two files agreeing.

    python tools/tests/horizon_suspend_tokens_test.py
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


def resume(tokens, svc_paused, token_owed):
    """-> (svcSetThreadActivity resume issued, semaphore posted), as the source's Resume to 0 decides."""
    return (not tokens or svc_paused), (not tokens or token_owed)


# the model: a stale token never reaches a later self-suspension
check(resume(True, False, False) == (False, False), 'a running thread that was never suspended: no resume call, no stale token')
check(resume(True, True, False) == (True, False), 'paused from outside: resumed with the SVC, no token')
check(resume(True, False, True) == (False, True), 'suspended itself: the semaphore is posted, no SVC resume')
check(resume(False, False, False) == (True, True), 'key false: both, as before')

h = read('sdk/src/core/threading_posix_horizon_waits.cpp')
p = read('sdk/src/core/threading_posix.cpp')
check(re.search(r'REXCVAR_DEFINE_BOOL\(thread_suspend_tokens, true, "Threading"', h), 'the key, on, in the horizon file')
check(re.search(r'REXCVAR_DEFINE_BOOL\(thread_suspend_tokens, true, "Threading"', p), 'the key, on, in threading_posix.cpp (same default)')
check('(!tokens || svc_paused_) && !pthread_equal(thread_, pthread_self()) && !HandleGone()' in h, 'the SVC resume only for a paused thread (or key false)')
check('if (!tokens || token_owed_) {' in h and 'sem_post(suspend_sem_ptr());' in h, 'the semaphore only for an owed token (or key false)')
check(h.count('token_owed_ = true;') == 1 and h.count('svc_paused_ = true;') == 1, 'each flag set at its one suspension path')
check('bool token_owed_ = false;' in h and 'bool svc_paused_ = false;' in h, 'the flags start false')
check('#else\n      // Async-signal-safe wakeup for WaitSuspended() from signal handler path.\n      sem_post(suspend_sem_ptr());\n#endif' in h,
      'the non-Switch path still posts at every resume')
# the pause only counts when the SVC succeeded
check(re.search(r'if \(HandleGone\(\) \|\| RexSwitchPauseThread\(thread_\) != 0\) \{\s*return false;\s*\}', h), 'a failed pause records nothing')

if FAILS:
    print(len(FAILS), 'failure(s)')
    sys.exit(1)
print('horizon_suspend_tokens_test: OK')
