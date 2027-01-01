#!/usr/bin/env python3
"""The redesign table's T14 (2026-12-17): the run-ahead helper's pieces (rex/runahead.h, sdk/src/core/runahead.cpp, the `run` rules of
tools/prefetch_ahead.py).

1. prefetch_ahead.load_rules takes `<address> run <step> <count> <skip> <mode> <offset> ...` and refuses a malformed one.
2. Its pch block has the run table (REX_PF_RUNS, rex_pf_run_) and the post macro behind RENUT_RUNAHEAD; its statement is in front of the load.
3. rex::runahead::Expand (host compile): a stride rule asks for the right lines, an array rule reads the entries and asks behind them,
   and skips what no guest object can be (a pointer outside 0xA0000000-0xFFCFFFFF, unaligned).
   The helper's form of it (a rule made ready once, port 1482) asks for the same lines in the same order, over 240,000 random posts.
   A rule's own last post (Asked, port 1510): two rules in one loop, posting in turn, ask for every entry once and leave none out that
   asking in full at every post would have asked for; old posts and posts of an A/B's off half do not count.
   The rests between two looks (Rest, port 1512) are longer only while no posts come, and an A/B's off half asks for what it says.
4. With the Switch's compiler (when present): the post is the trail write's four instructions (ldr, str post-index, and, str).
"""
import os, re, shutil, subprocess, sys, tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, 'tools'))
import prefetch_ahead as pa  # noqa: E402

GXX = os.environ.get('DEVKITA64_GXX') or 'C:/devkitPro/devkitA64/bin/aarch64-none-elf-g++.exe'
fails = []


def check(ok, what):
    if not ok:
        fails.append(what)
        print('FAIL:', what)


def rules_of(text):
    with tempfile.NamedTemporaryFile('w', suffix='.txt', delete=False) as f:
        f.write(text)
        name = f.name
    try:
        return pa.load_rules(name)
    finally:
        os.unlink(name)


def refused(text):
    try:
        rules_of(text)
    except SystemExit:
        return True
    return False


