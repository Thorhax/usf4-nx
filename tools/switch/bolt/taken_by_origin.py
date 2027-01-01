#!/usr/bin/env python3
"""renut-ultimate (2026-12-12, the user: "Why didnt bolt help much for game code only the render thread"): where the
taken branches of a BOLT profile are, in the layout the input had, grouped by where the code comes from (recompiled
game code, the renderer, the SDK, prebuilt libraries), with the share that are loops' jumps back, which no block order
removes. Counts come from tools/switch/bolt/counters_to_fdata.py's .fdata (docs/bolt-switch.md, "What is verified").

  python tools/switch/bolt/taken_by_origin.py PROFILE.fdata
"""
import collections
import re
import sys

GAME = re.compile(r'^(__imp__)?sub_[0-9A-F]{8}|^(save|rest)(gprlr|fpr|vmx)_|^__imp__[A-Z]|^_xstart|^PPC')
RENDER = re.compile(r'renut|banjo|plume|rnbg|RenderThread|Deko|deko3d|uam|nv50|Maxwell|dxbc|spirv', re.I)
REX = re.compile(r'rex|xboxkrnl|xam|Xex|xma|ffmpeg|^av|libav', re.I)
LIB = re.compile(r'^(dk|nv|svc|arm|mem|str|__mem|_mem|mutex|rmutex|cond|thread|pthread|__aarch64|malloc|free|_malloc|'
                 r'_free|__lock|_gettime|clock|nvgfx|fence|virtmem|__retarget|_dl|vi[A-Z]|hid|apm|aud|_start|__nx|'
                 r'syncpoint|nvmap|nvgpu|_ZNSt|_ZSt|_ZN9__gnu)')


def origin(name):
    if GAME.search(name):
        return 'game code (recompiled)'
    if RENDER.search(name):
        return 'renderer (Renut, plume, deko3d shaders)'
    if REX.search(name):
        return 'SDK runtime (rex, XMA)'
    if LIB.search(name):
        return 'prebuilt libraries (libnx, deko3d, newlib, libstdc++)'
    return 'other'


taken = collections.Counter()
back = collections.Counter()
nottaken = collections.Counter()
by_func = collections.Counter()
for line in open(sys.argv[1], encoding='utf-8', errors='replace'):
    p = line.split()
    if len(p) != 8 or p[0] != '1' or p[3] != '1':
        continue
    f_from, off_from, f_to, off_to, count = p[1], int(p[2], 16), p[4], int(p[5], 16), int(p[7])
    if f_from != f_to or off_to == 0:  # calls and returns: the layout of the function they leave does not matter
        continue
    o = origin(f_from.split('/')[0].split('.lto_priv')[0])
    if off_to == off_from + 4:
        nottaken[o] += count
    else:
        taken[o] += count
        if off_to <= off_from:
            back[o] += count
        by_func[(o, f_from.split('/')[0])] += count
tot_t = sum(taken.values())
print('%-55s %14s %14s %8s %8s %8s' % ('origin', 'taken', 'fell through', 'taken %', 'share', 'loops'))
for o, t in taken.most_common():
    n = nottaken[o]
    print('%-55s %14d %14d %7.1f%% %7.1f%% %7.1f%%' % (o, t, n, 100 * t / (t + n) if t + n else 0, 100 * t / tot_t,
                                                     100 * back[o] / t))
for o in taken:
    top = [(c, f) for (oo, f), c in by_func.items() if oo == o]
    top.sort(reverse=True)
    print(o + ': ' + ', '.join('%s %.0fM' % (f[:40], c / 1e6) for c, f in top[:4]))
