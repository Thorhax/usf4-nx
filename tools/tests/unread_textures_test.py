#!/usr/bin/env python3
"""Port 1549 (renut_unread_textures, and renut_unseen_passes for a mix that needs nothing of its blurs): what the callers in
render/draw.cpp must keep to (checked in its text, each check on a broken copy too), and unread_rule_test.cpp, which must fail for every
way of breaking render/unread_rule.h listed here.

    python tools/tests/unread_textures_test.py [--clang CLANG++] [--mutants [--from N] [--to N]]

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
    ('a place read out of a texture', 's == slot || at[0].soft || at[1].soft;', 's == slot;'),
    ('a null texture\'s 0 that is no value of it', 'own.lo > 0.0f || own.hi < 0.0f', 'false'),
    ('a texture that may hold an infinity', 'b.known() ? Part{b.lo, b.hi, soft, -1} : unseen::Nothing(soft)', 'Part{0.0f, 1.0f, soft, -1}'),
    ('red', '!out[0].soft', 'true'),
    ('green', '!out[1].soft', 'true'),
    ('blue', '!out[2].soft', 'true'),
    ('alpha', '!out[3].soft', 'true'),
    ('another texture\'s bound', 's == slot ? own : bound(s)', 'own'),
]


def function(text, head):
    """The body of the function whose line starts with 'head'."""
    at = text.index('\n' + head)
    return text[at:text.index('\n}\n', at)]


def callers(draw):
    """What is wrong with the file, or None."""
    bound = function(draw, 'TexelBound TexelBoundLocked(')
    formats = re.findall(r'case GpuTextureFormat::(\w+):', bound)
    if len(formats) < 12 or any('Float' in f and f != 'Fmt24_8_Float' for f in formats):
        return 'a float format has a bound'
    for want in ('fetch.dword[3] & 1u', 'mua2_exp_offset', 'HoldsFloats(image)', 'HoldsFloats(d->info.host)', 'fetch.ExpAdjust()',
                 'd->handed_from->format', 'd->held->format'):
        if want not in bound:
            return 'a bound without ' + want
    unread = function(draw, '[[gnu::cold, gnu::noinline]] u32 UnreadTexturesLocked(')
    for want in ('fsr3::g_live', '!UnseenFormat(t.colors[i]->format)', '~(vs.entry ? vs.entry->textureFetchMask : 0u)',
                 'program.textures & ~kSlots'):
        if want not in unread:
            return 'the textures left out without ' + want
    whole = draw[draw.index('bool DrawStateLockedInner(const u8 *device_state, const DrawCall &call, const ReplayConstants *replay) {'):]
    if not whole.index('texture_mask &= ~unread;') < whole.index('FillTextures('):
        return 'the slots are filled before'
    if not re.search(r'if \(UnreadTexturesOn\(\)\)\s*texture_mask &= ~unread;', whole):
        return 'the key is not asked'
    if not re.search(r'fast_usable = [^;]*!\(unread && UnreadTexturesOn\(\)\)', whole):
        return 'the next draw takes the slots of one with a texture left out'
    fast = draw[draw.index('Fw(fw, kFwUnread)') - 200:][:500]
    if 'device_ps->unread_ask == 1' not in fast or 'return FastMiss(kFastCopyShader);' not in fast:
        return 'a fast draw of such a shader is not looked at'
    before = function(draw, '[[gnu::cold, gnu::noinline]] bool UnseenBeforeLocked(')
    if 'taps_known = in_place && TapsOf(' not in before or 'if (taps_known && alike(d))' not in before:
        return 'a blur that reads from anywhere is told as one that reads around its place'
    if not before.index('if ((unread >> soft_slot) & 1u)') < before.index('if (!in_place)'):
        return 'a mix that needs nothing is asked where it reads'
    if not re.search(r'if \(u\.mix && !u\.none && !UnseenDepthHolds\(', function(draw, 'void UnseenAfterLocked() {')):
        return 'the depth of a mix that needs none is looked at'
    return None


BROKEN = [('  case GpuTextureFormat::FmtDXN:\n', '  case GpuTextureFormat::FmtDXN:\n  case GpuTextureFormat::Fmt16_16_16_16_Float:\n'),
          ('(HoldsFloats(image) || HoldsFloats(d->info.host))', 'HoldsFloats(d->info.host)'),
          ('|| fsr3::g_live)  // (FSR 3', ')  // (FSR 3'),
          (' && !(unread && UnreadTexturesOn())', ''),
          ('    if (UnreadTexturesOn())\n      texture_mask &= ~unread;', '    texture_mask &= ~unread;'),
          ('if (taps_known && alike(d))', 'if (alike(d))'),
          ('u.mix && !u.none && !UnseenDepthHolds', 'u.mix && !UnseenDepthHolds')]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--clang', default='C:/devkitPro/msys2/clang64/bin/clang++.exe')
    ap.add_argument('--mutants', action='store_true')
    ap.add_argument('--from', type=int, default=0, dest='first')
    ap.add_argument('--to', type=int, default=len(MUTANTS), dest='last')
    a = ap.parse_args()
    draw = open(GPU + '/render/draw.cpp', encoding='utf-8').read()
    if (why := callers(draw)):
        print('unread_textures_test: ' + why)
        return 1
    for old, new in BROKEN:
        if draw.count(old) != 1:
            print('unread_textures_test: draw.cpp has %d times: %s' % (draw.count(old), old))
            return 1
        if callers(draw.replace(old, new)) is None:
            print('unread_textures_test: not seen when broken: ' + old)
            return 1
    print('unread_textures_test: the callers are right, %d broken ones seen' % len(BROKEN))
    clang = a.clang if os.path.exists(a.clang) else shutil.which('clang++')
    if not clang:  # (the callers' part is done)
        print('unread_textures_test: skipped: no clang++ (--clang)')
        return 0
    header = open(GPU + '/render/unread_rule.h', encoding='utf-8').read()
    missed = []
    with tempfile.TemporaryDirectory() as tmp:
        os.mkdir(tmp + '/render')
        for f in ('unseen_rule.h', 'draw_cover_rule.h'):
            shutil.copy(GPU + '/render/' + f, tmp + '/render/' + f)

        def run(text):
            with open(tmp + '/render/unread_rule.h', 'w', encoding='utf-8') as f:
                f.write(text)
            p = subprocess.run([clang, '-std=c++20', '-O1', '-static', '-w', '-ffp-contract=off', '-I', tmp, '-I', ROOT + '/tools/tests',
                                ROOT + '/tools/tests/unread_rule_test.cpp', '-o', tmp + '/t.exe'], capture_output=True, text=True)
            if p.returncode:
                sys.exit(p.stderr)
            return subprocess.run([tmp + '/t.exe'], capture_output=True, text=True, timeout=300)
        p = run(header)
        print(p.stdout.strip())
        if p.returncode:
            return 1
        for name, old, new in MUTANTS:  # (their places are looked for in every run)
            if header.count(old) != 1:
                sys.exit('unread_textures_test: the header no longer has (once): ' + old)
        if not a.mutants:
            print('unread_textures_test: ok')
            return 0
        broken = MUTANTS[a.first:a.last]
        for name, old, new in broken:
            if run(header.replace(old, new)).returncode == 0:
                missed.append(name)
    print('unread_textures_test: %d broken rules, %d not seen %s' % (len(broken), len(missed), missed or ''))
    return 1 if missed else 0


if __name__ == '__main__':
    sys.exit(main())
