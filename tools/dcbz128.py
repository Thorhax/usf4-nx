#!/usr/bin/env python3
"""Port 670 (prototype-nx, 2026-11-28): a plain dcbz clears the whole 128-byte Xbox 360 cache line, as dcbz128 does.

The code generator used to write a plain dcbz as an address masked to 32 and 32 bytes cleared, which left 96 bytes of
old data in every line a game zeroes (a port's player, NPCs and vehicles fell through the ground: xenia-canary 72ce130,
"Xbox360 cache line is always 128 bytes"). The SDK's builder is fixed (sdk/src/codegen/builders/system.cpp build_dcbz,
key codegen_dcbz_whole_line); this applies the same change to code generated before it, without a new code generation:
in the lines after each `// dcbz ` comment (not dcbz128, not dcbzl), the address mask `& ~31;` becomes `& ~127;` and the
clear `memset(..., 0, 32)` becomes 128. Idempotent. It says how many sites it found, how many it changed, and lists the
sites whose lines it did not recognise (they are left as they were).

  python -P tools/dcbz128.py [--dir app/generated] [--check]
--check: change nothing, exit 1 when a 32-byte site is left. Run it before tools/store_cards.py and
tools/vec_dcbz_zva.py (post_codegen.py), or run post_codegen.py again after it. The localized copies
(app/generated/hot/n_*.h, which carry no `// dcbz` comment) are not edited here: post_codegen.py's localize step makes
them again from the generated files; the tool prints how many 32-byte clears it saw in them so a stale copy shows.
"""
import argparse
import glob
import os
import re
import sys

MASK32 = re.compile(r'\) & ~31;(\s*)$')
MEMSET32 = re.compile(r'(memset\(\(void\*\)REX_RAW_ADDR\([^)]*\), 0, )32\)')
SITE = re.compile(r'\s*// dcbz ')  # `// dcbz128 ` and `// dcbzl ` do not match: the space follows dcbz


def convert(lines):
    """(new lines, sites, changed sites, the 1-based numbers of the sites found with neither form)."""
    out = list(lines)
    sites = changed = 0
    odd = []
    i = 0
    while i < len(out):
        if SITE.match(out[i]):
            sites += 1
            j = i + 1
            done = False
            seen = False
            while j < len(out) and not re.match(r'\s*// [a-z]', out[j]) and j < i + 6:
                new = MASK32.sub(r') & ~127;\1', out[j])
                new = MEMSET32.sub(r'\g<1>128)', new)
                if new != out[j]:
                    out[j] = new
                    done = True
                if re.search(r'& ~127;|, 0, 128\)', new):
                    seen = True
                j += 1
            if done:
                changed += 1
            elif not seen:
                odd.append(i + 1)
            i = j
            continue
        i += 1
    return out, sites, changed, odd


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--dir', default='app/generated')
    ap.add_argument('--check', action='store_true')
    args = ap.parse_args()
    sites = changed = files = 0
    odd_total = []
    for path in sorted(glob.glob(os.path.join(args.dir, 'renut_recomp.*.cpp'))):
        with open(path, encoding='utf-8', newline='') as f:
            lines = f.read().split('\n')
        new, s, c, odd = convert(lines)
        sites += s
        changed += c
        odd_total += [f'{os.path.basename(path)}:{n}' for n in odd]
        if c and not args.check:
            with open(path, 'w', encoding='utf-8', newline='') as f:
                f.write('\n'.join(new))
            files += 1
    stale = 0
    for path in glob.glob(os.path.join(args.dir, 'hot', 'n_*.h')):
        with open(path, encoding='utf-8', errors='replace') as f:
            stale += len(re.findall(r'memset\(\(void\*\)REX_RAW_ADDR\(ea\), 0, 32\)', f.read()))
    if stale:
        print(f'dcbz128: {stale} 32-byte clears in the localized copies (app/generated/hot): run post_codegen.py again')
    print(f'dcbz128: {sites} sites, {changed} {"left at 32 bytes" if args.check else "changed"} in {files} files')
    if odd_total:
        print(f'dcbz128: {len(odd_total)} site(s) in neither form, left as they were: ' + ', '.join(odd_total[:20]))
    if args.check and changed:
        sys.exit(1)


if __name__ == '__main__':
    main()
