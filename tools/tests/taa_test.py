#!/usr/bin/env python3
"""Ports 1866, 1867 and 1971 (TAA): what the shaders, render/taa.cpp, the keys and the menu must agree on; then taa_rules_test.cpp, the settings' rules.
  python tools/tests/taa_test.py   (clang++ in the PATH)"""
import os, re, subprocess, sys, tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
read = lambda *p: open(os.path.join(ROOT, *p), encoding='utf-8').read().replace('\r\n', '\n')
GPU = ('app', 'src', 'renut_engine', 'gpu')
bad = []


def check(ok, what):
    if not ok:
        bad.append(what)
        print('FAIL:', what)


cpp, common = read(*GPU, 'render', 'taa.cpp'), read(*GPU, 'shaders', 'host', 'taa_common.glsli')
host = lambda n: read(*GPU, 'shaders', 'host', n)
RESOLVE = {'taa_resolve_ps': ('min', ''), 'taa_resolve_own_ps': ('min', 'OWN'), 'taa_resolve_rev_ps': ('max', ''), 'taa_resolve_rev_own_ps': ('max', 'OWN'),
           'taa_part_ps': ('min', 'OWN PART'), 'taa_part_rev_ps': ('max', 'OWN PART'), 'taa_over_ps': ('min', 'OWN PART OVER'), 'taa_over_rev_ps': ('max', 'OWN PART OVER'),
           # (port 1976: marks in the vectors' place)
           'taa_marks_ps': ('min', 'MARKS'), 'taa_marks_rev_ps': ('max', 'MARKS'), 'taa_marks_part_ps': ('min', 'MARKS PART'), 'taa_marks_part_rev_ps': ('max', 'MARKS PART'),
           'taa_marks_over_ps': ('min', 'MARKS PART OVER'), 'taa_marks_over_rev_ps': ('max', 'MARKS PART OVER')}
VERTEX = ('taa_resolve_vs', 'taa_copy_vs', 'taa_tiles_vs')
COPY = ('taa_copy_ps', 'taa_over_copy_ps')
TILES = ('taa_tiles_ps',)
body, heads = host('taa_resolve.glsli'), {n: host(n + '.deko3d.glsl') for n in RESOLVE}
def with_body(n):  # as the build puts it together (one level of includes), and as the compiler then sees its parts
    keep, out = [True], []
    defined = set(re.findall(r'^#define (\w+)', heads[n], re.M))
    for line in heads[n].replace('//#include "taa_resolve.glsli"', body).split('\n'):
        if line.startswith('#ifdef'): keep.append(keep[-1] and line.split()[1] in defined)
        elif line.startswith('#ifndef'): keep.append(keep[-1] and line.split()[1] not in defined)
        elif line.startswith('#else'): keep[-1] = keep[-2] and not keep[-1]
        elif line.startswith('#endif'): keep.pop()
        elif keep[-1]: out.append(line)
    assert len(keep) == 1
    return '\n'.join(out)
shaders = {**{n: with_body(n) for n in RESOLVE}, **{n: host(n + '.deko3d.glsl') for n in COPY + VERTEX + TILES}}
tuning, draw, cmake = read(*GPU, 'banjo_renut_tuning.cpp'), read(*GPU, 'render', 'draw.cpp'), read(*GPU, 'gpu.cmake')
menu, texts = read('app', 'src', 'game_menu.cpp'), read('app', 'src', 'game_menu_taa.h')

# ---- The constants: the same fields in the same order, at the push buffer's binding ----
fields = re.findall(r'^\s+u?vec4 (\w+);', common, re.M)
struct = [x.strip() for line in re.findall(r'(?:float|uint32_t) (.*?);', re.search(r'struct TaaConstants \{(.*?)\};', cpp, re.S)[1], re.S) for x in line.split(',')]
flat = [x for f in struct for x in ([f[:-3]] if f.endswith('[4]') else ['cam0', 'cam1', 'cam2'] if f == 'cam[12]' else [f])]
check(fields == flat, 'the constants: %s against %s' % (fields, flat))
check('sizeof(TaaConstants) == %d' % (16 * len(fields)) in cpp and 'layout(std140, binding = 5) uniform' in common, 'their size and place')

