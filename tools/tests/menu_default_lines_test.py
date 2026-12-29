"""Port 1951 (2026-12-28; svr2007-nx 1.1.0's fault, in general form): a row of the game menu at its default writes no line into the player's
toml. That is right only when the next start has this choice without the line: the port's built-in settings (applied before the
player's file), or the key's own default, may say something else, and then the setting was back after a restart. The menu's own text
(FindChoice, CurrentRaw, HeldWithoutLine) and the real settings code (sdk/src/core/cvar.cpp) are run: each choice of each row is
saved as the menu does and read again as a start does.

  python tools/tests/menu_default_lines_test.py
"""
import os, pathlib, re, shutil, subprocess, sys, tempfile

ROOT = pathlib.Path(__file__).resolve().parents[2]
s = (ROOT / 'app/src/game_menu.cpp').read_text(encoding='utf-8')
save = re.search(r'if \((!s\.always_in_file && [^\n]*)\)\n\s*e\.remove = true;', s).group(1)
body = s[s.index('int FindChoice('):s.index('const ImGuiKey kGamepadKeys[]')]
stick = s[s.index('bool IsStickKey('):s.index('const char* XboxButtonName(')]
app = (ROOT / 'sdk/src/ui/rex_app.cpp').read_text(encoding='utf-8')
assert app.index('LoadConfigString(built_in') < app.index('LoadConfig(config_path_)')
MAIN = r"""
#include <cmath>
#include <cstdio>
#include <cstdlib>
#include <fstream>
#include <string>
#include <string_view>
#include <vector>
#include <rex/cvar.h>
#include <rex/platform/env.h>
std::optional<std::string> rex::platform::env::get(std::string_view) { return {}; }
REXCVAR_DEFINE_BOOL(row_on, true, "T", "");
REXCVAR_DEFINE_BOOL(row_built_in_off, true, "T", "");
REXCVAR_DEFINE_BOOL(row_key_off, false, "T", "");
REXCVAR_DEFINE_DOUBLE(input_left_stick_deadzone, 0.0, "T", "");
REXCVAR_DEFINE_DOUBLE(input_right_stick_deadzone, 0, "T", "");
REXCVAR_DEFINE_DOUBLE(renut_mako_sharpness, 0.8, "T", "");
REXCVAR_DEFINE_STRING(input_p1_a, "", "T", "");
REXCVAR_DEFINE_STRING(input_p2_a, "", "T", "");
REXCVAR_DEFINE_INT32(renut_lsfg_max_height, 720, "T", "");
REXCVAR_DEFINE_INT32(renut_lsfg_height_docked, 0, "T", "");
static const char kBuiltIn[] = "row_built_in_off = false\ninput_left_stick_deadzone = 0.06\nunknown_key = 5\n[input_p2]\na = \"B\"\n";
static int BlurFrameCapNow() { return 60; }
struct Choice { std::string raw, toml; };
struct Setting {
  std::string key;
  std::vector<Choice> choices;
  int default_choice = 0, value = 0;
  bool always_in_file = false;
};
namespace rex::string { static int compare_case(const char* a, const char* b) { return _stricmp(a, b); } }
static std::string Hundredths(int v) { char t[16]; std::snprintf(t, sizeof(t), "%d.%02d", v / 100, v % 100); return t; }
@STICK@
@BODY@
int main(int, char** v) {
  rex::cvar::LoadConfigString(kBuiltIn, "built-in defaults");
  const std::vector<Choice> on_off = {{"true", "true"}, {"false", "false"}};
  const std::vector<Choice> zone = {{"0.00", "0.00"}, {"0.05", "0.05"}, {"0.06", "0.06"}};
  const std::vector<Choice> button = {{"", "\"\""}, {"A", "\"A\""}, {"B", "\"B\""}};
  std::vector<Setting> rows = {{"row_on", on_off},
                               {"row_built_in_off", on_off},
                               {"row_key_off", on_off},
                               {"input_left_stick_deadzone", zone},
                               {"input_right_stick_deadzone", zone},
                               {"renut_mako_sharpness", {{"0.8", "0.8"}, {"0.9", "0.9"}}},
                               {"input_p1_a", button},
                               {"input_p2_a", button},
                               {"renut_lsfg_height_docked", {{"720", "720"}, {"1080", "1080"}}}};
  const std::string needed = "row_built_in_off row_key_off input_left_stick_deadzone input_p2_a ";  // a line though at the row's default
  std::string got;
  int wrong = 0;
  for (Setting& s : rows)
    for (int c = 0; c < int(s.choices.size()); ++c) {
      s.value = c;
      const bool remove = @SAVE@;
      if (remove && c != s.default_choice) ++wrong;
      if (!remove && c == s.default_choice) got += s.key + " ";
      // The next start: the keys at their own defaults, the built-in settings, then the player's file.
      rex::cvar::SetFlagByName(s.key, rex::cvar::GetFlagInfo(s.key)->default_value);
      const std::string built_in = rex::cvar::ValueWithoutConfigFile(s.key);
      rex::cvar::SetFlagByName(s.key, remove ? built_in : s.choices[size_t(c)].raw);
      if (FindChoice(s, CurrentRaw(s)) != c) ++wrong, std::printf("WRONG %s: choice %d is '%s' after a restart\n", s.key.c_str(), c, CurrentRaw(s).c_str());
    }
  if (got != needed) ++wrong, std::printf("WRONG lines at the default: %s\n", got.c_str());
  // The player's file is no built-in value; a key nobody knows has none.
  std::ofstream(v[1]) << "row_on = false\n";
  rex::cvar::LoadConfig(v[1]);
  if (rex::cvar::ValueWithoutConfigFile("row_on") != "true" || !rex::cvar::ValueWithoutConfigFile("nobody").empty()) ++wrong, std::printf("WRONG values\n");
  std::printf("menu_default_lines_test: %s\n", wrong ? "FAILED" : "ok");
  return wrong != 0;
}
"""
LOGGING = '#pragma once\n#include <string>\n' + ''.join('#define REXLOG_%s(...) ((void)0)\n' % x for x in ('DEBUG', 'INFO', 'WARN', 'ERROR'))


