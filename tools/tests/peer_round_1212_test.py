#!/usr/bin/env python3
"""Ports 740, 742-748 and 750-752 (N_PLUS-NX, blacklight_reswitch 1.2.1, Project G.E.C.K.; 2026-12-12): the tools' parts by running
them, the rest by the rules their sources must keep. Port 739 has localize_tailcall_r1_test.py, port 741
frame_cap_grid_test.cpp.
  python tools/tests/peer_round_1212_test.py
"""
import glob
import json
import os
import re
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, 'tools'))
import deko3d_host_shader as dhs  # noqa: E402
import pointer_fixpoint as pf  # noqa: E402
import post_codegen as pc  # noqa: E402

bad = []


def check(cond, what):
    if not cond:
        bad.append(what)


def read(*p):
    return open(os.path.join(ROOT, *p), encoding='utf-8', errors='replace').read()


# 740: each of the upscale's shaders is made when it is missing, whichever pass made the vertex shader first.
ui = read('app', 'src', 'renut_engine', 'gpu', 'render', 'ui_scale.cpp')
check('if (!p.vs || !p.ps[0]) {' in ui and not re.search(r'if \(!p\.vs\) \{\s*p\.vs = ', ui), '740: the old guard')

# 742: the limiter holds LSFG's 25 x2 / 20 x2 only while a generator runs, and lets go on every way out.
lsfg = read('app', 'src', 'renut_engine', 'gpu', 'backend', 'lsfg_present.cpp')
keys = next((t for t in (open(p, encoding='utf-8', errors='replace').read() for p in sorted(glob.glob(os.path.join(ROOT, 'app', 'src', '*_keys.cpp'))) + glob.glob(os.path.join(ROOT, 'app', 'src', 'renut_engine', 'frameHooks.cpp'))) if 'if (fps != k.fps)' in t), '')  # (a port has its own: rr6_keys.cpp, banjo-nx's frameHooks.cpp)
planned = lsfg[lsfg.index('uint32_t Planned('):lsfg.index('bool Active()')]
check(planned.count('g_renut_lsfg_hold_fps.store(0') == planned.count('return 0;') >= 4, '742: a way out keeps the hold')
check('const bool held = hold_ns > 0 && st.gen != nullptr;' in lsfg, '742: held without a generator')
check('held > 0 && (fps <= 0 || fps > held)' in keys, '742: a lower cap must stay')

# 743: a provisional answer ages out, a new generation ends it, the verify mode never keeps one.
draw = read('app', 'src', 'renut_engine', 'gpu', 'render', 'draw.cpp')
at = draw.index('const auto fresh = [&](const FastPipeline &e)')  # port 1422: 'answers' without the inputs' compare
rule = draw[at:at + 1000]
# (port 1429: the tick beside the entries, g_fast_pipeline_made)
# (port 1601: the form for the usual switches is not taken in 63's half, FdlUsual)
check('e.provisional && (kUsual || ab_off != 63) && !verify && ProvisionalTicks() - g_fast_pipeline_made[&e - g_fast_pipelines] < '
      'ProvisionalKeepTicks()' in ' '.join(rule.split()),
      '743: the keep rule')
check('e.generation == g_fast_pipeline_generation' in rule, '743: the generation')
check('bool hit = same && fresh(*cp);' in draw and 'if (other_same && fresh(other)) {' in draw, '743: an answer has the inputs too')

# 744: no report, no counts for it; the heap walk off by default.
tune = read('app', 'src', 'renut_engine', 'gpu', 'banjo_renut_tuning.cpp')
check('if (report_seconds <= 0.0 || since < report_seconds)' in tune and '.range(0, 600)' in tune, '744: 0 = no report')
check('bool on = REXCVAR_GET(prototype_report_seconds) > 0;' in draw, '744: the counts')
check('REXCVAR_DEFINE_INT32(banjo_renut_heap_walk_every, 0,' in
      read('app', 'src', 'renut_engine', 'gpu', 'backend', 'memory_report.cpp'), '744: the heap walk')

# 745, 746: build options, off / as before.
cm = read('app', 'cmake', 'banjo_renut_gpu.cmake')
check('set(RENUT_SUBMIT_RUN_DRAWS 6 CACHE' in cm, '745: 6 draws by default')
check(re.search(r'option\(RENUT_HOOK_BISECT "[^"]*" OFF\)', cm), '746: off by default')
sel = read('app', 'src', 'renut_engine', 'gpu', 'banjo_renut_select.h')
check('#define BANJO_RENUT_HOOK_RUNS(subroutine) (::banjo::renut_gpu::ActiveNow())' in sel and
      sel.count('if (BANJO_RENUT_HOOK_RUNS(subroutine)) {') == 2, '746: the hooks of an ordinary build')

# 747: the tools.
got = dhs.clip_inputs('a = gl_ClipDistance[0][1]; b = gl_in[i].gl_ClipDistance[0]; c = gl_ClipDistance[0]; '
                      'd = x.gl_ClipDistance[1][0];')
check(got == 'a = gl_in[0].gl_ClipDistance[1]; b = gl_in[i].gl_ClipDistance[0]; c = gl_ClipDistance[0]; '
             'd = x.gl_ClipDistance[1][0];', '747: clip_inputs: ' + got)
