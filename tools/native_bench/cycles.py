"""tabletennis-nx (2026-12-26, in the bench since 2026-12-29): how many Cortex-A57 cycles a recorded call takes in the native and in the machine copy.

It runs the Switch's own instructions of both on the recorded calls (a small interpreter of A64 in Python) and gives llvm-mca what was really
executed, in that order: the path real calls take, loops as often as they go round, no passes to guess. Memory is as fast as the first cache.

  python tools/native_bench/cycles.py ID [captures|captures2 ..] [--programs COPIES.elf SHIPPED.elf] [--each] [--only 000,014] [--functions] [--without NAME,NAME] [--dump 000 copy|native] [--calls N] [--limit INSTRUCTIONS]

The copy is the one of bench.json's copy_elf. The renderer's functions are free stand-ins for both, as in hooks.cpp. Every other game function that is
called runs from that ELF and is counted for both (--without leaves those named out). The guest's pages after both runs are compared as well: a
check of the interpreter, not of the native (`check` does that). The second line of the sum is the function itself: every function that ran the same
number of instructions in both is left out of both.
--programs: two whole programs in place of the copy and native.o: `sub_ID` as each has it, with all it calls (for a native that is no n_ID.h: the first
built with that native taken out, the second as shipped)."""
import atexit, bisect, collections, glob, math, os, re, struct, subprocess, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import nb  # noqa: E402
ROOT = nb.ROOT

BASE = 0x20_0000_0000
CTX = 0x30_0000_0000
STACK = 0x31_0000_0000
RING = 0x32_0000_0000
TLS = 0x33_0000_0000        # the thread's own variables, and behind them what `new` gives out: both stay from call to call
HEAP = TLS + 0x100000
RET = 0x33_0000_0000
NATIVE = 0x540_0000
M64 = (1 << 64) - 1
_syms = None
def symbols():
    global _syms
    if _syms is None:
        _syms = sorted((a, z, n) for a, z, n in nb.symbols(nb.COPY_ELF))
    return _syms

class Code:
    def __init__(self):
        self.ins = {}
        self.name = {}
    def add(self, path, rng):
        cmd = [nb.A64 + 'objdump.exe', '-d', '-C', '--no-show-raw-insn', f'--start-address={rng[0]:#x}', f'--stop-address={rng[1]:#x}', path]
        for l in subprocess.run(cmd, capture_output=True, text=True).stdout.splitlines():
            m = re.match(r'^\s+([0-9a-f]+):\t(.*)', l)
            if m:
                t = re.sub(r'\s*//.*', '', m.group(2))
                t = re.sub(r'\s*<[^\[]*$', '', t).strip()
                self.ins[int(m.group(1), 16)] = t
    def at(self, pc):
        if pc not in self.ins:
            s = symbols(); i = bisect.bisect_right(s, (pc, 1 << 62, '')) - 1
            a, z, n = s[i]
            if not (a <= pc < a + z): raise Exception(f'no code at {pc:#x}')
            self.name[a] = n
            self.add(nb.COPY_ELF, (a, a + z))
        return self.ins[pc]
CODE = Code()

