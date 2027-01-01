"""A test's program, run with an end: at most 'seconds' and 'most' bytes of its output kept (tests' --mutants: a break made on purpose
may print or loop for ever, and an output taken whole then grows in this process until the PC has no memory left)."""
import subprocess
import threading


def run_bounded(command, seconds=60, most=65536, env=None):
    """(status, output): the program's own status, or 1 with a line that says why it was stopped."""
    p = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, env=env)
    late = []
    timer = threading.Timer(seconds, lambda: (late.append(1), p.kill()))
    timer.start()
    try:
        out = p.stdout.read(most)
        more = len(out) == most
        if more:
            p.kill()
        p.stdout.close()
        status = p.wait()
    finally:
        timer.cancel()
        if p.poll() is None:
            p.kill()
            p.wait()
    text = out.decode('utf-8', 'replace')
    if more or late:
        return 1, text[:2000] + '\n(stopped: %s)' % ('it printed without end' if more else 'it did not end in %d s' % seconds)
    return status, text
