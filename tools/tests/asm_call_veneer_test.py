#!/usr/bin/env python3
"""Port 1541: a call out of inline assembly is right at any distance.

`b NAME` and `bl NAME` reach 128 MB. In a program with more code the linker puts a veneer between them and a far NAME
(adrp x16, NAME; add x16, x16, ...; br x16). So x16 is not the same at NAME as at the branch, and not the same behind the call.
Port 860 met it for the store cards (Watchdogs); pgr4-nx is 221 MB. A small game never shows it. Part one reads every asm statement of
app/src, sdk/src, sdk/include, tools/*.py and tools/batch9/*.py (the C++ text in a rule's strings, too, and the pch's text as
idea 3501 leaves it) and wants, at each branch to a symbol the statement does not define itself:
  - "x16" among the registers named as changed, when the statement has operands;
  - no value handed over in x16 (written in front of the branch and not used there; an operand bound to x16; a routine that reads
    x16 before it writes it);
  - x16 not read behind the call before it is written again (but the result of a routine that gives one there: GIVES_X16).
A call by `adrp x30, NAME; add x30, x30, :lo12:NAME; blr x30` needs none of this: the linker has nothing to add, x30 changes at any call.
Part two compiles one statement of each kind with the console's compiler, puts the routines 256 MB away, links with devkitA64's
linker (which has to make the veneers), and runs the machine code (a64_run.py). Controls: the same without "x16", and with the
value in x16, have to go wrong. Without devkitA64 only part one runs, with a note.
  python tools/tests/asm_call_veneer_test.py [-v] [--rules FOLDER] [--text FILE]...     (--text: a finished file, a build's renut_pch.h)
"""
import ast
import glob
import importlib.util
import io
import contextlib
import os
import re
import shutil
import struct
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import a64_run  # noqa: E402

BASE = os.path.dirname(os.path.dirname(HERE))
ARGS = sys.argv[1:]
VERBOSE = '-v' in ARGS
RULES = ARGS[ARGS.index('--rules') + 1] if '--rules' in ARGS else os.path.join(BASE, 'tools', 'batch9')
TEXTS = [ARGS[i + 1] for i, a in enumerate(ARGS) if a == '--text']
DEVKIT = os.path.join(os.environ.get('DEVKITPRO_WIN', 'C:/devkitPro'), 'devkitA64', 'bin', 'aarch64-none-elf-')
EXE = '.exe' if os.name == 'nt' else ''
GIVES_X16 = {'RexDenormalSingle', 'RexQuietDenormal'}                          # returns with `br x17`, a result in x16
failures = 0


def check(cond, what):
    global failures
    if not cond:
        failures += 1
        print('FAIL:', what)
    return cond


def rd(p):
    with open(p, encoding='utf-8', errors='replace', newline='') as f:
        return f.read().replace('\r\n', '\n')


# ---------------------------------------------------------------------------------------------------------------------------
# Part one: the text
# ---------------------------------------------------------------------------------------------------------------------------
STR = r'"(?:\\.|[^"\\])*"'
TOKEN = re.compile(STR + r"|(?<![0-9A-Fa-f])'(?:\\.|[^'\\\n])+'|//[^\n]*|/\*.*?\*/", re.S)
ASM = re.compile(r'\b(?:__asm__|__asm|asm)\b[\s\\]*(?:(?:__volatile__|volatile|goto|__inline__|inline)[\s\\]*)*\(')
BRANCH = re.compile(r'^(?:b|bl|b\.\w+|cbn?z|tbn?z)$')
ESC = {'n': '\n', 't': '\t', '"': '"', '\\': '\\'}


def no_comments(s):
    """the same text, line for line, without its comments"""
    return TOKEN.sub(lambda m: m[0] if m[0][0] in '"\'' else re.sub(r'[^\n]', ' ', m[0]), s)


def bracket(s, i):
    """the end of the bracket that is open at i"""
    depth, n = 1, len(s)
    while i < n and depth:
        c = s[i]
        if c in '"\'':
            m = TOKEN.match(s, i)
            i = m.end() if m else i + 1
            continue
        depth += (c in '([{') - (c in ')]}')
        i += 1
    return i


def split(s, sep):
    """s at each `sep` that stands in no string and no bracket (`::` is no colon)"""
    out, i, a = [], 0, 0
    while i < len(s):
        c = s[i]
        if c in '"\'':
            m = TOKEN.match(s, i)
            i = m.end() if m else i + 1
        elif c in '([{':
            i = bracket(s, i + 1)
        elif c == sep:
            out.append(s[a:i])
            i += 1
            a = i
        else:
            i += 1
    return out + [s[a:]]