with tempfile.TemporaryDirectory() as d:
    app = os.path.join(d, 'app')
    os.makedirs(os.path.join(app, 'config'))
    os.makedirs(os.path.join(d, 'scratch'))
    open(os.path.join(app, 'config', 'renut_funcs.toml'), 'w').write('[functions]\n"0x82000100" = { }\n')
    open(os.path.join(app, 'overrides.toml'), 'w').write('[functions]\n"0x82000200" = { end = 0x82000240 }\n')
    saved = pf.APP, pf.OVERRIDES, pf.subprocess.run
    pf.APP, pf.OVERRIDES = app, os.path.join(app, 'overrides.toml')
    pf.subprocess.run = lambda *a, **k: None  # (the generator itself is not run)
    try:
        pf.scratch_codegen('rexglue', os.path.join(d, 'scratch'), {0x82000100, 0x82000200, 0x82000300})
    finally:
        pf.APP, pf.OVERRIDES, pf.subprocess.run = saved
    toml = open(os.path.join(d, 'scratch', 'overrides.toml')).read()
    names = re.findall(r'^"0x([0-9A-F]{8})"', toml, re.M)
    check(sorted(names) == ['82000100', '82000200', '82000300'], '747: pointer_fixpoint writes %s' % names)
    saved = pc.APP
    pc.APP = app
    try:
        open(os.path.join(app, 'config', 'hot_edges.txt'), 'w').write('')
        check(pc.per_game_list('hot_edges.txt', 'x') == os.path.join(app, 'config', 'hot_edges.txt'), '747: a list')
        check(pc.per_game_list('r1_local_choice.json', 'x') is None, '747: a missing list')
    finally:
        pc.APP = saved

# 748: the table's shape, and no null read after NtCreateFile's folder handle.
table = json.load(open(os.path.join(ROOT, 'tools', 'xdk_2.0.6274_renut_sigs.json'), encoding='utf-8'))
check(len(table) > 250 and all(v['xdk'] == '2.0.6274' and re.fullmatch(r'[0-9a-f]{40}', v['signature'])
                               for v in table.values()), '748: the 2.0.6274 table')
check('if (!root_file || root_file->type() != XObject::Type::File) {' in
      read('sdk', 'src', 'kernel', 'xboxkrnl', 'xboxkrnl_io.cpp'), '748: the folder handle')
check('kLastChunkBytes == 48' in read('app', 'src', 'renut_engine', 'gpu', 'guest', 'command_buffers.cpp'), '748: 48')

# 750: the queue's compute jobs, and LSFG only with swap images that are not compressed.
dk = read('app', 'thirdparty', 'plume', 'plume_deko3d.cpp')
opt = read('app', 'src', 'renut_engine', 'gpu', 'banjo_renut_deko3d.cpp')
check('qm.maxConcurrentComputeJobs = std::clamp<uint32_t>(g_deko3dOptions.maxComputeJobs, 128u, 4096u);' in dk and
      'REXCVAR_DEFINE_INT32(renut_lsfg_compute_jobs, 512,' in opt and 'options.maxComputeJobs = ' in opt, '750: the jobs')
check('if (plume::Deko3DGetOptions().swapchainCompression) {' in planned, '750: compressed swap images')
check(re.search(r'mode_now == 1 \? 30 : mode_now == 2 \? 25 : mode_now == 3 \? 20\s*:', lsfg), '750: 30 x2 held by the limiter')

# 751: the answer's bit is no other's, it is in every kept key, and no other discard is left.
pipe = read('app', 'src', 'renut_engine', 'gpu', 'render', 'pipeline.cpp')
check('kEarlyDepthWord = 34, kEarlyDepthWordBit = 0x20u' in draw and 'key.sasrt_words[34] & 0x20u' in pipe, '751: the bit')
used = 0
for m in re.finditer(r's\.w\[34\] \|= (\d+)u;', draw):
    used |= int(m.group(1))
check(used and not used & 0x20, '751: the bit is another answer\'s too (%x)' % used)
check(draw.count('u32(early_depth) << 30') == 1 and
      'u32((key.sasrt_words[kEarlyDepthWord] & kEarlyDepthWordBit) != 0) << 30' in draw, '751: misc in both paths')
rule = pipe[pipe.index('bool early_listed ='):pipe.index('if (key.pixel_shader && banjo::renut_gpu::EarlyZOn()')]
check(all(x in rule for x in ('key.alpha_func == 8', '!key.blend_skip', '!key.alpha_to_coverage', 'VsKillAndOn()')),
      '751: another discard')

# 752: off, and only where a whole plain resolve is made.
check('REXCVAR_DEFINE_BOOL(renut_ms_resolve_draw, false,' in draw and
      '(eight || MsResolveDrawOn()) && slice == 0 && z == 0 && dest_level == 0 && exp_bias == 0 &&' in draw, '752: the rule')

print('peer_round_1212_test:', 'PASS' if not bad else 'FAIL: ' + '; '.join(bad))
sys.exit(1 if bad else 0)
