// Port 586: rex/codegen/switch_bound.h, the switch bound from the straight-line code before a bctr (ds2-nx).
//  - cmplwi / bgt: K + 1 cases; cmplwi / bge: K cases; clrlwi and andi. masks;
//  - SA2's sub_824D6468 shape (cmplwi r10,67 / bgt, mr r11,r10, a stale clrlwi r11 before): 68 cases, not 8;
//  - a register written between the bound and the bctr loses it; a call clobbers volatile registers;
//  - nothing found: 0.
//
// Build: clang++ -std=c++20 -O2 -static -I sdk/include tools/tests/switch_bound_test.cpp -o sbt && ./sbt
#include "rex/codegen/switch_bound.h"

#include <cstdio>
#include <vector>

using rex::codegen::switch_bound::straightLineSwitchBound;

namespace {

int failures = 0;

void Check(bool ok, const char *what) {
  if (!ok) {
    std::printf("FAIL: %s\n", what);
    ++failures;
  }
}

// Encoders (PowerPC big-endian words, as numbers).
uint32_t cmplwi(int cr, int ra, int imm) { return (10u << 26) | (uint32_t(cr) << 23) | (uint32_t(ra) << 16) | (imm & 0xFFFF); }
uint32_t bc(int bo, int bi, int disp_bytes) { return (16u << 26) | (uint32_t(bo) << 21) | (uint32_t(bi) << 16) | (disp_bytes & 0xFFFC); }
uint32_t bgt(int cr, int disp) { return bc(12, cr * 4 + 1, disp); }       // branch if GT set
uint32_t ble(int cr, int disp) { return bc(4, cr * 4 + 1, disp); }        // branch if GT clear
uint32_t blt(int cr, int disp) { return bc(12, cr * 4 + 0, disp); }
uint32_t bge(int cr, int disp) { return bc(4, cr * 4 + 0, disp); }        // branch if LT clear
uint32_t mr(int ra, int rs) { return (31u << 26) | (uint32_t(rs) << 21) | (uint32_t(ra) << 16) | (uint32_t(rs) << 11) | (444u << 1); }
uint32_t clrlwi(int ra, int rs, int mb) { return (21u << 26) | (uint32_t(rs) << 21) | (uint32_t(ra) << 16) | (31u << 1) | (uint32_t(mb) << 6); }
uint32_t addi(int rt, int ra, int imm) { return (14u << 26) | (uint32_t(rt) << 21) | (uint32_t(ra) << 16) | (imm & 0xFFFF); }
uint32_t bl(int disp) { return (18u << 26) | (disp & 0x03FFFFFC) | 1u; }
uint32_t b(int disp) { return (18u << 26) | (disp & 0x03FFFFFC); }
const uint32_t nop = 0x60000000u;

// The words placed from `base`; bctr is at base + 4 * words.size().
uint32_t Bound(const std::vector<uint32_t> &w, int index_reg, uint32_t base = 0x1000) {
  auto read = [&](uint32_t addr, uint32_t &word) {
    if (addr < base || addr >= base + 4 * w.size())
      return false;
    word = w[(addr - base) / 4];
    return true;
  };
  return straightLineSwitchBound(read, base + 4 * uint32_t(w.size()), base, uint8_t(index_reg), 64);
}

}  // namespace

