"""Port 1419: the draws queued from their words (backend/queued.cpp QueuePlainDraw, d3d/hooks/draw.cpp DrawPlainOther).

Run: python tools/tests/plain_draw_test.py
QueuePlainDraw writes its call into a pooled capture, where an older draw's still lies: it must write every field DrawCall has.
And whatever the hooks look at besides (shutting down, a declaration of the game's own, indices copied at the draw) must take the
short way back."""
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
GPU = os.path.join(ROOT, 'app', 'src', 'renut_engine', 'gpu')
bad = 0


def check(what, ok):
    global bad
    print('  %s  %s' % ('ok  ' if ok else 'FAIL', what))
    bad += not ok


def read(*path):
    return open(os.path.join(GPU, *path), encoding='utf-8').read()


def body(text, start):
    part = text[text.index(start):]
    return part[:part.index('\n}\n') + 3]


header, queued, hooks = read('render', 'draw.h'), read('backend', 'queued.cpp'), read('d3d', 'hooks', 'draw.cpp')
struct = header[header.index('struct DrawCall {'):]
struct = re.sub(r'//[^\n]*', '', struct[:struct.index('\n};\n')])
fields = re.findall(r'^\s+(?:const )?(?:u8|u32|i32|bool|u16|float|uint64_t) \*?(\w+)[^;\n]*;', struct, re.M)
check('DrawCall\'s fields are read from its header (%d)' % len(fields), len(fields) >= 13 and struct.count(';') == len(fields))
plain = body(queued, 'inline void WritePlainCall(')
written = re.findall(r'^\s+call\.(\w+) = ', plain, re.M)
check('WritePlainCall writes every one of them, each once', sorted(written) == sorted(fields))
hot, usual_way = body(queued, '[[gnu::hot]] void QueuePlainDraw('), body(queued, '[[gnu::noinline]] void QueuePlainUsual(')
check('and both of the plain draw\'s ways call it before the draw is queued',
      0 < hot.find('WritePlainCall(draw->call, primitive, start, count, base_vertex, indexed);') < hot.find('PutStreamDraw<true>(draw, 0, 0)') and
      0 < usual_way.find('WritePlainCall(draw ? draw->call : capture->call, primitive') < usual_way.find('QueueStreamDraw(draw, 0, 0)'))
lock = hot.find('FastHold lock(c.mutex);')
at = [hot.find(o) for o in ('__builtin_prefetch(&g_draw_stream.owner, 1);', 'const u32 slot = VerticesWaitingSlot(device_va);', 'LoadWord(c.plain);', '!VerticesWaitingNoneIn(slot) ||')]
check('port 1841: the slot of its waiting draws comes from the device, not out of the word, and the lock\'s line is asked for before',
      -1 not in at and at == sorted(at) and 'way >> 32' not in hot)
at = [hot.find(o) for o in ('VerticesWaitingNoneIn(slot)', 'g_draw_hot.note_last) != device_va', 'g_callback_line.waiting) != 0', 'UsualLooksOther(device_va);')]
check('port 1633: what takes locks of its own is looked at before the chain\'s', -1 not in at and at == sorted(at) and at[-1] < lock)
at = [hot.find(o) for o in ('LoadWord(c.plain) == way', 'sh.dev_va == device_va', '!PlainLooks(c)', 'StreamPlaceFor(sh.dev_bytes)')]
check('and the rest under it, all of it, before anything of the draw is taken', min(at) > lock and at == sorted(at))
direct = body(queued, 'void QueuePlainDirect(')
lock = direct.find('FastHold lock(c.mutex);')
at = [direct.find(o) for o in ('LoadWord(c.usual_va) == device_va && LoadWord(c.direct_plain)', '!VerticesWaitingNone(device_va)', 'g_draw_hot.note_last) != device_va',
                               'g_callback_line.waiting) != 0', 'UsualLooksOther(device_va);')]
check('port 1811: a draw with no render thread is looked at the same way before the lock', -1 not in at and at == sorted(at) and at[-1] < lock)
at = [direct.find(o, lock) for o in ('LoadWord(c.usual_va) == device_va && LoadWord(c.direct_plain) && sh.dev_va == device_va', 'WritePlainCall(call, primitive, start',
                                     '!PlainLooks(c)', 'DirectDrawHere<true>(c, call) : UsualUnderLock(c, device_va) && DirectDraw(c, call)',
                                     'if (LoadWord(c.usual_va) == device_va)', 'QueueUsualDraw(capture, SnapshotKind::DeltaAlone);')]