def macros(s):
    """the #defines that stand for asm text: name -> (parameters or None, body)"""
    out = {}
    for m in re.finditer(r'^[ \t]*#[ \t]*define[ \t]+(\w+)(\([^()]*\))?((?:[^\n]*\\\n)*[^\n]*)', s, re.M):
        body = m[3].replace('\\\n', ' ').strip()
        if '"' in body and 'asm' not in body and '{' not in re.sub(STR, '', body):
            out.setdefault(m[1], ([t.strip() for t in m[2][1:-1].split(',')] if m[2] else None, body))
    return out


def template(s, M, depth=0):
    """the asm text of a run of strings and string macros; an unknown name (a macro's own parameter) leaves a blank"""
    out, i = [], 0
    while i < len(s):
        m = re.compile(r'%s|\w+' % STR).search(s, i)
        if not m:
            break
        i = m.end()
        if m[0][0] == '"':
            out.append(re.sub(r'\\(.)', lambda e: ESC.get(e[1], e[0]), m[0][1:-1], flags=re.S))
        elif m[0] in M and depth < 6:
            par, body = M[m[0]]
            if par is not None:
                j = re.compile(r'\s*\(').match(s, i)
                if not j:
                    continue
                e = bracket(s, j.end())
                val = [t.strip() for t in split(s[j.end():e - 1], ',')]
                i = e
                body = re.sub(r'%s|\b(?:%s)\b' % (STR, '|'.join(par) or '$'), lambda t: t[0] if t[0][0] == '"' else dict(zip(par, val)).get(t[0], ' '), body)
            out.append(template(body, M, depth + 1))
        else:
            out.append(' ')
    return ''.join(out)


def names(o):
    return set(re.findall(r'\b[xw](16)\b', o)) and {16}


def x16(mn, ops):
    """(is x16 read, is it written) by one instruction"""
    o = a64_run.operands(ops)
    if not o:
        return False, False
    has = [bool(names(t)) for t in o]
    if mn in ('stp', 'str') and '[sp' in ops:                  # saved for its way back, not used
        return False, False
    if mn[:2] == 'st' or mn in ('cmp', 'cmn', 'tst', 'ccmp', 'ccmn', 'cbz', 'cbnz', 'tbz', 'tbnz', 'br', 'blr', 'msr', 'prfm') or BRANCH.match(mn):
        return any(has), mn[:2] == 'st' and len(mn) > 3 and mn[-1] == 'r' and 'x' in mn and has[0]
    d = 2 if mn in ('ldp', 'ldpsw', 'ldnp', 'ldxp', 'ldaxp') else 1
    return any(has[d:]) or mn in ('movk', 'bfi', 'bfxil') and has[0], any(has[:d])


class Listing:
    """an asm text as instructions in the order they run in, with the ways between them"""
    def __init__(self, text):
        self.ins, self.label, stack, cur, last = [], {}, [], 'main', None
        self.next, tail = {}, {}
        for line in re.split(r'[\n;]', re.sub(r'//[^\n]*|/\*.*?\*/', '', text)):
            line = line.strip()
            while True:
                m = re.match(r'([\w.$\\%=]+|%l\[\w+\]):\s*', line)
                if not m:
                    break
                self.label.setdefault(m[1], []).append(len(self.ins))
                line = line[m.end():]
            m = re.match(r'([a-z][\w.]*)(?:\s+(.*))?$', line)
            if line[:1] == '.':
                w = line.split()
                if w[0] in ('.pushsection', '.section', '.subsection', '.text'):
                    stack.append(cur)
                    cur = line
                elif w[0] in ('.popsection', '.previous') and stack:
                    cur = stack.pop()
            elif m:
                n = len(self.ins)
                if cur in tail:
                    self.next[tail[cur]] = n
                tail[cur] = n
                self.ins.append((m[1], (m[2] or '').strip()))

    def target(self, t, at):
        """the instruction a local label stands at, or None"""
        m = re.match(r'(\d+)([bf])$', t)
        if m:
            p = [k for k in self.label.get(m[1], []) if (k <= at if m[2] == 'b' else k > at)]
            return (p[-1] if m[2] == 'b' else p[0]) if p else None
        return self.label[t][0] if t in self.label else None

    def ways(self, k):
        """(where it can go on inside the text, the outside symbol it branches to or None)"""
        mn, ops = self.ins[k]
        on = [self.next[k]] if k in self.next else []
        if mn in ('ret', 'br'):
            return [], None
        if not BRANCH.match(mn):
            return on, None
        t = a64_run.operands(ops)[-1].strip('"') if ops else ''
        i = self.target(t, k)
        if i is not None:
            return ([] if mn == 'b' else on) + [i], None
        if re.match(r'%l|\.L|\d+[bf]?$|\.', t) or not re.match(r'[%A-Za-z_]', t):  # a C label of an asm goto, a local one, a number
            return [] if mn == 'b' else on, None
        if mn[:2] == 'bl':
            return on, t
        back = None                                            # `adr x17, 1f` in front of it says where it comes back
        for j in range(k - 1, -1, -1):
            m = re.match(r'x17, (\S+)$', self.ins[j][1]) if self.ins[j][0] == 'adr' else None
            if m:
                back = self.target(m[1], j)
                break
        return ([] if mn == 'b' else on) + ([back] if back is not None and back < len(self.ins) else []), t

    def first_use(self, starts):
        """'r' when x16 is read first on some way from there, 'out SYMBOL' when a way reaches an outside branch with it as it is"""
        seen, todo, found = set(), list(starts), set()
        while todo:
            k = todo.pop()
            if k in seen or k >= len(self.ins):
                continue
            seen.add(k)
            r, w = x16(*self.ins[k])
            ways, out = self.ways(k)
            if r:
                found.add('r')
            elif out:
                found.add('out ' + out)
            elif not w:
                todo += ways
        return found


