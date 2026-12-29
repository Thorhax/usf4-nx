#!/usr/bin/env python3
"""The slots of rex/latched_switch.h (port 459) start at "not read yet": 0 for LatchedFlag, INT64_MIN for LatchedInt. A flag's
slot that starts at -1 answers false for ever, whatever the key says, and nothing else shows it (found in five new uses
on 2026-12-26, port 1177). Every use whose slot is declared in the same file is checked."""
import os, re, sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
bad, seen = [], 0
for top in ('app/src', 'sdk/src', 'sdk/include'):
    for folder, _, names in os.walk(os.path.join(ROOT, top)):
        for name in names:
            if not name.endswith(('.cpp', '.h', '.inc')) or name == 'latched_switch.h':
                continue
            path = os.path.join(folder, name)
            text = open(path, encoding='utf-8', errors='replace').read()
            if 'LatchedFlag(' not in text and 'LatchedInt(' not in text:
                continue
            for m in re.finditer(r'\bLatched(Flag|Int)\(\s*([A-Za-z_]\w*)\s*,', text):
                kind, slot = m.group(1), m.group(2)
                decls = [d for d in re.finditer(r'atomic<\s*(?:std::)?(\w+)\s*>\s*%s\s*(\{[^;{}]*\}|=[^;,]*|\([^;()]*(?:\(\))?\))?\s*[;,]' % re.escape(slot), text)
                         if d.start() < m.start()] or \
                    list(re.finditer(r'atomic<\s*(?:std::)?(\w+)\s*>\s*%s\s*(\{[^;{}]*\}|=[^;,]*|\([^;()]*(?:\(\))?\))?\s*[;,]' % re.escape(slot), text))
                if not decls:
                    continue
                seen += 1
                init = re.sub(r'[{}=()\s]', '', decls[-1].group(2) or '')
                ok = init in ('', '0') if kind == 'Flag' else 'INT64_MIN' in init or 'min' in init
                if not ok:
                    bad.append('%s:%d: %s starts at %s' % (os.path.relpath(path, ROOT), text.count('\n', 0, m.start()) + 1, slot, init or 'nothing'))
for b in bad:
    print('FAIL', b)
print('%d uses checked, %d wrong' % (seen, len(bad)))
sys.exit(1 if bad or not seen else 0)
