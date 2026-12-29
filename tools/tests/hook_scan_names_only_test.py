#!/usr/bin/env python3
"""Port 1038 (clos2-nx, 2026-12-25): the scans for hooked functions leave out the sources that only name functions (the thunk list
app/src/renut_branch_thunks.inc, the code generator's own sources) and, by name, comments; a real hook is still found.
    python tools/tests/hook_scan_names_only_test.py
"""
import os
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, 'tools'))
import direct_calls as dc  # noqa: E402
import dead_ctx_defs as dcd  # noqa: E402
import call_reloads  # noqa: E402

bad = 0


def check(ok, what):
    global bad
    bad += not ok
    print(('ok   ' if ok else 'FAIL ') + what)


FILES = {
    'app/src/renut_branch_thunks.inc': 'RENUT_BRANCH_THUNK(82100000, sub_82200000)  // __restgprlr_14\n',
    'app/src/hooks.cpp': '// sub_82200000 and __restgprlr_29 are named here only\nREX_HOOK_RAW(sub_82300000) {}\n'
                         'REX_HOOK_RAW(__savegprlr_14) {}\nREX_HOOK_RAW(rex_strncat) {}\n',
    'sdk/src/codegen/phase_register.cpp': '{0xe9c1ff68, &state.restGpr14Address, "__restgprlr_14"}, 0x82400000\n',
    'sdk/include/rex/codegen/config.h': 'uint32_t x = 0x82500000;\n',
    'sdk/src/codegen_like.cpp': 'REX_HOOK_RAW(sub_82600000) {}\n',
}
with tempfile.TemporaryDirectory() as d:
    for name, text in FILES.items():
        path = os.path.join(d, name)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        open(path, 'w', encoding='utf-8').write(text)
    dc.SOURCES = [os.path.join(d, 'app', 'src'), os.path.join(d, 'sdk', 'src'), os.path.join(d, 'sdk', 'include')]
    dc.NAMES_ONLY = [os.path.normcase(os.path.abspath(os.path.join(d, p))) for p in
                     ('app/src/renut_branch_thunks.inc', 'sdk/src/codegen', 'sdk/include/rex/codegen')]
    dcd.lds.ROOT = d
    gen = os.path.join(d, 'gen')
    os.makedirs(gen)
    recomp = os.path.join(gen, 'x_recomp.0.cpp')
    open(recomp, 'w').write(''.join('DEFINE_REX_FUNC(%s) {\n}\n' % n for n in ('rex_strncat', '__restgprlr_14', 'rex_other')))
    names = {'__restgprlr_14', '__restgprlr_29', '__savegprlr_14', 'rex_strncat', 'rex_other'}

    check(dc.hooked(gen) == {'sub_82300000', 'sub_82600000'}, 'by address: the two real hooks, no thunk, no generator source')
    check(dcd.hooked_names(names) == {'__savegprlr_14', 'rex_strncat'}, 'by name: the two real hooks, no comment, no generator source')
    check(call_reloads.hooked_named(gen, [recomp], set(), dc) == {'rex_strncat'}, 'call_reloads: the real hook only')
    dc.THUNKS_AS_HOOKS = True
    check({'sub_82200000', 'sub_82400000', 'sub_82500000'} <= dc.hooked(gen), 'RENUT_THUNKS_AS_HOOKS=1: by address as before')
    check(dcd.hooked_names(names) == {'__savegprlr_14', 'rex_strncat', '__restgprlr_14', '__restgprlr_29'}, 'and by name')
    dc.THUNKS_AS_HOOKS = False

# The other two scans ask the same question (their sources are read as text: they walk the whole tree).
for tool, text in (('localize_native.py', 'if direct_calls.names_only(path):'), ('stale_mentions.py', 'ln.direct_calls.names_only(')):
    check(text in open(os.path.join(ROOT, 'tools', tool), encoding='utf-8').read(), tool + ' asks names_only')
check('names_only' not in open(os.path.join(ROOT, 'tools', 'leaf_dead_stores.py'), encoding='utf-8').read(),
      "leaf_dead_stores.address_taken still reads the thunk list (a thunk's target is entered from anywhere)")
print('%d failed' % bad if bad else 'all ok')
sys.exit(bad != 0)
