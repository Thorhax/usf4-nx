#!/usr/bin/env python3
"""Port 1547 (renut_alpha_proof): what the callers must keep to (checked in the text of textures.cpp and draw.cpp, each check on a
broken copy too), and alpha_rule_test.cpp, which must fail for every way of breaking render/alpha_rule.h listed here.

    python tools/tests/alpha_proof_test.py [--clang CLANG++] [--mutants [--from N] [--to N]]

Without --mutants the rule is tested as it is, and the callers with their broken copies; with it each broken rule too (a compile each).
"""
import argparse
import os
import re
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
GPU = ROOT + '/app/src/renut_engine/gpu'

MUTANTS = [  # what is broken, the text, what it becomes
    ('a predicate is not seen', 'if (alu.predicated() || alu.relative())\n      return false;', ''),
    # Port 1732: what a plan says it reads.
    ('a vector operand\'s constant is not named', 'reads.TakeConstant(alu.reg(s), components);', ';'),
    ('nor the scalar half\'s', 'reads.TakeConstant(alu.reg(2), swizzled(alu, 2, 9u));', ';'),
    ('nor the one beside a register', 'reads.TakeConstant(alu.reg(2), swizzled(alu, 2, 8u));', ';'),
    ('one component of it', 'c.components |= uint8_t(components);\n        return;', 'return;'),
    ('an element\'s component is not named', 'components |= 1u << s;', ';'),
    ('or named as the register\'s', 'components |= 1u << s;', 'components |= 1u << c;'),
    ('a constant of the shader\'s own hides another\'s', 'return l.reg == c.reg;', 'return l.reg == c.reg + 1u;'),
    # And its answers kept.
    ('the samples are no part of the key', 'key[n++] = multisampled;', 'key[n++] = 1;'),
    ('nor a texture\'s greatest alpha', 'key[n++] = std::bit_cast<uint32_t>(w.hi);', 'key[n++] = 0;'),
    ('nor a vertex element\'s least', 'key[n++] = std::bit_cast<uint32_t>(c.lo);', 'key[n++] = 0;'),
    ('nor the constants', 'std::memcpy(&key[n++], at + 4 * std::countr_zero(bits), 4);', 'key[n++] = 0;'),
    ('a constant\'s first component for each', 'at + 4 * std::countr_zero(bits)', 'at'),
    ('the pixel shader\'s are the vertex shader\'s', 'reg(c.pixel, uint32_t(c.reg))', 'reg(false, uint32_t(c.reg))'),
    ('nothing is compared', 'if (differ)\n        continue;', ''),
    ('nor whose answer it is', 'e.ask ^ a.serial', '0'),
    ('nor the hash made of whose it is', 'uint64_t h = a.serial;', 'uint64_t h = 0; a.serial = 1;'),
    ('a texture that is not known is taken', 'return Said::kTexture;', ';'),
    ('a hole is worked out', 'if (w.lo == 0.0f && zero_drops)\n        return Said::kTexels;', ''),
    ('vertices that are not known are taken', 'return later ? Said::kLater : Said::kVertices;', ';'),
    ('nobody is told that it hangs on them', 'moves = true;', ''),
    ('tries without end', 'if (!left)\n      return false;', 'if (!left)\n      return true;'),
    ('no try ever comes back', 'since = frame;\n    }', 'since = frame;\n      left = 0;\n    }'),
    ('what is used again is paid for', 'e.again = true;\n        a.tries.Back();', 'e.again = true;'),
    ('what is used again goes first', 'uint64_t(e.again) << 32', 'uint64_t(!e.again) << 32'),
    ('the newest goes first', 'uint32_t(~idle)', 'idle'),
    ('what this frame uses may go', 'if (tags_[place] && idle < 2)\n        continue;', ''),
    ('a pair with more constants than there is room for', 'if (words > kWords)', 'if (false)'),
    ('a pair is found by its vertex shader', 'a.vs == vs && a.ps == ps && a.declaration == declaration && a.entry == entry',
     'a.vs == vs && a.declaration == declaration && a.entry == entry'),
    ('whatever its record', 'a.declaration == declaration && a.entry == entry', 'a.declaration == declaration'),
    ('a full table is left standing', 'std::fill(std::begin(places_), std::end(places_), Place{});', ''),
    ('the scalar unit\'s last result is not followed', 'previous = ScalarReadsPrevious(op);', 'previous = false;'),
    ('nor what a constant\'s partner reads', 'need[(op & 1) | (alu.temp(2) ? 2u : 0u) | (alu.swizzle(2) & 0x3C)] |= uint8_t(1u << (alu.swizzle(2) & 3));', ';'),
    ('a swizzle is taken as it stands', '(((alu.swizzle(src) >> (2 * i)) + i) & 3)', '((alu.swizzle(src) >> (2 * i)) & 3)'),
    ('a dot product reads what it writes', 'op == kDp4 ? 15u : op == kDp3 ? 7u : op == kDp2Add ? 3u : vector', 'vector'),
    ('the scalar half reads one operand', 'need[alu.reg(2) & 63] |= swizzled(alu, 2, 9u)', 'need[alu.reg(2) & 63] |= swizzled(alu, 2, 8u)'),
    ('the pixel\'s centre is always inside', 'in.centre && multisampled && v.soft', 'false'),
    ('the header\'s register is not read', '!centroid});', 'false});'),
    ('the pattern is the other way round', '!((pattern >> reg) & 1)', '((pattern >> reg) & 1)'),
    ('nothing is rounded', 'most * 0.0078125f', '0.0f'),
    ('a texel\'s value is taken as it is', 'value[3] = alpha::Reaching({w[3].lo, w[3].hi, false, -1});', 'value[3] = {w[3].lo, w[3].hi, false, -1};'),
    ('a kill is not seen', '(vop >= 20 && vop <= 27) || vop == 29', 'vop == 29'),
    ('nor a depth of the shader\'s', 'if (alu.exports() && alu.vector_dest() > 3)', 'if (false)'),
    ('an interpolator nobody writes', 'if (!from)\n      return refuse(AlphaPlan::kInput);', 'if (!from)\n      from = &vs->links[0];'),
    ('an element from anywhere', 'if (in.usage == 255)\n        return false;', ''),
    ('three colours only below', 'if (c0 <= c1 &&', 'if (c0 < c1 &&'),
    ('no zero in a block of six values', '& ~index & kThird', '& 0 & kThird'),
    ('six values only below', 'if (a0 <= a1) {', 'if (a0 < a1) {'),
    ('the bytes of a vertex the other way round', 'int(int8_t(data[3 - b])) : int(data[3 - b])', 'int(int8_t(data[b])) : int(data[b])'),
    ('a vertex element past its stride', 'uint64_t(offset) + 4 * std::max(words, 1u) > stride', 'false'),
    ('a NaN among the vertices', 'finite[k] &= std::isfinite(v);', ''),
    ('four bits are sixteenths', '& 15) * 17;', '& 15) * 16;'),
]


