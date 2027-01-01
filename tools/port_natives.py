#!/usr/bin/env python3
"""renut-ultimate (2026-12-17, base port for the library natives of Project Gotham Racing 4): port hand-written SDK
library natives from one recompiled game to another game that links the same library code.

Hand natives are C++ replacements for guest functions, keyed by the guest function's address (app/src/cpu/hot/hand.txt,
namespace n_<ADDRESS> in a header). Two games that link the same XDK library code (the C runtime, XAudio, XAudio2 / XMA)
have the same functions at other addresses; the same function is the same instruction sequence apart from the addresses
in it (branch and call targets, and data addresses built with lis + addi / ori or a lis + displacement). This tool

  1. builds a guest ADDRESS MAP source -> target by walking each matched function pair's instructions side by side (the
     generated code keeps each guest instruction as a `// mnemonic operands` comment inside DEFINE_REX_FUNC(sub_XXXXXXXX)):
     branch / call targets pair up directly; an address built by lis / addi / ori (also addis / oris, li, mr) or formed
     by a lis and a displacement of a load or store pairs up as a whole. A source address that two pairs send to two
     different targets is a CONFLICT and is not used. A pair whose instruction sequences differ other than by such
     addresses is not exact: it is not used at all;
  2. ports each matched native of the source: every guest address of its code (namespace names n_<ADDR> / n_S<ADDR>, the
     calls of sub_<ADDR> / __imp__sub_<ADDR>, hex constants 0x8XXXXXXX, the hand.txt line's address, id and calls=) is
     replaced by the mapped target address. A native (or a helper it needs) with a guest address the map does not have
     is NOT ported, and is listed with the reason. A helper several natives share (a namespace of load / store
     functions) comes along once, remapped, when all its addresses map.

Usage (see main()):
  python tools/port_natives.py --src-gen <source generated dir> --dst-gen <target generated dir> \\
      --src-hand <source hand.txt> --src-sdk <source native header dir> --src-umbrella <umbrella header> \\
      --pairs <matches.json> --out-dir <target app/src/cpu/hot/sdk> --out-hand <hand.txt block> [...]

Two rules keep a native out whose function is exact but whose behaviour the guard can still tell apart (found in the first
guard run of Katamari): the CALL CLOSURE (every function the native's function reaches by direct calls must itself be the
same code in the target: closure_problem) and the FRAME WORDS (the link register and non-volatile saves below r1 that the
original's statements make: frame_problem). Refusals and their reasons are kept in the map json.

The functions are read once, only those named by the pairs. Nothing is written to the source tree.
"""
import argparse
import json
import os
import re
import sys

# ---------------------------------------------------------------------------------------------------------------------
# the generated code

FUNC = re.compile(r'^DEFINE_REX_FUNC\(([A-Za-z_][A-Za-z0-9_]*)\) \{$')
TABLE = re.compile(r'\{ 0x([0-9A-Fa-f]{8}), ([A-Za-z_][A-Za-z0-9_]*) \}')
INSN = re.compile(r'^\s*// ([a-z][a-z0-9.+\-]*)(?:\s+(.*))?$')
ADDR = re.compile(r'0x8[0-9a-f]{7}', re.I)
REG = re.compile(r'\b([rfv])(\d+)\b')
MASK32 = 0xFFFFFFFF
IMAGE_LO, IMAGE_HI = 0x82000000, 0x82FFFFFF  # the guest addresses a native names (both games' images lie in it)


def gen_names(gen):
    """The generated function names by address: renut_init.cpp's table (named functions too), else sub_<ADDR>."""
    out = {}
    for name in sorted(os.listdir(gen)):
        if re.fullmatch(r'\w+_init\.cpp', name):
            with open(os.path.join(gen, name), encoding='utf-8', errors='replace') as f:
                for m in TABLE.finditer(f.read()):
                    out[m.group(2)] = m.group(1).upper()
            break
    return out


def read_functions(gen, wanted):
    """{address: [(mnemonic, operands), ...]} for the wanted addresses: the `// mnemonic operands` comments of each
    DEFINE_REX_FUNC body (to its closing brace at column 0, so the inlined copies behind it are not part of it)."""
    by_name = gen_names(gen)
    wanted = set(wanted)
    out = {}
    for fn in sorted(os.listdir(gen)):
        if not fn.endswith('.cpp'):
            continue
        cur = None
        with open(os.path.join(gen, fn), encoding='utf-8', errors='replace') as f:
            for line in f:
                if cur is None:
                    if line.startswith('DEFINE_REX_FUNC('):
                        m = FUNC.match(line.rstrip('\r\n'))
                        if m:
                            name = m.group(1)
                            addr = by_name.get(name) or (name[4:].upper() if name.startswith('sub_') else None)
                            if addr in wanted:
                                cur = out.setdefault(addr, [])
                    continue
                if line.startswith('}'):
                    cur = None
                    continue
                i = INSN.match(line.rstrip('\r\n'))
                if i:
                    cur.append((i.group(1), (i.group(2) or '').strip()))
    return out


# ---------------------------------------------------------------------------------------------------------------------
# the address map

def s16(v):
    v &= 0xFFFF
    return v - 0x10000 if v & 0x8000 else v


def num(tok):
    tok = tok.strip()
    try:
        return int(tok, 0)
    except ValueError:
        return None


MEM = re.compile(r'^(-?(?:0x[0-9a-f]+|\d+))\(r(\d+)\)$', re.I)
# instructions that write no general register in their first operand
NO_DEST = re.compile(r'^(st|cmp|b|mt|dcb|icbi|sync|isync|lwsync|eieio|tw|td|trap|nop|crand|cror|crxor|crnor|crset|crclr|'
                     r'crandc|creqv|crorc|crnand|stvx|stvlx|stvrx|stvewx|stfs|stfd|stfiwx|stb|sth|stw|std)')


def is_image(v):
    return v is not None and IMAGE_LO <= v <= IMAGE_HI


class Walk:
    """One side of a pair: the instruction list and, for each instruction, the guest addresses it names (a list of
    (kind, value): explicit 0x8... operands, and the values of constants built in registers when they are used)."""

    def __init__(self, insns):
        self.insns = insns
        self.regs = {}  # r<N> -> 32-bit value of a built constant
        self.refs = []  # per instruction: list of address values in the order of use
        self.val = []  # per instruction: the value an address-building instruction leaves in its register, else None
        self.build()

    def known(self, r):
        return self.regs.get(r)

    def build(self):
        regs = self.regs
        for mnem, ops in self.insns:
            refs = []
            toks = [t.strip() for t in re.split(r',(?![^()]*\))', ops)] if ops else []
            explicit = ADDR.findall(ops)
            refs.extend(int(x, 16) for x in explicit)
            dest = None
            if mnem == 'lis' and len(toks) == 2 and num(toks[1]) is not None:
                regs[toks[0]] = (s16(num(toks[1])) << 16) & MASK32
                self.refs.append(refs)
                self.val.append(regs[toks[0]])
                continue
            if mnem == 'li' and len(toks) == 2 and num(toks[1]) is not None:
                regs[toks[0]] = s16(num(toks[1])) & MASK32
                self.refs.append(refs)
                self.val.append(regs[toks[0]])
                continue
            if mnem in ('addi', 'addis', 'ori', 'oris') and len(toks) == 3 and num(toks[2]) is not None:
                a = regs.get(toks[1])
                imm = num(toks[2])
                if toks[1] == 'r0' and mnem in ('addi', 'addis'):
                    a = 0
                if a is None:
                    regs.pop(toks[0], None)
                else:
                    if mnem == 'addi':
                        v = (a + s16(imm)) & MASK32
                    elif mnem == 'addis':
                        v = (a + (s16(imm) << 16)) & MASK32
                    elif mnem == 'ori':
                        v = a | (imm & 0xFFFF)
                    else:
                        v = a | ((imm & 0xFFFF) << 16)
                    regs[toks[0]] = v
                self.refs.append(refs)
                self.val.append(None if a is None else v)
                continue
            if mnem == 'mr' and len(toks) == 2:
                if toks[1] in regs:
                    regs[toks[0]] = regs[toks[1]]
                else:
                    regs.pop(toks[0], None)
                self.refs.append(refs)
                self.val.append(None)
                continue
            # a use of a built constant: a memory operand's effective address, or the register itself
            for t in toks:
                m = MEM.match(t)
                if m and ('r%s' % m.group(2)) in regs:
                    refs.append((regs['r%s' % m.group(2)] + s16(num(m.group(1)))) & MASK32)
            for t in toks[1:] if not NO_DEST.match(mnem) else toks:
                if re.fullmatch(r'r\d+', t) and t in regs and is_image(regs[t]):
                    refs.append(regs[t])
            if mnem in ('bl', 'bla', 'b', 'ba', 'bctr', 'bctrl', 'blr', 'blrl', 'bl+', 'bl-'):
                # a call, a tail jump or a return: the argument / result registers hold what they hold now
                for n in range(3, 11):
                    v = regs.get('r%d' % n)
                    if v is not None and is_image(v):
                        refs.append(v)
                if mnem in ('bl', 'bla', 'bctrl', 'blrl'):
                    for r in list(regs):
                        n = int(r[1:])
                        if n == 0 or 3 <= n <= 12:
                            del regs[r]
            # the destination is overwritten (loads, arithmetic, ...)
            if not NO_DEST.match(mnem) and toks and re.fullmatch(r'r\d+', toks[0]):
                regs.pop(toks[0], None)
            if mnem.endswith('u') and len(toks) >= 2:  # update forms: the base register changes too
                m = MEM.match(toks[1])
                if m:
                    regs.pop('r%s' % m.group(2), None)
            self.refs.append(refs)
            self.val.append(None)