check('and under it, then made here or with a capture', -1 not in at and at == sorted(at))
check('else the general way, the lock let go', direct.rstrip().endswith('    }\n  }\n  DrawPlainOther(device_va, primitive, start, count, base_vertex, indexed);\n}') and
      'primitive = call.primitive, start = call.indexed ? call.start_index : call.start_vertex, count = call.count;\n'
      '      base_vertex = u32(call.base_vertex), indexed = call.indexed;\n    }\n  }\n' in direct)
check('the other mode\'s draws come to it by one look, those that are held (port 1815) by one more, or straight from the hook (port 1871)',
      '  if (__builtin_expect_with_probability(u32(way) != device_va, 1, 0.6)) {\n    if (c.holds) [[likely]]\n'
      '      return QueuePlainHeld(device_va, primitive, start, count, base_vertex, indexed);\n  } else {\n' in hot and  # (port 1873: in front)
      hot.rstrip().endswith('      }\n    }\n  }\n  QueuePlainUsual(device_va, primitive, start, count, base_vertex, indexed);\n}') and
      re.search(r'  if \(c\.direct\)\n    return c\.holds \? QueuePlainHeld\(device_va, primitive, start, count, base_vertex, indexed\)\s*'
                r': QueuePlainDirect\(device_va, primitive, start, count, base_vertex, indexed\);', usual_way))
held = body(queued, 'void QueueHeldApart(')
lock = held.find('HeldHold lock(c.mutex);')
at = [held.find(o) for o in ('LoadWord(c.usual_va) == device_va && LoadWord(c.direct_plain)', '!VerticesWaitingNone(device_va)', 'g_draw_hot.note_last) != device_va',
                             'g_callback_line.waiting) != 0', 'UsualLooksOther(device_va);')]
check('port 1815: a held one is looked at the same way before the lock', -1 not in at and at == sorted(at) and at[-1] < lock)
at = [held.find(o, lock) for o in ('LoadWord(c.usual_va) == device_va && LoadWord(c.direct_plain) && sh.dev_va == device_va && c.holds && !PlainLooks(c)',
                                   'HeldPlaceFor<false>(sh.dev_bytes)', 'WritePlainCall(draw->call, primitive, start, count, base_vertex, indexed);',
                                   'lock.turn = PutHeldDraw<true>(c, draw, 0, 0);\n        return;')]  # (port 1818)
check('and under it, all of it, before anything of the draw is taken', -1 not in at and at == sorted(at))
check('else the hook\'s way, the lock let go', held.rstrip().endswith('    }\n  }\n  DrawPlainOther(device_va, primitive, start, count, base_vertex, indexed);\n}'))
# Port 1871: both locks at once (direct_draw_test.py runs it): what takes locks of its own is only looked at, and with anything there the draw goes the way above.
both = body(queued, 'void QueuePlainHeld(')
at = [both.find(o) for o in ('LoadWord(look.hold_both)', 'LoadWord(g_callback_line.waiting) == 0', '(none || VerticesWaitBegunAlone(slot))', 'LoadWord(g_draw_hot.note_last) == device_va',
                             'c.mutex.door.TryBoth(me)', 'ChainMutex::BothHold lock(c.mutex);', 'LoadWord(c.usual_va) == device_va && HeldLooks(c) && sh.dev_va == device_va', 'none ? Begun::kPut : PutBegun(slot, device_va, me);',
                             'HeldPlaceFor<true>(sh.dev_bytes)', 'WritePlainCall(draw->call, primitive, start, count, base_vertex, indexed);', 'WriteHeldDraw<true>(c, draw, 0, 0);')]
check('port 1871: the same with both locks at once', -1 not in at and at == sorted(at) and 'UsualLooksOther(' not in both and
      'const bool none = VerticesWaitingNoneIn(slot);' in both and
      both.rstrip().endswith('    }\n  }\n  QueueHeldApart(device_va, primitive, start, count, base_vertex, indexed);\n}'))
check('any other plain draw starts from its beginning', hot.rstrip().endswith('QueuePlainUsual(device_va, primitive, start, count, base_vertex, indexed);\n}'))
default = {m[0]: m[1] for m in re.findall(r'(\w+) = (\w+);', struct)}
own = {'primitive', 'indexed', 'start_vertex', 'count', 'base_vertex', 'start_index'}
check('and those its hook does not give as a new DrawCall has them',
      all(re.search(r'call\.%s = %s;' % (f, default[f]), plain) for f in fields if f not in own))
