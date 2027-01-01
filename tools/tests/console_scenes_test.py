"""tools/console_scenes.py on made-up logs: the same three scenes cut by the 10 s reports at other places give the same seconds; a scene that
the log ends in does not count; threads of one name are added up; a build with 5 % less work reads as 5 % less."""
import os
import subprocess
import sys
import tempfile

TOOL = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'console_scenes.py')


def log(shift, scale, scenes=3, cut=False):
    """a title at 2 %, then scenes of 47 s with the main thread at 80 % and two workers at 20 % each, 30 s of title between"""
    t, load = 0, []
    load += [0.02] * (65 + shift)
    for k in range(scenes + cut):
        load += [0.80 * scale] * (47 if k < scenes else 20) + ([0.02] * 30 if k < scenes else [])
    out = []
    for a in range(0, len(load) - 9, 10):
        m = sum(load[a:a + 10]) * 10
        w = m / 4 if m > 5 else 0.5
        out.append('==== 10.0 s | mode: normal | game 55.0 fps | CPU total 20%%\n\n-- thread 5 "Main XThread (F8000004)": CPU %.2f%% | priority 0x3B\n'
                   '-- thread 6 "XT@82000000#1A": CPU %.2f%% | priority 0x3B\n-- thread 7 "XT@82000000#2B": CPU %.2f%% | priority 0x3B\n' % (m, w, w))
    return ''.join(out)


def main():
    with tempfile.TemporaryDirectory() as d:
        def write(name, text):
            os.makedirs(os.path.join(d, name, 'rex'))
            open(os.path.join(d, name, 'rex', 'rex_profile.log'), 'w').write(text)
            return os.path.join(d, name)
        runs = [write('a', log(0, 1.0)), write('b', log(6, 1.0)), write('c', log(3, 0.95))]
        r = subprocess.run([sys.executable, TOOL] + runs + ['--threads', 'Main XThread,XT@82000000'], capture_output=True, text=True)
        assert r.returncode == 0, r.stderr
        rows = [x.split() for x in r.stdout.split('\n') if 'CPU seconds' not in x and x.strip() and not x.startswith('  (')]
        a = float(rows[0][1])
        pct = [float(x.rstrip('%')) for row in rows[1:] for x in row if x.endswith('%')]
        assert abs(a - 3 * 47 * 0.8) < 2.0, rows[0]
        assert abs(pct[0]) < 0.8 and abs(pct[3] + 5) < 0.8, r.stdout
        short = write('d', log(0, 1.0, scenes=2, cut=True))
        r = subprocess.run([sys.executable, TOOL, short], capture_output=True, text=True)
        assert r.returncode and 'holds 2 whole scenes' in r.stderr, (r.stdout, r.stderr)
    print('console_scenes_test: OK')


if __name__ == '__main__':
    main()
