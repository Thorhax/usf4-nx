"""Port 1469 (2026-12-27): switch_thread_priorities, switch_thread_cores and switch_yield_backoff_exempt are read where they
stand (sdk/src/core/threading_switch.cpp: NextPiece, WithoutBlanks, ParseNamed, ParseNamedTables), without a string for every
entry. The functions' own text is taken out of the source and run beside the form before, over hand-written lists and 200,000
made ones: the same entries in the same order.

  python tools/tests/named_tables_parse_test.py
"""
import pathlib, subprocess, sys, tempfile

ROOT = pathlib.Path(__file__).resolve().parents[2]
SOURCE = (ROOT / "sdk/src/core/threading_switch.cpp").read_text(encoding="utf-8")

MAIN = r"""
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <random>
#include <string>
#include <string_view>
#include <vector>
struct NamedValue { std::string prefix; long value = 0; int preferred = -1; };
static std::vector<NamedValue> g_named_priority, g_named_cores;
static std::vector<std::string> g_named_exempt, g_named_until_read;
static std::string switch_thread_priorities, switch_thread_cores, switch_yield_backoff_exempt, switch_thread_priorities_until_read;
#include "@ROOT@/sdk/src/core/name_prefixes.h"
#define REXCVAR_GET(name) (name)
@FUNCTIONS@
namespace before {
void ParseNamed(const std::string& spec, long lo, long hi, std::vector<NamedValue>& out) {
  size_t at = 0;
  while (at < spec.size()) {
    size_t end = spec.find(',', at);
    if (end == std::string::npos) end = spec.size();
    const std::string item = spec.substr(at, end - at);
    at = end + 1;
    const size_t eq = item.rfind('=');
    if (eq == std::string::npos || eq == 0) continue;
    size_t a = 0, b = eq;
    while (a < b && item[a] == ' ') ++a;
    while (b > a && item[b - 1] == ' ') --b;
    char* tail = nullptr;
    const long v = std::strtol(item.c_str() + eq + 1, &tail, 0);
    if (b == a || tail == item.c_str() + eq + 1 || v < lo || v > hi) continue;
    int pref = -1;
    if (tail && *tail == '@') {
      char* ptail = nullptr;
      const long pv = std::strtol(tail + 1, &ptail, 0);
      if (ptail != tail + 1 && pv >= 0 && pv <= 3 && ((v & (1L << pv)) != 0)) pref = int(pv);
    }
    out.push_back({item.substr(a, b - a), v, pref});
  }
}
void ParseExempt(const std::string& exempt, std::vector<std::string>& out) {
  size_t at = 0;
  while (at < exempt.size()) {
    size_t end = exempt.find(',', at);
    if (end == std::string::npos) end = exempt.size();
    size_t a = at, b = end;
    while (a < b && exempt[a] == ' ') ++a;
    while (b > a && exempt[b - 1] == ' ') --b;
    if (b > a) out.push_back(exempt.substr(a, b - a));
    at = end + 1;
  }
}
}  // namespace before
static std::string Text(const std::vector<NamedValue>& table) {
  std::string out;
  for (const NamedValue& n : table) out += "[" + n.prefix + "|" + std::to_string(n.value) + "|" + std::to_string(n.preferred) + "]";
  return out;
}
static std::string Text(const std::vector<std::string>& table) {
  std::string out;
  for (const std::string& n : table) out += "[" + n + "]";
  return out;
}
static int bad = 0;
static size_t entries = 0;
static void Run(const std::string& spec) {
  switch_thread_priorities = switch_thread_cores = switch_yield_backoff_exempt = spec;
  g_named_priority.clear(), g_named_cores.clear(), g_named_exempt.clear();
  ParseNamedTables();
  std::vector<NamedValue> priority, cores;
  std::vector<std::string> exempt;
  before::ParseNamed(spec, 0x1C, 0x3B, priority);
  before::ParseNamed(spec, 0x1, 0xF, cores);
  before::ParseExempt(spec, exempt);
  entries += priority.size() + cores.size() + exempt.size();
  if (Text(priority) != Text(g_named_priority) || Text(cores) != Text(g_named_cores) || Text(exempt) != Text(g_named_exempt))
    if (++bad < 10) std::printf("FAILED: '%s'\n", spec.c_str());
}
int main() {
  for (const char* s : {"", ",", ",,", "A", "A=", "=5", " =5", "A=5", "A=0x5", "A=0x", "A=0x,B=0x3", "Main XThread=0x2C, Audio =0x7@1 ,x=0xF@3",
                        "A= ,B=3", "A=5@", "A=5@,2", "A=3@7", "A=8@3", "A=1=0x2", "@8237XXXX=0x8", "A=0x3Bx", "a,b , c", "A=-1", "A=99999999999999999999", "A=5@\t2"})
    Run(s);
  std::mt19937 random(1469);
  const char letters[] = "AB =,@0x1238F-\t";
  for (int i = 0; i < 200000; ++i) {
    std::string s;
    for (size_t n = random() % 24; n; --n) s += letters[random() % (sizeof(letters) - 1)];
    Run(s);
  }
  std::printf("named_tables_parse_test: %zu entries, %s\n", entries, bad ? "FAILED" : "all the same");
  return bad != 0;
}
"""


def main():
    a = SOURCE.index("[[gnu::noinline]] std::string_view NextPiece(")
    b = SOURCE.index("// ssasr-nx (2026-11-26; renut-ultimate's key): the named tables parsed again")
    with tempfile.TemporaryDirectory() as t:
        t = pathlib.Path(t)
        (t / "t.cpp").write_text(MAIN.replace("@FUNCTIONS@", SOURCE[a:b]).replace("@ROOT@", ROOT.as_posix()), encoding="utf-8")
        subprocess.run(["clang++", "-std=c++20", "-O1", "-static", str(t / "t.cpp"), "-o", str(t / "t.exe")], check=True)
        return subprocess.run([str(t / "t.exe")]).returncode


if __name__ == "__main__":
    sys.exit(main())
