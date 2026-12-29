#!/usr/bin/env python3
"""LSFG GPU round (2026-12-17): the three changes' keys, their A/B targets, their guards, the profile and the check;
and lsfg_order_test.cpp built and run when a host clang++ is at hand (the waves give every dispatch the graph order's
texels).

    python tools/tests/lsfg_gpu_round_test.py
"""
import os
import re
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..'))
FAILS = []


def read(rel):
    return open(os.path.join(ROOT, rel), 'rb').read().decode('utf-8', errors='replace').replace('\r\n', '\n')


def check(cond, what):
    if not cond:
        FAILS.append(what)


lsfg = read('app/src/renut_engine/gpu/backend/lsfg_present.cpp')
order = read('app/src/renut_engine/gpu/backend/lsfg_order.h')
tuning = read('app/src/renut_engine/gpu/banjo_renut_tuning.cpp')

# The keys: the three changes on (the same texels), the diagnostics off.
# The later two (A/B 649 and 650). 643-648 were six small changes that measured nothing on the console and were taken out.
SECOND = (('renut_lsfg_scale_at_present', 649, 'kAbScaleAtPresent'), ('renut_lsfg_draw_into_history', 650, 'kAbDrawIntoHistory'),
          ('renut_lsfg_draw_into_slot', 652, 'kAbDrawIntoSlot'), ('renut_lsfg_blit_copies', 653, 'kAbBlitCopies'))
GONE = ('renut_lsfg_skip_l2_flush', 'renut_lsfg_one_closing_barrier', 'renut_lsfg_one_flush', 'renut_lsfg_present_light_barrier',
        'renut_lsfg_sampler_base_level', 'renut_lsfg_skip_unshown')
for key in ('renut_lsfg_waves', 'renut_lsfg_direct_out', 'renut_lsfg_real_from_history') + tuple(k for k, _, _ in SECOND):
    check(re.search(r'REXCVAR_DEFINE_BOOL\(%s, true, "Renut"' % key, lsfg), f'{key}: on, group Renut')
for key in ('renut_lsfg_profile', 'renut_lsfg_check'):
    check(re.search(r'REXCVAR_DEFINE_DOUBLE\(%s, 0\.0, "Renut"' % key, lsfg), f'{key}: off')
check(re.search(r'REXCVAR_DEFINE_BOOL\(renut_lsfg_profile_passes, false, "Renut"', lsfg), 'renut_lsfg_profile_passes: off')
check(re.search(r'REXCVAR_DEFINE_INT32\(renut_lsfg_mode, 0, "Renut"', lsfg), 'renut_lsfg_mode stays off')

# Each change has its A/B target, named in the report, and its off half is the form before.
check('kAbWaves = 640, kAbDirectOut = 641, kAbRealFromHistory = 642, kAbScaleAtPresent = 649, kAbDrawIntoHistory = 650;' in lsfg,
      'the A/B targets 640-642, 649, 650')
for n, key in ((640, 'renut_lsfg_waves'), (641, 'renut_lsfg_direct_out'), (642, 'renut_lsfg_real_from_history')):
    check(re.search(r'case %d: return "[^"]*\(%s\)";' % (n, key), tuning), f'A/B {n} named for {key}')
check('options.waves = waves_key && ab != kAbWaves;' in lsfg, 'waves: the key and the A/B half')
# The later two: each key with its target, its name in the report and in the profile's bins.
for key, n, const in SECOND:
    check(re.search(r'case %d: return "[^"]*\(%s\)";' % (n, key), tuning), f'A/B {n} named for {key}')
    check(re.search(r'\b%s = %d\b' % (const, n), lsfg), f'{const} is {n}')
    check('"%s"' % key in lsfg[lsfg.find('kNames[kProfBins]'):], f'{key} in the profile\'s A/B lines')
    check(len(re.findall(r'[!=]= %s\b' % const, lsfg)) == 1, f'{key}: its A/B half read once')
for key in GONE:
    check(key not in lsfg and key not in tuning, f'{key}: taken out')
# (port 1583: the six numbers were given out again, 643 to port 1581: what must not come back is a switch of this round's)
check(not re.search(r'case 64[3-8]:[^;]*(?i:lsfg|frame generation|flow)', tuning), 'A/B 643-648: none is a switch of LSFG')
# With them gone, these are the form before the round again.
check('sampler->mipFilter = DkMipFilter_Linear;' in lsfg and
      'dkCmdBufBindSamplerDescriptorSet(cmd, sampler_set_->gpu(), backend::sampler_descriptor_count);' in lsfg,
      'one sampler set, trilinear')
