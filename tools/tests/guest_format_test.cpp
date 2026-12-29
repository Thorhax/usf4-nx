// Port 1467 (2026-12-27): rex/system/format.h, the kernel's printf, after its templates became one function: every conversion
// with flags, widths, precisions and sizes, narrow, wide and counted, arguments from the registers and from memory, against
// the answers written here or the C library's own snprintf where the two mean the same.
//
//   clang++ -std=c++23 -DFMT_HEADER_ONLY -I sdk/include -I sdk/thirdparty/simde -I sdk/thirdparty/fmt/include -I sdk/thirdparty/spdlog/include tools/tests/guest_format_test.cpp -o out/guest_format_test.exe
//
// GUEST_FORMAT_PRINT=1: prints every case's text instead (to compare two versions of the header with each other).
#include <cmath>
#include <cstdarg>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <iomanip>
#include <random>
#include <sstream>
#include <string>
#include <vector>

#include <rex/system/format.h>

namespace rex::memory {  // sdk/src/core/memory.cpp's, plainly
void copy_and_swap_16_unaligned(void* dest, const void* src, size_t count) {
  for (size_t i = 0; i < count; ++i) static_cast<uint16_t*>(dest)[i] = rex::byte_swap(static_cast<const uint16_t*>(src)[i]);
}
void copy_and_swap_16_aligned(void* dest, const void* src, size_t count) { copy_and_swap_16_unaligned(dest, src, count); }
}  // namespace rex::memory

#ifndef GUEST_FORMAT_NARROW  // (", false" and ", true" for the header before port 1467)
#define GUEST_FORMAT_NARROW
#define GUEST_FORMAT_WIDE
#endif