def blank(ops, regs_only=False):
    return ADDR.sub('A', ops)


IMMEDIATE_BUILDERS = ('lis', 'li', 'addi', 'addis', 'ori', 'oris')


def pair_function(src, dst):
    """Walk two instruction lists side by side. Returns (pairs, problem): pairs the [(source address, target address)]
    list in order of use, problem a string when the two are not the same code apart from addresses ('' when exact)."""
    if len(src) != len(dst):
        return [], 'length %d / %d' % (len(src), len(dst))
    ws, wd = Walk(src), Walk(dst)
    pairs = []
    for i, ((ms, os_), (md, od)) in enumerate(zip(src, dst)):
        if ms != md:
            return [], 'instruction %d: %s / %s' % (i, ms, md)
        rs, rd = ws.refs[i], wd.refs[i]
        if len(rs) != len(rd):
            return [], 'instruction %d (%s): %d / %d addresses' % (i, ms, len(rs), len(rd))
        pairs.extend(zip(rs, rd))
        if blank(os_).lower() == blank(od).lower():
            continue
        # the operands differ: only an address-building instruction (an immediate of lis / addi / ori / ..., or the
        # displacement of a memory operand) may differ, and what it builds or reaches must be an address pair
        if ms in IMMEDIATE_BUILDERS or any(MEM.match(t.strip()) for t in os_.split(',')):
            ts, td = [t.strip() for t in os_.split(',')], [t.strip() for t in od.split(',')]
            if len(ts) != len(td):
                return [], 'instruction %d: operands differ (%s / %s)' % (i, os_, od)
            ok = True
            for a, b in zip(ts, td):
                if a == b or (ADDR.fullmatch(a) and ADDR.fullmatch(b)):
                    continue
                ma, mb = MEM.match(a), MEM.match(b)
                if ma and mb and ma.group(2) == mb.group(2):
                    continue  # the displacement: the use below pairs the whole address
                if ms in IMMEDIATE_BUILDERS and num(a) is not None and num(b) is not None:
                    continue
                ok = False
            if not ok:
                return [], 'instruction %d: operands differ (%s / %s)' % (i, os_, od)
            if ms in IMMEDIATE_BUILDERS:
                # what is built must be an image address on both sides (a constant that differs is no address); the
                # pair itself is recorded where the built value is used
                va, vb = ws.val[i], wd.val[i]
                if va is None or vb is None or not (is_image(va) and is_image(vb)):
                    return [], 'instruction %d: constants differ (%s / %s)' % (i, os_, od)
                continue
            if not rs:
                return [], 'instruction %d: displacement differs without a built address (%s / %s)' % (i, os_, od)
        else:
            return [], 'instruction %d: operands differ (%s / %s)' % (i, os_, od)
    # an address built here must be an image address on both sides, else it is a constant that differs
    out = []
    for a, b in pairs:
        if a == b:
            if is_image(a):
                out.append((a, b))
        elif is_image(a) and is_image(b):
            out.append((a, b))
        else:
            return [], 'a value differs and is not an address on both sides (%08X / %08X)' % (a, b)
    return out, ''


class AddressMap:
    def __init__(self):
        self.to = {}  # source -> target
        self.votes = {}  # source -> {target: [pair sources]}
        self.conflicts = {}  # source -> set of targets

    def add(self, s, t, origin):
        self.votes.setdefault(s, {}).setdefault(t, []).append(origin)

    def finish(self):
        self.to = {}
        self.conflicts = {}
        for s, d in self.votes.items():
            if len(d) == 1:
                self.to[s] = next(iter(d))
            else:
                self.conflicts[s] = set(d)
        return self


def build_map(src_funcs, dst_funcs, pairs):
    """pairs: [(source function address, target function address)] (hex strings). Returns (AddressMap, exact, inexact):
    the pairs whose code is the same apart from addresses, and {pair: why} for those it is not."""
    amap = AddressMap()
    exact, inexact = [], {}
    for sa, ta in pairs:
        s, t = src_funcs.get(sa), dst_funcs.get(ta)
        if s is None or t is None:
            inexact[(sa, ta)] = 'function not found in the generated tree (%s)' % ('source' if s is None else 'target')
            continue
        got, why = pair_function(s, t)
        if why:
            inexact[(sa, ta)] = why
            continue
        exact.append((sa, ta))
        amap.add(int(sa, 16), int(ta, 16), sa)
        for a, b in got:
            amap.add(a, b, sa)
    amap.finish()
    return amap, exact, inexact


# ---------------------------------------------------------------------------------------------------------------------
# the C++ headers: units

def mask_text(text):
    """text with comments, string and character literals blanked (same length), for brace matching and name scans."""
    out = list(text)
    i, n = 0, len(text)
    while i < n:
        c = text[i]
        two = text[i:i + 2]
        if two == '//':
            j = text.find('\n', i)
            j = n if j < 0 else j
            # a backslash at the end continues a line comment
            while j < n and text[j - 1] == '\\':
                j = text.find('\n', j + 1)
                j = n if j < 0 else j
            for k in range(i, j):
                out[k] = ' '
            i = j
        elif two == '/*':
            j = text.find('*/', i + 2)
            j = n if j < 0 else j + 2
            for k in range(i, j):
                if out[k] != '\n':
                    out[k] = ' '
            i = j
        elif c == '"':
            j = i + 1
            while j < n and text[j] != '"':
                j += 2 if text[j] == '\\' else 1
            for k in range(i + 1, min(j, n)):
                out[k] = ' '
            i = j + 1
        elif c == "'":
            # a digit separator (0x1'0000) is not a character literal
            if i > 0 and (text[i - 1].isalnum()) and i + 1 < n and text[i + 1].isalnum() and \
                    re.match(r'[0-9A-Fa-fxX\']*$', text[max(0, i - 12):i]):
                i += 1
                continue
            j = i + 1
            while j < n and text[j] != "'":
                j += 2 if text[j] == '\\' else 1
            for k in range(i + 1, min(j, n)):
                out[k] = ' '
            i = j + 1
        else:
            i += 1
    return ''.join(out)


class Unit:
    def __init__(self, kind, start, end, name='', head='', body=None):
        self.kind = kind  # 'pp', 'leaf', 'ns', 'native' (namespace n_<ADDR>)
        self.start, self.end = start, end  # text[start:end]: with its leading comment
        self.name, self.head = name, head
        self.body = body  # for 'ns': (body start, body end); children
        self.children = []
        self.open = self.close = None  # for 'ns': the opening text, the closing text


def match_brace(m, i):
    depth = 0
    n = len(m)
    while i < n:
        c = m[i]
        if c == '{':
            depth += 1
        elif c == '}':
            depth -= 1
            if depth == 0:
                return i
        i += 1
    raise ValueError('unbalanced braces')


NATIVE_NS = re.compile(r'^n_([0-9A-F]{8})(_\w+)?$')
S_NS = re.compile(r'^n_S([0-9A-F]{8})$')


