#!/usr/bin/env python3
"""Ports 2060 to 2069 (CMAA2): its shaders compiled as C++ and run on made pictures against Intel's algorithm written out pixel by pixel (cmaa2_test.cpp: the edges and
the shapes must be the same ones, the colours within 0.02 levels of 255); forms broken on purpose must be seen; then what the shaders, render/cmaa2.cpp, the
keys, the fallback to SMAA and the menu must agree on.
  python tools/tests/cmaa2_test.py   (clang++ in the PATH)"""
import os, re, subprocess, sys, tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
read = lambda *p: open(os.path.join(ROOT, *p), encoding='utf-8').read().replace('\r\n', '\n')
GPU = ('app', 'src', 'renut_engine', 'gpu')
bad = []


def check(ok, what):
    if not ok:
        bad.append(what)
        print('FAIL:', what)


host = lambda n: read(*GPU, 'shaders', 'host', n)
common = host('cmaa2_common.glsli')
PIXEL, VERTEX = ('edges_ps', 'shapes_ps', 'simple_ps', 'corner_ps', 'ready_ps', 'line_ps', 'apply_ps'), ('blocks_vs', 'corner_vs', 'ready_vs', 'lines_vs')
COMPUTE = ('edges_cs', 'edges_shared_cs', 'shapes_cs', 'zs_cs', 'colours_cs')  # (port 2065; edges_shared 2068, colours 2067)
text = {n: host('cmaa2_%s.deko3d.glsl' % n) for n in PIXEL + VERTEX + COMPUTE + ('whole_vs', 'edges_no_blue_ps')}
text = {n: t.replace('//#include "cmaa2_edges.glsli"', host('cmaa2_edges.glsli')).replace('//#include "cmaa2_shapes.glsli"', host('cmaa2_shapes.glsli'))
            .replace('//#include "cmaa2_corner.glsli"', host('cmaa2_corner.glsli')) for n, t in text.items()}  # (as the build puts it together)
cpp, rules, tuning = read(*GPU, 'render', 'cmaa2.cpp'), read(*GPU, 'render', 'cmaa2_rules.h'), read(*GPU, 'banjo_renut_tuning.cpp')


# ---- The shaders as C++ ----
def as_cpp(name, t):
    t = re.sub(r'^#version.*$|^//.*$', '', t, flags=re.M)
    t = re.sub(r'^out gl_PerVertex .*$', '', t, flags=re.M)
    t = re.sub(r'^layout\(binding = \d+, std430\).*$|^layout\(local_size_x.*$', '', t, flags=re.M)  # (its two arrays are the test's)
    t = re.sub(r'^layout\([^)]*\) (?:flat )?(?:in|out|uniform)(?: writeonly)? ', 'static ', t, flags=re.M)
    t = re.sub(r'\bout uint (\w+)', r'uint &\1', t)
    t = re.sub(r'\b(u?i?vec[234])\(', r'mk_\1(', t)
    t = re.sub(r'(?<![\w.])(\d+\.\d*(?:e[+-]?\d+)?)(?![\w.])', r'\1f', t)
    t = re.sub(r'^shared ', 'static ', t, flags=re.M).replace('memoryBarrierShared();', '').replace('barrier();', 'if (g_first_half) return;')
    t = t.replace('discard;', '{ g_discarded = true; return; }').replace('void main()', 'void main_()')
    t = re.sub(r'texelFetch\(t_edges, (.*?), 0\)\.x', r'FetchEdges(t_edges, \1).x', t)
    return 'namespace %s {\n%s\n%s}\n' % (name, t, ''.join('#undef %s\n' % m for m in re.findall(r'^#define (\w+)', t, re.M)))


corners = int(re.search(r'^#define CMAA2_CORNERS (\d+)u', common, re.M)[1])
corner_words = int(re.search(r'^#define CMAA2_CORNER_WORDS (\d+)u', common, re.M)[1])
check('constexpr uint32_t kCornerWords = %d;' % corner_words in rules, 'the words of a pixel with a corner')
brightness = lambda t: {int(c): float(w) for c, w in re.findall(r'textureGatherOffset\(t_colour, at, ivec2\(x, y\), (\d)\) \* ([\d.]+)', re.search(r'#define FOUR\(x, y\) (.*)', t)[1])}
check(brightness(text['edges_ps']) == {0: 0.299, 1: 0.587, 2: 0.114}, "Intel's brightness")


