#!/usr/bin/env python3
"""Ports 1738 and 1745: the CRT's string hooks (sdk/src/kernel/crt/string.cpp) do what the library's functions do.

The hooks as they stand in the source run beside this PC's C library (its wide letters have 16 bits, as the game's) on random texts and
counts: a count of 0, one below, at and above the text's length, and 0xFFFFFFFF for a compare. The whole memory around the destination
must be the same afterwards, the source untouched, and the pointer given back the destination.

Port 1745: each rule of the library as a plain model on letters in this PC's order (which of two texts is first and by how much, where a letter
stands, what wcsncpy_s and strcpy_s leave and answer when it fits, does not fit, is cut or has no source). The model runs beside the PC's
library, the hook, on the same letters big-endian, beside the model. strtok: against the PC's, and two threads at once.

    python tools/tests/crt_strings_test.py [--mutants]        (needs a host C++ compiler with a 16-bit wchar_t; skipped without)
"""
import os
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
CLANG = os.environ.get('CLANG', 'C:/devkitPro/msys2/clang64/bin/clang++.exe')

TEST = r'''
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <cwchar>
#include <random>
#include <cstdlib>
#include <string>
#include <strings.h>
#include <thread>
#include <vector>
static_assert(sizeof(wchar_t) == 2);
namespace rex::memory { void MarkExportWrite(const void*, size_t) {} }
#include "string.inc"
using namespace rex::kernel::crt;
static int g_bad = 0;
static std::mt19937 g_rng(1738);
static uint32_t R(uint32_t n) { return g_rng() % n; }
constexpr uint32_t kRoom = 400;
struct Side { alignas(8) uint8_t to[kRoom * 2], from[kRoom * 2]; };
static Side a, b;
static void Check(bool ok, const char* what, uint32_t n, uint32_t count) {
  if (!ok && ++g_bad <= 10) std::printf("WRONG: %s (a text of %u, count %u)\n", what, n, count);
}
// ---- port 1745: the library's rules, plainly, on letters in this PC's order
using u16 = uint16_t;
static int M_wcsncmp(const u16* a, const u16* b, uint32_t count) {
  for (uint32_t i = 0; i < count; ++i) {
    if (a[i] != b[i]) return int(a[i]) - int(b[i]);
    if (!a[i]) return 0;
  }
  return 0;
}
static int M_wcscmp(const u16* a, const u16* b) { const int d = M_wcsncmp(a, b, 0xFFFFFFFFu); return d < 0 ? -1 : d > 0 ? 1 : 0; }
static int M_find(const u16* s, u16 ch, bool last) {
  int at = -1;
  for (int i = 0;; ++i) {
    if (s[i] == ch && (last || at < 0)) at = i;
    if (!s[i]) return at;
  }
}
// strcpy_s and strncpy_s are one rule: Letters before the 0, the room, and what is said.
template <typename L>
static int M_copy_s(L* to, uint32_t room, const L* from, uint32_t count) {
  if (!to && !room && !count) return 0;
  if (!to || !room) return 22;
  if (!count) { to[0] = 0; return 0; }
  if (!from) { to[0] = 0; return 22; }
  uint32_t have = 0;
  while (from[have] && (have < count)) ++have;  // (count 0xFFFFFFFF: never reached)
  if (have < room) { std::memcpy(to, from, have * sizeof(L)); to[have] = 0; return 0; }
  std::memcpy(to, from, room * sizeof(L));
  if (count == 0xFFFFFFFFu) { to[room - 1] = 0; return 80; }
  to[0] = 0;
  return 34;
}
static int Sign(int x) { return (x > 0) - (x < 0); }
static void Rules() {
  _set_invalid_parameter_handler([](const wchar_t*, const wchar_t*, const wchar_t*, unsigned, uintptr_t) {});  // (else an error ends the program)
  static const u16 kLetters[] = {0x61, 0x62, 0x6161, 0x100, 0x6100, 0x80, 0x7F, 0x8000, 0xFF00, 0xFF, 0xFFFF, 0x20AC};
  constexpr uint32_t kMost = 48;
  u16 x[kMost], y[kMost], bx[kMost], by[kMost];
  const auto turn = [](const u16* from, u16* to) { for (uint32_t i = 0; i < kMost; ++i) to[i] = __builtin_bswap16(from[i]); };
  const auto g = [](u16* p) { return reinterpret_cast<int16_t*>(p); };
  const auto l = [](u16* p) { return reinterpret_cast<wchar_t*>(p); };
  for (int k = 0; k < 200000; ++k) {
    const uint32_t n = R(12), few = 1 + R(12);
    for (uint32_t i = 0; i < kMost; ++i) x[i] = kLetters[R(few)];
    x[n] = 0;
    std::memcpy(y, x, sizeof(x));
    if (R(4)) y[R(n + 1)] = R(3) ? kLetters[R(12)] : 0;
    y[n + 1 + R(5)] = 0;
    turn(x, bx), turn(y, by);
    const uint32_t count = R(3) ? R(14) : 0xFFFFFFFFu;
    // the order
    Check(M_wcscmp(x, y) == Sign(std::wcscmp(l(x), l(y))) && Sign(M_wcsncmp(x, y, count)) == Sign(std::wcsncmp(l(x), l(y), count)), "the model's order", n, count);
    Check(native_wcscmp(g(bx), g(by)) == M_wcscmp(x, y), "wcscmp's order", n, 0);
    Check(native_wcscoll(g(bx), g(by)) == M_wcscmp(x, y), "wcscoll's order", n, 0);
    Check(native_wcsncmp(g(bx), g(by), count) == M_wcsncmp(x, y, count), "wcsncmp's order", n, count);
    // a letter
    const u16 ch = R(8) ? kLetters[R(12)] : 0;
    const int first = M_find(x, ch, false), last = M_find(x, ch, true);
    const wchar_t *const pf = std::wcschr(l(x), ch), *const pl = std::wcsrchr(l(x), ch);
    Check((pf ? pf - l(x) : -1) == first && (pl ? pl - l(x) : -1) == last, "the model's letter", n, ch);
    Check(native_wcschr(g(bx), int16_t(ch)) == (first < 0 ? nullptr : g(bx) + first), "wcschr", n, ch);
    Check(native_wcsrchr(g(bx), int16_t(ch)) == (last < 0 ? nullptr : g(bx) + last), "wcsrchr", n, ch);
    // the copies that take the room
    const uint32_t room = R(9) ? 1 + R(14) : 0;
    const bool no_from = !R(12), no_to = !R(16);
    u16 to[kMost], lib[kMost], hook[kMost];
    for (uint32_t i = 0; i < kMost; ++i) to[i] = lib[i] = u16(0x4141 + i), hook[i] = __builtin_bswap16(to[i]);
    const int said = M_copy_s<u16>(no_to ? nullptr : to, room, no_from ? nullptr : x, count);
    const int pc = wcsncpy_s(no_to ? nullptr : l(lib), room, no_from ? nullptr : l(x), count == 0xFFFFFFFFu ? size_t(-1) : count);
    Check(said == pc, "the model's wcsncpy_s", n, count);
    Check(native_wcsncpy_s(no_to ? nullptr : g(hook), room, no_from ? nullptr : g(bx), count) == said, "wcsncpy_s, what it says", n, count);
    turn(hook, hook);
    Check(!std::memcmp(hook, to, sizeof(to)), "wcsncpy_s, what it leaves", n, count);
    if (said == 0 || said == 80) Check(!std::wcscmp(l(lib), l(to)) || no_to, "the model's text", n, count);
    char ns[kMost], nt[kMost], nh[kMost], nl[kMost];
    for (uint32_t i = 0; i < kMost; ++i) ns[i] = char(x[i] ? 1 + (x[i] ^ x[i] >> 8) % 255 : 0), nt[i] = nh[i] = nl[i] = char(65 + i);
    const int narrow = no_to || !room ? 22 : M_copy_s<char>(nt, room, no_from ? nullptr : ns, 0xFFFFFFFEu);
    Check(narrow == strcpy_s(no_to ? nullptr : nl, room, no_from ? nullptr : ns), "the model's strcpy_s", n, room);
    Check(native_strcpy_s(no_to ? nullptr : nh, room, no_from ? nullptr : ns) == narrow && !std::memcmp(nh, nt, sizeof(nt)), "strcpy_s", n, room);
  }
  Check(native_wcscoll(nullptr, g(bx)) == 0x7FFFFFFF && native_wcscoll(g(bx), nullptr) == 0x7FFFFFFF && std::wcscoll(nullptr, l(x)) == 0x7FFFFFFF, "wcscoll of nothing", 0, 0);
  // strtok: the PC's (one text at a time), then a second thread in the middle of a text.
  for (int k = 0; k < 40000; ++k) {
    char p[40], q[40];
    const uint32_t n = R(30);
    for (uint32_t i = 0; i < n; ++i) p[i] = "ab,;c"[R(5)];
    p[n] = 0;
    std::memcpy(q, p, sizeof(p));
    const char* by = R(2) ? "," : ",;";
    char *a1 = native_strtok(p, by), *b1 = std::strtok(q, by);
    for (int turns = 0; turns < 40; ++turns) {
      Check((a1 ? a1 - p : -1) == (b1 ? b1 - q : -1) && !std::memcmp(p, q, n + 1), "strtok", n, turns);
      if (!a1 || !b1) break;
      a1 = native_strtok(nullptr, by), b1 = std::strtok(nullptr, by);
    }
    Check(!native_strtok(nullptr, by), "strtok behind the end", n, 0);
  }
  char one[] = "a,b,c", two[] = "x,y,z";
  std::string got = native_strtok(one, ",");
  std::thread([&] { for (char* t = native_strtok(two, ","); t; t = native_strtok(nullptr, ",")) got += t; }).join();
  for (char* t; (t = native_strtok(nullptr, ","));) got += t;
  Check(got == "axyzbc", "strtok of two threads", 0, 0);
  // without regard to case, and what a letter over 7F is worth
  for (int k = 0; k < 40000; ++k) {
    char p[8]{}, q[8]{};
    for (int i = 0; i < 7; ++i) p[i] = q[i] = "aBzZ@[\xE4\x7F`{"[R(10)];
    if (R(3)) q[R(7)] = "AbZz@[\xC4\x80`{"[R(11)];
    Check(Sign(native_stricmp(p, q)) == Sign(_stricmp(p, q)) && Sign(native_lstrcmpiA(p, q)) == Sign(_stricmp(p, q)), "stricmp", 7, 0);
    Check(Sign(native_strncmp(p, q, 5)) == Sign(std::strncmp(p, q, 5)), "strncmp's order", 7, 5);
  }
}
int main() {
  Rules();
  const auto w = [](uint8_t* p) { return reinterpret_cast<int16_t*>(p); };
  const auto l = [](uint8_t* p) { return reinterpret_cast<wchar_t*>(p); };
  for (int k = 0; k < 60000; ++k) {
    const uint32_t n = R(60), at = 2 * R(20), count = R(4) ? R(90) : R(2) ? n : 0;
    for (uint32_t i = 0; i < sizeof(a.to); ++i) a.to[i] = uint8_t(1 + R(255)), a.from[i] = uint8_t(1 + R(255));
    const bool wide = R(2);
    if (wide) w(a.from)[n] = 0; else a.from[n] = 0;
    b = a;
    const auto same = [&](const void* got, const char* what) {
      Check(!std::memcmp(a.to, b.to, sizeof(a.to)), what, n, count);
      Check(!std::memcmp(a.from, b.from, sizeof(a.from)), "a source is left as it was", n, count);
      Check(got == a.to + at, "the destination is given back", n, count);
    };
    const char *const s = reinterpret_cast<char*>(a.from), *const sb = reinterpret_cast<char*>(b.from);
    char *const d = reinterpret_cast<char*>(a.to + at), *const db = reinterpret_cast<char*>(b.to + at);
    if (wide) {
      switch (R(3)) {
        case 0: std::wcscpy(l(b.to + at), l(b.from)); same(native_wcscpy(w(a.to + at), w(a.from)), "wcscpy"); break;
        case 1: std::wcsncpy(l(b.to + at), l(b.from), count); same(native_wcsncpy(w(a.to + at), w(a.from), count), "wcsncpy"); break;
        case 2: {
          std::memcpy(a.to, a.from, sizeof(a.to));
          if (R(2)) w(a.to)[R(n + 1)] ^= 0x0101;
          for (uint32_t c : {count, n, n + 1, 0xFFFFFFFFu})
            Check(!native_wcsncmp(w(a.to), w(a.from), c) == !std::wcsncmp(l(a.to), l(a.from), c), "wcsncmp", n, c);
          break;
        }
      }
      continue;
    }
    switch (R(5)) {
      case 0: std::strncpy(db, sb, count); same(native_strncpy(d, s, count), "strncpy"); break;
      case 1: std::strcpy(db, sb); same(native_lstrcpyA(d, s), "lstrcpyA"); break;
      case 2: d[n / 2] = db[n / 2] = 0; std::strcat(db, sb); same(native_lstrcatA(d, s), "lstrcatA"); break;
      case 3: {  // (lstrcpyn: at most count - 1 letters, always a 0, and nothing behind that: port 1745)
        if (count) { const uint32_t have = n < count - 1 ? n : count - 1; std::memcpy(db, sb, have), db[have] = 0; }
        same(native_lstrcpynA(d, s, int(count)), "lstrcpynA");
        break;
      }
      case 4: {
        std::memcpy(a.to, a.from, sizeof(a.to));
        if (R(2)) a.to[R(n + 1)] ^= 1;
        for (uint32_t c : {count, n, n + 1, 0xFFFFFFFFu})
          Check(!native_strncmp(reinterpret_cast<char*>(a.to), s, c) == !std::strncmp(reinterpret_cast<char*>(a.to), s, c), "strncmp", n, c);
        break;
      }
    }
  }
  return g_bad != 0;
}
'''

