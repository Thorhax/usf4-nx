"""Port 1581 (renut_fast_after_composite): the draw after a composite takes the fast path only when nothing was recorded between the two.

    python tools/tests/fast_after_composite_test.py [draw.cpp ui_scale.cpp]    (other copies of the two, for a broken one)

Reads the program's own text: CompositeHooksLocked's answer is worked out for every state of what it asks and compared with whether one of
its passes can record then (their own guards in CompositeHookRunLocked and UiScaleAfterCompositeLocked, looked at here too); the kept state
goes by that answer; and a composite's own draw stays a whole one, so the hook sees it."""
import itertools
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT + '/tools')
from key_defaults import closing, strip, upto  # noqa: E402

RENDER = ROOT + '/app/src/renut_engine/gpu/render/'
DRAW, SCALE = (strip(open(p, encoding='utf-8', errors='replace').read())
               for p in (sys.argv[1:] if len(sys.argv) == 3 else (RENDER + 'draw.cpp', RENDER + 'ui_scale.cpp')))
bad = []


def body(text, start):
    at = text.index(start)
    i = text.index('{', closing(text, text.index('(', at)))
    return text[i + 1:closing(text, i) - 1]


def want(holds, what):
    if not holds:
        bad.append(what)
        print('WRONG ' + what)


def python(e):
    e = re.sub(r'\s+', ' ', e).replace('||', ' or ').replace('&&', ' and ').replace('true', 'True').replace('false', 'False')
    e = re.sub(r'!(?!=)', ' not ', e).replace('Fsr3Chosen()', 'fsr3').replace('UiRedirectedLocked()', 'redirected')
    return e.replace('targets.colors[0]->scale', 'scale').replace('UiScale()', 'ui_scale').replace('DrawSummaryOf(ps).ui_follow', 'follow').strip()


hooks = body(DRAW, 'static bool CompositeHooksNowLocked(')
# Port 1621, second part: the three marks all of it hangs on are asked before the call.
want(re.search(r'return \(marks\.composite \| marks\.composite_earlier \| marks\.ui_follow\) != 0 && CompositeHooksNowLocked\(ps, targets, export_count\);',
               body(DRAW, 'static inline bool CompositeHooksLocked(')), 'the hook is not asked for one of the marks')
want(set(re.findall(r'DrawSummaryOf\(ps\)\.(\w+)', hooks)) == {'composite', 'composite_earlier', 'ui_follow', 'smaa_only'}, 'the hook goes by another mark')
run = body(DRAW, 'bool CompositeHookRunLocked(')
upscale = upto(hooks, re.search(r'const bool upscale =', hooks).end())
inside = re.search(r'\breturn (smaa_after[^;]*);', hooks)[1]
after = hooks[hooks.rindex('return ') + 7:hooks.rindex(';')]

# Which passes there are, and what guards each (a new one must be added here, and to the hook's answer).
calls = sorted(set(re.findall(r'\b(\w+Locked)\(', run)) - {'UiScaleWillRunLocked', 'TaaLeaveLocked', 'Cmaa2LeaveLocked'})  # (the two last let textures go and record nothing)
want(calls == ['Cmaa2RunLocked', 'FxaaRunLocked', 'FxaaToUiLocked', 'SmaaRunLocked', 'TaaRunLocked', 'UiScaleAfterCompositeLocked'], 'CompositeHookRunLocked has other passes: %s' % calls)
want(re.search(r'smaa_after && SmaaRunLocked\(', run), 'SMAA runs without smaa_after')
want(re.search(r'taa_after && TaaRunLocked\(', run), 'TAA runs without taa_after')  # port 1866
want(re.search(r'smaa_after && cmaa2_chosen && !other\.other \? Cmaa2RunLocked\(', run), 'CMAA2 runs without smaa_after')  # port 2060
want(re.search(r'return taa \|\| cmaa2 == Cmaa2Result::kRan \|\| smaa \|\| fxaa \|\| scaled;', run), 'a pass that ran does not say so')
want(re.search(r'fxaa_after && !upscale [^;]*FxaaToUiLocked\(', run) and re.search(r'fxaa_after && FxaaRunLocked\(', run), 'FXAA runs without fxaa_after')
want(re.search(r'!smaa_only && UiScaleAfterCompositeLocked\(', run), 'the upscale runs for a composite of SMAA alone')
scale = body(SCALE, 'bool UiScaleAfterCompositeLocked(')
first = scale[:scale.index('int filter_key')]
want(re.search(r'if \(g_pass\.failed \|\|[^{]*surface->scale == UiScale\(\) \|\| UiRedirectedLocked\(\)[^{]*\{[^}]*\}?[^}]*return false;', first),
     'the upscale no longer leaves at once at the display\'s size')