# ---- Textures and targets ----
for n, t in shaders.items():
    line = re.search(r'^// banjo-dk ubo=%s ssbo=%s tex=(\d+)$' % ('0x0' if n in COPY else '0x60' if '_marks_' in n else '0x20', '0x1000' if '_tiles_' in n else '0x0'), t, re.M)
    bindings = [int(x) for x in re.findall(r'layout\(binding = (\d+)\) uniform u?sampler2D', t)]
    check(line and bindings == list(range(int(line[1]))), n + ': its textures')
    if n not in VERTEX:
        call = re.search(r'PassLocked\(s, %s, [^{;]*\{([^{}]*)\}[^{};]*\);' % ('resolve_label' if n in RESOLVE else 'kOverTiles' if n in TILES else r'scene\.over \? kOverCopy : kCopy'), cpp)
        check(call and len(call[1].split(',')) >= len(bindings), n + ': as many bound')
    check(('//#include "taa_common.glsli"' in t) == (n not in COPY) and re.search(r'(?:foreach\(stem [^)]*|renut_deko3d_host_shader\(\$\{TARGET\} )\b%s\b' % n, cmake), n + ': built')
    check('#include "host_shaders/%s.deko3d.h"' % n in cpp and 'g_%s_deko3d, sizeof(g_%s_deko3d), "%s"' % (n, n, n) in cpp, n + ': used')
    check('return' not in re.sub(r'//.*', '', t[t.index('void main()'):]), n + ': no early return (port 1759)')
for n, (nearer, parts) in RESOLVE.items():
    check('#define NEARER %s\n' % nearer in heads[n], n + ': the nearer depth')
    check(re.findall(r'^#define (OWN|MARKS|PART|OVER)$', heads[n], re.M) == parts.split(), n + ': its parts')
    if 'MARKS' in parts:
        continue
    check(cpp.index({'': 'kPlain', 'OWN': 'kOwn', 'OWN PART': 'kPart', 'OWN PART OVER': 'kOver'}[parts].replace('kOwn', 'kReversedOwn' if nearer == 'max' else 'kOwn')
                    .replace('kPlain', 'kReversed' if nearer == 'max' else 'kPlain')) > 0, n + ': its kind')
kinds = dict(re.findall(r'(?:case (\w+)|default): shader\(ps, g_(\w+)_deko3d,', cpp))
check(kinds == {'kPlain': 'taa_resolve_ps', 'kOwn': 'taa_resolve_own_ps', 'kReversed': 'taa_resolve_rev_ps', 'kReversedOwn': 'taa_resolve_rev_own_ps', 'kPart': 'taa_part_ps',
                'kPartReversed': 'taa_part_rev_ps', 'kOver': 'taa_over_ps', '': 'taa_over_rev_ps', 'kOwnMarks': 'taa_marks_ps', 'kReversedOwnMarks': 'taa_marks_rev_ps',
                'kPartMarks': 'taa_marks_part_ps', 'kPartReversedMarks': 'taa_marks_part_rev_ps', 'kOverMarks': 'taa_marks_over_ps',
                'kOverReversedMarks': 'taa_marks_over_rev_ps'}, 'which shader each kind is: %s' % kinds)
check(re.search(r'const Kind kind = marked\s*\? scene\.over \? reversed \? kOverReversedMarks : kOverMarks\s*: !whole\s*\? reversed \? kPartReversedMarks : kPartMarks\s*'
                r': reversed \? kReversedOwnMarks\s*: kOwnMarks\s*: scene\.over \? reversed \? kOverReversed : kOver\s*: !whole\s*\? reversed \? kPartReversed : kPart\s*: reversed \? own \? kReversedOwn : kReversed\s*'
                r': own \? kOwn : kPlain;', cpp) and 'reversed = scene.terms.y > 0.0f;' in cpp, 'which of them')
check('const bool whole = scene.part_count == 1 && w == tw && hh == th &&' in cpp, 'the cheap ones only where the history fills its texture and one camera the picture')
r = shaders['taa_resolve_own_ps']
check(re.search(r'color_slot \| kPoint, depth_slot \| kPoint, h\.slot\[r\] \| kLinearInside, fourth\}', cpp) and
      'fourth = (marked ? marks.slot : own ? objects_slot : kNullTextureSlot) | kPoint;' in cpp and
      r.index('t_color;') < r.index('t_depth;') < r.index('t_history;') < r.index('t_motion;'), 'the textures in the order of the bindings, the history alone filtered')
