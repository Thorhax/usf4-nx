#!/usr/bin/env python3
"""Ports 717-722 (FNV-NX v1.1, CypherNoodle/FNV-NX 6b932cf): each fix where it belongs, its key, its guards.

    python tools/tests/fnv_v11_ports_test.py
"""
import os
import random
import re
import sys
import tempfile

ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..'))
sys.path.insert(0, os.path.join(ROOT, 'tools'))
FAILS = []


def read(rel):
    return open(os.path.join(ROOT, rel), 'rb').read().decode('utf-8').replace('\r\n', '\n')


def check(cond, what):
    if not cond:
        FAILS.append(what)


def body(text, signature):
    """The text of the function that starts with signature, up to its closing brace at column 0."""
    i = text.find(signature)
    if i < 0:
        return ''
    j = text.find('\n}\n', i)
    return text[i:j + 3]


# ---- 717: the keyboard applet
xam = read('sdk/src/kernel/xam/xam_ui_switch.cpp')
check('extern "C" __attribute__((weak)) void RexSwitchKeyboardPausePresentation(bool) {}' in xam,
      '717: the weak default in xam_ui_switch.cpp')
show = xam.find('rc = swkbdShow(')
check(0 <= xam.rfind('RexSwitchKeyboardPausePresentation(true)', 0, show) < show, '717: the pause before swkbdShow')
close = xam.find('swkbdClose(&kbd);', show)
check(close < xam.find('RexSwitchKeyboardPausePresentation(false)', show) < xam.find('WaitForButtonsReleased();', show),
      '717: the resume after swkbdClose, before the buttons wait')

present = read('app/src/renut_engine/gpu/backend/present.cpp')
check(re.search(r'REXCVAR_DEFINE_BOOL\(renut_keyboard_pause_present, true, "Renut"', present),
      '717: renut_keyboard_pause_present, on')
pl = body(present, 'void PresentLocked(VideoState &s, const PresentImage *image, uint64_t swap = 0, bool overlay_only = false) {')
paused_at = pl.find('if (g_keyboard_presentation_paused)')
check(0 < paused_at < pl.find('ApplyVsync(s);') and paused_at < pl.find('RebuildSwapChain(s)'),
      '717: PresentLocked leaves the swap chain alone while paused (before vsync and any rebuild)')
check('detail::SubmitAndAdvance(s, nullptr, nullptr);' in pl[paused_at:paused_at + 300],
      '717: the guest work still submitted while paused')
fn = body(present, 'extern "C" void RexSwitchKeyboardPausePresentation(bool paused) {')
check(fn and 'REXCVAR_GET(renut_keyboard_pause_present)' in fn, '717: the pause reads its key')
check(('std::lock_guard lock(s.mutex);' in fn or 'std::unique_lock lock(s.mutex);' in fn) and '!s.swap_chain' in fn and '!IsDeko3D()' in fn,
      '717: the pause under the renderer mutex, deko3d with a swap chain only')
check(fn.find('WaitStageCall(g_last_present_call)') < fn.find('RexSwitchPerfPresentQuiesce(window)'),
      '717: the staged present finished before the dequeued buffer goes back')
check('#if defined(__SWITCH__) && defined(PLUME_DEKO3D)\n// Port 717' in present, '717: Switch deko3d builds only')
vp = body(present, 'void Video::Present(const PresentImage *image, uint64_t swap) {')
check('if (!g_present_staged && !g_keyboard_presentation_paused)' in vp, '717: no present fence noted while paused')
ov = body(present, 'void Video::PresentOverlayOnly() {')
check('g_keyboard_presentation_paused)' in ov, '717: no overlay-only present while paused')

# ---- 718: window notifications on deko3d
video = read('app/src/renut_engine/gpu/backend/video.cpp')
rr = body(video, 'void Video::RequestResize() {')
check(re.search(r'REXCVAR_DEFINE_BOOL\(renut_deko3d_window_resize_skip, true, "Renut"', video),
      '718: renut_deko3d_window_resize_skip, on')
check(rr.find('if (skip && IsDeko3D())') < rr.find('resize_requested.store(true'), '718: deko3d returns before the request')
check(present.count('resize_requested.store(true') + present.count('resize_requested->store(true') >= 2,
      '718: a failed present (immediate and staged) still asks for its rebuild')

# ---- 719: the dynamic resolution controller starts again
surf = read('app/src/renut_engine/gpu/render/surfaces.cpp')
note = body(surf, 'void NoteGpuFrameForDynamicResolution(double gpu_ms) {')
dyn = body(surf, 'static void NoteDynamicFrame(double gpu_ms, int count) {')  # port 1439: the active controller's part
check(re.search(r'REXCVAR_DEFINE_BOOL\(renut_dynamic_restart, true, "Renut"', surf), '719: renut_dynamic_restart, on')
check('if (!std::isfinite(gpu_ms) || gpu_ms <= 0.0)' in dyn, '719: a time that is not a number is not averaged')
check(re.search(r'if \(count < 2\)[^\n]*\n\s*g_dynamic_was_active = false;\s*else\s*NoteDynamicFrame\(gpu_ms, count\);', note),
      '719: off marks the controller inactive')
