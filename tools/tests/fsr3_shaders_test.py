#!/usr/bin/env python3
"""Ports 1340-1343 (FSR 3.1, 2026-12-27): what the passes' text, their C++ and the menu must agree on.

    python tools/tests/fsr3_shaders_test.py

 - fsr3_common.glsli's block and render/fsr3.cpp's Fsr3Constants: the same fields in the same order, 208 bytes, at the push
   buffer's binding (5) in every pass's banjo-dk line;
 - every pass's textures: as many as its line says, as many as its draw binds, bindings 0 on;
 - every pass's outputs: as many as its pipeline has targets;
 - tools/deko3d_host_shader.py's include line;
 - port 1344's pass: its constants behind the draw's own, one rule for the depth, its hooks behind fsr3::g_live;
 - the original passes: the bindings render/fsr3_original.cpp's table gives them are those of their text;
 - the menu's choice, the filter's range, the names in every language.
"""
import importlib.util
import os
import random
import re
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
HOST = os.path.join(ROOT, 'app', 'src', 'renut_engine', 'gpu', 'shaders', 'host')


def read(*p):
    with open(os.path.join(ROOT, *p), encoding='utf-8') as f:
        return f.read()


def tool():
    sys.path.insert(0, os.path.join(ROOT, 'tools'))
    spec = importlib.util.spec_from_file_location('deko3d_host_shader', os.path.join(ROOT, 'tools', 'deko3d_host_shader.py'))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def shader(stem):
    with open(os.path.join(HOST, stem + '.deko3d.glsl'), encoding='utf-8') as f:
        return tool().with_includes(f.read(), HOST)


CPP = read('app', 'src', 'renut_engine', 'gpu', 'render', 'fsr3.cpp')
ORIGINAL = read('app', 'src', 'renut_engine', 'gpu', 'render', 'fsr3_original.cpp')
PASSES = {'kPrepare': 'fsr3_prepare_ps', 'kChange': 'fsr3_change_ps', 'kMip': 'fsr3_mip_ps', 'kChange2': 'fsr3_change2_ps',
          'kState': 'fsr3_state_ps', 'kInstability': 'fsr3_instability_ps', 'kAccumulate': 'fsr3_accumulate_ps',
          'kSharpen': 'fsr3_sharpen_ps',
          # ports 1989-1991: in 16-bit numbers (what they work out: fsr3_half_test.py)
          'kPrepareTone': 'fsr3_prepare_tone_ps', 'kChangeHalf': 'fsr3_change_half_ps', 'kStateHalf': 'fsr3_state_half_ps',
          'kSharpenHalf': 'fsr3_sharpen_half_ps'}
HALVES = {'kPrepareTone': 'kPrepare', 'kChangeHalf': 'kChange', 'kStateHalf': 'kState', 'kSharpenHalf': 'kSharpen'}


def draw_of(name):
    """the textures of a pass's draw (a draw may name two passes: 'half ? kStateHalf : kState')"""
    found = [t for p, t in re.findall(r'DrawPassLocked\(s, ([^,]*), .*?\{([^{}]*)\}\);', CPP, re.S) if re.search(r'\b%s\b' % name, p)]
    assert found, name
    return found[0].split(',')


