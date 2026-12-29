#!/usr/bin/env python3
"""a64_on_pc.py ELF NAMESPACE OUT.cpp ROOT...: the console's machine code as C++ for the PC, to run two versions of a library's functions
over the same inputs and compare them bit for bit (port 1681: opus_bits_test.py), and to count their instructions.

ELF: linked statically at an address of its own (-Ttext-segment, no relocations left). Every function reachable from the ROOTs through
direct calls (a ROOT of *: every function, and calls through registers work too) becomes a C++ function on a struct of registers (a64_on_pc.h); memory is the PC's own, with the ELF's segments loaded at their
addresses. malloc, memcpy and their like are the PC's. An instruction this file does not know, or a jump through a register to no known place, ends the
translation (or, on a way never taken, the run) with its name: nothing is guessed."""
import re
import subprocess
import sys

OBJDUMP = 'aarch64-none-elf-objdump'
HOST = {'malloc', 'free', 'calloc', 'realloc', 'abort', 'fprintf', 'fwrite', 'memcpy', 'memmove', 'memset'}
# Routines an inline asm goes to with the way back in x17 (`adr x17, 1f; b NAME; 1:`): a call here, their `br x17` a return.
BACK_X17 = {'RexQuietDenormal', 'RexDenormalSingle'}
COND = {'eq': 's.z', 'ne': '!s.z', 'cs': 's.c', 'cc': '!s.c', 'mi': 's.n', 'pl': '!s.n', 'vs': 's.o', 'vc': '!s.o', 'hi': '(s.c && !s.z)',
        'ls': '!(s.c && !s.z)', 'ge': '(s.n == s.o)', 'lt': '(s.n != s.o)', 'gt': '(!s.z && s.n == s.o)', 'le': '!(!s.z && s.n == s.o)', 'al': 'true'}
LANE = {'b': ('b', 16), 'h': ('h', 8), 's': ('s', 4), 'd': ('d', 2)}
SIZE = {'b': 1, 'h': 2, 's': 4, 'd': 8, 'q': 16}


class Unknown(Exception):
    pass


def functions(elf, objdump):
    text = subprocess.run([objdump, '-d', '--no-show-raw-insn', '-M', 'no-aliases', elf], capture_output=True, text=True, check=True).stdout
    found, code = {}, None
    for line in text.splitlines():
        m = re.match(r'([0-9a-f]+) <([^>]+)>:$', line)
        if m:
            code = []
            found[int(m[1], 16)] = (m[2], code)
            continue
        m = re.match(r'\s*([0-9a-f]+):\t(\S+)\s*(.*)$', line)
        if m and code is not None:
            code.append((int(m[1], 16), m[2], re.sub(r'\s*(//|<).*$', '', m[3]).strip()))
    return found


def split(r):
    """operands, with [..] and {..} kept whole"""
    out, depth, cur = [], 0, ''
    for ch in r:
        if ch in '[{':
            depth += 1
        elif ch in ']}':
            depth -= 1
        if ch == ',' and depth == 0:
            out.append(cur.strip())
            cur = ''
        else:
            cur += ch
    if cur.strip():
        out.append(cur.strip())
    return out


def imm(t):
    t = t.lstrip('#')
    return float(t) if re.search(r'\.|e[+-]', t) and not t.startswith('0x') else int(t, 0)


def lit(v, bits=64):
    return '0x%xull' % (v & ((1 << bits) - 1))


def reg(t):
    """an integer register's value"""
    if t in ('wzr', 'xzr'):
        return '0ull' if t[0] == 'x' else '0u'
    if t in ('sp', 'wsp'):
        return 's.x[31]' if t == 'sp' else 'uint32_t(s.x[31])'
    m = re.fullmatch(r'([wx])(\d+)', t)
    if not m:
        raise Unknown(t)
    return ('s.x[%s]' if m[1] == 'x' else 'uint32_t(s.x[%s])') % m[2]


def setr(t, e):
    if t in ('wzr', 'xzr'):
        return '(void)(%s);' % e
    if t == 'sp':
        return 's.x[31] = %s;' % e
    m = re.fullmatch(r'([wx])(\d+)', t)
    if not m:
        raise Unknown(t)
    return ('s.x[%s] = uint64_t(%s);' if m[1] == 'x' else 's.x[%s] = uint32_t(%s);') % (m[2], e)


def shifted(value, t, wide):
    """a second operand: ['w1', 'lsl #2'] and the like"""
    if not t:
        return value
    m = re.fullmatch(r'(lsl|lsr|asr|ror|sxtw|uxtw|sxtb|uxtb|sxth|uxth|sxtx|uxtx)(?: #(\S+))?', t)
    if not m:
        raise Unknown(t)
    n = int(m[2], 0) if m[2] else 0
    u, i = ('uint64_t', 'int64_t') if wide else ('uint32_t', 'int32_t')
    if m[1] == 'lsl':
        return '%s(%s(%s) << %d)' % (u, u, value, n)
    if m[1] == 'lsr':
        return '%s(%s(%s) >> %d)' % (u, u, value, n)
    if m[1] == 'asr':
        return '%s(%s(%s) >> %d)' % (u, i, value, n)
    if m[1] == 'ror':
        return 'Ror<%s>(%s, %d)' % (u, value, n)
    ty = {'sxtw': 'int32_t', 'uxtw': 'uint32_t', 'sxtb': 'int8_t', 'uxtb': 'uint8_t', 'sxth': 'int16_t', 'uxth': 'uint16_t', 'sxtx': 'int64_t', 'uxtx': 'uint64_t'}[m[1]]
    return '%s(%s(%s(%s)) << %d)' % (u, i if m[1][0] == 's' else u, ty, value, n)


def address(t, rest):
    """(address, what follows it): [x1, #8]!, [x1], #8, [x1, x2, lsl #3]"""
    m = re.fullmatch(r'\[([^\]]*)\](!?)', t)
    if not m:
        raise Unknown(t)
    p = [a.strip() for a in m[1].split(',')]
    base = reg(p[0])
    if m[2]:
        return base, '%s += %s; ' % (base, lit(imm(p[1]))), ''
    if rest:
        return base, '', ' %s += %s;' % (base, lit(imm(rest[0])) if rest[0][0] == '#' else reg(rest[0]))
    if len(p) == 1:
        return base, '', ''
    if p[1][0] == '#':
        return '%s + %s' % (base, lit(imm(p[1]))), '', ''
    return '%s + %s' % (base, shifted(reg(p[1]), p[2] if len(p) > 2 else '', True)), '', ''


def scalar(t):
    """a floating or vector register by its width: (letter, number)"""
    m = re.fullmatch(r'([bhsdq])(\d+)', t)
    return (m[1], m[2]) if m else None


def vec(t):
    """v1.4s, v1.s[2]: (number, lane letter, lanes, index)"""
    m = re.fullmatch(r'v(\d+)\.(\d*)([bhsd])(?:\[(\d+)\])?', t)
    if not m:
        raise Unknown(t)
    return m[1], m[3], int(m[2]) if m[2] else 0, int(m[4]) if m[4] else -1


