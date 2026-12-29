// Port 1479 (host code round, 2026-12-27): sdk/src/kernel/xam/locale_strings.h against what seven exports of xam_locale.cpp each did.
//   clang++ -std=c++23 -O2 -static -I sdk/include -I sdk/thirdparty/simde -I sdk/thirdparty/fmt/include -I sdk/thirdparty/spdlog/include tools/tests/locale_strings_test.cpp -o locale_strings_test && ./locale_strings_test
#include <cstdio>
#include <cstring>
#include <string>

#include "../../sdk/src/kernel/xam/locale_strings.h"

using namespace rex;

static uint32_t Old(uint32_t buffer_length, char16_t* buffer, const char16_t* a, const char16_t* b, bool pair) {
  if (buffer_length >= 0x80000000u) return X_E_INVALIDARG;
  if (!a) return X_E_NOTFOUND;
  if (pair && !b) return X_E_NOTFOUND;
  const auto value = pair ? std::u16string(a) + u"-" + std::u16string(b) : std::u16string(a);
  if (value.size() + 1 > buffer_length) return X_HRESULT_FROM_WIN32(X_ERROR_INSUFFICIENT_BUFFER);
  memory::store_and_swap<std::u16string>(buffer, value);
  buffer[value.size()] = 0;
  return X_E_SUCCESS;
}

int main() {
  const char16_t* const names[] = {nullptr, u"", u"z", u"ZZ", u"en", u"zh"};
  int wrong = 0, asked = 0;
  for (uint32_t room : {0u, 1u, 2u, 3u, 4u, 5u, 6u, 7u, 100u, 0x7FFFFFFFu, 0x80000000u, 0xFFFFFFFFu})
    for (const auto* a : names)
      for (const auto* b : names)
        for (bool pair : {false, true}) {
          char16_t x[16], y[16];
          std::memset(x, 0xCD, sizeof(x));
          std::memset(y, 0xCD, sizeof(y));
          const uint32_t rx = Old(room, x, a, b, pair);
          const uint32_t ry = pair ? kernel::xam::PutPair(room, y, a, b) : kernel::xam::PutString(room, y, a);
          ++asked;
          if (rx != ry || std::memcmp(x, y, sizeof(x)) != 0) ++wrong;
        }
  std::printf("locale_strings_test: %d asked, %d wrong: %s\n", asked, wrong, wrong ? "FAIL" : "ok");
  return wrong != 0;
}
