#!/usr/bin/env python3
"""Port 1570: the game menu's Rumble strength. The rows' texts and steps against the key, the letters in the menu's font tables; then
rumble_menu_test.cpp: the real sdk/src/input/input_system.cpp with pads made there (a changed strength, the test buzz, the menu closed, a pad lost).
  python tools/tests/rumble_menu_test.py   (clang++ in the PATH)"""
import os, re, subprocess, sys, tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
read = lambda *p: open(os.path.join(ROOT, *p), encoding='utf-8').read().replace('\r\n', '\n')
bad = []


def check(ok, what):
    if not ok:
        bad.append(what)
        print('FAIL:', what)


# ---- The texts and the row ----
texts, menu, system = read('app', 'src', 'game_menu_rumble.h'), read('app', 'src', 'game_menu.cpp'), read('sdk', 'src', 'input', 'input_system.cpp')
STRING = r'"(?:[^"\\]|\\.)*"(?:\s*"(?:[^"\\]|\\.)*")*'
body = texts[texts.index('kRumbleText[kMenuLanguages] = {'):]
rows = [re.findall(STRING, r) for r in re.split(r'\n    \{(?=")', body)[1:]]
check(len(rows) == 12 and all(len(r) == 2 and all(len(t) > 4 for t in r) for r in rows), 'two texts in each of the 12 languages')
check(len({r[0] for r in rows}) == 12, 'every language has a name of its own')
check(all('100 %' in r[1] and '0 %' in r[1] for r in rows), 'each help says what 100 % and 0 % are')
key = re.search(r'REXCVAR_DEFINE_INT32\(input_rumble_intensity, (\d+),.*?\.range\((\d+), (\d+)\);', system, re.S)
check(key and key.groups() == ('100', '0', '100'), "the key: 100 by default, 0 to 100")
step = re.search(r'kRumbleStep = (\d+), kRumbleChoices = 100 / kRumbleStep \+ 1;', texts)
check(step and 100 % int(step[1]) == 0, 'the steps end at 100')
check('kRumbleStrengthKey[] = "input_rumble_intensity"' in texts, "the row's key")
at = menu.index('add(T_RUMBLE, "input_rumble"')
row = menu.find('PutRow(s, rt.label, kRumbleStrengthKey, std::move(strengths), kRumbleChoices - 1, rt.help).no_wrap = true;')
check(0 < row - at < 900 and 'add(' not in menu[at + 4:row], 'the row stands under Rumble, stops at its ends, 100 % is its default (no line in the file)')
fonts = menu[menu.index('void AddGameMenuFonts('):menu.index('GameMenuDialog::GameMenuDialog(')]
check('kRumbleText[lang].label' in fonts and 'kRumbleText[lang].help' in fonts, "its letters are in the menu's font")
check(menu.count('SetMenuOpen(true)') == 1 and menu.count('SetMenuOpen(false)') == 1 and menu.count('TestRumble()') == 1, 'the menu says when it opens, closes and changes the strength')
driver = read('sdk', 'src', 'input', 'switch', 'switch_input_driver.cpp')
check('slot.vibration_sent = test_ms == 0;' in driver, "after a test the Switch driver sends the game's value whatever it is")

# ---- The program ----
DRIVERS = {'mnk/mnk_input_driver.h': ('mnk', 'MnkInputDriver'), 'nop/nop_input_driver.h': ('nop', 'NopInputDriver'),
           'sdl/sdl_input_driver.h': ('sdl', 'SDLInputDriver'), 'xinput/xinput_input_driver.h': ('xinput', 'XinputInputDriver')}
STUB = '''#pragma once
#include <rex/input/input_driver.h>
namespace rex::input::%s {
struct %s final : InputDriver {
  %s(rex::ui::Window* w, size_t z) : InputDriver(w, z) {}
  X_STATUS Setup() override { return X_STATUS_SUCCESS; }
  void EnumerateDevices(std::vector<DeviceInfo>&) override {}
  X_RESULT GetDeviceState(DeviceId, X_INPUT_STATE*) override { return X_ERROR_DEVICE_NOT_CONNECTED; }
  X_RESULT GetDeviceCapabilities(DeviceId, uint32_t, X_INPUT_CAPABILITIES*) override { return X_ERROR_DEVICE_NOT_CONNECTED; }
  X_RESULT SetDeviceVibration(DeviceId, X_INPUT_VIBRATION*) override { return X_ERROR_DEVICE_NOT_CONNECTED; }
  X_RESULT GetDeviceKeystroke(DeviceId, uint32_t, X_INPUT_KEYSTROKE*) override { return X_ERROR_EMPTY; }
};
}
'''
with tempfile.TemporaryDirectory() as tmp:
    for name, (space, cls) in DRIVERS.items():
        path = os.path.join(tmp, 'rex/input', name)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        open(path, 'w').write(STUB % (space, cls, cls))
    os.makedirs(os.path.join(tmp, 'rex'), exist_ok=True)
    open(os.path.join(tmp, 'rex/logging.h'), 'w').write('#pragma once\n#include <rex/types.h>\n' + ''.join(
        '#define REXLOG_%s(...) ((void)0)\n' % l for l in ('TRACE', 'DEBUG', 'INFO', 'WARN', 'ERROR')))
    exe = os.path.join(tmp, 't.exe')
    inc = [x for d in ('sdk/include', 'sdk/thirdparty/fmt/include', 'sdk/thirdparty/utfcpp/source', 'sdk/thirdparty/simde')
           for x in ('-I', os.path.join(ROOT, d))]
    r = subprocess.run(['clang++', '-std=c++23', '-O1', '-w', '-static', '-DFMT_HEADER_ONLY', '-DNOMINMAX', '-DREX_CVAR_TABLE=0', '-fno-access-control', '-I', tmp, *inc,
                        *[os.path.join(ROOT, p) for p in ('tools/tests/rumble_menu_test.cpp', 'sdk/src/input/state_merge.cpp',
                                                          'sdk/src/input/device_assignment.cpp')], '-o', exe], capture_output=True, text=True)
    if r.returncode:
        check(False, 'the program does not build:\n' + r.stderr[:4000])
    else:
        r = subprocess.run([exe], capture_output=True, text=True)
        print(r.stdout.strip())
        check(r.returncode == 0, 'the program')
print('rumble_menu_test:', 'FAIL' if bad else 'ok')
sys.exit(1 if bad else 0)
