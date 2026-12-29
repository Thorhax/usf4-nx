#!/usr/bin/env python3
"""A small AArch64 interpreter for tests: runs one leaf function of an object file, instruction by instruction, on a memory of
bytes. It knows only what short copy / store helpers are made of; an instruction it does not know raises Unknown (a test has to
fail then, not to skip). It is there to see what the COMPILER made of a helper: a helper that breaks a C++ rule may read right
and still be compiled into something else (port 1291's idea 2913: a pointer in front of its array, the store into it dropped).

  img = Image(elf, objdump)             a linked file (ld -Ttext=... -e 0), all its functions read
  regs = img.run(name, mem, x={0: ..})  mem: dict address -> byte, read and written; returns (X, V) at the return
"""
import re
import struct
import subprocess

M64 = (1 << 64) - 1
WIDTH = {'b': 1, 'h': 2, 's': 4, 'd': 8, 'q': 16}


class Unknown(Exception):
    pass


def operands(s):
    out, depth, cur = [], 0, ''
    for ch in s:
        depth += (ch in '[{') - (ch in ']}')
        if ch == ',' and not depth:
            out.append(cur.strip())
            cur = ''
        else:
            cur += ch
    return out + [cur.strip()] if cur.strip() else out


def signed(v, bits):
    v &= (1 << bits) - 1
    return v - (1 << bits) if v >> (bits - 1) else v


def num(t):
    return int(t.strip().lstrip('#'), 0)