def statements(text, where):
    """(place, template, its other parts or None) of every asm statement in a C++ text"""
    s = no_comments(text)
    M = macros(s)
    for m in ASM.finditer(s):
        e = bracket(s, m.end())
        P = split(s[m.end():e - 1].replace('\\\n', ' \n').replace('::', ': :'), ':')
        if '"' in P[0] or any(w in M for w in re.findall(r'\w+', P[0])):
            P[1:] = [re.sub(r'\b\w+\b', lambda w: M[w[0]][1] if w[0] in M and M[w[0]][0] is None else w[0], t) for t in P[1:]]
            yield '%s:%d' % (where, s.count('\n', 0, m.start()) + 1), template(P[0].replace('\\\n', ' '), M), P[1:] or None


class Found:
    def __init__(self):
        self.calls, self.bad, self.entries, self.seen, self.to = 0, [], {}, set(), set()

    def look(self, where, text, parts, bound=()):
        if (text, str(parts)) in self.seen:
            return
        self.seen.add((text, str(parts)))
        L = Listing(text)
        for name in L.label:                                   # a routine that reads x16 before it writes it
            if parts is None and re.match(r'[A-Za-z_]\w*$', name) and 'r' in L.first_use([L.label[name][0]]):
                self.entries[name] = where
        outs = [(k, L.ways(k)[1]) for k in range(len(L.ins)) if L.ways(k)[1]]
        for k, t in outs:
            self.calls += 1
            self.to.add(t)
            if VERBOSE:
                print('  %-50s %s %s' % (where, L.ins[k][0], t))
            if parts is not None and (len(parts) < 3 or '"x16"' not in parts[2]):
                self.bad.append((where, t, 'x16 is not named as changed'))
            if parts is not None and any(re.search(r'\(\s*%s\s*\)' % v, ''.join(parts[:2])) for v in bound):
                self.bad.append((where, t, 'an operand is bound to x16'))
            if t not in GIVES_X16 and 'r' in L.first_use([w for w in L.ways(k)[0]]):
                self.bad.append((where, t, 'x16 is read behind the call'))
        for k, (mn, ops) in enumerate(L.ins):
            if x16(mn, ops)[1] and not L.ways(k)[1]:
                for f in L.first_use(L.ways(k)[0]):
                    if f[:4] == 'out ':
                        self.bad.append((where, f[4:], 'a value is handed over in x16'))

    def cpp(self, text, where):
        bound = re.findall(r'\bregister\b[^;=]*?(\w+)\s+(?:__asm__|asm)\s*\(\s*"[xw]16"\s*\)', text)
        for w, t, p in statements(text, where):
            self.look(w, t, p, bound)

    def python(self, text, where):
        """the strings of a rule file: C++ text, C++ text with its escapes escaped once more, and bare asm lines"""
        for node in ast.walk(ast.parse(text)):
            if isinstance(node, ast.JoinedStr):
                t = ''.join(v.value if isinstance(v, ast.Constant) else 'X' for v in node.values)
            elif isinstance(node, ast.Constant) and isinstance(node.value, str):
                t = node.value
            else:
                continue
            w = '%s:%d' % (where, node.lineno)
            if ASM.search(t):
                self.cpp(t, w)
            elif re.search(r'(?:^|\\n|\\t|\n|")[ \t]*bl?[ \t]+[A-Za-z_]\w*(?:%w\d)?[ \t]*(?:$|\\n|\n|")', t):
                self.look(w, re.sub(r'\\+([nt])', lambda e: ESC[e[1]], t), None)

    def taken(self):
        """the routines called from elsewhere that read x16 before they write it"""
        to = [re.compile(re.sub(r'%\w\d', r'\\w+', re.escape(t).replace('\\%', '%')) + '$') for t in self.to]
        return {n: w for n, w in self.entries.items() if any(t.match(n) for t in to)}

    def say(self):
        for w, t, why in self.bad:
            check(False, '%s: branch to %s: %s' % (w, t, why))
        return self.calls


