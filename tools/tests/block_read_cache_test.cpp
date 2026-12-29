// Port 1017: rex/filesystem/block_read_cache.h against a file in memory.
//  - every read gives the file's own bytes, for any offset and size, over the end too, with a card that answers in short
//    pieces, from three threads at once with a fourth reading ahead, and with a limit that throws blocks out all the time;
//  - the lock is not held during a read of the card;
//  - a failed read is told, and nothing of it stays; a request over half the limit and a switched-off cache are refused;
//  - a block read ahead is used, and one still queued is taken back by a reader who gets there first.
//
// Build: clang++ -std=c++20 -O2 -static -I sdk/include tools/tests/block_read_cache_test.cpp -o brc && ./brc
#include "rex/filesystem/block_read_cache.h"

#include <atomic>
#include <cstdio>
#include <random>
#include <thread>

using rex::filesystem::BlockReadCache;

int main() {
  int failures = 0;
  auto check = [&](bool ok, const char* what) { if (!ok) { std::printf("FAIL: %s\n", what); ++failures; } };
  std::vector<uint8_t> file(1'000'003);
  std::mt19937 random(1);
  for (auto& b : file) b = uint8_t(random());
  std::atomic<uint64_t> card_reads{0};
  auto card = [&](uint64_t offset, uint8_t* out, size_t size, size_t* got) {  // at most 5000 bytes at a time
    ++card_reads;
    *got = offset < file.size() ? std::min({size, size_t(5000), size_t(file.size() - offset)}) : 0;
    std::memcpy(out, file.data() + offset, *got);
    return true;
  };
  auto same = [&](BlockReadCache& cache, uint64_t offset, size_t size, bool ahead) {
    std::vector<uint8_t> out(size, 0xEE);
    size_t got = 0;
    bool wants = false;
    if (!cache.Read(7, offset, out, &got, card, ahead, &wants)) return false;
    if (wants) cache.WakeAhead();
    const size_t expected = offset < file.size() ? std::min<size_t>(size, file.size() - offset) : 0;
    return got == expected && std::equal(out.begin(), out.begin() + got, file.begin() + std::min<size_t>(offset, file.size()));
  };

  {
    BlockReadCache cache;
    cache.Configure(256 << 10, 16 << 10, 1);
    std::thread ahead([&] {
      std::vector<uint8_t> buffer;
      while (const auto a = cache.TakeAhead()) cache.ReadAhead(*a, buffer, card);
    });
    std::atomic<int> wrong{0};
    std::vector<std::thread> readers;
    for (int t = 0; t < 3; ++t) {
      readers.emplace_back([&, t] {
        std::mt19937 r(t + 10);
        uint64_t at = 0;
        for (int i = 0; i < 20000; ++i) {
          at = r() % 4 ? at + r() % 20000 : r() % (file.size() + 100);  // mostly onwards
          if (at > file.size() + 100) at = 0;
          wrong += !same(cache, at, 1 + r() % 60000, true);
        }
      });
    }
    for (auto& t : readers) t.join();
    cache.Stop();
    ahead.join();
    const auto s = cache.ReadStats();
    check(wrong == 0, "every read right, with evictions, short pieces and reads ahead");
    check(s.evicted > 0 && s.ahead_used > 0 && s.bytes <= (256 << 10), "it evicted, read ahead, and kept the limit");
  }
  {
    BlockReadCache cache;
    cache.Configure(1 << 20, 64 << 10, 0);
    check(same(cache, 100, 46, false) && same(cache, 5000, 46, false) && same(cache, file.size() - 3, 10, false), "small pieces");
    const uint64_t before = card_reads;
    check(same(cache, 200, 60000, false) && card_reads == before, "a second read costs the card nothing");
    check(!same(cache, 0, (512 << 10) + (65 << 10), false), "over half the limit: refused");
    std::vector<uint8_t> out(100);
    size_t got = 0;
    int calls = 0;
    auto broken = [&](uint64_t, uint8_t* o, size_t, size_t* n) { *o = 1; *n = 1; return ++calls < 3; };
    check(!cache.Read(9, 0, out, &got, broken, false, nullptr), "a failing card is told");
    auto fine = [&](uint64_t offset, uint8_t* o, size_t size, size_t* n) { return card(offset, o, size, n); };
    check(cache.Read(9, 0, out, &got, fine, false, nullptr) && got == 100 && out[0] == file[0], "and nothing of it was kept");
    check(!cache.Read(0, 0, out, &got, fine, false, nullptr), "no id: refused");
    // Another thread's read ends while this one is in the card.
    bool reached = false;
    auto slow = [&](uint64_t offset, uint8_t* o, size_t size, size_t* n) {
      std::thread other([&] { reached = same(cache, 100, 46, false); });
      other.join();
      return card(offset, o, size, n);
    };
    check(cache.Read(11, 0, out, &got, slow, false, nullptr) && reached, "the lock is free during a card read");
  }
  {
    BlockReadCache cache;
    cache.Configure(1 << 20, 4 << 10, 1);
    bool wants = false;
    std::vector<uint8_t> out(10), buffer;
    size_t got = 0;
    cache.Read(7, 0, out, &got, card, true, &wants);
    check(wants && same(cache, 4096, 10, true) && cache.ReadStats().ahead_taken_back == 1, "a queued block taken back");
    const auto a = cache.TakeAhead();
    check(a && a->block == 2, "then the block after it is asked for");
    cache.ReadAhead(*a, buffer, card);
    const uint64_t before = card_reads;
    check(same(cache, 8192, 10, true) && card_reads == before && cache.ReadStats().ahead_used == 1, "and used from RAM");
    BlockReadCache off;
    check(!same(off, 0, 10, false), "a cache without a limit is off");
  }
  if (failures == 0) std::printf("block_read_cache_test: ok\n");
  return failures ? 1 : 0;
}