class Image:
    def __init__(self, elf, objdump):
        self.ins, self.sym, self.mem = {}, {}, {}
        text = subprocess.run([objdump, '-d', '-z', '--no-show-raw-insn', elf], capture_output=True, text=True, check=True).stdout
        for line in text.splitlines():
            m = re.match(r'([0-9a-f]+) <(.+)>:$', line)
            if m:
                self.sym[m[2]] = int(m[1], 16)
            m = re.match(r'\s*([0-9a-f]+):\t(\S+)\s*(.*)', line)
            if m:
                self.ins[int(m[1], 16)] = (m[2], operands(re.sub(r'\s*//.*', '', m[3])))
        with open(elf, 'rb') as f:
            d = f.read()
        at, = struct.unpack_from('<Q', d, 40)
        for i in range(struct.unpack_from('<H', d, 60)[0]):   # the sections that are loaded: the constants
            _, kind, flags, addr, off, size = struct.unpack_from('<IIQQQQ', d, at + 64 * i)
            if flags & 2 and kind != 8:
                self.mem.update((addr + k, d[off + k]) for k in range(size))

    def run(self, name, mem, x, sp, limit=5000):
        X, V, self.F = [0xDEAD0000DEAD0000 + i for i in range(32)], [0x5A5A << 64 | i for i in range(32)], [0] * 4
        for r, v in x.items():
            X[r] = v
        X[31], X[30], pc = sp, 0, self.sym[name]
        self.X, self.V, self.M = X, V, mem
        for a, b in self.mem.items():
            mem.setdefault(a, b)
        for _ in range(limit):
            if pc not in self.ins:
                raise Unknown('no instruction at %#x' % pc)
            pc = self.step(pc, *self.ins[pc])
            if pc is None:
                if X[31] != sp:
                    raise Unknown('the stack pointer is not the same at the return')
                return X, V
        raise Unknown('does not end')

    # memory and registers
    def rd(self, a, n):
        if any(a + i not in self.M for i in range(n)):
            raise Unknown('reads outside its memory at %#x' % a)
        return int.from_bytes(bytes(self.M[a + i] for i in range(n)), 'little')

    def wr(self, a, n, v):
        for i in range(n):
            self.M[a + i] = v >> (8 * i) & 255

    def get(self, r):
        if r[0] == '#':
            return num(r)
        if r in ('xzr', 'wzr'):
            return 0
        if r == 'sp':
            return self.X[31]
        n = int(r[1:])
        return self.X[n] if r[0] == 'x' else self.X[n] & 0xFFFFFFFF if r[0] == 'w' else self.V[n] & ((1 << 8 * WIDTH[r[0]]) - 1)

    def put(self, r, v):
        if r in ('xzr', 'wzr'):
            return
        if r == 'sp':
            self.X[31] = v & M64
        elif r[0] in 'xw':
            self.X[int(r[1:])] = v & (M64 if r[0] == 'x' else 0xFFFFFFFF)
        else:
            self.V[int(r[1:])] = v & ((1 << 8 * WIDTH[r[0]]) - 1)

    def last(self, o, bits):
        """the last operand with its shift or extension"""
        v = self.get(o[0]) & ((1 << bits) - 1)
        if len(o) == 1:
            return v
        k, *n = o[1].split()
        n = num(n[0]) if n else 0
        if k in ('lsl', 'lsr', 'asr'):
            return v << n if k == 'lsl' else v >> n if k == 'lsr' else signed(v, bits) >> n
        w = {'b': 8, 'h': 16, 'w': 32, 'x': 64}[k[3]]
        return (signed(v, w) if k[0] == 's' else v & ((1 << w) - 1)) << n

    def address(self, o):
        """the address, with the base register stepped where the form does"""
        i = operands(o[0].rstrip('!')[1:-1])
        a = self.get(i[0])
        if len(o) > 1:                                         # [x], step
            self.put(i[0], a + self.get(o[1]))
            return a
        if len(i) > 1:
            a = (a + self.last(i[1:], 64)) & M64
        if o[0][-1] == '!':
            self.put(i[0], a)
        return a

    def flags(self, v, bits, c=0, o=0):
        v &= (1 << bits) - 1
        self.F = [v >> (bits - 1), int(v == 0), c, o]
        return v

    def cond(self, c):
        n, z, k, o = self.F
        return bool({'eq': z, 'ne': not z, 'cs': k, 'hs': k, 'cc': not k, 'lo': not k, 'mi': n, 'pl': not n, 'hi': k and not z,
                     'ls': not k or z, 'ge': n == o, 'lt': n != o, 'gt': not z and n == o, 'le': z or n != o}[c])

    # lanes: v3.16b, v3.d[1], {v1.16b, v2.16b}
    def lane(self, t):
        m = re.match(r'\{?v(\d+)\.(\d*)([bhsd])\}?(?:\[(\d+)\])?$', t)
        if not m:
            raise Unknown(t)
        return int(m[1]), int(m[2] or 0), 8 * WIDTH[m[3]], None if m[4] is None else int(m[4])

    def lanes(self, t):
        r, n, w, i = self.lane(t)
        return [self.V[r] >> (w * i) & ((1 << w) - 1)] if i is not None else [self.V[r] >> (w * k) & ((1 << w) - 1) for k in range(n)]

    def fill(self, t, l):
        r, n, w, i = self.lane(t)
        if i is not None:
            self.V[r] = self.V[r] & ~(((1 << w) - 1) << (w * i)) | (l[0] & ((1 << w) - 1)) << (w * i)
        else:
            self.V[r] = sum((x & ((1 << w) - 1)) << (w * k) for k, x in enumerate(l))

    def step(self, pc, mn, o):
        nxt = pc + 4
        where = lambda t: int(t.split()[0], 16)
        bits = 64 if o and (o[0][0] == 'x' or o[0] == 'sp') else 32
        if mn in ('nop', 'prfm', 'bti', 'dmb', 'dsb', 'isb'):
            return nxt
        if mn == 'ret':                                        # x30 is 0 at the start: the return out of the run
            return self.X[30] or None
        if mn in ('b', 'bl'):
            self.X[30] = nxt if mn == 'bl' else self.X[30]
            return where(o[0])
        if mn in ('br', 'blr'):
            t = self.get(o[0])
            self.X[30] = nxt if mn == 'blr' else self.X[30]
            return t
        if mn[:2] == 'b.':
            return where(o[0]) if self.cond(mn[2:]) else nxt
        if mn in ('cbz', 'cbnz'):
            return where(o[1]) if (self.get(o[0]) == 0) == (mn == 'cbz') else nxt
        if mn in ('tbz', 'tbnz'):
            return where(o[2]) if (self.get(o[0]) >> num(o[1]) & 1) == (mn == 'tbnz') else nxt
        if o[0][0] == '{' or re.match(r'v\d+\.', o[0]) or len(o) > 1 and re.match(r'v\d+\.', o[1]):
            self.vector(mn, o)
            return nxt
        if mn in ('stxr', 'stlxr'):                            # one core: the exclusive store always succeeds
            self.wr(self.address(o[2:]), 8 if o[1][0] == 'x' else 4, self.get(o[1]))
            self.put(o[0], 0)
            return nxt
        mn = {'ldxr': 'ldr', 'ldaxr': 'ldr', 'ldar': 'ldr', 'stlr': 'str'}.get(mn, mn)
        m = re.match(r'(ld|st)u?r(s?)([bhw]?)$', mn)
        if m:
            n = {'b': 1, 'h': 2, 'w': 4}.get(m[3]) or (bits // 8 if o[0][0] in 'xw' else WIDTH[o[0][0]])
            v = self.get(o[0])
            a = self.address(o[1:])
            if m[1] == 'st':
                self.wr(a, n, v)
            else:
                self.put(o[0], signed(self.rd(a, n), 8 * n) if m[2] else self.rd(a, n))
            return nxt
        if mn in ('ldp', 'stp'):
            n = bits // 8 if o[0][0] in 'xw' else WIDTH[o[0][0]]
            v = [self.get(t) for t in o[:2]]
            a = self.address(o[2:])
            for k in (0, 1):
                self.wr(a + n * k, n, v[k]) if mn == 'stp' else self.put(o[k], self.rd(a + n * k, n))
            return nxt
        if mn in ('mov', 'fmov', 'movz'):
            v = self.last(o[1:], 64)
        elif mn == 'movk':
            s = num(o[2].split()[1]) if len(o) > 2 else 0
            v = self.get(o[0]) & ~(0xFFFF << s) | num(o[1]) << s
        elif mn == 'movn':
            v = ~self.last(o[1:], 64)
        elif mn in ('adr', 'adrp'):
            v = where(o[1])
        elif mn in ('cmp', 'cmn', 'subs', 'adds', 'negs'):
            z = 'xzr' if bits == 64 else 'wzr'
            p = o if mn in ('subs', 'adds') else [z] + o if mn != 'negs' else [o[0], z] + o[1:]
            a, b = self.get(p[1]), self.last(p[2:], bits) & ((1 << bits) - 1)
            up = mn in ('cmn', 'adds')
            r = (a + b if up else a - b) & ((1 << bits) - 1)
            over = (~(a ^ b) if up else a ^ b) & (a ^ r)
            v = self.flags(r, bits, int(a + b > r if up else a >= b), over >> (bits - 1) & 1)
            o = p
        elif mn in ('ccmp', 'ccmn'):
            if self.cond(o[3]):
                a, b = self.get(o[0]), self.get(o[1]) & ((1 << bits) - 1)
                up = mn == 'ccmn'
                r = (a + b if up else a - b) & ((1 << bits) - 1)
                over = (~(a ^ b) if up else a ^ b) & (a ^ r)
                self.flags(r, bits, int(a + b > r if up else a >= b), over >> (bits - 1) & 1)
            else:
                self.F = [num(o[2]) >> k & 1 for k in (3, 2, 1, 0)]
            return nxt
        elif mn in ('add', 'sub', 'neg'):
            p = o if mn != 'neg' else [o[0], 'xzr'] + o[1:]
            v = self.get(p[1]) + self.last(p[2:], bits) * (1 if mn == 'add' else -1)
        elif mn in ('and', 'ands', 'tst', 'orr', 'eor', 'bic', 'orn', 'mvn'):
            p = ['xzr'] + o if mn == 'tst' else [o[0], 'xzr'] + o[1:] if mn == 'mvn' else o
            a, b = self.get(p[1]), self.last(p[2:], bits)
            v = {'and': a & b, 'ands': a & b, 'tst': a & b, 'orr': a | b, 'eor': a ^ b, 'bic': a & ~b, 'orn': a | ~b, 'mvn': ~b}[mn]
            if mn in ('ands', 'tst'):
                v = self.flags(v, bits)
            o = p
        elif mn in ('shl', 'ushr') and o[0][0] == 'd':
            v = self.get(o[1]) << num(o[2]) if mn == 'shl' else self.get(o[1]) >> num(o[2])
        elif mn in ('lsl', 'lsr', 'asr'):
            a, s = self.get(o[1]), self.get(o[2]) & (bits - 1)
            v = a << s if mn == 'lsl' else a >> s if mn == 'lsr' else signed(a, bits) >> s
        elif mn in ('ubfx', 'sbfx', 'ubfiz', 'sbfiz', 'bfi', 'bfxil'):
            a, l, n = self.get(o[1]), num(o[2]), num(o[3])
            f = lambda x: signed(x, n) if mn[0] == 's' else x & ((1 << n) - 1)
            v = f(a >> l) if mn[-1] == 'x' else f(a) << l
            if mn in ('bfi', 'bfxil'):
                s = l if mn == 'bfi' else 0
                v = self.get(o[0]) & ~(((1 << n) - 1) << s) | (a if mn == 'bfi' else a >> l) % (1 << n) << s
        elif mn in ('uxtb', 'uxth', 'uxtw', 'sxtb', 'sxth', 'sxtw'):
            v = self.last([o[1], mn], 64)
        elif mn in ('csel', 'csinc', 'csinv', 'csneg'):
            b = self.get(o[2])
            v = self.get(o[1]) if self.cond(o[3]) else {'csel': b, 'csinc': b + 1, 'csinv': ~b, 'csneg': -b}[mn]
        elif mn in ('clz', 'rbit'):
            a = self.get(o[1])
            v = bits - a.bit_length() if mn == 'clz' else int(format(a, '0%db' % bits)[::-1], 2)
        elif mn == 'fcvt' and o[0][0] == 'd' and o[1][0] == 's':   # flushes denormals to zero, as the game threads' FPCR does
            a = self.get(o[1])
            a = a if a >> 23 & 255 else a & 1 << 31
            v = struct.unpack('<Q', struct.pack('<d', struct.unpack('<f', struct.pack('<I', a))[0]))[0]
        elif mn in ('fcmp', 'fcmpe') and o[0][0] in 'ds':
            f = lambda t: struct.unpack('<d', struct.pack('<Q', self.get(t)))[0] if t[0] == 'd' else \
                struct.unpack('<f', struct.pack('<I', self.get(t) if self.get(t) >> 23 & 255 else 0))[0] if t[0] == 's' else float(t.lstrip('#'))
            a, b = f(o[0]), f(o[1])
            self.F = [0, 0, 1, 1] if a != a or b != b else [int(a < b), int(a == b), int(a >= b), 0]
            return nxt
        elif mn == 'cset':
            v = int(self.cond(o[1]))
        elif mn in ('rev', 'rev16', 'rev32'):
            u, b = (bits if mn == 'rev' else int(mn[3:])) // 8, self.get(o[1]).to_bytes(bits // 8, 'little')
            v = int.from_bytes(b''.join(b[i:i + u][::-1] for i in range(0, len(b), u)), 'little')
        else:
            raise Unknown(mn + ' ' + ', '.join(o))
        self.put(o[0], v)
        return nxt

    def vector(self, mn, o):
        m = re.match(r'(ld|st)1(r?)$', mn)
        if m:                                                  # {v0.16b, v1.16b}, {v0.16b-v1.16b} or {v0.d}[1]
            one = re.match(r'\{(v\d+\.[bhsd])\}(\[\d+\])$', o[0])
            if '-' in o[0]:
                raise Unknown(mn + ' ' + ', '.join(o))
            regs = [one[1] + one[2]] if one else [t.strip() for t in o[0].strip('{}').split(',')]
            a = self.address(o[1:])
            for t in regs:
                w = self.lane(t)[2] // 8
                n = 1 if one else self.lane(t)[1]
                if m[1] == 'st':
                    for k, v in enumerate(self.lanes(t)):
                        self.wr(a + w * k, w, v)
                else:
                    self.fill(t, [self.rd(a + (0 if m[2] else w * k), w) for k in range(n)])
                a += w * n
            return
        bad = Unknown(mn + ' ' + ', '.join(o))
        if o[0][0] != 'v':                                     # a lane into a register
            if mn not in ('mov', 'umov', 'smov', 'dup', 'fmov') or self.lane(o[1])[3] is None:
                raise bad
            v = self.lanes(o[1])[0]
            self.put(o[0], signed(v, self.lane(o[1])[2]) if mn == 'smov' else v)
            return
        _, n, w, i = self.lane(o[0])
        if mn in ('movi', 'mvni') and o[1][0] == '#':
            v = num(o[1]) << (num(o[2].split()[1]) if len(o) > 2 else 0)
            self.fill(o[0], [v if mn == 'movi' else ~v] * n)
        elif mn in ('mov', 'dup', 'ins', 'fmov'):
            l = self.lanes(o[1]) if o[1][0] == 'v' else [self.get(o[1])]
            self.fill(o[0], l * n if len(l) == 1 and i is None else l)
        elif mn in ('and', 'orr', 'eor', 'bic', 'add', 'sub') and o[-1][0] == 'v':
            f = {'and': lambda a, b: a & b, 'orr': lambda a, b: a | b, 'eor': lambda a, b: a ^ b, 'bic': lambda a, b: a & ~b,
                 'add': lambda a, b: a + b, 'sub': lambda a, b: a - b}[mn]
            self.fill(o[0], [f(a, b) for a, b in zip(self.lanes(o[1]), self.lanes(o[2]))])
        elif mn in ('shl', 'ushr'):
            self.fill(o[0], [a << num(o[2]) if mn == 'shl' else a >> num(o[2]) for a in self.lanes(o[1])])
        elif mn in ('rev64', 'rev32', 'rev16'):
            u, l = int(mn[3:]) // w, self.lanes(o[1])
            self.fill(o[0], [x for k in range(0, n, u) for x in l[k:k + u][::-1]])
        elif mn == 'ext':
            self.fill(o[0], (self.lanes(o[1]) + self.lanes(o[2]))[num(o[3]):][:n])
        elif mn == 'tbl':                                      # {v0.16b}, {v0.16b, v1.16b} or {v0.16b-v1.16b}
            r = re.match(r'\{v(\d+)\.16b-v(\d+)\.16b\}$', o[1])
            r = ['v%d.16b' % (k % 32) for k in range(int(r[1]), int(r[2]) + (32 if int(r[2]) < int(r[1]) else 0) + 1)] if r else o[1].strip('{}').split(',')
            t = [x for k in r for x in self.lanes(k.strip())]
            self.fill(o[0], [t[k] if k < len(t) else 0 for k in self.lanes(o[2])])
        elif mn in ('zip1', 'zip2', 'uzp1', 'uzp2'):
            a, b, k = self.lanes(o[1]), self.lanes(o[2]), int(mn[3]) - 1
            self.fill(o[0], [x for p in zip(a, b) for x in p][k * n:][:n] if mn[0] == 'z' else (a + b)[k::2])
        else:
            raise bad