check(lsfg.count('dkCmdBufBarrier(st.cmd, DkBarrier_Full, DkInvalidateFlags_Image | DkInvalidateFlags_L2Cache);') == 3,
      'the frame\'s first and last barriers (and the check\'s) with the L2 flush')
check('dkQueueSignalFence(queue, &st.ready[k], true);' in lsfg, 'the first fence flushes')
check('dkCmdBufBarrier(st.present_cmd, DkBarrier_Full, DkInvalidateFlags_Image);' in lsfg, 'the present thread\'s full barrier')

# Scale at present: display images of the generator's size only when they are RGBA8; the off half's form is the old one.
check('const bool at_present = scale_key && gen_format == DkImageFormat_RGBA8_Unorm;' in lsfg and
      'const uint32_t dgw = at_present ? gw : ow, dgh = at_present ? gh : oh;' in lsfg, 'scale at present: when RGBA8')
check('const bool full_size = st.gen && (dgw != ow || dgh != oh) && ab == kAbScaleAtPresent;' in lsfg and
      'Blit(st.cmd, st.gen->Generated(0), gw, gh, st.disp_full[k]->image, ow, oh);' in lsfg,
      'scale at present: the off half scales on the game\'s queue into a display-sized image')
check('if (blit || fw != w || fh != h)' in lsfg and
      'Blit(st.present_cmd, from, fw, fh, swap->textures[uint32_t(target)]->image, w, h);' in lsfg,
      'scale at present: the present thread\'s blit scales')
check('const bool from_history = drawn || (history_key && ab != kAbRealFromHistory && same_size && plain_swap);' in lsfg,
      'real from history: the key, the half, the same size, a plain swap format (or a picture drawn there)')
check('const bool same_size = st.gen && gw == ow && gh == oh;' in lsfg, 'real from history needs the generator at the '
      'display\'s size')

# The waves: made once, checked against the graph's order, and the graph's order kept when either fails.
gen = lsfg[lsfg.find('class FrameGen {'):lsfg.find('// The presentation, as colosia-nx')]
check('!lsfg_order::Waves(cache_.graph, phase, waves_[phase]) ||' in gen and
      '!lsfg_order::SameResult(cache_.graph, phase, waves_[phase]) ||' in gen, 'each phase\'s waves made and checked')
check(re.search(r'the graph\'s own order", phase\);\s*waves_\.clear\(\);\s*break;', gen), 'a failed phase: no waves at all')
check(re.search(r'if \(light_ \? !options\.graph_order\s*: options\.waves && phase < waves_\.size\(\) && '
                r'waves_\[phase\]\.size\(\) == cache_\.graph\.dispatches\.size\(\)\) \{', gen),
      'the waves used only when the phase has one step a dispatch (port 1210: the light chain\'s, checked as it is made)')
check('dkCmdBufBarrier(cmd, DkBarrier_Primitives, step.invalidate ? uint32_t(DkInvalidateFlags_Image) : 0u);' in gen,
      'a wave\'s wait, with the texture cache drop when the wave samples what was stored')
check('Record(cmd, d, phase, direct);' in gen, 'the graph\'s order still there (the off form)')
for name in ('inline bool Waves(', 'inline bool GraphOrder(', 'inline bool SameResult(', 'inline bool AccessOf('):
    check(name in order, f'lsfg_order.h: {name}')
check('#include <deko3d.h>' not in order and 'switch.h' not in order, 'lsfg_order.h builds on the PC (no deko3d)')

# Direct out: only RGBA8 images of the generator's size, one generated frame; descriptors of their own.
check(re.search(r'if \(width != w_ \|\| height != h_ \|\| format != DkImageFormat_RGBA8_Unorm \|\| generated_\.size\(\) != 1\)\s*'
                r'return false;.*?if \(!images\[OutputOf\(0, picture\)\] \|\| !images\[OutputOf\(1, picture\)\]\)\s*break;', gen, re.S),
      'SetOutputs refuses other images, and takes a picture only with an image in both slots (port 2006)')
check('(image_descriptors_ + kOutputs) * kDescriptorSize' in gen, 'room for the outputs\' descriptors')
check('const bool out = direct >= 0 && st.image == (light_ ? motion_ : graph::history_image_count);' in gen,
      'only the generated image is redirected (port 1210: in the light chain the motion field)')