video = read(*GPU, 'backend', 'video.cpp')
check('kLinearInside = kLinearBorderSamplerSlot << 20' in cpp and 'border.borderColor = plume::RenderBorderColor::TRANSPARENT_BLACK;' in video and
      'slot < kLinearBorderSamplerSlot; ++slot)' in video and 's.sampler_slot_used[kLinearBorderSamplerSlot] = true;' in video, 'no history outside the picture')
slots = {k: int(v) for k, v in re.findall(r'constexpr uint32_t (k\w*SamplerSlot|kSamplerVariants) = (\d+);', read(*GPU, 'backend', 'video.h'))}
check(slots['kLinearBorderSamplerSlot'] >= slots['kPointClampSamplerSlot'] + slots['kSamplerVariants'] and slots['kFirstDynamicSamplerSlot'] > slots['kLinearBorderSamplerSlot'],
      "the sampler's own slot: no empty texture's word with a variant, nor a game's")
check('kHistory = RenderFormat::R10G10B10A2_UNORM' in cpp and '(t.rounding - 0.5f) / 1023.0f' in cpp, 'the history has 10 bits, and its rounding is of 10')
check(cpp.count('RenderColorWriteEnable::ALPHA') == 0 and cpp.count('uint8_t(plume::RenderColorWriteEnable::') == 4 and
      'copy_ps[over].get(), target_format, kColour,' in cpp and 'copy_ps[1].get(), target_format, kColour,' in cpp, "the target's alpha is left alone")
# (a scene laid over another: alpha 0 beside it, and those pixels are not written back)
check('FX(c_b), 0.0);' in shaders['taa_over_ps'] and 'FX(c_b), 0.0);' not in shaders['taa_resolve_ps'] + shaders['taa_part_ps'] and
      'if (c.a == 0.0)\n        discard;' in shaders['taa_over_copy_ps'], 'beside a scene laid over another nothing changes')
check('if (dn == jit.z)' in shaders['taa_over_ps'] and 'put(k.jit, jx, jy, scene.over ? scene.far_depth : marks.cleared_to, 0.0f);' in cpp, "its depth's far end")
check('v0 = p * lr.xy;' in shaders['taa_copy_vs'] and 'put(k.lr, float(w) / float(tw), float(hh) / float(th), 1.0f / float(w), 1.0f / float(hh));' in cpp, "the copy reads the frame's part")
# ---- Port 1971: a scene laid over another only in the tiles it has drawn in ----
# (the pixels must be the same whichever way they are reached: nothing of them comes over the triangle)
over = shaders['taa_over_ps']
check(all(not re.search(r'layout\(location = \d\)[^;]*\bin\b', shaders[n]) for n in ('taa_over_ps', 'taa_over_rev_ps', 'taa_over_copy_ps', 'taa_tiles_ps')) and
      'v0.xy = gl_FragCoord.xy * lr.zw;' in over and 'texelFetch(t_new, ivec2(gl_FragCoord.xy), 0)' in shaders['taa_over_copy_ps'], 'its passes know their pixel by its place alone')
vs = shaders['taa_resolve_vs']
check('v0 = vec4(p, p - 0.75 * lr.zw);' in vs and 'v0.zw = v0.xy - 0.75 * lr.zw;' in over and 'v1 = p + 0.75 * lr.zw;' in vs and 'vec2 v1 = v0.xy + 0.75 * lr.zw;' in over and
      'vec3(dot(cam0.xyw, h) + jit.x * w, dot(cam1.xyw, h) + jit.y * w, w)' in vs and 'vec3(dot(cam0.xyw, h_) + jit.x * w_, dot(cam1.xyw, h_) + jit.y * w_, w_)' in over,
      'the same sums as over the triangle')
# (what a drawn pixel marks: the tiles from two pixels before its four to two after them; taa_rules_test.cpp has that this is enough)
tp, tv = shaders['taa_tiles_ps'], shaders['taa_tiles_vs']
rule = read(*GPU, 'render', 'taa_rules.h')
check('inline constexpr int32_t kTile = 16;' in rule and 'vec2 corner = gl_FragCoord.xy * 2.0;' in tp and 'textureGather(t_depth, corner * lr.zw)' in tp and
      'at = ivec2(corner);' in tp and 'a = clamp(((at - 3) >> 4) - ivec2(til.xy), ivec2(0), last), b = clamp(((at + 2) >> 4) - ivec2(til.xy), ivec2(0), last);' in tp and
      sorted(re.findall(r'tile\[(\w)\.y \* wide \+ (\w)\.x\] = til\.w;', tp)) == [('a', 'a'), ('a', 'b'), ('b', 'a'), ('b', 'b')], "a drawn pixel's tiles, inside the buffer")
