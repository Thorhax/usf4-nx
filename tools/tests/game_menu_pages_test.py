#!/usr/bin/env python3
"""Port 1865: the game menu's pages (app/src/game_menu_pages.h). Every row the menu makes (the keys are read from game_menu.cpp) has a page of its own
choosing, not the one a game's unknown rows get; every line of the key table is some row's; the texts are there in all twelve languages, no page of a
tab is named as another, the player's name takes its number; the driver's keys for the sticks are on the Sticks page. The header itself is compiled
(clang++ or g++ in PATH) and asked.
  python tools/tests/game_menu_pages_test.py"""
import os, re, subprocess, sys, tempfile, shutil

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SRC = os.path.join(ROOT, 'app', 'src')
read = lambda n: open(os.path.join(SRC, n), encoding='utf-8').read().replace('\r\n', '\n')
bad = []


def check(ok, what):
    if not ok:
        bad.append(what)
        print('FAIL:', what)


menu, pages = read('game_menu.cpp'), read('game_menu_pages.h')
body = menu[menu.index('MakeSettings('):]
body = body[:body.index('struct XboxButton {')]
keys = set(re.findall(r'\badd\(T_\w+, "([a-z0-9_]+)"', body)) | set(re.findall(r'\brow\([^"\n]*"([a-z0-9_]+)"', body)) | set(re.findall(r'(?:PutRow\(s|per_cent\()(?:, )?\w+\.\w+, "([a-z0-9_]+)"', body))
keys |= {'input_rumble_strength', 'msaa_level_handheld', 'msaa_level_docked', 'banjo_renut_smaa_handheld', 'banjo_renut_smaa_docked'}  # (made of parts)
keys |= {'input_%s_stick_%s' % (s, n) for s in ('left', 'right') for n in ('deadzone', 'anti_deadzone', 'outer_deadzone', 'curve')}
check(len(keys) > 30, 'the rows are found in game_menu.cpp (%d)' % len(keys))
check('x.page = PageOfKey(x.key);' in menu, 'every Settings row gets its page')

code = r'''
#include <cstdio>
#include <cstring>
#include <string>
#include "game_menu_pages.h"
using namespace blur;
static_assert(PageOfKey("a_games_own_key") == kPageGame && PageOfKey("menu") == kPageGame && PageOfKey("") == kPageGame);
static_assert(PageOfKey("frame_cap") == kPageResolution && PageOfKey("frame_caps") == kPageGame);
static_assert(PageOfKey("input_right_stick_throttle") == kPageSticks && PageOfKey("input_left_stick_deadzone") == kPageSticks);
static_assert(PageOfKey("menu_color") == kPageMenu && PageOfKey("input_menu_combo") == kPageMenu && PageOfKey("language") == kPageGeneral);
// Port 2078: upscaling with the resolution, System in one page; the names a game's own rows may use stand for these.
static_assert(kPageUpscaling == kPageResolution && kPageGeneral == kPageSystem && kPageMenu == kPageSystem && kPageAntiAliasing == kPageResolution + 1);
static_assert(PageOfKey("banjo_renut_upscale_filter") == kPageResolution && PageOfKey("renut_mako_sharpness") == kPageResolution);
static_assert(PageOfKey("language") == PageOfKey("menu_color") && TabOfPage(kPageSystem) == kTabSystem && TabOfPage(kPageSystem + 1) == kTabAchievements);
int main(int argc, char **argv) {
  for (int i = 1; i < argc; ++i) std::printf("key %s %d\n", argv[i], int(PageOfKey(argv[i])));
  for (const KeyPage &k : kKeyPages) std::printf("line %.*s %d\n", int(k.key.size()), k.key.data(), int(k.page));
  int last = -1, tabs = 0;
  for (int p = 0; p < kMenuPages; ++p) { if (TabOfPage(p) != last) { if (TabOfPage(p) != last + 1) return 1; last = TabOfPage(p); ++tabs; } std::printf("page %d %d %d\n", p, int(TabOfPage(p)), int(IsPlayerPage(p))); }
  if (tabs != kMenuTabs) return 2;
  for (int l = 0; l < kMenuLanguages; ++l) {
    const PagesText &t = kPagesText[l];
    const char *const all[] = {t.graphics, t.controls, t.game, t.system, t.resolution, t.anti_aliasing, t.frame_generation, t.player, t.rumble, t.all, t.unlocked, t.locked, t.none, t.help, t.keys};
    static_assert(sizeof(all) / sizeof(all[0]) == sizeof(PagesText) / sizeof(char *));
    for (const char *s : all) if (!s || !*s) return 3;
    for (const char *s : all) { const char *at = std::strchr(s, '%'); if ((s == t.player) != (at != nullptr)) return 4; if (at && (at[1] != 'd' || std::strchr(at + 1, '%'))) return 5; if (std::strlen(s) > 60 && s != t.help && s != t.keys) return 6; }
    const char *const tabs_[] = {t.graphics, t.controls, t.game, t.system, kMenuTextTable[l][T_TAB_ACHIEVEMENTS]};
    for (int a = 0; a < 5; ++a) for (int b = 0; b < a; ++b) if (!std::strcmp(tabs_[a], tabs_[b])) return 7;
    const char *const graphics[] = {t.resolution, t.anti_aliasing, t.frame_generation};
    for (int a = 0; a < 3; ++a) for (int b = 0; b < a; ++b) if (!std::strcmp(graphics[a], graphics[b])) return 8;
    if (!std::strcmp(t.all, t.unlocked) || !std::strcmp(t.unlocked, t.locked)) return 9;
  }
  return 0;
}
'''
cc = shutil.which('clang++') or shutil.which('g++')
if not cc:
    sys.exit('game_menu_pages_test: no compiler in PATH')