# Port 1210 (fh1-nx, renut_lsfg_light): on (the user, 2026-12-26); the light chain only in a generator made for it, whole or
# not at all: anything it lacks (its shaders' code, memory, a graph it does not know) leaves the whole chain running.
check(re.search(r'REXCVAR_DEFINE_BOOL\(renut_lsfg_light, true, "Renut"', lsfg), 'renut_lsfg_light: on')
light_src = read('app/src/renut_engine/gpu/backend/lsfg_light_draw.cpp')
check('stored[2] = {g_smaa_vs_deko3d, g_lsfg_light_ps_deko3d};' in light_src and  # (port 1920: stored packed)
      'dksh[i] = DkshOf(unpacked[i].empty() ? stored[i] : std::span<const uint8_t>(unpacked[i]));' in light_src and
      re.search(r'if \(dksh\[i\]\.empty\(\)\) \{\s*why = [^;]*;\s*return nullptr;', light_src),
      'its two shaders are the build\'s own DKSH, in no cache on the card; none: refused')
check('renut_host_shader(${TARGET} lsfg_light_ps ps_6_0)' in read('app/src/renut_engine/gpu/gpu.cmake') and
      'backend/lsfg_light_draw.cpp' in read('app/CMakeLists.txt'), 'both in the build')
check(re.search(r'catch \(const std::exception &e\) \{\s*return refuse\(e\.what\(\)\);', lsfg), 'no memory for it: refused, not thrown on')
check(re.search(r'\(void\)st\.gen->MakeLight\(\);[^\n]*\n\s*const bool light = st\.gen && st\.gen->Light\(\);', lsfg),
      'the frame asks the generator what it got, not the key')
make = gen[gen.index(' bool MakeLight() {'):gen.find('  bool Light() const')]
check('!lsfg_light::MakePlan(cache_.graph, plan))' in make and 'frames_since_reset_ != 0' in make, 'the plan, on a new generator only')
check('!lsfg_order::SameResult(cache_.graph, phase, waves[phase], true, &plan.skip))' in make, 'the light waves checked')
check(make.find('light_ = true;') > make.rfind('return refuse('), 'light only when nothing was refused')
check(re.search(r'if \(light_\)\s*return false;.*?\n    outputs_ = 0;', gen, re.S), 'SetOutputs keeps the motion images\' descriptors')
check(lsfg.count('LightWaitDrawn(st.queue)') == 1 and lsfg.count('LightWaitDrawn(queue)') == 1,
      'both places the game\'s queue writes a picture wait for the last light draw')
check(re.search(r'const bool want_dump = [^;]*!light', lsfg), 'the dump leaves the light form alone')
check(re.search(r'if \(light_ && light_skip_\[d\]\)\s*continue;\s*Record\(cmd, d, phase, direct\);', gen) and
      re.search(r'before\.graph_order = true;\s*before\.direct_slot = light \? int\(k\) : -1;', lsfg) and
      'dkImageViewDefaults(&v, &st.gen->Motion(k));' in lsfg,
      'the check: the light chain\'s motion field, against its passes in the graph\'s order')
# Port 1211 (fh1-nx, renut_lsfg_recorded): on; not with a mark after each pass; the check's second run records on the spot.
check(re.search(r'REXCVAR_DEFINE_BOOL\(renut_lsfg_recorded, true, "Renut"', lsfg), 'renut_lsfg_recorded: on')
check('if (options.recorded && !options.pass_marks)' in gen, 'recorded: not with the per-pass marks')
check('bool recorded = false;' in gen, 'recorded: off in Options, so the check compares with a chain recorded on the spot')
check(re.search(r'uint32_t\(cache_\.graph\.dispatches\.size\(\)\) \+ 16u\) \* 64u', gen), 'a list\'s memory: 64 bytes a dispatch')
check('const DkImageFormat gen_format = direct_key && plain_swap ? DkImageFormat_RGBA8_Unorm : format;' in lsfg,
      'the display image is RGBA8 only with the key and a plain swap format')
check('job.gen_blit = gen_format != format || blit_copies;' in lsfg, 'the present thread converts when the formats differ')

# Real from history: the history image is not written while a job still shows from it; a generator is not destroyed
# under the present thread.
check('st.real_from[k] = -1;  // the slot\'s last job is done' in lsfg, 'the slot\'s history use ends with its job')
check(re.search(r'if \(st\.real_from\[j\] == int\(input\)\) \{\s*const CountedWait counted;[^\n]*\n\s*std::unique_lock lock\(st\.mutex\);\s*'
                r'st\.cv\.wait\(lock, \[&\] \{ return !st\.busy\[j\]; \}\);', lsfg),
      'a job showing from the history image this frame writes is waited for')