FTYPE = {'s': 'float', 'd': 'double'}
UTYPE = {'b': 'uint8_t', 'h': 'uint16_t', 's': 'uint32_t', 'd': 'uint64_t'}
ITYPE = {'b': 'int8_t', 'h': 'int16_t', 's': 'int32_t', 'd': 'int64_t'}
WIDER = {'b': 'h', 'h': 's', 's': 'd'}
SFP2 = {'fadd': 'a + b', 'fsub': 'a - b', 'fmul': 'a * b', 'fdiv': 'a / b', 'fnmul': '-(a * b)', 'fmaxnm': 'MaxNm(a, b)', 'fminnm': 'MinNm(a, b)', 'fmax': 'MaxNm(a, b)',
        'fmin': 'MinNm(a, b)', 'fabd': 'Abs(a - b)'}
SFP1 = {'fmov': 'a', 'fabs': 'Abs(a)', 'fneg': 'Neg(a)', 'fsqrt': 'std::sqrt(a)', 'frinta': 'std::round(a)', 'frintm': 'std::floor(a)', 'frintp': 'std::ceil(a)',
        'frintz': 'std::trunc(a)', 'frintn': 'std::nearbyint(a)', 'frintx': 'std::nearbyint(a)', 'frinti': 'std::nearbyint(a)'}
SFP3 = {'fmadd': 'std::fma(a, b, c)', 'fmsub': 'std::fma(Neg(a), b, c)', 'fnmadd': 'std::fma(Neg(a), b, Neg(c))', 'fnmsub': 'std::fma(a, b, Neg(c))'}
VFP2 = {'fadd': 'a + b', 'fsub': 'a - b', 'fmul': 'a * b', 'fdiv': 'a / b', 'fmla': 'std::fma(a, b, o)', 'fmls': 'std::fma(Neg(a), b, o)', 'fmaxnm': 'MaxNm(a, b)',
        'fminnm': 'MinNm(a, b)', 'fmax': 'MaxNm(a, b)', 'fmin': 'MinNm(a, b)', 'fabd': 'Abs(a - b)'}
VCMP = {'fcmgt': 'a > b', 'fcmge': 'a >= b', 'fcmeq': 'a == b', 'facgt': 'Abs(a) > Abs(b)', 'facge': 'Abs(a) >= Abs(b)', 'fcmlt': 'a < b', 'fcmle': 'a <= b'}
ICMP = {'cmgt': ('I', 'a > b'), 'cmge': ('I', 'a >= b'), 'cmeq': ('U', 'a == b'), 'cmhi': ('U', 'a > b'), 'cmhs': ('U', 'a >= b'), 'cmlt': ('I', 'a < b'), 'cmle': ('I', 'a <= b'),
        'cmtst': ('U', '(a & b) != 0')}
VINT = {'add': ('U', 'a + b'), 'sub': ('U', 'a - b'), 'mul': ('U', 'uint64_t(a) * b'), 'mla': ('U', 'o + uint64_t(a) * b'), 'mls': ('U', 'o - uint64_t(a) * b'),
        'smax': ('I', 'a > b ? a : b'), 'smin': ('I', 'a < b ? a : b'), 'umax': ('U', 'a > b ? a : b'), 'umin': ('U', 'a < b ? a : b'), 'sqadd': ('I', 'Sat<T>(__int128(a) + b)'),
        'sqsub': ('I', 'Sat<T>(__int128(a) - b)'), 'uqadd': ('U', 'Sat<T>(__int128(a) + b)'), 'uqsub': ('U', 'Sat<T>(__int128(a) - b)'), 'sabd': ('I', 'a > b ? a - b : b - a'),
        'sqdmulh': ('I', 'Sat<T>((__int128(a) * b * 2) >> (8 * sizeof(T)))'), 'sqrdmulh': ('I', 'Sat<T>((__int128(a) * b * 2 + (__int128(1) << (8 * sizeof(T) - 1))) >> (8 * sizeof(T)))'),
        'sshl': ('I', 'Shl(a, int8_t(b), false)'), 'ushl': ('U', 'Shl(a, int8_t(b), false)'), 'srshl': ('I', 'Shl(a, int8_t(b), true)'), 'urshl': ('U', 'Shl(a, int8_t(b), true)')}
VBIT = {'and': 'a & b', 'orr': 'a | b', 'eor': 'a ^ b', 'bic': 'a & ~b', 'orn': 'a | ~b', 'bsl': '(o & a) | (~o & b)', 'bit': '(o & ~b) | (a & b)', 'bif': '(o & b) | (a & ~b)'}


def lanes(d, letter, n, body, clear=True):
    """a new register's lanes [i] of `letter`, then written (the rest 0)"""
    return '{ V r{}; for (int i = 0; i < %d; ++i) { %s } s.v[%s] = r; }' % (n, body, d)


