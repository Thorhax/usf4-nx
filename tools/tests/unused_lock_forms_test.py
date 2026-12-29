#!/usr/bin/env python3
"""Ports 287 and 2051: the lock hooks' forms with a later XDK's unused second argument. The five are taken out of hooks/resource.cpp as they
are and called with a number for each argument: every one but the unused must reach the base's hook in its place."""
import os
import re
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
CLANG = 'C:/devkitPro/msys2/clang64/bin/clang++.exe'
# form: (the arguments the base's hook takes, by the later form's own order; 1 is the unused one)
FORMS = {'LockResource': ('LockResource_hook', 10, True), 'D3D_LockSurface': ('D3D_LockSurface_hook', 9, False),
         'D3D_Lock2DSurface': ('D3D_Lock2DSurface_hook', 7, False), 'D3DLineTexture_LockRect': ('D3DLineTexture_LockRect_hook', 6, False),
         'D3DSurface_LockRect': ('D3DSurface_LockRect_hook', 5, False)}


def main():
    text = open(os.path.join(ROOT, 'app/src/renut_engine/gpu/d3d/hooks/resource.cpp'), encoding='utf-8').read().replace('\r\n', '\n')
    code = ['#include <cstdio>', '#include <initializer_list>', '#include <vector>', 'using u32 = unsigned; using mapped_u32 = unsigned;',
            'static std::vector<u32> got; static int bad;',
            'static void Check(const char* what, std::initializer_list<u32> want) { const bool ok = got == std::vector<u32>(want); '
            'std::printf("%s %s\\n", ok ? "ok  " : "FAIL", what); bad += !ok; got.clear(); }']
    calls = []
    for name, (inner, count, returns) in FORMS.items():
        found = re.findall(r'\[\[maybe_unused\]\] ((?:u32|void) %s_unused_hook\([^)]*\) \{\n.*?\n\})' % name, text, re.S)
        assert len(found) == 1, '%s: %d forms' % (name, len(found))
        assert found[0].split('(')[1].split(')')[0].count(',') == count - 1, name + ': the number of arguments'
        kind = 'u32' if returns else 'void'
        code.append('static %s %s(%s) { got = {%s};%s }' % (kind, inner, ', '.join('u32 a%d' % i for i in range(count - 1)),
                                                           ', '.join('a%d' % i for i in range(count - 1)), ' return 7;' if returns else ''))
        code.append(found[0])
        call = '%s_unused_hook(%s)' % (name, ', '.join(str(100 + i) for i in range(count)))
        want = ', '.join(str(100 + i) for i in range(count) if i != 1)
        calls.append(('  if (%s != 7) ++bad;' % call if returns else '  %s;' % call) + ' Check("%s", {%s});' % (name, want))
    code += ['int main() {'] + calls + ['  return bad != 0;', '}']
    with tempfile.TemporaryDirectory() as d:
        cpp, exe = os.path.join(d, 't.cpp'), os.path.join(d, 't.exe')
        open(cpp, 'w', encoding='utf-8').write('\n'.join(code) + '\n')
        subprocess.run([CLANG, '-std=c++20', '-static', cpp, '-o', exe], check=True)
        r = subprocess.run([exe], capture_output=True, text=True)
    print(r.stdout.strip())
    if r.returncode:
        sys.exit('unused_lock_forms_test: FAILED')
    print('unused_lock_forms_test: all hold')


if __name__ == '__main__':
    main()
