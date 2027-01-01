#!/usr/bin/env python3
"""Port 1137: tools/shader_cache_merge.py: made-up shaders written as XenosRecomp's main.cpp writes them, whole and in two
halves; the merged halves give every shader the bytes, vertex inputs and literals the whole cache gives it, sorted by hash.
  python tools/tests/shader_cache_merge_test.py
"""
import os
import random
import re
import sys
import tempfile

TOOLS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, TOOLS)
import shader_cache_merge as m  # noqa: E402

failures = 0


def check(cond, what):
    global failures
    if not cond:
        failures += 1
        print('FAIL:', what)


compress, decompress = m.codec()


def write(path, shaders, layout=7):
    """main.cpp's writer: shaders {hash: (dxil, spirv, inputs, literals)}"""
    out = ['#include "shader_cache.h"', 'ShaderCacheEntry g_shaderCacheEntries[] = {']
    dxil, spirv, inputs, literals = b'', b'', [], []
    for h in sorted(shaders):
        dx, sp, vi, li = shaders[h]
        out.append('\t{ 0x%X, %d, %d, %d, %d, 0, 0x0, 0x3, { 0x1, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0 }, { 0xFFFFFFFF, 0x0, 0x0, 0x0, '
                   '0x0, 0x0, 0x0, 0x0 }, %d, %d, %d, %d, 0x1 },' % (h, len(dxil), len(dx), len(spirv), len(sp), len(inputs), len(vi),
                                                                     len(literals), len(li)))
        dxil, spirv = dxil + dx, spirv + sp
        inputs += ['\t{ %d, %d, %d, %d, %d, %d, %d },' % v for v in vi]
        literals += ['\t{ %d, { 0x%X, 0x%X, 0x%X, 0x%X } },' % l for l in li]
    out += ['};', 'ShaderVertexInput g_shaderVertexInputs[] = {', *inputs, '\t{ 0, 0, 0, 0, 0, 0, 0 },', '};',
            'ShaderLiteral g_shaderLiterals[] = {', *literals, '\t{ 0, { 0, 0, 0, 0 } },', '};']
    for kind, name, blob in (('dxil', 'Dxil', dxil), ('spirv', 'Spirv', spirv)):
        packed = compress(blob)
        open(f'{path}.{kind}.zst', 'wb').write(packed)
        out += [f'const uint8_t g_compressed{name}Cache[] = {{', f'#embed "C:/elsewhere/shader_cache.cpp.{kind}.zst"', '};',
                f'const size_t g_{kind}CacheCompressedSize = {len(packed)};', f'const size_t g_{kind}CacheDecompressedSize = {len(blob)};']
    out += [f'const size_t g_shaderCacheEntryCount = {len(shaders)};', f'extern const uint32_t g_shaderCacheLayout = {layout};', '']
    open(path, 'w', encoding='utf-8', newline='\n').write('\n'.join(out))


def resolve(path):
    """{hash: (dxil, spirv, inputs, literals)} as the renderer finds them"""
    text, arrays, blobs, _ = m.read(path, decompress)
    out, order = {}, []
    for l in arrays['g_shaderCacheEntries']:
        h, dx, dn, so, sn, _, v0, vn, l0, ln, _ = m.ENTRY.match(l).groups()
        dx, dn, so, sn, v0, vn, l0, ln = map(int, (dx, dn, so, sn, v0, vn, l0, ln))
        order.append(int(h, 16))
        out[order[-1]] = (bytes(blobs['dxil'][dx:dx + dn]), bytes(blobs['spirv'][so:so + sn]),
                          arrays['g_shaderVertexInputs'][v0:v0 + vn], arrays['g_shaderLiterals'][l0:l0 + ln])
    check(order == sorted(order), f'{os.path.basename(path)}: sorted by hash (the renderer searches it)')
    check(int(re.search(r'g_shaderCacheEntryCount = (\d+)', text)[1]) == len(order), 'the count')
    return out, text


rng = random.Random(1137)
shaders = {}
while len(shaders) < 60:
    shaders[rng.getrandbits(64)] = (rng.randbytes(rng.randrange(1, 90)), rng.randbytes(rng.randrange(4, 80)),
                                    [tuple(rng.randrange(99) for _ in range(7)) for _ in range(rng.randrange(0, 5))],
                                    [tuple(rng.randrange(1 << 31) for _ in range(5)) for _ in range(rng.randrange(0, 3))])
with tempfile.TemporaryDirectory(prefix='shader_cache_merge_') as tmp:
    path = lambda name: os.path.join(tmp, name)  # noqa: E731
    keys = list(shaders)
    both = keys[:5]  # in the two halves
    write(path('whole.cpp'), shaders)
    write(path('big.cpp'), {k: shaders[k] for k in keys[:45]})
    write(path('small.cpp'), {k: shaders[k] for k in keys[45:] + both})
    added, total = m.merge(path('big.cpp'), path('small.cpp'), path('out.cpp'))
    check((added, total) == (15, 60), f'15 added, 60 in all: {added}, {total}')
    whole, _ = resolve(path('whole.cpp'))
    merged, text = resolve(path('out.cpp'))
    check(merged == whole, 'every shader as in the whole cache')
    check('C:/elsewhere' not in text and text.count(path('out.cpp').replace(os.sep, '/')) == 2, "the blobs taken from OUT's folder")
    added, total = m.merge(path('out.cpp'), path('small.cpp'), path('again.cpp'))
    check((added, total) == (0, 60) and not os.path.exists(path('again.cpp')), 'nothing to add: nothing written')
    write(path('other.cpp'), {1: shaders[keys[0]]}, layout=6)
    try:
        m.merge(path('big.cpp'), path('other.cpp'), path('no.cpp'))
        check(False, 'another layout is refused')
    except SystemExit:
        pass

print('shader_cache_merge_test:', 'FAIL' if failures else 'ok', f'({failures} failures)' if failures else '')
sys.exit(1 if failures else 0)