def simd(op, o):
    d, dl, dn, di = vec(o[0])
    if op in ('fadd', 'fsub', 'fmul', 'fdiv', 'fmla', 'fmls', 'fmaxnm', 'fminnm', 'fmax', 'fmin', 'fabd'):
        a, b = vec(o[1]), vec(o[2])
        t = FTYPE[dl]
        return lanes(d, dl, dn, 'const %s a = s.v[%s].f%s[i], b = s.v[%s].f%s[%s], o = s.v[%s].f%s[i]; (void)o; r.f%s[i] = %s;' %
                     (t, a[0], dl, b[0], dl, 'i' if b[3] < 0 else b[3], d, dl, dl, VFP2[op]))
    if op in SFP1 and op != 'fmov':
        return lanes(d, dl, dn, 'const %s a = s.v[%s].f%s[i]; r.f%s[i] = %s;' % (FTYPE[dl], vec(o[1])[0], dl, dl, SFP1[op]))
    if op in VCMP:
        b = 'const %s b = 0;' % FTYPE[dl] if o[2][0] == '#' else 'const %s b = s.v[%s].f%s[i];' % (FTYPE[dl], vec(o[2])[0], dl)
        return lanes(d, dl, dn, 'const %s a = s.v[%s].f%s[i]; %s r.u%s[i] = %s ? ~%s(0) : 0;' % (FTYPE[dl], vec(o[1])[0], dl, b, dl, VCMP[op], UTYPE[dl]))
    if op in ICMP:
        k, e = ICMP[op]
        t = (ITYPE if k == 'I' else UTYPE)[dl]
        b = 'const %s b = 0;' % t if o[2][0] == '#' else 'const %s b = %s(s.v[%s].u%s[i]);' % (t, t, vec(o[2])[0], dl)
        return lanes(d, dl, dn, 'const %s a = %s(s.v[%s].u%s[i]); %s r.u%s[i] = (%s) ? %s(~0ull) : 0;' % (t, t, vec(o[1])[0], dl, b, dl, e, UTYPE[dl]))
    if op in VINT and len(o) == 3 and o[2][0] == 'v':
        k, e = VINT[op]
        t = (ITYPE if k == 'I' else UTYPE)[dl]
        b = vec(o[2])
        return lanes(d, dl, dn, 'using T = %s; const T a = T(s.v[%s].u%s[i]), b = T(s.v[%s].u%s[%s]), o = T(s.v[%s].u%s[i]); (void)o; r.u%s[i] = %s(%s);' %
                     (t, vec(o[1])[0], dl, b[0], dl, 'i' if b[3] < 0 else b[3], d, dl, dl, UTYPE[dl], e))
    if op in VBIT and dl == 'b':
        return lanes(d, 'b', dn, 'const uint8_t a = s.v[%s].ub[i], b = s.v[%s].ub[i], o = s.v[%s].ub[i]; (void)o; r.ub[i] = uint8_t(%s);' %
                     (vec(o[1])[0], vec(o[2])[0], d, VBIT[op]))
    if op in ('not', 'neg', 'abs', 'cnt', 'clz'):
        e = {'not': '~a', 'neg': '-a', 'abs': 'a < 0 ? -a : a', 'cnt': '__builtin_popcount(uint8_t(a))', 'clz': 'Clz(a)'}[op]
        return lanes(d, dl, dn, 'const %s a = %s(s.v[%s].u%s[i]); r.u%s[i] = %s(%s);' % (ITYPE[dl], ITYPE[dl], vec(o[1])[0], dl, dl, UTYPE[dl], e))
    if op in ('orr', 'bic') and o[1][0] == '#':  # an immediate
        sh = int(re.search(r'#(\d+)', o[2])[1]) if len(o) > 2 else 0
        v = imm(o[1]) << sh
        return lanes(d, dl, dn, 'r.u%s[i] = %s(s.v[%s].u%s[i] %s %s);' % (dl, UTYPE[dl], d, dl, '|' if op == 'orr' else '& ~', lit(v)))
    if op in ('movi', 'mvni', 'fmov') and o[1][0] == '#':
        v = imm(o[1])
        if op == 'fmov':
            return lanes(d, dl, dn, 'r.f%s[i] = %r;' % (dl, float(v)))
        if len(o) > 2:
            m = re.fullmatch(r'(lsl|msl) #(\d+)', o[2])
            v = v << int(m[2]) | ((1 << int(m[2])) - 1 if m[1] == 'msl' else 0)
        return lanes(d, dl, dn, 'r.u%s[i] = %s(%s%s);' % (dl, UTYPE[dl], '~' if op == 'mvni' else '', lit(v)))
    if op == 'dup':
        if o[1][0] in 'wx':
            return '{ const uint64_t a = %s; %s }' % (reg(o[1]), lanes(d, dl, dn, 'r.u%s[i] = %s(a);' % (dl, UTYPE[dl])))
        a = vec(o[1])
        return lanes(d, dl, dn, 'r.u%s[i] = s.v[%s].u%s[%d];' % (dl, a[0], dl, a[3]))
    if op == 'ins':
        if o[1][0] in 'wx':
            return 's.v[%s].u%s[%d] = %s(%s);' % (d, dl, di, UTYPE[dl], reg(o[1]))
        a = vec(o[1])
        return 's.v[%s].u%s[%d] = s.v[%s].u%s[%d];' % (d, dl, di, a[0], dl, a[3])
    if op == 'ext':
        n = dn
        return '{ uint8_t t[32]; std::memcpy(t, &s.v[%s], %d); std::memcpy(t + %d, &s.v[%s], %d); V r{}; std::memcpy(&r, t + %d, %d); s.v[%s] = r; }' % (
            vec(o[1])[0], n, n, vec(o[2])[0], n, imm(o[3]), n, d)
    if op in ('zip1', 'zip2', 'uzp1', 'uzp2', 'trn1', 'trn2'):
        e = {'zip1': 'i / 2', 'zip2': 'i / 2 + n / 2', 'trn1': 'i & ~1', 'trn2': 'i | 1'}
        a, b = vec(o[1])[0], vec(o[2])[0]
        if op[:3] == 'uzp':
            k = int(op[3]) - 1
            return lanes(d, dl, dn, 'const int n = %d; r.u%s[i] = i < n / 2 ? s.v[%s].u%s[2 * i + %d] : s.v[%s].u%s[2 * (i - n / 2) + %d];' % (dn, dl, a, dl, k, b, dl, k))
        return lanes(d, dl, dn, 'const int n = %d; (void)n; r.u%s[i] = s.v[i & 1 ? %s : %s].u%s[%s];' % (dn, dl, b, a, dl, e[op]))
    if op in ('rev64', 'rev32', 'rev16'):
        per = int(op[3:]) // 8 // SIZE[dl]
        return lanes(d, dl, dn, 'r.u%s[i] = s.v[%s].u%s[i ^ %d];' % (dl, vec(o[1])[0], dl, per - 1))
    if op in ('addp', 'faddp', 'smaxp', 'sminp', 'umaxp', 'uminp', 'fmaxnmp', 'fminnmp', 'fmaxp', 'fminp'):
        f = op[0] == 'f'
        t = FTYPE[dl] if f else (ITYPE if op[0] == 's' else UTYPE)[dl]
        m = 'f' if f else 'u'
        e = {'addp': 'a + b', 'faddp': 'a + b'}.get(op) or ('MaxNm(a, b)' if 'max' in op else 'MinNm(a, b)')
        return lanes(d, dl, dn, 'const V& q = s.v[i < %d ? %s : %s]; const int k = 2 * (i %% %d); const %s a = %s(q.%s%s[k]), b = %s(q.%s%s[k + 1]); r.%s%s[i] = %s;' %
                     (dn // 2, vec(o[1])[0], vec(o[2])[0], dn // 2, t, t, m, dl, t, m, dl, m, dl, e))
    base, high = (op[:-1], True) if op[-1] == '2' else (op, False)
    if base in ('sshll', 'ushll', 'sxtl', 'uxtl'):
        a = vec(o[1])
        t = (ITYPE if base[0] == 's' else UTYPE)
        sh = imm(o[2]) if len(o) > 2 else 0
        return lanes(d, dl, dn, 'r.u%s[i] = %s(%s(%s(s.v[%s].u%s[i + %d])) << %d);' % (dl, UTYPE[dl], t[dl], t[a[1]], a[0], a[1], dn if high else 0, sh))
    if base in ('smull', 'umull', 'smlal', 'umlal', 'smlsl', 'umlsl', 'saddl', 'uaddl', 'ssubl', 'usubl', 'sabdl', 'sqdmull', 'sqdmlal', 'sqdmlsl'):
        a, b = vec(o[1]), vec(o[2])
        t = (ITYPE if base[0] == 's' else UTYPE)
        e = {'mull': 'a * b', 'mlal': 'o + a * b', 'mlsl': 'o - a * b', 'addl': 'a + b', 'subl': 'a - b', 'abdl': 'a > b ? a - b : b - a'}.get(base[1:])
        if base.startswith('sqdm'):
            e = {'sqdmull': 'Sat<T>(__int128(a) * b * 2)', 'sqdmlal': 'Sat<T>(__int128(o) + Sat<T>(__int128(a) * b * 2))', 'sqdmlsl': 'Sat<T>(__int128(o) - Sat<T>(__int128(a) * b * 2))'}[base]
        return lanes(d, dl, dn, 'using T = %s; const T a = %s(s.v[%s].u%s[i + %d]), b = %s(s.v[%s].u%s[%s]), o = T(s.v[%s].u%s[i]); (void)o; r.u%s[i] = %s(%s);' %
                     (t[dl], t[a[1]], a[0], a[1], dn if high else 0, t[a[1]], b[0], b[1], b[3] if b[3] >= 0 else 'i + %d' % (dn if high else 0), d, dl, dl, UTYPE[dl], e))
    if base in ('saddw', 'uaddw', 'ssubw', 'usubw'):
        a, b = vec(o[1]), vec(o[2])
        t = (ITYPE if base[0] == 's' else UTYPE)
        return lanes(d, dl, dn, 'r.u%s[i] = %s(s.v[%s].u%s[i] %s %s(%s(s.v[%s].u%s[i + %d])));' % (dl, UTYPE[dl], a[0], dl, '+' if 'add' in base else '-', t[dl], t[b[1]], b[0], b[1], dn if high else 0))
    if base in ('addhn', 'subhn', 'raddhn', 'rsubhn'):
        a, b = vec(o[1]), vec(o[2])
        half, bits = dn // 2 if high else 0, 8 * SIZE[dl]
        body = 'r.u%s[i + %d] = %s((uint64_t(s.v[%s].u%s[i]) %s s.v[%s].u%s[i] + %s) >> %d);' % (dl, half, UTYPE[dl], a[0], a[1], '+' if 'add' in base else '-', b[0], b[1],
                                                                                          lit(1 << (bits - 1)) if base[0] == 'r' else '0', bits)
        return '{ V r{}; %sfor (int i = 0; i < %d; ++i) { %s } s.v[%s] = r; }' % ('r.ud[0] = s.v[%s].ud[0]; ' % d if high else '', half or dn, body, d)
    if base in ('xtn', 'sqxtn', 'uqxtn', 'sqxtun', 'shrn', 'rshrn'):
        a = vec(o[1])
        sg = base in ('sqxtn', 'sqxtun')
        t = (ITYPE if sg else UTYPE)[a[1]]
        sh = imm(o[2]) if len(o) > 2 else 0
        e = 'Sat<%s>(__int128(a))' % (ITYPE if base == 'sqxtn' else UTYPE)[dl] if 'q' in base else '(a + (%s)) >> %d' % ('1ull << %d' % (sh - 1) if base == 'rshrn' else '0', sh)
        half = dn // 2 if high else 0
        body = 'const %s a = %s(s.v[%s].u%s[i]); r.u%s[i + %d] = %s(%s);' % (t, t, a[0], a[1], dl, half, UTYPE[dl], e)
        return '{ V r{}; %sfor (int i = 0; i < %d; ++i) { %s } s.v[%s] = r; }' % ('r.ud[0] = s.v[%s].ud[0]; ' % d if high else '', half or dn, body, d)
    if op in ('shl', 'sshr', 'ushr', 'srshr', 'urshr', 'ssra', 'usra', 'sli', 'sri'):
        a, n = vec(o[1])[0], imm(o[2])
        u, i, w = UTYPE[dl], ITYPE[dl], 8 * SIZE[dl]
        src = 's.v[%s].u%s[i]' % (a, dl)
        e = {'shl': '%s << %d' % (src, n), 'sshr': '%s(%s) >> %d' % (i, src, min(n, w - 1)), 'ushr': n < w and '%s >> %d' % (src, n) or '0',
             'ssra': 's.v[%s].u%s[i] + (%s(%s) >> %d)' % (d, dl, i, src, min(n, w - 1)), 'usra': 's.v[%s].u%s[i] + (%s)' % (d, dl, n < w and '%s >> %d' % (src, n) or '0'),
             'srshr': 'Shl(%s(%s), %d, true)' % (i, src, -n), 'urshr': 'Shl(%s, %d, true)' % (src, -n),
             'sli': '(%s << %d) | (s.v[%s].u%s[i] & %s)' % (src, n, d, dl, lit((1 << n) - 1)),
             'sri': '%s | (s.v[%s].u%s[i] & ~%s)' % (n < w and '(%s >> %d)' % (src, n) or '0', d, dl, lit((1 << (w - n)) - 1))}[op]
        return lanes(d, dl, dn, 'r.u%s[i] = %s(%s);' % (dl, u, e))
    if op in ('sadalp', 'uadalp', 'saddlp', 'uaddlp'):
        a = vec(o[1])
        t = (ITYPE if op[0] == 's' else UTYPE)[a[1]]
        return lanes(d, dl, dn, 'r.u%s[i] = %s(%s%s(s.v[%s].u%s[2 * i]) + %s(s.v[%s].u%s[2 * i + 1]));' % (
            dl, UTYPE[dl], 's.v[%s].u%s[i] + ' % (d, dl) if 'adalp' in op else '', t, a[0], a[1], t, a[0], a[1]))
    if op in ('scvtf', 'ucvtf'):
        t = (ITYPE if op[0] == 's' else UTYPE)[dl]
        sc = ' / %s(1ull << %d)' % (FTYPE[dl], imm(o[2])) if len(o) > 2 else ''
        return lanes(d, dl, dn, 'r.f%s[i] = %s(%s(s.v[%s].u%s[i]))%s;' % (dl, FTYPE[dl], t, vec(o[1])[0], dl, sc))
    m = re.fullmatch(r'fcvt([nmpza])([su])', op)
    if m:
        t = (ITYPE if m[2] == 's' else UTYPE)[dl]
        return lanes(d, dl, dn, "r.u%s[i] = %s(ToInt<%s>(s.v[%s].f%s[i], '%s'));" % (dl, UTYPE[dl], t, vec(o[1])[0], dl, m[1]))
    if op in ('fcvtl', 'fcvtl2'):
        return lanes(d, dl, dn, 'r.fd[i] = double(s.v[%s].fs[i + %d]);' % (vec(o[1])[0], 2 if op[-1] == '2' else 0))
    if op == 'fcvtn':
        return lanes(d, dl, 2, 'r.fs[i] = float(s.v[%s].fd[i]);' % vec(o[1])[0])
    if op == 'fcvtn2':
        return '{ V r{}; r.ud[0] = s.v[%s].ud[0]; for (int i = 0; i < 2; ++i) r.fs[i + 2] = float(s.v[%s].fd[i]); s.v[%s] = r; }' % (d, vec(o[1])[0], d)
    if op == 'frecpe' or op == 'frsqrte':
        raise Unknown(op)
    if op == 'tbl':
        names = o[1].strip('{}')
        run = re.fullmatch(r'v(\d+)\.16b-v(\d+)\.16b', names)
        t = [str(k % 32) for k in range(int(run[1]), int(run[1]) + (int(run[2]) - int(run[1])) % 32 + 1)] if run else [vec(a.strip())[0] for a in names.split(',')]
        return '{ uint8_t t[%d]; %s V r{}; for (int i = 0; i < %d; ++i) { const unsigned k = s.v[%s].ub[i]; r.ub[i] = k < sizeof(t) ? t[k] : 0; } s.v[%s] = r; }' % (
            16 * len(t), ' '.join('std::memcpy(t + %d, &s.v[%s], 16);' % (16 * i, r) for i, r in enumerate(t)), dn, vec(o[2])[0], d)
    raise Unknown(op)


def structure(op, o):
    """ld1, st1, ld2, ..."""
    names = o[0]
    index = -1
    m = re.fullmatch(r'\{([^}]*)\}(?:\[(\d+)\])?', names)
    if not m:
        raise Unknown(names)
    if m[2]:
        index = int(m[2])
    regs = []
    for a in m[1].split(','):
        r = [x.strip() for x in a.split('-')]
        if len(r) == 2:
            lo, hi = int(re.match(r'v(\d+)', r[0])[1]), int(re.match(r'v(\d+)', r[1])[1])
            regs += [str(k % 32) for k in range(lo, hi + 1 if hi >= lo else hi + 33)]
        else:
            regs.append(re.match(r'v(\d+)', r[0])[1])
    m = re.search(r'\.(\d*)([bhsd])', names)
    n, lane = int(m[1] or 0), m[2]
    at, before, after = address(o[1], o[2:])
    k = int(op[2])
    size = SIZE[lane]
    load = op[0] == 'l'
    out = '{ const uint64_t a = %s; %s' % (at, before)
    if op[3:] == 'r':
        for j, r in enumerate(regs):
            out += '{ V r{}; %s e; std::memcpy(&e, At(a + %d), %d); for (int i = 0; i < %d; ++i) r.u%s[i] = e; s.v[%s] = r; } ' % (UTYPE[lane], j * size, size, n, lane, r)
    elif index >= 0 or not n:
        for j, r in enumerate(regs):
            p = '&s.v[%s].u%s[%d]' % (r, lane, index)
            out += ('std::memcpy(%s, At(a + %d), %d); ' if load else 'std::memcpy(At(a + {1}), {0}, {2}); '.replace('{0}', '%s').replace('{1}', '%d').replace('{2}', '%d')) % (
                (p, j * size, size) if load else (j * size, p, size))
    else:
        if load:
            out += 'V r[%d]{}; ' % len(regs)
        for j, r in enumerate(regs):
            if k == 1:
                off = '%d + i * %d' % (j * n * size, size)
            else:
                off = '(i * %d + %d) * %d' % (k, j, size)
            out += 'for (int i = 0; i < %d; ++i) ' % n
            out += 'std::memcpy(&r[%d].u%s[i], At(a + %s), %d); ' % (j, lane, off, size) if load else 'std::memcpy(At(a + %s), &s.v[%s].u%s[i], %d); ' % (off, r, lane, size)
        if load:
            out += ' '.join('s.v[%s] = r[%d];' % (r, j) for j, r in enumerate(regs))
    return out + after + ' }'


LOADS = {'ldar': None, 'ldaxr': None, 'ldxr': None, 'ldr': None, 'ldur': None, 'ldrb': 'uint8_t', 'ldurb': 'uint8_t', 'ldrh': 'uint16_t', 'ldurh': 'uint16_t', 'ldrsb': 'int8_t', 'ldursb': 'int8_t', 'ldrsh': 'int16_t',
         'ldursh': 'int16_t', 'ldrsw': 'int32_t', 'ldursw': 'int32_t'}
STORES = {'stlr': None, 'str': None, 'stur': None, 'strb': 'uint8_t', 'sturb': 'uint8_t', 'strh': 'uint16_t', 'sturh': 'uint16_t'}


def one(op, r):
    """the C++ of one instruction that is no branch"""
    o = split(r)
    if op == 'hint' or op in ('prfm', 'prfum', 'nop', 'dmb', 'yield'):
        return ';'
    if op == 'udf' or op == 'brk':
        return 'Trap("%s");' % op
    # memory
    if op in LOADS:
        at, before, after = address(o[1], o[2:])
        f = scalar(o[0])
        if f:
            return '{ %sV r{}; std::memcpy(&r, At(%s), %d); s.v[%s] = r;%s }' % (before, at, SIZE[f[0]], f[1], after)
        ty = LOADS[op] or ('uint64_t' if o[0][0] == 'x' else 'uint32_t')
        wide = ('int64_t' if o[0][0] == 'x' else 'int32_t') if ty[0] == 'i' else ''
        return '{ %s%s t; std::memcpy(&t, At(%s), sizeof(t));%s %s }' % (before, ty, at, after, setr(o[0], '%s(t)' % wide))
    if op in ('stxr', 'stlxr'):  # one thread: it always succeeds
        return one('str', '%s, %s' % (o[1], o[2]))[:-1] + ' %s }' % setr(o[0], '0u')
    if op in STORES:
        at, before, after = address(o[1], o[2:])
        f = scalar(o[0])
        if f:
            return '{ %sstd::memcpy(At(%s), &s.v[%s], %d);%s }' % (before, at, f[1], SIZE[f[0]], after)
        ty = STORES[op] or ('uint64_t' if o[0][0] == 'x' else 'uint32_t')
        return '{ const %s t = %s(%s); %sstd::memcpy(At(%s), &t, sizeof(t));%s }' % (ty, ty, reg(o[0]), before, at, after)
    if op in ('ldp', 'stp', 'ldpsw', 'ldnp', 'stnp'):
        at, before, after = address(o[2], o[3:])
        f = scalar(o[0])
        if f:
            g, n = scalar(o[1]), SIZE[f[0]]
            if op[0] == 'l':
                return '{ %sV r{}, q{}; std::memcpy(&r, At(%s), %d); std::memcpy(&q, At(%s + %d), %d); s.v[%s] = r; s.v[%s] = q;%s }' % (before, at, n, at, n, n, f[1], g[1], after)
            return '{ %sstd::memcpy(At(%s), &s.v[%s], %d); std::memcpy(At(%s + %d), &s.v[%s], %d);%s }' % (before, at, f[1], n, at, n, g[1], n, after)
        ty = 'uint64_t' if o[0][0] == 'x' else 'uint32_t'
        if op == 'ldpsw':
            ty = 'int32_t'
        if op[0] == 'l':
            return '{ %s%s t[2]; std::memcpy(t, At(%s), sizeof(t));%s %s %s }' % (before, ty, at, after, setr(o[0], 't[0]'), setr(o[1], 't[1]'))
        return '{ const %s t[2] = {%s, %s}; %sstd::memcpy(At(%s), t, sizeof(t));%s }' % (ty, reg(o[0]), reg(o[1]), before, at, after)
    if re.fullmatch(r'(ld|st)[1234]r?', op):
        return structure(op, o)
    # vectors
    if o and o[0][0] == 'v':
        return simd(op, o)
    f = scalar(o[0]) if o else None
    if op in ('fcmp', 'fcmpe', 'fccmp', 'fccmpe'):
        t, a = FTYPE[f[0]], 's.v[%s].f%s[0]' % (f[1], f[0])
        b = '0' if o[1][0] == '#' else 's.v[%s].f%s[0]' % (scalar(o[1])[1], f[0])
        go = 'FCmp<%s>(s, %s, %s);' % (t, a, b)
        if op.startswith('fccmp'):
            v = imm(o[2])
            return 'if (%s) { %s } else { s.n = %d; s.z = %d; s.c = %d; s.o = %d; }' % (COND[o[3]], go, v >> 3 & 1, v >> 2 & 1, v >> 1 & 1, v & 1)
        return go
    if f and op not in ('dup', 'movi') and f[0] in 'sd' and not (op == 'fmov' and o[1][0] in 'wx') and op[0] == 'f' and op != 'fcvt':
        t, d = FTYPE[f[0]], 'V r{}; r.f%s[0] = %%s; s.v[%s] = r;' % (f[0], f[1])
        if op == 'fmov' and o[1][0] == '#':
            return '{ %s }' % (d % ('%s(%r)' % (t, float(imm(o[1])))))
        if op == 'fcsel':
            return '{ V r{}; r.u%s[0] = %s ? s.v[%s].u%s[0] : s.v[%s].u%s[0]; s.v[%s] = r; }' % (f[0], COND[o[3]], scalar(o[1])[1], f[0], scalar(o[2])[1], f[0], f[1])
        if op in ('faddp', 'fmaxnmp', 'fminnmp', 'fmaxp', 'fminp'):
            a = vec(o[1])[0]
            return '{ const %s a = s.v[%s].f%s[0], b = s.v[%s].f%s[1]; %s }' % (t, a, f[0], a, f[0], d % ('a + b' if op == 'faddp' else 'MaxNm(a, b)' if 'max' in op else 'MinNm(a, b)'))
        if op in ('fmaxnmv', 'fminnmv', 'fmaxv', 'fminv'):
            a = vec(o[1])[0]
            return '{ float a = s.v[%s].fs[0]; for (int i = 1; i < 4; ++i) a = %s(a, s.v[%s].fs[i]); %s }' % (a, 'MaxNm' if 'max' in op else 'MinNm', a, d % 'a')
        if op in VCMP:
            b = '0' if o[2][0] == '#' else 's.v[%s].f%s[0]' % (scalar(o[2])[1], f[0])
            return '{ const %s a = s.v[%s].f%s[0], b = %s; V r{}; r.u%s[0] = %s ? ~%s(0) : 0; s.v[%s] = r; }' % (t, scalar(o[1])[1], f[0], b, f[0], VCMP[op], UTYPE[f[0]], f[1])
        g = [scalar(a) for a in o[1:]]
        names = 'abc'
        if op in ('fmul', 'fmla', 'fmls') and g[1] is None:  # by an element
            e = vec(o[2])
            v = {'fmul': 'a * b', 'fmla': 'std::fma(a, b, o)', 'fmls': 'std::fma(Neg(a), b, o)'}[op]
            return '{ const %s a = s.v[%s].f%s[0], b = s.v[%s].f%s[%d], o = s.v[%s].f%s[0]; (void)o; %s }' % (t, g[0][1], f[0], e[0], f[0], e[3], f[1], f[0], d % v)
        table = {1: SFP1, 2: SFP2, 3: SFP3}[len(g)]
        if op in table and None not in g:
            return '{ const %s %s; %s }' % (t, ', '.join('%s = s.v[%s].f%s[0]' % (names[i], a[1], f[0]) for i, a in enumerate(g)), d % table[op])
        m = re.fullmatch(r'fcvt([nmpza])([su])', op)
        if m:
            return "{ V r{}; r.u%s[0] = %s(ToInt<%s>(s.v[%s].f%s[0], '%s')); s.v[%s] = r; }" % (f[0], UTYPE[f[0]], (ITYPE if m[2] == 's' else UTYPE)[f[0]], g[0][1], f[0], m[1], f[1])
        raise Unknown(op)
    if op == 'fcvt':
        a = scalar(o[1])
        return '{ V r{}; r.f%s[0] = %s(s.v[%s].f%s[0]); s.v[%s] = r; }' % (f[0], FTYPE[f[0]], a[1], a[0], f[1])
    if op == 'fmov':
        m = re.fullmatch(r'(v\d+)\.d\[1\]', o[1]) or re.fullmatch(r'(v\d+)\.d\[1\]', o[0])  # the upper half alone
        if m:
            return setr(o[0], 's.v[%s].ud[1]' % m[1][1:]) if o[1][0] == 'v' else 's.v[%s].ud[1] = %s;' % (m[1][1:], reg(o[1]))
        if f:
            return '{ const uint64_t a = %s; V r{}; r.u%s[0] = %s(a); s.v[%s] = r; }' % (reg(o[1]), f[0], UTYPE[f[0]], f[1])
        a = scalar(o[1])
        return setr(o[0], 's.v[%s].u%s[0]' % (a[1], a[0]))
    m = re.fullmatch(r'fcvt([nmpza])([su])', op)
    if m:
        a = scalar(o[1])
        t = ('int64_t' if o[0][0] == 'x' else 'int32_t') if m[2] == 's' else ('uint64_t' if o[0][0] == 'x' else 'uint32_t')
        sc = ' * %s(1ull << %d)' % (FTYPE[a[0]], imm(o[2])) if len(o) > 2 else ''
        return setr(o[0], "ToInt<%s>(s.v[%s].f%s[0]%s, '%s')" % (t, a[1], a[0], sc, m[1]))
    if op in ('scvtf', 'ucvtf'):
        a = scalar(o[1])
        sg = op[0] == 's'
        if a:
            v = '%s(s.v[%s].u%s[0])' % ((ITYPE if sg else UTYPE)[a[0]], a[1], a[0])
        else:
            v = '%s(%s)' % (('int64_t' if o[1][0] == 'x' else 'int32_t') if sg else ('uint64_t' if o[1][0] == 'x' else 'uint32_t'), reg(o[1]))
        sc = ' / %s(1ull << %d)' % (FTYPE[f[0]], imm(o[2])) if len(o) > 2 else ''
        return '{ const %s a = %s(%s)%s; V r{}; r.f%s[0] = a; s.v[%s] = r; }' % (FTYPE[f[0]], FTYPE[f[0]], v, sc, f[0], f[1])
    if op in ('umov', 'smov'):
        a = vec(o[1])
        v = 's.v[%s].u%s[%d]' % (a[0], a[1], a[3])
        return setr(o[0], v if op == 'umov' else '%s(%s(%s))' % ('int64_t' if o[0][0] == 'x' else 'int32_t', ITYPE[a[1]], v))
    if f:  # integers in the vector registers
        L, d = f
        if op == 'movi':
            return '{ V r{}; r.ud[0] = %s; s.v[%s] = r; }' % (lit(imm(o[1])), d)
        if op == 'dup':
            a = vec(o[1])
            return '{ V r{}; r.u%s[0] = s.v[%s].u%s[%d]; s.v[%s] = r; }' % (L, a[0], a[1], a[3], d)
        if op == 'addp':
            a = vec(o[1])[0]
            return '{ V r{}; r.ud[0] = s.v[%s].ud[0] + s.v[%s].ud[1]; s.v[%s] = r; }' % (a, a, d)
        if op in ('addv', 'smaxv', 'sminv', 'umaxv', 'uminv', 'saddlv', 'uaddlv'):
            a = vec(o[1])
            t = (UTYPE if op[0] == 'u' or op == 'addv' else ITYPE)[a[1]]
            e = 'b' if 'add' in op else '(b > a ? b : a)' if 'max' in op else '(b < a ? b : a)'
            return '{ int64_t a = %s(s.v[%s].u%s[0]); for (int i = 1; i < %d; ++i) { const int64_t b = %s(s.v[%s].u%s[i]); a = %s; } V r{}; r.u%s[0] = %s(a); s.v[%s] = r; }' % (
                t, a[0], a[1], a[2], t, a[0], a[1], 'a + b' if e == 'b' else e, L, UTYPE[L], d)
        if op in VINT and scalar(o[2]):
            k, e = VINT[op]
            t = (ITYPE if k == 'I' else UTYPE)[L]
            return '{ using T = %s; const T a = T(s.v[%s].u%s[0]), b = T(s.v[%s].u%s[0]); V r{}; r.u%s[0] = %s(%s); s.v[%s] = r; }' % (t, scalar(o[1])[1], L, scalar(o[2])[1], L, L, UTYPE[L], e, d)
        if op in ('shl', 'sshr', 'ushr'):
            n = imm(o[2])
            src = 's.v[%s].ud[0]' % scalar(o[1])[1]
            return '{ const uint64_t a = %s; V r{}; r.ud[0] = %s; s.v[%s] = r; }' % (src, {'shl': 'a << %d' % n, 'ushr': '%d > 63 ? 0 : a >> %d' % (n, n & 63), 'sshr': 'uint64_t(int64_t(a) >> %d)' % min(n, 63)}[op], d)
        if op == 'mov':
            raise Unknown(op)
        raise Unknown(op)
    # integers
    wide = bool(o) and o[0][0] in 'xs'
    u, i, w = ('uint64_t', 'int64_t', 64) if wide else ('uint32_t', 'int32_t', 32)
    if op in ('movz', 'movn', 'movk'):
        sh = int(re.search(r'#(\d+)', o[2])[1]) if len(o) > 2 else 0
        v = imm(o[1]) << sh
        if op == 'movk':
            return setr(o[0], '(%s & ~%s) | %s' % (reg(o[0]), lit(0xFFFF << sh, w), lit(v, w)))
        return setr(o[0], lit(v if op == 'movz' else ~v, w))
    if op in ('adrp', 'adr'):
        return setr(o[0], lit(int(o[1], 16)))
    if op in ('add', 'sub', 'adds', 'subs', 'and', 'orr', 'eor', 'bic', 'orn', 'eon', 'ands', 'bics'):
        a = reg(o[1])
        if o[2][0] == '#':
            sh = int(re.search(r'#(\d+)', o[3])[1]) if len(o) > 3 else 0
            b = lit(imm(o[2]) << sh, w)
        else:
            b = shifted(reg(o[2]), o[3] if len(o) > 3 else '', wide)
        e = {'add': 'a + b', 'sub': 'a - b', 'and': 'a & b', 'orr': 'a | b', 'eor': 'a ^ b', 'bic': 'a & ~b', 'orn': 'a | ~b', 'eon': 'a ^ ~b'}
        if op in e:
            return '{ const %s a = %s(%s), b = %s(%s); %s }' % (u, u, a, u, b, setr(o[0], '%s(%s)' % (u, e[op])))
        k = {'adds': 'Adds', 'subs': 'Subs', 'ands': 'Ands', 'bics': 'Ands'}[op]
        return '{ const %s a = %s(%s), b = %s%s(%s); %s }' % (u, u, a, '~' if op == 'bics' else '', u, b, setr(o[0], '%s<%s>(s, a, b)' % (k, u)))
    if op in ('lslv', 'lsrv', 'asrv', 'rorv'):
        e = {'lslv': '%s << n', 'lsrv': '%s >> n', 'asrv': '%s >> n', 'rorv': 'Ror<%s>(%%s, n)' % u}[op] % ('%s(%s)' % (i if op == 'asrv' else u, reg(o[1])))
        return '{ const unsigned n = unsigned(%s) & %d; %s }' % (reg(o[2]), w - 1, setr(o[0], '%s(%s)' % (u, e)))
    if op in ('sbfm', 'ubfm', 'bfm'):
        r_, s_ = imm(o[2]), imm(o[3])
        src = '%s(%s)' % (u, reg(o[1]))
        if s_ >= r_:
            width, down, up = s_ - r_ + 1, r_, 0
        else:
            width, down, up = s_ + 1, 0, w - r_
        field = '((%s >> %d) & %s)' % (src, down, lit((1 << width) - 1, w))
        if op == 'bfm':
            mask = ((1 << width) - 1) << up
            return setr(o[0], '(%s & ~%s) | (%s(%s) << %d)' % (reg(o[0]), lit(mask, w), u, field, up))
        if op == 'ubfm':
            return setr(o[0], '%s(%s << %d)' % (u, field, up))
        return setr(o[0], '%s(%s(%s(%s << %d) >> %d) << %d)' % (u, u, i, field, w - width, w - width, up))
    if op == 'extr':
        n = imm(o[3])
        return setr(o[0], '(%s(%s) >> %d) | (%s(%s) << %d)' % (u, reg(o[2]), n, u, reg(o[1]), w - n) if n else reg(o[2]))
    if op in ('madd', 'msub'):
        return setr(o[0], '%s(%s %s %s(%s) * %s(%s))' % (u, reg(o[3]), '+' if op == 'madd' else '-', u, reg(o[1]), u, reg(o[2])))
    if op in ('smaddl', 'umaddl', 'smsubl', 'umsubl'):
        t = 'int64_t(int32_t(%s))' if op[0] == 's' else 'uint64_t(uint32_t(%s))'
        return setr(o[0], '%s %s uint64_t(%s * %s)' % (reg(o[3]), '+' if 'add' in op else '-', t % reg(o[1]), t % reg(o[2])))
    if op in ('smulh', 'umulh'):
        t = '__int128(int64_t(%s))' if op[0] == 's' else '(unsigned __int128)(%s)'
        return setr(o[0], 'uint64_t((%s * %s) >> 64)' % (t % reg(o[1]), t % reg(o[2])))
    if op == 'sdiv':
        return '{ const %s a = %s(%s), b = %s(%s); %s }' % (i, i, reg(o[1]), i, reg(o[2]), setr(o[0], '%s(b == 0 ? 0 : b == -1 ? %s(0) - %s(a) : %s(a / b))' % (u, u, u, u)))
    if op == 'udiv':
        return '{ const %s a = %s, b = %s; %s }' % (u, reg(o[1]), reg(o[2]), setr(o[0], 'b == 0 ? 0 : a / b'))
    if op == 'clz':
        return setr(o[0], 'Clz(%s(%s))' % (u, reg(o[1])))
    if op == 'rbit':
        return setr(o[0], 'Rbit(%s(%s))' % (u, reg(o[1])))
    if op == 'rev':
        return setr(o[0], '__builtin_bswap%d(%s)' % (w, reg(o[1])))
    if op == 'rev16' and o[0][0] in 'wx':
        m = '0x00FF00FF%s' % ('00FF00FFull' if w == 64 else 'u')
        return setr(o[0], '(%s(%s) >> 8 & %s) | (%s(%s) & %s) << 8' % (u, reg(o[1]), m, u, reg(o[1]), m))
    if op in ('csel', 'csinc', 'csinv', 'csneg'):
        e = {'csel': '%s', 'csinc': '%s + 1', 'csinv': '~%s', 'csneg': '-%s'}[op] % ('%s(%s)' % (u, reg(o[2])))
        return setr(o[0], '%s ? %s(%s) : %s(%s)' % (COND[o[3]], u, reg(o[1]), u, e))
    if op in ('ccmp', 'ccmn'):
        b = lit(imm(o[1]), w) if o[1][0] == '#' else reg(o[1])
        v = imm(o[2])
        return 'if (%s) { %s<%s>(s, %s, %s(%s)); } else { s.n = %d; s.z = %d; s.c = %d; s.o = %d; }' % (
            COND[o[3]], 'Subs' if op == 'ccmp' else 'Adds', u, reg(o[0]), u, b, v >> 3 & 1, v >> 2 & 1, v >> 1 & 1, v & 1)
    raise Unknown(op)


def translate(elf, space, roots, objdump=OBJDUMP):
    found = functions(elf, objdump)
    by_name = {n: a for a, (n, _) in found.items()}
    todo, seen, out, protos, unknown, blocks = sorted(found) if roots == ['*'] else [by_name[r] for r in roots], [], [], [], {}, []
    pointers = roots == ['*']  # every function: a call through a register finds its function by the address
    while todo:
        a = todo.pop()
        if a in seen:
            continue
        seen.append(a)
        name, code = found[a]
        protos.append('static void f_%x(S&);' % a)
        if name in HOST:
            out.append('static void f_%x(S& s) { Host_%s(s); }' % (a, name))
            continue
        last = code[-1][0]
        targets, jumps = set(), name not in BACK_X17 and any(op == 'br' for _, op, _ in code)
        for p, op, r in code:
            if op == 'b' or op[:2] == 'b.' or op in ('cbz', 'cbnz', 'tbz', 'tbnz'):
                t = int(split(r)[-1], 16)
                if a <= t <= last:
                    targets.add(t)
        number = len(seen) - 1
        lines = ['// %s' % name, 'static void f_%x(S& s) {' % a, 'Called(%d);' % number]
        block, open_block, start = 0, None, 0

        def close():
            if open_block is not None:
                lines[open_block] = '++runs[%d];' % len(blocks)
                blocks.append('{%d, 0x%xull, %d}' % (number, start, block))
        ended = True
        for p, op, r in code:
            if p in targets or jumps or ended:
                close()
                if p in targets or jumps:
                    lines.append('L_%x:' % p)
                open_block, block, start = len(lines), 0, p
                lines.append('')
            ended = False
            block += 1
            o = split(r)

            def go(t):
                if a <= t <= last:
                    return 'goto L_%x;' % t
                if t not in found:
                    raise Unknown('a jump into the middle of a function')
                todo.append(t)
                if found[t][0] in BACK_X17:
                    return 'f_%x(s);' % t
                return '{ f_%x(s); return; }' % t
            try:
                if op == 'bl':
                    t = int(r, 16)
                    todo.append(t)
                    lines.append('f_%x(s);' % t)
                elif op == 'b':
                    lines.append(go(int(r, 16)))
                    ended = True
                elif op[:2] == 'b.':
                    lines.append('if (%s) %s' % (COND[op[2:]], go(int(r, 16))))
                    ended = True
                elif op in ('cbz', 'cbnz'):
                    lines.append('if (%s %s 0) %s' % (reg(o[0]), '==' if op == 'cbz' else '!=', go(int(o[1], 16))))
                    ended = True
                elif op in ('tbz', 'tbnz'):
                    lines.append('if (((%s >> %d) & 1) %s 0) %s' % (reg(o[0]), imm(o[1]), '==' if op == 'tbz' else '!=', go(int(o[2], 16))))
                    ended = True
                elif op == 'ret':
                    lines.append('return;')
                    ended = True
                elif op == 'br' and name in BACK_X17:
                    lines.append('return;')
                    ended = True
                elif op == 'br':
                    lines.append('switch (%s) { %s default: %s }' % (reg(o[0]), ' '.join('case 0x%xull: goto L_%x;' % (q, q) for q, _, _ in code),
                                                                                  'Through(s, %s); return;' % reg(o[0]) if pointers else 'Trap("br");'))
                    ended = True
                elif op == 'blr':
                    lines.append('Through(s, %s);' % reg(o[0]) if pointers else 'Trap("blr in %s");' % name)
                else:
                    lines.append(one(op, r))
            except (Unknown, IndexError, TypeError, ValueError, KeyError) as e:
                unknown.setdefault('%s %s' % (op, r), (name, '%x' % p, repr(e)))
                lines.append('Trap("%s %s");' % (op, r))
        close()
        lines.append('}')
        out.append('\n'.join(lines))
    head = ['#include "a64_on_pc.h"', 'namespace %s {' % space, 'using namespace a64;', 'static constexpr size_t kFunctions = %d;' % len(seen),
            'static uint64_t calls[kFunctions];', 'extern uint64_t runs[];', 'static inline void Called(int f) { ++calls[f]; }', 'static void Through(S&, uint64_t);']
    tail = ['extern const Function functions[] = {'] + ['  {"%s", 0x%xull, f_%x, &calls[%d]},' % (found[a][0], a, a, i) for i, a in enumerate(seen)] + [
        '};', 'extern const size_t function_count = kFunctions;', 'extern const Block blocks[] = {'] + ['  %s,' % b for b in blocks] + [
        '};', 'extern const size_t block_count = %d;' % len(blocks), 'uint64_t runs[%d];' % len(blocks), 'static void Through(S& s, uint64_t a) {', '  switch (a) {'] + ['  case 0x%xull: return f_%x(s);' % (a, a) for a in seen] + [
        '  default: Trap("a call through a register to no function");', '  }', '}', '}  // namespace']
    return '\n'.join(head + protos + out + tail) + '\n', unknown


if __name__ == '__main__':
    if len(sys.argv) < 5:
        sys.exit(__doc__)
    text, unknown = translate(sys.argv[1], sys.argv[2], sys.argv[4:])
    open(sys.argv[3], 'w', newline='\n').write(text)
    for k, v in unknown.items():
        print('unknown:', k, v)
