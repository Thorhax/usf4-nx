#!/usr/bin/env python3
"""Ports 1291 and 2079: the hand natives' keys as constants of the build. app/cmake/natives_fixed.cmake is run (cmake -P) on small settings files and
sources: the base's own list, a list of another name and over 32 keys, a game's own natives with one key and a list of addresses. What it defines is
compiled with app/src/cpu/hot/natives_fixed.h, and every native's answer is held against a plain reading of the same files in Python. The base's real
source and settings file are read too. Then the ways out: no list, the enhancements off, a key without a definition.
  python tools/tests/natives_fixed_test.py"""
import glob, os, re, shutil, subprocess, sys, tempfile
from concurrent.futures import ThreadPoolExecutor

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
APP = os.path.join(ROOT, 'app')
MODULE = os.path.join(APP, 'cmake', 'natives_fixed.cmake').replace('\\', '/')
HOT = os.path.join(APP, 'src', 'cpu', 'hot')
cmake, cc = shutil.which('cmake'), shutil.which('clang++') or shutil.which('g++')
if not cmake or not cc:
    sys.exit('natives_fixed_test: cmake and a compiler are needed in PATH')
bad = []


def check(ok, what):
    if not ok:
        bad.append(what)
        print('FAIL:', what)


def configure(d, toml, source):
    """What the module says of these two texts: (exit code, definitions, message)."""
    for name, text in (('t.toml', toml), ('s.cpp', source), ('run.cmake', 'include("%s")\nrenut_natives_fixed("${CMAKE_CURRENT_LIST_DIR}/t.toml" "${CMAKE_CURRENT_LIST_DIR}/s.cpp" d s)\n'
                                                     'foreach(x IN LISTS d)\n  message("DEF ${x}")\nendforeach()\nmessage("SAYS ${s}")\n' % MODULE)):
        open(os.path.join(d, name), 'w', encoding='utf-8', newline='').write(text)
    r = subprocess.run([cmake, '-P', os.path.join(d, 'run.cmake')], capture_output=True, text=True)
    return r.returncode, re.findall(r'^DEF (.*)$', r.stderr, re.M), r.stderr


def plain(toml, source, own):
    """The answers by a plain reading: the settings file in front of its first table, else the key's default."""
    top = re.split(r'^[ \t]*\[', toml.replace('\r', ''), maxsplit=1, flags=re.M)[0]

    def value(kind, key, pattern):
        m = re.search(r'^[ \t]*%s[ \t]*=[ \t]*%s' % (key, pattern), top, re.M) or re.search(r'REXCVAR_DEFINE_%s\(%s,\s*%s' % (kind, key, pattern), source)
        return m[1]
    keys = re.findall(r'"([a-z0-9_]+)"', re.search(r'kKeys\[\w+\] = \{([^}]*)\}', source)[1])
    on = [value('BOOL', k, '(true|false)') == 'true' for k in keys]
    if own:
        game = re.search(r'REXCVAR_DEFINE_STRING\((\w+)_hand_off,', source)[1]
        every, off = value('BOOL', game + '_hand_natives', '(true|false)') == 'true', value('STRING', game + '_hand_off', '"([^"]*)"').upper()
        on += [every and '%08X' % a not in off for a in own]
    return on


def answers(d, definitions, keyed, own):
    """The header's own answers, and that each is a constant (a static_assert a native)."""
    code = '#include <cstdio>\n#include "natives_fixed.h"\n'
    code += 'constexpr uint32_t kGame[] = {%s};\n' % ', '.join('0x%08Xu' % a for a in own or [0])
    code += 'constexpr auto kOn = banjo::hand::FixedAnswers<%d>(%d, std::span<const uint32_t>(kGame, %d));\n' % (keyed + len(own), keyed, len(own))
    code += 'template <unsigned K> constexpr bool kConstant = kOn[K] || true;\n'
    code += ''.join('static_assert(kConstant<%d>);\n' % k for k in range(keyed + len(own)))
    code += 'int main() { for (bool b : kOn) std::putchar(b ? \'1\' : \'0\'); }\n'
    src, exe = os.path.join(d, 'a.cpp'), os.path.join(d, 'a.exe')
    open(src, 'w').write(code)
    r = subprocess.run([cc, '-std=c++20', '-Wall', '-Wextra', '-Werror', '-I', HOT] + ['-D' + x for x in definitions] + [src, '-o', exe], capture_output=True, text=True)
    if r.returncode:
        return r.stderr[:600]
    return [c == '1' for c in subprocess.run([exe], capture_output=True, text=True).stdout]


def source_of(keys, off=(), name='kNatives', game='', game_on=True, game_off='', sdk=None):
    s = ''.join('REXCVAR_DEFINE_BOOL(%s,%s%s, "Group",\n    "text");\n' % (k, '\r\n    ' if i % 3 == 0 else ' ', 'false' if k in off else 'true') for i, k in enumerate(keys))
    if game:
        s += 'REXCVAR_DEFINE_BOOL(%s_hand_natives, %s, "G", "t");\nREXCVAR_DEFINE_STRING(%s_hand_off, "%s", "G", "t");\n' % (game, 'true' if game_on else 'false', game, game_off)
    if sdk is not None:
        s += 'REXCVAR_DEFINE_INT32(katamari_sdk_natives_off, %d, "G", "t");\n' % sdk
    return s + 'constexpr const char* kKeys[%s] = {%s};\n' % (name, ', '.join('"%s"' % k for k in keys))


