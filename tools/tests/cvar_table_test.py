#!/usr/bin/env python3
"""Port 1490: a cvar's constant record (rex/cvar.h, REX_CVAR_TABLE, the Switch) gives the same registry entry, setter, getter,
default, limits and value as the other form of the macros: cvar_table_test.cpp is built with both and the outputs compared.
Then, when the Switch's compiler is there: no code runs at the start for a definition, and the records lie without gaps.
Run: python tools/tests/cvar_table_test.py   (clang++ in the PATH)
"""
import os, re, shutil, subprocess, sys, tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
src = os.path.join(ROOT, 'tools/tests/cvar_table_test.cpp')
fails = 0
INC = ['-I', os.path.join(ROOT, 'sdk/include'), '-I', os.path.join(ROOT, 'sdk/thirdparty/utfcpp/source'), '-I', os.path.join(ROOT, 'sdk/thirdparty/fmt/include')]

with tempfile.TemporaryDirectory() as tmp:
    out = []
    for form in (0, 1):
        exe = os.path.join(tmp, 'form%d.exe' % form)
        r = subprocess.run(['clang++', '-std=c++23', '-O2', '-static', '-DFMT_HEADER_ONLY', '-DREX_CVAR_TABLE=%d' % form, *INC, src, '-o', exe], capture_output=True, text=True)
        if r.returncode:
            sys.exit('form %d does not build:\n%s' % (form, r.stderr[:4000]))
        out.append(subprocess.run([exe], capture_output=True, encoding='latin-1').stdout)  # (port 1922: packed words are no text)
    if out[0] != out[1] or out[0].count('\n') < 300:
        fails += 1
        a, b = out[0].splitlines(), out[1].splitlines()
        print('FAIL: the two forms differ (%d and %d lines)' % (len(a), len(b)))
        for x, y in zip(a, b):
            if x != y:
                print('  code:   %s\n  record: %s' % (x, y))
                break
    if re.search('ORDER|HEAD|NEXT|PAST|NO CALLBACK', ''.join(out)):
        fails += 1
        print('FAIL: a record is not what it says')
    gcc = shutil.which('aarch64-none-elf-g++') or 'C:/devkitPro/devkitA64/bin/aarch64-none-elf-g++.exe'
    if os.path.exists(gcc):
        few = os.path.join(tmp, 'few.cpp')
        open(few, 'w').write('#include <rex/cvar.h>\n'
                             'REXCVAR_DEFINE_BOOL(a, true, "A", "a").lifecycle(rex::cvar::Lifecycle::kInitOnly);\n'
                             'REXCVAR_DEFINE_INT32(b, 5, "A", "b").range(1, 9);\n'
                             'REXCVAR_DEFINE_STRING(c, "x", "A", "c").allowed({"x", "y"});\n'
                             'REXCVAR_DEFINE_BOOL(e, false, "A", "e");\n'
                             'REXCVAR_DEFINE_BOOL(f, true, "A", "f");\n'
                             'REXCVAR_DEFINE_BOOL(g, false, "A", "g");\n'
                             'REXCVAR_DECLARE(bool, d);\n'
                             'int Use() { return REXCVAR_GET(d) + REXCVAR_GET(b); }\n')
        o = os.path.join(tmp, 'few.o')
        r = subprocess.run([gcc, '-std=c++23', '-O3', '-fPIE', '-ffunction-sections', '-fdata-sections', '-D__SWITCH__', *INC, '-c', few, '-o', o], capture_output=True, text=True)
        if r.returncode:
            sys.exit('the Switch compiler: ' + r.stderr[:4000])
        dump = subprocess.run([os.path.join(os.path.dirname(gcc), 'aarch64-none-elf-objdump'), '-h', '-d', '-r', '-C', o], capture_output=True, text=True).stdout
        size = re.search(r' rex_cvars +([0-9a-f]+) .*2\*\*(\d+)', dump)
        if not size or int(size[1], 16) != 56 * 6 + 8 * (3 + 3) or size[2] != '3':
            fails += 1
            print('FAIL: the records of a file do not lie one behind the other:', size and size.groups())
        cells = re.search(r' rex_cells +([0-9a-f]+) .*2\*\*(\d+)', dump)  # port 1698: four switches and a number
        if not cells or int(cells[1], 16) > 11 or cells[2] != '2':
            fails += 1
            print('FAIL: the numbers and switches do not lie close together:', cells and cells.groups())
        # Port 1922: a description's letters are nowhere in the object, its bytes lie without gaps
        said = os.path.join(tmp, 'said.cpp')
        open(said, 'w').write('#include <rex/cvar.h>\nREXCVAR_DEFINE_BOOL(a, true, "A", "Every draw of the renderer, as before; off by default");\n')
        r = subprocess.run([gcc, '-std=c++23', '-O2', '-fPIE', '-fdata-sections', '-D__SWITCH__', *INC, '-c', said, '-o', said + '.o'], capture_output=True, text=True)
        if r.returncode:
            sys.exit('the Switch compiler: ' + r.stderr[:4000])
        dump2 = subprocess.run([os.path.join(os.path.dirname(gcc), 'aarch64-none-elf-objdump'), '-h', said + '.o'], capture_output=True, text=True).stdout
        text = re.search(r' \.rodata\._ZL\w*_text +([0-9a-f]+) .*2\*\*(\d+)', dump2)
        if b'renderer' in open(said + '.o', 'rb').read() or not text or int(text[1], 16) > 36 or text[2] != '0' or '_long' in dump2:
            fails += 1
            print('FAIL: a description does not stand packed:', text and text.groups(), dump2[-1500:])
        if '.init_array' in dump or '.fini_array' in dump:
            fails += 1
            print('FAIL: a definition runs code at the start')
        use = dump[dump.index('<Use()>:'):]
        if 'bl\t' in use or 'GOT' in use:
            fails += 1
            print('FAIL: a read is not a plain load:\n' + use[:800])
print('cvar_table_test:', 'FAILED %d' % fails if fails else 'ok')
sys.exit(fails != 0)
