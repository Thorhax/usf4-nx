// Port 1180 (mf2_nx): the shader translator's own source (app/thirdparty/reblue-XenosRecomp) on random control flow. Each
// program is run twice on the same predicate values: as the Xenos runs it, and as the translated text runs. The list of the
// instructions that ran must be the same, whichever way the translator took (regions, the reorder, the state machine), and
// Mafia II's shape (a predicated jump over an if's else blocks, out of the region) must come out as regions.
//   X=app/thirdparty/reblue-XenosRecomp
//   clang++ -std=gnu++20 -O1 -DRENUT_RECOMP -DFMT_HEADER_ONLY -D_CRT_SECURE_NO_WARNINGS -fms-extensions -w -I$X/XenosRecomp \
//     -I$X/thirdparty/fmt/include -I$X/thirdparty/xxHash -I$X/thirdparty/zstd/lib -I$X/thirdparty/smol-v/source \
//     -I$X/thirdparty/dxc-bin/inc tools/tests/recomp_noop_jumps_test.cpp
#include "pch.h"
#include "shader_recompiler.cpp"

#include <cstdio>
#include <random>

static int fails = 0;
#define CHECK(c) do { if (!(c)) { std::printf("FAILED line %d: %s\n", __LINE__, #c); ++fails; } } while (0)

struct Op {
  enum Kind { kExec, kExecPred, kJump, kEnd } kind = kExec;
  int cond = 0;       // kExecPred, kJump: with p0 == cond
  bool always = false;  // kJump
  uint32_t target = 0;
  bool setp = false;  // kExec, kExecPred: its instruction writes p0
};

// A pixel shader container: instruction i of the control flow has one ALU instruction, writing register i + 1 (a move of
// c<i>), or p0 (SETP_GT of c<i>.x).
static std::vector<uint8_t> Container(const std::vector<Op> &ops) {
  std::vector<uint32_t> p;
  const uint32_t cf = uint32_t(ops.size() + 1) / 2;
  std::vector<std::array<uint32_t, 2>> flow;
  uint32_t at = cf;
  std::vector<std::array<uint32_t, 3>> code;
  for (uint32_t i = 0; i < ops.size(); ++i) {
    const Op &op = ops[i];
    if (op.kind == Op::kJump) {
      flow.push_back({op.target | uint32_t(op.always) << 13 | uint32_t(!op.always) << 14,
                      uint32_t(op.cond) << 10 | 11u << 12});
      continue;
    }
    const uint32_t opcode = op.kind == Op::kEnd ? 2 : op.kind == Op::kExecPred ? 5 : 1;
    flow.push_back({at++ | 1u << 12, (op.kind == Op::kExecPred ? uint32_t(op.cond) << 10 : 0) | opcode << 12});
    std::array<uint32_t, 3> w{};
    const uint32_t scalar = op.setp ? 29 : 50;  // SETP_GT, RETAIN_PREV
    w[0] = (i + 1) | (op.setp ? 0u : 0xFu) << 16 | scalar << 26;
    w[1] = 0;
    w[2] = i | i << 8 | i << 16 | 2u << 24;  // MAX c<i>, c<i>; the scalar's operand is c<i>
    code.push_back(w);
  }
  if (flow.size() & 1)
    flow.push_back({0, 0});
  for (uint32_t i = 0; i < flow.size(); i += 2) {
    p.push_back(flow[i][0]);
    p.push_back(flow[i][1] | flow[i + 1][0] << 16);
    p.push_back(flow[i + 1][0] >> 16 | flow[i + 1][1] << 16);
  }
  for (const auto &w : code)
    p.insert(p.end(), w.begin(), w.end());
  std::vector<uint32_t> v(9, 0);
  v[6] = uint32_t(v.size()) * 4;
  for (uint32_t x : {0u, uint32_t(p.size()) * 4, 0u, 0u, 0u, 0u, 0u, 1u, 0u, 0u})
    v.push_back(x);
  v[0] = 0x102A1100u;
  v[1] = uint32_t(v.size()) * 4;
  v[2] = uint32_t(p.size()) * 4;
  std::vector<uint8_t> out;
  for (const auto *part : {&v, &p})
    for (uint32_t x : *part)
      for (int s = 24; s >= 0; s -= 8)
        out.push_back(uint8_t(x >> s));
  out.resize(out.size() + 64);
  return out;
}

static std::string Translate(const std::vector<Op> &ops) {
  ShaderRecompiler r;
  const auto c = Container(ops);
  r.recompile(c.data(), "");
  return r.out;
}

// One run: p0 of instruction i's k-th execution is bit (i * 7 + k) of the seed's stream; what ran, in order.
struct Run {
  uint64_t seed;
  bool p0 = false;
  std::vector<uint32_t> ran;
  bool Predicate(uint32_t i) const { return ((seed * 0x9E3779B97F4A7C15ull) >> (i % 61) & 1) != 0; }
};

