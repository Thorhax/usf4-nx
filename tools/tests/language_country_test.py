#!/usr/bin/env python3
"""Port 1226: rex/system/language_country.h against the tables it has to fit: the country ids of xam_locale.cpp, libnx's language
numbers, and xam_user.cpp's map from them to the Xbox 360's languages.
  python tools/tests/language_country_test.py"""
import os
import re
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
CLANG = 'C:/devkitPro/msys2/clang64/bin/clang++.exe'
SET_H = 'C:/devkitPro/libnx/include/switch/services/set.h'
bad = []


def check(name, ok, seen=''):
    print('%-78s %s' % (name, 'ok' if ok else 'WRONG %s' % (seen,)))
    if not ok:
        bad.append(name)


def text(*path):
    return open(os.path.join(ROOT, *path), encoding='utf-8').read()


def table(source, function):
    body = source[source.index(function):]
    body = body[body.index('table[][3] = {') + 14:]
    return [m.group(1) for m in re.finditer(r'u"(\w\w)?"', body[:body.index('};')])]  # (port 1479: u"" is none)


locale, user = text('sdk', 'src', 'kernel', 'xam', 'xam_locale.cpp'), text('sdk', 'src', 'kernel', 'xam', 'xam_user.cpp')
countries = table(locale, 'xeXamGetCountryString(uint8_t id) {')
body = user[user.index('kFromSwitch[] = {'):]
languages = [int(x) for x in re.findall(r'^\s*(\d+),\s*// \w+', body[:body.index('};')], re.M)]
with tempfile.TemporaryDirectory() as tmp:
    with open(os.path.join(tmp, 't.cpp'), 'w') as f:
        f.write('''#include <rex/system/language_country.h>
#include <cstdio>
#include <cstdlib>
int main(int n, char **v) {
  for (int l = 0; l < 20; ++l) std::printf("%u ", rex::system::CountryOfLanguage(l));
  for (int s = 1; s < n; ++s) std::printf("%u ", rex::system::CountryOfSwitchLanguage(s - 1, std::atoi(v[s])));
  std::printf("%u", rex::system::CountryOfSwitchLanguage(-1, 5));
}''')
    exe = os.path.join(tmp, 't.exe')
    subprocess.run([CLANG, '-std=c++20', '-static', '-I', os.path.join(ROOT, 'sdk', 'include'), os.path.join(tmp, 't.cpp'), '-o', exe], check=True)
    out = [int(x) for x in subprocess.run([exe, *map(str, languages)], capture_output=True, text=True, check=True).stdout.split()]
by_language = [countries[c] for c in out[:20]]
check('by language', by_language[:13] == ['US', 'US', 'JP', 'DE', 'FR', 'ES', 'IT', 'KR', 'TW', 'PT', 'CN', 'PL', 'RU'] and
      set(by_language[13:]) == {'US'}, by_language)
switch = [countries[c] for c in out[20:-1]]
want = {'JA': 'JP', 'ENUS': 'US', 'FR': 'FR', 'DE': 'DE', 'IT': 'IT', 'ES': 'ES', 'ZHCN': 'CN', 'KO': 'KR', 'NL': 'NL', 'PT': 'PT', 'RU': 'RU', 'ZHTW': 'TW',
        'ENGB': 'GB', 'FRCA': 'CA', 'ES419': 'MX', 'ZHHANS': 'CN', 'ZHHANT': 'TW', 'PTBR': 'BR'}
if os.path.isfile(SET_H):
    names = {int(n): name for name, n in re.findall(r'SetLanguage_(\w+)\s*=\s*(\d+)', open(SET_H, encoding='utf-8').read())}
    check('by the console\'s setting', len(switch) == 18 and all(switch[n] == want[names[n]] for n in range(18)), switch)
else:
    check('by the console\'s setting (without libnx\'s header)', switch == list(want.values()), switch)
check('no console setting: the language\'s', countries[out[-1]] == 'ES')
check('both places that answer the country ask the one function', 'EffectiveCountry()' in locale and
      'EffectiveCountry()' in text('sdk', 'src', 'kernel', 'xboxkrnl', 'xboxkrnl_xconfig.cpp'))
print('language_country_test: %s' % ('WRONG: ' + ', '.join(bad) if bad else 'all ok'))
sys.exit(1 if bad else 0)
