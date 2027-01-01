#!/usr/bin/env python3
"""Port 1169: tools/deko3d_variant_cache.py writes and reads a version 2 DKSH cache whose dictionary is trained, and one whose
dictionary is raw bytes (a web page's, made from the player's shaders).   python tools/tests/dksh_raw_dictionary_test.py
Needs Python 3.14 (compression.zstd)."""
import os
import random
import sys
import tempfile

try:
    from compression import zstd
except ImportError:
    print('dksh_raw_dictionary_test: skipped (no compression.zstd in this Python)')
    sys.exit(0)

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), 'tools'))
import deko3d_variant_cache as c  # noqa: E402

rng = random.Random(3)
words = [rng.randbytes(8) for _ in range(300)]
entries = {rng.getrandbits(64): b'DKSH' + b''.join(rng.choices(words, k=rng.randrange(20, 400))) for _ in range(400)}
samples = list(entries.values())
raw = b''.join(samples)[:32768]
trained = zstd.train_dict(samples, 16384).dict_content
bad = []
with tempfile.TemporaryDirectory() as d:
    for name, dictionary in (('raw', raw), ('trained', trained), ('none', None)):
        path = os.path.join(d, name + '.bin')
        c.write_cache(path, entries, dictionary, level=3)
        if c.read_cache(path) != entries:
            bad.append(name + ': the entries read back differ')
        size = os.path.getsize(path)
        if dictionary and size > sum(map(len, samples)) * 0.7:
            bad.append('%s: not compressed (%d bytes)' % (name, size))
print('dksh_raw_dictionary_test:', 'FAIL: ' + '; '.join(bad) if bad else 'PASS')
sys.exit(1 if bad else 0)