def parse_units(text, m, lo, hi):
    """The units of a namespace body text[lo:hi]."""
    units = []
    p = lo
    while True:
        q = p
        while q < hi and m[q].isspace():
            q += 1
        if q >= hi:
            break
        if m[q] == '#':
            e = q
            while True:
                nl = text.find('\n', e)
                nl = hi if nl < 0 or nl > hi else nl
                if nl > q and text[nl - 1] == '\\':
                    e = nl + 1
                    continue
                e = nl
                break
            toks = text[q:e].split()
            name = toks[1].split('(')[0] if len(toks) > 1 and toks[0].replace(' ', '') in ('#define', '#undef') \
                else ''
            units.append(Unit('pp', p, e, name, text[q:e]))
            p = e
            continue
        mi = re.match(r'[A-Z][A-Z0-9_]*\s*\(', m[q:hi])
        if mi:
            close_p = None
            try:
                close_p = match_paren(m, q + mi.end() - 1)
            except ValueError:
                pass
            if close_p is not None and close_p < hi:
                k = close_p + 1
                while k < hi and m[k] in ' \t':
                    k += 1
                if k >= hi or m[k] in '\r\n' or m[k] == ';':
                    end = k + 1 if k < hi and m[k] == ';' else close_p + 1
                    nl = text.find('\n', end)
                    nl = hi if nl < 0 or nl > hi else nl
                    if not m[end:nl].strip():
                        end = nl
                    units.append(Unit('leaf', p, end, defined_name(m[q:end]), m[q:end]))
                    p = end
                    continue
        depth = 0
        i = q
        end = None
        while i < hi:
            c = m[i]
            if c in '([':
                depth += 1
            elif c in ')]':
                depth -= 1
            elif c == ';' and depth == 0:
                end = i + 1
                break
            elif c == '{' and depth == 0:
                head = m[q:i]
                close = match_brace(m, i)
                hs = head.strip()
                if re.match(r'namespace\b', hs):
                    name = hs[len('namespace'):].strip()
                    u = Unit('ns', p, close + 1, name, hs, (i + 1, close))
                    u.open = (p, i + 1)
                    u.close = (close, close + 1)
                    # a trailing comment on the closing line belongs to the closing text
                    nl = text.find('\n', close)
                    nl = hi if nl < 0 or nl > hi else nl
                    if not m[close + 1:nl].strip():
                        u.end = nl
                        u.close = (close, nl)
                    if NATIVE_NS.match(name):
                        u.kind = 'native'
                    else:
                        u.children = parse_units(text, m, i + 1, close)
                    units.append(u)
                    p = u.end
                    end = -1
                    break
                continues = ('=' in re.sub(r'[=!<>]=|=>', '', hs) or re.match(r'(enum|struct|class|union)\b', hs) or
                             (hs.startswith('template') and re.search(r'>\s*(struct|class|union)\b', hs)) or
                             re.search(r'\b(struct|class|union|enum)\s+\w*\s*$', hs))
                if continues:
                    j = close + 1
                    d2 = 0
                    while j < hi:
                        if m[j] in '([{':
                            d2 += 1
                        elif m[j] in ')]}':
                            d2 -= 1
                        elif m[j] == ';' and d2 == 0:
                            break
                        j += 1
                    end = j + 1
                else:
                    end = close + 1
                    k = end
                    while k < hi and m[k] in ' \t':
                        k += 1
                    if k < hi and m[k] == ';':
                        end = k + 1
                break
            i += 1
        if end == -1:
            continue
        if end is None:
            end = hi
        # a trailing comment on the same line
        nl = text.find('\n', end)
        nl = hi if nl < 0 or nl > hi else nl
        if not m[end:nl].strip():
            end = nl
        head = m[q:min(end, q + 4000)]
        units.append(Unit('leaf', p, end, defined_name(m[q:end]), head))
        p = end
    return units


KEYWORDS = {'inline', 'static', 'constexpr', 'const', 'template', 'class', 'struct', 'enum', 'union', 'typename', 'using',
            'typedef', 'extern', 'volatile', 'unsigned', 'signed', 'void', 'bool', 'int', 'char', 'short', 'long',
            'float', 'double', 'auto', 'noexcept', 'operator', 'return', 'if', 'else', 'for', 'while', 'namespace'}


def strip_template(h):
    h = h.strip()
    while h.startswith('template'):
        i = h.find('<')
        if i < 0:
            break
        d = 0
        j = i
        while j < len(h):
            if h[j] == '<':
                d += 1
            elif h[j] == '>':
                d -= 1
                if d == 0:
                    break
            j += 1
        h = h[j + 1:].strip()
    return h


def defined_names(mtext):
    """The identifiers a leaf unit defines (from its masked text): a function's, a variable's, a type's name, the
    names of an enum's constants, a macro's. A superset is fine."""
    h = re.sub(r'\[\[[^\]]*\]\]', ' ', strip_template(mtext))
    h = strip_template(h)
    names = set()
    m = re.match(r'\s*(?:using)\s+(\w+)\s*=', h)
    if m:
        return {m.group(1)}
    m = re.match(r'\s*(?:typedef)\b.*?(\w+)\s*;', h, re.S)
    if m:
        return {m.group(1)}
    m = re.match(r'\s*(?:enum|struct|class|union)\s+(?:class\s+)?(\w+)?', h)
    if m:
        if m.group(1):
            names.add(m.group(1))
        if h.lstrip().startswith('enum'):
            body = h[h.find('{') + 1:h.rfind('}')] if '{' in h else ''
            for part in re.split(r',', body):
                mm = re.match(r'\s*(\w+)', part)
                if mm:
                    names.add(mm.group(1))
        return names
    # a function or a variable: the identifier before the first '(' or '=' or '[' (at depth 0)
    j = 0
    while j < len(h) and h[j] not in '(=[{;':
        j += 1
    mm = re.search(r'(\w+)\s*$', h[:j])
    if mm:
        names.add(mm.group(1))
    # a variable with several declarators or a function's trailing return: also every identifier before the first '('
    return names


def defined_name(mtext):
    n = defined_names(mtext)
    return ','.join(sorted(n))


# ---------------------------------------------------------------------------------------------------------------------
# addresses in C++ text

# Every form of a guest image address in code: 0x82XXXXXX (with a u / ull suffix), a bare 82XXXXXX (a macro argument),
# and an identifier that ends in _82XXXXXX or has it inside (n_82XXXXXX, n_S82XXXXXX, sub_82XXXXXX, PGR4_K_82XXXXXX, ...).
ADDR_TOKEN = re.compile(r'(?<![0-9A-Za-z])(0[xX])?(82[0-9A-Fa-f]{6})(?=[uUlL]*(?![0-9A-Za-z]))|'
                        r'(?<=_)(82[0-9A-Fa-f]{6})(?![0-9A-Za-z])|(?<=_S)(82[0-9A-Fa-f]{6})(?![0-9A-Za-z])')
NAME_REF = re.compile(r'\b(n_S?|sub_|__imp__sub_|C::sub_)(82[0-9A-F]{6})(?![0-9A-Za-z])')
IDENT = re.compile(r'[A-Za-z_]\w*')


def addrs_in(text):
    """The image addresses (ints) named in text, in order."""
    out = []
    for m in ADDR_TOKEN.finditer(text):
        out.append(int(m.group(2) or m.group(3) or m.group(4), 16))
    return out


def remap_text(text, mask, amap, comment_mode=True):
    """text with every image address in code replaced by its target (an address with no entry is left: the caller has
    refused such a unit); in comments, mapped ones are replaced and the others lose their last four digits."""
    out = []
    last = 0
    for m in ADDR_TOKEN.finditer(text):
        digits = m.group(2) or m.group(3) or m.group(4)
        s, e = m.span()
        in_code = mask[s:e] == text[s:e]
        v = int(digits, 16)
        t = amap.get(v)
        if t is None:
            if in_code:
                continue
            new = digits[:4] + '....'
        else:
            new = '%08X' % t
            if digits != digits.upper() and digits == digits.lower():
                new = new.lower()
        d0 = next(m.start(g) for g in (2, 3, 4) if m.group(g))
        out.append(text[last:d0])
        out.append(new)
        last = d0 + len(digits)
    out.append(text[last:])
    return ''.join(out)


# ---------------------------------------------------------------------------------------------------------------------
# the units of the headers

def merge_conditionals(text, m, units):
    """#if ... #endif spans at one level become one 'cond' unit (the units between are its text)."""
    out = []
    stack = []
    for u in units:
        if u.kind == 'pp':
            d = u.head.split()[0] if u.head.split() else ''
            d = d.replace('# ', '#')
            if d in ('#if', '#ifdef', '#ifndef'):
                stack.append(len(out))
            elif d == '#endif' and stack:
                s = stack.pop()
                if not stack:
                    first = out[s]
                    cond = Unit('cond', first.start, u.end, '', '')
                    cond.children = out[s:] + [u]
                    del out[s:]
                    out.append(cond)
                    continue
        out.append(u)
    return out


def all_leaves(units):
    for u in units:
        if u.kind == 'ns':
            yield from all_leaves(u.children)
        else:
            yield u


def macro_names(mtext):
    return set(re.findall(r'#\s*define\s+(\w+)', mtext))


