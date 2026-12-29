"""Port 836 (pes13-nx): tools/renut_shader_dump.py --scan: containers a game archive packs at any byte are found
(unaligned), the executable image's scan stays aligned, a missing or oversized file is skipped.

    python tools/tests/shader_dump_scan_test.py
"""
import os
import struct
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
TOOL = os.path.join(ROOT, 'tools', 'renut_shader_dump.py')


def container():
    # A version 0x0E container (XDK 2.0.2099 / 2135): magic, virtual size 0x20, physical size 8, three offsets.
    head = bytes([0x10, 0x2A, 0x0E, 0x00]) + struct.pack('>II', 0x20, 8) + struct.pack('>III', 0x18, 0x18, 0x1C)
    return head + bytes(0x20 - len(head)) + b'PHYSICAL'


def names(folder):
    return sorted(n for n in os.listdir(folder) if n.endswith('.bin'))


STUB = None


def run(*args):
    # The tool imports xxhash; a stand-in with the same name hashes the containers when the package is not installed
    # (the names only need to differ per content here).
    env = dict(os.environ)
    try:
        import xxhash  # noqa: F401
    except ImportError:
        env['PYTHONPATH'] = STUB
    return subprocess.run([sys.executable, TOOL, *args], capture_output=True, text=True, env=env)


def main():
    global STUB
    bad = []
    with tempfile.TemporaryDirectory() as d:
        STUB = os.path.join(d, 'stub')
        os.makedirs(STUB)
        open(os.path.join(STUB, 'xxhash.py'), 'w').write(
            'import hashlib\n\ndef xxh3_64_hexdigest(b):\n    return hashlib.blake2b(b, digest_size=8).hexdigest()\n')
        image = os.path.join(d, 'image.bin')
        open(image, 'wb').write(bytes(64))
        archive = os.path.join(d, 'dt04.img')
        open(archive, 'wb').write(bytes(3) + container() + bytes(5))  # at byte 3: unaligned
        out = os.path.join(d, 'out')
        r = run('--image', image, '--out', out)
        if r.returncode or names(out):
            bad.append('no --scan found something: %r %s' % (names(out), r.stderr[-200:]))
        r = run('--image', image, '--out', out, '--scan', archive, os.path.join(d, 'missing.img'))
        if r.returncode or len(names(out)) != 1 or not names(out)[0].startswith('ps_'):
            bad.append('the unaligned container was not found: %r %s' % (names(out), r.stderr[-200:]))
        if 'missing.img is not a file' not in r.stdout:
            bad.append('a missing file is not reported')
        out2 = os.path.join(d, 'out2')
        r = run('--image', image, '--out', out2, '--scan', archive, '--scan-max-mb', '0')
        if r.returncode or names(out2) or 'larger than 0 MB' not in r.stdout:
            bad.append('an oversized file was read: %r' % r.stdout)
        # The image's own scan is aligned: the same bytes at an odd offset are not taken from the image.
        odd = os.path.join(d, 'odd.bin')
        open(odd, 'wb').write(bytes(3) + container())
        out3 = os.path.join(d, 'out3')
        r = run('--image', odd, '--out', out3)
        if r.returncode or names(out3):
            bad.append('the image scan became unaligned')
    for b in bad:
        print('FAIL:', b)
    print('shader_dump_scan_test:', 'FAILED' if bad else 'ok')
    return 1 if bad else 0


if __name__ == '__main__':
    sys.exit(main())