namespace {
using namespace rex::system::format;

std::vector<uint8_t> g_memory(1 << 16);
int g_cases = 0, g_failures = 0;
bool g_print = false;

void Store(uint32_t at, uint64_t value) {
  for (int i = 0; i < 8; ++i) g_memory[at + i] = uint8_t(value >> (56 - 8 * i));
}
constexpr uint32_t kArgs = 0x4000, kText = 0x8000, kWideText = 0x9000, kFormat = 0xA000, kWideFormat = 0xC000, kStack = 0x3000;

struct Out {
  int32_t count;
  std::string text;
};
std::string Narrow(const std::u16string& s) {
  std::string out;
  for (char16_t c : s) out += c < 0x80 ? char(c) : '?';
  return out;
}

// way: 0 registers and stack, 1 a va_list; wide: the format string's letters are 16 bits.
Out Run(const char* format, const std::vector<uint64_t>& args, int way, bool wide) {
  uint8_t* base = g_memory.data();
  const size_t n = std::strlen(format);
  for (size_t i = 0; i <= n; ++i) {
    g_memory[kFormat + i] = uint8_t(format[i]);
    g_memory[kWideFormat + 2 * i] = 0, g_memory[kWideFormat + 2 * i + 1] = uint8_t(format[i]);
  }
  static PPCContext ctx;
  ctx.r1.u64 = kStack;
  uint64_t* registers[8] = {&ctx.r3.u64, &ctx.r4.u64, &ctx.r5.u64, &ctx.r6.u64, &ctx.r7.u64, &ctx.r8.u64, &ctx.r9.u64, &ctx.r10.u64};
  const int first = 2;
  for (size_t i = 0; i < args.size(); ++i) {
    Store(kArgs + uint32_t(8 * i), args[i]);
    const size_t slot = first + i;
    if (slot < 8) *registers[slot] = args[i];
    else Store(kStack + 0x54 + uint32_t(8 * (slot - 8)), args[i]);
  }
  const auto go = [&](auto& list) -> Out {
    if (!wide) {
      StringFormatData data(base + kFormat);
      const int32_t count = format_core(base, data, list GUEST_FORMAT_NARROW);
      return {count, count < 0 ? std::string() : data.str()};
    }
    WideStringFormatData data(reinterpret_cast<const uint16_t*>(base + kWideFormat));
    const int32_t count = format_core(base, data, list GUEST_FORMAT_WIDE);
    return {count, count < 0 ? std::string() : Narrow(data.wstr())};
  };
  if (way == 0) {
    StackArgList list(ctx, base, first);
    return go(list);
  }
  ArrayArgList list(base, kArgs);
  return go(list);
}

void Check(const char* format, const std::vector<uint64_t>& args, int32_t count, const std::string& want, bool narrow_only = false) {
  for (int way = 0; way < 2; ++way)
    for (int wide = 0; wide < (narrow_only ? 1 : 2); ++wide, ++g_cases) {
      const Out got = Run(format, args, way, wide != 0);
      if (g_print) {
        std::printf("%s|%d|%d|%d|%s\n", format, way, wide, got.count, got.text.c_str());
      } else if (got.count != count || (count >= 0 && got.text != want)) {
        std::printf("FAILED: \"%s\" (%d, %d): %d \"%s\", wanted %d \"%s\"\n", format, way, wide, got.count, got.text.c_str(), count,
                    want.c_str());
        ++g_failures;
      }
    }
}
uint64_t Bits(double value) {
  uint64_t bits;
  std::memcpy(&bits, &value, 8);
  return bits;
}

// Port 1915: a number's text as it was made before, through a stream; the header's own must be the same.
std::string ByStream(double value, int32_t precision, uint16_t c, uint32_t flags) {
  if (precision < 0) precision = 6;
  else if (precision == 0 && c == 'g') precision = 1;
  std::ostringstream temp;
  temp << std::setprecision(precision);
  if (c == 'f') temp << std::fixed;
  else if (c == 'e' || c == 'E') temp << std::scientific;
  else temp << std::defaultfloat;
  if (c == 'E' || c == 'G') temp << std::uppercase;
  if (flags & FF_AddPrefix) temp << std::showpoint;
  temp << value;
  return temp.str();
}
void Numbers() {
  std::mt19937_64 random(1915);
  const double odd[] = {0.0, 1.0, 0.5, 1e300, 5e-324, 1.7976931348623157e308, 1e-5, 9.5, 99.95, HUGE_VAL, std::nan("")};
  for (int k = 0; k < 60'000; ++k, ++g_cases) {
    uint64_t bits = random() & ~(uint64_t(1) << 63);
    if (k % 3 == 0) bits = Bits(double(random() % 2'000'000) / 1000.0);
    double value;
    std::memcpy(&value, &bits, 8);
    if (k % 7 == 0 || std::isnan(value)) value = odd[random() % std::size(odd)];
    const char c = "feEgG"[random() % 5];  // (%a: this PC's stream and its snprintf come from two C libraries, which differ there)
    const int32_t precision = random() % 4 ? int32_t(random() % 12) - 1 : int32_t(random() % 513);
    const uint32_t flags = random() % 4 || !std::isfinite(value) ? 0 : uint32_t(FF_AddPrefix);  // (nor "#" of an infinity)
    char buffer[1200];
    const size_t room = random() % 4 ? sizeof(buffer) : 1 + random() % 40;
    const std::string want = ByStream(value, precision, c, flags);
    const int32_t length = format_double(buffer, room, value, precision, c, flags);
    if (length != int32_t(want.size()) || want.compare(0, room - 1, buffer) != 0)
      if (++g_failures < 20) std::printf("FAILED: %%.%d%c of %a: \"%s\", wanted \"%s\"\n", precision, c, value, buffer, want.c_str());
  }
  // The digits of a number below 2^32 against the division a digit that they replace.
  for (int k = 0; k < 200'000; ++k, ++g_cases) {
    const uint32_t value = uint32_t(random()) >> (random() % 33 & 31);
    const int32_t by = "\x08\x0A\x10"[random() % 3];
    const int32_t precision = int32_t(random() % 20) - 1;
    char a[64], b[64];
    char *x = put_digits(a + 64, value, by, precision, "0123456789abcdef"), *y = b + 64;
    int32_t left = precision;
    for (int64_t v = value; left-- > 0 || v != 0; v /= by) *--y = "0123456789abcdef"[v % by];
    if (a + 64 - x != b + 64 - y || std::memcmp(x, y, size_t(a + 64 - x)) != 0)
      if (++g_failures < 20) std::printf("FAILED: %u to the base %d, %d digits\n", value, by, precision);
  }
}
// Texts of every length around the room on the stack (512 letters) and far beyond it, plain and from arguments, narrow and wide.
void Lengths() {
  for (int32_t n : {0, 1, 2, 255, 510, 511, 512, 513, 514, 1023, 1024, 1025, 3000}) {
    const std::string plain(size_t(n), 'x');
    Check(plain.c_str(), {}, n, plain);
    Check((plain + "%d" + plain + "%%").c_str(), {7}, 2 * n + 2, plain + "7" + plain + "%");
    Check("%*d|", {uint64_t(n), 5}, std::max(n, 1) + 1, std::string(size_t(std::max(n, 1) - 1), ' ') + "5|");
    Check("%-*d|", {uint64_t(n), 5}, std::max(n, 1) + 1, "5" + std::string(size_t(std::max(n, 1) - 1), ' ') + "|");
  }
}
}  // namespace