check(re.search(r'WaitPresentIdle\(\);  // a job may show its real frame from this generator\'s history image\s*'
                r'dkQueueWaitIdle\(queue\);\s*st\.gen\.reset\(\);', lsfg), 'the present thread idle before a generator goes')
check('job.real = drawn || kept ? &real : from_history ? &st.gen->History(input) : &st.disp_real[k]->image;' in lsfg,
      'the job\'s real image')
check('const bool real_blit = blit_copies || (from_history && format != DkImageFormat_RGBA8_Unorm);' in lsfg and
      'job.real_blit = real_blit;' in lsfg, 'converted into BGRA8 swap images (or blitted with blit_copies)')
check(re.search(r'if \(!from_history && !kept\) \{\s*if \(!st\.disp_real\[k\]\)\s*st\.disp_real\[k\] = '
                r'std::make_unique<OwnImage>\(dev, ow, oh, format\);\s*if \(blit_copies\)\s*'
                r'Blit\(st\.cmd, real, ow, oh, st\.disp_real\[k\]->image, ow, oh\);\s*else\s*'
                r'Copy\(st\.cmd, real, st\.disp_real\[k\]->image, ow, oh\);', lsfg),
      'the copy stays when neither a history image nor a kept target is shown; the copy engine without blit_copies')

# Draw into history: Renut's two RGBA8 targets as the generator's history images.
present = read('app/src/renut_engine/gpu/backend/present.cpp')
header = read('app/src/renut_engine/gpu/backend/lsfg_present.h')
video = read('app/src/renut_engine/gpu/backend/video.cpp')
check('static const bool on = REXCVAR_GET(renut_lsfg_draw_into_history) && REXCVAR_GET(renut_lsfg_real_from_history);' in lsfg
      and 'return height <= GeneratorMaxHeight();' in lsfg and
      'swap_format != DkImageFormat_RGBA8_Unorm && swap_format != DkImageFormat_BGRA8_Unorm' in lsfg,
      'history targets: both keys, a plain swap format, the generator at the display\'s size')
check('return ab != kAbDrawIntoHistory && ab != kAbRealFromHistory;' in lsfg, 'draw into history: off in either target\'s half')
check(re.search(r'void BeforeDraw\(uint32_t index\) \{.*?st\.cv\.wait\(lock, \[&\] \{ return !st\.busy\[j\]; \}\);.*?'
                r'dkQueueWaitFence\(st\.queue, &st\.done\[j\]\);', lsfg, re.S),
      'before the draw: the job showing from that image waited for, on the CPU and in the queue')
check('if (!a || !b || a == b || width != w_ || height != h_ || schedule_.cycle % graph::history_image_count != 0)' in lsfg,
      'SetHistory refuses other sizes and an odd cycle')
check(re.search(r'layout_\.images\[i\]\.storage != backend::no_descriptor\)\s*return false;', lsfg),
      'SetHistory refuses a chain that stores into its history images')
check('const bool no_blit_in = in_place && st.gen->InputIndex() == uint32_t(images.drawn) % 2u;' in lsfg and
      re.search(r'if \(!no_blit_in\)\s*Blit\(st\.cmd, real, ow, oh, st\.gen->Input\(\), gw, gh\);', lsfg),
      'the blit is left out only when the generator samples the very image drawn into, at its turn')
check(re.search(r'const bool history_gone = st\.gen && st\.gen->ExternalHistory\(\) &&\s*'
                r'!\(external && st\.gen->HasHistory\(images\.history\[0\], images\.history\[1\]\)\);', lsfg),
      'a generator whose history images are no longer passed is made anew')
check(re.search(r'WaitPresentIdle\(\);  // a job may show from a history image of the generator\'s own\s*'
                r'dkQueueWaitIdle\(queue\);', lsfg), 'the queues idle before the history images change')
check('void SubmitFrame(plume::Deko3DSwapChain *swap, const DkImage &real, const FrameImages &images = {});' in header and
      'void BeforeDraw(uint32_t index);' in header, 'the header\'s calls')
check('plume::RenderTextureDesc::Texture2D(out_w, out_h, 1, plume::RenderFormat::R8G8B8A8_UNORM);' in present and
      'const bool draw_history = history_ready && lsfg_present::DrawIntoHistoryNow();' in present,
      'present: two RGBA8 history targets, used when lsfg_present says so')
