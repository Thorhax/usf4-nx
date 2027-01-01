"""Port 2047 (brazuca-nx's finding): the crash report's first lines are in the file before anything that can fault or hang is asked."""
import os, sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
text = open(os.path.join(ROOT, 'sdk', 'src', 'core', 'exception_handler_switch.cpp'), encoding='utf-8').read()
body = text[text.index('extern "C" void RexSwitchCrashLog('):]
body = body[:body.index('\n}\n')]
bad = 0


def check(ok, what):
    global bad
    print('%s  %s' % ('ok  ' if ok else 'FAIL', what))
    bad += not ok


first = body.find('Save();')
check(0 < body.index('Append(b, "pc 0x') < first < body.index('if (ctx) {'), 'the reason, the build, the thread and the pc are written first')
second = body.find('Save();', first + 1)
check(body.index('"fp  0x') < second < body.index('"frame chain:'), 'the registers before the stack is walked')
third = body.find('Save();', second + 1)
check(body.index('RexCrashCurrentGuestBacktrace(guest_frames') < third < body.index('RexSwitchStderrRecent ?'), 'the rest behind the guest\'s backtrace')
check('WriteCrashFile(b.data + saved, b.len - saved);' in body and 'saved = b.len;' in body and 'WriteCrashFile(b.data, b.len)' not in body, 'nothing twice')
print('crash_report_stages_test: ' + ('%d FAILED' % bad if bad else 'all hold'))
sys.exit(1 if bad else 0)
