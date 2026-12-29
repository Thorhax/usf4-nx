// Port 1925: wcsftime() made of strftime() (sdk/src/core/library_text_rule.h) against the C library's own, for every conversion, room and time.
// Build: clang++ -std=c++20 -O2 -static tools/tests/library_wide_time_test.cpp -o library_wide_time_test.exe
#include "../../sdk/src/core/library_text_rule.h"

#include <cstdio>
#include <cstring>
#include <cwchar>
#include <string>

int main() {
  int bad = 0, seen = 0, full = 0;
  const wchar_t letters[] = L"aAbBcdHIjmMpSUwWxXyYZ%";
  std::wstring formats[] = {L"", L"plain", L"%d.%m.%Y %H:%M:%S", L"%%%d%%", L"a%Yb%Zc", L"%x %X|%c", L"\u00e4 %H\u20ac%M", L"%p%p"};
  auto one = [&](const std::wstring& f, const std::tm& t) {
    for (size_t room = 1; room < 90; ++room) {
      wchar_t want[96], got[96];
      wmemset(want, 0x7777, 96);
      wmemset(got, 0x7777, 96);
      const size_t w = std::wcsftime(want, room, f.c_str(), &t);
      const size_t g = rex::library_text::WideTime(got, room, f.c_str(), &t, [](char* s, size_t n, const char* c, const std::tm* when) {
        return std::strftime(s, n, c, when);
      });
      ++seen;
      full += !w && !f.empty();
      if (w != g || (w && std::wmemcmp(want, got, w + 1)) || got[room] != 0x7777) {
        if (++bad < 6) std::printf("DIFFERENT: format %ls, room %zu: %zu and %zu\n", f.c_str(), room, w, g);
      }
    }
  };
  for (int k = 0; k < 40; ++k) {
    std::tm t{};
    t.tm_year = 70 + k * 7 % 130, t.tm_mon = k % 12, t.tm_mday = 1 + k * 5 % 28, t.tm_hour = k * 5 % 24, t.tm_min = k * 7 % 60, t.tm_sec = k * 11 % 60;
    std::mktime(&t);
    for (const wchar_t* l = letters; *l; ++l) one(std::wstring(L"%") + *l, t), one(std::wstring(L"<%") + *l + L">", t);
    for (const auto& f : formats) one(f, t);
  }
  std::tm t{};
  wchar_t s[8] = L"abc";
  bad += rex::library_text::WideTime(s, 0, L"%Y", &t, [](char*, size_t, const char*, const std::tm*) { return size_t(1); }) != 0 || s[0] != L'a';
  // How newlib reads what stands between: taken over as it is; a lone % ends; a letter outside ASCII is no conversion.
  std::string asked;
  auto note = [&](char* to, size_t, const char* c, const std::tm*) { asked += c; to[0] = '-'; to[1] = 'x'; return size_t(2); };
  wchar_t r[32];
  const size_t n = rex::library_text::WideTime(r, 32, L"%05Y%+4F%Ey%Od%-d%00\u00e9%\u00e9%123456789012345678901234567890Y%", &t, note);
  if (asked != "-%05Y-%+4F-%Ey-%Od-%--%00-%12345678901234567890Y" || std::wstring(r, n) != L"xxxxxdx\u00e9x") {
    ++bad;
    std::printf("asked: %s, %zu\n", asked.c_str(), n);
  }
  std::printf("library_wide_time_test: %d calls, %d without room, %d different\n", seen, full, bad);
  return bad != 0;
}