check(re.search(r'if \(detail::StageSubmitPlanned\(s\)\)\s*\(void\)banjo::renut_gpu::record::StageCall\('
                r'&StageLsfgBeforeDrawCall, &wait_for, sizeof\(wait_for\)\);\s*else\s*lsfg_present::BeforeDraw\(wait_for\);', present),
      'present: the wait before the draws, in the stage\'s stream when the stage submits')
check(0 < present.find('lsfg_present::BeforeDraw(wait_for);') < present.find('cmd->setFramebuffer(target_fb);'),
      'present: the wait comes before the target is bound')
check('images.drawn = draw_history ? int(turn) : -1;' in present and '++g_lsfg_frame;' in present and
      re.search(r'if \(!draw_history && !keep\)\s*\(void\)ensure\(t\);', present),
      'present: the turn, and the old target only for a frame that needs it')
check('bool StageSubmitPlanned(VideoState &s) { return StageSubmitOn(s); }' in video, 'video: StageSubmitOn for present.cpp')

# The docked pair: a kept target shown from, and the 2D blit for same-format copies.
check('const uint32_t wait_for = draw_history ? turn : 2u + turn;' in present and 'images.kept = keep ? int(2u + turn) : -1;' in present,
      'present: the kept target\'s number, for the wait and for lsfg_present')
check(re.search(r'const bool keep = !draw_history && !history && lsfg_present::DrawIntoSlotNow\(\) && ensure\(g_lsfg_kept\[0\]\) &&'
                r'\s*ensure\(g_lsfg_kept\[1\]\);', present),
      'present: kept targets only where no history image could take the picture, and only when both were made')
check('return on && banjo::renut_gpu::g_ab_off.load(std::memory_order_relaxed) != kAbDrawIntoSlot;' in lsfg,
      'draw into slot: the key and the half')
check('const bool kept = !from_history && images.kept >= int(kKeptFirst) && images.kept < int(kKeptFirst + 2);' in lsfg and
      'constexpr uint32_t kKeptFirst = 2;' in lsfg, 'a kept target: its number in range, and not when a history image is shown')
check(re.search(r'else if \(kept\)\s*st\.real_from\[k\] = images\.kept;', lsfg), 'the job\'s kept target noted for BeforeDraw')
check('if (st.real_from[j] != int(index))' in lsfg, 'BeforeDraw waits by that number')
check('const bool blit_copies = blit_key && ab != kAbBlitCopies;' in lsfg, 'blit copies: the key and the half')
check('const bool check_real = (from_history && !drawn) || kept;' in lsfg and
      'const DkImage &shown = kept ? real : st.gen->History(phase_now);' in lsfg and
      re.search(r'if \(real_blit\)\s*Blit\(st\.cmd, shown, ow, oh, st\.disp_real\[k\]->image, ow, oh\);', lsfg),
      'the check puts the shown image through the present thread\'s own copy')

# The menu's LSFG rows (the user, 2026-12-17): the flow scale, and the generated frame's size for each console mode.
menu = read('app/src/game_menu.cpp')
for key in ('renut_lsfg_height_handheld', 'renut_lsfg_height_docked'):
    check(re.search(r'REXCVAR_DEFINE_INT32\(%s, 0, "Renut",.*?\.range\(0, 1080\);' % key, lsfg, re.S),
          f'{key}: 0 by default (the shared key rules), 0-1080')
check(re.search(r'REXCVAR_DEFINE_INT32\(renut_lsfg_max_height, 720, "Renut"', lsfg), 'renut_lsfg_max_height stays 720')
check(re.search(r'REXCVAR_DEFINE_INT32\(renut_lsfg_flow, 4, "Renut"', lsfg), 'renut_lsfg_flow stays 4')
check(re.search(r'uint32_t GeneratorMaxHeight\(\) \{\s*const bool docked = banjo::renut_gpu::ConsoleModeDocked\(\);\s*'
                r'int lines = docked \? REXCVAR_GET\(renut_lsfg_height_docked\) : REXCVAR_GET\(renut_lsfg_height_handheld\);\s*'
                r'if \(lines < 360 \|\| lines > 1080\)[^\n]*\n\s*lines = REXCVAR_GET\(renut_lsfg_max_height\);\s*'
                r'return uint32_t\(std::clamp\(lines, 360, 1080\)\);', lsfg),
      'the mode\'s own height, and the shared key for 0 or a value out of range')