int main() {
  g_print = std::getenv("GUEST_FORMAT_PRINT") != nullptr;
  std::strcpy(reinterpret_cast<char*>(&g_memory[kText]), "katamari");
  for (int i = 0; i < 9; ++i) g_memory[kWideText + 2 * i + 1] = uint8_t("katamari"[i]);
  char want[1100];

  Check("", {}, 0, "");
  Check("plain", {}, 5, "plain");
  Check("100%%", {}, 4, "100%");
  Check("%", {}, -1, "");
  Check("ab%5", {}, -1, "");
  // Integers against the C library: every pair of flags, widths and precisions.
  const char* flags[] = {"", "-", "0", "+", " ", "#", "-+", "0+", "-#", "0#"};
  const char* sizes[] = {"", "2", "7", "12", ".0", ".1", ".5", "9.4", "1.8"};
  const int64_t values[] = {1, 7, -1, 42, -12345, 0x7FFFFFFF, -0x7FFFFFFFLL - 1, 255};
  for (const char* f : flags)
    for (const char* s : sizes)
      for (const char kind : {'d', 'i', 'u', 'x', 'X', 'o'})
        for (const int64_t v : values) {
          if (std::strchr(s, '.') && std::strchr(f, '0')) continue;  // (the C library drops the 0 flag then; the kernel's does not)
          if (kind == 'o' && std::strchr(f, '#')) continue;          // (the kernel's leading 0 is its own)
          if (kind != 'd' && kind != 'i' && (std::strchr(f, '+') || std::strchr(f, ' '))) continue;
          const std::string format = std::string("[%") + f + s + kind + "]";
          const int n = std::snprintf(want, sizeof(want), format.c_str(), int(v));
          Check(format.c_str(), {uint64_t(v)}, n, want);
        }
  Check("%lld", {uint64_t(-1234567890123LL)}, 14, "-1234567890123");
  Check("%I64x", {0x123456789ABCDEFull}, 15, "123456789abcdef");
  Check("%I32u", {0xFFFFFFFF00000005ull}, 1, "5");
  Check("%hd", {0x12345}, 4, "9029");
  Check("%p", {0xBEEF}, 8, "0000BEEF");
  Check("%#o", {8}, 3, "010");
  Check("%*d|%-*d|", {5, 42, 4, 7}, 11, "   42|7   |");
  Check("%.*d", {3, 7}, 3, "007");
  Check("%*d", {uint64_t(uint32_t(-4)), 7}, 4, "7   ");
  // More arguments than registers, in order.
  Check("%d %d %d %d %d %d %d %d %d", {1, 2, 3, 4, 5, 6, 7, 8, 9}, 17, "1 2 3 4 5 6 7 8 9");
  // Letters and strings; hs and ls name the string's own width.
  Check("%hc%hc", {'o', 'k'}, 2, "ok");
  Check("%lc", {'w'}, 1, "w");
  Check("%hs", {kText}, 8, "katamari");
  Check("%ls", {kWideText}, 8, "katamari");
  Check("%ws", {kWideText}, 8, "katamari");
  Check("[%10hs]", {kText}, 12, "[  katamari]");
  Check("[%-10hs]", {kText}, 12, "[katamari  ]");
  Check("[%-10.3ls]", {kWideText}, 12, "[kat       ]");
  Check("[%.0hs]", {kText}, 2, "[]");
  Check("%hs", {0}, 6, "(null)");
  Check("%.2hs", {0}, 2, "(n");
  Check("%s", {kText}, 8, "katamari", true);
  Check("%S", {kWideText}, 8, "katamari", true);
  // A letter that does not fit 8 bits ends a narrow text.
  g_memory[kWideText + 0x40] = 0x30, g_memory[kWideText + 0x41] = 0x42;
  Check("%ls", {kWideText + 0x40}, -1, "", true);
  // Floating point.
  for (const char* format : {"%f", "%.0f", "%.3f", "%10.2f", "%-10.2f|", "%010.2f", "%+.1f", "%e", "%.2E", "%g", "%G", "%.3g"})
    for (const double v : {0.0, 1.0, -1.5, 3.14159265, 123456.789, 1e-5, -2.5e9}) {
      std::snprintf(want, sizeof(want), format, v);
      std::string text = want;
      Check(format, {Bits(v)}, int(text.size()), text);
    }
  // %n: the count so far, big endian. Port 1294: what stands behind it is text again.
  Check("abc%n", {0x5000}, 3, "abc");
  if (!g_print && (g_memory[0x5003] != 3 || g_memory[0x5000] != 0)) std::printf("FAILED: %%n\n"), ++g_failures;
  Check("abc%ndef%n %d", {0x5010, 0x5014, 5}, 8, "abcdef 5");
  if (!g_print && (g_memory[0x5013] != 3 || g_memory[0x5017] != 6)) std::printf("FAILED: two %%n\n"), ++g_failures;
  Check("%dd%hnd%%", {7, 0x5020}, 4, "7dd%");
  if (!g_print && (g_memory[0x5020] != 0 || g_memory[0x5021] != 2)) std::printf("FAILED: %%hn\n"), ++g_failures;
  // Port 1294: long precisions. 512 digits are the most; build with -fsanitize=address to see that none falls beside the buffer.
  for (const int precision : {500, 510, 511, 512, 513, 600, 100000}) {
    const size_t digits = size_t(precision < 512 ? precision : 512);
    const std::string p = "%." + std::to_string(precision), zeros(digits - 2, '0');
    Check((p + "d").c_str(), {42}, int(digits), zeros + "42");
    Check((p + "d").c_str(), {uint64_t(-42)}, int(digits) + 1, "-" + zeros + "42");
    Check((p + "I64x").c_str(), {0xABull}, int(digits), zeros + "ab");
    Check((p + "o").c_str(), {8}, int(digits), zeros + "10");
    Check("%.*u|", {uint64_t(precision), 42}, int(digits) + 1, zeros + "42|");
    Check(("%#" + p.substr(1) + "o").c_str(), {0}, int(digits), zeros + "00");
    Check(("%#" + p.substr(1) + "X").c_str(), {0xAB}, int(digits) + 2, "0X" + zeros + "AB");
    Check((p + "f").c_str(), {Bits(0.5)}, int(digits) + 2, "0.5" + zeros + "0");
    // 301 digits, the point and the precision: more than the buffer.
    const Out big = Run((p + "f|%d").c_str(), {Bits(1e300), 9}, 0, false);
    if (!g_print && (big.count != 301 + 1 + int(digits) + 2 || big.text.size() != size_t(big.count) || big.text.substr(0, 5) != "10000" ||
                     big.text.substr(big.text.size() - 3) != "0|9"))
      std::printf("FAILED: %sf of 1e300: %d letters\n", p.c_str(), big.count), ++g_failures;
  }
  Lengths();  // port 1915
  if (!g_print) Numbers();
  // Counted only.
  {
    uint8_t* base = g_memory.data();
    const char* format = "%5d and %hs";
    for (size_t i = 0; i <= std::strlen(format); ++i) g_memory[kWideFormat + 2 * i] = 0, g_memory[kWideFormat + 2 * i + 1] = uint8_t(format[i]);
    Store(kArgs, 3), Store(kArgs + 8, kText);
    ArrayArgList list(base, kArgs);
    WideCountFormatData data(reinterpret_cast<const uint16_t*>(base + kWideFormat));
    const int32_t count = format_core(base, data, list GUEST_FORMAT_WIDE);
    ++g_cases;
    if (count != 18 || data.count() != 18) std::printf("FAILED: counted %d, %d\n", count, data.count()), ++g_failures;
  }
  if (!g_print) std::printf("guest_format_test: %d cases, %d failed\n", g_cases, g_failures);
  return g_failures != 0;
}