static void RunXenos(const std::vector<Op> &ops, Run &r) {
  for (uint32_t pc = 0; pc < ops.size();) {
    const Op &op = ops[pc];
    if (op.kind == Op::kJump) {
      pc = op.always || r.p0 == (op.cond != 0) ? op.target : pc + 1;
      continue;
    }
    if (op.kind != Op::kExecPred || r.p0 == (op.cond != 0)) {
      r.ran.push_back(pc);
      if (op.setp)
        r.p0 = r.Predicate(pc);
    }
    if (op.kind == Op::kEnd)
      return;
    ++pc;
  }
}

// The translated text's own control flow: its lines, and the few statements that matter.
struct Text {
  std::vector<std::string> lines;
  uint32_t pc = 0, skip = 0;
  int steps = 0;
  bool bad = false;
  enum class Out { kNext, kContinue, kBreak, kReturn };

  explicit Text(const std::string &all) {
    size_t at = all.find("CubeMapData cubeMapData = ");
    at = at == std::string::npos ? all.size() : all.find('\n', at) + 1;
    while (at < all.size()) {
      const size_t end = std::min(all.find('\n', at), all.size());
      const size_t first = all.find_first_not_of(" \t", at);
      if (first < end)
        lines.push_back(all.substr(first, end - first));
      at = end + 1;
    }
  }
  size_t Close(size_t open) const {  // the line of the brace that ends the one at `open`
    int depth = 0;
    for (size_t i = open; i < lines.size(); ++i) {
      if (lines[i][0] == '}')
        --depth;
      if (depth == 0 && i != open)
        return i;
      if (lines[i].back() == '{')
        ++depth;
    }
    return lines.size();
  }
  bool Is(const std::string &s, const char *start) const { return s.rfind(start, 0) == 0; }
  Out Go(size_t lo, size_t hi, Run &r) {
    for (size_t i = lo; i < hi && !bad;) {
      const std::string &s = lines[i];
      if (++steps > 20000) {
        bad = true;
        break;
      }
      const bool with_p = s == "if (p0)", with_not = s == "if (!p0)", with_skip = Is(s, "if (skipTo <= ");
      if (with_p || with_not || with_skip) {
        const bool yes = with_skip ? skip <= uint32_t(std::stoul(s.substr(14))) : r.p0 == with_p;
        const size_t end = Close(i + 1);
        bool other = end + 1 < hi && lines[end + 1] == "else";
        const size_t end2 = other ? Close(end + 2) : end;
        Out o = Out::kNext;
        if (yes)
          o = Go(i + 2, end, r);
        else if (other)
          o = Go(end + 3, end2, r);
        if (o != Out::kNext)
          return o;
        i = end2 + 1;
      } else if (s == "while (true)") {
        const size_t end = Close(i + 1);
        for (;;) {
          const Out o = Go(i + 2, end, r);
          if (o == Out::kReturn)
            return o;
          if (o == Out::kBreak || bad)
            break;
        }
        i = end + 1;
      } else if (Is(s, "switch (pc)")) {
        const size_t end = Close(i + 1);
        size_t start = end;
        for (size_t k = i + 2; k < end; ++k)
          if (lines[k] == "case " + std::to_string(pc) + ":")
            start = k;
        const Out o = Go(start, end, r);
        if (o == Out::kReturn || o == Out::kContinue)
          return o;
        i = end + 1;
      } else if (s == "{") {
        const size_t end = Close(i);
        const Out o = Go(i + 1, end, r);
        if (o != Out::kNext)
          return o;
        i = end + 1;
      } else {
        if (Is(s, "return"))
          return Out::kReturn;
        if (Is(s, "continue"))
          return Out::kContinue;
        if (Is(s, "break"))
          return Out::kBreak;
        if (Is(s, "pc = "))
          pc = uint32_t(std::stoul(s.substr(5)));
        else if (Is(s, "skipTo = "))
          skip = uint32_t(std::stoul(s.substr(9)));
        else if (Is(s, "uint pc") || Is(s, "uint skipTo") || Is(s, "case ") || Is(s, "ps = ") || Is(s, "alphaTest(") ||
                 Is(s, "banjoBlendSkip(") || Is(s, "oC0 = ") || Is(s, "default:") || s[0] == '}' || s[0] == '#') {
        } else if (Is(s, "p0 = g_C(")) {
          const uint32_t k = uint32_t(std::stoul(s.substr(9)));
          r.ran.push_back(k);
          r.p0 = r.Predicate(k);
        } else if (s[0] == 'r' && s.find(" = g_C(") != std::string::npos) {
          r.ran.push_back(uint32_t(std::stoul(s.substr(s.find(" = g_C(") + 7))));
        } else {
          std::printf("a line the test does not know: %s\n", s.c_str());
          bad = true;
        }
        ++i;
      }
    }
    return Out::kNext;
  }
};

