#!/usr/bin/env python3
"""Port 1496: spdlog on the Switch holds only the pattern flags our patterns use (RENUT_SPDLOG_USED_FLAGS_ONLY,
spdlog/pattern_formatter-inl.h). This reads every pattern of the sources and fails when one uses a flag that is left out, or
padding, or when a pattern is set from something that is no literal and not on the list below.
Run: python tools/tests/log_pattern_flags_test.py"""
import os, re, sys
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SPD = os.path.join(ROOT, 'sdk/thirdparty/spdlog/include/spdlog/pattern_formatter-inl.h')
text = open(SPD, encoding='utf-8').read()
body = text[text.index('::handle_flag_('):text.index('::handle_padspec_(')]
kept, on = set(), True
for line in body.splitlines():
    if line.startswith('#ifndef RENUT_SPDLOG_USED_FLAGS_ONLY'): on = False
    elif line.startswith('#e'): on = True
    elif on: kept.update(re.findall(r"case \(?'(.)'\)?:", line))
bad = [] if len(kept) >= 10 else ['the list of flags was not found']

def look(pattern, where):
    for flag in re.findall(r'%(.)', pattern):
        if flag not in kept: bad.append('%s: "%s" uses %%%s, which the Switch build leaves out' % (where, pattern, flag))

FROM = {'config.console_pattern', 'config.file_pattern', 'pattern'}  # LogConfig's (their literals are found below), SetConsolePattern's
found = 0
for top in ('sdk/src', 'sdk/include', 'app/src'):
    for folder, _, files in os.walk(os.path.join(ROOT, top)):
        for name in files:
            if not name.endswith(('.cpp', '.h', '.inc')): continue
            path = os.path.join(folder, name); where = os.path.relpath(path, ROOT).replace('\\', '/')
            t = open(path, encoding='utf-8', errors='replace').read()
            if 'attern' not in t: continue
            for m in re.finditer(r'(?:console_pattern|file_pattern)\s*=\s*([^;]*);', t):
                found += 1
                q = re.fullmatch(r'"([^"]*)"', m[1].strip())
                if q: look(q[1], where)
                else: bad.append('%s: a pattern that is no literal: %s' % (where, m[1]))
            for m in re.finditer(r'(?:\bset_pattern|SetConsolePattern|SetFilePattern)\(([^()]*)\)', t):
                a = m[1].strip(); q = re.match(r'"([^"]*)"', a)
                if q: found += 1; look(q[1], where)
                elif a not in FROM and not a.startswith('const std::string&'): bad.append('%s: a pattern that is no literal: %s' % (where, a))
            if 'pattern_formatter' in t: bad.append('%s: makes a pattern_formatter itself' % where)
if found < 3: bad.append('only %d patterns found' % found)
print('\n'.join('FAIL: ' + b for b in bad) or 'log_pattern_flags_test: %d patterns, flags kept: %s: ok' % (found, ' '.join(sorted(kept))))
sys.exit(bool(bad))