class HeaderSet:
    """The parsed headers of the source game and what each unit says about itself."""

    def __init__(self, files, native_addrs):
        self.files = {}  # path -> (text, mask, units)
        self.native_addrs = native_addrs  # set of ints: the source natives
        for p in files:
            text = open(p, encoding='utf-8').read()
            mask = mask_text(text)
            units = parse_units(text, mask, 0, len(text))
            self.files[p] = (text, mask, self.group(text, mask, units))
        self.units = []  # every leaf-ish unit: (path, unit)
        for p, (text, mask, units) in self.files.items():
            for u in all_leaves(units):
                self.analyse(p, text, mask, u)
                self.units.append((p, u))

    def group(self, text, mask, units):
        units = merge_conditionals(text, mask, units)
        for u in units:
            if u.kind == 'ns':
                u.children = self.group(text, mask, u.children)
        return units

    def analyse(self, path, text, mask, u):
        mt = mask[u.start:u.end]
        u.path = path
        u.mtext = mt
        u.ids = set(IDENT.findall(mt))
        u.addrs = addrs_in(mt)
        owners = set()
        defs = set()
        if u.kind == 'native':
            m = NATIVE_NS.match(u.name)
            owners.add(int(m.group(1), 16))
            defs.add(u.name)
        else:
            for m in ADDR_TOKEN.finditer(mt):
                v = int(m.group(2) or m.group(3) or m.group(4), 16)
                if v not in self.native_addrs:
                    continue
                s = m.start()
                pre = mt[max(0, s - 6):s]
                is_ref = bool(re.search(r'(n_S?|sub_|__imp__sub_)$', pre)) or m.group(1)  # n_X, sub_X, 0xX
                if not is_ref:
                    owners.add(v)  # a tag (PGR4_K_X, ..._OFF_X) or a bare macro argument: this unit configures X
            if u.kind == 'cond' or u.kind == 'pp':
                defs |= macro_names(mt)
            else:
                defs |= set(defined_names(mt))
            # a macro invocation of a native (NAME(82XXXXXX, ...)) defines n_X
            for m in re.finditer(r'namespace\s+n_(?:S)?(82[0-9A-F]{6})\b', mt):
                if int(m.group(1), 16) in self.native_addrs:
                    owners.add(int(m.group(1), 16))
                    defs.add('n_' + m.group(1))
            for x in owners:
                if re.search(r'(?<![0-9A-Za-z_])%08X(?![0-9A-Za-z])' % x, mt, re.I):
                    defs.add('n_%08X' % x)
        u.owners = owners
        u.defs = defs
        # a unit never "references" the names it defines itself
        u.refs = u.ids - defs
        u.keep = None
        u.why = ''


def decide(hs, ported, amap_to, dst_addrs=None, dst_names=None):
    """Decide which units are kept: the native units of `ported` (a set of ints), the helpers they reach. Returns
    (kept units set, {native address: reason} for the natives refused, dropped-name set)."""
    refused = {}
    for p, u in hs.units:
        u.keep = True
        u.why = ''
        for v in u.addrs:
            # a native's own units are kept only when it is ported; other addresses must map
            pass
    # 1. direct reasons
    for p, u in hs.units:
        u.keep = True
        u.why = ''
        if u.owners and not (u.owners <= ported):
            u.keep = False
            u.why = 'native not ported (%s)' % ','.join('%08X' % x for x in sorted(u.owners - ported))
            continue
        # n_X / n_SX references are decided by the name pass; sub_X, constants and the rest must map
        for m in ADDR_TOKEN.finditer(u.mtext):
            v = int(m.group(2) or m.group(3) or m.group(4), 16)
            if v in u.owners:
                continue
            s = m.start()
            pre = u.mtext[max(0, s - 6):s]
            if re.search(r'(n_S?)$', pre) and v in hs.native_addrs:
                continue  # a native by name: the name pass
            if v not in amap_to:
                u.keep = False
                u.why = 'address %08X has no counterpart' % v
                break
        if u.keep and dst_addrs is not None:
            for m in re.finditer(r'\bC::(__imp__sub_|sub_)(82[0-9A-F]{6})\b', u.mtext):
                t = amap_to.get(int(m.group(2), 16))
                if t is not None and ('%08X' % t) not in dst_addrs:
                    u.keep = False
                    u.why = 'callee %08X maps to %08X, which is not a function of the target' % (int(m.group(2), 16), t)
                    break
            for m in re.finditer(r'\bC::(__imp__[A-Za-z]\w*)', u.mtext):
                if dst_names is not None and m.group(1) not in dst_names and not m.group(1).startswith('__imp__sub_'):
                    u.keep = False
                    u.why = 'callee %s is not a function of the target' % m.group(1)
                    break
    # 2. names: a unit that refers to a name only dropped units define is dropped; to a fixpoint
    while True:
        kept_defs = set()
        dropped_defs = {}
        for p, u in hs.units:
            if u.keep:
                kept_defs |= u.defs
            else:
                for d in u.defs:
                    dropped_defs.setdefault(d, u)
        gone = {d: u for d, u in dropped_defs.items() if d not in kept_defs}
        changed = False
        for p, u in hs.units:
            if not u.keep:
                continue
            hit = [d for d in sorted(u.refs) if d in gone]
            if hit:
                u.keep = False
                src = gone[hit[0]]
                u.why = 'uses %s (%s)' % (hit[0], src.why or 'dropped')
                changed = True
        if not changed:
            break
    return gone


def native_units(hs):
    """{address: [units]} the natives' own units (namespace n_X, an invocation or a switch block that owns X)."""
    out = {}
    for p, u in hs.units:
        for x in u.owners:
            out.setdefault(x, []).append(u)
    return out


def decide_all(hs, wanted, amap_to, dst_addrs=None, dst_names=None):
    """Iterate decide() to a fixpoint: a native whose unit is dropped is refused, which drops what uses it.
    Returns (ported set, {address: reason})."""
    present = native_units(hs)
    ported = set(wanted)
    refused = {}
    for x in sorted(wanted):
        if not any(u.kind == 'native' or u.owners for u in present.get(x, [])):
            ported.discard(x)
            refused[x] = 'no definition found in the source headers'
    while True:
        decide(hs, ported, amap_to, dst_addrs, dst_names)
        bad = None
        for x in sorted(ported):
            for u in present.get(x, []):
                if not u.keep:
                    bad = (x, u.why)
                    break
            if bad:
                break
        if not bad:
            break
        ported.discard(bad[0])
        refused[bad[0]] = bad[1]
    return ported, refused


def needed_units(hs):
    """The kept units the ported natives reach by name (plus every preprocessor unit)."""
    defs = {}
    for p, u in hs.units:
        if u.keep:
            for d in u.defs:
                defs.setdefault(d, []).append(u)
    need = set()
    work = []
    for p, u in hs.units:
        if u.keep and (u.kind in ('pp',) or u.owners):
            need.add(id(u))
            work.append(u)
    while work:
        u = work.pop()
        for r in u.refs:
            for v in defs.get(r, []):
                if id(v) not in need:
                    need.add(id(v))
                    work.append(v)
    return need


def code_start(u, mask):
    q = u.start
    while q < u.end and mask[q].isspace():
        q += 1
    return q


def provenance(u):
    return ''


def emit_units(hs, path, units, need, amap, ported, header_note):
    text, mask, _ = hs.files[path]
    out = []
    for u in units:
        if u.kind == 'ns':
            kids = emit_units(hs, path, u.children, need, amap, ported, header_note)
            if not kids.strip():
                continue
            out.append(remap_text(text[u.open[0]:u.open[1]], mask[u.open[0]:u.open[1]], amap))
            out.append(kids if kids.endswith('\n') else kids + '\n')
            out.append(remap_text(text[u.close[0]:u.close[1]], mask[u.close[0]:u.close[1]], amap))
            continue
        leaves = [u] if u.kind != 'cond' else [u]
        for v in leaves:
            if not getattr(v, 'keep', None):
                continue
            if v.kind != 'cond' and v.kind != 'pp' and id(v) not in need:
                continue
            if v.kind == 'cond':
                inner = list(all_leaves(v.children))
                if any(not getattr(i, 'keep', True) for i in inner):
                    continue
            s, e = v.start, v.end
            body = remap_text(text[s:e], mask[s:e], amap)
            if v.kind in ('native', 'leaf') and v.owners:
                srcs = ', '.join('%08X' % x for x in sorted(v.owners))
                q = code_start(v, mask) - s
                body = body[:q] + header_note % srcs + '\n' + body[q:]
            out.append(body)
    return ''.join(out)


# ---------------------------------------------------------------------------------------------------------------------
# hand.txt and the umbrella header

HAND_ID = re.compile(r'\bid=S(82[0-9A-F]{6})\b')


def read_hand_block(path, begin_marker=None, end_marker=None):
    """The source hand.txt's native lines: [(address int, tokens str (before '#'), comment str)]. With markers: those
    lines between them; else all of them. A line whose id is S<address> is an SDK native (wrapper n_S<address>)."""
    out = []
    inside = begin_marker is None
    for line in open(path, encoding='utf-8'):
        if begin_marker and begin_marker in line:
            inside = True
            continue
        if end_marker and end_marker in line:
            inside = False
            continue
        if not inside:
            continue
        body, _, comment = line.rstrip('\r\n').partition('#')
        toks = body.split()
        if not toks or not re.fullmatch(r'[0-9A-Fa-f]{8}', toks[0]):
            continue
        out.append((int(toks[0], 16), body.rstrip(), comment.strip()))
    return out