def run(texts, pictures=48):
    parts = brightness(texts['edges_ps'])
    texts = {**texts, 'edges_cs': re.sub(r'#define FOUR\(.*', re.search(r'#define FOUR\(.*', texts['edges_ps'])[0], texts['edges_cs']),
             'edges_shared_cs': texts['edges_shared_cs'].replace('c.g * 0.587 + c.r * 0.299 + c.b * 0.114', ' + '.join('c.%s * %r' % ('rgb'[c], parts[c]) for c in (1, 0, 2) if c in parts))}
    names = re.findall(r'^    (u?vec4) (\w+);', common, re.M)
    head = '#include "cmaa2_shaders.h"\n#define CMAA2_CORNERS %du\n#define CORNERS %d\n#define CMAA2_CORNER_WORDS %du\n#define LUMA(c) (%s)\n' % (corners, corners, corner_words, ' + '.join('c[%d] * %rf' % (c, w) for c, w in parts.items()))
    head += ''.join('static %s %s;\n' % x for x in names) + 'static uint32_t *head;\nstatic Words found;\n'
    set_ = '#include "cmaa2_rules_path.h"\nstatic void SetConstants(const renut::gpu::cmaa2::Constants &k, uint32_t *words, size_t count) {\n  head = words, found = {words + 8, count - 8};\n'
    set_ += ''.join('  for (int i = 0; i < 4; ++i) %s[i] = k.%s[i];\n' % (n, n) for _, n in names) + '}\n'
    with tempfile.TemporaryDirectory() as d:
        open(d + '/cmaa2_rules_path.h', 'w').write('#include "%s"\n' % os.path.join(ROOT, *GPU, 'render', 'cmaa2_rules.h').replace('\\', '/'))
        open(d + '/a.cpp', 'w', encoding='utf-8').write(head + set_ + ''.join(as_cpp(n, texts[n]) for n in PIXEL + VERTEX + COMPUTE) + '#include "%s/cmaa2_test.cpp"\n' % HERE.replace('\\', '/'))
        exe = d + '/a.exe'
        r = subprocess.run(['clang++', '-std=c++20', '-O1', '-ffp-contract=off', '-I' + HERE, '-I' + d, '-Wno-everything', '-o', exe, d + '/a.cpp'], capture_output=True, text=True)
        if r.returncode:
            return None, r.stderr[:3000]
        r = subprocess.run([exe, str(pictures)], capture_output=True, text=True)
        return r.returncode == 0, (r.stdout + r.stderr).strip()


ok, said = run(text)
print(said)
check(ok, 'the passes against the algorithm')
ok, said = run({**text, 'edges_ps': text['edges_no_blue_ps']})
check(ok, 'without blue, against the algorithm by that brightness: %s' % said)

