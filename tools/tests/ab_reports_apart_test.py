#!/usr/bin/env python3
"""Port 1590: the in-run A/B's halves hold no report. The real functions of banjo_renut_tuning.cpp (Stats, StatsGameFrame, StatsRenderThreadFrame,
StatsGpuFrame, HalfLine and what they call) are compiled for this PC with a clock and thread times of the test's own: a game at 60 frames a second whose
10 s report takes 170 ms of the game thread, a render thread that waits for it, its middle frame 1.1 ms with a part off and 1.0 with it on, and dearer
frames for 0.2 s after a report and after each change of halves. The "[renut A/B]"
lines must say exactly that, with the key off they must not (as before), and the tools that read the lines must still find their places.

    python tools/tests/ab_reports_apart_test.py
"""
import importlib.util
import os
import re
import shutil
import subprocess
import sys
import tempfile

BASE = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..')
GPU = os.path.join(BASE, 'app', 'src', 'renut_engine', 'gpu')
bad = 0


def check(what, ok):
    global bad
    print('%s %s' % ('ok   ' if ok else 'FAIL ', what))
    bad += not ok


def read(*p):
    return open(os.path.join(*p), encoding='utf-8').read()


t = read(GPU, 'banjo_renut_tuning.cpp')


def body(start, upto=None):
    """From 'start' to the closing brace of its block, or to 'upto'."""
    assert t.count(start) == 1, (t.count(start), start)
    i = t.index(start)
    if upto:
        return t[i:t.index(upto, i)]
    j = t.index('{', i + len(start.rstrip('{ \n')))
    n, k = 0, j
    while True:
        n += {'{': 1, '}': -1}.get(t[k], 0)
        k += 1
        if not n:
            return t[i:k] + '\n'


REAL = '\n'.join([
    body('struct Stats {\n', 'rex::MadeAtStart<Stats> g_stats;'), 'Stats g_stats;\n',
    body('constexpr uint32_t kBusyFrames'  , 'double TakeMiddleBusyLocked('), body('double TakeMiddleBusyLocked(int half) {'),
    body('constexpr std::chrono::milliseconds kAbSettle', 'bool AbReportsApart() {'), body('bool AbReportsApart() {'),
    body('[[gnu::cold, gnu::noinline]] void ReadAbTargets('), body('[[gnu::cold, gnu::noinline]] std::array<Stats::Half, 2> &AbHalvesLocked('),
    body('int AbTargetLocked() {'), body('inline int OnHalfLocked() {'),
    body('[[gnu::cold, gnu::noinline]] static void BeginHalfLocked('), 'static void WriteStatsReportLocked(TimePoint now, double since, int target);\n',
    'static bool StatsNotRead() { return false; }\n',  # (port 1696: an A/B run is read)
    body('void StatsGameFrame(std::chrono::steady_clock::time_point now) {'), body('[[gnu::cold, gnu::noinline]] static std::string HalfLine('),
    body('[[gnu::cold, gnu::noinline]] static void NoteAbFrameLocked('), body('void StatsRenderThreadFrame(double busy_ms) {'),
    body('void StatsGpuFrame(double ms) {')])
REAL = REAL.replace('std::chrono::steady_clock', 'Clk')
# the report's A/B part, as it stands in the report
REPORT = body("  if (target && !AbTargets().empty()) {\n", '  ReportNvk();')

