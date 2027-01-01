// Port 1005 (2026-12-26): host test of sdk/include/rex/system/guest_thunk.h: the thunk shapes Transformers3DOTM-NX met
// (written out as instruction words), negative displacements, and the near misses that must stay a stop.
//
//   C:\devkitPro\msys2\clang64\bin\clang++.exe -std=c++20 -O2 -static -I sdk/include tools/tests/guest_thunk_test.cpp -o out/guest_thunk_test.exe
#include <cstdio>
#include <initializer_list>
#include <map>
#include <vector>

#include <rex/system/guest_thunk.h>

using rex::system::DecodeGuestThunk;
using rex::system::GuestThunk;
using rex::system::RunGuestThunk;

static int g_failures = 0;
static void Check(bool ok, const char* what) {
  std::printf("%s %s\n", ok ? "ok  " : "FAIL", what);
  if (!ok) ++g_failures;
}

constexpr uint32_t kBegin = 0x82000000, kEnd = 0x82001000, kAt = 0x82000100;
constexpr uint32_t D(uint32_t op, uint32_t d, uint32_t a, int v) { return op << 26 | d << 21 | a << 16 | (uint32_t(v) & 0xFFFF); }
constexpr uint32_t Lwz(uint32_t d, int v, uint32_t a) { return D(32, d, a, v); }
constexpr uint32_t Addi(uint32_t d, uint32_t a, int v) { return D(14, d, a, v); }
constexpr uint32_t Addis(uint32_t d, uint32_t a, int v) { return D(15, d, a, v); }
constexpr uint32_t Addic(uint32_t d, uint32_t a, int v) { return D(12, d, a, v); }
constexpr uint32_t Mr(uint32_t a, uint32_t s) { return 31u << 26 | s << 21 | a << 16 | s << 11 | 444u << 1; }
constexpr uint32_t Subfe(uint32_t d, uint32_t a, uint32_t b) { return 31u << 26 | d << 21 | a << 16 | b << 11 | 136u << 1; }
constexpr uint32_t Mtctr(uint32_t s) { return 0x7C0003A6u | 9u << 16 | s << 21; }
constexpr uint32_t B(int offset) { return 18u << 26 | (uint32_t(offset) & 0x03FFFFFC); }
constexpr uint32_t kBlr = 0x4E800020, kBctr = 0x4E800420, kNop = 0x60000000;

struct Machine {
  uint64_t r[33] = {};
  std::map<uint32_t, uint32_t> words;
  bool wild = false;
};
static bool Decode(std::initializer_list<uint32_t> code, GuestThunk* t, uint32_t at = kAt) {
  const std::vector<uint32_t> c(code);
  bool outside = false;
  const bool ok = DecodeGuestThunk(
      at, kBegin, kEnd,
      [&](uint32_t a) {
        if (a < kBegin || a >= kEnd) outside = true;
        const size_t i = (a - at) / 4;
        return i < c.size() ? c[i] : 0u;
      },
      t);
  if (outside) Check(false, "a read outside the code");
  return ok;
}
// 1: goes on at *next; 0: returned; -1: no thunk.
static int Run(std::initializer_list<uint32_t> code, Machine& m, uint32_t* next) {
  GuestThunk t;
  if (!Decode(code, &t)) return -1;
  return RunGuestThunk(
      t, [&](uint32_t i) -> uint64_t& { return m.r[i]; },
      [&](uint32_t a) {
        auto it = m.words.find(a);
        if (it == m.words.end()) m.wild = true;
        return it == m.words.end() ? 0u : it->second;
      },
      next);
}