# ---- Broken forms ----
BROKEN = [('edges_ps', 'gl_FragCoord.x > end.x', 'false', 'no end to the right'), ('edges_ps', 'gl_FragCoord.y > end.y', 'false', 'no end below'),
          ('edges_ps', '* edg.w', '* 0.12', "the steps beside an edge weigh more"),
          ('shapes_ps', 'if (standing > best)', 'if (standing >= best)', 'standing before lying'), ('shapes_ps', '4.0 - best', '3.5 - best', 'the doubt'),
          ('shapes_ps', 'MOST = 23', 'MOST = 22', 'the longest arms a pixel short'), ('shapes_ps', 'least + 1,', 'least + 2,', "the shorter arm's say"), ('shapes_ps', 'if (left + right < 5)', 'if (left + right < 4)', 'the shortest line'),
          ('simple_ps', '1.30 - float(around)', '1.20 - float(around)', 'the edges around'), ('simple_ps', '0x06090600u', '0x06090400u', 'one edge around less'),
          ('lines_vs', '* 0.22, odd_right', '* 0.20, odd_right', 'the symmetry'), ('lines_vs', 'min(n, most.y - 1u)', 'n', 'a line behind the buffer read'), ('shapes_ps', 'if (n < most.y)', 'if (true)', 'a line behind the buffer written'),
          ('line_ps', 'place > 0.25', 'place > 1.25', "the arms' meeting"),
          ('line_ps', '* 1.8, 1.8', '* 1.7, 1.7', "a line's weight"), ('blocks_vs', 'findMSB(corners) >> 3) + 1', 'findMSB(corners) >> 3)', 'a row of a cell'),
          # port 2065
          ('edges_cs', 'float(step <= max', 'float(step < max', 'an edge where there is no step'), ('edges_cs', 'edges &= rest.x;', '', 'no end to the right, by the compute pass'),
          ('edges_cs', 'any(equal(gl_GlobalInvocationID.xy, uvec2(0u)))', 'false', 'edges outside of the picture'), ('edges_cs', 'found[most.w] = 0u;', '', "the last frame's middles of Zs"),
          ('shapes_cs', 'if (m <= most.y)', 'if (true)', 'a middle of a Z behind the buffer'), ('shapes_cs', 'if (n < most.x)', 'if (true)', 'a corner behind the buffer'),
          ('shapes_cs', '& 0x02070702u) << 4', '& 0x02070702u) << 5', "a corner's edges"), ('zs_cs', '= gl_GlobalInvocationID.x; i', '= gl_GlobalInvocationID.x + 1u; i', 'a Z left out'),
          # port 2068
          ('edges_shared_cs', 'ivec2(8, 5)', 'ivec2(8, 4)', "the group's pixels a row off"), ('edges_shared_cs', '(i >> 1 & 2)', '(i >> 1 & 1)', 'pixels that no thread reads'),
          ('edges_shared_cs', 'bright[from + at * ACROSS_GROUP + 8]', 'bright[from + at * ACROSS_GROUP + 7]', "a neighbour's pixel, one short"),
          ('corner_vs', 'v & 0x06090600u', 'v & 0x06090400u', "one edge around less, of a point's"), ('corner_ps', '0.8, 0.8);', '0.7, 0.7);', "a point's weight"),
          # port 2067
          ('colours_cs', 'v & 0x06090600u', 'v & 0x06090400u', 'one edge around less, of the colours ahead'), ('colours_cs', 'i < many', 'i + 1u < many', 'a corner without its colour'),
          ('colours_cs', 'min(head[0], most.x)', 'head[0]', 'a colour behind the buffer'), ('ready_ps', '0.7998046875', '0.8046875', 'the weight of the colours ahead')]
for name, a, b, what in BROKEN:
    check(text[name].count(a) == 1, 'broken form "%s": its text' % what)
    ok, said = run({**text, name: text[name].replace(a, b)}, 16)
    check(ok is False, 'broken form "%s" is not seen: %s' % (what, said))
print('%d broken forms tried' % len(BROKEN))

# ---- The constants: the same fields in the same order, at the push buffer's binding ----
fields = re.findall(r'^    u?vec4 (\w+);', common, re.M)
struct = re.findall(r'^  (?:float|uint32_t) (\w+)\[4\];', re.search(r'struct Constants \{(.*?)\};', rules, re.S)[1], re.M)
check(fields == struct and 'sizeof(Constants) == %d' % (16 * len(fields)) in rules and re.search(r'^\s*#\s*define CMAA2_AT 5\b', common, re.M) and 'layout(std140, binding = CMAA2_AT) uniform' in common, 'the constants: %s against %s' % (fields, struct))
slot = int(re.search(r'constexpr uint32_t kFoundSlot = (\d+);', cpp)[1])
for n, t in text.items():
    line = re.search(r'^// banjo-dk ubo=(0x\w+) ssbo=(0x\w+) tex=(\d)$', t, re.M)
    uses_buffer, uses_constants = 'buffer Cmaa2Found' in t, any(re.search(r'\b%s\.' % f, t) for f in fields)
    compute = n[-3:] == '_cs'  # (the raw dispatch binds all of its own from 0 on: port 1340)
    check((compute or int(line[2], 16) == (1 << slot if uses_buffer else 0)) and ('(binding = %d, std430)' % (0 if compute else slot) in t) == uses_buffer, n + ': its buffer')
    check((compute or int(line[3]) == len(re.findall(r'uniform u?sampler2D', t))) and len(re.findall(r'uniform u?sampler2D', t)) == (n[-2:] in ('ps', 'cs')), n + ': its texture')
    check(not uses_constants or (compute or int(line[1], 16) == 0x20) and ('#define CMAA2_AT 0\n' in t) == compute and '//#include "cmaa2_common.glsli"' in t, n + ': its constants')
    check(re.search(r'g_cmaa2_%s_deko3d, sizeof\(g_cmaa2_%s_deko3d\)\}?, "cmaa2_%s"' % (n, n, n), cpp) and '#include "host_shaders/cmaa2_%s.deko3d.h"' % n in cpp, n + ': used')
    check(re.search(r'foreach\(stem [^)]*\bcmaa2_%s\b[^)]*\)[^\n]*\n\s+renut_deko3d_host_shader\(\$\{TARGET\} \$\{stem\} %s_6_0\)' % (n, n[-2:]), read(*GPU, 'gpu.cmake')), n + ': built')