with tempfile.TemporaryDirectory() as d:
    src, exe = os.path.join(d, 'p.cpp'), os.path.join(d, 'p.exe')
    open(src, 'w', encoding='utf-8').write(code)
    subprocess.run([cc, '-std=c++20', '-Wall', '-Wextra', '-Werror', '-I', SRC, src, '-o', exe], check=True)
    r = subprocess.run([exe] + sorted(keys), capture_output=True, text=True)
check(r.returncode == 0, 'the texts and the order of the pages (exit %d)' % r.returncode)
lines = [l.split() for l in r.stdout.splitlines()]
game = int(re.search(r'\bpage (\d+) 2 0', r.stdout)[1])
page_of = {l[1]: int(l[2]) for l in lines if l[0] == 'key'}
for k in sorted(keys):
    check(page_of.get(k, game) != game, k + ' has a page')
# (ssasr_brightness and the like are rows where the build has their key: named by the menu all the same)
for l in lines:
    if l[0] == 'line':
        name = l[1].rstrip('*')
        check(any(k.startswith(name) if l[1].endswith('*') else k == name for k in keys) or name in ('renut_fsr3_', 'banjo_renut_display_height_'), 'a row for the line ' + l[1])
# What a review found (28 December 2026): a tab chosen by L / R, by touch or at the opening shows a page that has rows; the achievements' places are taken in
# the list that is drawn; TAA's rows are not left alone when a game takes away those that choose it.
check(menu.count('SettlePage();') == 3 and re.search(r'if \(tab_ != before_tab\) \{\s*list_open_ = false;\s*SettlePage\(\);', menu) and
      re.search(r'tab_ = i;\s*list_open_ = false;\s*SettlePage\(\);', menu), 'no tab is left on a page without rows')
drawn = menu[menu.index('void GameMenuDialog::DrawAchievements('):]
drawn = drawn[:drawn.index('\n}\n')]
check(drawn.count('ListAchievements()') == 1 and 'AchievementRowsOf(*manager, list, Page())' in drawn, 'one list of the achievements a frame')
check(menu.index('KeyListed(hidden, x.key)') < menu.index('std::erase_if(s, of("renut_taa_"));') and 'std::none_of(s.begin(), s.end(), of("renut_aa_"))' in menu, "TAA's rows go with its choice")
check(all('banjo_renut_dynamic_' in pages and x in pages for x in ('banjo_renut_display_height_*',)), "games' own rows of the resolution")
check(all(p in pages for p in ('kPagePlayer1', 'kPagePlayer4')), 'a page a player')
# Port 2078: a tab with one page shows no list: not drawn, no row -1 to stand on, and the rows get its room.
check('PagesOf(tab_).size() < 2 ? 0 : -1' in menu and 'std::clamp(row, first, first + count - 1)' in menu and 'no_bar + list + footer - footer_here' in menu and
      re.search(r'if \(no_bar == 0\.0f\)\s*DrawPageBar\(width\);', menu), 'a tab with one page has no list on top')
def step(row, down, rows, first):  # the up and down of the menu, as written there
    count = max(1, rows - first)
    return (min(max(row, first), first + count - 1) - first + (1 if down else count - 1)) % count + first
for rows in range(1, 9):
    for first in (-1, 0):
        at, seen = first, []
        for _ in range(rows - first):
            seen.append(at); at = step(at, True, rows, first)
        check(at == first and seen == list(range(first, rows)) and all(step(step(r, True, rows, first), False, rows, first) == r for r in seen), 'every row in turn (%d, %d)' % (rows, first))
print('game_menu_pages_test: %d rows, %s' % (len(keys), 'FAIL' if bad else 'ok'))
sys.exit(1 if bad else 0)
