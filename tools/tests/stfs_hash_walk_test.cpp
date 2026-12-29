// Test of sdk/src/filesystem/devices/stfs_hash_walk.h (port 1477): the same entry, the same reads in the same order and the
// same tables kept as the form before, for random packages, blocks and failing reads.
//   clang++ -std=c++20 -O2 -o t tools/tests/stfs_hash_walk_test.cpp && ./t
#include <cstdio>
#include <cstdlib>
#include <random>
#include <unordered_map>
#include <vector>

#include "../../sdk/src/filesystem/devices/stfs_hash_walk.h"

struct Entry {
  uint32_t v;
  bool levelN_active_index() const { return v & 1; }
};
struct Table {
  Entry entries[170];
};
constexpr uint32_t kBlocks[3] = {170, 28900, 4913000};
constexpr size_t kBlockSize = 0x1000;

struct Package {
  uint32_t total;
  bool read_only, second_root;
  uint32_t fail;  // one read in `fail` fails (0: none)
  size_t Offset(uint32_t block, uint32_t level) const { return ((level + 1ull) << 40) + (size_t(block / kBlocks[level]) << 14); }
  bool Read(size_t offset, Table* out) const {
    std::mt19937 r(uint32_t(offset >> 12) * 2654435761u + uint32_t(offset >> 40));
    if (fail && r() % fail == 0) return false;
    for (auto& e : out->entries) e.v = r();
    return true;
  }
};
struct State {
  std::unordered_map<size_t, Table> kept;
  std::vector<std::pair<size_t, uint32_t>> reads;
};

static const Entry* Before(const Package& p, State& s, uint32_t block) {
  size_t second = p.second_root ? kBlockSize : 0;
  const auto at0 = p.Offset(block, 0);
  if (!s.kept.count(at0)) {
    if (p.read_only) {
      second = 0;
    } else if (p.total > kBlocks[0]) {
      const auto at1 = p.Offset(block, 1);
      if (!s.kept.count(at1)) {
        if (p.total > kBlocks[1]) {
          const auto at2 = p.Offset(block, 2);
          if (!s.kept.count(at2)) {
            Table t;
            s.reads.push_back({at2 + second, 2});
            if (!p.Read(at2 + second, &t)) return nullptr;
            s.kept[at2] = t;
          }
          second = s.kept[at2].entries[(block / kBlocks[1]) % kBlocks[0]].levelN_active_index() ? kBlockSize : 0;
        }
        Table t;
        s.reads.push_back({at1 + second, 1});
        if (!p.Read(at1 + second, &t)) return nullptr;
        s.kept[at1] = t;
      }
      second = s.kept[at1].entries[(block / kBlocks[0]) % kBlocks[0]].levelN_active_index() ? kBlockSize : 0;
    }
    Table t;
    s.reads.push_back({at0 + second, 0});
    if (!p.Read(at0 + second, &t)) return nullptr;
    s.kept[at0] = t;
  }
  return &s.kept[at0].entries[block % kBlocks[0]];
}

static const Entry* Now(const Package& p, State& s, uint32_t block) {
  return rex::filesystem::StfsWalkToHash(
      block, p.total, p.read_only, p.second_root, kBlocks, [&](uint32_t level) { return p.Offset(block, level); },
      [&](size_t offset) -> Table* {
        const auto it = s.kept.find(offset);
        return it == s.kept.end() ? nullptr : &it->second;
      },
      [&](size_t offset, bool second, uint32_t level) -> Table* {
        s.reads.push_back({offset + (second ? kBlockSize : 0), level});
        Table t;
        if (!p.Read(offset + (second ? kBlockSize : 0), &t)) return nullptr;
        return &(s.kept[offset] = t);
      });
}

int main() {
  std::mt19937 r(1477);
  size_t asked = 0, wrong = 0;
  for (int i = 0; i < 1500; ++i) {
    Package p;
    const uint32_t sizes[] = {1, 169, 170, 171, 28899, 28900, 28901, 60000, 4913000, 6000000};
    p.total = i % 3 ? sizes[r() % 10] : r() % 100000 + 1;
    p.read_only = r() % 3 == 0;
    p.second_root = r() % 2;
    p.fail = r() % 2 ? 2 + r() % 6 : 0;
    State a, b;
    uint32_t block = r() % p.total;
    for (int k = 0; k < 200; ++k) {
      const Entry* x = Before(p, a, block);
      const Entry* y = Now(p, b, block);
      ++asked;
      if (!x != !y || (x && x->v != y->v) || a.reads != b.reads || a.kept.size() != b.kept.size()) ++wrong;
      block = k % 4 ? (block + 1) % p.total : r() % p.total;
    }
  }
  std::printf("%zu asked, %zu wrong\n", asked, wrong);
  return wrong ? 1 : 0;
}
