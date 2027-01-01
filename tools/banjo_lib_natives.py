#!/usr/bin/env python3
"""banjo-nx (2026-12-19, the porting prompt's step 6: the natives library's natives for N&B): one of natives/'s headers
with only the chosen natives kept, for app/src/cpu/hot.

Every `namespace n_<ID> { ... }` block of the source header (found by its braces, with the comment lines above it) is
dropped except the chosen ids, and so is each `namespace n_<ID> = ...;` alias of a dropped one; the rest
(its includes, its on/off macro, its helper namespaces) stays as it is, so a chosen native finds every helper it found
there. A helper that names a dropped native stops the tool. The output's first lines say where it came from.

    python tools/banjo_lib_natives.py SRC OUT ID [ID ...] [--define 'NAME(k) EXPR' ...]

--addr 0x82C40350=0x82D86CD0: a table or constant address of the source game, as this game's own (read from this game's
copy of the function: the lis / addi or the displacement its loads use); every mention, comments too.
--wrap: the kept text inside namespace banjo::hand (Blur's headers: its banjo_hand_natives.h includes them there).
--call 8241CA70=rex_FlushPackets_CSourceVoice_XAUDIO__QAAJXZ: a guest call of the source's native (C::__imp__sub_8241CA70)
as this game's function (read from this game's copy: the bl at the same place); hand.txt's calls= names __imp__<NEW>.
--sub 'LA(-32241, 9348)=>LA(-32243, 15076)': a literal text replaced (an address written as lis / addi halves).
--clone '82418BA8>82418BA8_821CB968:824182B8=rex_X': a copy of a native under another id, with its calls (and ;;OLD=>NEW
texts, ;; between them: the new text may hold semicolons) this game's: one native whose original several functions here match, each with its own callee.
--undef-own: #undef every macro the output defines, at its end.
--blocks-only [--helper NAME ...]: only the kept blocks and the named helper namespaces, inside namespace banjo::hand (a
file with its own copy of the base header's prelude: Keflings', Bangai-O's, SSASR's).
--kill-switch kLibrary: Katamari's SDK headers switch their natives at compile time (`if (kOff) return false;`,
`if (!PGR4_D3D_ON_<ID>)`); each also asks that key.
--key kLibrary: the source's own keys (On(kN82954478), On(kMemcpy), s.Hand(k...)) become that key.
--define puts `#define NAME(k) EXPR` before the source's own `#ifndef NAME` default (the source's on/off switch).
"""
import argparse
import re

OPEN = re.compile(r'^namespace n_([0-9A-Za-z_]+) \{', re.M)
ALIAS = re.compile(r'^namespace n_([0-9A-Za-z_]+) = [^;\n]*;\n', re.M)


def close_of(text, at):
    """The index just past the `}` (and its line) that closes the `{` at text[at]: braces counted outside comments,
    string and character literals and preprocessor lines."""
    depth, i, n = 0, at, len(text)
    while i < n:
        c = text[i]
        if c == '/' and text.startswith('//', i):
            i = text.find('\n', i)
            i = n if i < 0 else i
            continue
        if c == '/' and text.startswith('/*', i):
            i = text.find('*/', i) + 2
            continue
        if c == '#' and (i == 0 or text[text.rfind('\n', 0, i) + 1:i].strip() == ''):
            while True:  # a preprocessor line, with its continuations
                j = text.find('\n', i)
                if j < 0:
                    return n
                if text[j - 1] != '\\':
                    i = j
                    break
                i = j + 1
            continue
        if c in '"\'':
            j = i + 1
            while j < n and text[j] != c:
                j += 2 if text[j] == '\\' else 1
            i = j + 1
            continue
        if c == '{':
            depth += 1
        elif c == '}':
            depth -= 1
            if depth == 0:
                j = text.find('\n', i)
                return n if j < 0 else j + 1
        i += 1
    raise SystemExit('banjo_lib_natives: an unclosed namespace at %d' % at)


