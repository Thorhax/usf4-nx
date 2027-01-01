#!/usr/bin/env python3
"""Port 1661: the command words plume writes in place of a call (app/thirdparty/plume/plume_deko3d_words.h) are the call's own, word for word.

Both are run as the console's processor would run them (a64_run.py): the functions of libnx's libdeko3d.a as they are linked into the
program, and the header compiled by the console's compiler. For each form, random arguments and any room left in the block:
  - the same words at the same place, nothing written behind them, the same new write position;
  - where the header says that there is room, deko3d does not ask for another block either; where it says that there is none, nothing is
    written and the position stays (plume makes the call then).
  python tools/tests/deko3d_own_words_test.py [runs a form]
"""
import os
import random
import re
import struct
import subprocess
import sys
import tempfile
from fractions import Fraction

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import a64_run  # noqa: E402

BASE = os.path.dirname(os.path.dirname(HERE))
ROOT = os.environ.get('DEVKITPRO_WIN', 'C:/devkitPro')
TOOL = os.path.join(ROOT, 'devkitA64', 'bin', 'aarch64-none-elf-')
EXE = '.exe' if os.name == 'nt' else ''
RUNS = int(sys.argv[1]) if len(sys.argv) > 1 else 60

SOURCE = r'''
#include "plume_deko3d_words.h"
using namespace plume::words;
#define OWN(name, room, args, ...) extern "C" [[gnu::noinline, gnu::used]] int name args { uint32_t *w = Room(cmd, room); if (!w) return 0; Done(cmd, __VA_ARGS__); return 1; }
OWN(ownPush, 7 + size / 4, (void *cmd, uint64_t a, uint32_t ubo, uint32_t offset, uint32_t size, const void *data), PushConstants(w, a, ubo, offset, data, size / 4))
OWN(ownTextures, 3 + n, (void *cmd, uint32_t stage, uint32_t first, const uint32_t *h, uint32_t n), BindTextures(w, stage, first, h, n))
OWN(ownVertex, 6, (void *cmd, uint32_t slot, const uint64_t *range), BindVtxBuffer(w, slot, range[0], uint32_t(range[1])))
OWN(ownIndex, 4, (void *cmd, uint32_t format, uint64_t a), BindIdxBuffer(w, format, a))
OWN(ownDraw, 7, (void *cmd, uint32_t p, uint32_t a, uint32_t b, uint32_t c, uint32_t d), Draw(w, p, a, b, c, d))
OWN(ownIndexed, 8, (void *cmd, uint32_t p, uint32_t a, uint32_t b, uint32_t c, int32_t d, uint32_t e), DrawIndexed(w, p, a, b, c, d, e))
OWN(ownScissor, 3, (void *cmd, uint32_t i, const uint32_t *s), SetScissor(w, i, s[0], s[1], s[2], s[3]))
OWN(ownViewport, 12, (void *cmd, uint32_t i, const float *v), SetViewport(w, i, v[0], v[1], v[2], v[3], v[4], v[5], false))
OWN(ownFlipped, 12, (void *cmd, uint32_t i, const float *v), SetViewport(w, i, v[0], v[1], v[2], v[3], v[4], v[5], true))
OWN(ownTime, 6, (void *cmd, uint64_t a), ReportTimestamp(w, a))
OWN(ownAttribs, 36, (void *cmd, const uint32_t *states, uint32_t n), VtxAttribs(w, states, 0, n, 32))
OWN(ownBuffers, 48 + 32, (void *cmd, const uint32_t *states, uint32_t n), NoVtxBuffers(VtxBuffers(w, states, n), n, 16))
OWN(ownNone, 6, (void *cmd, uint32_t mask), NoShaders(w, mask))
OWN(ownBarrier, 12, (void *cmd, uint32_t mode, uint32_t flags), Barrier(w, mode, flags))
OWN(ownUniform, 5, (void *cmd, uint32_t stage, uint32_t slot, const uint64_t *b), BindUniform(w, stage, slot, b[0], uint32_t(b[1])))
OWN(ownStorage, 6, (void *cmd, uint32_t stage, uint32_t slot, const uint64_t *b), BindStorage(w, stage, slot, b))
OWN(ownImages, 8, (void *cmd, uint64_t address, uint32_t n), BindDescriptors(w, 0x55D, address, n))
OWN(ownSamplers, 8, (void *cmd, uint64_t address, uint32_t n), BindDescriptors(w, 0x557, address, n))
OWN(ownReplay, n, (void *cmd, const uint32_t *from, uint32_t n), Copy(w, from, n))
extern "C" [[gnu::used]] void *memcpy(void *to, const void *from, size_t n) {
  for (size_t k = 0; k < n; k++) { static_cast<volatile char *>(to)[k] = static_cast<const volatile char *>(from)[k]; }
  return to;
}
'''