check(all('d.%s != jit.z' % c in tp for c in 'xyzw') and 'discard' not in tp, 'any depth that is not the cleared one')
check('i += 8' in tv and 'equal(tile[at], til.wwww)' in tv and 'equal(tile[at + 1], til.wwww)' in tv and 'at += 2;' in tv and 'at = row * (wide >> 2);' in tv and
      '* 16.0 * lr.zw' in tv and 'row = gl_VertexID / 6,' in tv and 'vec2(til.xy) + vec2(float(' in tv, 'the rows of tiles')
check('wide = last.x + 1;' in tp and 'til.z & 0xFFFFu, til.z >> 16) - 1' in tp and 'wide = int(til.z & 0xFFFFu)' in tv and
      'k.til[2] = uint32_t(tiles.Wide()) | uint32_t(tiles.down) << 16;' in cpp and 'k.til[3] = t.tile_words.pass;' in cpp and 't.tile_words.pass += by_tiles;' in cpp, "the buffer's rows, and the pass's number")
slot = re.search(r'constexpr uint32_t kTilesSlot = (\d+);', cpp)[1]
check(all('// banjo-dk ubo=0x20 ssbo=0x%x ' % (1 << int(slot)) in t and '(binding = %s, std430)' % slot in t for t in (tp, tv)), 'its place, for both passes')
run = cpp[cpp.index('bool TaaRunLocked('):]
order = ['cmd->setGraphicsPushConstants(', 'BindStorage(cmd, kTilesSlot, t.tile_words.address, t.tile_words.count * 4);', 'PassLocked(s, kOverTiles, t.tiles.get(), h.framebuffer[n].get(),',
         'found(t.tile_words.buffer.get(), plume::RenderBufferAccess::READ);', 'cmd->barriers(plume::RenderBarrierStage::GRAPHICS, &found, 1, nullptr, 0);', 'PassLocked(s, resolve_label,']
check([run.index(x) for x in order] == sorted(run.index(x) for x in order), 'the tiles are found before they are used, and the vertices wait for them')
plume = read('app', 'thirdparty', 'plume', 'plume_deko3d_commands.cpp')
check(re.search(r'if \(bufferBarriersCount\) \{[^}]*Deko3DDataInvalidate[^}]*mode = DkBarrier_Primitives;', plume), "what a buffer's barrier is on deko3d: all before it done, the shaders' data anew")
check('t.tiles_ps.get(), kHistory, 0, "renut TAA tiles"' in cpp, "the finding writes no colour")
check('by_area && taa::TilesPay(scene.area.Texels()) && REXCVAR_GET(renut_taa_over_tiles) && banjo::renut_gpu::g_ab_off_plain != 1318 &&' in cpp and
      'REXCVAR_DEFINE_BOOL(renut_taa_over_tiles, true,' in cpp and 'case 1318: return "TAA of a scene' in tuning, 'its key, and the whole part without it')
check(re.search(r'if \(empty\)\s*cmd->clearColor\(0, plume::RenderColor\(0\.0f, 0\.0f, 0\.0f, 0\.0f\), &part, 1\);', cpp) and 'uint32_t(tiles.down),\n               by_tiles);' in cpp,
      'the history is empty where no tile is')
# ---- Port 1973: the vectors' target cleared for a scene laid over another only where it is ----
objects, draw = read(*GPU, 'render', 'fsr3_objects.cpp'), read(*GPU, 'render', 'draw.cpp')
check('cmd->clearColor(again.wide, plume::RenderColor(0.0f, 0.0f, 0.0f, 0.0f), again.clear_in, again.clears);' in draw, 'the parts a draw asks for')
check('if (o.begun && !g_move_in.Empty() && REXCVAR_GET(renut_own_motion_clear_part) && banjo::renut_gpu::g_ab_off_plain != 1319) {' in objects and
      'REXCVAR_DEFINE_BOOL(renut_own_motion_clear_part, true,' in objects and 'case 1319: return "TAA: the motion' in tuning and objects.count('o.begun = false;') == 1, 'its key; a new texture is cleared whole first')