check(re.search(r'Settings SettingsNow\(uint32_t out_width, uint32_t out_height\) \{\s*return lsfg_rules::SettingsFor\(out_width, '
                r'out_height, GeneratorMaxHeight\(\)', lsfg) and 'const lsfg_rules::Settings settings = SettingsNow(ow, oh);' in lsfg and
      'return height <= GeneratorMaxHeight();' in lsfg and
      lsfg.count('REXCVAR_GET(renut_lsfg_max_height)') == 1, 'one place decides the height, for both threads')
check('row(lt.flow, "renut_lsfg_flow", {C(lt.full, "1", "1"), C(lt.half, "2", "2"), C(lt.quarter, "4", "4")}, 2, lt.flow_help);'
      in menu, 'the flow row: 1, 2, 4, quarter the default')
check(re.search(r'"renut_lsfg_height_handheld",\s*\{C\("640x360", "360", "360"\), C\("960x540", "540", "540"\), '
                r'C\("1280x720", "720", "720"\)\}, 2, lt\.size_help\);', menu), 'the handheld size row, 720 the default')
check(re.search(r'"renut_lsfg_height_docked",\s*\{C\("640x360", "360", "360"\), C\("960x540", "540", "540"\), '
                r'C\("1280x720", "720", "720"\),\s*C\("1920x1080", "1080", "1080"\)\},\s*2, lt\.size_help\);', menu),
      'the docked size row, with 1080, 720 the default')
check('PutRow(s, label, key, choices, def, help);' in menu and re.search(
    r'Setting& PutRow\([^)]*bool restart = false,\s*bool always_in_file = false\)', menu),
      'the rows write no line at their defaults')
# (get: rex::cvar::GetFlagByName, or port 1951's ValueWithoutConfigFile)
check(re.search(r'if \(lines < 360 \|\| lines > 1080\)\s*return get\("renut_lsfg_max_height"\);', menu),
      'a size never picked shows what the shared key gives')
check('if (s.key == "renut_lsfg_flow" && get(s.key) == "3")' in menu, 'the flow key\'s 3 shows as 4')
table = menu[menu.find('inline const LsfgRowsText kLsfgRowsText[blur::kMenuLanguages] = {'):menu.find('// Ports 1118 and 1120')]
entries = re.findall(r'\n    \{"', table)
check(len(entries) == 12, f'the rows\' text in twelve languages ({len(entries)})')
check(len(re.findall(r'"[^"\n]+", "[^"\n]+", "[^"\n]+", "[^"\n]*LSFG[^"\n]*",\n', table)) == 12,
      'each language: three flow choices and the size row\'s label')
# Ports 1118 and 1120: the line above the help of LSFG's rows, when it is on and does not run.
status = menu[menu.find('inline const LsfgStatusText kLsfgStatusText[blur::kMenuLanguages] = {'):menu.find('std::string LsfgStatusLine(')]
check(len(re.findall(r'\n    \{"', status)) == 12, 'the status line in twelve languages')
check([status.count(x) for x in ('{done}', '{total}', '{folder}', '{why}')] == [12] * 4, 'its names, once each in every language')
check(all(f'kLsfgStatusText[lang].{x}' in menu for x in ('looking', 'making', 'no_dll', 'failed')),
      'its characters are in the footer font')
check('LsfgPrepare(false);' in menu and 'LsfgPrepare(true);' in menu, 'the menu asks for the shader cache')
check(menu.find('row(lt.flow, "renut_lsfg_flow"') > menu.find('add(T_LSFGQ, "renut_lsfg_performance"') > 0 and
      menu.find('row(lt.flow, "renut_lsfg_flow"') < menu.find('add(T_MSAA, "msaa_level"'), 'the rows under the LSFG rows')

# The profile records nothing when off; the check compares the two forms.
check('if (!p.block || !p.live[p.slice] || p.count[p.slice] >= kProfMarks || label >= kProfLabels)' in lsfg,
      'no mark without the profile, none past the frame\'s room')
check('if (profile_s > 0.0) {' in lsfg, 'the profile\'s memory only with the key')
check(re.search(r'FrameGen::Options before;\s*before\.graph_order = true;[^}]*?st\.gen->Dispatches\(st\.cmd, phase_now, before\);', lsfg),
      'the check runs the phase as it was before')
check('"[lsfg check] DIFFERENT' in lsfg and '"[lsfg check] {}: the generated frame is the same bytes' in lsfg,
      'the check\'s two lines')
check('st.prof.skip[i] = true;' in lsfg, 'a frame with read-backs is left out of the profile')

