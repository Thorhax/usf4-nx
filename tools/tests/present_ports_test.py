"""Ports 1110-1124 (2026-12-26): what the host tests of their rules cannot see, the places the rules are called from.

    python tools/tests/present_ports_test.py

The rules themselves: swapchain_rules_test.cpp, dequeue_retry_test.py, lsfg_rules_test.cpp, lsfg_status_test.cpp,
lsfg_prepare_test.cpp, frame_schedule_test.cpp, minus_hold_test.cpp."""
import os
import re
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def read(rel):
    with open(os.path.join(ROOT, rel), encoding='utf-8') as f:
        return f.read()


def body(text, head):
    """The text of the function whose definition begins with head (at any indent), to the brace that closes it."""
    at = text.index(head)
    depth = 0
    for i in range(text.index('{', at), len(text)):
        depth += {'{': 1, '}': -1}.get(text[i], 0)
        if not depth:
            return text[at:i]
    raise AssertionError(head)


BACKEND = 'app/src/renut_engine/gpu/backend/'
PLUME = 'app/thirdparty/plume/'


class Wiring(unittest.TestCase):
    def before(self, text, first, second):
        self.assertIn(first, text)
        self.assertIn(second, text)
        self.assertLess(text.index(first), text.index(second), f'{first!r} comes before {second!r}')

    def test_defaults(self):
        keys = {
            ('app/src/renut_engine/gpu/banjo_renut_tuning.cpp', 'switch_dequeue_retry'): 'true',
            (BACKEND + 'lsfg_present.cpp', 'renut_lsfg_interval_fix'): 'true',
            (BACKEND + 'lsfg_present.cpp', 'renut_lsfg_usual_present'): 'true',
            (BACKEND + 'lsfg_present.cpp', 'renut_lsfg_skip_overlay_presents'): 'false',
            (BACKEND + 'lsfg_present.cpp', 'renut_lsfg_present_cores'): '0',
            (BACKEND + 'lsfg_present.cpp', 'renut_lsfg_prepare_on_console'): 'true',
            ('app/src/renut_engine/display_sync.cpp', 'display_sync_catch_up_ms'): '0',
            ('app/src/renut_engine/gpu/banjo_renut_deko3d.cpp', 'renut_deko3d_swapchain_one_block'): 'true',
            ('sdk/src/input/switch/switch_input_driver.cpp', 'input_minus_hold_ms'): '0',
            ('app/src/game_menu.cpp', 'game_menu_jump_row'): '""',
        }
        for (path, key), default in keys.items():
            self.assertRegex(read(path), r'REXCVAR_DEFINE_\w+\(' + key + ', ' + re.escape(default) + ',', key)

    def test_1110_the_window_after_the_swap_chain(self):
        t = body(read(PLUME + 'plume_deko3d_commands.cpp'), 'void Deko3DSwapChain::destroy() {')
        self.before(t, 'dkSwapchainDestroy(swapchain);', 'window->format = kWindowFormatNotSet;')

    def test_1113_lsfg_leaves_the_swap_chain_as_it_was(self):
        t = read(BACKEND + 'present.cpp')
        rebuild = body(t, 'void RebuildSwapChain(VideoState &s) {')
        self.before(rebuild, 'record::Drain();', 'lsfg_present::Drain();')
        pause = body(t, 'extern "C" void RexSwitchKeyboardPausePresentation(bool paused) {')
        self.before(pause, 'lsfg_present::Drain();', 'RexSwitchPerfPresentQuiesce(window);')

    def test_1116_lsfg_ends_before_the_device(self):
        t = read(BACKEND + 'video.cpp')
        self.assertEqual(t.count('lsfg_present::Shutdown();'), 1)
        stop = body(read(BACKEND + 'lsfg_present.cpp'), 'void Shutdown() {')
        self.assertIn('lsfg_console_cache::Stop();', stop)

    def test_1119_the_stopping_compiler_leaves_nobody_waiting(self):
        t = read(PLUME + 'plume_deko3d.cpp')
        self.assertIn('constexpr unsigned kStockUamFlags = 0xCF000000u;', t)
        self.assertEqual(t.count('failQueuedLocked();'), 1)
        self.assertRegex(t, r'!compilerReady && compileCallers == 0')
        # A caller counts itself in once and out once, in each of the two ways in.
        self.assertEqual(t.count('compileCallers++'), 2)
        self.assertEqual(t.count('--compileCallers == 0 && compileStop'), 2)

    def test_1120_the_build_with_and_without(self):
        cmake = read('app/CMakeLists.txt')
        at = cmake.index('option(BANJO_LSFG_PREPARE')
        block = cmake[at:cmake.index('endif()', at)]
        for name in ('lsfg_dxbc.cpp', 'lsfg_prepare.cpp', 'lsfg_translate.cpp', 'lsfg_console_cache.cpp', 'spirv_glsl.cpp',
                     'RENUT_LSFG_PREPARE=1'):
            self.assertIn(name, block)
        self.assertNotIn('compile_options', block)
        present = read(BACKEND + 'lsfg_present.cpp')
        outside = re.sub(r'#if defined\(RENUT_LSFG_PREPARE\)\n.*?#endif\n', '', present, flags=re.S)
        for name in ('lsfg_console_cache', 'PrepareOnConsole', 'g_ready', 'renut_lsfg_prepare_on_console'):
            self.assertNotIn(name, outside, 'only where the console path is built')
        for name in ('spirv.hpp', 'spirv_glsl.cpp', 'spirv_parser.cpp', 'LICENSE', 'LICENSE-MIT.txt', 'README-renut.md'):
            self.assertTrue(os.path.isfile(os.path.join(ROOT, 'app/thirdparty/spirv-cross', name)), name)

    def test_1121_one_schedule(self):
        t = body(read('app/src/renut_engine/display_sync.cpp'), 'uint64_t NextRelease(')
        self.before(t, 'REXCVAR_GET(display_sync_catch_up_ms); catch_up > 0', 'g_schedule.Reset();')
        self.before(t, 'g_schedule.Reset();', 'if (previous && now >= previous + frame)')

    def test_1123_together_or_each(self):
        t = body(read(PLUME + 'plume_deko3d_commands.cpp'), 'bool Deko3DSwapChain::resize() {')
        self.before(t, 'makeIsolatedBlock(', 'shared ? shared : device->makeBlock(')
        self.assertIn('if (!shared)\n                blocks.push_back(block);', t)
        self.assertIn('dkImageInitialize(&t->image, &t->layout, block, shared ? i * step : 0);', t)

    def test_1124_after_the_menu_buttons(self):
        t = read('sdk/src/input/switch/switch_input_driver.cpp')
        self.before(t, 'ApplyComboAlso(slot.combo_also', 'ApplyMinusHold(slot.minus_hold')
        self.before(t, 'ApplyMinusHold(slot.minus_hold', 'X_INPUT_GAMEPAD gamepad{};')


if __name__ == '__main__':
    unittest.main()