other = body(hooks, 'void renut::gpu::DrawPlainOther(')
check('DrawPlainOther makes the same call: an indexed draw\'s start is its first index, another\'s its first vertex',
      '(indexed ? call.start_index : call.start_vertex) = start;' in other and
      'call.start_vertex = indexed ? 0 : start;' in plain and 'call.start_index = indexed ? start : 0;' in plain)
order = ['if (!Active(device))', 'TakeOwnDeclaration(device, call);', 'IsRecordingCommandBuffer(device)', 'TakeIndicesAtDraw(device, call',
         'QueueDraw(device, call, 0, index_bytes);']
at = [other.find(o) for o in order]
check('DrawPlainOther has the hooks\' looks, in their order', -1 not in at and at == sorted(at))
vertices, indexed = body(hooks, 'void D3DDevice_DrawVertices_hook('), body(hooks, 'void D3DDevice_DrawIndexedVertices_hook(')
check('the two hooks give their words', 'QueuePlainDraw(device, primitive, start_vertex, vertex_count, 0, false);' in vertices and
      'QueuePlainDraw(device, primitive, start_index, index_count, base_vertex, true);' in indexed)

keep = body(queued, 'void KeepPlainWord(')
store, fence, look = (keep.find(s) for s in ('c.plain.store(REXCVAR_GET(renut_index_copy_at_draw) || usual == kNoUsualDevice || RecordsNow(bytes) ? kNoUsualDevice',
                                             'std::atomic_thread_fence(std::memory_order_seq_cst);', 'if (g_no_plain_draws.load('))
check('port 1637: the rebase and the end of a recording keep it by one function',
      'KeepPlainWord(c, usual, bytes);' in body(queued, 'void KeepUsualWay(') and queued.count('KeepPlainWord(') == 3 and
      len(re.findall(r'\bplain\.store\((?!kNoUsualDevice)', queued)) == 1)
check('the short way is kept only without copies at the draw, then the taking back looked for', 0 < store < fence < look)
# Port 1637: a draw no longer asks its device whether it records, so whatever changes that word says so to the kept ones, behind the change.
word = read('d3d', 'hooks', 'device.cpp')
at = [(m.end(), m[1]) for m in re.finditer(r'\.SetW\(native::off::CommandBuffer, (\w+)\);\n', word)]
check('port 1637: BeginCommandBuffer and EndCommandBuffer say what the device\'s word says, right behind it',
      [w for _, w in at] == ['command_buffer', '0'] and
      all(word[p:].startswith('  PlainDrawsWhileRecording(device_va, %s);' % ('false' if w == '0' else 'true')) for p, w in at))
others = [f for d, _, names in os.walk(GPU) for f in (os.path.join(d, n) for n in names) if f.endswith(('.cpp', '.h'))]
writes = [f for f in others if re.search(r'SetW\((?:native::)?(?:d3d::kDeviceOffset|off::)CommandBuffer,', open(f, encoding='utf-8').read())]
check('and nobody else writes it', [os.path.basename(f) for f in writes] == ['device.cpp'])
drop = body(queued, 'inline void DropUsualDraws() {')
check('all of the usual way is dropped by one function', 'DropUsualDraws();' in body(queued, 'inline void DropUsualWay() {'))
check('what drops the usual way drops the short one', 'g_delta.usual_va.store(kNoUsualDevice' in drop and
      'g_delta.plain.store(kNoUsualDevice' in drop)
back = body(queued, 'void NoPlainDraws() {')
at = [back.find(s) for s in ('g_no_plain_draws.store(true', 'atomic_thread_fence(std::memory_order_seq_cst)', 'plain.store(kNoUsualDevice')]
check('NoPlainDraws says so before it takes the way back', -1 not in at and at == sorted(at))
check('shutting down takes it back', re.search(r'shutting_down\.store\(true, std::memory_order_release\);\n\s+NoPlainDraws\(\);',
                                               read('backend', 'video.cpp')) is not None)
check('a declaration of the game\'s own takes it back',
      re.search(r'g_own_declarations_seen\.store\(true, std::memory_order_relaxed\);\n\s+NoPlainDraws\(\);',
                read('d3d', 'hooks', 'shader.cpp')) is not None)
print('FAILED %d' % bad if bad else 'ALL OK')
sys.exit(1 if bad else 0)
