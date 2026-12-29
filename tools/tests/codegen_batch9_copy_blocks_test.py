#!/usr/bin/env python3
"""codegen_batch9_copy_blocks_test.py: ideas 5567 (the turns of a counted copy loop in blocks, parts of the frame put together in registers), 5568 (a copy loop with its count in ctr in blocks) and 5569 (the bytes of
an element turned at once), module cc24 (tools/batch9): text cases; made-up copies side by side (memory, registers, counts of blocks, pages whose mark came before their last store); planted faults."""
import os, random, re, shutil, subprocess, sys, tempfile, unittest
HERE = os.path.dirname(os.path.abspath(__file__)); TOOLS = os.environ.get('RENUT_TOOLS') or os.path.join(HERE, '..'); sys.path[:0] = [os.environ.get('RENUT_B9_RULES') or os.path.join(TOOLS, 'batch9'), TOOLS]
import cc24
CLANG = next((c for c in ('C:/devkitPro/msys2/clang64/bin/clang++.exe', shutil.which('clang++'), shutil.which('g++')) if c and os.path.isfile(c)), None)
def new(t, m=cc24):
    t, a, h, _ = m._file67(t, 0); t, b = m._file68(t); t, c = m._file69(t); return t, a, b, c, h
HEAD = '[[gnu::always_inline]] static inline void f_sub_82000000(PPCContext& __restrict REX_CTX_NAME, uint8_t* base, [[maybe_unused]] S& s) {\n'
STOP = '\tif (s.Stopped()) return;\n'
ST = lambda z, r, o, v, c='': '\tBANJO_HOT_STORE_D_U%d%s(REX_RQ(%s), %d, %s);\n' % (z, c, r, o, v) + STOP
STEP = lambda r, n, w='': '\t%s.%s = %s;\n' % (r, 'u64' if w else 's64', '%s(%s.s64 + %d)' % (w, r, n) if w else '%s.s64 + %d' % (r, n))
def turn(z, S, D, r, k, forms=0, last=False, own='', mid=''):
    """one turn of 2311's text"""
    b = z // 8; w = ('REX_ONE_SUM' if forms & 1 else '') if last else ''
    ld = '\t%s.u64 = %s;\n' % (r, ('REX_LOAD_U%d(%s.u32)' % (z, S), 'REX_LOAD_D_U%d(REX_RQ(%s), 0)' % (z, S), 'REX_LOAD_I_U%d(REX_RQ(%s))' % (z, S))[forms // 2 % 3])
    st = ST(z, D, 0, '%s.u%d' % (r, z), '_C' if own == '_C' else ''); card = '\tREX_CARD(%s.u64 + (uint64_t)(int64_t)(-%d));\n' % (D, b) if own == 'card' else ''
    t = ld + (STEP(S, b, w) if forms & 8 else '') + mid + st + (STEP(S, b, w) if not forms & 8 else '') + STEP(D, b, w) + '\t--ctr.u64;\n' + card
    return ('loc_F60000%02X:;  // idea 2311, turn %d\n' % (k, k) if k > 1 else '') + '\ts.Hit(%d);\n' % forms + t
turns = lambda n, z, S='r11', D='l_r10', r='l_r9', **k: 'loc_82000010:\n' + ''.join(turn(z, S, D, r, i + 1, last=i == n - 1, **k) for i in range(n))
one = lambda body: HEAD + '\tPPCRegister ctr{};\n' + body + '}\n'
def loop(z, up, S='l_r4', D='l_r3', r='l_r7', first=False, own='_C', lab='loc_82000020', off=None):
    b = z // 8; o = (0 if up else -b) if off is None else off; g = b if up else -b; step = ''.join('\t%s.s64 = %s.s64 + %d; __asm__("" : "+r"(%s.u64));\n' % (x, x, g, x) for x in (S, D))
    if first: o -= g
    body = '\t%s.u64 = REX_LOAD_D_U%d(REX_RQ(%s), %d);\n\n' % (r, z, S, o) + ST(z, D, o, '%s.u%d' % (r, z), own)
    return lab + ':\n\tREX_FORGET();\n\ts.Hit(102);\n' + (step + body if first else body) + '\t--ctr.u64;\n' + ('' if first else step) + '\tif (ctr.u32 != 0) goto %s;\n' % lab
def swap(A='r11', B='l_r10', C='l_r9', lab='loc_82000030', cards=True):
    return lab + ':\n\tREX_FORGET();\n\ts.Hit(5);\n\tr31.u64 = REX_LOAD_I_U8(REX_RQ(%s));\n\n\tl_r8.u64 = REX_VALUE_LOAD(REX_LOAD_I_U8(REX_RQ(%s)));\n' % (B, A) + ST(8, A, 0, 'r31.u8') + STEP(A, 1) + ST(8, B, 0, 'l_r8.u8') + STEP(B, -1) + (
        '\tREX_CARDS2(%s.u64, %s.u64 + (uint64_t)(int64_t)(-1));\n' % (B, A) if cards else '') + '\t%s.s64 = %s.s64 + -1; __asm__("" : "+r"(%s.u64));\n\tcr6.compare<uint32_t>(%s.u32, 0, xer);\n\tif (!cr6.eq) goto %s;\n' % (C, C, C, C, lab)

class TestCopyBlocks(unittest.TestCase):
    def test_turns(self):
        t, a, b, c, h = new(one(turns(8, 64))); self.assertEqual((a, h), (1, 0)); self.assertIn('if (REX_COPY_APART(REX_ADDR_D(REX_RQ(l_r10), 0), REX_ADDR_D(REX_RQ(r11), 0), 32u)) [[likely]]', t); self.assertNotIn('turn 2', t)
        self.assertIn('ctr.u64 -= 8;', t); self.assertIn('REX_COPY_UP(uint64_t, REX_ADDR_D(REX_RQ(l_r10), 0), REX_ADDR_D(REX_RQ(r11), 0), 8u)', t); self.assertEqual(t.count('s.Hit(0);'), 8)
        t, a, b, c, h = new(one('\tr11.s64 = m_r1.s64 + 80;\n' + turns(7, 32))); self.assertEqual((a, h), (1, 0)); self.assertIn('REX_LOAD_D_U32(REX_RQ(r11), 24)', t)
        # the parts of the frame it has just stored are put together, the target is another place of the frame: no test
        f = ST(8, 'm_r1', 82, 'r29.u8') + ST(32, 'm_r1', 88, 'r30.u32') + ST(32, 'm_r1', 92, 'l_r5.u32') + '\tl_r10.s64 = m_r1.s64 + 112;\n\tr11.s64 = m_r1.s64 + 80;\n'
        t, a, b, c, h = new(one(f + turns(7, 32))); self.assertEqual((a, h), (1, 2)); self.assertNotIn('REX_COPY_APART', t); self.assertIn('rex_h0_ = REX_LOAD_D_U64(REX_RQ(m_r1), 80);\n\tBANJO_HOT_STORE_D_U8(REX_RQ(m_r1), 82', t)
        self.assertIn('rex_h1_ = 0;\n\tBANJO_HOT_STORE_D_U32(REX_RQ(m_r1), 88', t); self.assertIn('BANJO_HOT_STORE_D_U64(REX_RQ(l_r10), 0, rex_h0_);', t)
        t, a, b, c, h = new(one(f.replace('\tl_r10.s64 = m_r1.s64 + 112;\n', '') + turns(8, 64))); self.assertEqual((a, h), (1, 2)); self.assertIn(', 64u)) [[likely]]', t)                # (a target nobody knows: not in all of the source)
        t = new(one(turns(8, 64, own='card') + '\tl_r9.s64 = 0;\n'))[0]; self.assertLess(t.index('REX_COPY_UP('), t.index('REX_CARD((u32)(l_r10.u32) + (u32)(0));')); self.assertIn('REX_CARD((u32)(l_r10.u32) + (u32)(56));', t)
        t = new(one(turns(8, 64, mid='\tREX_CARD(r31.u64);\n')))[0]; self.assertLess(t.index('REX_COPY_UP('), t.index('REX_CARD(r31.u64);'))                                                 # (a page is marked behind the store)

    def test_turns_left_alone(self):
        for x in (turns(2, 64), turns(3, 32), turns(8, 64).replace('l_r10.s64 + 8', 'l_r10.s64 + 16'), turns(8, 64, mid='\tl_r9.u64 = l_r9.u64 + 1;\n'), turns(8, 64, r='r11'), turns(8, 64, mid='\tr11.u64 = r30.u64;\n'),
                  turns(8, 64).replace(':;  // idea 2311', ':;  // some other idea'), turns(8, 64, mid='\tf_sub_82000100(ctx, base, s);\n'), turns(8, 64, mid='\tif (r30.u32) goto loc_82000090;\n') + 'loc_82000090:\n'):
            self.assertEqual(new(one(x))[1], 0, x)
        g = '\tif (r30.u32) goto loc_F6000005;\n' + turns(8, 64); self.assertEqual(new(one(g))[1], 2); self.assertIn('loc_F6000005:;', new(one(g))[0])                                      # (a label somebody jumps to ends the run)
        o = one(turns(8, 64)).replace('f_sub', 'o_sub'); self.assertEqual(new(o)[0], o)
        f = ST(8, 'm_r1', 82, 'r29.u8'); s_ = '\tr11.s64 = m_r1.s64 + 80;\n'
        for x in (f + ST(8, 'l_r3', 0, 'r29.u8') + s_, f + '\tf_sub_82000100(ctx, base, s);\n' + s_, f + 'loc_82000080:\n' + s_ + '\tif (r30.u32) goto loc_82000080;\n', f + s_ + '\tl_r10.s64 = m_r1.s64 + 64;\n', f + s_.replace('80', '120')):
            self.assertEqual(new(one(x + turns(7, 32)))[4], 0, x)

    def test_loops(self):
        t = new(one(loop(32, False))); self.assertEqual(t[2], 1); self.assertIn('if (ctr.u32 > 8 && REX_COPY_APART(REX_ADDR_D(REX_RQ(l_r4), -32), REX_ADDR_D(REX_RQ(l_r3), -32), 32u)) {', t[0]); self.assertIn(loop(32, False), t[0])
        t = new(one(loop(64, True, first=True))); self.assertEqual(t[2], 1); self.assertIn('if (ctr.u32 > 4 && REX_COPY_APART(REX_ADDR_D(REX_RQ(l_r3), 0), REX_ADDR_D(REX_RQ(l_r4), 0), 32u)) {', t[0])
        for x in (loop(32, True).replace('l_r4.s64 + 4', 'l_r4.s64 + 8'), '\tif (r30.u32) goto loc_82000020;\n' + loop(32, True), loop(32, True).replace('l_r7.u32);', 'l_r8.u32);'), loop(32, True).replace('\t--ctr', '\tl_r7.u64 = 1;\n\t--ctr'),
                  loop(32, True).replace('\t--ctr', '\tREX_PF_ARRAY(l_r4.u32, 1);\n\t--ctr'), loop(32, True, r='l_r4'), loop(32, True).replace('\tREX_FORGET', '\t{ f_sub_82000100(ctx, base, s); }\n\tREX_FORGET')): self.assertEqual(new(one(x)), (one(x), 0, 0, 0, 0), x)

    def test_swap(self):
        t = new(one(swap())); self.assertEqual(t[3], 1); self.assertIn('if (l_r9.u32 == 2u && l_r10.u32 - r11.u32 == 3u) {', t[0]); self.assertIn(swap(), t[0])
        for x in ('\tif (r30.u32) goto loc_82000030;\n' + swap(), swap().replace('l_r10.s64 + -1', 'l_r10.s64 + 1'), swap(C='l_r8'), swap().replace('r31.u8);', 'l_r8.u8);'), swap().replace('\tl_r8.u64 = REX_VALUE_LOAD(REX_LOAD_I_U8(REX_RQ(r11)));\n', '').replace(
                STEP('r11', 1), STEP('r11', 1) + '\tl_r8.u64 = REX_LOAD_I_U8(REX_RQ(r11));\n')): self.assertEqual(new(one(x)), (one(x), 0, 0, 0, 0), x)

    # ---- side by side
    def copy(self, R):
        T = []; P = ['l_r3', 'l_r4', 'l_r5', 'r30']; V = ['r28.u8', 'r29.u8', 'r28.u16', 'r29.u32', 'r28.u32', 'r29.u64', 'l_r6.u64']
        kind = R.choice('ttttlls')
        if kind == 't':             # (the turns of a counted loop, from the frame or from anywhere)
            z = R.choice((16, 32, 32, 32, 64, 64)); n = R.randrange(3, 9); own = R.choice(('', '', '_C', 'card')); S, D, r = R.choice((('r11', 'l_r10', 'l_r9'), ('l_r3', 'l_r4', 'r11'), ('l_r10', 'r11', 'l_r9'))); K = 8 * R.randrange(8, 12)
            frame = R.random() < 0.6; fr = 'm_r1'
            if frame:
                for _ in range(R.randrange(1, 9)):
                    x = R.random()
                    if x < 0.75: v = R.choice(V); w = int(v.split('.u')[1]); T.append(ST(w, 'm_r1' if R.random() < 0.93 else 'l_r1', (K + R.randrange(-8, 72)) // (w // 8) * (w // 8) + (0), v, R.choice(('', '_C'))))
                    elif x < 0.85: T.append('\tREX_STORE_RUN2(u8, U16, U8, m_r1.u32, %d, r28.u8, r29.u8);\n' % (K + 2 * R.randrange(30)) + STOP)
                    elif x < 0.93: T.append('\tr28.u64 = r28.u64 * 7 + 5;\n')
                    elif x < 0.96: T.append(ST(32, 'l_r5', 8, 'r29.u32'))
                    elif x < 0.98: T.append('loc_82000040:\n'); lab = True
                    else: T.append('\tr29.u64 = REX_LOAD_D_U32(REX_RQ(m_r1), %d);\n' % (K + 4 * R.randrange(8)))
                T.append('\t%s.s64 = m_r1.s64 + %d;\n' % (S, K))
                T.append('\t%s.s64 = m_r1.s64 + %d;\n' % (D, K + R.choice((64, 72, -64, -40, 40, 32, 8, 16, -8, 48))) if R.random() < 0.5 else '\t%s.s64 = m_r1.s64 + %d + (l_r6.u64 & 0x78);\n' % (D, K - 64) if R.random() < 0.6 else '\t%s.u64 = l_r5.u64;\n' % D)
                if 'loc_82000040:\n' in T: T.insert(0, '\tif (l_r6.u64 & 1) { r28.u64 = 3; goto loc_82000040; }\n'); T = [t for i, t in enumerate(T) if t != 'loc_82000040:\n' or i == T.index('loc_82000040:\n')]
            else: T.append('\tl_r8.u64 = l_r3.u64;\n\t%s.u64 = l_r8.u64;\n\t%s.u64 = l_r8.u64 + (l_r6.u64 & 255) * %d - 64;\n' % (S, D, R.choice((1, 2, 4))))
            T.append('\tctr.u64 = %d;\n' % (n * R.choice((1, 1, 2)))); T.append(turns(n, z, S, D, r, forms=R.randrange(16), own=own, mid=R.choice(('', '', '', '\tREX_CARD(r30.u64);\n', '\tctx.r7 = l_r5;\n'))))
            if R.random() < 0.3: T.append('\tif (ctr.u32 != 0) goto loc_82000010;\n')
        elif kind == 'l':
            z = R.choice((16, 32, 32, 64)); up = R.random() < 0.5; T.append('\tl_r3.u64 = l_r4.u64 + (l_r6.u64 & 255) * %d - 64;\n\tctr.u64 = 1 + (l_r5.u64 & 63);\n' % R.choice((1, 2, 4))); T.append(loop(z, up, first=R.random() < 0.4, own=R.choice(('', '_C'))))
        else: T.append('\tr11.u64 = l_r3.u64;\n\tl_r9.u64 = 1 + (l_r5.u64 & 3);\n\tl_r10.u64 = r11.u64 + %s;\n' % R.choice(('2 * l_r9.u64 - 1', '2 * l_r9.u64 - 1', '(l_r6.u64 & 7)'))); T.append(swap(cards=R.random() < 0.8))
        T += ['\tREX_SAY(%s);\n' % r for r in ('l_r3', 'l_r4', 'l_r5', 'l_r6', 'l_r7', 'l_r8', 'l_r9', 'l_r10', 'r11', 'r31', 'ctr')] + ['\tREX_SAY_CR(cr6);\n']
        dec = '\tPPCXERRegister xer{};\n\tPPCCRRegister cr6{};\n\tPPCRegister ctr{}, r11{}, l_r7{}, l_r8{}, l_r9{}, l_r10{}, r31{}, m_r1{};\n\tPPCRegister l_r1 = ctx.r1, l_r3 = ctx.r3, l_r4 = ctx.r4, l_r5 = ctx.r5, l_r6 = ctx.r6, r28 = ctx.r8, r29 = ctx.r9, r30 = ctx.r10;\n\tm_r1.u64 = l_r1.u64;\n'
        return HEAD + dec + ''.join(T) + '}\n'

    def differ(self, seed, count, m=cc24):
        R = random.Random(seed); T = []; N = [0] * 4
        while len(T) < count:
            old = self.copy(R); t, a, b, c, h = new(old, m)
            if a + b + c: T.append((old, t)); N = [x + y for x, y in zip(N, (a, b, c, h))]
        t = SHIM + m._PCH67 + ''.join('namespace a%d {\n%s}\nnamespace b%d {\n%s}\n' % (i, 'template <class S> ' + o.replace('[[gnu::always_inline]] ', ''), i, 'template <class S> ' + w.replace('[[gnu::always_inline]] ', '')) for i, (o, w) in enumerate(T)) + \
            'static void (*F[][2])(PPCContext&, uint8_t*, Fast&) = {%s};\n' % ', '.join('{a%d::f_sub_82000000<Fast>, b%d::f_sub_82000000<Fast>}' % (i, i) for i in range(len(T))) + MAIN
        d = tempfile.mkdtemp(prefix='b9t_')
        try:
            with open(d + '/t.cpp', 'w') as f: f.write(t)
            p = subprocess.run([CLANG, '-std=c++20', '-O1', '-w', '-fno-strict-aliasing', '-static', '-D__restrict=', d + '/t.cpp', '-o', d + '/t.exe'], capture_output=True, text=True); self.assertEqual(p.returncode, 0, p.stderr[:3000])
            out = subprocess.run([d + '/t.exe'], capture_output=True, text=True, check=True, timeout=300).stdout.split(); self.bad = out[1:]; self.last = T; return int(out[0]), N
        finally: shutil.rmtree(d, ignore_errors=True)

    @unittest.skipUnless(CLANG, 'no clang++ or g++')
    def test_side_by_side(self):
        bad, N = self.differ(5567, 500); print('500 copies, %d runs of turns, %d copy loops, %d swap loops, %d pieces put together; %d copies differ' % (*N, bad)); self.assertEqual(bad, 0); self.assertGreater(min(N), 40)

    @unittest.skipUnless(CLANG, 'no clang++ or g++')
    def test_faults_are_found(self):
        with open(cc24.__file__, encoding='utf-8') as f: code = f.read()
        for what, a, b in (('no look whether the places lie apart', "& 0xFFFu) >= (n))", "& 0xFFFu) >= 0u)"), ('a look at half of it', "& 0xFFFu) >= (n))", "& 0xFFFu) >= (n) / 2)"),
                           ('a piece put together though the target may meet it', "far = max(32, total) if shadow else 32", "far = 32"), ('... in the frame', "if own and not (same and abs(gap) < total):", "if own:"),
                           ('two places of the frame over each other', "if same and gap is not None and 0 < gap < 32: continue", "if 0: continue"),
                           ("a store by the frame's other name", "if q_[1] != own[0]], default=0):]", "if 0], default=0):]"), ('bytes nobody stored', "start = '0' if have >=", "start = '0' if 1 or have >="),
                           ('a jump into the stretch', "            if m[1] in jumped: break\n            k -= 1; continue\n        m = _FST", "            k -= 1; continue\n        m = _FST"),
                           ('a store through a pointer', "        if not _PLAIN.match(t) or _HARD.search(t): break\n", "        if not _PLAIN.match(t) or _HARD.search(t): k -= 1; continue\n"),
                           ('the value of the last turn from the source', "% (8 * z, D, total - z)\n            o.append", "% (8 * z, S, total - z)\n            o.append"),
                           ('a page marked in front of its store', "o = hits + o + [x_ for x_ in q['extra'] if x_ not in hits] + cards", "o = q['extra'] + cards + o"), ('no mark', "if q['card'] else []", "if 0 else []"),
                           ('a loop downwards tested upwards', "if by > 0 else (ad(S, es), ad(D, ed))", "if 1 else 0"), ('one place beside', "if by < 0: es += z - 32; ed += z - 32", "if by < 0: es -= 32; ed -= 32"),
                           ('the distance of the two ends', " && %s.u32 - %s.u32 == %du) {%s' % ('} else ' if o else '', C, turns, B, A, w - 1,", ") {%s' % ('} else ' if o else '', C, turns,"),
                           ('the two bytes in the middle mixed up', "'(uint32_t)(uint8_t)(rex_te_ >> 16)'", "'(uint32_t)(uint8_t)(rex_te_ >> 24)'")):
            self.assertEqual(code.count(a), 1, what); m = type(sys)('cc24_fault'); m.__file__ = cc24.__file__; exec(compile(code.replace(a, b), 'cc24', 'exec'), m.__dict__)
            bad = next((b for b in (self.differ(q, 120, m)[0] for q in (77, 78, 79, 80)) if b), 0); print('%s: %d of 120 copies differ' % (what, bad)); self.assertGreater(bad, 0, what)
        for q in (77, 78, 79, 80): self.assertEqual(self.differ(q, 120)[0], 0)                                   # (and without a fault none of them does)


# guest addresses lie in four mirrors of 16 KB of one memory
SHIM = r'''#include <cstdint>
#include <cstdio>
#include <cstring>
#include <vector>
#include <type_traits>
typedef uint8_t u8; typedef uint32_t u32; typedef uint64_t u64; typedef uint16_t u16;
union PPCRegister { ::u64 u64; int64_t s64; uint32_t u32; int32_t s32; uint16_t u16; uint8_t u8; };
struct PPCXERRegister { uint8_t so; }; struct PPCCRRegister { bool lt, gt, eq, so; template <class T> void compare(T a, T b, PPCXERRegister& x) { lt = a < b; gt = a > b; eq = a == b; so = x.so; } };
struct PPCContext { PPCRegister r1, r3, r4, r5, r6, r7, r8, r9, r10; };
static std::vector<u64> said; static u64 hits[256], seq, stored[4], marked[4];
struct Fast { bool Note(u32 a, u32 n) { ++seq; for (u32 x : {a, a + n - 1}) stored[x >> 12 & 3] = seq; return true; } static constexpr bool Stopped() { return false; } void Hit(int n) { ++hits[n]; } };
#define REX_CTX_NAME ctx
#define REX_RQ(r) ((r).u32)
static bool edge; static inline u32 at_(u32 a) { a &= 0x3FFF; edge |= a >= 0x3FE0; return a; }
#define REX_ADDR_D(q, d) (base + at_((u32)(q) + (u32)(d)))
template <class T> static inline T sw(T v) { if constexpr (sizeof(T) == 8) return __builtin_bswap64(v); else if constexpr (sizeof(T) == 4) return __builtin_bswap32(v); else if constexpr (sizeof(T) == 2) return __builtin_bswap16(v); else return v; }
template <class T> static inline T ld(uint8_t* p) { T v; memcpy(&v, p, sizeof v); return sw(v); }
template <class T> static inline void st(uint8_t* p, T v) { v = sw(v); memcpy(p, &v, sizeof v); }
#define REX_LOAD_D_U8(q, d) ld<uint8_t>(REX_ADDR_D(q, d))
#define REX_LOAD_D_U16(q, d) ld<uint16_t>(REX_ADDR_D(q, d))
#define REX_LOAD_D_U32(q, d) ld<uint32_t>(REX_ADDR_D(q, d))
#define REX_LOAD_D_U64(q, d) ld<uint64_t>(REX_ADDR_D(q, d))
#define REX_LOAD_U16(a) REX_LOAD_D_U16(a, 0)
#define REX_LOAD_U32(a) REX_LOAD_D_U32(a, 0)
#define REX_LOAD_U64(a) REX_LOAD_D_U64(a, 0)
#define REX_LOAD_I_U8(a) REX_LOAD_D_U8(a, 0)
#define REX_LOAD_I_U16(a) REX_LOAD_D_U16(a, 0)
#define REX_LOAD_I_U32(a) REX_LOAD_D_U32(a, 0)
#define REX_LOAD_I_U64(a) REX_LOAD_D_U64(a, 0)
#define STO(T, q, d, v) do { const T sv_ = (T)(v); if (s.Note((u32)(q) + (u32)(d), sizeof(T))) st<T>(REX_ADDR_D(q, d), sv_); } while (0)
#define BANJO_HOT_STORE_D_U8(q, d, v) STO(uint8_t, q, d, v)
#define BANJO_HOT_STORE_D_U16(q, d, v) STO(uint16_t, q, d, v)
#define BANJO_HOT_STORE_D_U32(q, d, v) STO(uint32_t, q, d, v)
#define BANJO_HOT_STORE_D_U64(q, d, v) STO(uint64_t, q, d, v)
#define BANJO_HOT_STORE_D_U8_C(q, d, v) do { STO(uint8_t, q, d, v); REX_CARD((u32)(q) + (d)); } while (0)
#define BANJO_HOT_STORE_D_U16_C(q, d, v) do { STO(uint16_t, q, d, v); REX_CARD((u32)(q) + (d)); } while (0)
#define BANJO_HOT_STORE_D_U32_C(q, d, v) do { STO(uint32_t, q, d, v); REX_CARD((u32)(q) + (d)); } while (0)
#define BANJO_HOT_STORE_D_U64_C(q, d, v) do { STO(uint64_t, q, d, v); REX_CARD((u32)(q) + (d)); } while (0)
#define REX_STORE_RUN2(T, W, B, r, d, y0, y1) do { BANJO_HOT_STORE_D_##B(r, d, y0); BANJO_HOT_STORE_D_##B(r, (d) + (int)sizeof(T), y1); } while (0)
// (a mark speaks for its page and for the bytes just behind it on the next one)
#define REX_CARD(ea) (++seq, marked[(u32)(ea) >> 12 & 3] = marked[((u32)(ea) + 8) >> 12 & 3] = seq)
#define REX_CARDS2(a, b) (REX_CARD(a), REX_CARD(b))
#define REX_VALUE_LOAD(v) ((uint64_t)(uint32_t)(v))
#define REX_ONE_SUM(v) ((uint64_t)(v))
#define REX_FORGET() ((void)0)
#define REX_SAY(r) said.push_back((r).u64)
#define REX_SAY_CR(c) said.push_back((c).lt | (c).gt << 1 | (c).eq << 2 | (c).so << 3)
'''
MAIN = r'''
int main() { u64 X = 88172645463325252ull; auto rnd = [&] { X ^= X << 13; X ^= X >> 7; X ^= X << 17; return X; }; std::vector<int> bad; static uint8_t mem[2][0x4010], start[0x4010]; Fast s; int i = -1; long judged = 0;
  for (auto& f : F) { ++i; bool d = false; for (int k = 0; k < 400 && !d; ++k) { for (auto& b : start) b = (uint8_t)(rnd() >> 24); PPCContext c{}; auto at = [&] { return (u64)(u32)(0x4000 + (rnd() % 0xC000 & ~(u64)(rnd() & 1 ? 3 : 0)) + 0x200 & 0xFFFFF); };
      c.r1.u64 = 0x5000 + (rnd() & 3) * 0x7D0 + (rnd() & 0xF0); for (auto r : {&PPCContext::r3, &PPCContext::r4, &PPCContext::r5, &PPCContext::r10}) (c.*r).u64 = at(); if (rnd() & 1) c.r5.u64 = c.r1.u64 + 40 + (rnd() & 0x7C); c.r6.u64 = rnd(); c.r8.u64 = rnd(); c.r9.u64 = rnd();
      std::vector<u64> v[2]; bool open[2][4], near_end[2]; edge = false; for (int w = 0; w < 2; ++w) { said.clear(); seq = 0; memset(hits, 0, sizeof hits); memset(stored, 0, sizeof stored); memset(marked, 0, sizeof marked); memcpy(mem[w], start, sizeof start); PPCContext e = c; f[w](e, mem[w], s); v[w] = said; near_end[w] = edge;
        for (int p = 0; p < 4; ++p) open[w][p] = stored[p] > marked[p]; v[w].push_back(e.r7.u64); for (int q = 0; q < 16; ++q) v[w].push_back(hits[q]); v[w].push_back(hits[102]); }
      if (near_end[0]) continue;  // (the made-up memory ends there, a real one goes on)
      ++judged; for (int p = 0; p < 4; ++p) if (open[1][p] && !open[0][p]) d = true;  // (a page marked behind its last store no more)
      d |= v[0] != v[1] || memcmp(mem[0], mem[1], sizeof start); } if (d) bad.push_back(i); }
  if (bad.empty() && judged < 200 * (long)(i + 1)) return 3;
  printf("%d", (int)bad.size()); for (int b : bad) printf(" %d", b); }
'''

if __name__ == '__main__': unittest.main(verbosity=2)
