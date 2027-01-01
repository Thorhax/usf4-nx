#!/usr/bin/env python3
"""Port 983 (rr6-nx's and banjo-nx's syncs, 2026-12-19): the test toml tools/run_ryujinx.ps1 puts on the emulator's SD.
  - A key written after a [table] header belongs to that table: a test key appended below [input_p1] / [input_p2] is
    silently ignored and the run tests the defaults (a morning of Ridge Racer 6's tests). The input tables' own keys are
    the buttons (a, b, back, lb, start, ...: never an underscore), so a key with an underscore inside an [input_pN] table
    is a misplaced one: refused, with the keys named (exit 5). RENUT_EMU_TOML_CHECK=0: not checked.
  - renut_prefetch_selftest (on) reads where nothing is mapped at the first frame, and Ryujinx ends the program there
    ("Invalid memory access", the guest base + 0xFFE00000): a synced port's first emulator run looked like a crash. The
    toml gets `renut_prefetch_selftest = false` above its first table when it does not set the key itself.
    RENUT_EMU_PREFETCH_SELFTEST_OFF=0: left as the toml has it.
  python tools/emu_toml_check.py <test toml> <the toml to write>
"""
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from toml_keys import apply  # noqa: E402

TABLE = re.compile(r'^\s*\[([^\]]+)\]\s*(?:#.*)?$')
KEY = re.compile(r'^\s*([A-Za-z0-9_]+)\s*=')


def misplaced(text):
    """(table, key) of every key with an underscore inside an [input_pN] table."""
    out, table = [], None
    for line in text.split('\n'):
        m = TABLE.match(line)
        if m:
            table = m.group(1).strip()
            continue
        k = KEY.match(line)
        if k and table and re.fullmatch(r'input_p\d+', table) and '_' in k.group(1):
            out.append((table, k.group(1)))
    return out


def top_level_has(text, key):
    first = re.search(r'^\s*\[', text, re.M)
    return re.search(r'^\s*' + re.escape(key) + r'\s*=', text[:first.start() if first else len(text)], re.M) is not None


def prepare(text):
    if os.environ.get('RENUT_EMU_PREFETCH_SELFTEST_OFF', '1') != '0' and not top_level_has(text, 'renut_prefetch_selftest'):
        text = apply(text, {'renut_prefetch_selftest': 'false'})
    return text


def main():
    src, dst = sys.argv[1], sys.argv[2]
    text = open(src, encoding='utf-8-sig').read()  # port 1158 (Street12-NX): a BOM made the first key another key
    if os.environ.get('RENUT_EMU_TOML_CHECK', '1') != '0':
        bad = misplaced(text)
        if bad:
            print('emu_toml_check: keys inside an input table (after its [header], so the run would not see them): ' +
                  ', '.join('[%s] %s' % b for b in bad) + '. Put them above the first table (tools/make_emu_toml.py).')
            sys.exit(5)
    open(dst, 'w', encoding='utf-8', newline='\n').write(prepare(text))
    print('emu_toml_check: ok' + ('' if top_level_has(text, 'renut_prefetch_selftest') or
                                  os.environ.get('RENUT_EMU_PREFETCH_SELFTEST_OFF', '1') == '0'
                                  else ' (renut_prefetch_selftest = false added)'))


if __name__ == '__main__':
    main()