def load_rules(name, hot):
    spec = importlib.util.spec_from_file_location('veneer_' + name, os.path.join(RULES, name + '.py'))
    m = importlib.util.module_from_spec(spec)
    m.HOT, m.EVERY, m.IDEAS, m.IMAGE_PATH = hot, hot, {}, None
    spec.loader.exec_module(m)
    m.HOT = hot
    return m


def mark_text():
    """the seldom part of a store's card as tools/store_cards.py writes it into the pch"""
    for node in ast.walk(ast.parse(rd(os.path.join(BASE, 'tools', 'store_cards.py')))):
        for l in node.value.split('\n') if isinstance(node, ast.Constant) and isinstance(node.value, str) else ():
            if 'RexQuietCardMark_%w0' in l and '__asm__' in l:
                return l
    return ''


def pch_of_rules(tmp):
    """a small pch with the text that the rules of batch 9 write (the rules themselves run)"""
    root = os.path.join(tmp, 'tree').replace('\\', '/')
    os.makedirs(root + '/app/generated/hot', exist_ok=True)
    pch, hot = root + '/app/generated/renut_pch.h', root + '/app/generated/hot/n_82000000.h'
    with open(pch, 'w', encoding='utf-8', newline='') as f:
        f.write('[[gnu::always_inline]] inline void rex_card_mark_(uint8_t* base, uint32_t ea) {\n%s\n}\n' % mark_text().replace('base_', 'base')
                + '#define REX_CALL_INDIRECT_FUNC_AT_COLD(function, site, x) RexCallTarget(ctx, base, (uint32_t)(x))\n')
    with open(hot, 'w', encoding='utf-8', newline='') as f:
        f.write('\tif (REX_NX_TRAPS_ON && (l_r5.u32 == 0)) { if (s.Open()) return; ctx.r3 = l_r3; REX_CARD_FLUSH(); ppc_trap(ctx, base, 22); }\n')
    files = lambda r=None: [hot]
    said = io.StringIO()
    with contextlib.redirect_stdout(said):
        for mod, rules in (('l', ('i3501', 'i3505')), ('p', ('i530b',)), ('r', ('i1112',)), ('z', ('BULK', 'i2020b', 'i2030'))):
            m = load_rules(mod, files)
            for r in rules:
                if r == 'BULK':                                # what 2020 writes when it finds a loop: the small tree has none
                    m.bulk_text(root)
                    continue
                f = next(v for k, v in list(m.IDEAS.items()) + list(vars(m).items()) if k.startswith(r + '_'))
                f(root)
    return rd(pch), rd(hot)


