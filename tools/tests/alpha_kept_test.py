#!/usr/bin/env python3
"""Port 1732 (renut_alpha_proof_kept): render/draw.cpp's functions of the alpha test's proof, taken out of the file as they stand and run
over a changing world (alpha_kept_test.cpp), which must fail for every way of breaking them listed here; and who else must keep to what.

    python tools/tests/alpha_kept_test.py [--clang CLANG++] [--mutants [--from N] [--to N]]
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
    ('a copy gone is not noticed', 'k.gen != g_mesh_gen || ', ''),
    ('another buffer\'s vertices', 'k.copy != copy || ', 'k.copy == nullptr || '),
    ('another element of the buffer', ' || k.type != e.type) [[unlikely]]', ') [[unlikely]]'),
    ('a stride of 0', '!((d.zero_stride_mask >> stream) & 1) && ', ''),
    ('an export held', ' && g_held_exports.empty()', ''),
    ('one address for every stream', '? d.copies[stream] : nullptr', '? d.copies[0] : nullptr'),
    ('the declaration is not asked', 'ps.entry, d.declaration.elements_id,', 'ps.entry, 1u,'),
    ('nor the pixel shader\'s entry', 'ps.hash, ps.entry,', 'ps.hash, nullptr,'),
    ('nor its hash', 'd.vs.hash, ps.hash, ps.entry,', 'd.vs.hash, 1, ps.entry,'),
    ('nor the vertex shader\'s', 'AskOf(d.vs.hash, ', 'AskOf(1, '),
    ('the target\'s samples', 'a, d.depth->samples != plume::RenderSampleCount::COUNT_1, zero_drops, frame,', 'a, true, zero_drops, frame,'),
    ('a hole is solid', 'known == HostTexture::kAlphaSolid ? 1.0f : 0.0f', 'known != HostTexture::kAlphaSolid ? 1.0f : 0.0f'),
    ('a range is a hole', 'if (known == HostTexture::kAlphaRange) [[unlikely]]', 'if (false)'),
    ('a target\'s texture', 't->gpu_written ||\n      ', ''),
    ('the constants of one stage for both', 'constants[pixel].Register(reg)', 'constants[0].Register(reg)'),
    ('the first stream is every element\'s', 'e.stream = u8(s);', 'e.stream = 0;'),
    ('bounds kept that are none', 'if (!AlphaElementLocked(d, e.usage, e.usage_index, out, later))\n      return false;\n    k.copy',
     'if (!AlphaElementLocked(d, e.usage, e.usage_index, out, later))\n      out[0] = out[1] = out[2] = out[3] = {1, 1};\n    k.copy'),
    ('a shader that discards', 'if (!AlphaShaderFit(ps)) {\n    a.refused = AlphaMemo::Said::kShader;\n    return;\n  }', ''),
    ('steady draws are not told to ask again', 'w, g_alpha_proof_moves);', 'w, zero_moves);'),
    ('who waits is proven', 'said != AlphaMemo::Said::kKnown ? u32(said)', 'said != AlphaMemo::Said::kKnown && said != AlphaMemo::Said::kWaits ? u32(said)'),
    ('nothing is kept', 'if (k.copy != copy || k.gen', 'if (++k.gen; k.copy != copy || k.gen'),
]
UNSEEN = {'nothing is kept'}  # (as right, only slower)


# (the bounds' table of four places: two elements often want the same one)
SMALL = [('kAlphaVerticesKept = 1024', 'kAlphaVerticesKept = 4'), ('0xD6E8FEB86659FD93ull) >> 54]', '0xD6E8FEB86659FD93ull) >> 62]'), ('== 1u << 10', '== 1u << 2')]


def part(text, begin, end):
    at = text.index(begin)
    return text[at:text.index(end, at)]


def pieces(draw):
    struct = part(draw, 'struct AlphaProofDraw {', 'bool AlphaProvenLocked(')
    answers = part(draw, 'enum AlphaProofAnswer : u32 {', '// Only a draw that writes depth or stencil')
    rest = part(draw, 'uint64_t AlphaElementType(const HostVertexElement &e) {', 'std::string AlphaProofReport() {')
    return struct + answers + 'bool zero_moves = false;\n' + rest


def around(draw, textures, textures_h, shader, resources):
    """What the kept answers rely on elsewhere; None, or what is wrong."""
    # A whole copy's record: its bytes are written once, and it goes with g_mesh_gen raised.
    drop = part(draw, 'void DropCachedCopy(CachedStream &c) {', '\n}\n')
    if not re.search(r'if \(c\.whole \|\|[^\n]*\n\s*\+\+g_mesh_gen;', drop):
        return 'a whole copy goes without g_mesh_gen'
    if '++g_mesh_gen;' not in part(draw, 'void ClearWholeLast() {', '\n}\n'):
        return 'entries are erased without g_mesh_gen'
    whole = part(draw, 'CachedStream *WholeStreamCopy(', '\n}\n')
    if whole.index('if (c.copy)\n    return ProveStreamCopy') > whole.index('c.hash = HashGuestStream(key);'):
        return 'a copy that stands is made again in place'
    # The declaration's number says all that its elements do.
    build = part(shader, 'void BuildDeclarationLayout(', '\n}\n')
    if 'declaration.elements_id = DeclarationElementsId(declaration.elements);' not in build:
        return 'a declaration has no number'
    if 'XXH3_64bits(elements.data(), elements.size() * sizeof(GuestVertexElement))' not in shader:
        return 'a declaration\'s number is not of all its elements'
    if len(re.findall(r'elements_id = ', shader + draw + resources)) != 2:
        return 'a declaration\'s number is set elsewhere'
    # A texture's range is only known of a plain 2D one, and its shape is given at its making.
    if 't.dimension != TextureDimension::Tex2D || t.stacked || t.depth != 1' not in part(textures, 'AlphaStore AlphaStoreOf(', '\n}\n'):
        return 'the alpha of a texture that is no plain one'
    if 't.alpha_known = false;' not in part(textures, 'bool Create(HostTexture &t', '\n}\n'):
        return 'an image made again keeps the old one\'s alpha'
    line = part(textures_h, 'alignas(64) bool gpu_written', 'uint64_t checked_frame')
    if 'uint8_t alpha_known = 0;' not in line:
        return 'alpha_known has left the line every draw reads'
    # The key is asked first, and the proof itself is behind renut_alpha_proof.
    if not re.search(r'if \(AlphaKeptOn\(\) && ps\.hash && d\.vs\.hash && d\.declaration\.elements_id\)', draw):
        return 'a record without a hash or a number is kept'
    return None


BROKEN = [('draw', '    ++g_mesh_gen;  // banjo-nx (2026-10-27): mesh objects may name it\n  g_range_gen += std::exchange(c.named, false);\n  NoteDrop(&c);\n  g_stream_cache_bytes -= c.bytes;\n  g_copy_pool.Free(c.copy);\n  c.copy = {};\n  c.bytes = 0;\n}\n\n// renut-ultimate',
           '    ;\n  g_range_gen += std::exchange(c.named, false);\n  NoteDrop(&c);\n  g_stream_cache_bytes -= c.bytes;\n  g_copy_pool.Free(c.copy);\n  c.copy = {};\n  c.bytes = 0;\n}\n\n// renut-ultimate'),
          ('draw', '++g_mesh_gen;  // banjo-nx (2026-10-27): entries may be erased next', ';  //'),
          ('shader', '  declaration.elements_id = DeclarationElementsId(declaration.elements);\n', ''),
          ('textures', 't.dimension != TextureDimension::Tex2D || t.stacked || t.depth != 1', 't.stacked || t.depth != 1'),
          ('textures', '  t.alpha_known = false;  // port 1732 (another image; its Upload reads it)\n', ''),
          ('draw', 'if (AlphaKeptOn() && ps.hash && ', 'if (AlphaKeptOn() && ')]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--clang', default='C:/devkitPro/msys2/clang64/bin/clang++.exe')
    ap.add_argument('--mutants', action='store_true')
    ap.add_argument('--from', type=int, default=0, dest='first')
    ap.add_argument('--to', type=int, default=len(MUTANTS), dest='last')
    a = ap.parse_args()
    files = {k: open(GPU + p, encoding='utf-8').read() for k, p in {
        'draw': '/render/draw.cpp', 'textures': '/render/textures.cpp', 'textures_h': '/render/textures.h',
        'shader': '/d3d/hooks/shader.cpp', 'resources': '/guest/resources.h'}.items()}
    if (why := around(**files)):
        print('alpha_kept_test: ' + why)
        return 1
    for name, old, new in BROKEN:
        if files[name].count(old) != 1:
            print('alpha_kept_test: %s has %d times: %s' % (name, files[name].count(old), old))
            return 1
        if around(**{**files, name: files[name].replace(old, new)}) is None:
            print('alpha_kept_test: not seen when broken: ' + old)
            return 1
    print('alpha_kept_test: what it relies on stands, %d broken ones seen' % len(BROKEN))
    code = pieces(files['draw'])
    for old, new in SMALL:
        if code.count(old) != 1:
            sys.exit('alpha_kept_test: draw.cpp has %d times: %s' % (code.count(old), old))
        code = code.replace(old, new)
    for name, old, new in MUTANTS:
        if code.count(old) != 1:
            sys.exit('alpha_kept_test: draw.cpp has %d times: %s' % (code.count(old), old))
    clang = a.clang if os.path.exists(a.clang) else shutil.which('clang++')
    if not clang:
        print('alpha_kept_test: skipped: no clang++ (--clang)')
        return 0
    missed = []
    with tempfile.TemporaryDirectory() as tmp:

        def run(text):
            with open(tmp + '/kept.inc', 'w', encoding='utf-8') as f:
                f.write(text)
            p = subprocess.run([clang, '-std=c++20', '-O1', '-static', '-w', '-ffp-contract=off', '-I', tmp, '-I', GPU, '-I', ROOT + '/tools/tests',
                                ROOT + '/tools/tests/alpha_kept_test.cpp', '-o', tmp + '/t.exe'], capture_output=True, text=True)
            if p.returncode:
                sys.exit(p.stderr[:4000])
            return subprocess.run([tmp + '/t.exe'], capture_output=True, text=True, timeout=300)
        p = run(code)
        print(p.stdout.strip())
        if p.returncode:
            return 1
        if not a.mutants:
            print('alpha_kept_test: ok')
            return 0
        broken = MUTANTS[a.first:a.last]
        for name, old, new in broken:
            if run(code.replace(old, new)).returncode == 0:
                missed.append(name)
    missed = [m for m in missed if m not in UNSEEN]
    print('alpha_kept_test: %d broken ways, %d not seen %s' % (len(broken), len(missed), missed or ''))
    return 1 if missed else 0


if __name__ == '__main__':
    sys.exit(main())
