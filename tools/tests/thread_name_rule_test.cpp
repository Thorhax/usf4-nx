// Port 1271: rex/system/thread_name_rule.h, the address a guest thread is named by.
// Build: clang++ -std=c++20 -O2 -static -I sdk/include tools/tests/thread_name_rule_test.cpp -o tnr && ./tnr
#include "rex/system/thread_name_rule.h"

#include <cstdio>
#include <initializer_list>

int main() {
  int failures = 0, reads = 0;
  auto check = [&](bool ok, const char* what) { if (!ok) { std::printf("FAIL: %s\n", what); ++failures; } };
  uint32_t word = 0x82100040;
  bool readable = true;
  auto read = [&](uint32_t, uint32_t* out) { ++reads; if (readable) *out = word; return readable; };
  auto function = [](uint32_t a) { return a == 0x82100040; };
  auto name = [&](uint32_t trampoline, uint32_t start, uint32_t context) {
    return rex::system::ThreadNameStart(trampoline, start, context, read, function);
  };
  constexpr uint32_t kT = 0x82C65A78, kC = 0x40001000;
  check(name(kT, kT, kC) == 0x82100040, "the context's function");
  check(name(0, kT, kC) == kT && name(kT, 0x82000100, kC) == 0x82000100, "the key empty, another start");
  reads = 0;
  check(name(kT, kT, 0) == kT && name(kT, kT, kC + 2) == kT && reads == 0, "no context, a crooked one: never read");
  readable = false;
  check(name(kT, kT, kC) == kT, "a context that cannot be read");
  readable = true;
  for (uint32_t bad : {0u, 0x82100042u, 0x82100044u, 0x12345678u}) {
    word = bad;
    check(name(kT, kT, kC) == kT, "a word that is no function");
  }
  if (failures) return 1;
  std::printf("thread_name_rule_test: ok\n");
  return 0;
}