def function(text, head):
    """The body of the function whose line starts with 'head'."""
    at = text.index('\n' + head)
    return text[at:text.index('\n}\n', at)]


# Every hash the same: the test must also find what only two answers with the same hash would show.
WEAK = [('return h ^ h >> 32;', 'return h & 0;')]


def callers(textures, draw):
    """What is wrong with the two files, or None."""
    # Whatever writes a texture's image from the CPU or from another image says that its alpha is not known, before it does.
    writers = 0
    for m in re.finditer(r'copyTextureRegion\(\s*plume::RenderTextureCopyLocation::Subresource\(t\.texture\.get\(\)', textures):
        begin = max(textures.rfind('\n}\n', 0, m.start()), 0)
        body = textures[begin:m.start()]
        if 'UpdateResolveMipsLocked(' in body:
            continue  # (a resolve destination's: gpu_written)
        writers += 1
        if 't.alpha_known = false;' not in body:
            return 'a copy into a texture without alpha_known = false: ' + textures[m.start() - 200:m.start()]
    if writers < 5:
        return 'only %d copies into a texture found' % writers
    upload = function(textures, 'bool Upload(HostTexture &t')
    if upload.index('t.alpha_known = false;') > upload.index('return false;'):
        return 'Upload may return before the old range is given up'
    if 'defer_read || gpu_level_count ? AlphaStore::kNone : AlphaStoreOf(t, fetch)' not in upload:
        return 'a texture read at the kick, or by the GPU, is taken as read'
    if not re.search(r'if \(!page\) \{\s*alpha_whole = false;', upload):
        return 'a level that is not there is taken as read'
    if 'alpha_known = true;' in textures or textures.count('t.alpha_known = !t.alpha_lo ? ') != 1:
        return 'alpha_known is set elsewhere'
    # The draw's own conditions.
    asked, texel, element, proven = (function(draw, h) for h in (
        'bool AlphaProofAsked(const AlphaProofDraw &d) {', 'bool AlphaTexelLocked(', 'bool AlphaElementLocked(',
        'bool AlphaShaderFit('))
    if not re.search(r'\{\s*if \(!AlphaProofWanted\(\)\)\s*return false;', asked):
        return 'the key is not asked first'
    if 'ColorControl) & 16u' not in asked:
        return 'alpha to coverage'
    for want in ('t->gpu_written', '!t->uploaded', '!fx.slot_texture', 'fx.handover_image', '0x000FE000u', '0x03F00000u', '!known)', 'known = t->alpha_known',
                 '!known && (t->dimension != TextureDimension::Tex2D || t->stacked)',
                 'fetch.Address(0)) > 3u', 'fetch.Address(1)) > 3u'):
        if want not in texel:
            return 'a texture is taken without asking ' + want
    if element.index('bounds(0, src.vertex_count, k.w)') > element.index('ContentHash64(src.data, size) != c->hash'):
        return 'the vertices are read after their hash'
    if 'src.held' not in element or 'zero_stride_mask' not in element:
        return 'vertices that are not the buffer\'s'
    if 'kShaderFlagPixelKill' not in proven or 'if (!AlphaShaderFit(ps))' not in function(draw, '[[gnu::noinline]] AlphaMemo::Said AlphaWorkOutLocked('):
        return 'a shader that discards by itself'
    # Port 1739: the short way while the key is off: opened by the key's own answer alone, the same look at port 1212's constants in both ways.
    short, long = function(draw, '[[gnu::always_inline]] inline u32 PipelineAlphaFuncTested('), function(draw, 'u32 PipelineAlphaFuncProven(')
    look = 'PipelineAlphaFunc(ps, func, reference, DrawFloatConstants(device_state, replay, true));'
    if re.findall(r'g_alpha_proof_out = ([^;]*);', draw) != ['false', '!AlphaProofWanted()'] or 'g_alpha_proof_out = !AlphaProofWanted();' not in long:
        return 'the short way is not opened by the key alone'
    if not re.search(r'\{\s*if \(g_alpha_proof_out\) \[\[likely\]\] \{[^}]*g_alpha_proof_moves = false;\s*return ' + re.escape(look) + r'\s*\}\s*return PipelineAlphaFuncProven\('
                     r'ps, func, reference, device_state, replay, proof\);', short) or long.count('const u32 f = ' + look) != 1:
        return 'the short way is another answer than the long one without a proof'
    if draw.count('whole ? whole_copies : nullptr') != 2:
        return 'the whole copies of a draw that does not use them'
    return None