def main():
    r = rules_of('82268718 run 4 8 2 1 0 64\n822472A8 run 16 4 1 0 0\n')
    check(r.get(0x82268718) == [('run', [4, 8, 2, 1, 0, 64])], 'an array run parsed: %r' % r.get(0x82268718))
    check(r.get(0x822472A8) == [('run', [16, 4, 1, 0, 0])], 'a stride run parsed')
    check(refused('82268718 run 4 0 2 1 0\n'), 'count 0 refused')
    check(refused('82268718 run 4 8 2 2 0\n'), 'mode 2 refused')
    check(refused('82268718 run 4 65 2 1 0\n'), 'an array run of more than 64 entries refused')
    check(rules_of('82268718 run 1840 512 2 0 0\n').get(0x82268718) == [('run', [1840, 512, 2, 0, 0])], 'a stride run of 512 entries parsed (port 1510)')
    check(refused('82268718 run 1840 513 2 0 0\n'), 'and of 513 refused')
    check(refused('82268718 run 4 8 2 1\n'), 'no offset refused')
    check(refused('82268718 run 4 8 2 1 0\n82268718 run 8 8 2 1 0\n'), 'two runs at one address refused')
    blk = pa.block(r)
    check('#define REX_PF_RUNS' in blk and 'REX_PF_RUN_AT(0x82268718u, 4, 8, 2, 1, 0, 64)' in blk, 'the run table in the pch')
    check('consteval u32 rex_pf_run_(u32 at)' in blk, 'the rule numbers in the pch')
    check('#if defined(RENUT_RUNAHEAD) && defined(__SWITCH__) && defined(__aarch64__)' in blk, 'the post behind RENUT_RUNAHEAD')
    check(blk.count('#define REX_PF_RUN(ea, site, ...) ((void)0)') == 2, 'nothing without RENUT_RUNAHEAD or the prefetch rules')
    st = pa.statement('run', [4, 8, 2, 1, 0, 64], 'r3', '(u32)(r11.u32 + 8)', 0x82268718)
    check(st == '\tREX_PF_RUN((u32)(r11.u32 + 8), 0x82268718u, 4, 8, 2, 1, 0, 64);', 'the statement: %r' % st)
    check('run' in pa.IN_FRONT, 'in front of the load')
    # (port 1510) a run that steps over objects goes to any plain load, one that reads pointers to a 32-bit one only; twice the same, and back
    raw = 'DEFINE_REX_FUNC(sub_82000000) {\n\t// lbz r11,128(r11)\n\tr11.u64 = REX_LOAD_D_U8(r11.u32, 128);\n}\n'
    for mode, there in ((0, 1), (1, 0)):
        rules = rules_of('82000000 run 328 8 48 %d 0 -64\n' % mode)
        got = pa.one(raw, rules, set(), False)
        check(got.count('\tREX_PF_RUN(r11.u32 + 128, 0x82000000u, 328, 8, 48, %d, 0, -64);\n\tr11.u64 = REX_LOAD_D_U8' % mode) == there and ('REX_PF_RUN' in got) == there, 'mode %d at a byte load: %r' % (mode, got))
        check(pa.one(got, rules, set(), False) == got, 'twice the same')
        check(pa.one(got, {}, set(), True) == raw, 'restored')

    host = os.environ.get('CXX') or shutil.which('clang++') or shutil.which('g++') or 'C:/devkitPro/msys2/clang64/bin/clang++.exe'
    with tempfile.TemporaryDirectory() as tmp:
        if host and (os.path.exists(host) or shutil.which(host)):
            src = os.path.join(tmp, 'e.cpp')
            open(src, 'w').write(r'''
#include <rex/runahead.h>
#include <algorithm>
#include <cstdio>
#include <map>
#include <random>
#include <vector>
using rex::runahead::Rule;
int main() {
  int bad = 0;
  Rule s; s.step = 16; s.count = 4; s.skip = 1; s.mode = 0; s.offsets = 2; s.off[0] = 0; s.off[1] = 72;
  std::vector<uint32_t> got;
  rex::runahead::Expand(s, 0x40001000u, [](uint32_t) { return 0u; }, [&](uint32_t a) { got.push_back(a); });
  // (0x40001040 is in 0x40001078's line, the ask just before it: one ask)
  const std::vector<uint32_t> want = {0x40001010u, 0x40001058u, 0x40001020u, 0x40001068u, 0x40001030u, 0x40001078u, 0x40001088u};
  if (got != want) { std::printf("stride: %zu asks\n", got.size()); ++bad; }
  std::map<uint32_t, uint32_t> mem = {{0x50000008u, 0xA1000000u}, {0x5000000Cu, 0x12345678u}, {0x50000010u, 0xA2000002u}, {0x50000014u, 0xA3000040u}};
  Rule a; a.step = 4; a.count = 4; a.skip = 2; a.mode = 1; a.offsets = 1; a.off[0] = 16;
  got.clear();
  rex::runahead::Expand(a, 0x50000000u, [&](uint32_t ea) { auto i = mem.find(ea); return i == mem.end() ? 0u : i->second; },
                        [&](uint32_t x) { got.push_back(x); });
  const std::vector<uint32_t> want2 = {0xA1000010u, 0xA3000050u};  // 0x12345678 (no view) and 0xA2000002 (unaligned) left out
  if (got != want2) { std::printf("array: %zu asks\n", got.size()); for (auto x : got) std::printf("  %08X\n", x); ++bad; }
  // 5. (port 1482) the helper's rule made ready once, against the plain way: skip and count changed by the keys at every post, the entries
  // asked for by the post before found with a 64-bit division, Expand. Random rules, posts, keys and memory; steps both ways, up to 2^31 - 1.
  std::mt19937 rng(1482);
  size_t posts = 0, partly = 0, asked = 0;
  for (int round = 0; round < 40000; ++round) {
    Rule u;
    const int kind = rng() % 8;
    u.step = kind == 0 ? int(rng()) : kind == 1 ? 0 : kind == 2 ? 4 : kind == 3 ? -4 : int(rng() % 200) - 100;
    if (kind == 4) u.step = rng() % 2 ? 0x7FFFFFFF : int(0x80000000u);
    u.count = uint16_t(rng() % 65), u.skip = uint16_t(rng() % 65), u.mode = uint8_t(rng() % 5 ? rng() % 2 : 2), u.offsets = uint8_t(rng() % 15);
    for (auto& o : u.off) o = int16_t(rng() % 3 ? rng() % 200 : rng());
    const int add = rng() % 2 ? 12 : int(rng() % 129) - 64, cap = rng() % 2 ? 0 : int(rng() % 65);
    const bool plain = rng() % 4 == 0;
    const uint32_t lo = rng() % 3 ? 0xA0000000u : rng(), hi = rng() % 3 ? 0xFFD00000u : rng() % 2 ? rng() : 0xFFFFFFFFu;
    const auto ready = rex::runahead::Prepare(u, add, cap, plain);
    const rex::runahead::Follow follow(lo, hi);
    const uint32_t salt = rng();
    const auto word = [&](uint32_t ea) {
      const uint32_t w = (ea ^ salt) * 0x9E3779B1u;
      return w % 7 == 0 ? 0u : w % 7 == 1 ? w : w % 7 == 2 ? lo + (w >> 24) : w % 7 == 3 ? hi - (w >> 24) : w & ~3u;
    };
    uint32_t last = rng(), ea = last;
    for (int p = 0; p < 6; ++p, ++posts) {
      Rule r = u;  // the plain way
      if (plain) r.mode = 0;
      r.skip = uint16_t(std::clamp(int(r.skip) + add, 0, 64));
      if (cap && r.count > cap) r.count = uint16_t(cap);
      uint32_t cut = 0;
      if (r.step != 0) {
        const int64_t d = int64_t(int32_t(ea - last));
        if (d % r.step == 0) {
          const int64_t m = d / r.step;
          if (m >= 0 && m < r.count) cut = uint32_t(r.count - m), r.skip = uint16_t(r.skip + r.count - m), r.count = uint16_t(m);
        }
      }
      std::vector<uint32_t> a1, a2, p1, p2;
      uint32_t found = 0;
      if (r.count)
        rex::runahead::Expand(r, ea, [&](uint32_t e) { const uint32_t v = word(e); p1.push_back(e); found += v >= lo && v < hi && !(v & 3); return v; },
                              [&](uint32_t x) { a1.push_back(x); }, lo, hi);
      const uint32_t before = rex::runahead::AskedBefore(ready, ea, last);
      const auto t = rex::runahead::ExpandReady(ready, ea, before, follow, [&](uint32_t e) { p2.push_back(e); return word(e); }, [&](uint32_t x) { a2.push_back(x); });
      if (a1 != a2 || p1 != p2 || before != cut || t.asks != a1.size() || t.peeks != p1.size() || t.found != found) ++bad;
      partly += cut != 0, asked += a1.size();
      last = ea;
      const int go = rng() % 6;
      ea += go == 0 ? rng() : go == 1 ? 0x80000000u : go == 2 ? 1u : uint32_t(u.step) * (rng() % 70) * (rng() % 9 ? 1u : ~0u);
    }
  }
  if (partly < 10000 || asked < 100000) ++bad;
  // (port 1848) the quotient by a multiplication: around whole steps from none to the last, for every step to 70,000 bytes and long ones
  {
    size_t wrong = 0;
    for (uint32_t k = 1; k < 120000; ++k) {
      Rule u;
      const uint32_t stride = k < 70000 ? k : 1 + ((rng() & 0x3FFFFFFFu) >> rng() % 20);
      u.step = rng() % 2 ? int(stride) : -int(stride), u.count = uint16_t(1 + rng() % (rng() % 4 ? 64 : 512));
      const auto r = rex::runahead::Prepare(u, 0, 0, false);
      const auto one = [&](uint64_t n) {
        if (n > 0x7FFFFFFFu) return;
        const uint32_t before = rex::runahead::AskedBefore(r, 0x40000000u + uint32_t(u.step < 0 ? 0u - uint32_t(n) : uint32_t(n)), 0x40000000u);
        wrong += before != (n % stride == 0 && n / stride < u.count ? u.count - uint32_t(n / stride) : 0u);
      };
      for (uint64_t m : {uint64_t(0), uint64_t(1), uint64_t(rng() % u.count), uint64_t(u.count) - 1, uint64_t(u.count)})
        for (int d = -1; d <= 1; ++d) one(m * stride + uint64_t(int64_t(d)));
      one(rng() % (uint64_t(r.span) + 1));
    }
    std::printf("a post's place by a multiplication: %zu wrong\n", wrong);
    if (wrong) ++bad;
  }
  // 6. (port 1510) two rules in one loop, posting in turn, over 40 random loops with jumps, looks of 1 to 30 posts: by each rule's own last post
  {
    size_t full = 0, own = 0, last_only = 0, missing = 0, twice = 0;
    for (int round = 0; round < 40; ++round) {
      Rule o, q;
      o.step = 1840, o.count = uint16_t(20 + rng() % 200), o.skip = 48, o.offsets = 3, o.off[0] = 8, o.off[1] = -1292, o.off[2] = 288;
      q.step = 328, q.count = o.count, q.skip = 48, q.offsets = 1;
      const rex::runahead::Ready ready[2] = {rex::runahead::Prepare(o, 12, 0, false), rex::runahead::Prepare(q, 12, 0, false)};
      static rex::runahead::Asked asked;
      asked = {};
      uint32_t at[2] = {0xA1000000u, 0xA8000000u}, look = 1, last_rule = 0, last_ea = 0;
      std::map<uint32_t, int> plain, mine;  // entries asked for: how often
      for (int p = 0; p < 1500; ++p) {
        if (rng() % (1 + rng() % 30) == 0) ++look;
        for (uint32_t k = 0; k < 2; ++k) {
          const auto& r = ready[k];
          const uint32_t before = asked.Take(r, k + 1, at[k], look, 4);
          const uint32_t by_last = last_rule == k + 1 ? rex::runahead::AskedBefore(r, at[k], last_ea) : 0;
          last_rule = k + 1, last_ea = at[k];
          full += r.count, own += r.count - before, last_only += r.count - by_last;
          for (uint32_t n = 0; n < r.count; ++n) {
            const uint32_t e = at[k] + uint32_t(r.step) * (r.skip + n);
            ++plain[e];
            if (n >= before) ++mine[e];
          }
        }
        const uint32_t go = rng() % 200 == 0 ? 1 + rng() % 400 : 1;  // (the loop leaves objects out now and then)
        at[0] += 1840 * go, at[1] += 328 * go;
      }
      for (const auto& [e, n] : plain) missing += !mine.count(e);
      for (const auto& [e, n] : mine) twice += n > 1;
    }
    std::printf("two rules in turn: %zu entries in full, %zu by the thread's last post, %zu by each rule's own; %zu left out, %zu asked twice\n", full, last_only, own, missing, twice);
    if (missing || last_only != full || own * 20 > full || twice * 100 > own) ++bad;
    const auto r = rex::runahead::Prepare(Rule{.step = 1840, .count = 100, .skip = 0, .mode = 0, .offsets = 1}, 0, 0, false);
    rex::runahead::Asked a;
    if (a.Take(r, 7, 0xA1000000u, 10, 4) != 0) ++bad;                    // the first post: nothing asked for yet
    if (a.Take(r, 7, 0xA1000000u + 1840, 14, 4) != 99) ++bad;            // four looks on: still there
    if (a.Take(r, 7, 0xA1000000u + 2 * 1840, 19, 4) != 0) ++bad;         // five: asked for again
    if (a.Take(r, 7, 0xA1000000u + 3 * 1840, 19, 4, false) != 99) ++bad; // the off half: the loop goes on, nothing is asked for
    if (a.Take(r, 7, 0xA1000000u + 4 * 1840, 19, 4) != 0) ++bad;         // so the next one asks in full
    if (a.Take(r, 8, 0xA1000000u + 4 * 1840, 19, 4) != 0) ++bad;         // another rule knows nothing of it
    if (a.Take(r, 7, 0xA1000000u + 4 * 1840 + 4, 19, 4) != 0) ++bad;     // no whole step
    if (a.Take(r, 7, 0xA1000000u, 19, 4) != 0) ++bad;                    // the loop from its start again
  }
  // 7. (port 1510) the helper's limit, in parts of 0.1 s of 1,000 units: a load of `want` per cent runs only while it is not stopped
  {
    const auto run = [&bad](uint32_t want, uint32_t pct, double least, double most, double worst_second) {
      rex::runahead::Share s;
      uint64_t now = 5000, cpu = 77, used = 0;
      s.Begin(now, cpu);
      bool stopped = false;
      uint32_t second[10]{}, in = 0, worst = 0;
      for (int p = 0; p < 6000; ++p) {
        const uint32_t u = stopped ? 10 : want * 10;  // (stopped: 1 %, the looks at the rings)
        now += 1000, cpu += u, used += u;
        in += u - second[p % 10], second[p % 10] = u;
        if (p >= 9 && in > worst) worst = in;
        stopped = s.Over(now, cpu, pct);
      }
      const double share = double(used) / 60000;
      std::printf("limit %u %%, load %u %%: %.2f %% used, the worst second %.1f %%\n", pct, want, share, worst / 100.0);
      if (share < least || share > most || worst / 100.0 > worst_second) ++bad;
    };
    run(5, 9, 5, 5, 5);        // below it: never stopped
    run(9, 9, 9, 9, 9);        // at it: not above it
    run(12, 9, 8, 9.6, 10.5);
    run(30, 9, 7, 9.9, 12.5);
    run(90, 9, 5, 10, 18.5);   // (one part is the least there is: 9 % of a second at once)
    run(30, 0, 30, 30, 30);    // no limit
    rex::runahead::Share s;
    s.Begin(0, 0);
    bool over = s.Over(1000, 900, 5);
    if (!over) ++bad;
    for (int p = 0; p < 10; ++p) over = s.Over(2000 + 1000 * p, 900, 5);
    if (over) ++bad;           // a second later the busy part is forgotten
    if (s.Over(500, 100, 9)) ++bad;  // clocks that go back count as nothing
  }
  // 8. (port 1512) the helper's rests, in microseconds: frames of 16,683, posts every 20 over the first 4,000 of each but for a gap of 200
  {
    const auto play = [&bad](uint64_t quiet, uint32_t times, uint64_t* late, uint64_t* longest) {
      rex::runahead::Rest rest;
      rest.period = 50, rest.quiet = quiet, rest.times = times;
      uint64_t now = 7, looks = 0, next_post = 0;
      *late = *longest = 0;
      while (now < 100 * 16683) {
        bool took = false;
        while (next_post <= now) {  // the posts since the last look
          took = true;
          if (now - next_post > *late) *late = now - next_post;
          next_post += 20;
          const uint64_t in = next_post % 16683;
          if (in > 1000 && in < 1200) next_post += 200;
          if (in > 4000) next_post += 16683 - in;
        }
        const uint64_t nap = rest.After(now, took);
        if (took && nap != 50) ++bad;  // posts: the next look is a period on
        if (nap > *longest) *longest = nap;
        now += nap, ++looks;
      }
      return looks;
    };
    uint64_t late, longest;
    const uint64_t always = play(0, 4, &late, &longest);
    if (longest != 50 || late > 50) ++bad;
    const uint64_t four = play(300, 4, &late, &longest);
    std::printf("rests: %llu looks at one length, %llu with rests four times as long; a post waits %llu us at most\n", (unsigned long long)always,
                (unsigned long long)four, (unsigned long long)late);
    if (longest != 200 || late > 200 || late <= 50 || four * 100 > always * 47 || four * 100 < always * 40) ++bad;
    rex::runahead::Rest menu;
    menu.period = 50, menu.quiet = 300, menu.times = 4;
    if (menu.After(1000000, true) != 50 || menu.After(1000299, false) != 50 || menu.After(1000300, false) != 200) ++bad;
    if (menu.After(1029999, false) != 200 || menu.After(1030000, false) != 1000 || menu.After(1040000, true) != 50) ++bad;
    menu.times = 30;  // (never shorter than asked for)
    if (menu.After(2000000, false) != 1500) ++bad;
  }
  // 9. the in-run A/B's off halves
  {
    const bool want[4][2] = {{true, true}, {false, false}, {true, false}, {true, true}};
    for (int off = 0; off < 4; ++off)
      for (int strides = 0; strides < 2; ++strides)
        if (rex::runahead::AsksInHalf(off, strides != 0) != want[off][strides]) ++bad;
  }
  std::printf("expand: %d bad (%zu posts, %zu partly asked for before, %zu lines)\n", bad, posts, partly, asked);
  return bad != 0;
}
''')
            exe = os.path.join(tmp, 'e.exe')
            r = subprocess.run([host, '-std=c++20', '-O1', '-static', '-I', os.path.join(ROOT, 'sdk', 'include'), src, '-o', exe], capture_output=True, text=True)  # (static: no runtime DLL to find)
            check(r.returncode == 0, 'host compile of Expand: ' + r.stderr[-300:])
            if r.returncode == 0:
                r = subprocess.run([exe], capture_output=True, text=True)
                print(r.stdout.strip())
                check(r.returncode == 0, 'Expand')
        else:
            print('runahead_test: no host C++ compiler (set CXX): Expand left out')
        if os.path.exists(GXX):
            mac = blk[blk.index('[[gnu::always_inline]] static inline void rex_pf_run_post_'):]
            mac = mac[:mac.index('#else')]
            src = os.path.join(tmp, 'p.cpp')
            open(src, 'w').write('#include <cstdint>\ntypedef uint32_t u32;\nstruct PPCContext { char pad[2960]; uint64_t* run_box; };\n'
                                 'consteval u32 rex_pf_run_(u32) { return 5; }\n' + mac +
                                 'void post(PPCContext& ctx, u32 ea) { REX_PF_RUN(ea + 8, 0x82268718u, 4, 8, 2, 1, 0, 64); }\n')
            asm = os.path.join(tmp, 'p.s')
            r = subprocess.run([GXX, '-O3', '-std=gnu++23', '-mcpu=cortex-a57', '-S', src, '-o', asm], capture_output=True, text=True)
            check(r.returncode == 0, 'Switch compile of the post: ' + r.stderr[-300:])
            if r.returncode == 0:
                body = open(asm).read()
                body = body[body.index('_Z4postR10PPCContextj:'):]
                body = body[:body.index('ret')]
                ins = [l.split()[0] for l in body.split('\n') if re.match(r'\s+[a-z]', l)]
                print('post:', ' '.join(ins))
                check(ins.count('ldr') == 1 and ins.count('str') == 2 and ins.count('and') == 1 and len(ins) <= 7,
                      'the post is the trail write\'s four instructions and the word made: %s' % ins)
        else:
            print('runahead_test: no devkitA64 g++: the post\'s instructions left out')
    print('runahead_test:', 'FAILED' if fails else 'OK')
    return 1 if fails else 0


if __name__ == '__main__':
    sys.exit(main())