def f32(v):
    return struct.unpack('<f', struct.pack('<I', v & 0xFFFFFFFF))[0]


def bits(f):
    return struct.unpack('<I', struct.pack('<f', f))[0]


class Image(a64_run.Image):
    """What deko3d's functions need besides: multiplications and a few of the floats' instructions."""

    def rd(self, a, n):  # the constants of the file stay where they are (a run starts with a memory of its own)
        if a not in self.M and a in self.rom:
            return int.from_bytes(bytes(self.rom[a + i] for i in range(n)), 'little')
        return super().rd(a, n)

    def step(self, pc, mn, o):
        if mn == 'fmov' and o[1][0] in 'swx' and o[1][1:].isdigit():
            self.put(o[0], self.get(o[1]))
            return pc + 4
        if mn == 'cnt':
            self.fill(o[0], [x.bit_count() for x in self.lanes(o[1])])
            return pc + 4
        if mn == 'addv':
            self.put(o[0], sum(self.lanes(o[1])))
            return pc + 4
        if mn in ('umaddl', 'smaddl', 'umull', 'smull', 'madd', 'mul'):
            long, sign = mn[-1] == 'l' and mn != 'mul', mn[0] == 's'
            a, b = self.get(o[1]), self.get(o[2])
            if long and sign:
                a, b = a64_run.signed(a, 32), a64_run.signed(b, 32)
            self.put(o[0], a * b + (self.get(o[3]) if len(o) > 3 else 0))
            return pc + 4
        if o and o[0][0] == 's' and mn in ('fadd', 'fsub', 'fmul', 'fnmul', 'fneg', 'fmov', 'fcsel', 'frintp', 'frintm', 'ucvtf', 'fmadd', 'fmsub', 'fnmsub', 'fminnm', 'fmaxnm'):
            if mn == 'fcsel':
                self.put(o[0], self.get(o[1] if self.cond(o[3]) else o[2]))
                return pc + 4
            v = [float(t[1:]) if t[0] == '#' else float(self.get(t)) if mn == 'ucvtf' else 0.0 if t[1:] == 'zr' else f32(self.get(t)) for t in o[1:]]
            if mn == 'frintp':
                r = float(-((-Fraction(v[0])) // 1)) if v[0] else v[0]
            elif mn == 'frintm':
                r = float(Fraction(v[0]) // 1) if v[0] else v[0]
            elif mn in ('fmadd', 'fmsub', 'fnmsub'):
                x = Fraction(v[0]) * Fraction(v[1])
                r = self.single({'fmadd': Fraction(v[2]) + x, 'fmsub': Fraction(v[2]) - x, 'fnmsub': x - Fraction(v[2])}[mn])
            else:
                r = {'fadd': lambda: v[0] + v[1], 'fsub': lambda: v[0] - v[1], 'fmul': lambda: v[0] * v[1], 'fnmul': lambda: -(v[0] * v[1]),
                     'fneg': lambda: -v[0], 'fminnm': lambda: min(v), 'fmaxnm': lambda: max(v)}.get(mn, lambda: v[0])()
            self.put(o[0], bits(r))
            return pc + 4
        if mn in ('fcvtzu', 'fcvtmu') and o[0][0] in 'ws' and o[1][0] == 's':
            v = Fraction(f32(self.get(o[1])))
            v = v // 1 if mn == 'fcvtmu' or v > 0 else 0
            self.put(o[0], max(0, min(v, 0xFFFFFFFF)))
            return pc + 4
        if mn in ('movi',) and o[0][0] in 'sd':
            self.put(o[0], a64_run.num(o[1]))
            return pc + 4
        return super().step(pc, mn, o)

    @staticmethod
    def single(x):  # the exact number rounded once (a double holds these sums exactly: 24-bit factors, near exponents)
        return struct.unpack('<f', struct.pack('<f', float(x)))[0]


CMD, DEVICE, BLOCK, DATA, STACK = 0x100000, 0x101000, 0x200000, 0x300000, 0x500000


def main():
    r = random.Random(1661)
    names = {}
    with tempfile.TemporaryDirectory() as tmp:
        src, obj, elf = (os.path.join(tmp, n) for n in ('own.cpp', 'own.o', 'own.elf'))
        open(src, 'w').write(SOURCE)
        subprocess.run([TOOL + 'g++' + EXE, '-std=c++23', '-O2', '-march=armv8-a+crc+crypto', '-mtune=cortex-a57', '-fno-tree-loop-distribute-patterns', '-I',
                        os.path.join(BASE, 'app', 'thirdparty', 'plume'), '-c', src, '-o', obj], check=True)
        calls = ['Barrier', 'BindUniformBuffers', 'BindStorageBuffers', 'BindImageDescriptorSet', 'BindSamplerDescriptorSet', 'BindShaders', 'BindVtxAttribState', 'BindVtxBufferState', 'PushConstants', 'BindTextures', 'BindVtxBuffers', 'BindIdxBuffer', 'Draw', 'DrawIndexed', 'SetScissors', 'SetViewports', 'ReportCounter', 'ReplayCmds']
        subprocess.run([TOOL + 'ld' + EXE, '-Ttext=0x10000', '-e', '0', '--unresolved-symbols=ignore-all', *('-udkCmdBuf' + c for c in calls), obj,
                        os.path.join(ROOT, 'libnx', 'lib', 'libdeko3d.a'), '-o', elf], check=True)
        img = Image(elf, TOOL + 'objdump' + EXE)
    flags = 0  # DkDeviceFlags_OriginUpperLeft | DkDeviceFlags_DepthZeroToOne
    head = open(os.path.join(ROOT, 'libnx', 'include', 'deko3d.h')).read()
    for name in ('DkDeviceFlags_OriginUpperLeft', 'DkDeviceFlags_DepthZeroToOne'):
        m = re.search(name + r'\s*=\s*([^,\n]+)', head)
        flags |= eval(re.sub(r'[uU]\b', '', m[1]))
    # (Port 1558: the counter plume asks for, by its name: with a 0 here this test held another counter's words for right.)
    timestamp = int(re.search(r'\bDkCounter_Timestamp\s*=\s*(\d+)', head)[1])
    img.rom, img.mem = img.mem, {}

    def run(fn, x, room, data):
        mem = {}

        def put(a, b):
            mem.update((a + k, v) for k, v in enumerate(b))
        put(CMD, bytes(256))
        put(CMD, struct.pack('<Q', DEVICE))
        put(CMD + 112, struct.pack('<QQ', BLOCK, BLOCK + 4 * room))
        put(DEVICE, bytes(32) + struct.pack('<I', flags) + bytes(28))
        put(BLOCK, b'\xEE' * 1200)
        put(DATA, data)
        put(STACK - 1024, bytes(1024))
        X, V = img.run(fn, mem, x, STACK)
        got = bytes(mem[BLOCK + k] for k in range(1200))
        return X[0], struct.unpack('<Q', bytes(mem[CMD + 112 + k] for k in range(8)))[0], got

    checked = refused = steps = 0
    f = lambda v: struct.pack('<f', v)
    for form in range(19):
        for _ in range(RUNS):
            u32, wide = r.getrandbits(32), r.getrandbits(40)
            n = r.choice([1, 2, 3, 4, 5, 6, 7, 8, 9, 11, 12, 13, 15, 16, 17, 20, 24, 28, 31, 32, 40, 64, 100, 256]) if form in (0, 10) else r.randint(1, 32)
            data = bytes(r.getrandbits(8) for _ in range(1200))
            zero = lambda v: v if r.random() < 0.6 else 0
            fixed = lambda x: x
            if form == 0:
                call, own, words = 'PushConstants', 'ownPush', 7 + n
                x = {1: wide, 2: r.randint(1, 65536), 3: 4 * r.randint(0, 2000), 4: 4 * n, 5: DATA}
                y = x
            elif form == 1:
                call, own, words = 'BindTextures', 'ownTextures', 3 + n
                x = y = {1: r.randint(0, 4), 2: r.randint(0, 31), 3: DATA, 4: n}
            elif form == 2:
                call, own, words = 'BindVtxBuffers', 'ownVertex', 6
                data = struct.pack('<QQ', wide, r.choice([0, 4, u32, 0xFFFFFFFF])) + data
                slot = r.randint(0, 15)
                x, y = {1: slot, 2: DATA, 3: 1}, {1: slot, 2: DATA}
            elif form == 3:
                call, own, words = 'BindIdxBuffer', 'ownIndex', 4
                x = y = {1: r.randint(0, 2), 2: wide}
            elif form == 4:
                call, own, words = 'Draw', 'ownDraw', 7
                x = y = {1: r.randint(0, 14), 2: u32, 3: r.randint(1, 9), 4: zero(u32 >> 5), 5: zero(r.randint(1, 1 << 31))}
            elif form == 5:
                call, own, words = 'DrawIndexed', 'ownIndexed', 8
                x = y = {1: r.randint(0, 14), 2: u32, 3: r.randint(1, 9), 4: zero(u32 >> 5), 5: zero(r.getrandbits(32)), 6: zero(r.getrandbits(32))}
            elif form == 6:
                call, own, words = 'SetScissors', 'ownScissor', 3
                data = struct.pack('<4I', *(r.randint(0, 16384) for _ in range(4))) + data
                i = r.randint(0, 15)
                x, y = {1: i, 2: DATA, 3: 1}, {1: i, 2: DATA}
            elif form in (7, 8):
                call, own, words = 'SetViewports', 'ownViewport' if form == 7 else 'ownFlipped', 12
                g = lambda a, b: r.choice([float(r.randint(a, b)), r.uniform(a, b), float(r.randint(a, b)) + 0.5])
                data = b''.join(map(f, (g(-300, 3000), g(-300, 3000), g(0, 4096), g(0, 4096), r.choice([0.0, 1.0, r.random()]), r.choice([0.0, 1.0, r.random()])))) + data
                i = r.randint(0, 15)
                x, y = {1: i, 2: DATA, 3: 1}, {1: i, 2: DATA}
            elif form == 9:
                call, own, words = 'ReportCounter', 'ownTime', 6
                x, y = {1: timestamp, 2: wide}, {1: wide}
            elif form == 11:  # port 1662
                n = r.randint(0, 32)
                call, own, words = 'BindVtxAttribState', 'ownAttribs', 36  # (written four at a time: up to three words behind them, which the next command lies over)
                x = y = {1: DATA, 2: n}
            elif form == 12:
                n = r.randint(0, 16)
                call, own, words = 'BindVtxBufferState', 'ownBuffers', 80
                data = b''.join(struct.pack('<II', r.randint(0, 5000), r.choice([0, 0, 1, u32])) for _ in range(16)) + data
                x = y = {1: DATA, 2: n}
            elif form == 13:
                call, own, words = 'BindShaders', 'ownNone', 6
                mask = r.randint(1, 15) << 1 | r.getrandbits(1)
                x, y = {1: mask, 2: DATA, 3: 0}, {1: mask}
            elif form == 14:  # port 1665 (a Full one is deko3d's own call)
                call, own, words = 'Barrier', 'ownBarrier', 12
                x = y = {1: r.randint(0, 3), 2: r.randint(0, 31)}
            elif form in (15, 16):
                call, own, words = ('BindUniformBuffers', 'ownUniform', 5) if form == 15 else ('BindStorageBuffers', 'ownStorage', 6)
                data = struct.pack('<QQ', wide, r.choice([0, 4, u32 >> 1, u32 & 0xFFFF])) + data
                stage, slot = r.randint(0, 4), r.randint(0, 15)
                x, y = {1: stage, 2: slot, 3: DATA, 4: 1}, {1: stage, 2: slot, 3: DATA}
            elif form in (17, 18):
                call, own, words = ('BindImageDescriptorSet', 'ownImages', 8) if form == 17 else ('BindSamplerDescriptorSet', 'ownSamplers', 8)
                x = y = {1: wide, 2: r.randint(1, 1 << 20)}
            else:
                call, own, words = 'ReplayCmds', 'ownReplay', n
                x = y = {1: DATA, 2: n}
            room = r.choice([words - 1, words, words + 1, words + 2, 290])
            took, at, got = run(own, {0: CMD, **y}, room, data)
            if not took & 1:
                if at != BLOCK or got != b'\xEE' * 1200:
                    sys.exit('deko3d_own_words_test: %s writes where it finds no room' % own)
                if room > words + 1:
                    sys.exit('deko3d_own_words_test: %s finds no room in %d words for %d' % (own, room, words))
                refused += 1
                continue
            try:
                _, there, want = run('dkCmdBuf' + call, {0: CMD, **x}, room, data)
            except a64_run.Unknown as e:
                sys.exit('deko3d_own_words_test: dkCmdBuf%s with %d words left (%s) where %s found room' % (call, room, e, own))
            if form == 8:  # the transform's y the other way round: deko3d's -height / 2 with the other sign
                want = want[:8] + f(struct.unpack('<f', data[12:16])[0] * 0.5) + want[12:]
            if form == 11:
                end = there - BLOCK
                if got[end + 12:] != want[end + 12:]:
                    sys.exit('deko3d_own_words_test: %s writes more than three words behind its command' % own)
                got, want = got[:end], want[:end]
            if at != there or got != want:
                sys.exit('deko3d_own_words_test: %s %s\n  deko3d: %s\n  own:    %s' % (call, x, want[:64].hex(' ', 4), got[:64].hex(' ', 4)))
            checked += 1
            names[own] = names.get(own, 0) + 1
    print('deko3d_own_words_test: ok, %d commands as deko3d writes them, %d times no room (%s)' % (checked, refused, ', '.join('%s %d' % i for i in names.items())))


main()