cover = 'if (own && !marked && scene.over)\n    fsr3::ObjectMotionCoverLocked(scene.area);'
check(cover in run and run.index(cover) > run.rindex('return No(', 0, run.index('Layouts l;')) and run.index(cover) < run.index('Layouts l;'), 'what no draw asked for, before the passes, and only when they run')
# ---- Port 1976: the things that move told by their marks in the stencil ----
marks, scene_cpp = shaders['taa_marks_ps'], read(*GPU, 'render', 'fsr3_scene.cpp')
check('renut_taa_marks, true,' in cpp and "check || (REXCVAR_GET(renut_taa_marks) && banjo::renut_gpu::g_ab_off_plain != 1321), check," in cpp and
      'REXCVAR_DEFINE_BOOL(renut_taa_marks_check, false,' in cpp and 'case 1321: return "TAA: things' in tuning, 'its key, its A/B, and its diagnostic off')
# Port 1978: beside the game's counts.
draw_cpp = read(*GPU, 'render', 'draw.cpp')
check('REXCVAR_DEFINE_BOOL(renut_taa_marks_shadows, true,' in cpp and 'REXCVAR_GET(renut_taa_marks_shadows) && banjo::renut_gpu::g_ab_off_plain != 1323, REXCVAR_GET(renut_taa_marks_out),\n                      REXCVAR_GET(renut_taa_marks_together) && banjo::renut_gpu::g_ab_off_plain != 1324});' in cpp and
      'REXCVAR_DEFINE_BOOL(renut_taa_marks_together, true,' in cpp and 'case 1324: return "TAA: one mark' in tuning and
      'REXCVAR_DEFINE_BOOL(renut_taa_marks_out, false,' in cpp and 'case 1323: return "TAA: the things' in tuning, 'port 1978: its keys, their A/Bs, and its diagnostic off')
check(re.search(r'const uint32_t had = k\.things\.count;.*: g_move_as\s+\? g_move_as\s*: k\.things\.Of\(.*if \(k\.things\.count != had && g_move_shares\)\n    g_same\.Add\(g_move_clip, number\);', objects, re.S) and
      'MarksNumbersLocked(g_marks.track, k.things.count, k.things.most, k.things.full);' in objects, 'the numbers of things that move together (port 1978)')
stencil = draw_cpp[draw_cpp.index('u32 Fsr3StencilDrawLocked(const GuestDevice &device, const DrawCall &call, u32 instances, const ShaderRecord &vs, const ShaderRecord *ps,\n                                                       const'):]
stencil = stencil[:stencil.index('\n}\n')]
check(all(s in stencil for s in ('native::g_occlusion_query_open', 'call.tessellation', 'call.primitive < kTriangleList', 'call.primitive == kLineLoop', 'ask.census = ask.quads = ask.stencil = true;',
                                 'fsr3::g_jitter_x == 0.0f && fsr3::g_jitter_y == 0.0f', 'cover == 0 && still')), 'what is said of a draw that counts or asks')
check(re.search(r"if \(asks && !ask\.drops\)\n    Fsr3StencilAlphaLocked\([^;]*, ask\.alpha\);\n  bool cornered = false;\n  const int cover = DrawCoversTargetLocked\(", stencil), "the alpha of a pass that asks, and only where its pipeline has the test")
alpha = draw_cpp[draw_cpp.index('ReplayConstants *replay, AlphaWritten &w) {\n  if (!ps || !declaration'):]
alpha = alpha[:alpha.index('\n}\n')]
check('!call.up_vertices || call.tessellation)\n    return AlphaMemo::Said::kVertices;' in alpha and '*declaration, shader_strides, nullptr, 0, nullptr, none, targets.depth}' in alpha and
      re.search(r'const bool moves = g_alpha_proof_moves;.*AlphaWorkOutLocked\(.*g_alpha_proof_moves = moves;.*if \(said == AlphaMemo::Said::kKnown\)\n    w = a;', alpha, re.S),
      'by the vertices handed over alone, and what the draw\'s own pipeline hangs on stays')
check(len(re.findall(r'->straight = StraightShaderWanted\(container\);|straight = StraightShaderWanted\(container\.data\(\)\);', read('app', 'src', 'renut_engine', 'gpu', 'd3d', 'hooks', 'shader.cpp'))) == 2,
      'both ways a shader is made keep what that proof reads')