MUTANTS = [
    ('native_wcscpy(int16_t* dst, const int16_t* src)', 'native_wcscpy(const int16_t* src, int16_t* dst)', 'wcscpy with its source first, as before'),
    ('  for (; count && *src; --count)\n    *d++ = *src++;\n  for (; count; --count)\n    *d++ = 0;\n',
     '  int left = int(count);\n  while (left-- && (*d++ = *src++))\n    ;\n  while (left--)\n    *d++ = 0;\n', 'wcsncpy as before'),
    ('  for (; count; --count)\n    *d++ = 0;\n', '', 'wcsncpy fills nothing up'),
    ('  for (; count; --count)\n    *d++ = 0;\n', '  *d++ = 0;\n', 'wcsncpy always ends with a 0'),
    ('const int16_t* rhs, uint32_t count) {', 'const int16_t* rhs, int count) {', 'wcsncmp with an int, as before'),
    ('return int(Letter(*lhs) > Letter(*rhs)) - int(Letter(*lhs) < Letter(*rhs));', 'return (int)(*lhs) - (int)(*rhs);', 'wcscmp as before'),
    ('return int(Letter(*lhs) > Letter(*rhs)) - int(Letter(*lhs) < Letter(*rhs));',
     'return int(int16_t(Letter(*lhs)) > int16_t(Letter(*rhs))) - int(int16_t(Letter(*lhs)) < int16_t(Letter(*rhs)));', 'wcscmp with signed letters'),
    ('return int(Letter(*lhs)) - int(Letter(*rhs));', 'return (int)(*lhs) - (int)(*rhs);', 'wcsncmp unturned, as before'),
    ('return kNlsCompareError;', 'return kEinval;', 'wcscoll of nothing as before'),
    ('static int16_t* native_wcschr(const int16_t* str, int16_t letter) {\n  const int16_t ch = static_cast<int16_t>(Letter(letter));',
     'static int16_t* native_wcschr(const int16_t* str, int16_t letter) {\n  const int16_t ch = letter;', 'wcschr as before'),
    ('static int16_t* native_wcsrchr(const int16_t* str, int16_t letter) {\n  const int16_t ch = static_cast<int16_t>(Letter(letter));',
     'static int16_t* native_wcsrchr(const int16_t* str, int16_t letter) {\n  const int16_t ch = letter;', 'wcsrchr as before'),
    ('return (int16_t*)(ch ? res : str);', 'return (int16_t*)res;', 'wcsrchr does not find the 0'),
    ('dst[count == kTruncate ? dstsz - 1 : 0] = 0;', 'dst[dstsz - 1] = 0;', 'wcsncpy_s leaves the part that fits'),
    ('return count == kTruncate ? kTruncated : kErange;', 'return kErange;', 'wcsncpy_s says ERANGE when it cuts'),
    ('return count == 0 ? 0 : kEinval;', 'return kEinval;', 'wcsncpy_s of 0 letters is no error'),
    ('  if (!dst && dstsz == 0 && count == 0)\n    return 0;\n', '', 'wcsncpy_s: nothing with nothing'),
    ('static constinit thread_local char* context', 'static char* context', 'strtok with one place for all threads'),
    ('  if (!src) {\n    dst[0] = \'\\0\';\n    MarkExportWrite(dst, 1);', '  if (!src) {', 'strcpy_s without a source leaves the old text'),
    ('  if (!end)\n    dst[0] = \'\\0\';\n', '', 'strcpy_s leaves a text without an end'),
    ("  dst[bytes] = '\\0';\n", '  std::memset(dst + bytes, 0, size_t(maxlen) - bytes);\n', 'lstrcpyn fills up with zeroes, as before'),
]


