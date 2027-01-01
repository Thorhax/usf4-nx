#!/usr/bin/env python3
"""Port 1626: a resolve's usual instance (render/draw.cpp ResolveTargetsLockedImpl<true>) leaves out only what its chooser has asked.

The function is one text made twice; in the usual one each test behind '!kUsual' is false. So each of those tests has to be a key that
kPwResolveWhole asks (PassWordMake), or follow from what ResolveTargetsLocked has looked at (level 0, slice 0, no bias). And with every
key at its default the word has to say 'usual' (else the instance never runs), for a resolve as for a clear (port 1621).

    python tools/tests/usual_resolve_test.py [--mutants]
"""
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, 'tools'))
from key_defaults import DRAWING, Sources, UNKNOWN, parts, strip  # noqa: E402

DRAW = 'app/src/renut_engine/gpu/render/draw.cpp'
# What stands behind '!kUsual' -> the term of kPwResolveWhole that is true whenever it can be.
ASKED = {
    '::renut::gpu::host_batch::CensusOn()': '::renut::gpu::host_batch::CensusOn()',
    'banjo::renut_gpu::DiagGpuShadersOn() && SasrtProfileVsOn()': '(DiagGpuShadersOn() && SasrtProfileVsOn())',
    'banjo::renut_gpu::ResolveTraceOn()': 'trace',
    'S4CaptureActive()': 'trace',  # (trace: the resolve trace's key or S4CaptureOn)
    'SasrtOrderEvery() > 0': 'SasrtOrderEvery() > 0',
    'DepthWordsCensusResolve(': 'DepthWordsCensusOn()',
    'CascadeDiagOn()': 'CascadeDiagOn()',
    'g_pgr3_pending.read_ok = false;': 'pgr3_post',
    'surface == g_pgr3_pending_surface': 'pgr3_post',
    'Mua2ScaledFixed16(surface)': 'Fixed16SnormOn()',
    'AsuraFixed16BiasOn()': 'AsuraFixed16BiasOn()',
    'S4ep2ResolveClamp7e3On()': 'S4ep2ResolveClamp7e3On()',
    'StackedAliasOn()': 'StackedAliasOn()',
    'banjo::renut_gpu::ResolveExpBiasOn()': None,  # (the bias itself: flags >> 26)
}
# The other places that name kUsual, whole, with the terms they rest on.
ELSE = [
    ('if constexpr (kUsual)\n    dest_level = dest_slice = 0;', []),
    ('(kUsual ? g_by_base_seen && FetchByBaseCensusOn() : FetchByBaseKeeping())', ['FetchByBaseOn()']),
    ('kUsual || S4CaptureActive() ? nullptr : FusedEncodeSourceLocked(', ['GearsFusedFp10On()']),
    ('if (kUsual && NothingToCarryLocked(surface, PassWord())) {\n      } else if (!fused_from)\n        SyncColorViewLocked(surface);',
     ['AsuraViewSync32bppOn()', 'EdramInheritViewSyncOn()']),
    ('const float exp_scale = kUsual ? 1.0f : std::ldexp(1.0f, exp_bias);', []),
    ('HbResolveScope<!kUsual> hb_rs;', ['::renut::gpu::host_batch::CensusOn()']),
    ('(const ResolveCall &c, HbResolveScope<!kUsual> &hb_rs)', []),
    ('ResolveDepthPartLocked<kUsual>(', []),
    ('if (kUsual && LeaveUsualLocked(surface, dest, source_rect, dest_format, dest_x, dest_y)) [[likely]] {', ['StackedAliasOn()', 'pgr3_post']),  # (leave_usual_test.py)
    ('} else if (!ResolveColourPartLocked<kUsual>(', []),
]
CHOOSER = 'if ((dest_level | dest_slice | flags >> 26) == 0 && !Pw(PassWord(), kPwResolveWhole)) [[likely]] {'
ALIASES = [  # what the two short looks rest on elsewhere in the text
    'inline bool FetchByBaseKeeping() { return FetchByBaseOn() || (g_by_base_seen && FetchByBaseCensusOn()); }',
    'static const bool trace = REXCVAR_GET(banjo_renut_diag_resolve_trace) || S4CaptureOn();',
    'static const bool pgr3_post = REXCVAR_GET(pgr3_post_handover);',
]