def hand_line_addrs(body):
    """The addresses a hand.txt line names: its first token, id=S<addr>, calls=<a>,<b>,..."""
    out = []
    for m in re.finditer(r'(?<![0-9A-Fa-f])(82[0-9A-Fa-f]{6})(?![0-9A-Za-z])', body):
        out.append(int(m.group(1), 16))
    return out


def remap_hand_line(body, comment, amap, src_addr):
    def sub(m):
        v = int(m.group(1), 16)
        return '%08X' % amap[v]
    new = re.sub(r'(?<![0-9A-Fa-f])(82[0-9A-Fa-f]{6})(?![0-9A-Za-z])', sub, body)
    c = re.sub(r'(?<![0-9A-Fa-f])(82[0-9A-Fa-f]{6})(?![0-9A-Za-z])',
               lambda m: '%08X' % amap[int(m.group(1), 16)] if int(m.group(1), 16) in amap else m.group(1)[:4] + '....',
               comment)
    new = new + '   # ' + c + '  [ported from %s %08X by tools/port_natives.py]' % (NAMES['src_tag'], src_addr)
    return new


def match_paren(s, i):
    d = 0
    for j in range(i, len(s)):
        if s[j] == '(':
            d += 1
        elif s[j] == ')':
            d -= 1
            if d == 0:
                return j
    raise ValueError('unbalanced')


def strip_wrapper(line):
    """A PGR4 wrapper line without its PC tally and the LZX byte counter."""
    # the faster natives of the source game (n_<ADDR>_v2: cpu/hot/fast/) are not ported: ask the native they replace
    line = re.sub(r'\b(n_82[0-9A-F]{6})_v2\b', r'\1', line)
    line = re.sub(r'__atomic_fetch_add\(&::banjo::renut_gpu::g_pgr4_lzx_bytes, [^;]*;\s*', '', line)
    while 'SdkTally<S>(' in line:
        i = line.index('SdkTally<S>(')
        j = match_paren(line, i + len('SdkTally<S>'))
        inner = line[i + len('SdkTally<S>(') : j]
        # the first top-level comma ends the index
        d = 0
        for k, c in enumerate(inner):
            if c in '(<[{':
                d += 1
            elif c in ')>]}':
                d -= 1
            elif c == ',' and d == 0:
                inner = inner[k + 1:].strip()
                break
        line = line[:i] + inner + line[j + 1:]
    return line


def read_wrappers(path):
    """{address: line} of the umbrella's `namespace n_S<ADDR> { ... }` lines."""
    out = {}
    for line in open(path, encoding='utf-8'):
        m = re.match(r'namespace n_S(82[0-9A-F]{6}) \{', line)
        if m:
            out[int(m.group(1), 16)] = line.rstrip('\r\n')
    return out


# ---------------------------------------------------------------------------------------------------------------------
# verification

def verify_pair(src, dst, amap):
    """Re-check one function pair against the finished map, independently of how the map was built: same length, same
    mnemonics, and every operand equal once each source address is replaced by its target (an address built by lis /
    addi / ori compares by the values the two walks reach, mapped). Returns '' or the first difference."""
    if len(src) != len(dst):
        return 'length %d / %d' % (len(src), len(dst))
    ws, wd = Walk(src), Walk(dst)
    for i, ((ms, os_), (md, od)) in enumerate(zip(src, dst)):
        if ms != md:
            return 'instruction %d: %s / %s' % (i, ms, md)
        mapped = ADDR.sub(lambda m: '0x%08x' % amap[int(m.group(0), 16)] if int(m.group(0), 16) in amap else m.group(0), os_)
        if mapped.lower() != od.lower():
            built = ms in IMMEDIATE_BUILDERS or any(MEM.match(t.strip()) for t in os_.split(','))
            if not built:
                return 'instruction %d: %s -> %s, target %s' % (i, os_, mapped, od)
        for a, b in zip(ws.refs[i], wd.refs[i]):
            if is_image(a) or is_image(b):
                if amap.get(a) != b and not (a == b and a in amap):
                    return 'instruction %d: address %08X does not map to %08X' % (i, a, b)
    return ''


# ---------------------------------------------------------------------------------------------------------------------
# the whole port

def sdk_groups(path):
    """The source umbrella's header includes in order: [(include path, comment)]."""
    out = []
    for line in open(path, encoding='utf-8'):
        m = re.match(r'#include "(cpu/hot/sdk/[^"]+_natives\.h)"\s*(?://\s*(.*))?', line)
        if m:
            out.append((m.group(1), m.group(2) or ''))
    return out


UMBRELLA_HEAD = '''// Beautiful Katamari: the SDK library natives ported from Project Gotham Racing 4's (pgr4-nx) cpu/hot/sdk/ by
// tools/port_natives.py. Written by that tool: do not edit; run it again (tools/port_natives.py --help).
//
// What a ported native is: a hand-written replacement for a function of the XDK library code the two games link
// (the C runtime, Direct3D's XGraphics, XAudio, XAudio2 / XMA). The functions are the same instruction sequence in both
// games apart from the addresses in them (the tool re-checks that: its map pairs every branch and call target of the
// two functions). Each native is PGR4's own, with every guest address replaced by Katamari's (namespace n_<ADDRESS>,
// the calls C::sub_<ADDRESS>, hand.txt's lines); a native or helper that names an address the map has not is left out
// (notes: scratch of the port, tools/tests/port_natives_test.py). Each is asked through banjo::hand::n_S<ADDRESS>::Native,
// which first asks the group switch SdkOn(group) (banjo::renut_gpu::g_katamari_sdk_off: bit g set = group g off; toml key
// katamari_sdk_natives_off: 1 C runtime, 2 maths, 4 printf, 8 XAudio loops, 16 XAudio glue, 32 Direct3D-side).
// Kill switch of the whole set: CMake RENUT_KATAMARI_SDK_NATIVES (ON). OFF: none of the headers is included; the wrappers
// decline and the recompiled originals run.
#pragma once

#include <type_traits>

#include "cpu/banjo_hot_guest.h"  // banjo::hot::GuardBusy

namespace banjo::renut_gpu {
extern int g_katamari_sdk_off;  // -1: not read yet
int KatamariSdkInit();
}  // namespace banjo::renut_gpu

namespace banjo::hand {
[[gnu::always_inline]] inline bool SdkOn(unsigned group) {
#if defined(RENUT_NATIVES_SDK_FIXED_OFF)  // port 1291: as banjo_hand_natives.h's On; bit g set = group g off
  return ((unsigned(RENUT_NATIVES_SDK_FIXED_OFF) >> group) & 1u) == 0u;
#else
  int word = ::banjo::renut_gpu::g_katamari_sdk_off;
  if (word < 0) [[unlikely]] word = ::banjo::renut_gpu::KatamariSdkInit();
  return ((unsigned(word) >> group) & 1u) == 0u;
#endif
}
}  // namespace banjo::hand

'''


def umbrella_head():
    """UMBRELLA_HEAD with the two games' names (as it was for the defaults)."""
    if NAMES['dst_short'] == 'katamari' and NAMES['src_short'] == 'pgr4':
        return UMBRELLA_HEAD
    h = UMBRELLA_HEAD.replace('Beautiful Katamari: ', NAMES['dst_game'] + ': ', 1)
    h = h.replace("Project Gotham Racing 4's (pgr4-nx)", "%s's (%s-nx)" % (NAMES['src_game'], NAMES['src_short']), 1)
    h = h.replace("Each native is PGR4's own, with every guest address replaced by Katamari's",
                  "Each native is %s's own, with every guest address replaced by %s's" % (NAMES['src_tag'], NAMES['dst_game']), 1)
    return h


UMBRELLA_MACROS = '''#define PGR4_CRT_ON(k) (::banjo::hand::SdkOn(0u))
#define PGR4M_ON(k) (::banjo::hand::SdkOn(1u))
#define SDKFMT_ON(k) (::banjo::hand::SdkOn(2u))

// Indirect calls of these natives go through the function table, without the per-site cache word (a static in a named
// section, which GCC refuses when inline templates and plain functions of one file both hold one).
#pragma push_macro("PGR4_CALL_VIRTUAL")
#undef PGR4_CALL_VIRTUAL
#define PGR4_CALL_VIRTUAL(fn) REX_CALL_INDIRECT_FUNC(fn)
#pragma push_macro("REX_CALL_INDIRECT_FUNC_AT")
#undef REX_CALL_INDIRECT_FUNC_AT
#define REX_CALL_INDIRECT_FUNC_AT(function, site, x) REX_CALL_INDIRECT_FUNC(x)

// The natives make every store and register write their originals make, also those the generated code marks dead and a
// build may leave out: the guard compares them with the original's statements, which make them all.
#pragma push_macro("REX_DEAD_DEF")
#undef REX_DEAD_DEF
#define REX_DEAD_DEF(reg, statement) statement
#pragma push_macro("REX_DEAD_SAVE")
#undef REX_DEAD_SAVE
#define REX_DEAD_SAVE(statement) statement
#pragma push_macro("REX_DEAD_LR_SAVE")
#undef REX_DEAD_LR_SAVE
#define REX_DEAD_LR_SAVE(statement) statement
#pragma push_macro("REX_CHAIN_STORE")
#undef REX_CHAIN_STORE
#define REX_CHAIN_STORE(statement) statement

'''