want('Fsr3Chosen()' in first and not re.search(r'command_list->|cmd->|barriers\(', first), 'something is recorded before the upscale leaves')
# tabletennis-nx (tt_strips_keep_state): the draw after a strip may be a fast one when the strip recorded nothing (its resolve was not drawn
# out), and the passes that wait are run before it all the same, on every way it can take.
# (Port 2081's branch hands over too: it always says that it recorded something. It is off with renut_smaa_after_last_strip: AaTurnLocked.)
hooks, last_copy = re.subn(r'if \(turn == AaTurn::kLast && !scene\) \{[^}]*return true;\s*\}', '', hooks)
want(last_copy == 1, "port 2081's branch does not say that it recorded something")
want(re.search(r'const bool drawn_out = targets\.colors\[0\]->handed && [^;]*;\s*if \(drawn_out\)\s*DepthHandOverBeforeBindLocked\(', hooks) and
     len(re.findall(r'DepthHandOverBeforeBindLocked\(', hooks)) == 1 and
     re.search(r'g_smaa_strips = \{[^;]*;\s*return drawn_out \|\| !StripsKeepStateOn\(\);', hooks), 'a strip that recorded something says it did not')
one = body(DRAW, 'inline bool DrawOneLocked(')
want(re.search(r'if \(\(ew & kEwStrips\) && g_smaa_strips\.target\) \[\[unlikely\]\]\s*SmaaAfterStripsLocked\(device_state\);', one[one.index('const GuestDevice device'):one.index('FastDrawLocked<true>(')]),
     'a fast draw goes before the passes that wait for the last strip')

n = 0
for smaa_after, fxaa_after, taa_after, smaa_only, fsr3, redirected, same in itertools.product((False, True), repeat=7):
    now = {'smaa_after': smaa_after, 'fxaa_after': fxaa_after, 'taa_after': taa_after, 'smaa_only': smaa_only, 'fsr3': fsr3, 'redirected': redirected, 'scale': 1,
           'ui_scale': 1 if same else 2}
    now['upscale'] = eval(python(upscale), {}, now)
    said = bool(eval(python(inside), {}, now))
    records = smaa_after or fxaa_after or taa_after or fsr3 or (not smaa_only and not same)
    want(said or not records, 'passes may be recorded and the hook says none: %s' % now)
    want(said == (records or not smaa_only and redirected), 'the hook says passes where none can be: %s' % now)
    n += 1
want([bool(eval(python(after), {}, {'follow': f, 'redirected': r})) for f in (0, 1) for r in (0, 1)] == [False, False, False, True],
     'a final copy drawn into another target than the one it was given')

want(re.search(r'const bool hooks_drew = ps && CompositeHooksLocked\(\*ps, targets, export_count\);', DRAW), 'the hook\'s answer is not taken')
usable = upto(DRAW, re.search(r'const bool fast_usable =', DRAW).end())
want(re.search(r'&& \(!hooks_drew \|\| behind_hook\) &&', usable) and '!FastAfterCompositeOn()' in usable, 'the kept state does not go by the hook\'s answer')
state = body(DRAW, 'void StoreFastStateLocked(')
# Port 1605: such a draw may be a fast one: then the fast draw calls the hook. Both kept states know the shader for one.
case = body(DRAW, 'uint8_t ShaderFastCase(')
want(re.search(r'g\.composite \|\| g\.composite_earlier \|\| g\.ui_follow \? kCaseHooked', case), 'a shader the hook looks for is not one of its cases')
want(re.search(r'f\.shaders_fast = ShadersMissWhy\(\*vs, device_ps,[^;]*\bcases\) == kFastWhyCount;\s*f\.hooked = \(cases & kCaseHooked\) != 0;', state),
     'a composite after itself may be a fast draw: no hook')
fast = body(DRAW, 'int FastDrawLocked(')
# Port 1603: the draw before's own two shaders are not asked again; only behind a draw of which they were found to be no composite's.
want(re.search(r'const bool shaders_stand = [^;]*vs == f\.vs && device_ps == f\.ps && f\.shaders_fast;', fast) and
     re.search(r'const bool same_shaders = [^;]*\bshaders_stand\b', fast), 'a composite again after itself is asked nothing')
why = body(DRAW, 'u32 ShadersMissWhy(')
want(re.search(r'cases = DrawSummaryOf\(vs\)\.fast_case \| \(device_ps \? DrawSummaryOf\(\*device_ps\)\.fast_case : 0u\);', why) and
     re.search(r'if \(shaders_changed && !pk && !same_shaders\) \{(?:(?!\n  \}).)*ShadersMissWhy\([^;]*\bcases\);\s*hooked = \(cases & kCaseHooked\) != 0;'
               r'(?:(?!\n  \}).)*return FastMiss\(why\);', fast, re.S), 'a composite may be a fast draw: no hook')