int main() {
  uint32_t next = 0;
  {
    Machine m;
    m.r[3] = 7;
    Check(Run({kBlr}, m, &next) == 0 && m.r[3] == 7, "blr: returns, nothing changed");
  }
  {
    Machine m;
    m.r[3] = 0x40000000;
    m.words = {{0x40000000, 0x82000500}, {0x82000524, 0x82000800}};
    Check(Run({Lwz(11, 0, 3), Lwz(11, 0x24, 11), Mtctr(11), kBctr}, m, &next) == 1 && next == 0x82000800 && m.r[3] == 0x40000000 &&
              !m.wild,
          "a virtual call: the function in the object's table");
  }
  {
    Machine m;
    m.r[3] = 0x40000100;
    m.words = {{0x400000F0, 0x40000200}, {0x400001FC, 0x82000500}, {0x82000510, 0x82000900}};
    Check(Run({Lwz(11, -16, 3), Addi(3, 11, -4), Lwz(11, -4, 11), Lwz(11, 16, 11), Mtctr(11), kBctr}, m, &next) == 1 &&
              next == 0x82000900 && m.r[3] == 0x400001FC && !m.wild,
          "a member's virtual call, negative displacements");
  }
  {
    Machine m;
    m.r[3] = 0x40000100;
    Check(Run({Addi(3, 3, -8), B(0x200)}, m, &next) == 1 && next == kAt + 4 + 0x200 && m.r[3] == 0x400000F8,
          "this moved, then a branch");
    Check(Run({B(-0x80)}, m, &next) == 1 && next == kAt - 0x80, "a branch back");
    Check(Run({kNop, B(0x200)}, m, &next) == 1 && next == kAt + 0x204, "a nop first");
  }
  for (uint32_t value : {0u, 1u, 0x80000000u, 0xFFFFFFFFu}) {  // UE3's: the word as a bool in r4
    Machine m;
    m.r[3] = 0x40000000, m.r[4] = 0x40000300;
    m.words = {{0x40000310, 0x40000400}, {0x40000000, 0x82000500}, {0x40000400, value}, {0x8200050C, 0x82000A00}};
    const int ok = Run({Lwz(11, 16, 4), Lwz(10, 0, 3), Lwz(9, 0, 11), Lwz(8, 12, 10), Addic(7, 9, -1), Subfe(4, 7, 9), Mtctr(8), kBctr},
                       m, &next);
    Check(ok == 1 && next == 0x82000A00 && m.r[4] == (value ? 1u : 0u) && !m.wild, "a word made a bool, then a virtual call");
  }
  {
    Machine m;
    m.words = {{0x8307FFF0, 0x82000B00}};
    Check(Run({Addis(11, 0, 0x8308 - 0x10000), Lwz(11, -16, 11), Mtctr(11), kBctr}, m, &next) == 1 && next == 0x82000B00 && !m.wild,
          "through a pointer at a fixed address (lis, lwz)");
    m.r[4] = 0x123456789ull;
    Check(Run({Mr(3, 4), kBlr}, m, &next) == 0 && m.r[3] == 0x123456789ull, "a register moved, all 64 bits");
    m.words = {{0x40000000, 0}};
    m.r[3] = 0x40000000;
    next = 1;
    Check(Run({Lwz(11, 0, 3), Mtctr(11), kBctr}, m, &next) == 1 && next == 0, "a null function is a call of 0, not a return");
  }
  // Near misses.
  GuestThunk t;
  Check(!Decode({0u}, &t), "no code there (zeros)");
  Check(!Decode({0x7D8802A6u, kBlr}, &t), "mflr: a real function's start");
  Check(!Decode({0x9421FFF0u, kBlr}, &t), "a frame (stwu r1)");
  Check(!Decode({D(36, 4, 3, 0), kBlr}, &t), "a store");
  Check(!Decode({kBctr}, &t), "bctr with a ctr it did not set");
  Check(!Decode({Lwz(3, 0, 11), kBlr}, &t), "r11 read before it is written (the caller may hold it in a local)");
  Check(!Decode({Lwz(3, 0, 1), kBlr}, &t) && !Decode({Lwz(3, 0, 31), kBlr}, &t), "the stack or a saved register read");
  Check(!Decode({Addi(31, 3, 0), kBlr}, &t) && !Decode({Addi(1, 3, 0), kBlr}, &t) && !Decode({Addi(13, 3, 0), kBlr}, &t),
        "a saved register, the stack or r13 written");
  Check(!Decode({Lwz(11, 16, 0), kBlr}, &t), "lwz with no base register");
  Check(!Decode({Subfe(4, 7, 9), kBlr}, &t), "a carry it did not make");
  Check(!Decode({B(0) }, &t) && !Decode({kNop, B(-4)}, &t), "a branch to itself or into itself");
  Check(!Decode({B(0x200) | 1u}, &t) && !Decode({B(0x200) | 2u}, &t), "bl and an absolute branch");
  Check(!Decode({B(0x2000)}, &t) && !Decode({B(-0x1000)}, &t), "a branch out of the module's code");
  Check(!Decode({kBlr | 1u}, &t) && !Decode({0x4D9A0020u}, &t), "blrl and a conditional return");
  Check(!Decode({Mr(3, 4) | 1u, kBlr}, &t), "a record form (cr0)");
  Check(!Decode({31u << 26 | 4u << 21 | 3u << 16 | 5u << 11 | 444u << 1, kBlr}, &t), "or of two registers");
  Check(!Decode({kNop, kNop, kNop, kNop, kNop, kNop, kNop, kNop, kNop, kNop, kNop, kNop, kBlr}, &t), "more than twelve instructions");
  Check(!Decode({kBlr}, &t, kAt + 2) && !Decode({kBlr}, &t, kBegin - 4) && !Decode({kBlr}, &t, kEnd), "not aligned, or outside the code");
  Check(Decode({kBlr}, &t, kEnd - 4) && !Decode({kNop, kBlr}, &t, kEnd - 4), "at the end of the code: nothing read past it");
  std::printf("%s\n", g_failures ? "FAILED" : "ALL OK");
  return g_failures ? 1 : 0;
}
