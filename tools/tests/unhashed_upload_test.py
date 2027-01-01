#!/usr/bin/env python3
"""Ports 1734 and 1735 (renut_unhashed_uploads, renut_unlock_rows): render/textures.cpp's checks and uploads of a linear texture, taken
out of the file as they stand and run over a changing memory (unhashed_upload_test.cpp), which must fail for every way of breaking them
listed here. With the hashes by pages too (tabletennis-nx, tt_texture_page_hashes, tt_texture_page_heads; render/texture_pages_rule.h as it is).

    python tools/tests/unhashed_upload_test.py [--clang CLANG++] [--mutants [--from N] [--to N]]
"""
import argparse
import os
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
GPU = ROOT + '/app/src/renut_engine/gpu'

MUTANTS = [  # what is broken, the text, what it becomes
    ('the name stands from the check, not from the read', 't.hash_interval = u32(t.read_interval);', 't.hash_interval = u32(CardsInterval());'),
    ('the name stands too long', 't.hash_interval = u32(t.read_interval);', 't.hash_interval = u32(t.read_interval) + 1;'),
    ('every upload has the same name', 'UnhashedName(++names)', 'UnhashedName(names)'),
    ('the pages always count as read', 'const bool echo = t.uploaded && ExtentClean(t, u32(t.read_interval));', 'const bool echo = t.uploaded;'),
    ('no page counts as read', 'const bool echo = t.uploaded && ExtentClean(t, u32(t.read_interval));', 'const bool echo = false;'),
    ('nothing goes up when it is due', 'UploadUnhashedLocked(t, fetch, false);\n    }\n    return true;', '}\n    return true;'),
    ('written rows are not sent once more', 't.unhashed.rows_again = by_rows && (t.unlocked || !again);', 't.unhashed.rows_again = false;'),
    ('sent once more only after a first', '(t.unlocked || !again)', '!again'),
    ('an unlock uploads nothing', 'UploadUnhashedLocked(t, fetch, UnlockRowsOn());', 'NameUploadLocked(t);'),
    ('no stream read is waited for', 'WaitStreamReadsLocked(t);\n  const bool again', 'const bool again'),
    ('the rows are read in the next interval', 't.read_interval = CardsInterval();\n  t.resolve_signature = 0;', 't.read_interval = CardsInterval() + 1;\n  t.resolve_signature = 0;'),
    ('never looked at again', 'since < kEvery; }', 'true; }'),
    ('an echo is news', 'if (known && !echo)', 'if (known)'),
    ('a page changed without a mark is not seen', 'if (compare && unwritten && hash', 'if (false && hash'),
    ('every changed page counts as one without a mark', 'if (compare && unwritten && hash', 'if (compare && hash'),
    ('the look stands from the interval before', 'c->interval = u32(CardsInterval());', 'c->interval = u32(CardsInterval()) + 1;'),
    ('the look is never taken again', 'if (c->uploads++ % kRowsCheckEvery)', 'if (c->uploads++)'),
    ('the way goes on after a writer without marks', 'if (!g_unlock_rows_hold)\n    return false;', ''),
    ('the others stay as they are', 'o->hash_interval = UINT32_MAX;', ''),
    ('a name is compared', 'if (known && !echo)', 'if (!echo)'),
    ('the pages hashed are said to be of an interval later', 'p.Same(u32(CardsInterval()), ', 'p.Same(u32(CardsInterval()) + 1, '),
    ('the pages read before a stream read was waited for', 'const bool by_pages = cards && !waited && PageHashesOn();', 'const bool by_pages = cards && PageHashesOn();'),
    ('the pages never answer', 'const bool same = by_pages && written_only && t.page_hashes && SameByPages(t);', 'const bool same = false;'),
    ('the pages always answer', 'const bool same = by_pages && written_only && t.page_hashes && SameByPages(t);', 'const bool same = by_pages && t.page_hashes;'),
    ('another hash in the off half of the A/B', 'by_pages ? WholeHashByPages(t, !written_only)', 'by_pages ? WholeHashByPages(t, !written_only) ^ !written_only'),
    ('whole hashes take the written pages alone when all are asked for', 'return WholeHashByPages(t, true);', 'return WholeHashByPages(t, false);'),
]


