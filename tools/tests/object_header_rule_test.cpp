// Port 1004 (2026-12-26): host test of sdk/include/rex/system/object_header_rule.h (the handle in front of a guest block the
// host made) on a small guest memory where reading an unmapped page fails the test, with the layouts of
// sdk/include/rex/system/xobject.h (X_OBJECT_HEADER, 0x18 bytes, the handle in its last word) and xenumerator.h
// (X_KENUMERATOR: its close_message and user_index lie over a dispatcher header's stash).
//
//   C:\devkitPro\msys2\clang64\bin\clang++.exe -std=c++20 -O2 -static -I sdk/include tools/tests/object_header_rule_test.cpp -o out/object_header_rule_test.exe
#include <cstdio>
#include <map>

#include <rex/system/object_header_rule.h>

using rex::system::HandleInFront;

static int g_failures = 0;
static void Check(bool ok, const char* what) {
  std::printf("%s %s\n", ok ? "ok  " : "FAIL", what);
  if (!ok) ++g_failures;
}

constexpr uint32_t kHeader = 0x18, kBack = 4, kBase = 0xF8000000u;

struct Memory {
  std::map<uint32_t, uint32_t> words;  // big-endian words in the host's order
  uint32_t mapped_page = 0;
  bool bad_read = false;
  uint32_t Read(uint32_t address) {
    if ((address & ~0xFFFu) != mapped_page || (address & 3)) bad_read = true;
    auto it = words.find(address);
    return it == words.end() ? 0 : it->second;
  }
  uint32_t Handle(uint32_t object) {
    return HandleInFront(object, kHeader, kBack, kBase, [&](uint32_t a) { return Read(a); });
  }
};

int main() {
  Memory m;
  m.mapped_page = 0x30001000;
  const uint32_t object = 0x30001000 + kHeader;
  m.words[object - 4] = 0xF8000084;  // CreateNative's
  // An enumerator's own fields over the stash words (offsets 8 and 12): no signature, an app id whose first byte is 0.
  m.words[object + 0] = 0xFA, m.words[object + 8] = 0x00020007, m.words[object + 12] = 0;
  Check(m.Handle(object) == 0xF8000084u, "a block of the host's: its handle, whatever its fields hold");
  Check(m.Handle(object + 0x40) == 0, "a header elsewhere on the page, zeros in front: none");
  m.words[0x30001100 - 4] = 0x82001234;
  Check(m.Handle(0x30001100) == 0, "a guest pointer in front: no handle");
  m.words[0x30001200 - 4] = 0xFFFFFFFF;
  Check(m.Handle(0x30001200) == 0, "INVALID_HANDLE_VALUE in front: none");
  bool none = true;
  for (uint32_t at = 0x30001000; at < 0x30001000 + kHeader; at += 4) none &= m.Handle(at) == 0;
  Check(none, "no room for the header before it on the page: none");
  Check(!m.bad_read, "nothing outside the object's own page is read");
  Check(m.Handle(0) == 0 && !m.bad_read, "address 0: none, nothing read");
  std::printf("%s\n", g_failures ? "FAILED" : "ALL OK");
  return g_failures ? 1 : 0;
}
