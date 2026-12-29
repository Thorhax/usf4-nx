#!/usr/bin/env python3
"""Port 1730 (renut_unseen_passes: a blurred texture drawn in part and read in a later command list has its blurs drawn then): what
render/draw.cpp must keep to (checked in its text, each check on a broken copy too), and unseen_chain_test.cpp, whose lists read such
textures later some two thousand times and which must fail for every way of breaking render/unseen_chain.h listed here.

    python tools/tests/unseen_kept_test.py [--clang CLANG++] [--mutants [--from N] [--to N]]

Without --mutants the rule is tested as it is, and the callers with their broken copies; with it each broken rule too (a compile each).
"""
import argparse
import os
import re
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
GPU = ROOT + '/app/src/renut_engine/gpu'

MUTANTS = [  # what is broken, the text, what it becomes
    ('the kept picture is not shared', '    ++source->sharers;\n', ''),
    ('a clear between a blur and its resolve', 'own_ += writes == writes_;', '++own_;'),
    ('another list taken for the same', 'return list && list == list_ ? Read::kTakeBack : Read::kDraw;', 'return Read::kTakeBack;'),
    ('a second chain while one is kept', 'return soft && soft->unseen;', 'return false;'),
    ('a picture given back that others have', '    --source->sharers;\n    return nullptr;', '    --source->sharers;\n    return source;'),
    ('nobody told that parts are missing', '    soft->unseen = true;\n', ''),
]


def function(text, head):
    """The body of the function whose line starts with 'head'."""
    at = text.index('\n' + head)
    return text[at:text.index('\n}\n', at)]


COLD = '[[gnu::cold, gnu::noinline]] '


def callers(draw):
    """What is wrong with the file, or None."""
    keep = function(draw, COLD + 'void UnseenKeepBlurLocked(')
    refused = keep[:keep.index('k.valid = true;')]
    for want in ('!plain', 'vs.entry->textureFetchMask', 'g.per_instance', 'g.instance_count != 1', 'count > kKeptCount',
                 'key.sasrt_words[35] & 80u', 'key.depth_control & 2u', 'AlphaTestMayDrop(device, &ps)', 'call.indexed',
                 'gpu_streams.ref[stream].ref', '!src.stride', 'src.held', 'first > src.vertex_count - count',
                 'b.slot.stride != hs.host_stride', 'GuestReadablePrefix(guest', 'at + bytes > kKeptVertexBytes',
                 'k.stream_count == kKeptStreams'):
        if want not in refused:
            return 'a blur is kept without a look at ' + want
    if not keep.index('u.chain.Drawn(') < keep.index('k.valid = false;') < keep.index('return;', keep.index('k.valid = false;')):
        return 'a blur that is not kept stays valid'
    if 'b.view.buffer' in keep or 'ConvertVertices(hs, guest,' not in keep:
        return 'the vertices are taken from memory that is only written at the kick'
    draws = function(draw, 'bool UnseenDrawBlurLocked(')
    for want in ('framebuffer = nullptr;', 'pipeline = nullptr;', 'layout = false;', 'viewport_set = false, ++g_bound.viewport_serial;',
                 'pushed_ubos = false;', 'shared_words_set = false;'):
        if 'g_bound.' + want not in draws[draws.index('drawInstanced('):]:
            return 'the next draw is not told to bind again: ' + want
    kept = function(draw, COLD + 'bool UnseenDrawKeptLocked(')
    if not kept.index('SwapDepthImageLocked(whole, image);') < kept.index('UnseenDrawBlurLocked(one') < kept.rindex('SwapDepthImageLocked(whole, image);'):
        return 'the image is not given back'
    if not kept.index('TransitionSurfaceLocked(&u.first, plume::RenderTextureLayout::SHADER_READ)') < kept.index('UnseenDrawBlurLocked(*u.kept_blur[1]'):
        return 'the second blur does not wait for the first'
    able = function(draw, COLD + 'bool UnseenKeepableLocked(')
    for want in ('from == u.chain.pass(0).reads', 'from != &soft', 'u.chain.Own()', 'u.blur[i]->valid', 'UnseenViewLocked(*from,', 'u.kept.Live()'):
        if want not in able:
            return 'a chain is drawn in part without a look at ' + want
    before = function(draw, COLD + 'bool UnseenBeforeLocked(')
    if len(re.findall(r'UnseenKeepableLocked\(\*soft\)\) \{\n\s+u\.mix = ', before)) != 2 or before.count('u.mix = ') != 3:
        return 'a mix that takes a mask away though its blurs cannot be drawn later'
    after = function(draw, 'void UnseenAfterLocked() {')
    if not 0 < after.find('!u.soft->held_current') < after.find('UnseenReplayOn()') < after.find('UnseenInterval(u.lo, u.hi)'):
        return 'the interval is written before all was looked at'
    if 'keep();' not in after[after.find('UnseenInterval(u.lo, u.hi)'):]:
        return 'a chain drawn in part is not kept'
    read = function(draw, COLD + 'void UnseenBeforeReadLocked(')
    if not read.index('Read::kDraw && UnseenDrawKeptLocked(image)') < read.index('u.kept.Drop()'):
        return 'the picture is let go of before it is read'
    for asks in ('uint32_t DepthHandOverSlotLocked(', 'bool MaterialiseLocked('):
        at = [m.start() for m in re.finditer(r'\n[^\n]*' + re.escape(asks), draw)]
        if not any('UnseenBeforeReadLocked(' in draw[i:draw.index('\n}\n', i)] for i in at if draw[i:draw.index('\n}\n', i)].count('{')):
            return 'an image is read without asking in ' + asks
    if 'unseen = false;' not in function(draw, 'void LeaveSharedLocked('):
        return 'a texture written again is still waited for'
    if 'g_unseen.chain.Left(s, d, s->writes);' not in draw:
        return 'a resolve does not say what was written since the blur'
    whole = draw[draw.index('bool DrawStateLockedInner(const u8 *device_state, const DrawCall &call, const ReplayConstants *replay) {'):]
    if not whole.index('BindStreams(device,') < whole.index('UnseenKeepBlurLocked(') < whole.index('UnseenBindLocked('):
        return 'a blur is kept before its streams are bound, or behind its mask'
    if 'pushed && !export_count && fetch_none && !bound_entries && !call.tessellation' not in whole:
        return 'a blur with more than constants and vertices is kept'
    return None