class Ours(unittest.TestCase):
    def test_constants(self):
        with open(os.path.join(HOST, 'fsr3_common.glsli'), encoding='utf-8') as f:
            text = f.read()
        fields = re.findall(r'^\s+vec4 (\w+);', text, re.M)
        self.assertEqual(fields, ['lr', 'hr', 'jit', 'dep', 'k0', 'k1', 'k2', 'cam0', 'cam1', 'cam2', 'acc0', 'acc1', 'acc2'])
        self.assertIn('layout(std140, binding = 5) uniform', text)
        m = re.search(r'struct Fsr3Constants \{\s*float (.*?);', CPP, re.S)
        self.assertEqual([x.strip() for x in m[1].split(',')],
                         ['lr[4]', 'hr[4]', 'jit[4]', 'dep[4]', 'k0[4]', 'k1[4]', 'k2[4]', 'cam[12]', 'acc0[4]', 'acc1[4]', 'acc2[4]'])
        self.assertIn('sizeof(Fsr3Constants) == 208', CPP)
        self.assertIn('float lr[4], hr[4], jit[4], dep[4], k0[4], k1[4], k2[4], cam[12];', ORIGINAL)

    def test_textures_and_targets(self):
        targets = re.search(r'formats\[kPasses\] = \{(.*?)\};', CPP, re.S)[1]
        passes = [[y.strip() for y in x.split(',')] for x in re.findall(r'\{([^{}]*)\}', targets)]
        counts = [len(x) for x in passes]
        self.assertEqual(len(counts), len(PASSES))
        self.assertEqual(re.findall(r'\bk[A-Z]\w*', re.sub(r'//.*', '', re.search(r'enum Pass : uint32_t \{(.*?)\};', CPP, re.S)[1])), list(PASSES) + ['kPasses'])
        # the pipelines' formats are the textures' (one name for both), in the framebuffers' order
        made = dict(re.findall(r'MakeLocked\(s, c\.(\w+)(?:\[\w\])?, [\w()]+, [\w()]+, (k\w+),', CPP))
        buffers = re.findall(r'c\.(\w+)_fb(?:\[\w\])? = Framebuffer\(s, \{([^{}]*)\}\)', CPP)
        order = {'prepare': 0, 'change': 1, 'mip': 2, 'change2': 3, 'state': 4, 'instability': 5, 'accumulate': 6, 'prepare_tone': 8}
        self.assertEqual({x for x, _ in buffers}, set(order))
        for name, images in buffers:
            self.assertEqual([made[x] for x in re.findall(r'&c\.(\w+)', images)], passes[order[name]], name)
        # a pass in halves has the targets of its other form (the first pass the tone as well), and draws into the same framebuffer
        for a, b in HALVES.items():
            a, b = [passes[list(PASSES).index(x)] for x in (a, b)]
            self.assertIn(a, (b, b + ['kLuma']))
        self.assertIn('&c.luma[i], &c.tone[i]})', CPP)
        # the range of the nine colours: the least first, where it is written and where it is read
        self.assertIn('&c.lock, &c.range[0], &c.range[1]})', CPP)
        self.assertRegex(CPP, r'c\.range\[0\]\.slot \| kPoint, c\.range\[1\]\.slot \| kPoint\}\);')
        self.assertRegex(shader('fsr3_state_ps'), r'location = 3\) out vec4 o_lo;[^\n]*\n[^\n]*location = 4\) out vec4 o_hi;')
        self.assertRegex(shader('fsr3_accumulate_ps'), r'binding = 8\) uniform sampler2D t_lo;[^\n]*\n[^\n]*binding = 9\) uniform sampler2D t_hi;')
        # what a pass writes as two channels has a format of two, and the lumas of the last frames one of four
        two = {'o_gap': 'kGap', 'o_change': 'kChanged'}
        for stem in PASSES.values():
            for name in re.findall(r'out vec2 (\w+);', shader(stem)):
                self.assertIn(two[name] + ' = RenderFormat::R16G16_FLOAT', CPP)
        self.assertIn('kKept = RenderFormat::R8G8B8A8_UNORM', CPP)
        for n, (name, stem) in enumerate(PASSES.items()):
            text = shader(stem)
            line = re.search(r'^// banjo-dk ubo=0x20 ssbo=(0x\d+) tex=(\d+)$', text, re.M)
            self.assertTrue(line, stem)
            # the one buffer, at the place its line and the driver say
            self.assertEqual(line[1], '0x1000' if 'buffer Fsr3Moved' in text else '0x0', stem)
            self.assertEqual('binding = 12, std430' in text, 'buffer Fsr3Moved' in text, stem)
            bindings = [int(x) for x in re.findall(r'layout\(binding = (\d+)\) uniform sampler2D', text)]
            self.assertEqual(bindings, list(range(int(line[2]))), stem)
            self.assertEqual(len(draw_of(name)), len(bindings), stem)
            # (plume binds none of them where they are more than it has room for)
            room = re.search(r'ExtraFragTextures = (\d+);', read('app', 'thirdparty', 'plume', 'plume_deko3d.h'))[1]
            self.assertLessEqual(len(bindings), int(room), stem)
            self.assertEqual(len(re.findall(r'^layout\(location = \d\) out (?:vec|float)', text, re.M)), counts[n], stem)

    def test_moved(self):
        # the keys of the moved depths: written and read with one split of their bits, one threshold, one rule for a move that is none
        a, b = shader('fsr3_moved_cs'), shader('fsr3_state_ps')  # (the state pass in halves says the same: fsr3_half_test.py)
        self.assertIn('kMovedSlot = 12;', CPP)
        self.assertIn('(size.z << 15) | (packHalf2x16(vec2(s.z, 0.0)) & 0x7FFFu)', a)
        # (the frames count down: a key of this one is below every other's, the cleared ones' too; HADD2's |x| drops the bit above)
        self.assertIn('below = (uint(k0.w) + 1u) << 15;', b)
        self.assertIn('key < below ? z - HALF(key)', b)
        self.assertIn('#define HALF(key) uintBitsToFloat(dk_h2op(0x4100u, key, 0u, 0u))', b)
        self.assertLess((0x1FFFE + 1) << 15, 0xFFFFFFFF)
        for t in (a, b):
            self.assertIn('> 0.00061 ', t)
            self.assertRegex(t, r'> (mix\(0\.25, 0\.75, clamp\(s\.z \* 0\.01, 0\.0, 1\.0\)\)|0\.25 \+ 0\.5 \* sat\(z \* 0\.01\))')
        # the four of a pixel, all inside the buffer: the place is held to the picture before its floor, and a second column or row
        # that is not there has no weight
        self.assertIn('vec2(0.0), lr.xy - 1.0005), fl = floor(at), f = at - fl;', b)
        self.assertLess(0.0005, 0.00061)
        self.assertIn('ONE(i, w.x) ONE(i + 1u, w.y) ONE(row, w.z) ONE(row + 1u, w.w)', b)
        # one place in the buffer for a pixel; the size and the number where the pass reads them, the clear's value and count too
        self.assertIn('moved[uint(q.y) * size.x + uint(q.x)]', a)
        self.assertIn('i = uint(fl.y * lr.x + fl.x), row = i + uint(lr.x)', b)
        self.assertIn('moved_size[8] = {lw, lh, c.moved_frame.number, 0}, cleared[8] = {~0u, 0, 0, 0, c.moved_pixels}', CPP)
        clear = shader('fsr3_original_clear_buffer_cs')
        self.assertIn('uvec4 value;\n    uvec4 size;', clear)
        self.assertIn('if (i < g_Clear.size.x)', clear)
        # no pixel shader of ours writes memory: the depths are carried by the compute pass
        for stem in PASSES.values():
            self.assertNotRegex(shader(stem), r'atomic\w+\(|moved\[[^;]*\] =', stem)

    def test_no_early_return(self):
        # uam lost a shader's end where main() had a return after a loop, and the GPU hung (port 1759): ours have none at all
        for stem in list(PASSES.values()) + ['fsr3_moved_cs']:
            text = shader(stem)
            self.assertNotIn('return', re.sub(r'//.*', '', text[text.index('void main()'):]), stem)

    def test_sharpening(self):
        # its two shares: the rules' and the shader's, and the bound before the filter's pole
        h, t = read('app', 'src', 'renut_engine', 'gpu', 'render', 'fsr3_rules.h'), shader('fsr3_sharpen_ps')
        moving, still = [float(x) for x in re.search(r'kMovingShare = ([\d.]+)f, kStillShare = ([\d.]+)f', h).groups()]
        more, most = [float(x) for x in re.search(r'lobe \*= min\(k1\.y \* \(1\.0 \+ ([\d.]+) \* e\.a\), ([\d.]+)\);', t).groups()]
        self.assertAlmostEqual(moving * (1 + more), still, 3)
        self.assertGreater(1 - 4 * 0.1875 * most, 0.17)
        self.assertIn('SharpenWeight(stops, fsr3::kMovingShare)', CPP)
        # nothing but the flag in the history's alpha, and nobody else reads it
        self.assertIn(', sat(1.25 - vel * 0.8333));', shader('fsr3_accumulate_ps'))
        self.assertNotRegex(shader('fsr3_accumulate_ps'), r't_history, [^;]*\)\.a')

    def test_walk(self):
        # the shader's own lines, run here: its sorting puts every five in order, and its walk meets the pairs AMD's does (there an
        # index into two sorted lists: "if a[i] < b[j] step i", then, with the new i, "if a[i] >= b[j] step j")
        t = shader('fsr3_change_ps')
        order = [[{'y': 0, 'v.x': 1, 'v.y': 2, 'v.z': 3, 'v.w': 4}[c] for c in m]
                 for m in re.findall(r'ORDER\(([\w.]+), ([\w.]+)\)', t) if m[0] != 'a']
        self.assertEqual(len(order), 9)
        for bits in range(32):  # (a network that sorts every row of 0 and 1 sorts all)
            v = [bits >> i & 1 for i in range(5)]
            for i, j in order:
                v[i], v[j] = min(v[i], v[j]), max(v[i], v[j])
            self.assertEqual(v, sorted(v))
        steps = re.findall(r'^    s = (a0 <|a0 >=) b0; (.*)$', t, re.M)
        self.assertEqual([s[0] for s in steps], ['a0 <', 'a0 >='] * 4)
        rnd = random.Random(1341)
        for _ in range(3000):
            a, b = [sorted(rnd.choice([rnd.random(), rnd.randrange(4) / 4]) for _ in range(5)) for _ in range(2)]
            i = j = 0
            want = [(a[0], b[0])]
            for _ in range(4):
                i += a[i] < b[j]
                j += a[i] >= b[j]
                want.append((a[i], b[j]))
            r = {'a0': a[0], 'b0': b[0], 'a': a[1:], 'b': b[1:]}
            got = [(a[0], b[0])]
            for n, (test, moves) in enumerate(steps):
                s = r['a0'] < r['b0'] if test == 'a0 <' else r['a0'] >= r['b0']
                for to, mask, value in re.findall(r'(\w+)(?:\.(\w+))? = s \? ([\w.]+) : [\w.]+;', moves):
                    if s:
                        x = [r[value[0]]['xyzw'.index(c)] for c in value[2:]]
                        if to in ('a0', 'b0'):
                            r[to] = x[0]
                        else:
                            r[to] = x + r[to][len(x):]
                if n % 2:
                    got.append((r['a0'], r['b0']))
            self.assertEqual(got, want)

    def test_nearest(self):
        # pass 1's nine places, in AMD's order: on flat ground a row has one depth, the first of the equals gives the motion
        t = shader('fsr3_prepare_ps')
        x, y = [int(v, 16) for v in re.search(r'uvec2\((0x\w+)u, (0x\w+)u\) >> \(2u \* \(m & 15u\)\)', t).groups()]
        places = [((x >> 2 * i & 3) - 1, (y >> 2 * i & 3) - 1) for i in range(9)]
        self.assertEqual(places, [(0, 0), (1, 0), (0, 1), (0, -1), (-1, 0), (-1, 1), (1, 1), (-1, -1), (1, -1)])
        for numbers, notes in re.findall(r'uvec4\((\d, \d, \d, \d)\);\s+// ((?:\(-?\d,-?\d\) ?){4})', t):
            self.assertEqual([places[int(n)] for n in numbers.split(', ')], [tuple(map(int, n)) for n in re.findall(r'\((-?\d),(-?\d)\)', notes)])
        for number, a, b in re.findall(r'\| (\d)u;\s+// \((-?\d),(-?\d)\)', t):
            self.assertEqual(places[int(number)], (int(a), int(b)))

    def test_edges(self):
        # a fetch outside the picture is 0 (the nearest depth, a black neighbour): every fetch beside the pixel is held to its edge.
        # (Pass 7's new lock is not: there 0 is right, no lock. b is the output pixel's own place, always inside.)
        # Samples need no such care: every texture is bound with a sampler that clamps. But pass 2 also asks whether a place was inside
        # the picture, and the second row of an odd height's last pair is not: it is held to the edge as well.
        self.assertIn('n = min(m + lr.zw, 1.0 - 0.5 * lr.zw)', shader('fsr3_change_ps'))
        self.assertRegex(CPP, r'kLinear = kLinearClampSamplerSlot << 20, kPoint = kPointClampSamplerSlot << 20,\s*kBorder = kLinearBorderSamplerSlot << 20;')
        for name in PASSES:
            for x in draw_of(name):
                self.assertRegex(x.strip(), r'\| k(Linear|Point)$|^objects$' if name != 'kSharpenHalf' else r'\| kBorder$')
        # the sharpening in halves samples in place of fetching: outside the picture its sampler gives the 0 a fetch gives there, and
        # in a pixel's middle a linear one gives that pixel
        self.assertNotIn('texelFetch', shader('fsr3_sharpen_half_ps'))
        self.assertIn('vec2 p = gl_FragCoord.xy * hr.zw;', shader('fsr3_sharpen_half_ps'))
        video = read('app', 'src', 'renut_engine', 'gpu', 'backend', 'video.cpp')
        self.assertIn('s.sampler_slot_used[kLinearBorderSamplerSlot] = true;', video)
        self.assertIn('kLinearBorderSamplerSlot = 6;  // port 1866: linear, 0 outside the picture', read('app', 'src', 'renut_engine', 'gpu', 'backend', 'video.h'))
        for stem in PASSES.values():
            if stem == 'fsr3_sharpen_ps':
                continue
            for at in re.findall(r'texelFetch\(\w+, ([^;]*?), 0\)[.;]', shader(stem)):
                self.assertTrue(re.fullmatch(r'ip|p|q|b', at) or (stem, at) == ('fsr3_accumulate_ps', 'ivec2(q)') or at == 'ivec2(px[i], py[j])' or 'clamp(' in at or ('min(' in at and 'max(' in at), (stem, at))

    def test_includes(self):
        t = tool()
        self.assertIn('uniform Fsr3Constants', shader('fsr3_state_ps'))
        self.assertEqual(t.with_includes('a\nb', HOST), 'a\nb')
        with self.assertRaises(SystemExit):
            t.with_includes('#include "x"\n', HOST)
        with self.assertRaises(OSError):
            t.with_includes('//#include "no_such.glsli"\n', HOST)

    def test_build(self):
        cmake = read('app', 'src', 'renut_engine', 'gpu', 'gpu.cmake')
        for stem in PASSES.values():
            self.assertIn(stem, cmake)
            self.assertIn('#include "host_shaders/%s.deko3d.h"' % stem, CPP)
        self.assertIn('plume_deko3d_raw_compute.cpp', read('app', 'thirdparty', 'plume', 'CMakeLists.txt'))

    def test_halves(self):
        # ports 1989-1991: a key and an A/B number each, 1333 for all; the tones are read only where the frame before wrote them
        t = read('app', 'src', 'renut_engine', 'gpu', 'banjo_renut_tuning.cpp')
        for key, n, name in (('renut_fsr3_sharpen_half', 1330, 'sharpen_half'), ('renut_fsr3_change_half', 1331, 'tone'), ('renut_fsr3_state_half', 1332, 'state_half')):
            self.assertRegex(CPP, r'REXCVAR_DEFINE_BOOL\(%s, true,' % key)
            self.assertIn('const bool %s = REXCVAR_GET(%s) && ab != %d && ab != 1333;' % (name, key, n), CPP)
            self.assertRegex(t, r'case %d: return "[^"]*%s' % (n, key))
        self.assertIn('case 1333: return', t)
        self.assertIn('const bool change_half = c.tones.Frame(w, tone, fresh);', CPP)
        self.assertRegex(CPP, r'if \(tone\)\s+DrawPassLocked\(s, kPrepareTone, c\.prepare_tone_fb\[w\]')
        self.assertRegex(CPP, r'if \(change_half\)\s+DrawPassLocked\(s, kChangeHalf, c\.change_fb\.get\(\), w2, h2, \{c\.tone\[w\]\.slot \| kLinear, c\.tone\[r\]\.slot')
        for cond, call in (('tone', r't\.Write\(c\.tone\[w\]\);'), ('tone', r't\.Read\(c\.tone\[w\]\);'), ('change_half', r't\.Read\(c\.tone\[r\]\);')):
            self.assertRegex(CPP, r'if \(%s\)\s+%s' % (cond, call))
        # its memory under dynamic resolution: the textures in the order of the list
        side = re.search(r'side_memory\[i\]\.ReserveLocked\(s, \{(.*?)\}\);', CPP)[1]
        self.assertEqual(re.findall(r'd\(w, h, (k\w+)\)', side), re.findall(r'MakeLocked\(s, c\.\w+\[i\], w, h, (k\w+),', CPP))