# lsfg_order_test.cpp, when a host compiler is at hand.
clang = shutil.which('clang++') or next((p for p in ('C:/devkitPro/msys2/clang64/bin/clang++.exe',) if os.path.exists(p)), None)
if clang:
    lib = os.path.join(ROOT, 'app/thirdparty/lsfg-deko3d')
    srcs = [os.path.join(ROOT, 'tools/tests/lsfg_order_test.cpp')] + [
        os.path.join(lib, 'src', n) for n in ('image_graph.cpp', 'shader_set.cpp', 'schedule.cpp', 'error.cpp',
                                              'pe_resources.cpp', 'sha256.cpp', 'spirv_module.cpp')]
    with tempfile.TemporaryDirectory() as tmp:
        exe = os.path.join(tmp, 'lsfg_order_test.exe')
        env = dict(os.environ, PATH=os.path.dirname(clang) + os.pathsep + os.environ.get('PATH', ''))
        build = subprocess.run([clang, '-std=c++20', '-O1', '-I', os.path.join(ROOT, 'app/src'), '-I',
                                os.path.join(lib, 'include')] + srcs + ['-o', exe], capture_output=True, text=True, env=env)
        check(build.returncode == 0, 'lsfg_order_test.cpp does not build: ' + (build.stdout + build.stderr)[-600:])
        if build.returncode == 0:
            run = subprocess.run([exe], capture_output=True, text=True, env=env)
            check(run.returncode == 0 and 'lsfg_order_test: OK' in run.stdout,
                  'lsfg_order_test failed: ' + (run.stdout + run.stderr)[-600:])
            check(re.search(r'performance x2 flow 1/4\s+100 dispatches, cycle 6: 84 waits in the graph\'s order, 41 in waves',
                            run.stdout), 'the performance chain at x2: 84 waits to 41')
        # Port 1210: the light chain on the same graph.
        exe = os.path.join(tmp, 'lsfg_light_test.exe')
        build = subprocess.run([clang, '-std=c++20', '-O1', '-I', os.path.join(ROOT, 'app/src'), '-I', os.path.join(lib, 'include'),
                                os.path.join(ROOT, 'tools/tests/lsfg_light_test.cpp')] + srcs[1:] + ['-o', exe],
                               capture_output=True, text=True, env=env)
        check(build.returncode == 0, 'lsfg_light_test.cpp does not build: ' + (build.stdout + build.stderr)[-600:])
        if build.returncode == 0:
            run = subprocess.run([exe], capture_output=True, text=True, env=env)
            check(run.returncode == 0 and 'lsfg_light_test: OK' in run.stdout, 'lsfg_light_test failed: ' + (run.stdout + run.stderr)[-600:])
else:
    print('note: no host clang++ found, lsfg_order_test.cpp not run')


# Port 1213 (fh1-nx, KazekiKitten): no block of frame generation ends the process, and a shortage is tried again.
light_draw = read('app/src/renut_engine/gpu/backend/lsfg_light_draw.cpp')
check(lsfg.count('dkMemBlockCreate(') == 1 and 'dkMemBlockCreate(' not in light_draw,
      'every block comes from MakeBlock')
check(re.search(r'if \(g_blocks_from\)\s*return g_blocks_from->makeBlock\(size, flags, "frame generation"\);', lsfg) and
      re.search(r'if \(g_blocks_from\)\s*g_blocks_from->destroyBlock\(block\);', lsfg), 'and goes back the way it came')
check(re.search(r'if \(!retry\) \{\s*SubmitFrameParts\(swap, real, images\);\s*return;', lsfg), 'renut_lsfg_retry off: as before')
check(re.search(r'if \(!st\.gen && g_short\)\s*throw Shortage', lsfg), 'a generator without memory is not remembered as unfit')
check(lsfg.index('if (g_retry.Waiting(NowNs()))') < lsfg.index('return 1u;'), 'no frame generation while it waits')
let_go = lsfg[lsfg.index('static void LetGo() {'):lsfg.index('void SubmitFrame(plume::Deko3DSwapChain *swap', lsfg.index('static void LetGo() {'))]
check(let_go.index('WaitPresentIdle();') < let_go.index('dkQueueWaitIdle(st.queue);') < let_go.index('st.gen.reset();'),
      'nothing is let go under a queue that uses it')

# Port 2006 (scconv-nx, splatterhouse-nx): mode 4, the pictures' own times.
check(re.search(r'REXCVAR_DEFINE_INT32\(renut_lsfg_mode, 0, "Renut".*?\.range\(0, 4\);', lsfg, re.S), 'mode 4 is in range, and off is the default')
check(re.search(r'REXCVAR_DEFINE_INT32\(renut_lsfg_dynamic_max, 2, "Renut".*?\.range\(1, 3\);', lsfg, re.S) and
      re.search(r'REXCVAR_DEFINE_INT32\(renut_lsfg_dynamic_hold, 30, "Renut".*?\.range\(0, 60\);', lsfg, re.S), "mode 4's keys")