K = lambda n: ['hand_key_%d' % i for i in range(n)]
OWN = [0x82000000 + 0x1234 * i for i in range(1, 60)]
cases = {
    'one key': ('', source_of(K(1)), []),
    'the settings file wins': ('hand_key_2 = false\nhand_key_5 = true\n', source_of(K(24), off=('hand_key_5', 'hand_key_7')), []),
    'a key behind a table is the table\'s': ('hand_key_1 = false\r\n[input_p1]\r\nhand_key_2 = false\r\n', source_of(K(24)), []),
    'a key that begins as another': ('hand_key_1 = false\n', source_of(K(16)), []),
    '32 keys': ('hand_key_31 = false\nhand_key_0 = false\n', source_of(K(32)), []),
    '33 keys': ('hand_key_32 = false\n', source_of(K(33)), []),
    '100 keys, another name': ('hand_key_31 = false\nhand_key_63 = false\nhand_key_64 = false\nhand_key_99 = false\n', source_of(K(100), name='kBaseNatives'), []),
    'a game\'s own, all on': ('', source_of(K(24), name='kBaseNatives', game='tabletennis'), OWN),
    'some of them off': ('some_hand_off = "%08x, %08X"\n' % (OWN[0], OWN[40]), source_of(K(24), name='kBaseNatives', game='some'), OWN),
    'off by the default': ('', source_of(K(24), game='some', game_off='%08X' % OWN[7]), OWN),
    'the file empties the list': ('some_hand_off = ""\n', source_of(K(24), game='some', game_off='%08X' % OWN[7]), OWN),
    'all of them off': ('some_hand_natives = false\n', source_of(K(24), game='some'), OWN),
    'all off by the default, on in the file': ('some_hand_natives = true\n', source_of(K(40), game='some', game_on=False), OWN),
}
real = glob.glob(os.path.join(APP, '*_switch_defaults.toml'))
if len(real) == 1:
    cases['this tree'] = tuple(open(p, encoding='utf-8', newline='').read() for p in (real[0], os.path.join(APP, 'src', 'cpu', 'banjo_hot_guest.cpp'))) + ([],)


def run(item):
    name, (toml, source, own) = item
    with tempfile.TemporaryDirectory() as d:
        code, definitions, says = configure(d, toml, source)
        if code or not definitions:
            return name, 'the configuration: ' + says[:400]
        want = plain(toml, source, own)
        got = answers(d, definitions, len(want) - len(own), own)
        return name, None if got == want else 'asked %s, got %s' % (want, got)


with ThreadPoolExecutor(6) as pool:
    for name, wrong in pool.map(run, cases.items()):
        check(wrong is None, '%s: %s' % (name, wrong))

with tempfile.TemporaryDirectory() as d:
    code, defs, says = configure(d, 'katamari_sdk_natives_off = 5\n', source_of(K(3), sdk=1))
    check(code == 0 and 'RENUT_NATIVES_SDK_FIXED_OFF=5u' in defs, "the settings file's SDK groups")
    code, defs, says = configure(d, '', source_of(K(3), sdk=1))
    check(code == 0 and 'RENUT_NATIVES_SDK_FIXED_OFF=1u' in defs, 'the default SDK groups')
    code, defs, says = configure(d, 'banjo_cpu_enhancements = false\n', source_of(K(3)))
    check(code == 0 and not defs and 'at run time' in says, 'the enhancements off: asked at run time')
    code, defs, says = configure(d, '', 'int main() {}\n')
    check(code == 0 and not defs and 'no list of keys' in says, 'no list: asked at run time, and said')
    code, defs, says = configure(d, '', source_of(K(3)).replace('REXCVAR_DEFINE_BOOL(hand_key_1,', 'REXCVAR_DEFINE_BOOL(other,'))
    check(code != 0 and 'no definition of hand_key_1' in says, 'a key without a definition stops the build')
    code, defs, says = configure(d, '', source_of(K(3), game='some').replace('some_hand_natives', 'some_natives'))
    check(code != 0 and 'without some_hand_natives' in says, "a list without the game's key stops the build")

read = lambda *p: open(os.path.join(APP, *p), encoding='utf-8').read().replace('\r\n', '\n')
native, guest = read('src', 'cpu', 'hot', 'banjo_hand_natives.h'), read('src', 'cpu', 'banjo_hot_guest.cpp')
check('return kFixedOn[which];' in native and 'FixedAnswers<kNatives>(kBaseNatives, kOwnAddresses)' in native, 'the natives ask the constants')
check(not re.search(r'kNames\[k\]|k < (::banjo::hand::)?kNatives; \+\+k\) row\(', guest), "no list of the base's read past its end")
print('natives_fixed_test: %d cases, %s' % (len(cases), 'FAIL' if bad else 'ok'))
sys.exit(1 if bad else 0)