BROKEN = [('(key.depth_control & 2u) || AlphaTestMayDrop(device, &ps) ||', '(key.depth_control & 2u) ||'),
          ('  g_bound.shared_words_set = false;\n  std::fill(std::begin(g_bound.constant_sets), std::end(g_bound.constant_sets), nullptr);\n  return zeros;',
           '  return zeros;'),
          ('from != &soft && u.chain.Own();', 'from != &soft;'),
          ('!soft->handed_from && UnseenKeepableLocked(*soft)) {', '!soft->handed_from) {'),
          ('if (u.mix && (!u.source || !u.soft->held || !u.soft->held_current))', 'if (u.mix && !u.source)'),
          ('  d.held->unseen = false;  // port 1730', '  // port 1730'),
          ('g_unseen.chain.Left(s, d, s->writes);', 'g_unseen.chain.Left(s, d, 0);'),
          ('gpu_streams.ref[stream].ref || k.stream_count', 'k.stream_count'),
          ('ConvertVertices(hs, guest, src.stride, count, src.endian, k.vertices + at);', 'std::memcpy(k.vertices + at, b.view.buffer.ref, bytes);')]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--clang', default='C:/devkitPro/msys2/clang64/bin/clang++.exe')
    ap.add_argument('--mutants', action='store_true')
    ap.add_argument('--from', type=int, default=0, dest='first')
    ap.add_argument('--to', type=int, default=len(MUTANTS), dest='last')
    a = ap.parse_args()
    draw = open(GPU + '/render/draw.cpp', encoding='utf-8').read()
    if (why := callers(draw)):
        print('unseen_kept_test: ' + why)
        return 1
    for old, new in BROKEN:
        if draw.count(old) != 1:
            print('unseen_kept_test: draw.cpp has %d times: %s' % (draw.count(old), old))
            return 1
        if callers(draw.replace(old, new)) is None:
            print('unseen_kept_test: not seen when broken: ' + old)
            return 1
    print('unseen_kept_test: the callers are right, %d broken ones seen' % len(BROKEN))
    clang = a.clang if os.path.exists(a.clang) else shutil.which('clang++')
    if not clang:  # (the callers' part is done)
        print('unseen_kept_test: skipped: no clang++ (--clang)')
        return 0
    header = open(GPU + '/render/unseen_chain.h', encoding='utf-8').read()
    missed = []
    with tempfile.TemporaryDirectory() as tmp:
        os.mkdir(tmp + '/render')

        def run(text):
            with open(tmp + '/render/unseen_chain.h', 'w', encoding='utf-8') as f:
                f.write(text)
            p = subprocess.run([clang, '-std=c++20', '-O2', '-static', '-w', '-I', tmp, ROOT + '/tools/tests/unseen_chain_test.cpp', '-o',
                                tmp + '/t.exe'], capture_output=True, text=True)
            if p.returncode:
                sys.exit(p.stderr)
            return subprocess.run([tmp + '/t.exe'], capture_output=True, text=True, timeout=300)
        p = run(header)
        print(p.stdout.strip())
        if p.returncode:
            return 1
        for name, old, new in MUTANTS:  # (their places are looked for in every run)
            if header.count(old) != 1:
                sys.exit('unseen_kept_test: the header no longer has (once): ' + old)
        if not a.mutants:
            print('unseen_kept_test: ok')
            return 0
        broken = MUTANTS[a.first:a.last]
        for name, old, new in broken:
            if run(header.replace(old, new)).returncode == 0:
                missed.append(name)
    print('unseen_kept_test: %d broken rules, %d not seen %s' % (len(broken), len(missed), missed or ''))
    return 1 if missed else 0


if __name__ == '__main__':
    sys.exit(main())
