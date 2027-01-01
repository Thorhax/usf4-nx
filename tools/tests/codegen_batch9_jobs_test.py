#!/usr/bin/env python3
"""Port 2097: how many processes tools/codegen_batch9.py starts: no more than the free memory holds (1.1 GB each, 2 GB left for the others), never none, and as before where
the system does not say how much is free. A number given by --jobs or RENUT_CODEGEN_BATCH9_JOBS stands.
  python tools/tests/codegen_batch9_jobs_test.py"""
import os
import re
import sys

TOOLS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, TOOLS)
import codegen_batch9 as c  # noqa: E402

G = 2**30
bad = 0
for most, free, want in ((12, 31 * G, 12), (12, 15.3 * G, 12), (12, 9 * G, 6), (12, 4 * G, 1), (12, 1 * G, 1), (12, 0, 1), (4, 31 * G, 4), (12, None, 12), (1, None, 1)):
    got = c.jobs_by_memory(most, free)
    if got != want:
        bad += 1
        print('FAIL: %s at most, %s GB free: %d, expected %d' % (most, None if free is None else free / G, got, want))
free = c.free_memory()
if free is not None and not 0 < free < 2**50 or os.name == 'nt' and free is None:
    bad += 1
    print('FAIL: free_memory says', free)
text = open(os.path.join(TOOLS, 'codegen_batch9.py'), encoding='utf-8').read()
if not re.search(r'jobs = a\.jobs or jobs_by_memory\(', text):
    bad += 1
    print('FAIL: a number that was asked for does not stand')
print('codegen_batch9_jobs_test: ' + ('ok (%.1f GB free here)' % ((free or 0) / G) if not bad else 'FAILED'))
sys.exit(1 if bad else 0)