check('(g_tiles.size() >= 2 && !ask.stencil)' in draw_cpp and draw_cpp.count('ask.stencil = true') == 1, 'while tiling only the stencil of the host\'s image is asked')
for at, name in ((draw_cpp.index('fsr3_counts = Fsr3StencilDrawLocked(device, call, geometry.instance_count, *vs, ps, declaration, shader_strides, targets, device_state, replay, *f.kp)'), 'the short way'),
                 (draw_cpp.index('fsr3_counts = Fsr3StencilDrawLocked(device, call, geometry.instance_count, *vs, ps, declaration, shader_strides, targets, device_state, replay, key)'), 'the long way')):
    say = draw_cpp.index('record::NextDrawCounts(cmd, fsr3_counts);', at)
    behind = draw_cpp[say:say + 1500]
    check(re.search(r'EmitFastDraw\(|drawIndexedInstanced\(|drawInstanced\(|DrawIndexed\(', behind) and not re.search(r'setPipeline\(|setFramebuffer\(|clear\w*\(', behind[:re.search(r'EmitFastDraw\(|drawIndexedInstanced\(|drawInstanced\(|DrawIndexed\(', behind).start()]),
          'it is said right before the draw: ' + name)
check('constexpr uint32_t kMarksUniformBytes = 48 + Things::kMost * 48;' in read(*GPU, 'render', 'fsr3_objects.h') and
      all(re.search(r'struct Thing \{ vec4 r0, r1, r2; \};.*?layout\(std140, binding = 6\) uniform TaaThings\s*\{\s*uvec4 things;[^\n]*\s*uvec4 none\[2\];\s*Thing thing\[255\];\s*\};', t, re.S)
          for t in (marks, host('taa_marks_check_ps.deko3d.glsl'))) and 'constexpr uint32_t kThingsSlot = 6;' in cpp and 'kMarksUniformBytes, 48 + at, rows + at' in objects, 'the table, as it is written')
check('if (n - 1u < things.x && dn != jit.z)' in marks and re.search(r'if \(n - 1u < things\.x\)', shaders['taa_marks_over_ps']), 'a number there is, and not of a pixel that nothing was drawn to')
check('t_motion' not in marks and 't_marks' not in shaders['taa_resolve_own_ps'] and marks.replace('#define MARKS\n', '').count('layout(binding = 3)') == 1, 'one of the two')
order = ['return No("the scene\'s target could not be bound");', 'l.Record(cmd);', 'fsr3::MarksEndLocked(scene, marks);', 'BindUniform(cmd, kThingsSlot, marks.address, fsr3::kMarksUniformBytes);',
         'cmd->setGraphicsPushConstants(']
check([run.index(x) for x in order] == sorted(run.index(x) for x in order), "the marks' end behind the depth's barrier and before the passes")
again = draw[draw.index('if (fsr3::NoteDrawLocked(d))'):]
check(again.index('if (fsr3::g_marks.now)\n    fsr3::MarkDrawLocked(targets.depth, !d.rectangles && call.primitive != 1, d.depth_write);') < 200 and draw.count('fsr3_moves = fsr3::g_moves') == 2,
      'each draw of the scene is marked before it is asked whether it is drawn again')
check(scene_cpp.count('t.passes.Cleared(surface->generation);') == 1, 'the passes into a target end with its clear')
# ---- Port 1977: the scene's picture drawn beside the history (tools/tests/taa_next_test.py has whose image it is) ----
out = 'layout(location = 1) out vec4 p;'
check(all((out in shaders[n]) == ('PART' not in parts) and ('p = vec4(o.xyz, FY(c_b));' in shaders[n]) == ('PART' not in parts) for n, (_, parts) in RESOLVE.items()),
      'the whole picture alone has a second target, with the colours of the first and the alpha it had')
check(re.search(r'p = vec4\(o\.xyz, FY\(c_b\)\);\n#endif\n(#ifdef OVER\n    \}\n#endif\n)?\}\s*$', body), 'after the last of the colours')
check('both = whole && !scene.over && !check && REXCVAR_GET(renut_taa_no_copy) && banjo::renut_gpu::g_ab_off_plain != 1322\n' in run and
      'REXCVAR_DEFINE_BOOL(renut_taa_no_copy, true,' in cpp and "case 1322: return \"TAA: the scene's picture" in tuning, 'its key, its A/B')
check('if (!both && (h.target != surface ||' in run and 'for (uint32_t i = 0; !both && i < scene.part_count; ++i)' in run, 'no copy then, nor its target made anew in each frame')
order = ['NextLocked(s, kind, h, n, *surface)', 'l.To(cmd, t.next.image.texture.get(), t.next.image.layout, RenderTextureLayout::COLOR_WRITE);', 'l.Record(cmd);', 'both ? both : h.framebuffer[n].get()',
         'SwapDepthImageLocked(*surface, t.next.image);', 'h.side = n;', '++surface->writes;']