def blocks(text):
    """(start, end, id) of each `namespace n_<ID> {` block with the comment lines right above it."""
    out = []
    for m in OPEN.finditer(text):
        start = m.start()
        while True:  # the comment lines just above
            p = text.rfind('\n', 0, start - 1) + 1 if start > 0 else 0
            if start > 0 and text[p:start].lstrip().startswith('//'):
                start = p
            else:
                break
        out.append((start, close_of(text, m.end() - 1), m.group(1)))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('src')
    ap.add_argument('out')
    ap.add_argument('ids', nargs='+')
    ap.add_argument('--define', action='append', default=[])
    ap.add_argument('--addr', action='append', default=[], help='OLD=NEW: a data address of the source game (0x82C40350) as this game\'s')
    ap.add_argument('--wrap', action='store_true', help='the kept text inside namespace banjo::hand (a file its game includes there)')
    ap.add_argument('--kill-switch', help='a key the natives\' compile-time switches (kOff, NAME_ON_<ID>) also ask (Katamari\'s SDK headers)')
    ap.add_argument('--blocks-only', action='store_true', help='only the kept blocks (and --helper namespaces), inside namespace banjo::hand: a file whose own prelude (keys, On) is the base header\'s')
    ap.add_argument('--helper', action='append', default=[], help='with --blocks-only: a helper namespace of the file (every `namespace NAME {` block) to keep too')
    ap.add_argument('--call', action='append', default=[], help='OLD=NEW: a guest call of the source (C::__imp__sub_OLD) as this game\'s function NEW (its name: sub_X or rex_Name)')
    ap.add_argument('--sub', action='append', default=[], help='OLD=>NEW: a literal text of the kept natives replaced (an address the source writes another way, as LA(-32241, 9348))')
    ap.add_argument('--clone', action='append', default=[],
                    help='ID>NEWID[:OLDCALL=NEWNAME,...][;;OLD=>NEW;;...]: a copy of native ID as namespace n_NEWID, its guest calls '
                         'and texts this game\'s (one native matched by several functions of this game with other callees)')
    ap.add_argument('--undef-own', action='store_true', help='#undef at the end every macro the output defines (headers of several games with the same macro names)')
    ap.add_argument('--key', help='every On(k...) and s.Hand(k... of the kept text asks this key instead (the source game\'s own keys)')
    a = ap.parse_args()
    text = open(a.src, encoding='utf-8').read().replace('\r\n', '\n')
    keep = set(a.ids)
    keep_clones = set(spec.partition(';;')[0].partition(':')[0].split('>')[1] for spec in a.clone)
    found, dropped = set(), set()

    clones = {}  # source id -> [(new id, text)]
    for spec in a.clone:
        head_part, _, subs = spec.partition(';;')
        ids_part, _, calls = head_part.partition(':')
        src_id, new_id = ids_part.split('>')
        blk = next((text[s:e] for s, e, nid in blocks(text) if nid == src_id), None)
        if blk is None:
            raise SystemExit('banjo_lib_natives: --clone %s: no n_%s in %s' % (spec, src_id, a.src))
        blk = re.sub(r'\bn_%s\b' % src_id, 'n_' + new_id, blk)
        for pair in [c for c in calls.split(',') if c]:
            old_c, new_c = pair.split('=')
            pat = r'\b(__imp__)?sub_%s\b' % old_c.upper()
            if not re.search(r'C::' + pat, blk):
                raise SystemExit('banjo_lib_natives: --clone %s: no call of sub_%s' % (spec, old_c))
            blk = re.sub(r'C::' + pat, lambda m: 'C::' + (m.group(1) or '') + new_c, blk)
            blk = re.sub(r'\bsub_%s\b' % old_c.upper(), new_c, blk)
        for pair in [x for x in subs.split(';;') if x]:
            old_s, new_s = pair.split('=>', 1)
            if old_s not in blk:
                raise SystemExit('banjo_lib_natives: --clone %s: %r not in n_%s' % (spec, old_s, src_id))
            blk = blk.replace(old_s, new_s)
        blk = '// banjo-nx: n_%s for N&B\'s %s (tools/banjo_lib_natives.py --clone; its calls and addresses N&B\'s).\n' % (
            src_id, new_id.split('_')[-1]) + blk
        clones.setdefault(src_id, []).append((new_id, blk))
        found.add(new_id)
    parts, last = [], 0
    for start, end, nid in blocks(text):
        if start < last:
            raise SystemExit('banjo_lib_natives: n_%s lies inside another native block' % nid)
        parts.append(text[last:start])
        if nid in keep:
            found.add(nid)
            parts.append(text[start:end])
        else:
            dropped.add(nid)
        for _, ctext in clones.get(nid, ()):
            parts.append('\n' + ctext)
        last = end
    parts.append(text[last:])
    out = ''.join(parts)
    if a.blocks_only:
        keep_text = []
        for name in a.helper:
            hits = [m for m in re.finditer(r'^namespace %s \{' % re.escape(name), text, re.M)]
            if not hits:
                raise SystemExit('banjo_lib_natives: --helper %s: not in %s' % (name, a.src))
            for m in hits:
                keep_text.append(text[m.start():close_of(text, m.end() - 1)])
        keep_text += [text[s:e] for s, e, nid in blocks(text) if nid in keep]
        out = '#pragma once\n\nnamespace banjo::hand {\n\n' + '\n'.join(keep_text) + '\n}  // namespace banjo::hand\n'
    def alias(m):
        nid = m.group(1)
        line = m.group(0) if nid in keep else ''
        for new_id, _ in clones.get(nid, ()):
            line += m.group(0).replace('n_' + nid, 'n_' + new_id)
        return line
    out = ALIAS.sub(alias, out)
    if a.kill_switch:
        # A native's own compile-time switch (`if (kOff) return false;`, `if (!NAME_ON_<ID>) ...`) also asks the key.
        out = re.sub(r'if \(kOff\) return false;', 'if (kOff || !::banjo::hand::On(::banjo::hand::%s)) return false;' % a.kill_switch, out)
        out = re.sub(r'if \(!([A-Z0-9_]+_ON_[0-9A-F]{8})\)', r'if (!\1 || !::banjo::hand::On(::banjo::hand::%s))' % a.kill_switch, out)
    if a.key:
        out = re.sub(r'\bOn\(k[A-Za-z0-9_]+\)', 'On(%s)' % a.key, out)
        out = re.sub(r'\bs\.Hand\(k[A-Za-z0-9_]+', 's.Hand(%s' % a.key, out)
    for pair in a.addr:
        old, new = pair.split('=')
        old, new = old.upper().replace('0X', ''), new.upper().replace('0X', '')
        n = len(re.findall('0x' + old, out, re.I))
        if not n:
            raise SystemExit('banjo_lib_natives: --addr %s: not in the kept text' % pair)
        out = re.sub('0x' + old, '0x' + new, out, flags=re.I)
    for pair in a.call:
        old, new = pair.split('=')
        pat = r'\b(__imp__)?sub_%s\b' % old.upper()
        if not re.search(r'C::' + pat, out):
            raise SystemExit('banjo_lib_natives: --call %s: no call of sub_%s in the kept text' % (pair, old))
        out = re.sub(r'C::' + pat, lambda m: 'C::' + (m.group(1) or '') + new, out)
        out = re.sub(r'\bsub_%s\b' % old.upper(), new, out)  # the comments' names
    for pair in a.sub:
        old, new = pair.split('=>')
        if old not in out:
            raise SystemExit('banjo_lib_natives: --sub %s: not in the kept text' % pair)
        out = out.replace(old, new)
    missing = (keep | keep_clones) - found
    if missing:
        raise SystemExit('banjo_lib_natives: not in %s: %s' % (a.src, sorted(missing)))
    left = set(re.findall(r'\bn_([0-9A-Za-z_]+)::', out)) & dropped
    if left:
        raise SystemExit('banjo_lib_natives: what is left names dropped natives: %s' % sorted(left))
    head = ('// banjo-nx: GENERATED by tools/banjo_lib_natives.py from %s: the natives %s (for N&B at the addresses of\n'
            '// app/src/cpu/hot/hand.txt); every other native of that file left out.%s\n' % (a.src.replace('\\', '/'), ', '.join(sorted(keep)),
                                                                    ('\n// Data addresses as N&B\'s: ' + ', '.join(a.addr)) if a.addr else ''))
    for d in a.define:
        head += '#define %s\n' % d
    if a.wrap:
        out = 'namespace banjo::hand {\n\n' + out.replace('#pragma once\n', '') + '\n}  // namespace banjo::hand\n'
    out = out.replace('#pragma once\n', '#pragma once\n' + head, 1) if '#pragma once\n' in out else '#pragma once\n' + head + out
    if a.undef_own:
        names = list(dict.fromkeys(re.findall(r'^\s*#\s*define\s+([A-Za-z_]\w*)', out, re.M)))
        # Not undefined: the SDK's own macros (REX_*), and a fallback the header gives only when the macro is not there
        # yet (`#ifndef NAME` / `#define NAME`): it may be the tree's own (PGR3's maths header and REX_FNEG_FUSED: its
        # #undef took the SDK's macro from every copy compiled after it). Those its --define set are its own.
        own = {d.split('(')[0].split()[0] for d in a.define}
        guarded = set(re.findall(r'^\s*#\s*ifndef\s+([A-Za-z_]\w*)\s*\n\s*#\s*define\s+\1\b', out, re.M))
        names = [n for n in names if not n.startswith('REX_') and (n not in guarded or n in own)]
        out = out.rstrip('\n') + '\n\n// The macros of this header, undefined: another game\'s header of the same form defines its own.\n' + \
            ''.join('#undef %s\n' % n for n in names)
    open(a.out, 'w', encoding='utf-8', newline='\n').write(out)
    print('banjo_lib_natives: %s: %d kept, %d left out -> %s' % (a.src, len(found), len(dropped), a.out))


if __name__ == '__main__':
    main()