check(re.search(r'if \(m\.sizes\.width != sizes\.width \|\| m\.sizes\.height != sizes\.height\)\s*m\.edges_empty = false;', cpp) and
      re.search(r'if \(!std::exchange\(m\.edges_empty, true\)\)\s*cmd->clearColor\(0, ', cpp), 'port 2061: nothing of a larger picture stays beside a smaller one')
check('${RENUT_GPU_DIR}/render/cmaa2.cpp' in read(*GPU, 'gpu.cmake'), 'render/cmaa2.cpp is built')

# ---- The passes' order, and what each waits for ----
run_ = cpp[cpp.index('Cmaa2Result Cmaa2RunLocked('):]
order = ['m.found_address + which * 16', 'cmd->barriers(plume::RenderBarrierStage::GRAPHICS | plume::RenderBarrierStage::COMPUTE, nullptr, 0, moves, count);', 'run(edges_pass, kEdgesLabel,', 'run(m.compute_pass[1].get(), kShapesLabel,',
         'run(m.compute_pass[2].get(), kFollowLabel,', '} else {', 'cmd->setGraphicsPushConstants(0, &k', 'BindStorage(cmd, kFoundSlot,', 'pass(m.edges_pass[no_blue].get()', 'cmd->barriers(plume::RenderBarrierStage::GRAPHICS, &counted, 1, moves, count);', 'pass(m.shapes_pass.get()',
         'cmd->barriers(plume::RenderBarrierStage::GRAPHICS | plume::RenderBarrierStage::COPY, &found, 1, nullptr, 0);', 'pass(points ? m.corner_pass.get() : m.simple_pass.get()', 'pass(m.line_pass.get()', 'cmd->setFramebuffer(target);',
         '++surface->writes;']
check([run_.index(x) for x in order] == sorted(run_.index(x) for x in order), 'the order of the passes')
plume = read('app', 'thirdparty', 'plume', 'plume_deko3d_commands.cpp')
check(re.search(r"if \(copyStage \|\| \(layouts & CopyLayouts\)\)\s*mode = DkBarrier_Full;", plume), "the copy stage's barrier waits for all: the front end reads the draws' numbers")
check('m.found_address + which * 16' in run_ and 'constexpr uint32_t kHeadWords = 8;' in rules and 'head[4]' in text['shapes_ps'] and 'head[1] = 1u' in text['edges_ps'] and 'head[5] = 1u' in text['edges_ps'],
      "the two draws' numbers")
# (a target seen as a texture in the pass before, and never both at once)
check('kColour = uint8_t(plume::RenderColorWriteEnable::RED)' in cpp and 'm.apply_ps.get(), target, kColour,' in cpp and cpp.count('m.apply_ps.get(), target, kColour,') == 3, "the target's alpha is left alone")