check([run.index(x) for x in order] == sorted(run.index(x) for x in order), 'the image is ready before the pass, and the target has it after')
check(run.index('const uint32_t color_slot = SurfaceSampleSlotLocked(surface);') < run.index(order[0]), 'the pass reads the image that the target had')
check(cpp[cpp.index('void TaaLeaveSlowLocked()'):].index('DropNextLocked();') < 400, 'it goes with the histories')
# (dk_h2op's numbers are instructions: tools/tests/uam_* has them; no other than those the pass was measured with)
check(set(re.findall(r'dk_h2op\((0x[0-9A-F]+|\d)u', body)) == {'0', '1', '2', '0x80', '0x12', '0x412', '0x22', '0x32', '0x4028', '0x403C', '0x482A', '0x4C3E', '0x4119', '0x411D', '0x4000',
      '0x400C', '0xE', '0x80A', '0x8000', '0x581E'}, 'the half operations')
# (0x581E: 2 g - r - b, for a scene laid over another alone: a whole picture gains nothing by a third limit)
check(shaders['taa_over_ps'].count('far_out = max(far_out, abs(GM(') == 1 and all('far_out = max(far_out' not in shaders[n] for n in shaders if n.startswith('taa_') and '_over_' not in n),
      'green against magenta where the picture behind moves on')
# No history: the rows lead far beside the picture, and nothing is kept.
check('kNowhere[12] = {0, 0, 0, -9, 0, 0, 0, -9, 0, 0, 0, 1};' in cpp and 'fresh ? kNowhere : part.rows' in cpp and
      'fresh ? 0.0f : 1.0f - shares.still, fresh ? 0.0f : shares.moving - shares.still' in cpp, 'no history')

# ---- The nearest depth's places, as FSR 3.1's pass has them ----
prepare = read(*GPU, 'shaders', 'host', 'fsr3_prepare_ps.deko3d.glsl')
check('abs(own.z - at) < abs(at * 0.002)' in r and 'abs(own.z - at) <= abs(at) * 0.002 + 1e-6' in prepare, 'which draw a vector is of')
check('dn > 0.5 ? dn - 1.0 : dn' in r and 'h.z > 0.5 ? h.z - 1.0 : h.z' in host('fsr3_object_ps.deko3d.glsl'), 'the depth it is told by')

# ---- The hooks ----
check('const bool taa_after = !fsr3_after && !DrawSummaryOf(ps).smaa_only && banjo::renut_gpu::TaaOn();' in draw, 'at a composite, and not at a menu\'s')
hook = draw[draw.index('bool CompositeHookRunLocked('):]
hook = hook[:hook.index('\n}\n')]
check(hook.index('TaaRunLocked(target, other)') < hook.index('SmaaRunLocked(') < hook.index('UiScaleAfterCompositeLocked('), 'before the upscale, SMAA only failing it')
check('smaa_after = smaa_after && !taa && (!other.other || other.area[2] > other.area[0]);' in hook and 'TaaLeaveLocked();' in hook, 'one of the two, and it is left when another is chosen')
check('if (TaaChosen() && REXCVAR_GET(renut_taa_msaa_off))' in tuning, 'one sample a pixel with it')
check('return ::renut::gpu::TaaPossible() ? kAaTaa : kAaSmaa;' in tuning, 'SMAA where there is none of it')
check('return IsDeko3D() && !Fsr3Chosen();' in cpp, 'not with FSR 3.1')
check('SetUseLocked({"TAA", shares.jitter, REXCVAR_GET(renut_taa_objects), REXCVAR_GET(renut_taa_every_scene),' in cpp and
      'REXCVAR_DEFINE_BOOL(renut_taa_every_scene, true,' in cpp, 'port 1867: every scene of a frame')
check(len(re.findall(r'for \(uint32_t i = 0; (?:!both && )?i < scene\.part_count; \+\+i\)', cpp)) == 2 and cpp.count('rect_of(scene.parts[i])') == 2 and 'by_area = scene.over && scene.part_count == 1;' in cpp, 'each part of a split screen by its own camera, in its place')
check('History histories[fsr3::kTracks];' in cpp and 'History &h = t.histories[scene.track];' in cpp, 'each its own history')
default = re.findall(r'REXCVAR_DEFINE_STRING\(renut_aa_(?:handheld|docked), "([^"]*)"', tuning)
check(default == ['', ''], 'off unless chosen')

