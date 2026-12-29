"""Port 412: tools/post_codegen.py game_xex() takes the manifest's executable, and app/assets/default.xex when the
manifest is missing, has no file_path, or names no file.

    python tools/tests/post_codegen_game_xex_test.py
"""
import importlib.util
import os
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


def check(name, got, want):
    global failures
    ok = os.path.normcase(os.path.normpath(got)) == os.path.normcase(os.path.normpath(want))
    print(('ok  ' if ok else 'FAIL'), name, got)
    failures += not ok


with tempfile.TemporaryDirectory() as root:
    app = os.path.join(root, 'app')
    os.makedirs(os.path.join(app, 'assets'))
    game = os.path.join(root, 'game')
    os.makedirs(game)
    open(os.path.join(game, 'Default.xex'), 'wb').close()
    pc.APP = app
    fallback = os.path.join(app, 'assets', 'default.xex')
    check('no manifest: the fallback', pc.game_xex(), fallback)
    manifest = os.path.join(app, 'renut_manifest.toml')
    open(manifest, 'w').write('[module]\nname = "x"\n')
    check('no file_path: the fallback', pc.game_xex(), fallback)
    open(manifest, 'w').write('[module]\nfile_path = "../game/Default.xex"\n')
    check('a game folder outside the repository', pc.game_xex(), os.path.join(game, 'Default.xex'))
    open(manifest, 'w').write('[module]\nfile_path = "../game/Missing.xex"\n')
    check('a file_path naming no file: the fallback', pc.game_xex(), fallback)

print('ALL OK' if not failures else f'{failures} FAILED')
sys.exit(1 if failures else 0)
