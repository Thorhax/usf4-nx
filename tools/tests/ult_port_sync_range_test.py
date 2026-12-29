"""tools/ult_port_sync.py --range takes every commit (2026-12-18): before, only subjects matching "Port N" were taken, so the base's
multi-port commits ("Ports 908 and 909", "Ports 945-947") and its fixes without a number were silently left out of a sync.

A throwaway git repository with commits of each kind; ports_in_range must give all of them, oldest first, numbered, and --skip
must leave out only the numbers named.
Run: python tools/tests/ult_port_sync_range_test.py
"""
import os
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
import ult_port_sync as u  # noqa: E402

SUBJECTS = ['Port 900: a', 'Ports 908 and 909: b', 'Port 906 fix: c', 'Ports 945-947: d', 'Prompts: e', "Port 907's figures"]


def git(repo, *a):
    env = dict(os.environ, GIT_AUTHOR_NAME='t', GIT_AUTHOR_EMAIL='t@example.invalid', GIT_COMMITTER_NAME='t',
               GIT_COMMITTER_EMAIL='t@example.invalid')
    return subprocess.run(['git', '-C', repo, *a], capture_output=True, text=True, env=env, check=True).stdout.strip()


class TestRange(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        r = self.repo = self.tmp.name
        git(r, 'init', '-q')
        open(os.path.join(r, 'f.txt'), 'w').write('0\n')
        git(r, 'add', 'f.txt')
        git(r, 'commit', '-q', '-m', 'start')
        self.start = git(r, 'rev-parse', 'HEAD')
        for i, subject in enumerate(SUBJECTS):
            open(os.path.join(r, 'f.txt'), 'w').write('%d\n' % (i + 1))
            git(r, 'commit', '-q', '-am', subject)

    def tearDown(self):
        self.tmp.cleanup()

    def test_numbers(self):
        self.assertEqual([u.port_number(s) for s in SUBJECTS], [900, 908, 906, 945, 0, 907])

    def test_every_commit_taken(self):
        got = u.ports_in_range(self.repo, '%s..HEAD' % self.start, set())
        self.assertEqual([n for n, _ in got], [900, 908, 906, 945, 0, 907])  # oldest first, none left out

    def test_skip_only_the_named(self):
        got = u.ports_in_range(self.repo, '%s..HEAD' % self.start, {908, 945})
        self.assertEqual([n for n, _ in got], [900, 906, 0, 907])  # an unnumbered commit is never skipped


if __name__ == '__main__':
    unittest.main()
