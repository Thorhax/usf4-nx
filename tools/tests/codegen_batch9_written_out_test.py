"""codegen_batch9_written_out_test.py: idea 2311b (tools/batch9/g.py) writes the turns of a loop with a known count out one behind the other, in one scope. What a turn declares
(`float32x4_t q; q = ..;`) stood there once a turn, which no compiler takes (Table Tennis, four copies); each later turn has names of its own for it now. Made-up functions."""
import os, re, shutil, subprocess, sys, tempfile, unittest

sys.dont_write_bytecode = True
TOOLS = os.environ.get('RENUT_TOOLS') or os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'); sys.path[:0] = [os.environ.get('RENUT_B9_RULES') or os.path.join(TOOLS, 'batch9'), TOOLS]
import g
CLANG = shutil.which('clang++') or shutil.which('g++')
HEAD = 'template <class S> static inline void f_sub_82000000(PPCContext& ctx, uint8_t* base, S& s, PPCRegister& l_r3, PPCRegister& l_r4) {\n\tPPCRegister l_r10{}, l_r11{}; PPCCRRegister cr6{}; PPCXERRegister xer{};\n'


def loop(body, turns=3, behind=''):
    return HEAD + '\tl_r10.s64 = %d;\nloc_82000010:\n\ts.Hit(2);\n' % turns + body + '\tl_r10.s64 = l_r10.s64 + -1;\n\tcr6.compare<int32_t>(l_r10.s32, 0, xer);\n\tif (!cr6.eq) goto loc_82000010;\n' + behind + '\treturn;\n}\n'


def rule(text, m=g):
    t = {'n': text}; m.HOT = lambda root: list(t); m.rd = lambda p: t[p]; m.wr = lambda p, s: t.__setitem__(p, s); m.print = lambda *a: None
    m._written_out('', 'i2311b', part=64); return t['n']


SUM = '\tl_r4.u64 = l_r4.u64 * 31 + %s;\n'
STEP = '\tl_r3.s64 = l_r3.s64 + 4;\n'
BODIES = {
    'a declaration, then its value': '\tuint32_t q_1; q_1 = LOAD(l_r3.u32);\n' + SUM % 'q_1' + STEP,
    'two on a line, a constant, a reference': '\t[[maybe_unused]] uint32_t a_1 = LOAD(l_r3.u32), b_1; uint64_t c_1{};\n\tconst uint64_t d_1 = a_1 + 5;\n\tuint64_t& e_1 = l_r4.u64;\n\tb_1 = a_1 ^ 7;\n\te_1 += b_1 + c_1;\n' + SUM % 'd_1' + STEP,
    'a jump inside': '\tif (l_r3.u32 == 24) goto loc_82000020;\n\tl_r4.u64 ^= 5;\nloc_82000020:\n\tconst uint32_t q_1 = LOAD(l_r3.u32);\n' + SUM % 'q_1' + STEP,
    'in a block of its own': '\t{ const uint32_t q_1 = LOAD(l_r3.u32); l_r4.u64 += q_1; }\n' + SUM % '1' + STEP,
    'no declaration': '\tl_r11.u64 = LOAD(l_r3.u32);\n' + SUM % 'l_r11.u64' + STEP}
SHIM = '''#include <cstdint>
#include <cstdio>
#include <cstring>
typedef uint64_t u64; typedef uint32_t u32; typedef uint8_t u8;
union PPCRegister { uint64_t u64; int64_t s64; uint32_t u32; int32_t s32; }; struct PPCXERRegister {}; struct PPCContext {};
struct PPCCRRegister { bool lt, gt, eq; template <class T> void compare(T a, T b, PPCXERRegister&) { lt = a < b; gt = a > b; eq = a == b; } };
struct Fast { int hits = 0; void Hit(int) { ++hits; } };
#define LOAD(a) ([&] { uint32_t v_; memcpy(&v_, base + (a), 4); return v_; }())
'''