class Objects(unittest.TestCase):  # port 1344
    def test_constants(self):
        text = shader('fsr3_object_ps')
        self.assertEqual(re.findall(r'^\s+vec4 (\w+(?:\[2\])?);', text, re.M), ['guest[2]', 'place', 'row0', 'row1', 'row2'])
        h = read('app', 'src', 'renut_engine', 'gpu', 'render', 'fsr3_objects.h')
        self.assertIn('kDrawAgainOffset = 32;', h)      # guest[2]
        self.assertIn('float constants[16]', h)         # place and three rows
        # the depth it is of, written and read by one rule
        self.assertIn('h.z > 0.5 ? h.z - 1.0 : h.z', text)
        self.assertIn('dn > 0.5 ? dn - 1.0 : dn', shader('fsr3_prepare_ps'))
        self.assertIn('h.z > 0.5 ? h.z - 1.0 : h.z', shader('fsr3_motion_ps'))

    def test_second_target(self):
        # the same shader with the vectors as the second target: its pipeline writes that one alone, and every other pipeline of the
        # scene (one colour target) writes nothing to it
        code = lambda s: [x for x in shader(s).split('\n') if not x.startswith('//')]
        self.assertEqual(code('fsr3_object1_ps'), [x.replace('location = 0', 'location = 1') for x in code('fsr3_object_ps')])
        t = read('app', 'src', 'renut_engine', 'gpu', 'render', 'fsr3_objects.cpp')
        self.assertIn('k.color_mask = wide ? 0xF0u : 0xFu;', t)
        self.assertIn('key.color_count == 1 && color->samples == depth->samples', t)
        p = read('app', 'thirdparty', 'plume', 'plume_deko3d.cpp')
        self.assertRegex(p, r'for \(uint32_t i = p->blendCount; i < 8; i\+\+\)\s+dkColorWriteStateSetMask\(&p->colorWrite, i, 0\);')

    def test_hooks(self):
        # nothing of it is reached unless FSR 3.1 is live
        t = read('app', 'src', 'renut_engine', 'gpu', 'render', 'draw.cpp')
        self.assertEqual(t.count('if (fsr3::g_live) [[unlikely]] {  // port 1342'), 2)
        self.assertEqual(len(re.findall(r'fsr3_moves = fsr3::g_moves', t)), 2)
        # the fast draw's (port 1600: one for its indexed and its other draws) and the whole way's
        self.assertEqual(len(re.findall(r'if \(fsr3_moves[^)]*\) \[\[unlikely\]\]', t)), 2)
        self.assertRegex(t, r'if \(fsr3_moves\) \[\[unlikely\]\][^\n]*\n\s*Fsr3DrawAgainLocked\([^\n]*\n\s*if \(geometry\.indexed\)\s*'
                            r'cmd->drawIndexedInstanced\((?:[^;]*);\s*else\s*cmd->drawInstanced\(')
        # port 1988: inside a query of the game its samples are taken off, and nothing is drawn once there is no room for that
        self.assertRegex(t, r'(?s)void Fsr3DrawAgainLocked\(.*?counted = native::g_occlusion_query_open;\s*if \(counted && !native::OcclusionExcludeRoomLocked\(\)\)\s*return;'
                            r'.*?if \(counted\)\s*native::OcclusionExcludeBeginLocked\(\);\s*draw\(\);\s*if \(counted\)\s*native::OcclusionExcludeEndLocked\(\);')
        # up to four pairs a query for as long as its answer is out: a ring that holds them (a hundred queries a frame, two frames), and a pair that has
        # gone to a later draw is not read as this query's (gpu/occlusion_count_rule.h OcclusionOwnPairs)
        s = read('app', 'src', 'renut_engine', 'gpu', 'd3d', 'hooks', 'state.cpp')
        self.assertGreaterEqual(int(re.search(r'kExcludePairs = (\d+)', s).group(1)), 800)
        self.assertRegex(s, r'(?s)bool PairOwnSamples\(.*?own \+= OcclusionOwnSamples\([^\n]*\n\s*if \(!g_occlusion_excl_pairs\.Held\([^\n]*\n\s*return false;')
        # and a draw that moves something is never a steady one, which draws nothing again
        # (port 1608: asked by the first draw behind it; nothing moves unless FSR 3.1 is live)
        self.assertRegex(t, r'fsr3::g_live \|\| [^;]*!f\.pipeline_settled [^{]*\{\s*(?:if \(Fw\(fw, kFwVerify\)\) \[\[unlikely\]\]\s*SteadyRefusedWarn\([^;]*;\s*)?f\.steady_seq = 0;')
        self.assertRegex(t, r'(?s)if \(fsr3::g_live\) \[\[unlikely\]\] \{(?:(?!\n  \}).)*fsr3_moves = fsr3::g_moves;')