def main():
    env = dict(os.environ, PATH='C:/devkitPro/msys2/clang64/bin' + os.pathsep + os.environ['PATH'])
    with tempfile.TemporaryDirectory() as t:
        t = pathlib.Path(t)
        (t / 'rex').mkdir()
        (t / 'rex/logging.h').write_text(LOGGING)
        (t / 't.cpp').write_text(MAIN.replace('@STICK@', stick).replace('@BODY@', body).replace('@SAVE@', save), encoding='utf-8')
        third = ROOT / 'sdk/thirdparty'
        r = subprocess.run([shutil.which('clang++', path=env['PATH']) or 'clang++', '-std=c++23', '-O0', '-static', '-fno-char8_t', '-I', str(t), '-I', str(ROOT / 'sdk/include'), '-I', str(third / 'tomlplusplus/include'),
                            '-I', str(third / 'cli11/include'), '-I', str(third / 'CLI11/include'), '-I', str(third / 'fmt/include'), '-DFMT_HEADER_ONLY',
                            str(t / 't.cpp'), str(ROOT / 'sdk/src/core/cvar.cpp'), str(ROOT / 'sdk/src/core/cold_sort.cpp'), '-o', str(t / 't.exe')],
                           env=env, capture_output=True, text=True)
        if r.returncode:
            print(r.stdout[-3000:] + r.stderr[-6000:])
            return 1
        r = subprocess.run([str(t / 't.exe'), str(t / 'player.toml')], env=env, capture_output=True, text=True)
        print((r.stdout + r.stderr).strip())
        return r.returncode


if __name__ == '__main__':
    sys.exit(main())