UMBRELLA_TAIL = '''
#pragma pop_macro("REX_CHAIN_STORE")
#pragma pop_macro("REX_DEAD_LR_SAVE")
#pragma pop_macro("REX_DEAD_SAVE")
#pragma pop_macro("REX_DEAD_DEF")
#pragma pop_macro("REX_CALL_INDIRECT_FUNC_AT")
#pragma pop_macro("PGR4_CALL_VIRTUAL")
'''


def source_macros(path, tail=False):
    """rr6-nx (2026-12-18): the source umbrella's own group switches (`#define <X>_ON(k) (...SdkOn(g))`) and its
    `<X>_CALL_VIRTUAL` define, which its headers use by those names (PGR3's are PGR3_CRT_ON, PGR3M_ON, PGR3P_ON,
    PGR3_CALL_VIRTUAL; UMBRELLA_MACROS has PGR4's). Names UMBRELLA_MACROS defines already are left out. tail: the pops."""
    if not SOURCE_MACROS:
        return ''
    try:
        text = open(path, encoding='utf-8').read()
    except OSError:
        return ''
    have = set(re.findall(r'#define (\w+)\(', UMBRELLA_MACROS))
    ons = [m.group(0) for m in re.finditer(r'^#define (\w+_ON)\(k\) .*$', text, re.M) if m.group(1) not in have]
    virt = [m.group(1) for m in re.finditer(r'^#define (\w+_CALL_VIRTUAL)\(fn\) REX_CALL_INDIRECT_FUNC\(fn\)$', text, re.M)
            if m.group(1) not in have]
    if tail:
        return ''.join('#pragma pop_macro("%s")\n' % v for v in virt)
    out = ['// The source umbrella\'s own switch and call macros, by the names its headers use.'] if ons or virt else []
    out += ons
    for v in virt:
        out += ['#pragma push_macro("%s")' % v, '#undef %s' % v, '#define %s(fn) REX_CALL_INDIRECT_FUNC(fn)' % v]
    return '\n'.join(out) + ('\n\n' if out else '')


def decl_for(line):
    """A declining stub of a wrapper line (same template head)."""
    m = re.match(r'namespace (n_S82[0-9A-F]{6}) \{ (template <[^>]*>) ', line)
    return 'namespace %s { %s [[gnu::always_inline]] inline bool Native(PPCContext&, uint8_t*, S&) { return false; } }' % (
        m.group(1), m.group(2))


def kind_of(path_or_comment):
    return path_or_comment


LOC_OPTS = ('off', 'replaced', 'key', 'closure', 'member', 'inline')
ADDR8 = re.compile(r'(?<![0-9A-Fa-f])(82[0-9A-Fa-f]{6})(?![0-9A-Za-z])')


def port_localized(args, ported, amap_to, target_of, report):
    """The source's localized.txt lines of the ported natives, as a marked block at the end of the target's. An option
    that names an address (key=, closure=, member=, replaced=, ...) is remapped; a line with an address that does not map
    is refused. A target address the target already lists is skipped. Returns {'added': [...], 'skipped': {...}}."""
    rep = {'added': [], 'skipped': {}}
    if not args.src_localized or not args.dst_localized:
        return rep
    text = open(args.dst_localized, encoding='utf-8').read()
    own = re.sub(block_re(), '', text, flags=re.S)
    listed = set()
    for line in own.splitlines():
        t = line.split()
        if t and not line.startswith('#') and re.fullmatch(r'[0-9A-Fa-f]{8}', t[0]):
            listed.add(int(t[0], 16))
    src_lines = {}
    for line in open(args.src_localized, encoding='utf-8'):
        line = line.rstrip('\r\n')
        t = line.split()
        if t and not line.startswith('#') and re.fullmatch(r'[0-9A-Fa-f]{8}', t[0]):
            src_lines.setdefault(int(t[0], 16), line)
    out = []
    for a in sorted(ported):
        key = '%08X' % a
        line = src_lines.get(a)
        if line is None:
            rep['skipped'][key] = 'the source game has no localized.txt line for it'
            continue
        parts = line.split()
        opts = []
        k = 1
        while k < len(parts) and re.fullmatch(r'[a-z_]+(=\S+)?', parts[k]) and parts[k].split('=')[0] in LOC_OPTS:
            opts.append(parts[k])
            k += 1
        what = ' '.join(parts[k:])
        bad = [int(x, 16) for o in opts for x in ADDR8.findall(o) if int(x, 16) not in amap_to]
        if bad:
            rep['skipped'][key] = 'option names %s, which has no counterpart' % ', '.join('%08X' % v for v in bad)
            continue
        t = target_of[a]
        if t in listed:
            rep['skipped'][key] = 'the target already lists %08X' % t
            continue
        opts = [ADDR8.sub(lambda m: '%08X' % amap_to[int(m.group(1), 16)], o) for o in opts]
        what = ADDR8.sub(lambda m: '%08X' % amap_to[int(m.group(1), 16)] if int(m.group(1), 16) in amap_to
                         else m.group(1)[:4] + '....', what)
        out.append(' '.join(['%08X' % t] + opts + [what, '[ported from %s %08X by tools/port_natives.py]' % (NAMES['src_tag'], a)]))
        rep['added'].append('%08X' % t)
    block = ['# >>> %s SDK natives (ported from %s by tools/port_natives.py; do not edit inside)' % (NAMES['dst_short'], NAMES['src_tag']),
             '# %d hooks of their own for the SDK library natives of hand.txt (the source game lists them too).' % len(out)]
    block += out + ['# <<< %s SDK natives' % NAMES['dst_short']]
    with open(args.dst_localized, 'w', encoding='utf-8', newline='\n') as f:
        f.write(own.rstrip('\n') + '\n' + '\n'.join(block) + '\n')
    return rep


FRAME_STORE = re.compile(r'^[rf]\d+,-\d+\(r(1|12)\)$')
CLOSURE_LIMIT = 400

# rr6-nx (2026-12-18): the two games' names, from --src-game / --src-short / --dst-game / --dst-short (the defaults are the
# base's port, PGR4 -> Beautiful Katamari, as before). Used in the output's file names, markers and comments; the switches the
# wrappers ask (RENUT_KATAMARI_SDK_NATIVES, katamari_sdk_natives_off, g_katamari_sdk_off) are the base's and keep their names.
NAMES = {'src_game': 'Project Gotham Racing 4', 'src_short': 'pgr4', 'src_tag': 'PGR4',
         'dst_game': 'Beautiful Katamari', 'dst_short': 'katamari'}


# Port 980 (rr6-nx's sync, 2026-12-19): its three changes, each with a switch. RENUT_PORT_NATIVES_IMPORT_PAIRS=0: a callee
# pair that is one kernel import on both sides refused again ("not a generated function"); RENUT_PORT_NATIVES_SOURCE_MACROS=0:
# the source umbrella's own <X>_ON / <X>_CALL_VIRTUAL macros not carried over. The name options default to the base's port.
IMPORT_PAIRS = os.environ.get('RENUT_PORT_NATIVES_IMPORT_PAIRS', '1') != '0'
SOURCE_MACROS = os.environ.get('RENUT_PORT_NATIVES_SOURCE_MACROS', '1') != '0'


def block_re():
    s = re.escape(NAMES['dst_short'])
    return r'# >>> %s SDK natives.*?# <<< %s SDK natives\n?' % (s, s)


def outside_calls(insns, start):
    """The direct callees of a function ([(index, address)]): bl / bla targets and the targets of an unconditional b that
    leave the function (a tail call, or the shared epilogue helpers of the compiler)."""
    lo, hi = int(start, 16), int(start, 16) + 4 * len(insns)
    out = []
    for i, (m, o) in enumerate(insns):
        if m in ('bl', 'bla', 'b', 'ba') and ADDR.fullmatch(o.strip()):
            t = int(o.strip(), 16)
            if m in ('bl', 'bla') or not (lo <= t < hi):
                out.append((i, '%08X' % t))
    return out


def all_functions(gen, cache):
    """Every function of a generated tree, read once (the closure walks need arbitrary callees)."""
    key = ('all', gen)
    if key not in cache:
        names = gen_names(gen)
        cache[key] = read_functions(gen, set(names.values()))
    return cache[key]


def import_names(gen, cache):
    """{address: name} of a generated tree's import thunks (renut_init.cpp's table names them __imp__<import>)."""
    key = ('imports', gen)
    if key not in cache:
        cache[key] = {addr: name for name, addr in gen_names(gen).items() if name.startswith('__imp__')}
    return cache[key]