CODE = r'''
#include <algorithm>
#include <array>
#include <chrono>
#include <cstdint>
#include <cstdio>
#include <mutex>
#include <string>
#include <vector>
#include <cstdarg>
struct Clk {
  using duration = std::chrono::nanoseconds; using rep = duration::rep; using period = duration::period;
  using time_point = std::chrono::time_point<Clk>; static constexpr bool is_steady = true;
  static inline int64_t t = 1000000000; static time_point now() { return time_point(duration(t)); }
};
using TimePoint = Clk::time_point;
namespace fmt {  // the few forms the lines use: {:.Nf}
template <class... A> std::string format(const char *f, A... a) {
  double v[] = {double(a)..., 0.0}; int n = 0; std::string out;
  for (; *f; ++f) {
    if (*f == '{') { char b[64]; std::snprintf(b, sizeof b, "%.*f", f[3] - '0', v[n++]); out += b; while (*f != '}') ++f; } else out += *f;
  }
  return out;
}
}  // namespace fmt
static std::string g_log; static std::string Str(const char *s) { return s; } static std::string Str(const std::string &s) { return s; }
static std::string Str(int v) { return std::to_string(v); }
template <class... A> void Log(const char *f, A... a) {
  std::string v[] = {Str(a)...}; int n = 0; g_log += "[2026-12-27 10:00:" + std::string("00.000] [info] [core] [t1] ");
  for (; *f; ++f) if (*f == '{') { g_log += v[n++]; ++f; } else g_log += *f;
  g_log += '\n';
}
#define REXLOG_INFO(...) Log(__VA_ARGS__)
#define REXLOG_WARN(...) Log("WARN " __VA_ARGS__)
static std::string g_text;
#define banjo_renut_ab_targets g_text
constexpr int kAbLast = 999999;
static double g_ab_seconds = 4; static int g_report = 10, g_single = 0; static bool g_apart = true;
#define banjo_renut_ab_s g_ab_seconds
#define prototype_report_seconds g_report
#define banjo_renut_ab_target g_single
#define renut_ab_reports_apart g_apart
#define REXCVAR_GET(x) (x)
static std::vector<int> g_list; static const std::vector<int> &AbTargets() { return g_list; } static bool AbBalanceOn() { return true; }
static const char *AbName(int) { return "a part"; }
static uint64_t g_cpu, g_main, g_stage, g_render, g_ab_draws; static bool g_on_render_thread;
static double ProcessCpuMs() { return double(g_cpu) / 19200.0; }
static uint64_t MainThreadTicks() { return g_on_render_thread ? g_render : g_main; } static uint64_t StageThreadTicks() { return g_stage; }
static uint64_t g_first; static uint64_t FirstThreadTicks() { return g_first; }
static bool g_workload_on = false; static constexpr bool g_no_nvk = true; static void HandWorkloadFrame() {} static void ControlNvkLocked() {}
namespace renut::gpu { static void SteadyFoldLocked() {} }  // port 1600 (render/draw.cpp): the steady draws' counts
static uint32_t AbFrames() { return 0; } constexpr uint32_t kAbSettleFrames = 2;  // tt_ab_frames 0: halves by seconds, as tested here
static bool g_on_now = true; static int g_target_now = 0; static void AbApply(int target, bool on) { g_target_now = target; g_on_now = on; }
''' + REAL + r'''
static int g_reports = 0, g_reports_in_a_half = 0;
static void WriteStatsReportLocked(TimePoint now, double since, int target) {
  ++g_reports;
  if (target && (g_stats.halves[0].game_frames || g_stats.halves[1].game_frames)) ++g_reports_in_a_half;
  (void)since;
''' + REPORT + r'''
  Clk::t += 170000000; g_main += 19200 * 8; g_cpu += 19200 * 8; g_first += 19200 * 60;   // the report: 170 ms, 8 of them the game thread's own work
  g_stats.total = {}; g_stats.last_report = now;
}
static uint64_t Ms(double ms) { return uint64_t(ms * 19200.0); }
int main(int argc, char **argv) {
  g_apart = argv[1][0] == '1'; if (argv[1][1] == ':') g_ab_seconds = std::atof(argv[1] + 2); const int seconds = std::atoi(argv[2]);
  for (int i = 3; i < argc; ++i) if (argv[i][0] != '-') g_text += (i > 3 ? "," : "") + std::string(argv[i]); else g_single = -std::atoi(argv[i]);
  ReadAbTargets(g_list);
  const int64_t end = Clk::t + int64_t(seconds) * 1000000000; int64_t vsync = Clk::t; double waited = 0; int frame = 0;
  while (Clk::t < end) {
    ++frame;
    static bool was_on = true; static int was_target = 0, was_reports = 0; static int64_t upset_until = 0;   // dear frames after a change
    if (g_on_now != was_on || g_target_now != was_target || g_reports != was_reports) upset_until = Clk::t + 200000000;
    was_on = g_on_now; was_target = g_target_now; was_reports = g_reports;
    const double upset = Clk::t < upset_until ? 3.0 : 0.0;
    const double help = g_target_now == 700 && g_on_now ? 0.1 : 0.0;   // only 700 does anything
    g_main += Ms(2.0 - help + upset); g_stage += Ms(0.35); g_first += Ms(2.4 + upset - (g_target_now == 701 && g_on_now ? 0.05 : 0.0)); g_cpu += Ms(8.0 - help + upset);
    const int64_t before = Clk::t; StatsGameFrame(Clk::now()); const double report = double(Clk::t - before) / 1e6;
    // the render thread's frame: its work, and (as the old count did) what it waited for the report's mutex; one frame in 100 waits 9 ms more
    const double work = 1.1 - help + upset + (frame % 3 == 1 ? 0.4 : frame % 3 == 2 ? -0.1 : 0.0); g_render += Ms(work); g_ab_draws += 120; g_on_render_thread = true;
    StatsRenderThreadFrame(work + (g_apart ? 0.0 : waited) + (frame % 100 == 50 ? 9.0 : 0.0)); StatsGpuFrame(8.0 + upset); g_on_render_thread = false;
    waited = report;
    vsync += 16666667; while (vsync < Clk::t) vsync += 16666667; Clk::t = vsync;
  }
  std::fputs(g_log.c_str(), stdout); std::printf("reports %d in a half %d\n", g_reports, g_reports_in_a_half);
}
'''.replace('#include <cstdarg>', '#include <cstdarg>\n#include <cstdlib>')