class Original(unittest.TestCase):
    # a name of the passes' text to the table's
    NAMES = {'r_input_depth': 'kDepthIn', 'r_input_color_jittered': 'kColorIn', 'r_input_motion_vectors': 'kMotionIn',
             'rw_farthest_depth_mip1': 'kFarthest', 'r_farthest_depth_mip1': 'kFarthest', 'rw_current_luma': 'kLumaW',
             'r_current_luma': 'kLumaW', 'r_previous_luma': 'kLumaR', 'rw_dilated_depth': 'kDilatedDepth',
             'r_dilated_depth': 'kDilatedDepth', 'rw_dilated_motion_vectors': 'kMotion', 'r_dilated_motion_vectors': 'kMotion',
             'rw_spd_mip0': 'kSpd', 'rw_spd_mip1': 'kSpd1', 'rw_spd_mip2': 'kSpd2', 'r_spd_mips': 'kSpd',
             'rw_shading_change': 'kShadingChange', 'r_shading_change': 'kShadingChange', 'r_accumulation': 'kAccR',
             'rw_accumulation': 'kAccW', 'rw_new_locks': 'kLocks', 'rw_dilated_reactive_masks': 'kReactive',
             'r_dilated_reactive_masks': 'kReactive', 'r_luma_history': 'kHistR', 'rw_luma_history': 'kHistW',
             'rw_luma_instability': 'kInstability', 'r_luma_instability': 'kInstability', 'r_internal_upscaled_color': 'kUpR',
             'rw_internal_upscaled_color': 'kUpW', 'r_rcas_input': 'kUpW', 'rw_upscaled_output': 'kOutput'}

    def test_bindings(self):
        rows = re.findall(r'\{RENUT_FSR3_PASS\((\w+)\), \{([^{}]*)\},\s*\{([^{}]*)\}, (true|false)\}', ORIGINAL)
        self.assertEqual(len(rows), 10)
        for stem, textures, images, recon in rows:
            text = shader('fsr3_original_%s_cs' % stem)
            for kind, given in (('sampler2D', textures), ('image2D', images)):
                table = [x.strip() for x in given.split(',') if x.strip() != 'kNone']
                found = sorted((int(b), n) for b, n in re.findall(
                    r'layout\(binding = (\d+)[^)]*\) uniform (?:\w+ )*?%s (\w+);' % kind, text))
                if stem == 'clear':
                    self.assertEqual(table, [])  # (its image is the one to clear)
                    continue
                self.assertEqual([b for b, _ in found], list(range(len(found))), stem)
                self.assertEqual([self.NAMES[n] for _, n in found], table, stem)
            self.assertEqual(recon == 'true', bool(re.search(r'\bbuffer Fsr3ReconDepth_t', text)), stem)


class Menu(unittest.TestCase):
    def test_choice(self):
        self.assertIn('C("FSR 3.1", "7", "7")', read('app', 'src', 'game_menu.cpp'))
        t = read('app', 'src', 'renut_engine', 'gpu', 'banjo_renut_tuning.cpp')
        self.assertIn('case 7: return "FSR 3.1";', t)
        self.assertIn('case 666: return "FSR 3.1', t)
        i = t.index('REXCVAR_DEFINE_INT32(banjo_renut_upscale_filter, 0,')  # off unless chosen
        self.assertIn('.range(0, 7);', t[i:i + 2600])
        lines = [x for x in read('app', 'src', 'game_menu_text.h').split('\n') if 'FSR Lite' in x and 'FSR 3.1' in x]
        self.assertEqual(len(lines), 12)

    def test_notice(self):
        t = read('THIRD_PARTY_NOTICES.md')
        self.assertIn('**AMD FidelityFX Super Resolution 3.1**', t)
        self.assertIn('Copyright (C) 2024 Advanced Micro Devices, Inc.', t)


if __name__ == '__main__':
    unittest.main()