def wrong(source, src=None):
    text = strip(source)
    bad = []
    body = ''
    for name in ('static void ResolveDepthPartLocked(', 'static bool ResolveColourPartLocked(', 'static void ResolveTargetsLockedImpl('):  # (three since port 1629)
        a = text.index(name, text.index('template <bool kUsual>\n[[gnu::noinline]] ' + name))
        body += text[a:text.index('\n}\n', a)]
    word = re.search(r'bit\(kPwResolveWhole, (.*?)\);\n', text, re.S)
    if not word:
        return ['kPwResolveWhole is not made']
    terms = [re.sub(r'\s+', ' ', t.strip()) for t in parts(word[1], '||')]
    flat = re.sub(r' +', ' ', text)
    for line in ALIASES + [CHOOSER]:
        if re.sub(r' +', ' ', line) not in flat:
            bad.append('no longer so: ' + line)
    uses = body.count('kUsual')
    squeezed = re.sub(r'[ \n]+', ' ', body)
    for place, needs in ELSE:
        if re.sub(r'[ \n]+', ' ', place) not in squeezed:
            bad.append('no longer so: ' + place[:60])
        uses -= 1
        bad += ['not asked by the word: ' + n for n in needs if n not in terms]
    for m in re.finditer(r'!kUsual(?: && |\)\s*)', body):
        uses -= 1
        rest = body[m.end():]
        name = next((k for k in ASKED if rest.startswith(k)), None)
        if name is None:
            bad.append('what stands here is asked by nobody: ' + rest[:60].split('\n')[0])
        elif ASKED[name] is not None and ASKED[name] not in terms:
            bad.append('not asked by the word: ' + name)
    if uses:
        bad.append('%d places that name kUsual are not known here' % uses)
    if src is not None:  # with the defaults
        for bit in ('kPwResolveWhole', 'kPwClearWhole'):
            e = re.search(r'bit\(%s, (.*?)\);\n' % bit, text, re.S)[1]
            for t in parts(e, '||'):
                v = src.value(t.strip(), src.body(DRAW, 'uint64_t PassWordMake() {'))
                if v is UNKNOWN or v:
                    bad.append('%s with the defaults: %s is %s' % (bit, re.sub(r'\s+', ' ', t.strip()), v))
        for t in parts(re.search(r'bit\(kPwLeaveUsual, (.*?)\);\n', text, re.S)[1], '&&'):  # port 1629: on by default
            if 'resolve_copy_ps' not in t and src.value(t.strip(), src.body(DRAW, 'uint64_t PassWordMake() {')) is not True:
                bad.append('kPwLeaveUsual with the defaults: ' + t.strip())
    return bad


MUTANTS = [
    ('CascadeDiagOn() || GearsFusedFp10On()', 'GearsFusedFp10On()'), ('GearsFusedFp10On() || AsuraViewSync32bppOn()', 'AsuraViewSync32bppOn()'),
    ('bit(kPwResolveWhole, trace || ', 'bit(kPwResolveWhole, '), ('pgr3_post || ::renut', '::renut'),
    ('EdramInheritViewSyncOn() ||\n                           Fixed16SnormOn()', 'Fixed16SnormOn()'),
    ('(dest_level | dest_slice | flags >> 26) == 0', '(dest_level | dest_slice) == 0'),
    ('banjo::renut_gpu::ResolveSkipOn() && dest->resolve_signature == sig) {\n      banjo', '!kUsual && banjo::renut_gpu::ResolveSkipOn() && dest->resolve_signature == sig) {\n      banjo'),
    ('inline bool FetchByBaseKeeping() { return ', 'inline bool FetchByBaseKeeping() { return SomethingNew() || '),
]


def main():
    source = open(os.path.join(ROOT, DRAW), encoding='utf-8').read().replace('\r\n', '\n')
    src = Sources()
    src.known.update(DRAWING)
    if src.keys['sasrt_gpu_handover_with_smaa'] == 'BANJO_SWITCH_DEFAULT(true':  # (the Switch's)
        src.keys['sasrt_gpu_handover_with_smaa'] = 'true'
    src.calls['EdramCarryOn'] = src.keys['banjo_renut_edram_carry'] == 'true'  # (its key in a lambda)
    bad = wrong(source, src)
    for b in bad:
        print('WRONG ' + b)
    if '--mutants' in sys.argv:
        for i, (a, b) in enumerate(MUTANTS):
            if source.count(a) != 1:
                sys.exit('mutant %d: %d places' % (i, source.count(a)))
            seen = wrong(source.replace(a, b))
            print('mutant %d: %s' % (i, 'seen' if seen else 'NOT SEEN'))
            bad += [] if seen else ['a break not seen']
    print('usual_resolve_test: ' + ('ok' if not bad else '%d wrong' % len(bad)))
    sys.exit(bool(bad))


if __name__ == '__main__':
    main()