BROKEN = [('textures', 't.info.host_block_bytes * bs;\n    t.alpha_known = false;  // port 1547\n', 't.info.host_block_bytes * bs;\n'),
          ('textures', 'defer_read || gpu_level_count ?', 'gpu_level_count ?'),
          ('textures', '    if (!page) {\n      alpha_whole = false;', '    if (!page) {'),
          ('draw', 'if (!AlphaProofWanted())\n    return false;', ''),
          ('draw', '|| t->gpu_written ||\n      !t->uploaded', '|| !t->uploaded'),
          ('draw', 'if (source != 3 || !known)', 'if (source != 3)')]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--clang', default='C:/devkitPro/msys2/clang64/bin/clang++.exe')
    ap.add_argument('--mutants', action='store_true')
    ap.add_argument('--from', type=int, default=0, dest='first')
    ap.add_argument('--to', type=int, default=len(MUTANTS), dest='last')
    a = ap.parse_args()
    files = {n: open('%s/render/%s.cpp' % (GPU, n), encoding='utf-8').read() for n in ('textures', 'draw')}
    if (why := callers(**files)):
        print('alpha_proof_test: ' + why)
        return 1
    for name, old, new in BROKEN:
        if files[name].count(old) != 1:
            print('alpha_proof_test: %s.cpp has %d times: %s' % (name, files[name].count(old), old))
            return 1
        if callers(**{**files, name: files[name].replace(old, new)}) is None:
            print('alpha_proof_test: not seen when broken: ' + old)
            return 1
    print('alpha_proof_test: the callers are right, %d broken ones seen' % len(BROKEN))
    clang = a.clang if os.path.exists(a.clang) else shutil.which('clang++')
    if not clang:  # (the callers' part is done)
        print('alpha_proof_test: skipped: no clang++ (--clang)')
        return 0
    header = open(GPU + '/render/alpha_rule.h', encoding='utf-8').read()
    missed = []
    with tempfile.TemporaryDirectory() as tmp:
        os.mkdir(tmp + '/render')
        for f in ('unseen_rule.h', 'draw_cover_rule.h'):
            shutil.copy(GPU + '/render/' + f, tmp + '/render/' + f)

        def run(text, weak=False):
            for old, new in WEAK if weak else ():
                text = text.replace(old, new)
            with open(tmp + '/render/alpha_rule.h', 'w', encoding='utf-8') as f:
                f.write(text)
            p = subprocess.run([clang, '-std=c++20', '-O1', '-static', '-w', '-ffp-contract=off', '-DRENUT_ALPHA_RULE_TEST', *(['-DRENUT_ALPHA_RULE_WEAK'] if weak else []), '-I', tmp, '-I', ROOT + '/tools/tests',
                                ROOT + '/tools/tests/alpha_rule_test.cpp', '-o', tmp + '/t.exe'], capture_output=True, text=True)
            if p.returncode:
                sys.exit(p.stderr)
            return subprocess.run([tmp + '/t.exe'], capture_output=True, text=True, timeout=300)
        p = run(header)
        print(p.stdout.strip())
        if p.returncode:
            return 1
        for name, old, new in MUTANTS:  # (their places are looked for in every run)
            if header.count(old) != 1:
                sys.exit('alpha_proof_test: the header no longer has (once): ' + old)
        for old, new in WEAK:
            if header.count(old) != 1:
                sys.exit('alpha_proof_test: the header no longer has (once): ' + old)
        if run(header, True).returncode:
            print('alpha_proof_test: wrong answers where hashes are the same')
            return 1
        if not a.mutants:
            print('alpha_proof_test: ok')
            return 0
        broken = MUTANTS[a.first:a.last]
        for name, old, new in broken:
            if run(header.replace(old, new)).returncode == 0 and run(header.replace(old, new), True).returncode == 0:
                missed.append(name)
    print('alpha_proof_test: %d broken rules, %d not seen %s' % (len(broken), len(missed), missed or ''))
    return 1 if missed else 0


if __name__ == '__main__':
    sys.exit(main())