check(re.search(r'if \(options\.times >= 0 && timed_\) \{\s*DispatchParts\(cmd, phase, options\);\s*return;\s*\}\s*if \(options\.recorded', gen) and
      'int times = -1;' in gen, 'the other modes run the chain in one piece, as before')
parts = gen[gen.index('void MakeParts() {'):gen.index('  DkCmdList RecordedList(')]
check('if (!asked_)' in parts and 'PictureRepeats(cache_.graph, schedule_.cycle, skip)' in parts and
      'lsfg_order::PartsAsOne(parts_[0][phase], parts_[1][phase]), true, skip)' in parts and parts.rfind('timed_ = true;') > parts.rfind('return refuse('),
      'its parts are made for mode 4 alone, and checked')
frame = lsfg[lsfg.index('static void SubmitFrameParts('):lsfg.index('static void LetGo() {')]
check(frame.index('dkFenceWait(&st.fences[last], -1);') < frame.index('st.gen->SetTimes(k, plan.time, plan.generated);') <
      frame.index('dkCmdBufBarrier(st.cmd, DkBarrier_None, DkInvalidateFlags_Shader);') < frame.index('st.gen->Dispatches('),
      "a slot's times are written when the queue is done with them, and its constants dropped before the chain")
check('const bool gap = since >= 250e6;' in frame and 'const double since = st.last_ns ? double(now - st.last_ns) : 0.0' in frame,
      'a gap is asked of the time itself, not of the average\'s capped one')
check('!st.gen->Timed() || !direct ? 1u :' in frame, 'several pictures only where each has a place of its own')
worker = lsfg[lsfg.index('void PresentWorker() {'):lsfg.index('void EnsurePresentThread(')]
check('if (job.light && g + 1 == job.gens)\n        LightDrawn(k);' in worker, 'the two pictures are let go after the last draw from them')
check('st.rates.LeftOut();' in worker, "a real frame left out counts as the game's")
check('C(dt.label, "4", "4"), C(Tr(C_OFF), "0", "0")}, 4,' in menu, "the menu's Dynamic, Off the default")
dynamic = menu[menu.find('inline const LsfgDynamicText kLsfgDynamicText[blur::kMenuLanguages] = {'):menu.find('// The user (2026-12-17): "Give an option')]
check(len(re.findall(r'\n    \{"', dynamic)) == 12, 'its text in twelve languages')

# Port 1215 (fh1-nx, KazekiKitten): the generator's GPU time without the profile, for dynamic resolution's budget.
chain = lsfg[lsfg.index('static void SubmitFrameParts('):lsfg.index('static void LetGo() {')]
check(chain.index('dkFenceWait(&st.fences[i], -1);') < chain.index('TimesTake(i * 2)') < chain.index('TimesMark(st.cmd, i * 2);')
      < chain.index('st.gen->Dispatches(') < chain.index('TimesMark(st.cmd, i * 2 + 1);') < chain.index('Submit(queue, st.cmd);'),
      'the slice\'s two reports: read after its fence, written around the chain')
made = lsfg[lsfg.index('static void MakeSubmitObjects('):lsfg.index('static void RecordDump(')]  # port 1447: SubmitFrameParts' first frame
check('st.times = std::move(times);' in made and chain.index('MakeSubmitObjects(st, dev, queue, profile_s);') < chain.index('EnsurePresentThread(dev);'),
      'made before the present thread reads them')
surfaces = read('app/src/renut_engine/gpu/render/surfaces.cpp')
check(re.search(r'REXCVAR_DEFINE_BOOL\(renut_dynamic_lsfg_time, true, "Renut"', surfaces), 'renut_dynamic_lsfg_time: on')
governor = surfaces[surfaces.index('void NoteGpuFrameForDynamicResolution(double gpu_ms) {'):]
check(governor.index('budget = std::max(budget, cpu_average);') < governor.index('budget = BudgetLess(budget,') <
      governor.index('const double up_limit ='), 'taken off after the CPU side\'s time, before the limits are made from it')
if FAILS:
    print('FAIL:')
    for f in FAILS:
        print('  -', f)
    sys.exit(1)
print('lsfg_gpu_round_test: OK')
