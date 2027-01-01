"""Port 1970: the developer's windows (debug overlay, console, SDK settings, profiler, Renut's log) stay shut unless a toml asks for them,
the player's (game menu, achievements, controls, FPS counter) open as ever, and nothing of either kind shows at the start."""
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
bad = 0


def check(ok, what):
    global bad
    if not ok:
        bad += 1
        print('FAIL:', what)


def default(text, name):
    m = re.search(r'REXCVAR_DEFINE_BOOL\(\s*%s\s*,\s*(true|false)\s*,' % name, text)
    return m and m[1]


binds = {}
for part in ('sdk/src', 'app/src'):
    for path in (ROOT / part).rglob('*'):
        if path.suffix not in ('.cpp', '.h', '.inl'):
            continue
        text = path.read_text(encoding='utf-8', errors='replace')
        if 'RegisterBind("' not in text:
            continue
        for m in re.finditer(r'^[^/\n]*\bRegisterBind\("(\w+)", "([^"]*)"', text, flags=re.M):
            depth, i = 0, text.index('(', m.start())
            for i in range(i, len(text)):  # (to the call's closing bracket; no string here has one of its own but in pairs)
                depth += (text[i] == '(') - (text[i] == ')')
                if not depth:
                    break
            binds[m[1]] = 'BindOpens::kDeveloper' in text[m.start():i]
developer = {'bind_debug_overlay', 'bind_console', 'bind_settings', 'bind_profiler', 'bind_renut_log_overlay'}
player = {'bind_achievements', 'bind_game_menu', 'bind_game_menu_row', 'bind_fps_overlay', 'bind_mnk_controls'}
check({n for n, d in binds.items() if d} == developer, "the developer's windows: %s" % sorted(n for n, d in binds.items() if d))
check({n for n, d in binds.items() if not d} == player, "the player's: %s (a new window belongs in one of the two lists)" % sorted(n for n, d in binds.items() if not d))

keys = (ROOT / 'sdk/src/ui/keybinds.cpp').read_text(encoding='utf-8')
check(default(keys, 'developer_windows') == 'false', 'developer_windows is off by default')
event = keys[keys.index('bool ProcessKeyEvent('):]
gate = event.index('entry.opens == BindOpens::kDeveloper && !DeveloperWindowsOn()')
check(gate < event.index('entry.callback();') and 'continue;' in event[gate:event.index('entry.callback();')], 'the key of a window that stays shut goes on to the game')
switch = (ROOT / 'sdk/src/input/switch/switch_input_driver.cpp').read_text(encoding='utf-8')
check(default(switch, 'input_lr_dpad_menus') == 'false' and default(switch, 'input_lr_zl_ab_lap') == 'false', "the Switch's own shortcuts are off by default")
profiler = (ROOT / 'app/src/profiler/profiler.cpp').read_text(encoding='utf-8')
check(default(profiler, 'banjo_show_profiler') == 'false' and default(profiler, 'banjo_show_fps') == 'false', 'no window at the start')
log = (ROOT / 'app/src/renut_engine/overlays/renut_logging_overlay.h').read_text(encoding='utf-8')
check(re.search(r'bool\s+visible_\s*(=\s*false|\{\s*(false)?\s*\})', log), "Renut's log is shut at the start")
print('developer_windows_test:', 'ok' if not bad else 'FAIL')
sys.exit(bad != 0)