# ---------------------------------------------------------------------------------------------------------------------------
# Part two: the machine code
# ---------------------------------------------------------------------------------------------------------------------------
HEAD = r'''
#include <arm_neon.h>
#include <bit>
#include <cstdint>
#include <type_traits>
#define __SWITCH__ 1
#define REX_QUIET_CARDS 1
#define REX_CARD_STRAIGHT 1
#define REX_INTERLOCKED 1
#define REX_FPCR_ONE_MODE 1
#define REX_CARD(ea) rex_card_mark_(base, (u32)(ea))
#define REX_RAW_ADDR(x) (base + (u32)(x))
using u8 = uint8_t; using u16 = uint16_t; using u32 = uint32_t;
struct PPCContext { uint64_t seen, seen_base, type; };
struct State { uint64_t mark; };
#define NOISE() __asm__ volatile("mov x0, #1\n\tmov x1, x0\n\tmov x2, x0\n\tmov x3, x0\n\tmov x4, x0\n\tmov x5, x0\n\tmov x6, x0\n\tmov x7, x0\n\tmov x8, x0\n\tmov x9, x0\n\t" \
  "mov x10, x0\n\tmov x11, x0\n\tmov x12, x0\n\tmov x13, x0\n\tmov x14, x0\n\tmov x15, x0\n\tmov x16, x0\n\tmov x17, x0\n\tmovi v0.16b, #1\n\tmovi v31.16b, #1" : : : "x0", "x1", "x2", "x3", \
  "x4", "x5", "x6", "x7", "x8", "x9", "x10", "x11", "x12", "x13", "x14", "x15", "x16", "x17", "v0", "v31")
[[gnu::noinline]] inline void RexCallTarget(PPCContext& ctx, uint8_t* base, uint32_t t) { ctx.seen = t; ctx.seen_base = (uint64_t)base; NOISE(); }
[[gnu::noinline]] inline void ppc_trap(PPCContext& ctx, uint8_t* base, u16 type) { ctx.type = type + 1; ctx.seen_base = (uint64_t)base; NOISE(); }
extern "C" { extern __attribute__((visibility("hidden"))) u8 rex_card_groups[]; __attribute__((section(".fardata"))) u8 rex_card_groups[16] = {1}; }
namespace rex::memory { using ::rex_card_groups; }
namespace rex::ppc { struct InterlockedPair { uint64_t before, sum; };
inline double SingleToDoublePure(uint32_t b) { return double(std::bit_cast<float>(b)); } inline double SingleToDoublePureF(float f) { return f; } }
'''
KEEP = 27                                                      # values that have to come back: more than the registers in front of x16
DRIVER = r'''
#define LOAD_ %(load)s
#define SAVE_ %(save)s
#define FAR_(name) extern "C" [[gnu::section(".near"), gnu::noinline]] void name
[[gnu::noinline]] void f_sub_82000000(PPCContext& ctx, uint8_t* base, State& s) { ctx.seen = s.mark; ctx.seen_base = (uint64_t)base; NOISE(); }
FAR_(t_mark)(uint64_t* a, uint8_t* base, u32 ea) { LOAD_ rex_card_mark_(base, ea); SAVE_ }
FAR_(t_runs)(uint64_t* a, uint8_t* base, u32 ea) { LOAD_ %(runs)s SAVE_ }
FAR_(t_page)(uint64_t* a, uint8_t* base, u32 ea) { LOAD_ const u32 page = ea >> 12; %(page)s SAVE_ }
FAR_(t_sum)(uint64_t* a, uint8_t* base, u32 ea) { LOAD_ auto r = RexInterlockedAddCard<true, false>(base, ea, (uint32_t*)(base + ea), 5); a[30] = r.before; a[31] = r.sum; SAVE_ }
FAR_(t_copy)(uint64_t* a, uint8_t* base, u32 ea) { LOAD_ RexCopyUp(base + 64, base + ea, 45); SAVE_ }
FAR_(t_fill)(uint64_t* a, uint8_t* base, u32 ea) { LOAD_ RexFillUp(base + ea, 0x5C, 45); SAVE_ }
FAR_(t_bulk)(uint64_t* a, uint8_t* base, u32 ea) { LOAD_ REX_BULK_FILL(ea, 45, RexBulkPattern8(0x5D)); SAVE_ }
FAR_(t_words)(uint64_t* a, uint8_t* base, u32 ea) { LOAD_ REX_BULK_FILL_WORDS(ea, 44, RexBulkPattern32(0x01020304)); SAVE_ }
FAR_(t_call)(uint64_t* a, uint8_t* base, u32 ea) { LOAD_ REX_CALL_INDIRECT_FUNC_AT_COLD(0, 0, ea); SAVE_ }
FAR_(t_trap)(uint64_t* a, uint8_t* base, u32 ea) { LOAD_ REX_TRAP_SAID(22); SAVE_ }
FAR_(t_trap0)(uint64_t* a, uint8_t* base, u32 ea) { LOAD_ REX_TRAP_SAID(0); SAVE_ }
FAR_(t_kept)(uint64_t* a, uint8_t* base, u32 ea) { State s{ea}; __asm__("" : "+m"(s)); LOAD_ REX_DECLINED(f_sub_82000000, base, s); SAVE_ }
FAR_(t_small)(uint64_t* a, uint8_t* base, u32 ea) { LOAD_ a[30] = std::bit_cast<uint64_t>(RexSingleToDoubleShared(ea)); SAVE_ }
'''
FAR = r'__asm__ __inline__ volatile\("adrp x30, (\w+(?:%w0)?)(?:\\n\\t)add x30, x30, :lo12:\1\\n\\tblr x30"'
OLD = [("a plain bl without \"x16\"", FAR + r'|"x16", (?="x(?:17|30)")', lambda m: '__asm__ volatile("bl %s"' % m[1] if m[1] else '', ('t_mark', 't_runs', 't_page', 't_copy', 't_fill', 't_bulk', 't_call')),
       ("RexKeptCall's target in x16", r'adrp x17, %2\\n\\tadd x17, x17, :lo12:%2|blr x17', lambda m: m[0].replace('x17', 'x16'), ('t_kept',)),
       ("the denormal's bits in x16", r'str %x0, \[sp, #-16\]!|\\n\\tldr w16, \[sp, #16\]|ldp x0, x1, \[sp\], #32\\n\\tbr x17',
        lambda m: 'mov w16, %w0' if m[0][0] == 's' else '' if 'ldr' in m[0] else 'ldp x0, x1, [sp], #16\\n\\tbr x17', ('t_small',)),
       ("the trap's type in x16", r'mov w16, #\\\\n\\n|"adr x17, 1f\\n\\tb RexQuietTrap_%c0',
        lambda m: '' if m[0][0] == 'm' else '"mov w16, %0\\n\\tadr x17, 1f\\n\\tb RexQuietTrap_%c0', ('t_trap', 't_trap0'))]
