// Port 555: sdk/src/codegen/gapfill_scan.h, the code generator's absorbed gap-fill cleanup. The indexed form must drop
// exactly the functions the original pair loop drops, on random graphs with overlapping and fragmented functions (blocks
// inside their [base, base + size) span, as FunctionNode keeps them), sizes that end at 4 GB, and the cases one by one.
// (The other two scans of port 555, the callers indexed by target and the emitting function given to classifyTarget, are
// checked end to end: the generated code of Beautiful Katamari is byte for byte the same with and without them.)
//
// Build: clang++ -std=c++20 -O2 -static -I sdk/src/codegen tools/tests/gapfill_scan_test.cpp -o gfs && ./gfs
#include "gapfill_scan.h"

#include <algorithm>
#include <cstdio>
#include <memory>
#include <random>
#include <unordered_map>
#include <vector>

namespace {

enum class Authority { kPdata, kHelper, kGapFill };

struct Block {
  uint32_t base, size;
};

// The shape of rex::codegen::FunctionNode that the scans read, and containsAddress as it is written there.
struct Node {
  uint32_t base_ = 0, size_ = 0;
  Authority authority_ = Authority::kPdata;
  std::vector<Block> blocks_;
  uint32_t base() const { return base_; }
  uint32_t size() const { return size_; }
  Authority authority() const { return authority_; }
  bool containsAddress(uint32_t addr) const {
    if (addr < base_ || addr >= base_ + size_)
      return false;
    if (blocks_.empty())
      return true;
    for (const Block &b : blocks_)
      if (addr >= b.base && addr < b.base + b.size)
        return true;
    return false;
  }
};

struct Graph {
  std::unordered_map<uint32_t, std::unique_ptr<Node>> functions_;
  const std::unordered_map<uint32_t, std::unique_ptr<Node>> &functions() const { return functions_; }
  Node &Add(uint32_t base, uint32_t size, Authority a) {
    auto &n = functions_[base];
    n = std::make_unique<Node>();
    n->base_ = base;
    n->size_ = size;
    n->authority_ = a;
    return *n;
  }
};

int failures = 0;

void Check(bool ok, const char *what) {
  if (!ok) {
    std::printf("FAIL: %s\n", what);
    ++failures;
  }
}

std::vector<uint32_t> Sorted(std::vector<uint32_t> v) {
  std::sort(v.begin(), v.end());
  return v;
}

bool Same(const Graph &g) {
  using rex::codegen::detail::FindAbsorbedGapFillsOf;
  using rex::codegen::detail::FindAbsorbedGapFillsPlainOf;
  return Sorted(FindAbsorbedGapFillsOf(g, Authority::kGapFill)) ==
         Sorted(FindAbsorbedGapFillsPlainOf(g, Authority::kGapFill));
}

}  // namespace

int main() {
  using rex::codegen::detail::FindAbsorbedGapFillsOf;

  // One by one.
  {
    Graph g;  // a gap fill inside a PDATA function: dropped
    g.Add(0x82000000, 0x100, Authority::kPdata);
    g.Add(0x82000040, 0x10, Authority::kGapFill);
    Check(Sorted(FindAbsorbedGapFillsOf(g, Authority::kGapFill)) == std::vector<uint32_t>{0x82000040},
          "a gap fill inside a PDATA function is dropped");
  }
  {
    Graph g;  // two gap fills overlapping: the higher one goes, the lower one stays
    g.Add(0x82000000, 0x100, Authority::kGapFill);
    g.Add(0x82000080, 0x100, Authority::kGapFill);
    Check(Sorted(FindAbsorbedGapFillsOf(g, Authority::kGapFill)) == std::vector<uint32_t>{0x82000080},
          "of two overlapping gap fills, the one at the higher address is dropped");
  }
  {
    Graph g;  // a fragmented function whose blocks skip the gap fill's address: kept
    Node &f = g.Add(0x82000000, 0x200, Authority::kPdata);
    f.blocks_ = {{0x82000000, 0x40}, {0x82000100, 0x100}};
    g.Add(0x82000080, 0x10, Authority::kGapFill);
    Check(FindAbsorbedGapFillsOf(g, Authority::kGapFill).empty(), "a block gap leaves the gap fill");
    Check(Same(g), "fragmented: the same as the pair loop");
  }
  {
    Graph g;  // a long function far below, a short one between: the running end still reaches the gap fill
    g.Add(0x82000000, 0x10000, Authority::kHelper);
    g.Add(0x82000100, 0x10, Authority::kPdata);
    g.Add(0x82008000, 0x10, Authority::kGapFill);
    Check(Sorted(FindAbsorbedGapFillsOf(g, Authority::kGapFill)) == std::vector<uint32_t>{0x82008000},
          "a long function before a short one still absorbs the gap fill");
  }
  {
    Graph g;  // a function whose end wraps past 4 GB contains nothing (containsAddress's own arithmetic)
    g.Add(0xFFFFFF00u, 0x200, Authority::kPdata);
    g.Add(0xFFFFFF80u, 0x10, Authority::kGapFill);
    Check(Same(g), "an end past 4 GB: the same as the pair loop");
  }

  // Random graphs: overlaps, nesting, fragments, every authority.
  std::mt19937 random(5721);
  for (int round = 0; round < 400; ++round) {
    Graph g;
    const uint32_t count = 50 + random() % 300;
    for (uint32_t i = 0; i < count; ++i) {
      const uint32_t base = 0x82000000u + (random() % 4000) * 4;
      const uint32_t r = random() % 3;
      const Authority a = r == 0 ? Authority::kGapFill : r == 1 ? Authority::kPdata : Authority::kHelper;
      const uint32_t size = 4 + (random() % 64) * 4 * (random() % 8 == 0 ? 40 : 1);
      Node &n = g.Add(base, size, a);
      if (random() % 3 == 0) {
        for (uint32_t b = 0; b < 1 + random() % 3; ++b) {
          const uint32_t off = (random() % (size / 4)) * 4;
          n.blocks_.push_back({base + off, std::min<uint32_t>(size - off, 4 + (random() % 16) * 4)});
        }
      }
    }
    if (round % 50 == 0)  // a few near the top of the address space
      g.Add(0xFFFFFFF0u - (random() % 8) * 4, 0x40, Authority::kGapFill);
    if (!Same(g)) {
      Check(false, "a random graph differs from the pair loop");
      break;
    }
  }

  std::printf("gapfill_scan_test: %s\n", failures ? "FAILED" : "all pass (400 random graphs the same as the pair loop)");
  return failures ? 1 : 0;
}
