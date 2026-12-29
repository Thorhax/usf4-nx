"""Port 704: tools/switch/pin_plan.py's base settings and its linker-script writer.
  python tools/tests/pin_plan_test.py
Checks the base's slot sizes (a quarter more, at least 512 bytes, to a line), that every layout-12 unit's name is in
F, that the patterns never take PGO's cold part, and (with devkitPro's libnx present) that write_ld puts the pinned
block right after crt0 with each pack member at its offset; and that the committed renut_switch.ld still holds
libnx's switch.ld around the block."""
import os
import re
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', 'switch'))
import pin_plan  # noqa: E402

fails = []


def check(cond, what):
    if not cond:
        fails.append(what)


# Slots: size + max(512, size // 4), to a 64-byte line.
check(pin_plan.slot_bytes(0) == 512, 'slot of 0 bytes: %d' % pin_plan.slot_bytes(0))
check(pin_plan.slot_bytes(100) == 640, 'slot of 100 bytes: %d' % pin_plan.slot_bytes(100))
check(pin_plan.slot_bytes(2048) == 2560, 'slot of 2048 bytes: %d' % pin_plan.slot_bytes(2048))
check(pin_plan.slot_bytes(4000) == 5056, 'slot of 4000 bytes: %d' % pin_plan.slot_bytes(4000))
for n in (1, 63, 64, 777, 5000, 40000):
    s = pin_plan.slot_bytes(n)
    check(s % 64 == 0 and s >= n + 512 and s >= n + n // 4, 'slot of %d bytes: %d' % (n, s))

# Layout 12: ten units of one function and two packs; every name known.
lay = pin_plan.LAYOUTS['12']
check(len(lay) == 12, 'layout 12 has %d units' % len(lay))
check(sum(1 for _, m in lay if len(m) == 1) == 10, 'layout 12: ten single units')
for label, members in lay:
    for m in members:
        check(m in pin_plan.F, 'layout 12: %s not in F' % m)

# Patterns: a function's own section and PGO's hot part, never .text.unlikely.
p = pin_plan.pattern('_ZN5renut3gpu6Foo')
check(p == '*(.text._ZN5renut3gpu6Foo* .text.hot._ZN5renut3gpu6Foo*)', 'pattern: %s' % p)
check('unlikely' not in p, 'pattern takes .text.unlikely')

# write_ld: needs libnx's switch.ld.
libnx_ld = pin_plan.DEVKITPRO + '/libnx/switch.ld'
if os.path.exists(libnx_ld):
    offsets = [{} for _ in lay]
    ends = [0] * len(lay)
    for u, (label, members) in enumerate(lay):
        at = 0
        for m in members:
            offsets[u][m] = at
            at += pin_plan.slot_bytes(1000) if len(members) > 1 else 4096
        ends[u] = at
    phases = [64 * i for i in range(len(lay))]
    out = os.path.join(tempfile.mkdtemp(), 'renut_switch.ld')
    pin_plan.write_ld(lay, phases, offsets, ends, out)
    text = open(out).read()
    crt0 = text.find('KEEP (*(.crt0))')
    block = text.find('. = ALIGN(0x4000) + 0x')
    check(0 <= crt0 < block, 'the block is not after crt0')
    check(text.count('. = ALIGN(0x4000) + 0x') == 10, 'ten single units aligned')
    check(len(re.findall(r'__renut_pin_pack\d+ = ALIGN\(0x4000\)', text)) == 2, 'two packs')
    # The dense pack (unit 10): its second member at one slot from the start.
    check('. = __renut_pin_pack10 + 0x%x;' % pin_plan.slot_bytes(1000) in text, 'pack member offset')
    check('*libg.a:libc_a-memcpy.o(.text .text.*)' in text, 'newlib memcpy pinned')
    src = open(libnx_ld).read()
    tail = src[src.find('KEEP (*(.crt0))') + len('KEEP (*(.crt0))'):]
    check(text.endswith(tail) or tail.strip()[-200:] in text, 'the rest of libnx switch.ld kept')
else:
    print('(no devkitPro libnx: write_ld not checked)')

# The committed script: libnx's switch.ld with the block.
committed = os.path.join(HERE, '..', 'switch', 'renut_switch.ld')
check(os.path.exists(committed), 'tools/switch/renut_switch.ld missing')
if os.path.exists(committed):
    text = open(committed).read()
    check('KEEP (*(.crt0))' in text and '__renut_pin_pack' in text, 'renut_switch.ld: no crt0 or packs')
    check('pgr4' not in text.replace('pgr4-nx', ''), 'renut_switch.ld: a pgr4 name left')

if fails:
    print('pin_plan_test: FAIL')
    for f in fails:
        print('  ' + f)
    sys.exit(1)
print('pin_plan_test: OK')