int main() {
  // cmplwi cr6,r10,67 / bgt cr6,out : falls through for 0..67 -> 68 cases.
  Check(Bound({cmplwi(6, 10, 67), bgt(6, 0x100)}, 10) == 68, "cmplwi 67 / bgt: 68 cases");
  // cmplwi cr7,r3,5 / bge cr7,out: falls through for 0..4 -> 5 cases (bge branches when LT is clear).
  Check(Bound({cmplwi(7, 3, 5), bge(7, 0x100)}, 3) == 5, "cmplwi 5 / bge: 5 cases");
  // the bound belongs to a value: copied by mr, still bounded through the copy.
  Check(Bound({cmplwi(6, 10, 67), bgt(6, 0x100), mr(11, 10)}, 11) == 68, "bound follows mr");
  // SA2's sub_824D6468: an older clrlwi r11,r11,29 from before r11 was reloaded must not be taken.
  Check(Bound({clrlwi(11, 11, 29), addi(11, 0, 1), cmplwi(6, 10, 67), bgt(6, 0x100), mr(11, 10)}, 11) == 68,
        "a stale clrlwi before the reload is not the bound (68, not 8)");
  // the index register written after the bound: no bound.
  Check(Bound({cmplwi(6, 10, 67), bgt(6, 0x100), addi(10, 10, 1)}, 10) == 0, "the register rewritten after the bound: 0");
  // clrlwi rA,rS,29 : 8 cases (mask 7).
  Check(Bound({nop, clrlwi(4, 4, 29)}, 4) == 8, "clrlwi 29: 8 cases");
  Check(Bound({clrlwi(5, 4, 29), mr(6, 5)}, 6) == 8, "clrlwi then mr: 8 cases");
  // a call between the bound and the bctr clobbers r3-r12 and the CR.
  Check(Bound({cmplwi(6, 10, 67), bgt(6, 0x100), bl(0x400)}, 10) == 0, "a call loses a bound on a volatile register");
  // the compare on another register is not a bound for ours.
  Check(Bound({cmplwi(6, 9, 67), bgt(6, 0x100)}, 10) == 0, "a compare of another register: 0");
  // nothing at all, and an unconditional branch ends the walk.
  Check(Bound({nop, nop}, 3) == 0, "nothing: 0");
  Check(Bound({cmplwi(6, 10, 67), bgt(6, 0x100), b(0x200), nop}, 10) == 0, "the walk stops at an unconditional branch");

  // Port 768: the shapes of 17 games this analysis lost, and the ways each must not be taken.
  const uint32_t rotlwi0 = (21u << 26) | (11u << 21) | (11u << 16) | (31u << 1);  // rotlwi r11,r11,0
  auto lwz = [](int rt, int ra, int d) { return (32u << 26) | (uint32_t(rt) << 21) | (uint32_t(ra) << 16) | (d & 0xFFFF); };
  auto stw = [](int rs, int ra, int d) { return (36u << 26) | (uint32_t(rs) << 21) | (uint32_t(ra) << 16) | (d & 0xFFFF); };
  auto lbzx = [](int rt, int ra, int rb) { return (31u << 26) | (uint32_t(rt) << 21) | (uint32_t(ra) << 16) | (uint32_t(rb) << 11) | (87u << 1); };
  Check(Bound({cmplwi(6, 11, 7), bgt(6, 0x100), rotlwi0}, 11) == 8, "Katamari sub_827F79B8: rotlwi r11,r11,0 keeps the index (8)");
  Check(Bound({lwz(11, 1, 104), cmplwi(6, 11, 13), bgt(6, 0x100), lwz(11, 1, 104)}, 11) == 14, "Kameo sub_82607008: the index loaded again (14)");
  Check(Bound({stw(11, 1, 104), lwz(11, 1, 104), stw(5, 1, 104), cmplwi(6, 11, 13), bgt(6, 0x100), lwz(11, 1, 104)}, 11) == 0,
        "a store between the two loads: 0");
  Check(Bound({lwz(11, 1, 104), cmplwi(6, 11, 13), bgt(6, 0x100), bl(0x400), lwz(11, 1, 104)}, 11) == 0, "a call between them: 0");
  Check(Bound({lwz(11, 3, 4), cmplwi(6, 11, 13), bgt(6, 0x100), addi(3, 3, 8), lwz(11, 3, 4)}, 11) == 0, "another address: 0");
  Check(Bound({lwz(11, 1, 104), cmplwi(6, 11, 13), bgt(6, 0x100), lwz(11, 1, 108)}, 11) == 0, "another offset: 0");
  Check(Bound({addi(31, 31, 1), lwz(11, 31, 0), cmplwi(6, 11, 8), bgt(6, -12), lbzx(0, 12, 11)}, 11) == 9,
        "Banjo sub_82CDC520: the default case continues the loop (9)");
  Check(Bound({lwz(11, 30, 4), cmplwi(6, 11, 7), bgt(6, -4)}, 11) == 8, "RR6 sub_82243DB8: the check branches to itself (8)");
  Check(Bound({cmplwi(6, 11, 7), addi(31, 31, 1), bgt(6, -4)}, 11) == 0, "the compare outside the loop: 0");
  Check(Bound({addi(31, 31, 1), cmplwi(6, 11, 7), addi(11, 11, 1), bgt(6, -12)}, 11) == 0, "the index written after the compare: 0");
  Check(Bound({cmplwi(6, 5, 1), bgt(6, 16), addi(31, 31, 1), cmplwi(6, 11, 7), bgt(6, -8)}, 11) == 0, "another way in after the loop: 0");
  Check(Bound({cmplwi(6, 11, 1), ble(6, 8), b(0x100), nop}, 11) == 2, "ble over the branch to the default case (2)");
  Check(Bound({cmplwi(6, 11, 2), blt(6, 8), b(0x100), nop}, 11) == 2, "blt over it (2)");
  Check(Bound({cmplwi(6, 11, 1), bgt(6, 8), b(0x100), nop}, 11) == 0, "bgt over it is no upper limit: 0");
  Check(Bound({nop, cmplwi(6, 11, 1), ble(6, 8), b(-12), nop}, 11) == 2, "the default case goes back to the loop (2)");
  Check(Bound({cmplwi(6, 11, 1), ble(6, 8), b(8), nop, nop}, 11) == 0, "both ways reach the bctr: 0");
  {
    bool from_compare = false;
    std::vector<uint32_t> w = {clrlwi(4, 4, 29), nop};
    auto read = [&](uint32_t addr, uint32_t &word) {
      if (addr < 0x1000 || addr >= 0x1000 + 4 * w.size())
        return false;
      word = w[(addr - 0x1000) / 4];
      return true;
    };
    Check(straightLineSwitchBound(read, 0x1008, 0x1000, 4, 64, &from_compare) == 8 && !from_compare, "a mask's bound says so");
    w = {cmplwi(6, 4, 7), bgt(6, 0x100)};
    Check(straightLineSwitchBound(read, 0x1008, 0x1000, 4, 64, &from_compare) == 8 && from_compare, "a compare's bound says so");
  }

  if (failures)
    return 1;
  std::printf("switch_bound: all pass\n");
  return 0;
}
