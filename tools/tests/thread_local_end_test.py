"""Port 1500 (2026-12-27): devkitA64's GCC registers a thread_local's destructor only where it is declared inside a function
(__cxa_thread_atexit); one of a namespace or a class is dropped without a word. Looked at here: (1) what the installed compiler
does with each kind (told; a later compiler may mend it), (2) that the places which count on such a destructor declare it inside
a function. Without the compiler: (2) alone."""
import os, re, subprocess, sys, tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
bad = 0
gxx = os.path.join(os.environ.get('DEVKITPRO_WIN', 'C:/devkitPro'), 'devkitA64/bin/aarch64-none-elf-g++' + ('.exe' if os.name == 'nt' else ''))
KINDS = {
    'in a function': ('int f() { thread_local D d; return d.x; }', True),
    'in a namespace': ('thread_local D d; int f() { return d.x; }', None),
    'inline in a namespace': ('inline thread_local D d; int f() { return d.x; }', None),
    'a static member': ('struct S { static thread_local D d; }; thread_local D S::d; int f() { return S::d.x; }', None),
}
if os.path.isfile(gxx):
    with tempfile.TemporaryDirectory() as tmp:
        for kind, (text, must) in KINDS.items():
            open(tmp + '/a.cpp', 'w').write('struct D { int x = 0; ~D(); };\n' + text + '\n')
            r = subprocess.run([gxx, '-std=c++23', '-O2', '-S', '-o', '-', tmp + '/a.cpp'], capture_output=True, text=True)
            kept = '__cxa_thread_atexit' in r.stdout
            wrong = r.returncode != 0 or (must and not kept)
            bad += bool(wrong)
            print('%-5s a thread_local %-24s its destructor is %s' % ('WRONG' if wrong else 'ok', kind + ':', 'registered' if kept else 'dropped'))
else:
    print('      (no devkitA64 here: the compiler is not looked at)')
# file: the type whose destructor must run at a thread's end
PLACES = {'sdk/src/system/wait_registry.cpp': 'GiveSlotBack', 'sdk/src/core/filesystem_posix.cpp': r'std::unique_ptr<uint8_t\[\]>'}
for path, kind in PLACES.items():
    text = open(os.path.join(ROOT, path), encoding='utf-8', errors='replace').read()
    at = re.findall(r'(?m)^([ \t]*)(?:static )?thread_local ' + kind, text)
    ok = bool(at) and all(at)  # (indented: inside a function; a namespace's content is not indented in this tree)
    bad += not ok
    print('%-5s %s: %s' % ('ok' if ok else 'WRONG', path, kind.replace('\\', '')))
print('%d FAILED' % bad if bad else 'ALL OK')
sys.exit(bad != 0)