def run(source, folder):
    begin = source.index('namespace rex::kernel::crt {')
    open(folder + '/string.inc', 'w', encoding='utf-8').write(source[begin:source.index('REX_HOOK(')].replace('REX_PLATFORM_WIN32', '0'))
    open(folder + '/t.cpp', 'w', encoding='utf-8').write(TEST)
    exe = folder + '/t.exe'
    made = subprocess.run([CLANG, '-std=c++20', '-O1', '-static', '-w', '-I', folder, folder + '/t.cpp', '-o', exe], capture_output=True, text=True)
    if made.returncode:
        return None, made.stderr[:2000]
    try:
        r = subprocess.run([exe], capture_output=True, text=True, timeout=60)
    except subprocess.TimeoutExpired:
        return False, 'did not end'
    return r.returncode == 0, r.stdout or 'exit %d' % r.returncode


def main():
    if not os.path.exists(CLANG):
        print('crt_strings_test: skipped (no host compiler)')
        return 0
    source = open(ROOT + '/sdk/src/kernel/crt/string.cpp', encoding='utf-8').read().replace('\r\n', '\n')
    with tempfile.TemporaryDirectory() as folder:
        ok, said = run(source, folder)
        print('crt_strings_test:', 'ok' if ok else 'WRONG\n' + said)
        if not ok or '--mutants' not in sys.argv:
            return 0 if ok else 1
        unseen = []
        for old, new, what in MUTANTS:
            assert source.count(old) == 1, what
            seen, said = run(source.replace(old, new), folder)
            if seen is None:
                print('does not compile:', what, said)
            if seen is not False:
                unseen.append(what)
        print('crt_strings_test: %d broken ways, %d not seen' % (len(MUTANTS), len(unseen)), unseen or '')
        return 1 if unseen else 0


if __name__ == '__main__':
    sys.exit(main())
