#!/usr/bin/env python3
"""Port 1858: which line of a list's next node tools/localize_native.py asks for behind the load of the link (port 74, idea 52): the node's
first one where the loop loads from it, the next link's where it does not. The loops below are the generator's forms.
  python tools/tests/localize_node_line_test.py
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, 'tools'))
import localize_native as ln  # noqa: E402

failures = 0


def check(cond, what):
    global failures
    if not cond:
        failures += 1
        print('FAIL:', what)


def loop(body, link='\tr31.u64 = REX_LOAD_D_U32(r31.u32, 1500);'):
    """A walk: its label, the body, the link's load, the way back; the link's line."""
    lines = ['\tr31.u64 = ctx.r3.u64;', 'loc_82000010:'] + body + [link, '\tcr6.compare<uint32_t>(r31.u32, 0, xer);', '\tif (!cr6.eq) goto loc_82000010;', '\treturn;']
    return lines, lines.index(link)


def ask(body, **k):
    lines, at = loop(body, **k)
    return ln.loop_info(lines)[0].get(at)


FAR = '\tr11.u64 = REX_LOAD_D_U16(r31.u32, 1568);'
for body, want, what in (
        ([FAR], 1496, "no load near the node's start: the next link's line, at a multiple of 8"),
        ([FAR, '\tr10.u64 = REX_LOAD_D_U32(r31.u32, 0);'], 0, 'the word at 0 is loaded: the first line'),
        ([FAR, '\tr10.u64 = REX_LOADV_D_U8(r31.u32, 63);'], 0, 'the byte at 63: the first line'),
        ([FAR, '\tr10.u64 = REX_LOAD_D_U32(r31.u32, 64);'], 1496, 'the word at 64 is on another line'),
        ([FAR, '\tr10.u64 = REX_LOAD_D_U32(r31.u32, -4);'], 0, 'a word just in front of the node: the first line'),
        ([FAR, '\tea = (r31.u32 + 16u) & ~0xF;'], 0, 'a vector at 16: the first line'),
        ([FAR, '\tea = (r31.u32) & ~0xF;'], 0, 'a vector at 0: the first line'),
        ([FAR, '\tea = (r31.u32 + 112u) & ~0xF;'], 1496, 'a vector at 112 is on another line'),
        ([FAR, '\tREX_STORE_D_U32(r31.u32, 8, r11.u32);'], 1496, 'a store is no load'),
        ([FAR, '\tREX_PF_LINES(r31.u32, 0x82000010u, 0, 8);', '\t// lwz r10,0(r31)'], 1496, 'neither are our own asks and a comment'),
        ([FAR, '\tr10.u64 = REX_LOAD_D_U32(r30.u32, 0);', '\tr10.u64 = REX_LOAD_D_U32(ctx.r31.u32, 0);'], 1496, 'nor another register\'s load'),
        ([FAR, '\tr10.u64 = REX_LOAD_U32(r31.u32 + r9.u32);'], 1496, 'an index says nothing about the line'),
        ([FAR, '\tr31.u64 = r30.u64;'], None, 'a second definition: no ask, as before')):
    got = ask(body)
    check(got == want, '%s: %r, want %r' % (what, got, want))
check(ask([FAR], link='\tr31.u64 = REX_LOAD_D_U32(r31.u32, -1500);') == -1504, 'a link far in front of the node, rounded down')
check(ask([FAR], link='\tr31.u64 = REX_LOAD_D_U32(r31.u32, -20);') == 0, 'a link just in front of the node: the first line, as before')
check(ask([FAR], link='\tr31.u64 = REX_LOAD_D_U32(r31.u32, 4);') == 0, "a link in the node's first line: the first line")
# a loop around it that carries the same pointer and reads the first line
inner, at = loop([FAR])
outer = ['\tr31.u64 = ctx.r3.u64;', 'loc_82000000:', '\tr9.u64 = REX_LOAD_D_U32(r31.u32, 4);'] + inner[1:-1] + ['\tif (!cr0.eq) goto loc_82000000;', '\treturn;']
k = outer.index('\tr31.u64 = REX_LOAD_D_U32(r31.u32, 1500);')
check(ln.loop_info(outer)[0] == {k: 0}, 'the loop around it reads the first line: the first line')
early = outer[:2] + ['\tif (cr0.gt) goto loc_82000000;'] + outer[2:]      # it is looked at first when it goes on early somewhere
k += 1
check(ln.loop_info(early)[0] == {k: 0}, 'in whatever order the two loops are looked at')
save, ln.NODE_LINE = ln.NODE_LINE, False
check(ask([FAR]) == 0, 'RENUT_LOCALIZE_NODE_LINE=0: the first line always')
ln.NODE_LINE = save
# what the copies get: the statement the tool writes, by the text of its own source
text = open(os.path.join(ROOT, 'tools', 'localize_native.py'), encoding='utf-8').read()
check("more = ' + %d' % in_loop[at] if in_loop[at] > 0 else ' - %d' % -in_loop[at] if in_loop[at] else ''" in text and "REX_PREFETCH_GUEST({mc.group(1)}.u32{more});" in text, 'the statement has the distance')
print('localize_node_line_test: %s' % ('ALL OK' if not failures else '%d FAILED' % failures))
sys.exit(1 if failures else 0)