ARRAY, HOST, STACK, CTX = 0x40000000, 0x50000000, 0x60000000, 0x41000000


def piece(text, start, end, what):
    a = text.find(start)
    b = text.find(end, a) if a >= 0 else -1
    if not check(b >= 0, '%s is not where it was: change this test with it' % what):
        raise SystemExit(1)
    return text[a:b + len(end)]


def source(pch):
    """the test's C++ file: the real statements out of the tree, and one function around each"""
    cpu = os.path.join(BASE, 'app', 'src', 'cpu')
    runs, common, hand = (rd(os.path.join(cpu, f)) for f in ('banjo_hot_card_runs.h', 'banjo_hot_common.h', 'hot/banjo_hand_natives.h'))
    quiet = rd(os.path.join(BASE, 'sdk', 'src', 'core', 'quiet_calls_switch.cpp')).replace('#include <rex/platform.h>', '#define REX_PLATFORM_SWITCH 1')
    mark = lambda t, f: piece(t[max(t.find('RexCardMarkBl_%w0') - 60, 0):], '__asm__', ');', 'the card mark of ' + f)
    v = range(KEEP)
    text = HEAD + quiet + pch + piece(runs, '#define REX_ILC_MEMORY_', '\n  return out;\n}\n', 'RexInterlockedAddCard') \
        + piece(hand, '[[gnu::always_inline]] inline void RexCopyUp(', '\n}\n', 'RexCopyUp') + piece(hand, '[[gnu::always_inline]] inline void RexFillUp(', '\n}\n', 'RexFillUp') \
        + DRIVER % {'runs': mark(runs, 'banjo_hot_card_runs.h'), 'page': mark(common, 'banjo_hot_common.h'),
                    'load': ' '.join('uint64_t v%d = a[%d]; __asm__("" : "+r"(v%d));' % (i, i, i) for i in v),
                    'save': ' '.join('a[%d] = v%d;' % (i, i) for i in v)}
    return text.replace('\\\n', '\\\n')


def build(tmp, name, text, opt):
    src, obj, elf = (os.path.join(tmp, name + e) for e in ('.cpp', '.o', '.elf'))
    with open(src, 'w', encoding='utf-8', newline='\n') as f:
        f.write(text)
    flags = [opt, '-std=gnu++23', '-march=armv8-a+crc+crypto', '-mtune=cortex-a57', '-mcmodel=small', '-ffixed-x18', '-ffixed-x27', '-fno-exceptions', '-w']
    r = subprocess.run([DEVKIT + 'g++' + EXE, *flags, '-c', src, '-o', obj], capture_output=True, text=True)
    if not check(r.returncode == 0, 'compile %s: %s' % (name, r.stderr[-1500:])):
        return None
    r = subprocess.run([DEVKIT + 'ld' + EXE, '--section-start=.near=0x10000000', '-Ttext=0x20000000', '-e', '0', obj, '-o', elf], capture_output=True, text=True)
    if not check(r.returncode == 0, 'link %s: %s' % (name, r.stderr[-1500:])):
        return None
    img = a64_run.Image(elf, DEVKIT + 'objdump' + EXE)
    for l in subprocess.run([DEVKIT + 'objdump' + EXE, '-t', elf], capture_output=True, text=True, check=True).stdout.splitlines():
        w = l.split()
        if len(w) > 3 and re.match(r'[0-9a-f]{16}$', w[0]):
            img.sym.setdefault(w[-1], int(w[0], 16))
    return img


class Wrong(Exception):
    pass