# ---- The one-shot draw: told from the discarded one by its length, in the recorder and in plume ----
record = read(*GPU, 'banjo_renut_record.cpp')
check(re.search(r'case kD3DiscardNextDraw:\s*if \(next != p\)[^\n]*\n\s*plume::Deko3DNextDrawIndirect\(cmd, At<Word64Head>\(p\)\.word\);\s*else\s*plume::Deko3DDiscardNextDraw\(cmd\);', record) and
      'void DiscardNextDraw() { g_recorder.D3Bare(kD3DiscardNextDraw); }' in record and 'g_recorder.D3Word64(kD3DiscardNextDraw, address);' in record, 'the recorder tells the two apart')
check('else if (next == Deko3DCommandList::kNextIndirect) {' in plume and 'dkCmdBufDrawIndirect(cmd, prim, cl->nextIndirect);' in plume and
      'cl->condNext && !discard && next != Deko3DCommandList::kNextIndirect' in plume, 'plume draws it')

# ---- The keys, the fallback, the A/B ----
header, draw, smaa = read(*GPU, 'banjo_renut_tuning.h'), read(*GPU, 'render', 'draw.cpp'), read(*GPU, 'render', 'smaa.cpp')
check('REXCVAR_DEFINE_BOOL(renut_cmaa2, true,' in cpp and 'return REXCVAR_GET(renut_cmaa2) && IsDeko3D() && !g_cmaa2.failed;' in cpp, 'its key; not after a failure')
check(re.search(r"v\[4\] == '2'\) \[\[unlikely\]\]\s*return ::renut::gpu::Cmaa2Possible\(\) \? kAaCmaa2 : kAaSmaa;", tuning), 'the word CMAA2; SMAA where it is not possible')
check('(mode == kAaSmaa && g_ab_off_plain != 19) || (mode == kAaCmaa2 && g_ab_off_plain != 1360)' in header and 'case 1360: return "CMAA2 ' in tuning, "SMAA's place in the frame is its own; its A/B")
check(re.search(r'Cmaa2Result cmaa2 = smaa_after && cmaa2_chosen && !other\.other \? Cmaa2RunLocked\(target\) : Cmaa2Result::kCannot;\s*smaa_after = smaa_after && cmaa2 == Cmaa2Result::kCannot;', draw) and
      'return taa || cmaa2 == Cmaa2Result::kRan || smaa || fxaa || scaled;' in draw, 'SMAA only where CMAA2 cannot: not after a second composite')
first = run_[:run_.index('g_cmaa2_entered = true;')]
check(re.search(r'if \(m\.last_frame == frame\)\s*return Cmaa2Result::kDone;\s*if \(frame < m\.retry_frame\)\s*return Cmaa2Result::kCannot;', first), 'once a frame')
check(run_.index('m.last_frame = frame;') > run_.rindex('return Cmaa2Result::kCannot;', 0, run_.index('cmd->setGraphicsPipelineLayout')) and
      not re.search(r'return Cmaa2Result::kCannot;', run_[run_.index('m.last_frame = frame;'):run_.index('++surface->writes;')]), 'nothing is recorded once it has said that it cannot')
for name, line in re.findall(r'REXCVAR_DEFINE_STRING\((renut_aa_(?:handheld|docked)), "(.*?)"', tuning):
    check(line != 'CMAA2', name + ': never the default')

check('REXCVAR_DEFINE_BOOL(renut_cmaa2_edges_without_blue, false,' in cpp and 'g_ab_off_plain == 1361' in cpp and 'case 1361: return "CMAA2: its edges' in tuning, 'the form without blue: off')

# ---- The menu ----
menu, texts = read('app', 'src', 'game_menu.cpp'), read('app', 'src', 'game_menu_cmaa2.h')
rows = re.findall(r'^    "( CMAA2.*)",$', texts, re.M)
check(len(rows) == 12 and len(set(rows)) == 12, 'its sentence in twelve languages')
check(re.search(r'if \(cmaa2\)\s*c\.push_back\(Made\(Q\("CMAA2", "CMAA2"\)\)\);', menu) and 'cmaa2 = rex::cvar::GetFlagInfo("renut_cmaa2") != nullptr;' in menu and 'kCmaa2Text[lang]});' in menu and
      cpp.index('REXCVAR_DEFINE_BOOL(renut_cmaa2') > cpp.index('#if defined(PLUME_DEKO3D)'), 'the choice, only where the key is; its letters in the font')

