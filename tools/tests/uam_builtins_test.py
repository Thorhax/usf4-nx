#!/usr/bin/env python3
"""Port 1940: uam makes a built-in function of GLSL when a shader first names it, from lists that are constant data. Prints all 303 functions
(2,387 signatures: where each is available, its body) and compares with what Mesa's own lists gave (GOLDEN, taken before the port),
named in the lists' order, in the reverse order, and all made at once (-DUAM_ALL_BUILTINS_AT_ONCE).

    python tools/tests/uam_builtins_test.py [UAM_BUILD]     (a PC build of uam with libuamlib.a; out/deko3d_tools/uam-build)
    ... --print FILE                                        (writes the text; after a wanted change of a function: the new GOLDEN)
"""
import hashlib, os, re, shutil, subprocess, sys, tempfile

GOLDEN = '9a8699870d8ff5546984644b8b367df7d2a7525c0257840d7253ec5b8a76cb4c'
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
UAM = os.path.join(ROOT, 'app', 'thirdparty', 'uam')
GLSL = os.path.join(UAM, 'mesa-imported', 'glsl')


def names():
    text = open(os.path.join(GLSL, 'builtin_functions.cpp'), encoding='utf-8').read()
    lists = text[text.index('\ncreate_intrinsics('):text.index('\n#undef add_function')]
    images = text[text.index('\nbuiltin_builder::add_image_functions('):]
    images = images[:images.index('\n}\n')]
    found = re.findall(r'add_function\(\s*"(\w+)"', lists) + re.findall(r'^   [A-Z0-9_]+\((\w+)\)$', lists, re.M) + re.findall(r'"(\w+)"', images)
    return list(dict.fromkeys(found)) + ['no_such_function', 'main']


def main():
    args = [a for a in sys.argv[1:] if a != '--print']
    out = args.pop() if '--print' in sys.argv else None
    build = args[0] if args else os.path.join(ROOT, 'out', 'deko3d_tools', 'uam-build')
    lib = os.path.join(build, 'libuamlib.a')
    clang = shutil.which('clang++') or 'C:/devkitPro/msys2/clang64/bin/clang++.exe'
    if not os.path.exists(lib) or not (shutil.which(clang) or os.path.exists(clang)):
        print('uam_builtins_test: skipped (no %s, or no clang++)' % lib)
        return 0
    env = dict(os.environ, PATH=os.path.dirname(os.path.abspath(clang)) + os.pathsep + os.environ['PATH'])
    include = [UAM, UAM + '/source', UAM + '/mesa-imported', UAM + '/generated', UAM + '/generated/glsl', GLSL]
    flags = ['-O1', '-w', '-DDESKTOP', '-D_USE_MATH_DEFINES', '-DNDEBUG', '-DPACKAGE_STRING="uam 1.1.0"', '-ffunction-sections'] + ['-I' + i for i in include]
    if os.name != 'nt':
        flags += ['-D_GNU_SOURCE', '-DHAVE_POSIX_MEMALIGN']
    bad = 0
    with tempfile.TemporaryDirectory() as tmp:
        def run(*c):
            r = subprocess.run(c, capture_output=True, text=True, env=env)
            if r.returncode:
                sys.exit('uam_builtins_test: %s\n%s' % (' '.join(c[-3:]), (r.stderr or r.stdout)[-3000:]))
            return r
        run(clang, '-std=c++17', *flags, '-c', os.path.join(ROOT, 'tools', 'tests', 'uam_builtins_test.cpp'), '-o', tmp + '/test.o')
        run(clang, '-std=c++11', *flags, '-c', GLSL + '/ast_function.cpp', '-o', tmp + '/ast.o')
        n = names()
        for what, define, order in (('named in order', [], n), ('named in the reverse order', [], n[::-1]), ('all at once', ['-DUAM_ALL_BUILTINS_AT_ONCE'], n)):
            exe = tmp + '/t%d.exe' % len(define)
            if not os.path.exists(exe):
                run(clang, '-std=c++11', *flags, *define, '-c', GLSL + '/builtin_functions.cpp', '-o', tmp + '/b.o')
                run(clang, tmp + '/test.o', tmp + '/b.o', tmp + '/ast.o', lib, '-lpthread', '-static', '-o', exe)
            with open(tmp + '/names.txt', 'w') as f:
                f.write('\n'.join(order) + '\n')
            r = run(exe, tmp + '/names.txt')
            # (a temporary's number in the text counts over the whole print: by function here)
            blocks = {}
            for block in re.split(r'^== ', r.stdout.replace('\r', ''), flags=re.M)[1:]:
                seen = {}
                name, _, body = block.partition('\n')
                blocks[name] = re.sub(r'(\w+)@(\d+)', lambda m: '%s@%d' % (m[1], seen.setdefault(m[0], len(seen))), body)
            text = ''.join('== %s\n%s' % (x, blocks[x]) for x in sorted(blocks))
            digest = hashlib.sha256(text.encode()).hexdigest()
            if out and what == 'named in order':
                open(out, 'w', newline='\n').write(text)
                print(digest)
            ok = digest == GOLDEN
            bad += not ok
            print('uam_builtins_test: %s: %s: %s' % (what, r.stderr.strip(), "as Mesa's lists" if ok else 'DIFFERENT from what Mesa\'s lists gave'))
    return 1 if bad else 0


if __name__ == '__main__':
    sys.exit(main())