def closure_problem(args, sa, ta, hand_body, cache):
    """Rule 1 (the call closure): every function the native's function calls, directly or through other direct calls, must
    be the same code in the target (found by following the call sites of the two functions side by side: the same
    instructions apart from addresses). A callee that is not, or a closure past CLOSURE_LIMIT functions, refuses the native.
    Indirect calls (bctrl) are not followed: the native makes them through the same table slot.
    rr6-nx (2026-12-18, PGR3 -> Ridge Racer 6): a callee pair that is the same kernel / XAM import on both sides (two
    thunks the init table names __imp__<the same import>) is the same code: the host's import, nothing to follow. Before,
    such a pair was "not a generated function", and every native that raises the IRQL or takes a spin lock was refused."""
    seen = {}
    work = [(sa, ta)]
    while work:
        batch = [p for p in work if p not in seen]
        work = []
        if not batch:
            break
        for a, b in batch:
            fs, fd = all_functions(args.src_gen, cache).get(a), all_functions(args.dst_gen, cache).get(b)
            if fs is None or fd is None:
                ia, ib = import_names(args.src_gen, cache).get(a), import_names(args.dst_gen, cache).get(b)
                if IMPORT_PAIRS and fs is None and fd is None and ia and ia == ib:
                    seen[(a, b)] = True
                    continue
                return 'call closure: %s / %s is not a generated function' % (a, b)
            why = pair_function(fs, fd)[1]
            seen[(a, b)] = True
            if why:
                return 'call closure: %s / %s is not the same code (%s)' % (a, b, why)
            cs, cd = outside_calls(fs, a), outside_calls(fd, b)
            if len(cs) != len(cd):
                return 'call closure: %s / %s call different numbers of functions' % (a, b)
            for (i, x), (j, y) in zip(cs, cd):
                if (x, y) not in seen:
                    work.append((x, y))
            if len(seen) + len(work) > CLOSURE_LIMIT:
                return 'call closure past %d functions' % CLOSURE_LIMIT
    cache[('closure', sa)] = sorted(seen)
    return ''


def frame_stores(insns):
    return any(m in ('st', 'stw', 'std', 'stfd', 'stfs', 'stvx') and FRAME_STORE.match(o.replace(' ', ''))
               for m, o in insns)


def frame_problem(hs, a, args, fs, cache, hand_body):
    """Rule 2 (the frame words): the original's statements save the link register and the non-volatile registers below r1
    (stw r12,-8(r1); std r31,-16(r1); the compiler's save helpers store through r12). The generated code marks those stores
    dead and a build may leave them out, but the guard build makes them, and a native that does not write them leaves the
    memory as it was (found in the guard run of Katamari: the link-register word of 82530CE8 and the r31 word of
    8253DBB0 differed against stale stack words). A native is ported only if its function, or a callee it does not call
    itself, has no such store, or the native writes them (REX_DEAD_LR_SAVE / REX_DEAD_SAVE in its code or its helpers).
    Natives marked inexact decline under the guard: it never compares them, so they are not held to this."""
    if re.search(r'(?<![A-Za-z])inexact\b', hand_body):
        return ''
    sa = '%08X' % a
    stores = []
    if frame_stores(fs):
        stores.append(sa)
    called = {c.upper() for c in re.findall(r'(?<![0-9A-Fa-f])(82[0-9A-Fa-f]{6})', hand_body.split('calls=')[1].split()[0])} \
        if 'calls=' in hand_body else set()
    for x, y in cache.get(('closure', sa), []):
        if x == sa or x in called:
            continue
        f = all_functions(args.src_gen, cache).get(x)
        if f and frame_stores(f):
            stores.append(x)
    if not stores:
        return ''
    # does the native, or a helper it uses, write them?
    defs = {}
    for p, u in hs.units:
        for d in u.defs:
            defs.setdefault(d, []).append(u)
    seen, work = set(), [u for p, u in hs.units if a in u.owners]
    while work:
        u = work.pop()
        if id(u) in seen:
            continue
        seen.add(id(u))
        if re.search(r'REX_DEAD_(LR_)?SAVE', u.mtext):
            return ''
        for r in u.refs:
            work.extend(defs.get(r, []))
    return 'the original saves registers below r1 (%s) and the native does not write those words' % ', '.join(stores)


def small_problem(insns, start, most):
    """Port 2077: a function without a loop and with fewer guest instructions than `most` is left out: today's machine copy of one costs less than
    a native. Of 81 such natives in Beautiful Katamari, counted on 2026-12-29 (tools/native_bench/cycles.py), 72 cost as much as the copy or more,
    half of them over 1.5 times as much: the native asks at run time what the generated code already knows. 0: every function is taken."""
    if len(insns) >= most:
        return None
    for k, (name, ops) in enumerate(insns):
        m = re.search(r'0x([0-9a-f]{8})\s*$', ops or '', re.I)
        if name[0] == 'b' and name != 'bl' and m and start <= int(m.group(1), 16) <= start + 4 * k:
            return None  # a loop
    return 'small (%d guest instructions, no loop): the machine copy costs less (--small)' % len(insns)