# ---- The licence ----
check('Copyright (c) 2018, Intel Corporation' in common and 'CHANGED from Intel' in common and 'GameTechDev/CMAA2' in read('THIRD_PARTY_NOTICES.md') and
      'Version 2.0, January 2004' in read('app', 'thirdparty', 'cmaa2', 'LICENSE.txt'), "Intel's notice, that it was changed, and the licence's text")

check('!plume::Deko3DPipelineValid(pipeline.get()))' in cpp and cpp.count('return Fail(') >= 4 and "apply[0] || Fail(" in cpp, 'a pass that cannot be drawn: SMAA')

at = lambda name: re.search(r'constexpr uint32_t %s = (\d+);' % name, rules)[1]
# ---- Port 2067, 2068 ----
check('REXCVAR_DEFINE_BOOL(renut_cmaa2_corner_colours, true,' in cpp and 'const bool ready = points && REXCVAR_GET(renut_cmaa2_corner_colours) && banjo::renut_gpu::g_ab_off_plain != 1364 && ReadyLocked(' in run_ and
      'case 1364: return "CMAA2: the corners' in tuning and '#define THREADS %su\n' % at('kColourThreads') in text['colours_cs'] and 'cmaa2::kColourThreads / 64, 1)' in run_, "port 2067's key, A/B and threads")
check('REXCVAR_DEFINE_BOOL(renut_cmaa2_edges_shared, true,' in cpp and 'if (!REXCVAR_GET(renut_cmaa2_edges_shared) || banjo::renut_gpu::g_ab_off_plain == 1365 || m.no_shared)' in cpp and
      'case 1365: return "CMAA2: its edges with each pixel' in tuning, "port 2068's key and A/B")
check(run_.index('edges_pass = points ? EdgesLocked(s) : nullptr;') < run_.index('m.last_frame = frame;') and cpp.count('return m.compute_pass[0].get();') == 2, 'where it cannot be made: the first form')
check(re.search(r'b\.textures\[0\] = colour_id \| point_id << 20;.*?run\(edges_pass, kEdgesLabel', run_, re.S), "the edges' sampler takes one pixel, as the test has it")
check('c.g * 0.587 + c.r * 0.299 + c.b * 0.114' in text['edges_shared_cs'], "Intel's brightness, there too")

# ---- Port 2065: the compute passes ----
check('#define THREADS %su\n' % at('kZThreads') in text['zs_cs'] and int(at('kZThreads')) % 64 == 0 and 'cmaa2::kZThreads / 64, 1)' in run_, 'as many threads for the Zs as the shader says')
check(cpp.count('i == 2 ? 64 : 8, i == 2 ? 1 : 4, 1)') == 1 and all('local_size_x = 8, local_size_y = 4' in text[n] for n in ('edges_cs', 'edges_shared_cs', 'shapes_cs')) and all('local_size_x = 64, local_size_y = 1' in text[n] for n in ('zs_cs', 'colours_cs')) and 'm.colours_cs.get(), 64, 1, 1)' in cpp, "the groups' sizes")
check('REXCVAR_GET(renut_cmaa2_compute) && banjo::renut_gpu::g_ab_off_plain != 1362 && !no_blue && !g_cmaa2.no_compute;' in run_ and 'case 1362: return "CMAA2: compute' in tuning, 'its key and its A/B')
check(re.search(r'if \(points && !ComputePassesLocked\(s, surface->format\)\) \{[^\n]*\n\s*points = false;\s*if \(!PassesLocked\(s, surface->format, false, no_blue\)\)\s*return Cmaa2Result::kCannot;', run_), 'without them: by the pixel passes')
check('plume::RenderTextureFlag::STORAGE | plume::RenderTextureFlag::NO_COMPRESSION' in cpp and 'FreeTextureSlotLocked(p.store_slot)' in cpp, 'the edges as an image that a compute pass writes')

print('cmaa2_test: %s' % ('%d WRONG' % len(bad) if bad else 'ok'))
sys.exit(bool(bad))
