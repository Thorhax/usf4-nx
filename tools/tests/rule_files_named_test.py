"""Port 1267 (after MPayne3-nx, 2026-12-26; tools/leaf_dead_stores.py, address_taken): a file of rules about loads and stores
(RULE_FILES) does not make the functions it names "taken"; a source that names one does, and RENUT_RULE_FILES_NAMED=1 counts
the rule files again. A small tree made by hand.

    python tools/tests/rule_files_named_test.py
"""
import os
import struct
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, 'tools'))
import leaf_dead_stores as lds  # noqa: E402

RULED, HOOKED, FREE, BUILT = 0x82201000, 0x82202000, 0x82203000, 0x82204000


def write(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'wb') as f:
        f.write(data)


def taken(root):
    gen, image = os.path.join(root, 'gen'), os.path.join(root, 'image.bin')
    bodies = {a: ('x.cpp', []) for a in (RULED, HOOKED, FREE, BUILT)}
    return {a for a, why in lds.address_taken(gen, image, set(bodies), bodies).items() if why}


def main():
    failed = []
    old = lds.ROOT, os.environ.pop('RENUT_RULE_FILES_NAMED', None)
    with tempfile.TemporaryDirectory() as root:
        write(os.path.join(root, 'gen', 'x_pch.h'), b'#define REX_IMAGE_BASE 0x82000000\n#define REX_CODE_BASE 0x82200000\n'
                                                    b'#define REX_CODE_SIZE 0x10000\n')
        image = bytearray(0x200)  # a header without sections
        struct.pack_into('<I', image, 0x3C, 0x80)
        write(os.path.join(root, 'image.bin'), bytes(image))
        for name in lds.RULE_FILES:
            write(os.path.join(root, 'app', 'src', 'cpu', 'hot', name), b'1 82201000    # sub_82201000\n')
        write(os.path.join(root, 'app', 'src', 'hook.cpp'), b'REX_HOOK_RAW(sub_82202000) {}\n')
        write(os.path.join(root, 'app', 'CMakeLists.txt'), b'# -O2 made n_82204000::Registers dearer\n')  # (batch 9, idea 602)
        write(os.path.join(root, 'app', 'some_list.txt'), b'82203000\n')
        lds.ROOT = root
        try:
            t = taken(root)
            if RULED in t:
                failed.append('a rule file makes a function taken')
            if HOOKED not in t:
                failed.append('a hook does not')
            if BUILT in t:
                failed.append('the build file makes a function taken')
            if FREE not in t:
                failed.append('another list in app/ does not')
            os.environ['RENUT_CMAKE_NAMED'] = '1'
            if BUILT not in taken(root):
                failed.append('RENUT_CMAKE_NAMED=1 does not count the build file')
            os.environ.pop('RENUT_CMAKE_NAMED')
            os.remove(os.path.join(root, 'app', 'some_list.txt'))
            if FREE in taken(root):
                failed.append('a function nobody names is taken')
            os.environ['RENUT_RULE_FILES_NAMED'] = '1'
            if RULED not in taken(root):
                failed.append('RENUT_RULE_FILES_NAMED=1 does not count the rule files')
        finally:
            lds.ROOT = old[0]
            os.environ.pop('RENUT_RULE_FILES_NAMED', None)
            if old[1] is not None:
                os.environ['RENUT_RULE_FILES_NAMED'] = old[1]
    for f in failed:
        print('FAIL:', f)
    print('rule_files_named_test:', 'FAILED' if failed else 'OK')
    return 1 if failed else 0


if __name__ == '__main__':
    sys.exit(main())