enum class Way { kRegions, kReorder, kMachine };
static Way WayOf(const std::string &text) {
  return text.find("switch (pc)") != std::string::npos ? Way::kMachine
         : text.find("skipTo") != std::string::npos ? Way::kReorder : Way::kRegions;
}

static bool Same(const std::vector<Op> &ops, const std::string &text) {
  for (uint64_t seed = 1; seed <= 64; ++seed) {
    Run a{seed * 0x1234567ull}, b{seed * 0x1234567ull};
    RunXenos(ops, a);
    Text t(text);
    const Text::Out o = t.Go(0, t.lines.size(), b);  // (a state machine ends by leaving its loop)
    if ((o != Text::Out::kReturn && o != Text::Out::kNext) || t.bad || a.ran != b.ran)
      return false;
  }
  return true;
}

int main(int argc, char **argv) {
#ifdef _WIN32
  _putenv("BANJO_RENUT_PRED_SELECT=0");  // its selects are not what is looked at
#else
  setenv("BANJO_RENUT_PRED_SELECT", "0", 1);
#endif
  std::freopen(argc > 1 ? argv[1] : "/dev/null", "w", stderr);  // the translator's own census lines
  const char *v = std::getenv("RENUT_RECOMP_NOOP_JUMPS");
  const bool on = !(v && v[0] == '0');
  // Mafia II's SSAO: "if (p0) { ..; p0 = ..; } else { .. }", the if's end jumping over the else blocks.
  const std::vector<Op> ssao = {{Op::kExec, 0, false, 0, true}, {Op::kJump, 0, false, 4}, {Op::kExec, 0, false, 0, true},
                                {Op::kJump, 1, false, 6}, {Op::kExecPred, 0}, {Op::kExecPred, 0}, {Op::kEnd}};
  const std::string text = Translate(ssao);
  CHECK(Same(ssao, text));
  CHECK((WayOf(text) == Way::kRegions) == on);
  // Not a jump that changes nothing: a block that ends the shader, one that runs with the jump's own predicate, one that
  // always runs. Right either way.
  std::vector<Op> other = ssao;
  other[5].cond = 1;
  CHECK(Same(other, Translate(other)));
  other[5].kind = Op::kExec;
  CHECK(Same(other, Translate(other)));

  std::mt19937 rng(1180);
  int ways[3] = {}, wrong = 0;
  for (int n = 0; n < 6000; ++n) {
    std::vector<Op> ops(4 + rng() % 12);
    for (uint32_t i = 0; i + 1 < ops.size(); ++i) {
      Op &op = ops[i];
      const uint32_t what = rng() % 10;
      if (what < 3 && i + 2 < ops.size()) {
        op = {Op::kJump, int(rng() & 1), rng() % 5 == 0, i + 1 + uint32_t(rng() % (ops.size() - i - 1))};
      } else {
        op = {what < 7 ? Op::kExecPred : Op::kExec, int(rng() & 1), false, 0, rng() % 4 == 0};
      }
    }
    // Every third program has a jump that changes nothing somewhere.
    if (n % 3 == 0 && ops.size() > 6) {
      const uint32_t j = 1 + rng() % (ops.size() - 5), t = j + 2 + rng() % 2;
      ops[j] = {Op::kJump, int(rng() & 1), false, t};
      for (uint32_t k = j + 1; k < t; ++k)
        ops[k] = {Op::kExecPred, ops[j].cond ^ 1, false, 0, rng() % 4 == 0};
    }
    ops.back() = {Op::kEnd};
    const std::string s = Translate(ops);
    ++ways[int(WayOf(s))];
    if (!Same(ops, s) && ++wrong <= 3) {
      std::printf("program %d differs:\n", n);
      for (uint32_t i = 0; i < ops.size(); ++i)
        std::printf("  %u: kind %d cond %d always %d target %u setp %d\n", i, ops[i].kind, ops[i].cond, ops[i].always,
                    ops[i].target, ops[i].setp);
      std::puts(s.substr(s.find("CubeMapData cubeMapData = ")).c_str());
    }
  }
  CHECK(wrong == 0);
  std::printf("RENUT_RECOMP_NOOP_JUMPS %s: 6000 programs, %d as regions, %d reordered, %d as state machines, %d wrong\n",
              on ? "on" : "off", ways[0], ways[1], ways[2], wrong);
  std::puts(fails ? "FAILED" : "all passed");
  return fails != 0;
}