class Elf:
    def __init__(self, path):
        self.b = open(path, 'rb').read()
        b = self.b
        phoff, = struct.unpack_from('<Q', b, 32); n, = struct.unpack_from('<H', b, 56)
        self.seg = []
        for i in range(n):
            t, fl, off, va, pa, fsz, msz, al = struct.unpack_from('<IIQQQQQQ', b, phoff + 56 * i)
            if t == 1: self.seg.append((va, off, fsz, msz))
        # relative relocations (PIE): applied when a page is read
        self.rel = collections.defaultdict(list)
        dyn = {}
        for i in range(n):
            t, fl, off, va, pa, fsz, msz, al = struct.unpack_from('<IIQQQQQQ', b, phoff + 56 * i)
            if t == 2:
                for o in range(off, off + fsz, 16):
                    k, v = struct.unpack_from('<qQ', b, o); dyn.setdefault(k, v)
        if 7 in dyn:
            o = self.off(dyn[7])
            for k in range(dyn[8] // 24):
                a, inf, add = struct.unpack_from('<QQq', b, o + 24 * k)
                if inf & 0xFFFFFFFF == 1027: self.rel[a >> 12].append((a & 4095, add))
    def off(self, va):
        for s, off, fsz, msz in self.seg:
            if s <= va < s + fsz: return off + va - s
    def page(self, idx):
        a = idx << 12; out = bytearray(4096); hit = False
        for va, off, fsz, msz in self.seg:
            s, e = max(a, va), min(a + 4096, va + msz)
            if s >= e: continue
            hit = True
            f = min(e, va + fsz)
            if f > s: out[s - a:f - a] = self.b[off + s - va:off + f - va]
        for o, v in self.rel.get(idx, ()): struct.pack_into('<Q', out, o, v)
        return out if hit else None
ELF = Elf(nb.COPY_ELF)

class Fault(Exception): pass

class Mem:
    def __init__(self): self.p = {}
    def pg(self, a):
        i = a >> 12
        p = self.p.get(i)
        if p is None:
            if i in WARM: p = bytearray(WARM[i])
            elif BASE + TABLE <= a < BASE + TABLE + 2 * TCODE:
                p = bytearray(4096)
                for o in range(0, 4096, 8): struct.pack_into('<Q', p, o, ADDR_OF.get(CODE_BASE + ((i << 12) - BASE + o - TABLE) // 2, 0))
            elif a < 0x10_0000_0000: p = (NELF.page(i) if NELF and a >= NATIVE else None) or ELF.page(i)
            elif STACK <= a < STACK + 0x100000 or RING <= a < RING + 0x100000 or TLS <= a < HEAP + 0x1000000: p = bytearray(4096)
            elif BASE <= a < BASE + 0x100000: p = bytearray(4096)      # store cards: all zero, as most are
            if p is None and PROGRAMS and BASE + 0x100000 <= a < BASE + (1 << 32) and any(k in self.p for k in range(i - 64, i + 64)):
                p = bytearray(4096); MISSING.add(a - BASE & 0xFFFFF000)       # the native goes where the original did not: next to what is recorded
            if p is None: raise Fault(f'{a:#x} (guest {a - BASE & 0xFFFFFFFF:08X})')
            self.p[i] = p
        return p
    def r(self, a, n):
        a &= M64; o = a & 4095
        if o + n <= 4096: return int.from_bytes(self.pg(a)[o:o + n], 'little')
        return int.from_bytes(bytes(self.r(a + k, 1) for k in range(n)), 'little')
    def w(self, a, n, v):
        a &= M64; o = a & 4095; d = (v & ((1 << 8 * n) - 1)).to_bytes(n, 'little')
        if o + n <= 4096: self.pg(a)[o:o + n] = d
        else:
            for k in range(n): self.w(a + k, 1, d[k])
def places():
    """where the game's function table stands, how much code it covers and where the code starts: the generated header says it (bench.json's `pch`)"""
    s = open(f"{ROOT}/{nb.CONFIG.get('pch', 'app/generated/renut_pch.h')}", encoding='utf-8', errors='replace').read()
    at = {k: int(v, 16) for k, v in re.findall(r'^#define REX_(IMAGE_BASE|IMAGE_SIZE|CODE_BASE|CODE_SIZE) (0x[0-9A-Fa-f]+)', s, re.M)}
    return at['IMAGE_BASE'] + at['IMAGE_SIZE'], at['CODE_SIZE'] + 0x10000, at['CODE_BASE']
TABLE, TCODE, CODE_BASE = places()
LR0 = 256   # where lr stood then, and r2 stands now (behind r31)
WARM, ADDR_OF = {}, {}      # the call sites' words once filled
MISSING = set()             # guest pages in no recording, read as zeros
NELF = None
OK = set()

def sx(v, b): v &= (1 << b) - 1; return v - (1 << b) if v >> (b - 1) else v
def num(s):
    s = s.strip().lstrip('#')
    return int(s, 0)

def option(name, other): return int(sys.argv[sys.argv.index(name) + 1]) if name in sys.argv else other

# The renderer's functions that hooks.cpp stands in for, by this game's addresses (bench.json's `hooks` = "": none; `hook` below knows Table Tennis').
HOOKS_CPP = nb.CONFIG.get('hooks', 'tools/native_bench/hooks.cpp')  # no key: the default (tabletennis-nx, 2026-12-29: it was a KeyError)
HOOKS_CPP = HOOKS_CPP and ROOT + '/' + HOOKS_CPP
HOOKS = set(int(x, 16) for x in re.findall(r'^HOOK\((\w{8})\)', open(HOOKS_CPP, encoding='utf-8').read(), re.M)) if HOOKS_CPP else set()

ARGS = {}
for l in open(HOOKS_CPP, encoding='utf-8') if HOOKS_CPP else ():
    m = re.match(r'HOOK\((\w{8})\)(.*)', l)
    if m: ARGS[int(m.group(1), 16)] = sorted({int(x) for x in re.findall(r'ctx\.r(\d+)\.u32', m.group(2))} or {3})

def fused(a, b, c, z):
    """a * b + c with one rounding"""
    try: return math.fma(a, b, c) if z == 8 else a * b + c      # (single: the product is exact in double)
    except (ValueError, OverflowError): return a * b + c
def recip(x):
    """FRECPE of a single's bits: the architecture's table of eight bits"""
    sign, e, f = x & 0x80000000, x >> 23 & 255, x & 0x7FFFFF
    if e == 255: return x | 0x400000 if f else sign
    if e == 0: return sign | 0x7F800000
    a = (0x100 | f >> 15) * 2 + 1; r = ((1 << 19) // a + 1) // 2; x = 253 - e
    return sign | x << 23 | (r & 255) << 15 if x > 0 else sign
def rsqrt(x):
    """FRSQRTE of a single's bits"""
    sign, e, f = x & 0x80000000, x >> 23 & 255, x & 0x7FFFFF
    if e == 255 and f: return x | 0x400000
    if e == 0: return sign | 0x7F800000
    if sign: return 0x7FC00000
    if e == 255: return 0
    a = (0x100 | f >> 15) if not e & 1 else (0x80 | f >> 16)
    a = a * 2 + 1 if a < 256 else (a >> 1 << 1) + 1 << 1
    b = 512
    while a * (b + 1) * (b + 1) < 1 << 28: b += 1
    return (380 - e) // 2 << 23 | ((b + 1) // 2 & 255) << 15
def whole(v, how, bits, signed=True):
    """a float as an integer, as FCVT*S / *U give it"""
    if v != v: return 0
    lo, hi = (-(1 << bits - 1), (1 << bits - 1) - 1) if signed else (0, (1 << bits) - 1)
    if v in (math.inf, -math.inf): return hi if v > 0 else lo
    r = math.trunc(v) if how == 'z' else math.floor(v) if how == 'm' else math.ceil(v) if how == 'p' else round(v)
    return max(lo, min(hi, r))

DECODED = {}
def decode(t):
    """the operation and its operands; an address with its post-index is one operand"""
    op, _, rest = t.partition('\t'); op = op.strip()
    if ' ' in op: op, _, rest = t.partition(' ')
    a = []; depth = 0; cur = ''
    for ch in rest:
        if ch in '[{': depth += 1
        if ch in ']}': depth -= 1
        if ch == ',' and depth == 0: a.append(cur.strip()); cur = ''
        else: cur += ch
    if cur.strip(): a.append(cur.strip())
    if len(a) > 1 and re.match(r'#|x\d+$', a[-1]) and a[-2].startswith('['): a[-2:] = [a[-2] + ', ' + a[-1]]
    return op, a

class Cpu:
    def __init__(self, mem, ids):
        self.m = mem; self.x = [0] * 32; self.v = [0] * 32; self.sp = STACK + 0x80000; self.n = self.z = self.c = self.vf = 0
        self.trace = []; self.calls = []; self.ids = ids; self.taken = 0; self.indirect = 0; self.count = collections.Counter()
        self.lines = {}; self.host = collections.Counter()
        self.first = []
    # registers
    def g(self, r):
        r = r.strip()
        if r in ('xzr', 'wzr'): return 0
        if r == 'sp': return self.sp
        if r[0] == 'w': return self.x[int(r[1:])] & 0xFFFFFFFF
        if r[0] == 'x': return self.x[int(r[1:])]
        if r[0] in 'qdshb' : return self.v[int(r[1:])] & ((1 << {'q': 128, 'd': 64, 's': 32, 'h': 16, 'b': 8}[r[0]]) - 1)
        if r.endswith('.d[1]'): return self.v[int(r[1:-5])] >> 64      # (fmov x0, v1.d[1], the vector's upper half)
        raise Exception('reg ' + r)
    def s(self, r, v):
        r = r.strip()
        if r in ('xzr', 'wzr'): return
        if r == 'sp': self.sp = v & M64; return
        if r[0] == 'w': self.x[int(r[1:])] = v & 0xFFFFFFFF; return
        if r[0] == 'x': self.x[int(r[1:])] = v & M64; return
        if r.endswith('.d[1]'): i = int(r[1:-5]); self.v[i] = self.v[i] & M64 | (v & M64) << 64; return
        self.v[int(r[1:])] = v & ((1 << {'q': 128, 'd': 64, 's': 32, 'h': 16, 'b': 8}[r[0]]) - 1)
    def size(self, r): return {'x': 8, 'w': 4, 'q': 16, 'd': 8, 's': 4, 'h': 2, 'b': 1}[r[0]] if r not in ('sp',) else 8
    def op2(self, args, bits):
        """the last operand with its shift or extension"""
        a = args[0]
        v = num(a) if a.startswith('#') else self.g(a)
        if len(args) > 1:
            t = args[1].split(); k = num(t[1]) if len(t) > 1 else 0
            if t[0] == 'lsl': v <<= k
            elif t[0] == 'lsr': v >>= k
            elif t[0] == 'asr': v = sx(v, bits) >> k
            elif t[0] == 'ror': v = (v >> k) | (v << (bits - k))
            elif t[0] in ('uxtw', 'uxtb', 'uxth', 'uxtx'): v = (v & {'uxtw': 0xFFFFFFFF, 'uxtb': 255, 'uxth': 65535, 'uxtx': M64}[t[0]]) << k
            elif t[0] in ('sxtw', 'sxtb', 'sxth'): v = sx(v, {'sxtw': 32, 'sxtb': 8, 'sxth': 16}[t[0]]) << k
            else: raise Exception(args)
        return v & ((1 << bits) - 1)
    def cond(self, c):
        n, z, cc, v = self.n, self.z, self.c, self.vf
        r = {'eq': z, 'ne': not z, 'cs': cc, 'hs': cc, 'cc': not cc, 'lo': not cc, 'mi': n, 'pl': not n, 'vs': v, 'vc': not v, 'hi': cc and not z,
             'ls': not (cc and not z), 'ge': n == v, 'lt': n != v, 'gt': (not z) and n == v, 'le': z or n != v, 'al': True, 'any': not z, 'none': z, 'last': 0}[c]
        return bool(r)
    def addflags(self, a, b, c, bits):
        m = (1 << bits) - 1; r = (a & m) + (b & m) + c; u = r & m
        self.n = u >> (bits - 1); self.z = int(u == 0); self.c = int(r > m); self.vf = int(sx(a, bits) + sx(b, bits) + c != sx(u, bits))
        return u
    def logic(self, u, bits): self.n = u >> (bits - 1) & 1; self.z = int(u == 0); self.c = self.vf = 0
    def addr(self, s):
        """an address operand: [x, ...], [x, #]!, [x], #, [x], x  -> address, writes the base back"""
        m = re.match(r'\[([^\]]*)\](!?)(?:, (#.*|x\d+))?$', s)
        p = [t.strip() for t in m.group(1).split(',')]
        b = self.g(p[0]); a = b
        if len(p) > 1: a = (b + (num(p[1]) if p[1].startswith('#') else self.op2(p[1:], 64))) & M64
        if m.group(2): self.s(p[0], a)
        if m.group(3): self.s(p[0], b + (num(m.group(3)) if m.group(3)[0] == '#' else self.g(m.group(3))) & M64)
        if BASE <= a < BASE + (1 << 32): self.touch(a)
        return a
    def touch(self, a):
        l = a >> 6
        if l not in self.lines: self.lines[l] = len(self.trace)
    def lanes(self, r):
        m = re.match(r'v(\d+)\.(\d*)([bhsd])(?:\[(\d+)\])?$', r.strip())
        i, n, t, k = int(m.group(1)), m.group(2), m.group(3), m.group(4)
        return i, int(n) if n else None, {'b': 8, 'h': 16, 's': 32, 'd': 64}[t], None if k is None else int(k)
    def getv(self, r):
        i, n, b, k = self.lanes(r); v = self.v[i]
        if k is not None: return (v >> (b * k)) & ((1 << b) - 1)
        return [(v >> (b * j)) & ((1 << b) - 1) for j in range(n)]
    def setv(self, r, l):
        i, n, b, k = self.lanes(r)
        self.v[i] = sum((x & ((1 << b) - 1)) << (b * j) for j, x in enumerate(l))
    def guest(self, k): return self.m.r(CTX + k, 8)
    def hook(self, ea):
        R = lambda i: self.m.r(CTX + (24 if i == 3 else 8 * i), 4)
        r = [R(i) for i in range(3, 10)]
        ld = lambda a: int.from_bytes(self.m.r(BASE + a, 4).to_bytes(4, 'little'), 'big')
        def st(a, v): self.m.w(BASE + a, 4, int.from_bytes((v & 0xFFFFFFFF).to_bytes(4, 'big'), 'little'))
        self.calls.append((hex(ea), *[hex(R(i)) for i in ARGS[ea]]))
        if ea in (0x823581D0, 0x82358288):
            n = ld(r[0] + 4) - 1; st(r[0] + 4, n); self.m.w(CTX + 24, 8, n & 0xFFFFFFFF)
        elif ea == 0x82358430: st(r[0] + 12944, r[1])
        elif ea in (0x8235BE60, 0x8235BF58): self.m.w(CTX + 24, 8, 0)
        # what a real call does to the caller's registers
        for i in range(0, 18): self.x[i] = 0xDEAD0000 + i
        for i in list(range(0, 8)) + list(range(16, 32)): self.v[i] = 0
    def run(self, pc, limit=None):
        limit = limit or option('--limit', 1500000)
        self.x[30] = RET
        T = self.trace; before = pc; kept = []       # x27 holds the registers' address in the copies, not in a native built alone
        while pc != RET:
            if pc >= NATIVE and pc < BASE:
                if kept and pc == kept[-1][0]: self.x[27] = kept.pop()[1]
            elif before >= NATIVE and before < BASE and pc != RET: kept.append((self.x[30], self.x[27])); self.x[27] = CTX
            before = pc
            if len(T) > limit: raise Exception('too long')
            ea = self.ids.get(pc)
            if ea in HOOKS:
                self.hook(ea); pc = self.x[30]
                continue
            if pc < NATIVE and pc not in OK:
                w = where_of(pc)
                if pc == READ_TP: T.append((pc, 'mrs\tx0, TPIDR_EL0')); self.x[0] = TLS; pc = self.x[30]; continue
                if w == 'operator new':
                    at = (self.m.r(HEAP, 8) or HEAP + 4096); self.m.w(HEAP, 8, at + self.x[0] + 4095 & -4096); self.host[w] += 1
                    for i in range(1, 18): self.x[i] = 0
                    self.x[0] = at; pc = self.x[30]; continue
                if ea is None and not re.match(r'(__imp__)?sub_|void banjo::hot::n_\w+::f_sub_|Rex[A-Z]|rex_|ReadZva|rex::ppc|(\w+ )?banjo::hand::(?!Init|tt::(?!Call_))|([\w:&* ]+ )?tt::native::|(\w+ )?banjo::hot::Card', w):
                    if w in ('memcpy', 'memmove', 'memset'):         # done, at a round price
                        d, q, n = self.x[0], self.x[1], self.x[2]
                        b = [self.m.r(q + i, 1) for i in range(n)] if w != 'memset' else [q & 255] * n
                        for i, v in enumerate(b): self.m.w(d + i, 1, v)
                        for i in range(n // 32 + 1): T.extend([(pc, 'ldp\tq0, q1, [x1], #32')] * (w != 'memset') + [(pc, 'stp\tq0, q1, [x0], #32'), (pc, 'subs\tx2, x2, #0x20')])
                        T.extend([(pc, 'add\tx3, x3, #0x1')] * 8)
                        self.host[w] += 1; pc = self.x[30]; continue
                    self.calls.append((w,)); self.host[w] += 1        # the emulator's own code: a free stand-in
                    for i in range(0, 18): self.x[i] = 0
                    for i in list(range(0, 8)) + list(range(16, 32)): self.v[i] = 0
                    pc = self.x[30]; continue
                CODE.at(pc); s0 = symbols(); i = bisect.bisect_right(s0, (pc, 1 << 62, '')) - 1
                OK.update(range(s0[i][0], s0[i][0] + s0[i][1], 4))
            t = CODE.at(pc)
            T.append((pc, t))
            pc = self.step(pc, t)
        return
    def enter(self, ea):
        if ea in HOOKS:
            self.hook(ea); return self.x[30]
        if ea in self.addr_of: return self.addr_of[ea]
        raise Exception(f'indirect to {ea:08X}')
    def step(self, pc, t):
        d = DECODED.get(t)
        if d is None: d = DECODED[t] = decode(t)
        op, a = d[0], d[1]
        nx = pc + 4
        g, s, M = self.g, self.s, self.m
        def tgt(x): return int(x.split()[0], 16)
        if op == 'b': return tgt(a[0])
        if op.startswith('b.'): return tgt(a[0]) if self.cond(op[2:]) else nx
        if op == 'cbz': return tgt(a[1]) if g(a[0]) == 0 else nx
        if op == 'cbnz': return tgt(a[1]) if g(a[0]) != 0 else nx
        if op == 'tbz': return tgt(a[2]) if not g(a[0]) >> num(a[1]) & 1 else nx
        if op == 'tbnz': return tgt(a[2]) if g(a[0]) >> num(a[1]) & 1 else nx
        if op == 'bl': self.x[30] = nx; return tgt(a[0])
        if op == 'blr': r = g(a[0]); self.x[30] = nx; self.indirect += 1; return r
        if op == 'br': self.indirect += 1; return g(a[0])
        if op == 'ret': return self.x[30]
        if op in ('nop', 'prfm', 'dmb', 'prfum', 'isb'): return nx
        if op == 'dc':
            p = g(a[1]) & ~63; M.w(p, 64, 0); self.touch(p); return nx
        vec = a and re.match(r'v\d+\.', a[0].lstrip('{'))
        if not vec:
            bits = 32 if a and a[0][0] == 'w' else 64
        if op in ('ldr', 'ldur', 'ldrb', 'ldrh', 'ldrsb', 'ldrsh', 'ldrsw', 'ldurb', 'ldurh', 'ldursw', 'ldursb', 'ldursh', 'ldar', 'ldarb'):
            if not a[1].startswith('['): s(a[0], M.r(tgt(a[1]), self.size(a[0]))); return nx
            n = {'b': 1, 'h': 2, 'w': 4}.get(op.replace('ldur', 'ldr')[-1]) if op not in ('ldr', 'ldur', 'ldar') else self.size(a[0])
            v = M.r(self.addr(a[1]), n)
            if 's' in op[3:]: v = sx(v, 8 * n)
            s(a[0], v); return nx
        if op in ('str', 'stur', 'strb', 'strh', 'sturb', 'sturh', 'stlr', 'stlrb'):
            n = {'b': 1, 'h': 2}.get(op[-1]) if op not in ('str', 'stur', 'stlr') else self.size(a[0])
            v = g(a[0]); M.w(self.addr(a[1]), n, v); return nx
        if op in ('ldp', 'ldpsw', 'ldnp'):
            n = 4 if op == 'ldpsw' else self.size(a[0]); p = self.addr(a[2]); u, v = M.r(p, n), M.r(p + n, n)
            if op == 'ldpsw': u, v = sx(u, 32), sx(v, 32)
            s(a[0], u); s(a[1], v); return nx
        if op in ('stp', 'stnp'):
            n = self.size(a[0]); u, v = g(a[0]), g(a[1]); p = self.addr(a[2]); M.w(p, n, u); M.w(p + n, n, v); return nx
        if vec: self.vector(op, a); return nx
        if op == 'mov':
            s(a[0], num(a[1]) if a[1].startswith('#') else (self.getv(a[1]) if a[1][0] == 'v' else g(a[1]))); return nx
        if op == 'movk':
            k = num(a[2].split()[1]) if len(a) > 2 else 0
            s(a[0], (g(a[0]) & ~(0xFFFF << k)) | (num(a[1]) << k)); return nx
        if op in ('movz', 'movn'):
            k = num(a[2].split()[1]) if len(a) > 2 else 0; v = num(a[1]) << k
            s(a[0], ~v if op == 'movn' else v); return nx
        if op in ('adrp', 'adr'): s(a[0], tgt(a[1])); return nx
        if op in ('add', 'sub'):
            v = self.op2(a[2:], bits); s(a[0], g(a[1]) + v if op == 'add' else g(a[1]) - v); return nx
        if op == 'adds': s(a[0], self.addflags(g(a[1]), self.op2(a[2:], bits), 0, bits)); return nx
        if op == 'subs': s(a[0], self.addflags(g(a[1]), ~self.op2(a[2:], bits), 1, bits)); return nx
        if op == 'cmp': self.addflags(g(a[0]), ~self.op2(a[1:], bits), 1, bits); return nx
        if op == 'cmn': self.addflags(g(a[0]), self.op2(a[1:], bits), 0, bits); return nx
        if op in ('neg', 'negs'):
            v = self.op2(a[1:], bits); s(a[0], -v if op == 'neg' else self.addflags(0, ~v, 1, bits)); return nx
        if op == 'mvn': s(a[0], ~self.op2(a[1:], bits)); return nx
        if op == 'tst': self.logic(g(a[0]) & self.op2(a[1:], bits), bits); return nx
        if op in ('and', 'ands', 'orr', 'eor', 'bic', 'bics', 'orn', 'eon'):
            u, v = g(a[1]), self.op2(a[2:], bits); mk = (1 << bits) - 1
            r = {'and': u & v, 'ands': u & v, 'orr': u | v, 'eor': u ^ v, 'bic': u & ~v, 'bics': u & ~v, 'orn': u | ~v, 'eon': u ^ ~v}[op] & mk
            if op in ('ands', 'bics'): self.logic(r, bits)
            s(a[0], r); return nx
        if op in ('lsl', 'lsr', 'asr', 'ror'):
            u = g(a[1]); k = (num(a[2]) if a[2].startswith('#') else g(a[2])) % bits
            s(a[0], {'lsl': u << k, 'lsr': u >> k, 'asr': sx(u, bits) >> k, 'ror': (u >> k) | (u << (bits - k))}[op]); return nx
        if op in ('ubfx', 'sbfx', 'ubfiz', 'sbfiz', 'bfi', 'bfxil', 'bfc'):
            if op == 'bfc': l, w = num(a[1]), num(a[2]); s(a[0], g(a[0]) & ~(((1 << w) - 1) << l)); return nx
            u, l, w = g(a[1]), num(a[2]), num(a[3]); mk = (1 << w) - 1
            if op == 'ubfx': r = u >> l & mk
            elif op == 'sbfx': r = sx(u >> l, w)
            elif op == 'ubfiz': r = (u & mk) << l
            elif op == 'sbfiz': r = sx(u, w) << l
            elif op == 'bfi': r = (g(a[0]) & ~(mk << l)) | ((u & mk) << l)
            else: r = (g(a[0]) & ~mk) | (u >> l & mk)
            s(a[0], r); return nx
        if op == 'extr': k = num(a[3]); s(a[0], ((g(a[1]) << bits | g(a[2])) >> k)); return nx
        if op in ('uxtb', 'uxth', 'uxtw'): s(a[0], g(a[1]) & {'b': 255, 'h': 65535, 'w': 0xFFFFFFFF}[op[-1]]); return nx
        if op in ('sxtb', 'sxth', 'sxtw'): s(a[0], sx(g(a[1]), {'b': 8, 'h': 16, 'w': 32}[op[-1]])); return nx
        if op == 'rev': n = bits // 8; s(a[0], int.from_bytes(g(a[1]).to_bytes(n, 'little'), 'big')); return nx
        if op in ('rev16', 'rev32'):
            n = bits // 8; b = g(a[1]).to_bytes(n, 'little'); k = 2 if op == 'rev16' else 4
            s(a[0], int.from_bytes(b''.join(b[i:i + k][::-1] for i in range(0, n, k)), 'little')); return nx
        if op == 'clz': s(a[0], bits - g(a[1]).bit_length()); return nx
        if op == 'rbit': s(a[0], int(format(g(a[1]), f'0{bits}b')[::-1], 2)); return nx
        if op in ('csel', 'csinc', 'csinv', 'csneg'):
            u, v = g(a[1]), g(a[2]); v = {'csel': v, 'csinc': v + 1, 'csinv': ~v, 'csneg': -v}[op]; s(a[0], u if self.cond(a[3]) else v); return nx
        if op in ('cset', 'csetm'): s(a[0], (1 if op == 'cset' else -1) if self.cond(a[1]) else 0); return nx
        if op in ('cinc', 'cinv', 'cneg'):
            u = g(a[1]); s(a[0], {'cinc': u + 1, 'cinv': ~u, 'cneg': -u}[op] if self.cond(a[2]) else u); return nx
        if op in ('ccmp', 'ccmn'):
            if self.cond(a[3]):
                v = num(a[1]) if a[1].startswith('#') else g(a[1]); self.addflags(g(a[0]), ~v if op == 'ccmp' else v, 1 if op == 'ccmp' else 0, bits)
            else: f = num(a[2]); self.n, self.z, self.c, self.vf = f >> 3 & 1, f >> 2 & 1, f >> 1 & 1, f & 1
            return nx
        if op == 'mul': s(a[0], g(a[1]) * g(a[2])); return nx
        if op == 'madd': s(a[0], g(a[3]) + g(a[1]) * g(a[2])); return nx
        if op == 'msub': s(a[0], g(a[3]) - g(a[1]) * g(a[2])); return nx
        if op in ('umull', 'smull'): f = (lambda v: sx(v, 32)) if op == 'smull' else (lambda v: v); s(a[0], f(g(a[1])) * f(g(a[2]))); return nx
        if op == 'fmov':
            if a[1].startswith('#'): s(a[0], struct.unpack('<Q', struct.pack('<d', float(a[1][1:])))[0] if a[0][0] == 'd' else struct.unpack('<I', struct.pack('<f', float(a[1][1:])))[0])
            else: s(a[0], g(a[1]))
            return nx
        if op == 'movi': s(a[0], num(a[1])); return nx
        if op == 'fcvt':
            f = lambda r: struct.unpack('<d' if r[0] == 'd' else '<f', g(r).to_bytes(self.size(r), 'little'))[0]
            s(a[0], int.from_bytes(struct.pack('<d' if a[0][0] == 'd' else '<f', f(a[1])), 'little')); return nx
        if op in ('umaxv', 'addv', 'uminv'):
            l = self.getv(a[1]); s(a[0], {'umaxv': max(l), 'uminv': min(l), 'addv': sum(l)}[op]); return nx
        if op in ('mrs', 'msr'):
            if op == 'mrs': s(a[0], 0)
            return nx
        if op in ('smaddl', 'umaddl', 'smsubl', 'umsubl'):
            f = (lambda v: sx(v, 32)) if op[0] == 's' else (lambda v: v); u = f(g(a[1])) * f(g(a[2])); s(a[0], g(a[3]) + (u if 'add' in op else -u)); return nx
        if op in ('udiv', 'sdiv'):
            u, v = g(a[1]), g(a[2])
            if op == 'sdiv': u, v = sx(u, bits), sx(v, bits)
            s(a[0], 0 if not v else abs(u) // abs(v) * (1 if (u < 0) == (v < 0) else -1)); return nx
        if op in ('smulh', 'umulh'): f = (lambda v: sx(v, 64)) if op[0] == 's' else (lambda v: v); s(a[0], f(g(a[1])) * f(g(a[2])) >> 64); return nx
        if op == 'umov' or op == 'smov': s(a[0], self.getv(a[1]) if op == 'umov' else sx(self.getv(a[1]), self.lanes(a[1])[2])); return nx
        if op in ('ldxr', 'ldaxr'): s(a[0], M.r(self.addr(a[1]), self.size(a[0]))); return nx
        if op in ('stxr', 'stlxr'): M.w(self.addr(a[2]), self.size(a[1]), g(a[1])); s(a[0], 0); return nx
        if op in ('clrex', 'yield', 'dsb'): return nx
        if op in ('ushr', 'shl') and a[0][0] == 'd': s(a[0], g(a[1]) >> num(a[2]) if op == 'ushr' else g(a[1]) << num(a[2])); return nx
        if op in ('fmla', 'fmls') and '.' not in a[0]:
            z = self.size(a[0]); f = [self.fl(self.getv(r) if '.' in r else g(r), z) for r in a]; s(a[0], self.fb(fused(-f[1] if op == 'fmls' else f[1], f[2], f[0], z), z)); return nx
        if op in ('fcmgt', 'fcmge', 'fcmeq', 'fcmlt', 'fcmle') and '.' not in a[0]:
            z = self.size(a[0]); u = self.fl(g(a[1]), z); v = 0.0 if a[2].startswith('#') else self.fl(g(a[2]), z)
            s(a[0], -1 if {'fcmgt': u > v, 'fcmge': u >= v, 'fcmeq': u == v, 'fcmlt': u < v, 'fcmle': u <= v}[op] else 0); return nx
        if op[:4] == 'fcvt' and op[4] in 'zmnpa' and op[5:] in ('s', 'u'): s(a[0], whole(self.fl(g(a[1]), self.size(a[1])) * (2.0 ** num(a[2]) if len(a) > 2 else 1), op[4], 8 * self.size(a[0]), op[5] == 's')); return nx
        if op in ('scvtf', 'ucvtf') and '.' not in a[0] and len(a) == 3:
            v = g(a[1]); s(a[0], self.fb((sx(v, 8 * self.size(a[1])) if op[0] == 's' else v) / 2 ** num(a[2]), self.size(a[0]))); return nx
        if op == 'ucvtf' and '.' not in a[0]: s(a[0], self.fb(float(g(a[1])), self.size(a[0]))); return nx
        if op[:5] == 'frint' and '.' not in a[0]:
            z = self.size(a[0]); v = self.fl(g(a[1]), z); how = {'z': 'z', 'm': 'm', 'p': 'p'}.get(op[5], 'n')
            s(a[0], self.fb(v if v != v or abs(v) == math.inf else math.copysign(float(whole(v, how, 1200)), v), z)); return nx
        if op in ('fmul', 'fadd', 'fsub', 'fdiv', 'fnmul', 'fneg', 'fabs', 'fsqrt', 'fmadd', 'fmsub', 'fnmadd', 'fnmsub', 'fmax', 'fmin', 'fmaxnm', 'fminnm', 'fcsel', 'faddp', 'fabd') and '.' not in a[0]:
            z = self.size(a[0])
            if op == 'fcsel': s(a[0], g(a[1]) if self.cond(a[3]) else g(a[2])); return nx
            f = [self.fl(g(r), z) if '.' not in r else None for r in a[1:]]
            if op == 'faddp': u = self.getv(a[1]); f = [self.fl(u[0], z), self.fl(u[1], z)]; op = 'fadd'
            for i, r in enumerate(a[1:]):
                if f[i] is None: f[i] = self.fl(self.getv(r), z)
            if op in ('fneg', 'fabs'):
                b = g(a[1]); m = 1 << (8 * z - 1); s(a[0], b ^ m if op == 'fneg' else b & ~m); return nx
            s(a[0], self.fb(self.arith(op, f, z), z)); return nx
        if op == 'scvtf' and '.' not in a[0]: s(a[0], self.fb(float(sx(g(a[1]), 8 * self.size(a[1]))), self.size(a[0]))); return nx
        if op in ('fccmp', 'fccmpe'):
            if self.cond(a[3]): return self.step(pc, f'fcmp\t{a[0]}, {a[1]}')
            f = num(a[2]); self.n, self.z, self.c, self.vf = f >> 3 & 1, f >> 2 & 1, f >> 1 & 1, f & 1; return nx
        if op in ('fcmp', 'fcmpe'):
            f = lambda r: 0.0 if r.startswith('#') else struct.unpack('<d' if r[0] == 'd' else '<f', g(r).to_bytes(self.size(r), 'little'))[0]
            u, v = f(a[0]), f(a[1])
            self.n, self.z, self.c, self.vf = (0, 0, 1, 1) if u != u or v != v else (0, 1, 1, 0) if u == v else (1, 0, 0, 0) if u < v else (0, 0, 1, 0)
            return nx
        raise Exception(f'{pc:#x}: {t}')
    def fl(self, b, z): return struct.unpack('<d' if z == 8 else '<f', b.to_bytes(z, 'little'))[0]
    def fb(self, v, z):
        if z == 8: return int.from_bytes(struct.pack('<d', v), 'little')
        try: return int.from_bytes(struct.pack('<f', v), 'little')
        except OverflowError: return 0x7F800000 if v > 0 else 0xFF800000
    def arith(self, op, f, z=4):
        a, b, c = (f + [0.0, 0.0])[:3]
        try:
            if op == 'fmul': return a * b
            if op == 'fnmul': return -(a * b)
            if op == 'fadd': return a + b
            if op == 'fsub': return a - b
            if op == 'fabd': return abs(a - b)
            if op == 'fdiv': return a / b if b else (math.nan if a == 0 or a != a else math.copysign(math.inf, a) * math.copysign(1, b))
            if op == 'fsqrt': return a ** 0.5
            if op == 'fmadd': return fused(a, b, c, z)
            if op == 'fmsub': return fused(-a, b, c, z)
            if op == 'fnmadd': return fused(-a, b, -c, z)
            if op == 'fnmsub': return fused(a, b, -c, z)
            if op in ('fmax', 'fmin') and (a != a or b != b): return a if a != a else b
            if op in ('fmaxnm', 'fminnm') and (a != a or b != b): return b if a != a else a
            if op in ('fmax', 'fmaxnm'): return max(a, b) if a != b else (a if math.copysign(1, a) > 0 else b)
            if op in ('fmin', 'fminnm'): return min(a, b) if a != b else (a if math.copysign(1, a) < 0 else b)
            if op == 'fmulx': return math.copysign(2.0, a) * math.copysign(1.0, b) if (a == 0 and abs(b) == math.inf) or (b == 0 and abs(a) == math.inf) else a * b
            if op == 'frecps': return 2.0 if (a == 0 and abs(b) == math.inf) or (b == 0 and abs(a) == math.inf) else fused(-a, b, 2.0, z)
            if op == 'frsqrts': return 1.5 if (a == 0 and abs(b) == math.inf) or (b == 0 and abs(a) == math.inf) else fused(-a, b, 3.0, z) / 2
        except (ZeroDivisionError, ValueError): return float('nan')
        raise Exception(op)
    def vector(self, op, a):
        G, S = self.getv, self.setv
        F = lambda r, z: [self.fl(x, z) for x in G(r)]
        if op in ('frecpe', 'frsqrte'): S(a[0], [(recip if op == 'frecpe' else rsqrt)(x) for x in G(a[1])]); return
        if op == 'fmov' and a[0].endswith('.d[1]'): self.s(a[0], self.g(a[1])); return
        if op == 'fmov': n, b = self.lanes(a[0])[1:3]; S(a[0], [self.fb(float(a[1][1:]), b // 8)] * n); return
        if op in ('xtn', 'uxtl', 'sxtl', 'shrn', 'shll', 'ushll', 'xtn2', 'uxtl2', 'sxtl2', 'shrn2', 'shll2', 'ushll2'):
            u = G(a[1]); b = self.lanes(a[1])[2]; k = num(a[2]) if len(a) > 2 else 0; low = self.v[self.lanes(a[0])[0]] & ((1 << 64) - 1)
            wide = 'l' in op and op[:4] != 'shrn'
            if wide and op.endswith('2'): u = u[len(u) // 2:]
            S(a[0], [(sx(x, b) if op[0] == 's' and op[1] == 'x' else x) << k if wide else x >> k for x in u] if wide or not op.endswith('2') else [low >> (b // 2 * j) for j in range(len(u))] + [x >> k for x in u]); return
        if op in ('shl', 'ushr', 'sshr'):
            b = self.lanes(a[0])[2]; k = num(a[2]); S(a[0], [x << k if op == 'shl' else x >> k if op == 'ushr' else sx(x, b) >> k for x in G(a[1])]); return
        if op in ('ushl', 'sshl'):
            b = self.lanes(a[0])[2]
            S(a[0], [(x << k if k < b else 0) if k >= 0 else (sx(x, b) if op == 'sshl' else x) >> min(-k, 2 * b) for x, k in zip(G(a[1]), (sx(y, 8) for y in G(a[2])))]); return
        if op == 'abs': b = self.lanes(a[0])[2]; S(a[0], [abs(sx(x, b)) for x in G(a[1])]); return
        if op in ('umax', 'umin', 'smax', 'smin'):
            b = self.lanes(a[0])[2]; q = (lambda v: sx(v, b)) if op[0] == 's' else (lambda v: v); f = max if op[1:] == 'max' else min
            S(a[0], [f(q(x), q(y)) for x, y in zip(G(a[1]), G(a[2]))]); return
        if op in ('cmgt', 'cmge', 'cmlt', 'cmle'):
            b = self.lanes(a[0])[2]; mk = (1 << b) - 1; u = G(a[1]); v = [0] * len(u) if a[2].startswith('#') else G(a[2])
            S(a[0], [mk * {'gt': sx(x, b) > sx(y, b), 'ge': sx(x, b) >= sx(y, b), 'lt': sx(x, b) < sx(y, b), 'le': sx(x, b) <= sx(y, b)}[op[2:]] for x, y in zip(u, v)]); return
        if op in ('fcmlt', 'fcmle'): z = self.lanes(a[0])[2] // 8; S(a[0], [-1 if (x < 0 if op == 'fcmlt' else x <= 0) else 0 for x in F(a[1], z)]); return
        if op in ('fcvtl', 'fcvtl2'): u = G(a[1]); u = u[2:] if op == 'fcvtl2' else u[:2]; S(a[0], [self.fb(self.fl(x, 4), 8) for x in u]); return
        if op in ('fcvtn', 'fcvtn2'):
            u = [self.fb(self.fl(x, 8), 4) for x in G(a[1])]; low = self.v[self.lanes(a[0])[0]]; S(a[0], [low, low >> 32] + u if op == 'fcvtn2' else u); return
        if op in ('scvtf', 'ucvtf'): b = self.lanes(a[0])[2]; k = num(a[2]) if len(a) > 2 else 0; S(a[0], [self.fb((sx(x, b) if op[0] == 's' else x) / 2 ** k, b // 8) for x in G(a[1])]); return
        if op[:4] == 'fcvt' and op[4] in 'zmnpa': b = self.lanes(a[0])[2]; k = 2.0 ** num(a[2]) if len(a) > 2 else 1; S(a[0], [whole(x * k, op[4], b, op[5] == 's') for x in F(a[1], b // 8)]); return
        if op == 'fsqrt': z = self.lanes(a[0])[2] // 8; S(a[0], [self.fb(self.arith(op, [x], z), z) for x in F(a[1], z)]); return
        if op in ('fmaxp', 'fminp', 'fmaxnmp', 'fminnmp'):
            z = self.lanes(a[0])[2] // 8; w = F(a[1], z) + F(a[2], z); S(a[0], [self.fb(self.arith(op[:-1], [w[i], w[i + 1]], z), z) for i in range(0, len(w), 2)]); return
        if op == 'ld1r': i, n, b, k = self.lanes(a[0].strip('{}')); S(a[0].strip('{}'), [self.m.r(self.addr(a[1]), b // 8)] * n); return
        if op in ('ld1', 'st1') and re.search(r'\}\[\d+\]$', a[0]):       # one lane
            m = re.match(r'\{v(\d+)\.([bhsd])\}\[(\d+)\]', a[0]); b = {'b': 8, 'h': 16, 's': 32, 'd': 64}[m.group(2)]; r = f'v{m.group(1)}.{m.group(2)}[{m.group(3)}]'; q = self.addr(a[1])
            if op == 'st1': self.m.w(q, b // 8, G(r))
            else: i, k = int(m.group(1)), int(m.group(3)); self.v[i] = (self.v[i] & ~(((1 << b) - 1) << (b * k))) | (self.m.r(q, b // 8) << (b * k))
            return
        if op in ('ld2', 'ld3', 'ld4', 'st2', 'st3', 'st4'):
            m = re.match(r'\{v(\d+)\.(\w+)', a[0]); c = int(op[2]); n = int(re.match(r'\d+', m.group(2)).group()); t = m.group(2).lstrip('0123456789'); b = {'b': 8, 'h': 16, 's': 32, 'd': 64}[t]
            regs = [f'v{(int(m.group(1)) + i) % 32}.{m.group(2)}' for i in range(c)]; q = self.addr(a[1])
            if op[0] == 'l':
                l = [self.m.r(q + b // 8 * i, b // 8) for i in range(c * n)]
                for i, r in enumerate(regs): S(r, l[i::c])
            else:
                for i, r in enumerate(regs):
                    for j, x in enumerate(G(r)): self.m.w(q + b // 8 * (c * j + i), b // 8, x)
            return
        if op in ('movi', 'mvni'):
            i, n, b, k = self.lanes(a[0]); v = num(a[1])
            if len(a) > 2: v <<= num(a[2].split()[1])
            S(a[0], [v if op == 'movi' else ~v] * n); return
        if op in ('orr', 'and', 'eor', 'bic', 'orn') and len(a) == 3 and not a[2].startswith('#'):
            u, v = G(a[1]), G(a[2]); S(a[0], [{'orr': x | y, 'and': x & y, 'eor': x ^ y, 'bic': x & ~y, 'orn': x | ~y}[op] for x, y in zip(u, v)]); return
        if op == 'mov' and a[1][0] == 'v' and self.lanes(a[0])[3] is None: S(a[0], G(a[1])); return
        if op in ('mov', 'ins'):
            i, n, b, k = self.lanes(a[0]); v = G(a[1]) if a[1][0] == 'v' else self.g(a[1])
            self.v[i] = (self.v[i] & ~(((1 << b) - 1) << (b * k))) | ((v & ((1 << b) - 1)) << (b * k)); return
        if op == 'dup':
            i, n, b, k = self.lanes(a[0]); S(a[0], [G(a[1]) if a[1][0] == 'v' else self.g(a[1])] * n); return
        if op in ('rev32', 'rev16', 'rev64'):
            l = G(a[1]); b = self.lanes(a[1])[2]; k = int(op[3:]) // b; S(a[0], [x for i in range(0, len(l), k) for x in l[i:i + k][::-1]]); return
        if op in ('add', 'sub', 'cmeq', 'cmhi', 'cmhs', 'cmtst'):
            b = self.lanes(a[0])[2]; mk = (1 << b) - 1; u = G(a[1]); v = [num(a[2])] * len(u) if a[2].startswith('#') else G(a[2])
            S(a[0], [{'add': x + y, 'sub': x - y, 'cmeq': mk * (x == y), 'cmhi': mk * (x > y), 'cmhs': mk * (x >= y), 'cmtst': mk * ((x & y) != 0)}[op] for x, y in zip(u, v)]); return
        if op == 'ext':
            u, v = G(a[1]), G(a[2]); k = num(a[3]); S(a[0], (u + v)[k:k + len(u)]); return
        if op == 'tbl':
            u = [x for r in a[1].strip('{}').split(',') for x in G(r)]; S(a[0], [u[x] if x < len(u) else 0 for x in G(a[2])]); return
        if re.match(r'[su](sub|add|mull)l?2?$', op) and op.rstrip('2')[-1] == 'l' and '.' in a[0]:
            b = self.lanes(a[1])[2]; n = len(G(a[0])); w = [G(x)[-n:] if op[-1] == '2' else G(x)[:n] for x in a[1:3]]
            w = [[sx(x, b) for x in l] if op[0] == 's' else l for l in w]
            S(a[0], [x - y if 'sub' in op else x + y if 'add' in op else x * y for x, y in zip(*w)]); return
        if op in ('mul', 'mla', 'mls') and '.' in a[0]:
            v = G(a[2]); n = len(G(a[1])); v = [v] * n if isinstance(v, int) else v
            S(a[0], [(d if op != 'mul' else 0) + (-x * y if op == 'mls' else x * y) for d, x, y in zip(G(a[0]), G(a[1]), v)]); return
        if op in ('fmul', 'fadd', 'fsub', 'fdiv', 'fmla', 'fmls', 'fmax', 'fmin', 'fmaxnm', 'fminnm', 'fmulx', 'fabd', 'frecps', 'frsqrts', 'fneg', 'fabs', 'fcmeq', 'fcmgt', 'fcmge', 'faddp'):
            z = self.lanes(a[0])[2] // 8; n = self.lanes(a[0])[1]
            L = lambda r: [self.fl(x, z) for x in (G(r) if isinstance(G(r), list) else [G(r)] * n)]
            u = L(a[1]) if op not in ('fneg', 'fabs') else G(a[1])
            if op in ('fneg', 'fabs'): m = 1 << (8 * z - 1); S(a[0], [x ^ m if op == 'fneg' else x & ~m for x in u]); return
            v = [0.0] * n if a[2].startswith('#') else L(a[2])
            if op == 'faddp': w = u + v; S(a[0], [self.fb(w[i] + w[i + 1], z) for i in range(0, 2 * n, 2)]); return
            if op in ('fmla', 'fmls'): d = L(a[0]); S(a[0], [self.fb(fused(y if op == 'fmla' else -y, w, x, z), z) for x, y, w in zip(d, u, v)]); return
            if op[:3] == 'fcm': mk = (1 << 8 * z) - 1; S(a[0], [mk * {'eq': x == y, 'gt': x > y, 'ge': x >= y}[op[3:]] for x, y in zip(u, v)]); return
            S(a[0], [self.fb(self.arith(op, [x, y], z), z) for x, y in zip(u, v)]); return
        if op in ('bsl', 'bit', 'bif'):
            d, n, k = G(a[0]), G(a[1]), G(a[2])
            S(a[0], [{'bsl': (x & y) | (~x & z), 'bit': (x & ~z) | (y & z), 'bif': (x & z) | (y & ~z)}[op] for x, y, z in zip(d, n, k)]); return
        if op in ('mvn', 'not'): S(a[0], [~x for x in G(a[1])]); return
        if op in ('zip1', 'zip2', 'trn1', 'trn2', 'uzp1', 'uzp2'):
            u, v = G(a[1]), G(a[2]); n = len(u); h = int(op[3]) - 1
            S(a[0], [x for i in range(n // 2) for x in ((u[i + h * n // 2], v[i + h * n // 2]) if op[:3] == 'zip' else (u[2 * i + h], v[2 * i + h]))] if op[:3] != 'uzp' else (u + v)[h::2]); return
        if op in ('umaxp', 'uminp', 'addp') and len(a) == 3:
            l = G(a[1]) + G(a[2]); S(a[0], [(max if op == 'umaxp' else min if op == 'uminp' else lambda p, q: p + q)(l[i], l[i + 1]) for i in range(0, len(l), 2)]); return
        if op in ('ld1', 'st1'):
            regs = a[0].strip('{}'); m = re.match(r'v(\d+)\.(\w+)-v(\d+)\.', regs); w = 16 if re.search(r'\.(16b|8h|4s|2d)', regs) else 8
            regs = [f'v{i}' for i in range(int(m.group(1)), int(m.group(3)) + 1)] if m else [r.strip().split('.')[0] for r in regs.split(',')]
            p = self.addr(a[1])
            for i, r in enumerate(regs):
                if op == 'ld1': self.v[int(r[1:])] = self.m.r(p + w * i, w)
                else: self.m.w(p + w * i, w, self.v[int(r[1:])])
            return
        raise Exception(f'{op} {a}')

# ---- a recording ------------------------------------------------------------------------------------------------------------------
def load(f):
    b = open(f, 'rb').read(); _, cs, n, order = struct.unpack_from('<4I', b, 0); at = 16 + 2 * cs; pg = {}
    for i in range(n):
        idx, _ = struct.unpack_from('<2I', b, at); pg[idx] = b[at + 8:at + 4104]; at += 8200
    c = bytearray(b[16:16 + cs])
    if order == 0:                             # r3 r0 r1 r2 .. lr: the registers' order before port 1424
        r3, r0, r1, r2 = struct.unpack_from('<4Q', c, 0); lr, = struct.unpack_from('<Q', c, LR0)
        struct.pack_into('<4Q', c, 0, r0, lr, r1, r3); struct.pack_into('<Q', c, LR0, r2)
    return bytes(c), pg

WITHOUT = sys.argv[sys.argv.index('--without') + 1].split(',') if '--without' in sys.argv else []
PROGRAMS = sys.argv[sys.argv.index('--programs') + 1:][:2] if '--programs' in sys.argv else None
def use(elf):
    """the program whose functions run from here on"""
    global _syms, CODE, ELF, NELF, SITES, STATE, READ_TP
    nb.COPY_ELF = elf; _syms = None; CODE = Code(); ELF = Elf(elf); NELF = None
    for d in (WARM, ADDR_OF, _w, OK): d.clear()
    d = [(int(p[0], 16), int(p[1], 16), p[3]) if re.match('[0-9a-f]{16}$', p[1]) else (int(p[0], 16), 0, l.split(' ', 2)[2]) for l in
         nb.run([nb.A64 + 'nm.exe', '-S', '-C', '--defined-only', elf]).stdout.splitlines() for p in [l.split(' ', 3)]
         if re.search(r'rex_site_cache$|g_zva64_ok$|banjo::hand::g_state$|g_katamari_sdk_off$|::g_timing$|__aarch64_read_tp$', l) and ' guard' not in l]
    at = {n.split()[-1]: a for a, z, n in d}
    SITES = at['__start_rex_site_cache'], at['__stop_rex_site_cache']         # the call sites' and targets' words
    ZVA[:] = [a for a, z, n in d if 'zva' in n]; READ_TP = at.get('__aarch64_read_tp')
    STATE = [(a, z, 2) for a, z, n in d if n.endswith('g_state')] + [(a, z, 0) for a, z, n in d if n.endswith('sdk_off')] \
        + [(a, z, 1) for a, z, n in d if n.endswith('g_timing')]      # the library natives' switches: all on; no call timed (tabletennis_native_timing)
ZVA = []; _w = {}
use(PROGRAMS[0] if PROGRAMS else nb.COPY_ELF)
DONORS = {}
def donor(idx):
    if not DONORS:
        b = open(ROOT + '/out/bench/pages.bin', 'rb').read(); n = struct.unpack_from('<4I', b, 0)[1]; at = 16
        for i in range(n): DONORS[struct.unpack_from('<I', b, at)[0]] = at + 8; at += 4104
        DONORS['b'] = b
    o = DONORS.get(idx)
    return None if o is None else DONORS['b'][o:o + 4096]

def machine(ctx, pg, ids, addr_of):
    m = Mem()
    for i, p in pg.items():
        if i < 0x100: continue
        a = (i << 12) - (0x1000 if i >= 0xE0001 else 0)
        m.p[(BASE + a) >> 12] = bytearray(p)
        if TABLE >> 12 <= i < (TABLE + 2 * TCODE) >> 12: del m.p[(BASE + a) >> 12]
    raw = bytearray(8192); raw[:len(ctx)] = ctx
    struct.pack_into('<2Q', raw, 2960, RING, RING + 0x80000)      # trail, run_box
    m.p[CTX >> 12], m.p[(CTX >> 12) + 1] = raw[:4096], raw[4096:]
    c = Cpu(m, ids); c.addr_of = addr_of
    for a in ZVA: m.w(a, 1, 1)
    for a, z, v in STATE:
        for i in range(z): m.w(a + i, 1, v)
    c.x[27] = CTX; c.x[0] = CTX; c.x[1] = BASE
    for i in list(range(19, 27)) + [28, 29]: c.x[i] = 0xCA11EE00 + i
    return c

def attempt(ctx, pg, ids, addr_of, pc):
    for _ in range(40):
        c = machine(ctx, pg, ids, addr_of)
        try:
            c.run(pc)
            w = {i: bytes(q) for i, q in c.m.p.items() if SITES[0] >> 12 <= i <= SITES[1] >> 12 or TLS >> 12 <= i < (HEAP >> 12) + 4096}
            if any(WARM.get(i) != q for i, q in w.items()): WARM.update(w); continue
            return c
        except Exception as e:
            if not isinstance(e, Fault) or not re.search(r'guest', str(e)) or '--tail' in sys.argv:
                if '--tail' in sys.argv:
                    print('\n'.join(f'{where_of(a)} {a:x} {x}' for a, x in c.trace[-60:]))
                if not isinstance(e, Fault): raise
            m = re.search(r'guest (\w{8})', str(e)); a = int(m.group(1), 16); i = (a + (0x1000 if a >= 0xE0000000 else 0)) >> 12
            d = donor(i); r1 = struct.unpack_from('<Q', ctx, 16)[0] & 0xFFFFFFFF
            if d is None and r1 - 0x20000 <= a < r1 + 0x2000: d = bytes(4096)      # the thread's stack, where the original wrote nothing
            if d is None or i in pg: raise
            pg[i] = d
    raise Exception('pages')

def where_of(pc):
    s = symbols(); i = bisect.bisect_right(s, (pc, 1 << 62, '')) - 1
    if pc >= NATIVE:
        k = [a for a in CODE.name if a >= NATIVE and a <= pc]
        return CODE.name[max(k)].split('(')[0] if k else '?'
    return re.sub(r'\(.*', '', s[i][2])
def by_function(trace):
    c = collections.Counter()
    for pc, _ in trace:
        w = _w.get(pc)
        if w is None: w = _w[pc] = where_of(pc)
        c[w] += 1
    return c

def callers_of(trace):
    """who executed each instruction; a call's helpers (Rex..) belong to the function that calls"""
    out = []; last = ''
    for pc, _ in trace:
        w = _w.get(pc)
        if w is None: w = _w[pc] = where_of(pc)
        if not w.startswith('Rex'): last = w
        out.append(last)
    return out
def guest_name(w):
    m = re.search(r'(?:^|\W)(?:f_|__imp__)?sub_([0-9A-F]{8})', w)
    return 'sub_' + m.group(1) if m else w
def itself(tc, tn, wc, wn):
    """both traces without the functions that ran the same in both: what the copy and the native call alike"""
    a, b = collections.Counter(wc), collections.Counter(wn)
    same = {w for w in a if w in b and abs(a[w] - b[w]) <= 0.03 * a[w]}      # (a callee's copy built into its caller is cut to fit: a few less)
    return [[x for (_, x), w in zip(t, who) if w not in same] for t, who in ((tc, wc), (tn, wn))], same

def link(ID):
    """native.o as an ELF at NATIVE whose undefined symbols are the copies' ELF's"""
    global NELF
    obj = nb.build_arm(ID); out = f'{ROOT}/out/bench/{ID}/native_{os.getpid()}.elf'
    und = [l.split()[-1] for l in subprocess.run([nb.A64 + 'nm.exe', '-u', obj], capture_output=True, text=True).stdout.splitlines()]
    raw = {p[2]: p[0] for p in (l.split() for l in subprocess.run([nb.A64 + 'nm.exe', nb.COPY_ELF], capture_output=True, text=True).stdout.splitlines()) if len(p) == 3}
    args = [f'--defsym={u}=0x{raw[u]}' for u in und if u in raw]
    # weak functions that the copies' ELF has too stay the object's own
    r = subprocess.run([nb.A64 + 'ld.exe', '--unresolved-symbols=ignore-all', '-Ttext-segment', hex(NATIVE), '-e', '0', *args, '-o', out, obj], capture_output=True, text=True)
    if not os.path.exists(out): raise Exception(r.stderr)
    NELF = Elf(out); atexit.register(lambda: os.path.exists(out) and os.remove(out))
    entry = None
    for l in subprocess.run([nb.A64 + 'nm.exe', '-S', '-C', out], capture_output=True, text=True).stdout.splitlines():
        p = l.split(' ', 3)
        if len(p) == 4 and p[2] in 'tTwWuVbBdD' and int(p[0], 16) >= NATIVE:
            a, z = int(p[0], 16), int(p[1], 16)
            if 'g_zva64_ok' in p[3]: ZVA.append(a)
            if p[2] in 'tTwW': CODE.add(out, (a, a + z)); CODE.name[a] = p[3]
            if f'n_{ID}(' in p[3]: entry = a
    return entry

def costs(ID, where, each=False, dump=None):
    memo = {}
    def cycles(t):
        key = '\n'.join(t)
        if key not in memo: memo[key] = nb.mca(t, 10 if len(t) < 20000 else 2)[0]
        return memo[key]
    only = sys.argv[sys.argv.index('--only') + 1].split(',') if '--only' in sys.argv else None
    files = sorted(glob.glob(f'{ROOT}/out/{where}/sub_{ID}/*.bin')); most = option('--calls', 1000)
    files = files if len(files) <= most else [files[k * len(files) // most] for k in range(most)]
    calls = {os.path.basename(f)[:3]: load(f) for f in files if not only or os.path.basename(f)[:3] in only}
    done = {}
    for who in ('copy', 'native'):
        if PROGRAMS: use(PROGRAMS[who == 'native'])
        ids, addr_of = {}, {}
        for a, z, n in symbols():
            m = re.match(r'(?:__imp__)?sub_([0-9A-F]{8})$', n)
            if m:
                ids.setdefault(a, int(m.group(1), 16))
                if not n.startswith('__imp__'): addr_of[int(m.group(1), 16)] = a
        ADDR_OF.update(addr_of)
        pc = addr_of[int(ID, 16)] if PROGRAMS else nb.copy_ranges(ID)[0][0] if who == 'copy' else link(ID)
        for k, (ctx, pg) in calls.items():
            pg = dict(pg)
            try: c = attempt(ctx, pg, ids, addr_of, pc)
            except Exception as e:
                print(k, who, 'cannot run:', e); continue
            tr = c.trace
            if WITHOUT: tr = [x for x, w in zip(tr, callers_of(tr)) if w not in WITHOUT]      # what both sides call: not counted
            t = [x for _, x in tr]
            done[k, who] = c, cycles(t), len(t), tr, [guest_name(w) for w in callers_of(tr)]
            if '--functions' in sys.argv: print(k, who, cycles(t), len(t), by_function(c.trace).most_common(24), dict(c.host))
            if dump == (k, who):
                for a, x in c.trace: print(f'{a:x}\t{x}')
    rows = []; alike = set()
    for k, (ctx, pg) in calls.items():
        if (k, 'copy') not in done or (k, 'native') not in done: continue
        a, b = done[k, 'copy'], done[k, 'native']
        both, same = itself(a[3], b[3], a[4], b[4]); own = [cycles(t) for t in both]
        r1 = struct.unpack_from('<Q', ctx, 16)[0] & 0xFFFFFFFF
        bad = nans = 0
        for i, p in a[0].m.p.items():
            if not (BASE + 0x100000 <= i << 12 < BASE + (1 << 32)): continue
            if BASE + TABLE <= i << 12 < BASE + TABLE + 2 * TCODE: continue      # this tool's call table: each program's own function addresses
            q = b[0].m.p.get(i)
            if q is None or p == q: continue
            for o in range(0, 4096, 4):
                ga = (i << 12) - BASE + o
                if p[o:o + 4] != q[o:o + 4] and not (r1 - 0x20000 <= ga < r1):      # (820ECA18's dead frame has up to 121 KB)
                    if all(int.from_bytes(w[o:o + 4], 'big') & 0x7FFFFFFF > 0x7F800000 for w in (p, q)): nans += 1; continue
                    bad += 1
                    if '--words' in sys.argv and bad < 24: print(f'  {ga:08x} copy {p[o:o + 4].hex()} native {q[o:o + 4].hex()}')
        hooks = lambda x: [c for c in x[0].calls if c[0].startswith('0x')]
        ok = f'ok{f" but for {nans} words with another NaN" if nans else str()}' if not bad and hooks(a) == hooks(b) else f'DIFFERS ({bad} words, calls {hooks(a) == hooks(b)})'
        if b[0].m.r(CTX, 8) is None: pass
        ret = b[0].x[0] & 0xFF
        rows.append((k, a[1], b[1], a[2], b[2], len(a[0].calls), a[0].indirect, b[0].indirect, len(a[0].lines), len(b[0].lines), ok, ret, *own)); alike |= same
    if each:
        for r in rows: print('%s copy %.0f cycles, native %.0f (%d / %d instructions, %d hook calls, indirect %d / %d, guest lines %d / %d) %s ret %d; itself %.0f / %.0f cycles' % r)
    n = len(rows)
    stood = [sorted(collections.Counter(h for (k, w), r in done.items() if w == who for h in r[0].host)) for who in ('copy', 'native')]
    if any(stood) and each: print('not run, stand-ins:', *(f'{who}: {", ".join(x)};' for who, x in zip(('copy', 'native'), stood) if x))
    if MISSING: print('not recorded, taken as zeros:', ' '.join(f'{a:08X}' for a in sorted(MISSING)))
    if n:
        s = [sum(r[i] for r in rows) / n for i in range(1, 10)]
        print(f'{ID} {where}: {n} calls: copy {s[0]:.0f} cycles, native {s[1]:.0f} = {100 * s[1] / s[0]:.0f} %; instructions {s[2]:.0f} / {s[3]:.0f}; hook calls {s[4]:.1f}; '
              f'indirect {s[5]:.1f} / {s[6]:.1f}; {sum(r[10][:2] == "ok" for r in rows)} with equal results, {sum(r[11] == 1 for r in rows)} taken')
        o = [sum(r[i] for r in rows) / n for i in (12, 13)]
        print(f'  itself, without what both call alike ({", ".join(sorted(alike)[:9]) or "nothing"}{" .." if len(alike) > 9 else ""}): copy {o[0]:.0f} cycles, native {o[1]:.0f} = {100 * o[1] / max(o[0], 1):.0f} %')

if __name__ == '__main__':
    ID = sys.argv[1]; where = next((a for a in sys.argv[2:] if a.startswith('captures')), 'captures')
    d = None
    if '--dump' in sys.argv: i = sys.argv.index('--dump'); d = (sys.argv[i + 1], sys.argv[i + 2])
    costs(ID, where, '--each' in sys.argv, d)
