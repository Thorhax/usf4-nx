"""ssasr-nx (2026-12-02; the user: "Add dictionary-compressed shader caches"): the zstd dictionary a version 2 DKSH cache
is compressed against (banjo_renut_deko3d.cpp kZstdMagic; tools/deko3d_variant_cache.py --dksh-dict; the installer's
release/deko3d_shaders.dict), trained on a cache's own variants (uam's DKSH: the same compiler for every variant, so a
dictionary trained on one game's cache fits the variants the page compiles). Measured on 1.0.1's 78,015 variants with
a 128 KB dictionary trained on 4,000: 6.3x at zstd 19, 4.6x at zstd 3 (3.6x / 3.1x without the dictionary).

    python tools/deko3d_dksh_dict.py <a DKSH cache> <out.dict> [--samples 4000] [--size 131072] [--seed 1]"""
import argparse
import os
import random
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import deko3d_variant_cache as dvc  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('cache')
    ap.add_argument('out')
    ap.add_argument('--samples', type=int, default=4000)
    ap.add_argument('--size', type=int, default=131072)
    ap.add_argument('--seed', type=int, default=1)
    a = ap.parse_args()
    from compression import zstd
    entries = dvc.read_cache(a.cache)
    if not entries:
        sys.exit(f'deko3d_dksh_dict: {a.cache}: no variants')
    values = [entries[k] for k in sorted(entries)]
    random.seed(a.seed)
    sample = random.sample(values, min(a.samples, len(values)))
    d = zstd.train_dict(sample, a.size)
    open(a.out, 'wb').write(d.dict_content)
    test = random.sample(values, min(2000, len(values)))
    raw = sum(map(len, test))
    packed = sum(len(zstd.compress(v, level=19, zstd_dict=d)) for v in test)
    print(f'deko3d_dksh_dict: {len(d.dict_content)} bytes from {len(sample)} of {len(values)} variants -> {a.out}; '
          f'2,000 variants at zstd 19: {raw / packed:.2f}x')


if __name__ == '__main__':
    main()