def run(img, name, ea, want=lambda mem, a: True):
    """runs one function on 32 known values; Wrong when one of them does not come back or `want` says no"""
    mem = dict(img.mem)
    word = lambda i: 0x1111111111111111 * (i % 15 + 1) ^ i << 40
    for i in range(32):
        mem.update((ARRAY + 8 * i + k, word(i) >> 8 * k & 255) for k in range(8))
    mem.update((HOST + k, k * 7 & 255) for k in range(0x400))
    mem.update((HOST + 0x3000 + k, k * 5 & 255) for k in range(0x100))
    mem.update((HOST + k, 1) for k in range(4))                 # four pages' cards, all set
    mem.update((CTX + k, 0) for k in range(24))
    base = img.sym['rex_quiet_base']
    mem.update((base + k, HOST >> 8 * k & 255) for k in range(8))
    img.run(name, mem, {0: ARRAY, 1: HOST, 2: ea, 27: CTX}, STACK, 20000)
    get = lambda a, n=8: int.from_bytes(bytes(mem[a + k] for k in range(n)), 'little')
    for i in range(KEEP):
        if get(ARRAY + 8 * i) != word(i):
            raise Wrong('%s: value %d of %d does not come back' % (name, i, KEEP))
    if not want(get, mem):
        raise Wrong('%s: its own work is wrong' % name)


def forms(img):
    """(function, the address or value given, what has to be so afterwards)"""
    groups = img.sym['rex_card_groups']
    clear = lambda get, mem: mem[HOST + 3] == 0 and mem[HOST + 2] == 1 and mem[groups] == 0
    swap = lambda b: int.from_bytes(b.to_bytes(4, 'little'), 'big')
    start = int.from_bytes(bytes(k * 5 & 255 for k in range(0x10, 0x14)), 'big')
    ctx = lambda f, v: lambda get, mem: get(CTX + f) == v and get(CTX + 8) == HOST
    return [('t_mark', 0x3010, clear), ('t_runs', 0x3010, clear), ('t_page', 0x3010, clear),
            ('t_sum', 0x3010, lambda get, mem: clear(get, mem) and swap(get(HOST + 0x3010, 4)) == start + 5 and get(ARRAY + 240) == start),
            ('t_copy', 0x3010, lambda get, mem: all(mem[HOST + 64 + k] == (0x10 + k) * 5 & 255 for k in range(45)) and mem[HOST + 64 + 45] == 109 * 7 & 255),
            ('t_fill', 0x3010, lambda get, mem: all(mem[HOST + 0x3010 + k] == 0x5C for k in range(45)) and mem[HOST + 0x3010 + 45] == 61 * 5 & 255),
            ('t_bulk', 0x3010, lambda get, mem: clear(get, mem) and all(mem[HOST + 0x3010 + k] == 0x5D for k in range(45)) and mem[HOST + 0x3010 + 45] == 61 * 5 & 255),
            ('t_words', 0x3010, lambda get, mem: clear(get, mem) and all(mem[HOST + 0x3010 + k] == k % 4 + 1 for k in range(44))),
            ('t_call', 0x82001230, ctx(0, 0x82001230)), ('t_trap', 0, ctx(16, 23)), ('t_trap0', 0, ctx(16, 1)), ('t_kept', 77, ctx(0, 77)),
            # -5 * 2^-149, a denormal single: 0.0 out of the conversion in the game threads' mode
            ('t_small', 0x80000005, lambda get, mem: get(ARRAY + 240) == int.from_bytes(struct.pack('<d', -5 * 2.0 ** -149), 'little'))]


def machine(tmp, pch):
    text = source(pch)
    for opt in ('-O3', '-O2'):
        img = build(tmp, 'near' + opt[1:], text, opt)
        if not img:
            return
        far = sorted({re.sub(r'^__|_veneer$', '', s) for s in img.sym if s.endswith('_veneer')})
        for want in ('RexCardMarkBl_w', 'RexQuietCopy', 'RexQuietFill', 'RexBulkFill', 'RexBulkFillWords', 'RexQuietTrap_', 'RexKeptCall', 'RexDenormalSingle'):
            check(any(s.startswith(want) for s in far), '%s: the linker made no veneer for %s: the test is not one' % (opt, want))
        for name, ea, want in forms(img):
            try:
                run(img, name, ea, want)
            except (Wrong, a64_run.Unknown) as e:
                check(False, '%s: %s' % (opt, e))
        print('%s: %d functions run, %d veneers (%s)' % (opt, len(forms(img)), len(far), ', '.join(far) if VERBOSE else 'x16 changed in each'))
    for what, rx, to, need in OLD:                                   # the old forms have to go wrong
        old, n = re.subn(rx, to, text)
        img = build(tmp, 'control', old, '-O3') if check(n, 'control "%s": nothing to put back' % what) else None
        if not img:
            continue
        bad = []
        for name, ea, want in forms(img):
            try:
                run(img, name, ea, want)
            except (Wrong, a64_run.Unknown) as e:
                bad.append(name)
        check(set(need) <= set(bad), 'control "%s": the old form is not found: wrong only in %s' % (what, ', '.join(bad)))
        print('control, %s: wrong in %s' % (what, ', '.join(bad)))