check('const bool reset = restart && (!g_dynamic_was_active || mode != last_mode);' in dyn, '719: the reset condition, keyed')
check(dyn.find('const bool reset') < dyn.find('average = average > 0.0 && !reset'), '719: the average restarts')
check('if (reset)\n      cpu_average = 0.0;' in dyn, '719: the CPU side average restarts')
check('#include <cmath>' in surf, '719: <cmath> for std::isfinite')


# The controller's state machine, as the C++ (restart on and off): a run that goes off and back on, and a mode change.
def run(restart, frames):
    st = dict(was_active=False, average=0.0, last_mode=None, resets=0)
    weight = 0.06
    for count, mode, ms in frames:
        if count < 2:
            st['was_active'] = False
            continue
        if ms != ms or ms in (float('inf'), float('-inf')) or ms <= 0.0:
            continue
        if st['last_mode'] is None:
            st['last_mode'] = mode
        reset = restart and (not st['was_active'] or mode != st['last_mode'])
        st['was_active'] = True
        if mode != st['last_mode'] or reset:
            st['last_mode'] = mode
            st['resets'] += reset
        a = st['average']
        st['average'] = a * (1 - weight) + ms * weight if a > 0.0 and not reset else ms
    return st


frames = [(5, 0, 40.0)] * 50 + [(0, 0, 40.0)] * 5 + [(5, 0, 10.0)] + [(5, 1, 20.0)] + [(5, 1, float('nan'))]
on, off = run(True, frames), run(False, frames)
check(on['average'] == 20.0 and on['resets'] == 3, f'719 model: restart on: {on}')
check(off['average'] > 30.0 and off['resets'] == 0, f'719 model: restart off keeps the old average: {off}')

# ---- 720: resolve mips, one barrier
tex = read('app/src/renut_engine/gpu/render/textures.cpp')
mips = body(tex, 'void UpdateResolveMipsLocked(HostTexture *texture, const plume::RenderRect &rect) {')
check(re.search(r'REXCVAR_DEFINE_BOOL\(renut_resolve_mips_one_barrier, true, "Renut"', tex), '720: the key, on')
first_copy = mips.find('cmd->copyTextureRegion(')
batched = mips.find('if (one_barrier) {')
check(0 < batched < first_copy and mips.find('COPY_DEST') < batched, '720: the batch after COPY_DEST, before the copies')
check('if (!one_barrier)\n      TransitionTextureLocked(&l.scratch->target, plume::RenderTextureLayout::COPY_SOURCE);' in mips,
      '720: off keeps the transition before each copy')

# ---- 721: STFS read guards
stfs = read('sdk/src/filesystem/devices/stfs_container_file.cpp')
rs = body(stfs, 'X_STATUS StfsContainerFile::ReadSync(')
check(rs.find('*out_bytes_read = 0;') < rs.find('return X_STATUS_END_OF_FILE;'), '721: nothing read on the EOF return')
check(rs.find('if (!length) {') < rs.find('if (length >= kReadAhead)'), '721: an empty read returns first')
check('byte_offset - read_ahead_offset_ <= read_ahead_.size() - length' in rs, '721: the held check without sums')

M = (1 << 64) - 1
rng = random.Random(721)
for _ in range(20000):
    size = rng.choice([0, 1, 4096, 131072])
    off = rng.choice([0, 1, 4096, rng.randrange(0, 1 << 20)])
    bo = off + rng.randrange(-8192, 200000)
    if bo < 0:
        continue
    length = rng.randrange(1, 131072)
    old = bo >= off and bo + length <= off + size
    new = bo >= off and length <= size and bo - off <= size - length
    if old != new:
        check(False, f'721 model: held differs at offset {bo}, length {length}, window {off}+{size}')
        break
# Near the top of the range the old sum wraps; the new form does not.
bo, off, size, length = M - 10, 0, 100, 20
check(not (bo >= off and length <= size and bo - off <= size - length), '721 model: no wrap at the top')

# ---- 722: variant keys from the bytes
dvc_src = read('tools/deko3d_variant_cache.py')
check("signature[name] = f'{st.st_size}:{st.st_mtime_ns}:{hashlib.sha256(raw).hexdigest()}'" in dvc_src,
      '722: the memo signature has the content hash')
check("open(os.path.join(a.glsl, stem + '.glsl'), 'rb').read().decode('utf-8')" in dvc_src,
      '722: --export-variants reads the bytes')
live = read('tools/deko3d_live_variant.py')
check(".glsl'), encoding='utf-8').read()" not in live, '722: deko3d_live_variant reads the bytes too')
import deko3d_variant_cache as dvc  # noqa: E402

with tempfile.TemporaryDirectory() as d:
    p = os.path.join(d, 'ps_crlf.glsl')
    open(p, 'wb').write(b'#version 460\r\nvoid main() {}\r\n')
    as_bytes = open(p, 'rb').read().decode('utf-8')
    as_text = open(p, encoding='utf-8').read()
    k_bytes = dvc.fnv1a64(as_bytes.encode('utf-8'))
    k_disk = dvc.fnv1a64(open(p, 'rb').read())
    check(k_bytes == k_disk, '722: the byte read hashes as the file is')
    if os.linesep == '\r\n' or '\r' not in as_text:
        check(dvc.fnv1a64(as_text.encode('utf-8')) != k_disk, '722: a text-mode read gives another key (the bug)')

if FAILS:
    print('FAIL')
    for f in FAILS:
        print('  ' + f)
    sys.exit(1)
print('OK: ports 717-722 (FNV-NX v1.1)')
