#!/usr/bin/env python3
"""Port 1253: tools/deko3d_variant_cache.py gives a recorded pipeline that was drawn inside an occlusion query (its key's
sasrt_words[34] bit 4, render/early_z_rule.h) no constant 909, as render/pipeline.cpp does; the others as before. A list of three
records made here, no game data. The sources' places are looked at too.
Run: python tools/tests/early_z_query_test.py"""
import importlib.util
import os
import struct
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, '..', '..')
spec = importlib.util.spec_from_file_location('vc', os.path.join(ROOT, 'tools', 'deko3d_variant_cache.py'))
vc = importlib.util.module_from_spec(spec)
spec.loader.exec_module(vc)
fails = 0


def check(cond, what):
    global fails
    if not cond:
        fails += 1
        print('FAIL:', what)


KEY = vc.LIST_KEY_SIZES[9]
VS, PS = 0x1111111111111111, 0x2222222222222222


def record(ps, depth_control, word34):
    key = bytearray(KEY)
    struct.pack_into('<QQ', key, 0, VS, ps)
    struct.pack_into('<I', key, vc.OFF_DEPTH_CONTROL, depth_control)
    struct.pack_into('<I', key, vc.OFF_SASRT_WORDS + 34 * 4, word34)
    return struct.pack('<I', KEY) + bytes(key)


def specs(*records):
    with tempfile.TemporaryDirectory() as d:
        path = os.path.join(d, 'list.bin')
        with open(path, 'wb') as f:
            f.write(b'RNPL' + struct.pack('<III', 9, KEY, 16) + b''.join(records))
        return [s for _, s in vc.read_list(path, True, primary_only=True)]


PS_TEXT = '#define SPIRV_CROSS_CONSTANT_ID_909 0\n'
early = [vc.stage_spec('ps', s, None, PS_TEXT).get(909) for s in specs(
    record(PS, 0x2, 0), record(PS, 0x2, 0x10), record(PS, 0x6, 0), record(PS, 0x2, 0x05))]
check(early == [1, None, None, 1], f'909 of a read-only draw, the same in a query, one that writes depth, other bits: {early}')


def read(rel):
    return open(os.path.join(ROOT, rel), 'rb').read().decode('utf-8').replace('\r\n', '\n')


d = read('app/src/renut_engine/gpu/render/draw.cpp')
p = read('app/src/renut_engine/gpu/render/pipeline.cpp')
check(d.count('kFastMiscLateDepthTest') == 2, 'the fast path asks with the bit, and the state kept from the full path has it')
check(d.count('kLateDepthTestBit') >= 4, 'both paths put the bit in the key')
check('EarlyDepthTestAllowed((dc & 4u) != 0, early_listed, key.sasrt_words[kDepthTestWord])' in p, 'the pipeline asks the rule')
check('if (key.sasrt_words[kDepthTestWord] & kLateDepthTestBit)' in p, 'its pipeline is built aside')
print('early_z_query_test: ok' if not fails else f'early_z_query_test: {fails} failed')
sys.exit(fails != 0)
