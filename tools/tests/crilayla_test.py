#!/usr/bin/env python3
"""Port 1321 (PES18-NX, 2026-12-27): tools/crilayla.py against a packer of its own, and renut_shader_dump.py --scan with a shader
container inside a compressed entry.  python tools/tests/crilayla_test.py"""
import os
import random
import struct
import sys
import tempfile
import types

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import crilayla

try:
    import xxhash  # noqa: F401
except ImportError:  # the tool needs its names only
    import hashlib
    sys.modules['xxhash'] = types.SimpleNamespace(xxh3_64_hexdigest=lambda b: hashlib.sha1(b).hexdigest()[:16])
import renut_shader_dump


def pack(data):
    """A CRILAYLA entry of 'data' (0x100 bytes or more): the longest copy of a few recent places."""
    out, top, seen = [], len(data), {}

    def put(v, n):
        out.extend(v >> i & 1 for i in range(n - 1, -1, -1))

    def note(end):  # data[end - 3:end] can be copied from now on
        if end <= len(data):
            seen.setdefault(data[end - 3:end], []).append(end)

    while top > crilayla.PREFIX:
        best = (0, 0)
        for end in seen.get(data[top - 3:top], [])[-8:]:
            distance, n = end - top, 0
            while top - n > crilayla.PREFIX and data[top - 1 - n] == data[top - 1 - n + distance]:
                n += 1
            if 3 <= distance < 3 + (1 << 13):
                best = max(best, (n, distance))
        n, distance = best
        if n < 3:
            n = 1
            put(0, 1), put(data[top - 1], 8)
        else:
            put(1, 1), put(distance - 3, 13)
            left = n - 3
            for width in (2, 3, 5):
                step = min(left, (1 << width) - 1)
                put(step, width)
                left -= step
                if step != (1 << width) - 1:
                    break
            else:
                while True:
                    step = min(left, 255)
                    put(step, 8)
                    left -= step
                    if step != 255:
                        break
        for _ in range(n):
            note(top)
            top -= 1
    out += [0] * (-len(out) % 8)
    stream = bytes(int(''.join(map(str, out[i:i + 8])), 2) for i in range(0, len(out), 8))[::-1] or b'\0'
    return crilayla.MAGIC + struct.pack('<II', len(data) - crilayla.PREFIX, len(stream)) + stream + data[:crilayla.PREFIX]


def container(vertex, rng):
    """What find_shader_headers takes for a shader container of XDK 2.0.11xxx."""
    phys = bytes(rng.randrange(256) for _ in range(96))
    virt = bytearray(0x60)
    struct.pack_into('>III', virt, 0, 0x102A1100 | vertex, len(virt), len(phys))
    struct.pack_into('>III', virt, 0x10, 0x30, 0x30, 0x40)
    struct.pack_into('>II', virt, 0x40, 0, len(phys))
    return bytes(virt) + phys


def main():
    rng = random.Random(1)
    samples = [bytes(0x100), bytes(0x101), bytes(5000), b'abc' * 3000,
               bytes(rng.randrange(256) for _ in range(3000)), bytes(rng.choice(b'ab') for _ in range(4000))]
    samples += [bytes(rng.randrange(1 + rng.randrange(256)) for _ in range(rng.randrange(0x100, 2000))) for _ in range(40)]
    for data in samples:
        entry = pack(data)
        assert crilayla.packed_size(entry, 0) == len(entry)
        assert crilayla.unpack(entry) == data
    assert len(pack(bytes(5000))) < 0x100 + 60  # (the long copies are used)
    entry = pack(samples[4])
    for damaged in (entry[:8] + struct.pack('<I', 9000) + entry[12:], b'\xff' * len(entry)):
        try:
            crilayla.unpack(damaged)
            raise SystemExit('FAILED: a damaged entry is unpacked')
        except ValueError:
            pass
    assert crilayla.packed_size(entry[:-1], 0) == 0
    # An archive: a container as it is, two packed ones, a damaged entry, the magic in other data.
    shaders = [container(1, rng), container(0, rng), container(0, rng)]
    archive = b'x' * 33 + shaders[0] + b'CRILAYLA' + b'\xff' * 40
    archive += pack(bytes(0x105) + shaders[1] + b'tail') + b'pad' + entry[:8] + struct.pack('<I', 9000) + entry[12:]
    archive += pack(rng.randbytes(700) + shaders[2])
    with tempfile.TemporaryDirectory() as t:
        files = {n: os.path.join(t, n) for n in ('image.bin', 'dt.cpk')}
        open(files['image.bin'], 'wb').write(b'')
        open(files['dt.cpk'], 'wb').write(archive)
        for more, want in ([], shaders), (['--no-crilayla'], shaders[:1]):
            out = os.path.join(t, 'out%d' % len(more))
            sys.argv = ['renut_shader_dump.py', '--image', files['image.bin'], '--scan', files['dt.cpk'], '--out', out] + more
            renut_shader_dump.main()
            assert sorted(open(os.path.join(out, n), 'rb').read() for n in os.listdir(out)) == sorted(want)
    print('crilayla_test: ok')


if __name__ == '__main__':
    main()