want(re.search(r'bool hooked = f\.hooked && !\(shaders_changed && pk\);', fast) and re.search(r'if \(!current && !hooked\)\s*HostPacketKeep\(', fast),
     'a host packet brings a composite, and the fast draw does not know it')
want(len(re.findall(r'\bhooked = ', fast)) == 3 and 'f.hooked = hooked;' in fast, 'the kept state does not say that its shader is a composite')
want(len(re.findall(r'\breturn 1;', fast)) == 1 and re.search(r'if \(hooked && ps\)[^;]*HookedDrawnLocked\(\*ps, f\.targets\);\s*return 1;\s*$', fast),
     'a composite drawn the fast way without its hook')
# (port 1608: the rest of the question whether a draw may be a steady one is SteadyMakeLocked's)
# (port 1892: but for a state's object made of it, whose draws run the hook behind themselves; and no steady draw is armed by one)
make = DRAW[DRAW.index('bool SteadyMakeLocked(FastState &f, uint64_t ew, bool object) {'):]
want(re.search(r'\(f\.hooked && !object\) \|\|[^{]*\{\s*(?:if \(Fw\(fw, kFwVerify\)\) \[\[unlikely\]\]\s*SteadyRefusedWarn\([^;]*\);\s*)?f\.steady_seq = 0;\s*NotSteady\(kStState\);\s*return false;', make[:make.index('\n}')]),
     'the draw after a composite may be a steady one, with no hook of its own')
want(len(re.findall(r'SteadyMakeLocked\((?:f|g_fast_single), ew\)\)', DRAW)) == 2, 'a steady draw is armed as an object is')
steady = body(DRAW, 'int SteadyDrawLocked(')
want(re.search(r'if \(restate && restate->hooked\)[^{]*\{[^}]*f\.steady_headers = kSteadyNotMade;[^}]*if \(f\.steady_ps\)\s*HookedDrawnLocked\(\*f\.steady_ps, f\.targets\);\s*\}\s*\}\s*return 1;\s*$',
               steady), 'a composite drawn from its state\'s object without its hook, or not as the last thing')
objects = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', 'app', 'src', 'renut_engine', 'gpu', 'render', 'state_objects.inl'), encoding='utf-8').read()
want(re.search(r'if \(o->hooked && !HookedFastLocked\(\*o->ps\)\)', objects), 'a final copy the redirect may move is drawn from its state\'s object')
hooked_fast, drawn = (DRAW[DRAW.rindex(h):] for h in ('static bool HookedFastLocked(', 'static void HookedDrawnLocked('))
want(re.search(r'!\(DrawSummaryOf\(ps\)\.ui_follow && UiRedirectedLocked\(\)\);', hooked_fast), 'a final copy the redirect may move is a fast draw')
want(re.search(r'const bool passes = CompositeHooksLocked\(ps, targets, 0\);\s*if \(passes && FastBehindHookOn\(\)\)\s*HookPassedLocked\(g_fast_single, DrawSummaryOf\(ps\)\.composite\);\s*'
               r'else if \(passes \|\| !FastAfterCompositeOn\(\)\)\s*g_fast_single\.valid = false;', drawn),
     'the draw behind a composite\'s passes starts from the fast one\'s kept state')
# Port 1894 (renut_fast_after_hook): behind the upscale, SMAA and FXAA the kept state stays, and of it is asked again what they may have moved.
on = body(DRAW, 'static bool FastBehindHookOn()')
want(all(w in on for w in ('g_ab_off_plain != 1298', '&& FastAfterCompositeOn()', '&& !Fsr3Chosen()', '&& !banjo::renut_gpu::TaaChosen()', '&&\n         !g_smaa_strips.target')),
     'the kept state stays behind a pass it does not know (TAA, FSR 3.1, one that waits for the strips)')
passed = body(DRAW, 'static void HookPassedLocked(')
want(re.search(r'if \(composite\) \{\s*CompositeHookUnbind\(\);\s*\+\+g_layout_epoch;\s*\}\s*SteadyPassedLocked\(\);', passed) and
     'f.surface_epoch = f.layout_epoch = f.bind_layout_epoch = 0;' in passed and 'f.textures_valid = f.tex_bytes_valid = false;' in passed,
     'something a hook moves is not asked for again')
strips = DRAW[DRAW.index('static void StripsPassedLocked() {'):]
strips = strips[:strips.index('\n}')]
want(re.search(r'if \(FastBehindHookOn\(\)\)\s*return HookPassedLocked\(f, true\);\s*CompositeHookUnbind\(\);\s*SteadyOffLocked\(\);\s*f\.valid = false;', strips),
     'the draw behind the strips\' passes keeps more than the one behind a hook')
