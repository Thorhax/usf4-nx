// Port 2073: the crash report's formatter (sdk/src/core/crash_format.h) against the C library's, over every form it knows,
// sizes cut short included; and every format the report's writer uses is one of them.
//   clang++ -std=c++20 -O2 -I sdk/src/core tools/tests/crash_format_test.cpp && ./a.exe
#include <climits>
#include <cstring>
#include <fstream>
#include <iterator>
#include <random>
#include <regex>
#include <string>

#include "crash_format.h"

static int failed = 0;
static long compared = 0;
template <class... A>
static void Same(const char* fmt, A... a) {
  char want[600], got[600];
  for (const size_t cap : {size_t(600), size_t(0), size_t(1), size_t(2), size_t(9), size_t(20)}) {
    std::memset(want, 0x55, sizeof(want));
    std::memset(got, 0x55, sizeof(got));
    const int w = std::snprintf(want, cap, fmt, a...);
    const int g = rex::crash::Format(got, cap, fmt, a...);
    ++compared;
    if (w != g || std::memcmp(want, got, sizeof(got))) {
      if (++failed < 20) std::printf("FAILED \"%s\" cap %zu: [%.80s] %d, not [%.80s] %d\n", fmt, cap, cap ? got : "", g, cap ? want : "", w);
      return;
    }
  }
}
static void Text(const char* want, const char* fmt, auto... a) {
  char got[300];
  if (rex::crash::Format(got, sizeof(got), fmt, a...) != int(std::strlen(want)) || std::strcmp(got, want)) {
    std::printf("FAILED \"%s\": [%s], not [%s]\n", fmt, got, want);
    ++failed;
  }
}

int main() {
#pragma clang diagnostic ignored "-Wformat"
#pragma clang diagnostic ignored "-Wformat-security"
  std::mt19937_64 rng(1);
  for (int i = 0; i < 60000; ++i) {
    std::string f = "a%";
    if (rng() % 3 == 0) f += '-';
    if (rng() % 3 == 0) f += '0';
    if (rng() % 2) f += std::to_string(1 + rng() % 70);
    if (rng() % 3 == 0) f += "." + (rng() % 4 ? std::to_string(rng() % 70) : std::string());
    const uint64_t v = rng() % 4 == 0 ? rng() % 3 : rng() % 5 == 0 ? uint64_t(INT64_MIN) : rng() >> rng() % 64;
    const char c = "diuoxX"[rng() % 6];
    switch (rng() % 6) {
      case 0: f += "ll"; f += c; f += "|%d"; Same(f.c_str(), (long long)v, 7); break;
      case 1: f += c; f += "|%d"; Same(f.c_str(), int(v), 7); break;
      case 2: f += "h"; f += c; f += "|%d"; Same(f.c_str(), int(short(v)), 7); break;
      case 3: f += "hh"; f += c; f += "|%d"; Same(f.c_str(), int((signed char)v), 7); break;
      case 4: f += "l"; f += c; f += "|%d"; Same(f.c_str(), long(v), 7); break;
      default: {  // text: no 0 flag there
        std::string s = "a%";
        for (const char x : f.substr(2)) if (x != '0' || s.find_first_of("123456789.") != std::string::npos) s += x;
        s += "s|%d";
        const std::string text(size_t(rng() % 40), 'q');
        Same(s.c_str(), text.c_str(), 7);
      }
    }
  }
  Same("%c%5c%-5c|", 'x', 'y', 'z');
  Same("%*d|%-*d|%.*d|%.*s|%*d", 6, -5, 7, 8, 4, 9, 2, "abc", -6, 1);
  Same("%zu %zx %jd %td 100%%", size_t(5), size_t(77), intmax_t(-3), ptrdiff_t(4));
  Same("plain");
  Same("");
  Same("%d %u", INT_MIN, UINT_MAX);
  Text("(null)", "%s", (const char*)nullptr);
  Text("0x1f ", "%-5p", (void*)0x1f);
  Text("? 7", "%f %d", 1.5, 7);   // the number is taken from the list, the next argument is right
  Text("       ? 7", "%8.3g %d", 2.5, 7);
  Text("x%", "x%");               // a format that ends in the middle
  Text("x%-5", "x%-5");
  Text("x%y 3", "x%y %d", 3);
  char big[300];
  if (rex::crash::Format(big, sizeof(big), "%0*d", INT_MAX, 1) != 4096) std::printf("FAILED: a damaged width\n"), ++failed;
  if (rex::crash::Format(big, sizeof(big), "%*d", INT_MIN, 1) != 4096) std::printf("FAILED: a damaged width\n"), ++failed;

  std::ifstream in("sdk/src/core/exception_handler_switch.cpp", std::ios::binary);
  const std::string s(std::istreambuf_iterator<char>(in), {});
  int formats = 0;
  const std::regex known(R"(%-?0?[0-9]*(ll)?[duxXs%])");
  for (size_t p = s.find("Append(b, "); p != std::string::npos; p = s.find("Append(b, ", p + 1)) {
    std::string f;
    size_t q = s.find('"', p);
    for (bool in_text = false; q < s.size(); ++q) {
      if (s[q] == '"') in_text = !in_text;
      else if (in_text) f += s[q];
      else if (s.compare(q, 5, "PRIx6") == 0) f += "llx", q += 5;
      else if (s.compare(q, 5, "PRIu6") == 0) f += "llu", q += 5;
      else if (s[q] != ' ' && s[q] != '\n' && s[q] != '\r') break;
    }
    ++formats;
    if (std::regex_replace(f, known, "").find('%') != std::string::npos) std::printf("FAILED: a format of the report: %s\n", f.c_str()), ++failed;
  }
  if (formats < 20 || s.find("std::vsnprintf(") != std::string::npos) std::printf("FAILED: the report's writer: %d formats\n", formats), ++failed;
  if (!failed) std::printf("crash_format_test: all passed (%ld compared, %d formats of the report)\n", compared, formats);
  return failed != 0;
}
