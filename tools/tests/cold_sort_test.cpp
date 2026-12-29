// tools/tests/cold_sort_test.py: rex::ColdSort leaves the elements in the same order as std::sort (libstdc++), equal ones too, and
// calls the comparison with the same pairs in the same order.
#include <algorithm>
#include <cstdint>
#include <cstdio>
#include <random>
#include <string>
#include <vector>

#include <rex/cold_sort.h>

#include "../../sdk/src/core/cold_sort.cpp"

static uint64_t g_failed = 0, g_done = 0;

template <size_t N>
struct Element {
  uint32_t key;
  uint32_t serial;
  uint8_t more[N];
  bool operator==(const Element&) const = default;
};

template <size_t N>
void Run(std::mt19937_64& random, size_t count, uint32_t keys, int shape) {
  std::vector<Element<N>> a(count);
  for (size_t i = 0; i < count; ++i) {
    a[i].serial = uint32_t(i);
    a[i].key = shape == 0 ? uint32_t(random() % keys) : shape == 1 ? uint32_t(i) : shape == 2 ? uint32_t(count - i) : uint32_t(i % 2 ? i : count / 2 + i);
    for (uint8_t& b : a[i].more) b = uint8_t(random());
  }
  if (shape == 3) {  // median-of-three's worst case: past the depth limit
    for (size_t i = 0; i < count; ++i) a[i].key = uint32_t(i);
    for (size_t i = count / 2; i-- > 1;) std::swap(a[i * 2 % count].key, a[i].key);
  }
  auto b = a;
  std::vector<uint64_t> calls_a, calls_b;
  std::sort(a.begin(), a.end(), [&](const Element<N>& x, const Element<N>& y) { calls_a.push_back(uint64_t(x.serial) << 32 | y.serial); return x.key < y.key; });
  rex::ColdSort(b.begin(), b.end(), [&](const Element<N>& x, const Element<N>& y) { calls_b.push_back(uint64_t(x.serial) << 32 | y.serial); return x.key < y.key; });
  ++g_done;
  if (!(a == b) || calls_a != calls_b) ++g_failed;
}

// An element that is no plain data: ColdSortWhole against std::sort (same comparisons too), ColdStableSort against
// std::stable_sort, and that for plain data as well.
struct Whole {
  std::string key;
  uint32_t serial;
  bool operator==(const Whole&) const = default;
};
void RunWhole(std::mt19937_64& random, size_t count, uint32_t keys) {
  std::vector<Whole> a(count);
  for (size_t i = 0; i < count; ++i) {
    const uint32_t k = uint32_t(random() % keys);
    a[i] = {k % 3 ? std::to_string(k) : "a text that does not fit in the string itself, " + std::to_string(k), uint32_t(i)};
  }
  auto b = a, c = a, d = a;
  std::vector<uint64_t> calls_a, calls_b;
  std::sort(a.begin(), a.end(), [&](const Whole& x, const Whole& y) { calls_a.push_back(uint64_t(x.serial) << 32 | y.serial); return x.key < y.key; });
  rex::ColdSortWhole(b.begin(), b.end(), [&](const Whole& x, const Whole& y) { calls_b.push_back(uint64_t(x.serial) << 32 | y.serial); return x.key < y.key; });
  const auto less = [](const Whole& x, const Whole& y) { return x.key < y.key; };
  std::stable_sort(c.begin(), c.end(), less);
  rex::ColdStableSort(d.begin(), d.end(), less);
  std::vector<std::pair<uint32_t, uint32_t>> e(count);
  for (size_t i = 0; i < count; ++i) e[i] = {uint32_t(random() % keys), uint32_t(i)};
  auto f = e;
  const auto by_key = [](const auto& x, const auto& y) { return x.first > y.first; };
  std::stable_sort(e.begin(), e.end(), by_key);
  rex::ColdStableSort(f.begin(), f.end(), by_key);
  g_done += 3;
  g_failed += (!(a == b) || calls_a != calls_b) + !(c == d) + !(e == f);
}

int main() {
  std::mt19937_64 random(1499);
  for (int round = 0; round < 6000; ++round) {
    const size_t count = round < 80 ? size_t(round) : random() % (round % 50 ? 90 : 4000);
    const uint32_t keys = 1u << random() % 14;
    const int shape = int(random() % 4);
    Run<1>(random, count, keys, shape);
    Run<8>(random, count, keys, shape);
    Run<33>(random, count, keys, shape);
    Run<200>(random, count, keys, shape);
    if (round % 4 == 0) RunWhole(random, count, keys);
  }
  // Killer sequences for the median of three: the depth limit is met, the heap sort runs.
  for (uint32_t n : {100u, 1000u, 20000u}) {
    std::vector<uint32_t> v(n), order(n);
    uint32_t gas = n, solid = 0, candidate = 0;
    for (uint32_t i = 0; i < n; ++i) order[i] = i, v[i] = gas;
    auto adversary = [&](uint32_t x, uint32_t y) {
      if (v[x] == gas && v[y] == gas) v[x == candidate ? x : y] = solid++;
      if (v[x] == gas) candidate = x; else if (v[y] == gas) candidate = y;
      return v[x] < v[y];
    };
    std::sort(order.begin(), order.end(), adversary);
    std::vector<uint32_t> a = v, b = v;
    size_t ca = 0, cb = 0;
    std::sort(a.begin(), a.end(), [&](uint32_t x, uint32_t y) { ++ca; return x < y; });
    rex::ColdSort(b.begin(), b.end(), [&](uint32_t x, uint32_t y) { ++cb; return x < y; });
    ++g_done;
    if (a != b || ca != cb) ++g_failed;
  }
  // The default comparison, plain types, pointers.
  std::vector<double> d(777), e;
  for (double& x : d) x = double(int64_t(random())) / 7;
  e = d;
  std::sort(d.begin(), d.end());
  rex::ColdSort(e.begin(), e.end());
  ++g_done;
  g_failed += d != e;
  rex::ColdSort(e.data(), e.data());
  std::printf("cold_sort_test: %llu arrays, %llu different: %s\n", (unsigned long long)g_done, (unsigned long long)g_failed, g_failed ? "FAILED" : "ok");
  return g_failed != 0;
}
