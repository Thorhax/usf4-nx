#!/usr/bin/env python3
"""Port 1833 (2026-12-28): a list of the generator's own under app/ names functions without hooking or calling them. The register analyses
(tools/leaf_dead_stores.py's address_taken, for reg_liveness.py and dead_ctx_defs.py) read such a name as a call from C++ unless the file
is one they know: every register live at the function's return, and so on down its calls. Every app/*.txt has to be known, and what the
lists name must not be "taken" by them; a real hook in a toml still is.
    python tools/tests/generator_lists_test.py
"""
import glob
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, 'tools'))
import leaf_dead_stores as lds  # noqa: E402

bad = 0


def check(ok, what):
    global bad
    bad += not ok
    print(('ok   ' if ok else 'FAIL ') + what)


known = {os.path.normcase(p) for p in (lds.NON_HOOK_LIST, lds.NON_HOOK_LIST_NO_CACHE) + lds.GENERATOR_LISTS}
for path in sorted(glob.glob(os.path.join(ROOT, 'app', '*.txt'))):
    name = os.path.basename(path)
    check(name == 'CMakeLists.txt' or os.path.normcase(os.path.abspath(path)) in known,
          'app/%s is a list the register analyses know (leaf_dead_stores.GENERATOR_LISTS)' % name)

# The scan itself, over this tree, with every function a list or the tomls name as a start.
source = open(os.path.join(ROOT, 'tools', 'leaf_dead_stores.py'), encoding='utf-8').read()
first = source.index("    sources = [os.path.join(ROOT, 'app', 'src')")
part = source[first:source.index('    return taken\n', first)]
starts = set()
for path in glob.glob(os.path.join(ROOT, 'app', '*.txt')) + glob.glob(os.path.join(ROOT, 'app', '*.toml')):
    starts |= {int(h, 16) for h in re.findall(r'(?<![0-9A-Fa-f])8[0-9A-F]{7}(?![0-9A-Fa-f])', open(path, encoding='utf-8', errors='ignore').read())}
import collections  # noqa: E402
taken = collections.defaultdict(set)
space = dict(vars(lds), taken=taken, starts=starts)
exec('if True:\n' + part, space)
by = collections.Counter(reason for reasons in taken.values() for reason in reasons)
lists = sorted(r for r in by if re.match(r'named in app/[^/]*\.txt$', r))
check(not lists, 'no list under app/ makes a function "taken"%s' % (': ' + ', '.join('%s %d' % (r, by[r]) for r in lists) if lists else ''))
hooks = os.path.join(ROOT, 'app', 'overrides.toml')
if os.path.exists(hooks) and re.search(r'8[0-9A-F]{7}', open(hooks, encoding='utf-8', errors='ignore').read()):
    check(by.get('named in app/overrides.toml', 0) > 0, 'the hooks of app/overrides.toml still do')
sys.exit(bad != 0)
