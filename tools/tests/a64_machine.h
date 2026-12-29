// Port 1686 (host code round 2, 2026-12-27; from port 1681's opus_bits_test.cpp): an ELF of the console's, loaded at its own addresses, and calls
// into its functions as a64_on_pc.py translated them; the count of the instructions they ran.
#pragma once
#include <initializer_list>
#include <vector>

#include <windows.h>

#include "a64_on_pc.h"

struct Machine {
  const a64::Function* functions;
  size_t count;
  a64::S s{};
  std::vector<char> stack = std::vector<char>(1 << 20);
  Machine(const char* elf, const a64::Function* f, size_t n) : functions(f), count(n) {
    FILE* const file = std::fopen(elf, "rb");
    if (!file) a64::Trap(elf);
    std::fseek(file, 0, SEEK_END);
    std::vector<char> b(size_t(std::ftell(file)));
    std::fseek(file, 0, SEEK_SET);
    if (std::fread(b.data(), 1, b.size(), file) != b.size()) a64::Trap(elf);
    std::fclose(file);
    const auto at = [&](size_t p, auto v) { std::memcpy(&v, &b[p], sizeof(v)); return v; };
    const uint64_t table = at(32, uint64_t());
    const unsigned entries = at(56, uint16_t());
    uint64_t lo = ~0ull, hi = 0;
    for (int pass = 0; pass < 2; ++pass) {
      for (unsigned i = 0; i < entries; ++i) {
        const uint64_t p = table + i * 56;
        if (at(p, uint32_t()) != 1) continue;  // PT_LOAD
        const uint64_t from = at(p + 8, uint64_t()), to = at(p + 16, uint64_t()), size = at(p + 32, uint64_t()), all = at(p + 40, uint64_t());
        if (pass) {
          std::memcpy(a64::At(to), &b[from], size);
        } else {
          lo = std::min(lo, to & ~0xFFFFull);
          hi = std::max(hi, to + all);
        }
      }
      if (!pass && VirtualAlloc(a64::At(lo), hi - lo, MEM_RESERVE | MEM_COMMIT, PAGE_READWRITE) != a64::At(lo)) a64::Trap("the ELF's addresses are taken");
    }
  }
  uint64_t Call(const char* name, std::initializer_list<uint64_t> args) {
    for (size_t i = 0; i < count; ++i) {
      if (std::strcmp(functions[i].name, name) != 0) continue;
      size_t k = 0;
      for (uint64_t a : args) s.x[k++] = a;
      s.x[31] = (reinterpret_cast<uint64_t>(stack.data()) + stack.size() - 256) & ~15ull;
      functions[i].run(s);
      return s.x[0];
    }
    a64::Trap(name);
  }
};
inline uint64_t P(const void* p) { return reinterpret_cast<uint64_t>(p); }
