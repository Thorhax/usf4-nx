#!/usr/bin/env python3
"""tabletennis-nx (2026-12-27): puts a finished native on every list it has to be on. After it: tools/post_codegen.py over a raw tree.

  python -I tools/native_bench/enlist.py ID[=exact] "what it is" [ID[=exact] "what it is" ...]      (exact: r3, f1, ... if it returns something)

natives/tt_native_list.h and tt_native_all.h (its one body), hot/hand.txt (`<ID> inexact [exact=...]`), hot/localized.txt (its copy; its line
in localized_bulk.txt goes, as that list leaves hand.txt's functions out).
"""
import os
import re
import sys

HOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', 'app', 'src', 'cpu', 'hot')


def edit(name, change):
    path = os.path.join(HOT, name)
    raw = open(path, 'rb').read()
    crlf = b'\r\n' in raw
    text = raw.decode('utf-8').replace('\r\n', '\n')
    new = change(text)
    if new == text:
        return False
    with open(path + '.tmp', 'wb') as f:
        f.write((new.replace('\n', '\r\n') if crlf else new).encode('utf-8'))
    os.replace(path + '.tmp', path)
    return True


def main():
    args = sys.argv[1:]
    if not args or len(args) % 2:
        sys.exit(__doc__)
    for spec, what in zip(args[::2], args[1::2]):
        ident, _, exact = spec.partition('=')
        if not re.fullmatch('[0-9A-F]{8}', ident):
            sys.exit(f'not an address: {ident}')
        header = open(os.path.join(HOT, 'natives', f'n_{ident}.h'), encoding='utf-8').read()
        if 'not written yet' in header:
            sys.exit(f'n_{ident}.h is still a stub')

        def the_list(t):
            if f'X({ident})' in t:
                return t
            return t.rstrip('\n') + f'         \\\n  X({ident})\n'

        def includes(t):
            line = f'#include "cpu/hot/natives/n_{ident}.h"\n'
            return t if line in t else t.rstrip('\n') + '\n' + line

        def hand(t):
            if re.search(rf'(?m)^{ident}\b', t):
                return t
            line = f'{ident} inexact{" exact=" + exact if exact else ""}   # {what}\n'
            at = t.index('# >>> katamari SDK natives')
            return t[:at] + line + t[at:]

        def localized(t):
            return t if re.search(rf'(?m)^{ident}\b', t) else t.rstrip('\n') + f'\n{ident} a hand-written native (hand.txt): {what}\n'

        done = [n for n, f in (('natives/tt_native_list.h', the_list), ('natives/tt_native_all.h', includes), ('hand.txt', hand),
                               ('localized.txt', localized), ('localized_bulk.txt', lambda t: re.sub(rf'(?m)^{ident}\b.*\n', '', t))) if edit(n, f)]
        print(ident, 'changed:', ', '.join(done) or 'nothing')


main()