def part(text, begin, end):
    at = text.index(begin)
    return text[at:text.index(end, at)]


def pieces(t):
    return ''.join([
        part(t, 'REXCVAR_DEFINE_BOOL(tt_texture_page_hashes, true,', 'uint64_t ContentHash(const TextureFetch &fetch, HostTexture &t) {'),
        part(t, 'uint64_t ContentHash(const TextureFetch &fetch, HostTexture &t) {', '// banjo-nx (2026-10-19, render-thread proposal 1, banjo_renut_store_cards)'),
        part(t, '[[gnu::always_inline]] inline bool ExtentClean(', '// The bytes SampleHash reads of the texture'),
        part(t, '[[gnu::noinline]] uint64_t HashAgain(', '// Port 407: a CPU lock wrote it: the whole hash.'),
        part(t, 'uint64_t CheckedHash(const TextureFetch &fetch, HostTexture &t, bool sampled) {', 'struct LevelSource {'),
        part(t, 'constexpr uint64_t kLinearVerifyFrames', '\n'), '\n',
        part(t, 'constexpr uint64_t kUnlockWatchFrames', '\n'), '\n',
        part(t, 'constexpr uint32_t kDynamicChanges', '\n'), '\n',
        'uint64_t g_row_uploads[3] = {};\n',
        part(t, 'bool UploadDirtyRowsLocked(HostTexture &t, const TextureFetch &fetch) {', '// Port 476 (renut_static_linear_textures)'),
        part(t, 'uint64_t g_steady_linear[3] = {};', '// The backstop (kEvictPressureSlots'),
    ])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--clang', default='C:/devkitPro/msys2/clang64/bin/clang++.exe')
    ap.add_argument('--mutants', action='store_true')
    ap.add_argument('--from', type=int, default=0, dest='first')
    ap.add_argument('--to', type=int, default=len(MUTANTS), dest='last')
    a = ap.parse_args()
    code = pieces(open(GPU + '/render/textures.cpp', encoding='utf-8').read())
    rule = open(GPU + '/render/unhashed_upload_rule.h', encoding='utf-8').read()
    for name, old, new in MUTANTS:
        if code.count(old) + rule.count(old) != 1:
            sys.exit('unhashed_upload_test: %d times: %s' % (code.count(old) + rule.count(old), old))
    clang = a.clang if os.path.exists(a.clang) else shutil.which('clang++')
    if not clang:
        print('unhashed_upload_test: skipped: no clang++ (--clang)')
        return 0
    missed = []
    with tempfile.TemporaryDirectory() as tmp:
        os.makedirs(tmp + '/renut_engine/gpu/render')

        def run(text, header):
            with open(tmp + '/unhashed.inc', 'w', encoding='utf-8') as f:
                f.write(text)
            with open(tmp + '/renut_engine/gpu/render/unhashed_upload_rule.h', 'w', encoding='utf-8') as f:
                f.write(header)
            p = subprocess.run([clang, '-std=c++20', '-O1', '-static', '-w', '-DRENUT_CARD_REACH_256', '-I', tmp, '-I', ROOT + '/app/src', ROOT + '/tools/tests/unhashed_upload_test.cpp',
                                '-o', tmp + '/t.exe'], capture_output=True, text=True)
            if p.returncode:
                sys.exit(p.stderr[:4000])
            return subprocess.run([tmp + '/t.exe'], capture_output=True, text=True, timeout=600)
        p = run(code, rule)
        print(p.stdout.strip())
        if p.returncode:
            return 1
        if not a.mutants:
            print('unhashed_upload_test: ok')
            return 0
        broken = MUTANTS[a.first:a.last]
        for name, old, new in broken:
            if run(code.replace(old, new), rule.replace(old, new)).returncode == 0:
                missed.append(name)
    print('unhashed_upload_test: %d broken ways, %d not seen %s' % (len(broken), len(missed), missed or ''))
    return 1 if missed else 0


if __name__ == '__main__':
    sys.exit(main())
