"""Port 692 (Street12-NX v0.91.0): tools/post_codegen.py module_passes() names, for each [[modules]] entry of the manifest,
its folder with the image dump the generator wrote (out/renut_image.<XEX stem>.bin) and its XEX; a module without either
file, a block without out_directory_path / file_path, or no manifest is left out (store cards only, as before). Also
the --base options of tools/built_ptr_scan.py and tools/xdk_sigmatch.py (a game's other module is not loaded at 82000000).

    python tools/tests/post_codegen_module_passes_test.py
"""
import importlib.util
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location('post_codegen', os.path.join(HERE, '..', 'post_codegen.py'))
pc = importlib.util.module_from_spec(spec)
argv = sys.argv
sys.argv = ['post_codegen.py']
spec.loader.exec_module(pc)
sys.argv = argv

failures = 0


def check(name, ok, detail=''):
    global failures
    print(('ok  ' if ok else 'FAIL'), name, detail)
    failures += not ok


def norm(p):
    return os.path.normcase(os.path.normpath(os.path.abspath(p)))


with tempfile.TemporaryDirectory() as root:
    app = os.path.join(root, 'app')
    out = os.path.join(root, 'out')
    game = os.path.join(root, 'game')
    for d in (app, out, game):
        os.makedirs(d)
    open(os.path.join(game, 'dll_a.xex.dll'), 'wb').close()
    open(os.path.join(game, 'dll_b.xex.dll'), 'wb').close()
    open(os.path.join(out, 'renut_image.dll_a.xex.bin'), 'wb').close()  # dll_b has no dump
    pc.APP = app
    pc.IMAGE = os.path.join(out, 'renut_image.bin')
    check('no manifest: nothing', pc.module_passes() == {})
    manifest = os.path.join(app, 'renut_manifest.toml')
    open(manifest, 'w').write(
        '[module]\nfile_path = "../game/default.xex"\n'
        '[[modules]]\nout_directory_path = "generated/a"\nfile_path = "../game/dll_a.xex.dll"\n'
        '[[modules]]\nout_directory_path = "generated/b"\nfile_path = "../game/dll_b.xex.dll"\n'
        '[[modules]]\nout_directory_path = "generated/c"\n'
        '[[modules]]\nfile_path = "../game/dll_a.xex.dll"\n')
    got = pc.module_passes()
    folder_a = norm(os.path.join(app, 'generated', 'a'))
    check('one module with a dump and a XEX', list(got) == [os.path.normcase(folder_a)], str(list(got)))
    if got:
        image, xex = next(iter(got.values()))
        check('its dump', norm(image) == norm(os.path.join(out, 'renut_image.dll_a.xex.bin')))
        check('its XEX', norm(xex) == norm(os.path.join(game, 'dll_a.xex.dll')))
    check('the main [module] is not a [[modules]] entry', all('default' not in k for k in got))

tools = os.path.join(HERE, '..')
for name in ('built_ptr_scan.py', 'xdk_sigmatch.py'):
    r = subprocess.run([sys.executable, '-I', os.path.join(tools, name), '--help'], capture_output=True, text=True)
    check(name + ' has --base', r.returncode == 0 and '--base' in r.stdout, r.stderr.strip()[:80])

print('ALL OK' if not failures else f'{failures} FAILED')
sys.exit(1 if failures else 0)
