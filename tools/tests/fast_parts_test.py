#!/usr/bin/env python3
"""Port 1603: what FastDrawLocked keeps of its parts (the viewport's state by its number, the targets' part of the render state's number,
the bools, the export buffer) stands only while nothing else wrote it. This looks at the source for who writes each and whether it says so.

    python tools/tests/fast_parts_test.py
"""
import os
import re
import sys

BASE = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..')
t = open(os.path.join(BASE, 'app/src/renut_engine/gpu/render/draw.cpp'), encoding='utf-8').read().replace('\r\n', '\n')
bad = 0


def check(what, ok):
    global bad
    print('%s %s' % ('ok   ' if ok else 'FAIL ', what))
    bad += not ok


def body(head, ends='\n}\n'):
    i = t.index(head)
    return t[i:t.index(ends, i)]


store = body('void StoreFastStateLocked(')
for kept in ('f.viewport_made = 0;', 'f.rs_sig_valid = false;', 'f.bools_read = false;', 'f.rs_valid = false;', 'f.vp_serial = 0;'):
    check('a draw of the full way takes back %s' % kept, kept in store)
i = re.search(r'template <bool kUsual>\s*\[\[gnu::noinline\]\] int FastDrawLocked\(', t).start()
fast = t[i:t.index('\n}\n', i)]
rest = t[:i] + t[i + len(fast):]
again = body('void FdlViewportNumber(')  # (port 1893: behind a draw of the full way; tools/tests/viewport_number_test.py runs it)
check('f.viewport is written in FastDrawLocked, FdlViewportNumber and StoreFastStateLocked alone, each with its number',
      len(re.findall(r'\bf\.viewport = ', t)) == 3 and 'f.viewport = viewport;\n      f.viewport_made = viewport_made;' in fast and
      'f.viewport = now;' in again and 'f.viewport_made = g_viewport_memo.made[g_viewport_memo.last];' in again)
other = body('const ViewportState &ComputeViewportOther(')
check('each state written into the viewport memo gets a new number',
      len(re.findall(r'm\.states\[e\] = [^;]*;\s*m\.made\[e\] = \+\+m\.makes;', other)) == 2 and len(re.findall(r'\.states\[\w+\] = ', t)) == 2)
check('a packet\'s viewport has none', 'from_packet ? 0 : g_viewport_memo.made[g_viewport_memo.last]' in fast)
check('the targets\' part is made again with other targets, before the number is asked',
      re.search(r'if \(targets_changed \|\| !f\.rs_sig_valid \|\| ab == 1103\) \{[^\n]*\n\s*f\.rs_sig_valid = RenderStateSig\(targets, f\.rs_sig\);', fast) is not None
      and fast.index('RenderStateSig(targets') < fast.index('RenderStateIdLocked(f.rs, f.rs_sig)'))
check('and kept only while a target\'s other format or bias raises the surface epoch',
      'static const bool kept = REXCVAR_GET(renut_color_info_epoch);\n  return kept;' in body('bool RenderStateSig('))
rest = rest.replace(again, '')
full = [m.start() for m in re.finditer(r'SetShared\(sc, sc\.screen_space, ', rest)]
check('whoever else writes the block\'s viewport words takes the number back',
      len(full) == 1 and rest[:full[0]].rstrip().split('\n')[-1].strip().startswith('ForgetViewportMadeLocked();')
      and 'ForgetViewportMadeLocked();' in body('void InitDrawSharedLocked()'))
check('other targets always ask for the number', 'bool rs_new = targets_changed;' in fast)
check('a new export buffer takes the bound one back', 'g_bound.memexport = nullptr;  // port 1603' in body('plume::RenderBuffer *MemExportBufferSlowLocked('))
# (Port 1659: the full way notes what it bound, as the fast one does, and asks the same before it binds.)
check('and every bind of one says which it is, with the address the block has', len(re.findall(
    r'BindMemExport\((?:cmd|s\.command_list), memexport\);\n\s*g_bound\.memexport = memexport;\n\s*g_bound\.memexport_address = (?:sc\.)?memexport_address;', t)) ==
      len(re.findall(r'BindMemExport\(', t)) == 2)
check('the full way binds it for another buffer, another address, and with the switches off', re.search(
    r'if \(memexport != g_bound\.memexport \|\| sc\.memexport_address != g_bound\.memexport_address \|\| !DrawSmallKeepsOn\(\) \|\|\s*'
    r'banjo::renut_gpu::g_ab_off_plain == 504\) \{\s*banjo::renut_gpu::record::BindMemExport\(s\.command_list', rest) is not None)
puts = body('void PutBackSharedLocked(')
flags = re.search(r'bool memexport = false, point = false, skin = false, none = false;', t)
check('all of the word\'s flags are put back in one function', flags and all('g_draw_sc_track.%s = false;' % n in puts for n in ('memexport', 'point', 'skin'))
      and 'g_draw_sc_track.none' not in t)
for name, at in (('FdlVerifySameShaders', 'shaders_stand'), ('FdlVerifyEntriesStand', 'vs == f.vs && device_ps == f.ps'), ('FdlVerifyStateSig', 'f.rs_sig'),
                 ('FdlVerifyViewportMade', 'viewport_made == f.viewport_made'), ('FdlVerifyBools', 'f.bools_read')):
    check('banjo_renut_fast_draw_verify asks %s' % name, any(at in fast[max(0, m.start() - 160):m.end() + 160] for m in re.finditer(name + r'\(', fast)))
# Port 1805: kept spec answers stand under the verify when they are the ones made now, and are made again when not (port 1422 had it turned round).
same = body('bool FdlVerifySpec(')
check('the verify keeps the spec answers that are the draw\'s and makes the others again',
      re.search(r'if \(sk_hit && verify\) \[\[unlikely\]\]\n\s*sk_hit = FdlVerifySpec\(', fast) is not None
      and 0 < same.index('return true;') < same.index('++g_spec_verify_differ;') < same.index('return false;'))
kinds = re.search(r'enum VerifyKind : u32 \{ ([^}]*), kVfCount \};', t)
check('the verify counts its looks of every kind, those that differ or not',
      kinds is not None and all(len(re.findall(r'VerifyNote\([^;]*\b%s\b' % k, t)) >= 1 for k in kinds.group(1).split(', '))
      and all(('VerifyNote(%s, nullptr' % k) in t for k in ('kVfHeld', 'kVfAnswers', 'kVfKey')) and 'if (verify && spec_key_kept) [[unlikely]]\n    FdlVerifyKeySpec(spec_differs,' in t)
# "The same two records as the draw before's" stands only if a record that goes takes the fast state back (its address comes again).
h = open(os.path.join(BASE, 'app/src/renut_engine/gpu/d3d/hooks/shader.cpp'), encoding='utf-8').read().replace('\r\n', '\n')
gone = [m.start() for m in re.finditer(r'ReleaseHostShader\((?:\w+|\w+\.get\(\))\);', h)]
said = ['InvalidateFastDrawForRecordLocked(' in h[h.rindex('\n}\n', 0, g):g] for g in gone]
check('each of the %d places a shader record goes says so to the fast draw' % len(gone), len(gone) >= 3 and all(said))
sys.exit(1 if bad else 0)