def run(args):
    pairs_json = json.load(open(args.pairs, encoding='utf-8'))

    def key(x, a, b):
        return x.get(a) or x.get(b)
    all_pairs = [(key(x, 'src', 'pgr4'), key(x, 'dst', 'kat'), x) for x in pairs_json if x.get('how') == 'exact']
    pair_kind = {a: x.get('kind', '') for a, b, x in all_pairs}
    hand = read_hand_block(args.src_hand, args.src_hand_begin, args.src_hand_end)
    hand_by = {a: (body, comment) for a, body, comment in hand}
    order = {a: i for i, (a, body, comment) in enumerate(hand)}
    sdk = {a for a, body, comment in hand if HAND_ID.search(body) and int(HAND_ID.search(body).group(1), 16) == a}
    report = {'refused': {}, 'ported': {}, 'notes': []}

    def refuse(a, why):
        report['refused']['%08X' % a] = why

    wanted_pairs = []
    for a, b, x in all_pairs:
        ia = int(a, 16)
        if ia in sdk:
            wanted_pairs.append((a, b))
        else:
            refuse(ia, 'not a native of the SDK block (an older hand or faster native of the source game)')
    # functions
    src_funcs = read_functions(args.src_gen, [a for a, b, x in all_pairs])
    dst_funcs = read_functions(args.dst_gen, [b for a, b, x in all_pairs])
    amap, exact, inexact = build_map(src_funcs, dst_funcs, [(a, b) for a, b, x in all_pairs])
    for (a, b), why in inexact.items():
        if int(a, 16) in sdk:
            refuse(int(a, 16), 'function pair not exact: ' + why)
    # an independent check of every pair against the finished map
    for a, b in exact:
        why = verify_pair(src_funcs[a], dst_funcs[b], amap.to)
        if why:
            inexact[(a, b)] = 'verify: ' + why
            if int(a, 16) in sdk:
                refuse(int(a, 16), 'function pair does not verify against the map: ' + why)
    exact = [p for p in exact if p not in inexact]
    target_of = {int(a, 16): int(b, 16) for a, b in exact}
    # the target's own natives, and two sources of one target
    # the target's own natives: its hand.txt without the block this tool writes
    dst_hand = set()
    if args.dst_hand:
        own = re.sub(block_re(), '',
                     open(args.dst_hand, encoding='utf-8').read(), flags=re.S)
        for line in own.splitlines():
            t = line.split('#')[0].split()
            if t and re.fullmatch(r'[0-9A-Fa-f]{8}', t[0]):
                dst_hand.add(int(t[0], 16))
    dst_names = set(gen_names(args.dst_gen).keys())
    dst_addrs = set(gen_names(args.dst_gen).values())
    wanted = set()
    taken = {}
    for a, b in sorted(wanted_pairs):
        ia, ib = int(a, 16), int(b, 16)
        if (a, b) not in set(exact):
            continue
        why = small_problem(src_funcs[a], ia, args.small)
        if why:
            refuse(ia, why)
            continue
        if ib in dst_hand:
            refuse(ia, 'the target already has a native for %08X' % ib)
            continue
        if ib in taken:
            refuse(ia, 'the same target function %08X as %08X (that one is ported)' % (ib, taken[ib]))
            continue
        taken[ib] = ia
        wanted.add(ia)
    # hand.txt lines: every address they name must map
    for a in sorted(wanted):
        for v in hand_line_addrs(hand_by[a][0]):
            if v not in amap.to:
                refuse(a, 'its hand.txt line names %08X, which has no counterpart' % v)
                wanted.discard(a)
                break
    # the headers
    files = []
    includes = sdk_groups(args.src_umbrella)
    for inc, comment in includes:
        files.append(os.path.join(args.src_root, inc))
    hs = HeaderSet(files, set(sdk))
    # the call closure and the frame words (see closure_problem and frame_problem)
    closure_cache = {}
    for a in sorted(wanted):
        ia = '%08X' % a
        why = closure_problem(args, ia, '%08X' % target_of[a], hand_by[a][0], closure_cache)
        if not why:
            why = frame_problem(hs, a, args, src_funcs[ia], closure_cache, hand_by[a][0])
        if why:
            refuse(a, why)
            wanted.discard(a)
    ported, refused = decide_all(hs, wanted, amap.to, dst_addrs, dst_names)
    for a, why in refused.items():
        refuse(a, why)
    # the constants of each native must come from its own pair or the pairs of what it names
    produced = {}
    for s, d in amap.votes.items():
        for t, origins in d.items():
            for o in origins:
                produced.setdefault(o, set()).add(s)
    entries = {int(a, 16) for a, b in exact}
    present = native_units(hs)
    for x in sorted(ported):
        allowed = set(produced.get('%08X' % x, set())) | entries | {x}
        seen = set()
        for u in present.get(x, []):
            for v in u.addrs:
                seen.add(v)
        for v in seen:
            if v in entries:
                allowed |= produced.get('%08X' % v, set())
        stray = sorted(v for v in seen if v not in allowed)
        if stray:
            ported.discard(x)
            refuse(x, 'constant %s was produced by no pair of its own or of what it names' % ', '.join('%08X' % v for v in stray))
    if len(ported) != len(wanted) - len([1 for a in wanted if '%08X' % a in report['refused']]):
        pass
    # rerun with the final set so the units' keep flags are those of the ported set
    ported2, refused2 = decide_all(hs, ported, amap.to, dst_addrs, dst_names)
    for a, why in refused2.items():
        refuse(a, why)
    ported = ported2
    need = needed_units(hs)
    # emit
    os.makedirs(args.out_dir, exist_ok=True)
    note = '// Ported by tools/port_natives.py from ' + NAMES['src_tag'] + ' native %s (same instructions, addresses remapped).'
    written = []
    for inc, comment in includes:
        src_path = os.path.join(args.src_root, inc)
        text, mask, units = hs.files[src_path]
        body = emit_units(hs, src_path, units, need, amap.to, ported, note)
        if not any(re.search(r'namespace\s+n_', body) for _ in [0]):
            continue
        dst_name = os.path.basename(inc).replace(NAMES['src_short'] + '_sdk_', NAMES['dst_short'] + '_sdk_')
        head = ('// %s: SDK library natives ported from %s (%s) by tools/port_natives.py.\n'
                '// Written by that tool: do not edit. Only the natives whose function is the same instruction sequence in both\n'
                '// games are here, with every guest address replaced by the target\'s; helpers come along when all their addresses map.\n'
                % (NAMES['dst_game'], NAMES['src_game'], os.path.basename(inc)))
        body = re.sub(r'^.*?(#pragma once)', lambda m: head + '#pragma once', body, count=1, flags=re.S)
        with open(os.path.join(args.out_dir, dst_name), 'w', encoding='utf-8', newline='\n') as f:
            f.write(body.replace('PGR4_SDK_', 'KATAMARI_SDK_') if False else body)
        written.append((dst_name, comment))
    # a header of an earlier run that has no native now is removed
    umbrella = NAMES['dst_short'] + '_sdk_natives.h'
    keep = {n for n, c in written} | {umbrella}
    for f in os.listdir(args.out_dir):
        if re.fullmatch(re.escape(NAMES['dst_short']) + r'_sdk_\w+_natives\.h', f) and f not in keep:
            os.remove(os.path.join(args.out_dir, f))
    # the umbrella
    wr = read_wrappers(args.src_umbrella)
    wlines = []
    for a in sorted(ported, key=lambda v: order[v]):
        line = strip_wrapper(wr[a])
        wlines.append(remap_text(line, mask_text(line), amap.to))
    stubs = [decl_for(w) for w in wlines]
    with open(os.path.join(args.out_dir, umbrella), 'w', encoding='utf-8', newline='\n') as f:
        f.write(umbrella_head())
        f.write('#if defined(RENUT_KATAMARI_SDK_NATIVES)\n\n')
        f.write(UMBRELLA_MACROS)
        f.write(source_macros(args.src_umbrella))
        for name, comment in written:
            f.write('#include "cpu/hot/sdk/%s"  // %s\n' % (name, comment))
        f.write(UMBRELLA_TAIL)
        f.write(source_macros(args.src_umbrella, tail=True))
        f.write('\nnamespace banjo::hand {\n')
        f.write('\n'.join(wlines) + '\n}  // namespace banjo::hand\n')
        f.write('\n#else  // RENUT_KATAMARI_SDK_NATIVES off: the wrappers decline, the recompiled originals run\n\n')
        f.write('namespace banjo::hand {\n' + '\n'.join(stubs) + '\n}  // namespace banjo::hand\n\n#endif\n')
    # hand.txt
    lines = ['# >>> %s SDK natives (ported from %s by tools/port_natives.py; do not edit inside)' % (NAMES['dst_short'], NAMES['src_tag']),
             '# %d natives. id=S<address>: the wrapper of sdk/%s (kill switch RENUT_KATAMARI_SDK_NATIVES).'
             % (len(ported), umbrella)]
    for a in sorted(ported, key=lambda v: order[v]):
        body, comment = hand_by[a]
        lines.append(remap_hand_line(body, comment, amap.to, a))
    lines.append('# <<< %s SDK natives' % NAMES['dst_short'])
    existing = open(args.dst_hand, encoding='utf-8').read() if args.dst_hand else ''
    existing = re.sub(r'\n?' + block_re(), '\n', existing, flags=re.S)
    with open(args.hand_out, 'w', encoding='utf-8', newline='\n') as f:
        f.write(existing.rstrip('\n') + '\n' + '\n'.join(lines) + '\n')
    loc_report = port_localized(args, ported, amap.to, target_of, report)
    # the map
    out = {'source_game': NAMES['src_short'], 'target_game': NAMES['dst_short'],
           'map': {'%08X' % s: '%08X' % t for s, t in sorted(amap.to.items())},
           'conflicts': {'%08X' % s: sorted('%08X' % t for t in ts) for s, ts in sorted(amap.conflicts.items())},
           'pairs': {a: b for a, b in sorted(exact)},
           'ported': ['%08X' % a for a in sorted(ported)],
           'ported_target': {'%08X' % a: '%08X' % target_of[a] for a in sorted(ported)},
           'refused': report['refused'], 'localized': loc_report, 'kinds': {a: pair_kind.get(a, '') for a in ['%08X' % p for p in sorted(ported)]}}
    with open(args.map_out, 'w', encoding='utf-8', newline='\n') as f:
        json.dump(out, f, indent=1, sort_keys=True)
        f.write('\n')
    return out, report


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--src-gen', required=True)
    ap.add_argument('--dst-gen', required=True)
    ap.add_argument('--src-hand', required=True)
    ap.add_argument('--src-hand-begin', default=None, help='text of the comment line that begins the SDK block')
    ap.add_argument('--src-hand-end', default=None)
    ap.add_argument('--dst-hand', default=None, help='the target hand.txt (its natives are kept first and skipped)')
    ap.add_argument('--src-root', required=True, help='the source app/src (the umbrella names cpu/hot/sdk/...)')
    ap.add_argument('--src-umbrella', required=True)
    ap.add_argument('--pairs', required=True, help='JSON list of {pgr4|src, kat|dst, how, kind}')
    ap.add_argument('--out-dir', required=True)
    ap.add_argument('--hand-out', required=True)
    ap.add_argument('--map-out', required=True)
    ap.add_argument('--src-localized', default=None, help='the source localized.txt (its lines of the ported natives)')
    ap.add_argument('--dst-localized', default=None, help='the target localized.txt (written back with the block)')
    ap.add_argument('--small', type=int, default=45, help='leave out functions without a loop and with fewer guest instructions (0: none)')
    ap.add_argument('--src-game', default=NAMES['src_game'], help='the source game\'s name (comments)')
    ap.add_argument('--src-short', default=NAMES['src_short'], help='its file prefix (<short>_sdk_*_natives.h)')
    ap.add_argument('--src-tag', default=NAMES['src_tag'], help='its tag in the comments (PGR4, PGR3, ...)')
    ap.add_argument('--dst-game', default=NAMES['dst_game'], help='the target game\'s name (comments)')
    ap.add_argument('--dst-short', default=NAMES['dst_short'], help='its file prefix and the hand.txt block\'s marker')
    args = ap.parse_args()
    NAMES.update(src_game=args.src_game, src_short=args.src_short, src_tag=args.src_tag, dst_game=args.dst_game,
                 dst_short=args.dst_short)
    out, report = run(args)
    print('map: %d entries, %d conflicts' % (len(out['map']), len(out['conflicts'])))
    print('ported: %d; refused: %d' % (len(out['ported']), len(out['refused'])))


if __name__ == '__main__':
    main()