check('SmaaRunLocked(target, smaa_fused, &smaa_weights, other.other ? other.area : nullptr)' in hook and 'upscale && !other.other && banjo' in hook, 'a second scene: SMAA in its own part alone')
# ---- The keys, the rules' defaults and the menu's ----
keys = {k: int(v) for k, v in re.findall(r'REXCVAR_DEFINE_INT32\((renut_taa_\w+), (\d+),', cpp)}
rules = {k: int(v) for k, v in re.findall(r'  int (\w+) = (\d+);', read(*GPU, 'render', 'taa_rules.h'))}
names = {'renut_taa_frames': 'frames', 'renut_taa_motion': 'motion', 'renut_taa_ghost_removal': 'ghosting', 'renut_taa_flicker': 'flicker',
         'renut_taa_sharpness': 'sharpness', 'renut_taa_jitter': 'jitter'}
check(set(keys) == set(names) and all(keys[k] == rules[n] for k, n in names.items()), 'the keys\' defaults are the rules\': %s, %s' % (keys, rules))
check(all('settings.%s = REXCVAR_GET(%s);' % (n, k) in cpp for k, n in names.items()), 'each key goes to its rule')
for k in names:
    if k != 'renut_taa_frames':
        m = re.search(r'per_cent\(tt\.\w+, "%s", (\d+), tt\.\w+\);' % k, menu)
        check(m and int(m[1]) == keys[k] and keys[k] % 10 == 0, k + ": the menu's row has the key's default")
m = re.search(r'for \(int n : \{([\d, ]+)\}\)\s*frames\.push_back.*?"renut_taa_frames", std::move\(frames\), (\d+),', menu, re.S)
steps = [int(x) for x in m[1].split(',')]
check(steps[int(m[2])] == keys['renut_taa_frames'] and steps[0] == 2 and steps[-1] == 32 and steps == sorted(steps), "the frames' row")
check('renut_taa_objects, true,' in cpp and 'PutRow(s, tt.objects, "renut_taa_objects", on_off(), 0,' in menu, "the moving objects' row")
STRING = r'"(?:[^"\\]|\\.)*"(?:\s*"(?:[^"\\]|\\.)*")*'
listing = texts[texts.index('kTaaText[kMenuLanguages] = {'):]
rows = [re.findall(STRING, x) for x in re.split(r'\n    \{(?=")', listing)[1:]]
join = lambda s: ''.join(re.findall(r'"((?:[^"\\]|\\.)*)"', s))
rows = [[join(s) for s in x] for x in rows]
count = sum(x.count('*') for x in re.search(r'struct TaaText \{(.*?)\};', texts, re.S)[1].split(';'))
check(len(rows) == 12 and all(len(x) == count and all(x) for x in rows), '%d texts in each of the 12 languages: %s' % (count, [len(x) for x in rows]))
check(all(len(set(x[:7])) == 7 and all('TAA' in y and len(y) < 60 for y in x[:7]) for x in rows), 'seven names of their own')
check(all(x[14][0] == ' ' and x[15][0] == ' ' and 'FSR 3.1' in x[14] for x in rows), 'what is added to other rows\' help begins with a space')
fonts = menu[menu.index('void AddGameMenuFonts('):menu.index('GameMenuDialog::GameMenuDialog(')]
used = re.search(r'const TaaText& tt = kTaaText\[lang\];.*?add_all\(\{(.*?)\}\);', fonts, re.S)
check(used and used[1].count('tt.') == count, "all its letters are in the menu's font")

# ---- The program ----
with tempfile.TemporaryDirectory() as d:
    exe = os.path.join(d, 't.exe')
    subprocess.run(['clang++', '-std=c++20', '-O1', '-Wall', '-Wextra', '-Werror', '-I', os.path.join(ROOT, 'app', 'src'),
                    os.path.join(ROOT, 'tools', 'tests', 'taa_rules_test.cpp'), '-o', exe], check=True)
    r = subprocess.run([exe], capture_output=True, text=True)
    print(r.stdout.strip())
    check(r.returncode == 0, 'taa_rules_test')
print('taa_test:', 'FAIL' if bad else 'ok')
sys.exit(1 if bad else 0)