cxx = next((c for c in ('C:/devkitPro/msys2/clang64/bin/clang++.exe', shutil.which('clang++'), shutil.which('g++')) if c and os.path.isfile(c)), None)
if not cxx:
    print('no host compiler: only the sources are looked at')
else:
    env = dict(os.environ, PATH=os.path.dirname(cxx) + os.pathsep + os.environ['PATH'])
    with tempfile.TemporaryDirectory() as d:
        open(os.path.join(d, 'a.cpp'), 'w', encoding='utf-8').write(CODE.replace('#include <cstdarg>', '#include <cstdarg>\n#include <cstdlib>'))
        exe = os.path.join(d, 'a.exe')
        p = subprocess.run([cxx, '-std=c++20', '-O1', '-w', '-static', '-o', exe, os.path.join(d, 'a.cpp')], capture_output=True, text=True, env=env)
        check('the functions compile with a clock of the test', p.returncode == 0)
        if p.returncode:
            print(p.stderr[:3000])
            sys.exit(1)
        run = lambda *a: subprocess.run([exe] + [str(x) for x in a], capture_output=True, text=True, env=env).stdout
        num = lambda half, what: float(re.search(what, half)[1])
        LINE = re.compile(r'\[renut A/B\] a part \(target (\d+)[^)]*\): on (.*?); off (.*)')
        WHAT = {'fps': r'([\d.]+) fps', 'render': r'render thread ([\d.]+) ms a frame', 'all': r'CPU ([\d.]+) ms a frame \(all', 'main': r'main thread ([\d.]+) ms',
                'stage': r'stage thread ([\d.]+) ms', 'middle': r'middle frame ([\d.]+) ms', 'own': r'own CPU ([\d.]+) ms', 'gpu': r'GPU ([\d.]+) ms',
                'draws': r'([\d.]+) draws a frame'}
        out = run(1, 400, 700, 701)
        pairs = [(int(m[1]), m[2], m[3]) for m in LINE.finditer(out)]
        check('both targets are reported, about as often as before (%d pairs in 400 s)' % len(pairs), len(pairs) >= 42 and {p[0] for p in pairs} == {700, 701})
        m = re.search(r'reports (\d+) in a half (\d+)', out)
        check('no report falls into a half (%s reports)' % m[1], int(m[1]) >= 20 and m[2] == '0')
        want = {'fps': 60, 'all': 8.0, 'main': 2.0, 'stage': .35, 'middle': 1.1, 'own': 1.2, 'gpu': 8.0, 'draws': 120}
        worst = {k: max(abs(num(h, WHAT[k]) - (v - (0.1 if tgt == 700 and on and k in ('all', 'main', 'middle', 'own') else 0)))
                        for tgt, a, b in pairs for on, h in ((1, a), (0, b))) for k, v in want.items()}
        for k, limit in (('fps', .3), ('all', .003), ('main', .003), ('stage', .003), ('middle', .0011), ('own', .003), ('gpu', .0005), ('draws', .5)):
            check('%-6s of every half as it was made (at most %.4f off)' % (k, worst[k]), worst[k] <= limit)
        f = max(abs(num(h, r'Main XThread ([\d.]+) ms') - (2.4 - (.05 if tgt == 701 and on else 0))) for tgt, a, b in pairs for on, h in ((1, a), (0, b)))
        check("port 1593: the game's first thread has its own column (at most %.4f off)" % f, f <= .003)
        check('and the other says whose it is', all('ms a frame (the thread that calls Swap)' in h for tgt, a, b in pairs for h in (a, b)))
        w = max(abs(num(h, WHAT['render']) - (1.29 - (.1 if tgt == 700 and on else 0))) for tgt, a, b in pairs for on, h in ((1, a), (0, b)))
        check("render's mean holds its own long frames and nothing else (at most %.3f off)" % w, w <= .03)
        old = [(int(m[1]), m[2], m[3]) for m in LINE.finditer(run(0, 400, 700, 701))]
        jump = [abs(num(a, WHAT['render']) - num(b, WHAT['render'])) for tgt, a, b in old if tgt == 701]
        check('with the key off the report is in the halves as before (render jumps by %.2f ms)' % max(jump), max(jump) > .5)
        f = [num(h, r'Main XThread ([\d.]+) ms') for tgt, x, y in old[1:] for h in (x, y)]
        check('with the key off each half still has its own time of the first thread (%.2f to %.2f ms)' % (min(f), max(f)), 2.3 < min(f) and max(f) < 3.0)
        far = run(1, 300, 1199, 700, 2 ** 32 + 705, 1000000, 999999)
        got = [(int(m[1]), num(m[3], WHAT['middle']) - num(m[2], WHAT['middle'])) for m in LINE.finditer(far)]
        check('port 1553: targets of any number are measured, each in its own halves (%d pairs)' % len(got),
              {g[0] for g in got} == {1199, 700, 999999} and all(abs(d - (.1 if n == 700 else 0)) < .002 for n, d in got))
        short = [int(m[1]) for m in LINE.finditer(run('1:1', 12, 1199, 700, 999999))]
        check('three targets of one second halves are all in the first report', short == [1199, 700, 999999])
        check('and what is no target is said', far.count('WARN') == 2 and 'past the last one (999999) is left out' in far)
        one = [(m[2], m[3]) for m in LINE.finditer(run(1, 200, -700))]
        check('a single target (banjo_renut_ab_target): the same (%d lines)' % len(one),
              len(one) >= 8 and all(abs(num(b, WHAT['middle']) - num(a, WHAT['middle']) - .1) < .002 and abs(num(b, WHAT['main']) - num(a, WHAT['main']) - .1) < .01 for a, b in one))
        plain = run(1, 100)
        check('no target: a report every 10 s, no A/B line', re.search(r'reports (\d+)', plain)[1] in ('9', '10') and 'A/B' not in plain)
        # the tools that read the lines
        line = next(l for l in out.splitlines() if 'renut A/B' in l)
        spec = importlib.util.spec_from_file_location('ab_halves', os.path.join(BASE, 'tools', 'ab_halves.py'))
        ab = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(ab)
        check('tools/ab_halves.py reads the line, its draws too', bool(m := ab.LINE.search(line)) and m.groups().count('120') == 2)
        old_line = ("[2026-12-27 15:17:36.557] [info] [core] [t1] [renut A/B] x (target 656, banjo_renut_ab_targets): on 58.00 fps, render thread 1.95 ms a frame, GPU 8.11 ms a frame "
                    "(4 s), CPU 8.4 ms a frame (all threads), 120 draws a frame, render thread 16.23 us a draw; off 60.00 fps, render thread 1.15 ms a frame, GPU 8.08 ms a frame (4 s)")
        check('and a line of an older build', bool(ab.LINE.search(old_line)))
        for tool in ('ab_sum.py', 'renut_ab_pairs.py', 'summarise_console_log.py'):
            src = read(BASE, 'tools', tool)
            env2 = {}
            name = {'ab_sum.py': 'pat', 'renut_ab_pairs.py': 'HALF', 'summarise_console_log.py': 'RE_AB'}[tool]
            i = src.index('\n' + name + ' = ') + 1
            exec('import re\n' + src[i:re.compile(r"'\)\n").search(src, i).end()], env2)
            text = next(l for l in run(1, 60, -700).splitlines() if 'A/B' in l) if tool.startswith('summ') else line
            check('tools/%s finds its places' % tool, bool(env2[name].search(text)))