want(re.search(r'std::exchange\(g_smaa_strips\.target, nullptr\)', body(DRAW, 'void SmaaAfterStripsLocked(')), 'the strips wait still when their passes ran')
# Another strip by its state's object: only one SmaaAfterStripsLocked would do nothing for (its two early answers), and with the strips' key.
another, after = body(DRAW, 'static bool AnotherStripLocked(const u8 *device_state) {'), body(DRAW, 'void SmaaAfterStripsLocked(')
want('!StripsKeepStateOn() || g_smaa_strips.frame != TextureFrameLocked() || !device.valid()' in another and
     'return ps && DrawSummaryOf(*ps).composite;' in another and
     after.index('if (g_smaa_strips.frame != TextureFrameLocked())') < after.index('if (ps && DrawSummaryOf(*ps).composite)') <
     after.index('std::exchange(g_smaa_strips.target, nullptr)'), 'another strip is told otherwise than SmaaAfterStripsLocked tells it')
INL = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', 'app', 'src', 'renut_engine', 'gpu', 'render', 'state_objects.inl'),
           encoding='utf-8').read().replace('\r\n', '\n')
want('((ew & kEwStrips) && g_smaa_strips.target && !AnotherStripLocked(device_state))' in INL, 'a state is taken up before the strips\' passes')
unbind = body(DRAW, 'void CompositeHookUnbind()')
want(all(w in unbind for w in ('framebuffer = nullptr', 'pipeline = nullptr', 'layout = false', 'viewport_set = false', '++g_bound.viewport_serial')), 'a bind the passes leave')
# (stored behind the hook, with the targets of before it and the epoch of now: so this comes last)
want(re.search(r'const bool behind_hook = hooks_drew && FastBehindHookOn\(\);', DRAW) and
     re.search(r'fast_usable\);\s*if \(behind_hook\) \[\[unlikely\]\]\s*HookPassedLocked\(g_fast_single, DrawSummaryOf\(\*ps\)\.composite\);', DRAW), 'the whole way\'s kept state behind a hook')
# (the fast draw asks by just these; the epochs begin at 1)
want(re.search(r'const bool targets_changed = target_field \|\| f\.surface_epoch != SurfaceEpochLocked\(\) \|\|', fast) and
     re.search(r'if \(targets_changed \|\| !g_bound\.framebuffer \|\| g_bound\.framebuffer != f\.bound_framebuffer \|\|\s*f\.bind_layout_epoch != g_layout_epoch', fast) and
     re.search(r'if \(!g_bound\.layout\)\s*BindDrawLayoutLocked\(cmd, s, true\);\s*if \(g_bound\.pipeline != pipeline\)', fast) and
     re.search(r'const bool textures_inputs =(?:(?!;).)*!f\.textures_valid', fast, re.S), 'the fast draw does not ask for what a hook moved')
epochs = open(RENDER + 'draw_epochs.h', encoding='utf-8').read()
want(all(re.search(r'uint64_t %s = 1;' % e, epochs) for e in ('surface', 'layout')), 'an epoch begins at the value that says "ask"')
# What the passes send to the list is what a drawn resolve sends, which the fast draws have always followed: a new command here must be taken back too.
known = {'setFramebuffer', 'setViewports', 'setScissors', 'setGraphicsPipelineLayout', 'setPipeline', 'setGraphicsDescriptorSet', 'setGraphicsPushConstants'}
for name in ('ui_scale.cpp', 'smaa.cpp', 'fxaa.cpp'):
    text = strip(open(RENDER + name, encoding='utf-8', errors='replace').read())
    sets = set(re.findall(r'\bb?cmd->(set\w+)\(', text))
    want(sets and sets <= known, '%s binds something else: %s' % (name, sorted(sets - known)))
    want(set(re.findall(r'setGraphicsPipelineLayout\(([^;]*)\);', text)) == {'s.utility_layout.get()'} and
         {s[-3:] for s in re.findall(r'setGraphicsDescriptorSet\(([^;]*)\);', text)} <= {', 0', ', 1'}, '%s: another layout than the resolves\'' % name)
    want(set(re.findall(r'\brecord::(\w+)\(b?cmd\b', text)) <= {'BlitScaled', 'BindFragmentTextures'}, '%s: a command of deko3d\'s that no resolve sends' % name)
    want(not re.search(r'\bb?cmd->set(VertexBuffers|IndexBuffer|Stencil\w*|Blend\w*|DepthBias\w*)\(', text), '%s: a bind that no draw takes back' % name)
want(re.search(r'\} else if \(!shaders_changed && !f\.shaders_fast\) \{\s*return FastMiss\(kFastSpecial\);', fast), 'the same shaders again may be a fast draw')
print('%d states of the hook' % n)
print('ALL OK' if not bad else '%d WRONG' % len(bad))
sys.exit(bool(bad))