class TestWrittenOut(unittest.TestCase):
    def test_names(self):
        for body, names in (('\tfloat32x4_t q_1; q_1 = F(REX_RQ(r11), -8);', ['q_1']), ('\t[[maybe_unused]] u32 a0, a1; simde__m128i v0, v1;  // x y;', ['a0', 'a1', 'v0', 'v1']), ('\t{ const uint64_t x = 1; y = x; }\n\tr11.u64 = 1;', []),
                            ('\tconst uint32_t a_ = f(b, c), d = 2;', ['a_', 'd']), ('\t__asm__ __volatile__("prfm %0", x);\n\tif (cr6.eq) goto loc_1;\nloc_1:\n\tuint8_t* p = base + 3;', ['p']),
                            ('\tif (x) { u32 k = 1; }\n\tbool t{};\n\tgoto loc_2;\n\treturn;\n\tcr6.compare<uint32_t>(a.u32, 0, xer);\n\tauto w = std::bit_cast<uint32_t>(f);', ['t', 'w']),
                            ('\tif (s.Note((u32)(ea), 16)) simde_mm_store_si128((simde__m128i*)a, b);\n\tstd::array<u32, 4> z{};\n#if X\n\tx = a < b;\n#endif\n\tPPCRegister& l_r9 = ctx.r9;', ['z', 'l_r9'])):
            with self.subTest(body): self.assertEqual(g._declared(body.split('\n')), names)

    def test_left_alone(self):
        q = BODIES['a declaration, then its value']
        for what, text in (('read behind the loop', loop(q, behind=SUM % 'q_1')), ('declared in front, too', loop(q).replace('\tl_r10.s64 = 3;\n', '\t{ uint32_t q_1 = 1; l_r4.u64 = q_1; }\n\tl_r10.s64 = 3;\n')), ('the new name is taken', loop(q).replace('\tl_r10.s64 = 3;\n', '\tuint32_t q_1_t2 = 1;\n\tl_r10.s64 = 3;\n'))):
            with self.subTest(what): self.assertEqual(rule(text), text)
        out = '\tif (l_r3.u32 == 24) goto loc_82000090;\n'; far = '\tl_r4.u64 = 3;\nloc_82000090:\n'       # a jump out of a turn would pass the values of the next turns' names, which no compiler takes
        for what, body, left in (('a jump out', out, True), ('a jump inside', '\tif (l_r3.u32 == 24) goto loc_82000020;\n\tl_r4.u64 ^= 5;\nloc_82000020:\n', False), ('a name for all rounds', '\tstatic uint32_t n_1 = 0;\n\tl_r4.u64 += ++n_1;\n', True)):
            with self.subTest(what): text = loop(body + '\tconst uint32_t q_1 = LOAD(l_r3.u32);\n' + SUM % 'q_1' + STEP, behind=far); self.assertEqual(rule(text) == text, left)
        for body in (BODIES['no declaration'], out + BODIES['no declaration']): self.assertEqual(rule(loop(body, behind=far)).count('idea 2311, turn'), 2)

    @unittest.skipUnless(CLANG, 'no clang++ or g++')
    def test_runs_alike(self):
        with open(g.__file__, encoding='utf-8') as f: code = f.read()
        a = 'own = _declared(body) if k > 1 else []'; self.assertEqual(code.count(a), 1); old = type(sys)('g_old'); old.__file__ = g.__file__; exec(compile(code.replace(a, 'own = []'), 'g', 'exec'), old.__dict__)
        for m, right in ((g, True), (old, False)):
            t = SHIM; k = 0
            for body in BODIES.values():
                for turns in (1, 3, 8, 12):      # (more than 8 turns go in rounds, and only without a label inside)
                    one = loop(body, turns); two = rule(one, m); self.assertEqual('idea 2311' in two, turns > 1 and not (turns > 8 and 'loc_' in body), two); t += 'namespace a%d {\n%s}\nnamespace b%d {\n%s}\n' % (k, one, k, two); k += 1
            t += 'template <class F> u64 run(F f, uint8_t* base) { PPCContext c; Fast s; PPCRegister a, b; a.u64 = 16; b.u64 = 9; f(c, base, s, a, b); return (b.u64 * 131 + a.u64) * 131 + s.hits; }\nint main() { static uint8_t mem[4096]; for (int i = 0; i < 4096; ++i) mem[i] = (uint8_t)(i * 37 + (i >> 3)); int bad = 0;\n'
            t += ''.join('bad += run(a%d::f_sub_82000000<Fast>, mem) != run(b%d::f_sub_82000000<Fast>, mem);\n' % (i, i) for i in range(k)) + 'printf("%d", bad); }\n'
            d = tempfile.mkdtemp(prefix='b9w_')
            try:
                with open(d + '/t.cpp', 'w') as f: f.write(t)
                p = subprocess.run([CLANG, '-std=c++20', '-O1', '-w', '-static', d + '/t.cpp', '-o', d + '/t.exe'], capture_output=True, text=True)
                if not right: self.assertNotEqual(p.returncode, 0); self.assertRegex(p.stderr, r"redefinition of 'q_1'|redeclaration of"); continue
                self.assertEqual(p.returncode, 0, p.stderr[:3000]); self.assertEqual(subprocess.run([d + '/t.exe'], capture_output=True, text=True, check=True).stdout, '0')
            finally: shutil.rmtree(d, ignore_errors=True)


if __name__ == '__main__': unittest.main(verbosity=2)