rt, gp = read(GPU, 'backend', 'render_thread.cpp'), read(GPU, 'backend', 'gpu_profile.cpp')
q = rt[rt.index('uint64_t QueueFrame('):]
q = q[:q.index('KickCopiesWait')]
check("the render thread's frame: what the counting takes is taken off the next frame's work",
      re.search(r'const Clock::duration so_far = Clock::now\(\) - g_item_start;.*?g_busy = -so_far;\s*const Clock::time_point counted_until = g_item_start \+ so_far;\s*'
                r'frame_stats::OnRenderThreadFrame\(busy_ms\);.*?g_waited = Clock::now\(\) - counted_until;', q, re.S) is not None and 'g_waited = {}' not in q)
check("the GPU profile's lines are no work of the render thread", re.search(r'\{\s*const render_thread::WaitScope lines\([^)]*\);[^\n]*\n\s*Report\(\);\s*\}', gp) is not None)
s = t[t.index('uint64_t FirstThreadTicks() {'):]
s = s[:s.index('\n}\n')]
check('port 1553: no table goes by the number of a target', re.search(r'by_target|\[1024\]\[2\]', t) is None and '.range(0, kAbLast);' in t and 'constexpr int kAbLast = 999999;' in t)
check('it is found by the name the kernel gives it, and left out where it swaps itself',
      'strncmp(threads[i].name, "Main XThread", 12) == 0' in s and re.search(r'handle == os::switch_cpu_profiler::CurrentThreadHandle\(\) \? 0 :', s) is not None and
      'set_name("Main XThread")' in read(BASE, 'sdk', 'src', 'system', 'kernel_state.cpp'))
check('the log writer thread is on where the log may be turned on', all(re.search(r'^log_file_writer = true$', read(BASE, 'app', n), re.M)
                                                                       for n in os.listdir(os.path.join(BASE, 'app')) if n.endswith('_switch_defaults.toml')))
print('ALL OK' if not bad else '%d BAD' % bad)
sys.exit(bool(bad))