def controls():
    """the text check finds each fault"""
    for want, text in (
            ('not named', '__asm__ volatile("bl RexCardMarkBl_%w0" : : "r"(ea), "m"(*(const unsigned char(*)[])base) : "x30");'),
            ('not named', '#define A_(L) __asm__ ("ldr %w0, %1\\n8:\\tbl RexFar\\n\\tb 8b" \\\n  : "=r"(a) : "Q"(*p) : "x30" L)'),
            ('handed over', '__asm__("adr x17, 1f\\n\\tmov w16, %0\\n\\tb RexQuietTrap\\n1:" : : "i"(type) : "x16", "x17", "cc");'),
            ('handed over', '__asm__ __volatile__("adrp x16, %2\\n\\tadd x16, x16, :lo12:%2\\n\\tbl RexKeptCall" : : "r"(a), "S"(&f) : "x16", "x30");'),
            ('bound to', 'register int v __asm__("w16") = 1; __asm__("bl RexFar" : "+r"(v) : : "x16", "x30");'),
            ('read behind', '__asm__("ldr x16, [x0]\\n20:\\n  ldrb w17, [x16, x2]\\n  cbnz w17, 22f\\n21:\\n  b.lo 20b\\n  ret\\n22:\\n  adr x17, 21b\\n  b RexQuietCardMark_w3\\n");')):
        f = Found()
        f.cpp(text, 'control')
        check(any(want in why for _, _, why in f.bad), 'control: "%s" is not found in %s' % (want, text[:90]))
    for text in ('__asm__("lsr w16, %w0, #12\\n\\tcbnz w16, 8f\\n9:\\n.subsection 1\\n8:\\tadr x17, 9b\\n\\tb RexFar\\n.previous" : : "r"(a) : "x16", "x17");',
                 '__asm__("1:\\n\\tcbnz %w0, 1b\\n\\tb.eq %l1" : : "r"(a) : : out);', '// "bl RexFar" in a comment (it isn\'t code)\n'):
        f = Found()
        f.cpp(text, 'control')
        check(not f.bad, 'control: %s is said to be wrong: %s' % (text[:90], f.bad))


def main():
    controls()
    f = Found()
    n = 0
    for d in ('app/src', 'sdk/src', 'sdk/include'):
        for folder, _, names_ in os.walk(os.path.join(BASE, d)):
            for x in sorted(names_):
                if x.endswith(('.cpp', '.h', '.hpp', '.inc', '.c', '.cc', '.in')):
                    p = os.path.join(folder, x)
                    s = rd(p)
                    n += 1
                    if 'asm' in s:
                        f.cpp(s, os.path.relpath(p, BASE).replace('\\', '/'))
    py = sorted(glob.glob(os.path.join(BASE, 'tools', '*.py')) + glob.glob(os.path.join(RULES, '*.py')))
    for p in py:
        s = rd(p)
        if 'asm' in s or re.search(r'\bbl? [Rr]ex', s):
            f.python(s, os.path.relpath(p, BASE).replace('\\', '/') if p.startswith(BASE) else os.path.basename(p))
    for p in TEXTS:
        f.cpp(rd(p), os.path.basename(p))
    with tempfile.TemporaryDirectory() as tmp:
        pch, hot = pch_of_rules(tmp)
        check('RexCardMarkBl_%w0' in pch and 'REX_TRAP_SAID(22)' in hot, 'the rules did not write what they should: change this test with them')
        f.cpp(pch, "the rules' pch")
        for name, where in f.taken().items():
            check(False, '%s: %s takes a value in x16' % (where, name))
        calls = f.say()
        check(calls >= 20, 'only %d branches found: did the asm move?' % calls)
        print('text: %d C++ files, %d Python files, %d branches out of inline asm, %d wrong' % (n, len(py), calls, len(f.bad) + len(f.taken())))
        if shutil.which(DEVKIT + 'g++' + EXE):
            machine(tmp, pch)
        else:
            print('note: no devkitA64 here, the machine code was not run')
    print('asm_call_veneer_test:', 'ok' if not failures else '%d FAILURES' % failures)
    return 1 if failures else 0


if __name__ == '__main__':
    sys.exit(main())
