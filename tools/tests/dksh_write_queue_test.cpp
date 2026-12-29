// Port 1147: gpu/dksh_write_queue.h, the DKSH cache's records written behind. Stores and lookups from several threads against two
// threads that write (the cache's own and a save), a slow card, a failing one:
//   - a record is found from the moment it was stored, in memory or through the index, whole, at every time;
//   - the file holds each record once and whole, in one run after the records that were there (what LoadCache walks);
//   - no lookup waits for the card; nothing stops for good (the test would not end: a watchdog says so);
//   - after a failed write nothing more is written, and nothing is left waiting.
//   clang++ -std=c++20 -O2 -I app/src tools/tests/dksh_write_queue_test.cpp -o t && ./t
#include <algorithm>
#include <atomic>
#include <chrono>
#include <cstdlib>
#include <string>
#include <thread>

#include "renut_engine/gpu/dksh_write_queue.h"

using namespace banjo::renut_gpu;

struct Cache {  // DkshCache's fields the header uses
  std::mutex mutex, file_mutex, write_turn;
  FILE *file = nullptr;
  std::unordered_map<uint64_t, std::pair<long, uint32_t>> index;
  long end = 0;
  bool read_only = false;
  uint64_t added = 0;
  DkshWriteQueue waiting;
};

static std::vector<uint8_t> RecordOf(uint64_t key) {
  std::vector<uint8_t> v(64 + key * 37 % 900);
  for (size_t i = 0; i < v.size(); ++i)
    v[i] = uint8_t(key * 31 + i * (key % 7 + 1));
  return v;
}
static std::atomic<int> bad{0};
static void Check(bool ok, const char *what) {
  if (!ok && bad.fetch_add(1) < 10)
    std::printf("FAILED: %s\n", what);
}
// A store as banjo_renut_deko3d.cpp's. True: queued.
static bool Store(Cache &c, uint64_t key) {
  std::lock_guard<std::mutex> lock(c.mutex);
  if (!c.file || c.read_only || c.index.count(key) || c.waiting.Has(key))
    return false;
  return c.waiting.Add(key, RecordOf(key));
}
// 1 found and right, 0 not there, -1 wrong bytes.
static int Lookup(Cache &c, uint64_t key, const std::string &path) {
  std::pair<long, uint32_t> at;
  {
    std::lock_guard<std::mutex> lock(c.mutex);
    if (const auto w = c.waiting.Find(key))
      return *w == RecordOf(key) ? 1 : -1;
    const auto it = c.index.find(key);
    if (it == c.index.end())
      return 0;
    at = it->second;
  }
  FILE *f = std::fopen(path.c_str(), "rb");
  std::vector<uint8_t> v(at.second);
  const bool read = f && std::fseek(f, at.first, SEEK_SET) == 0 && std::fread(v.data(), 1, v.size(), f) == v.size();
  if (f)
    std::fclose(f);
  return read && v == RecordOf(key) ? 1 : -1;
}

int main() {
  std::thread([] {
    std::this_thread::sleep_for(std::chrono::seconds(60));
    std::printf("dksh_write_queue_test: FAILED (stopped for good)\n");
    std::fflush(stdout);
    std::_Exit(2);
  }).detach();
  const std::string path = "dksh_write_queue_test.tmp";
  constexpr uint64_t kThreads = 4, kKeys = 1500;
  {
    Cache c;
    c.file = std::fopen(path.c_str(), "w+b");
    const char head[24] = "BDKC";
    std::fwrite(head, 1, sizeof(head), c.file);
    std::fflush(c.file);
    c.end = sizeof(head);
    std::atomic<bool> stop{false};
    std::atomic<uint64_t> queued{0};
    std::vector<std::thread> threads;
    for (uint64_t t = 0; t < kThreads; ++t)
      threads.emplace_back([&, t] {
        for (uint64_t k = 0; k < kKeys; ++k) {
          const uint64_t key = (k * 7 + t) % kKeys + 1;  // every thread stores every key: once in the file
          queued += Store(c, key);
          Check(Lookup(c, key, path) == 1, "a stored record is found");
          Check(Lookup(c, key + 1000000, path) == 0, "an unknown one is not");
        }
      });
    std::thread writer([&] {
      while (!stop)
        WriteWaitingRecords(c);
    });
    std::thread saver([&] {
      while (!stop) {
        WriteWaitingRecords(c);
        std::lock_guard<std::mutex> lock(c.mutex);  // SaveShaderCache's order
        std::lock_guard<std::mutex> file_lock(c.file_mutex);
        std::fflush(c.file);
      }
    });
    for (auto &t : threads)
      t.join();
    stop = true;
    writer.join();
    saver.join();
    WriteWaitingRecords(c);
    Check(queued == kKeys && c.added == kKeys && c.index.size() == kKeys, "each record queued and written once");
    Check(c.waiting.Count() == 0 && c.waiting.BytesWaiting() == 0, "nothing left waiting");
    // The walk of the file.
    std::fseek(c.file, 0, SEEK_END);
    Check(std::ftell(c.file) == c.end, "the file ends with the last record");
    std::fseek(c.file, 24, SEEK_SET);
    size_t records = 0;
    for (long at = 24; at < c.end;) {
      uint64_t key = 0;
      uint32_t size = 0;
      if (std::fread(&key, 8, 1, c.file) != 1 || std::fread(&size, 4, 1, c.file) != 1 || size > 4096) {
        Check(false, "a record's head");
        break;
      }
      std::vector<uint8_t> v(size);
      Check(std::fread(v.data(), 1, size, c.file) == size && v == RecordOf(key), "a record's bytes");
      Check(c.index[key] == std::pair<long, uint32_t>(at + 12, size), "its place in the index");
      at += 12 + long(size);
      ++records;
    }
    Check(records == kKeys, "every record in the file once");
    // A card that does not answer: whoever holds the file, lookups and stores go on.
    {
      std::lock_guard<std::mutex> card(c.file_mutex);
      Check(Store(c, 5000001), "a store while the card is busy");
      std::thread waiting([&] { WriteWaitingRecords(c); });
      std::this_thread::sleep_for(std::chrono::milliseconds(50));
      const auto t0 = std::chrono::steady_clock::now();
      Check(Lookup(c, 5000001, path) == 1 && Store(c, 5000002) && Lookup(c, 5000002, path) == 1, "lookups while the card is busy");
      Check(std::chrono::steady_clock::now() - t0 < std::chrono::seconds(1), "they do not wait");
      waiting.detach();
    }
    while (true) {
      WriteWaitingRecords(c);
      std::lock_guard<std::mutex> lock(c.mutex);
      if (!c.waiting.Count())
        break;
    }
    Check(c.added == kKeys + 2 && Lookup(c, 5000001, path) == 1 && Lookup(c, 5000002, path) == 1, "written afterwards");
    std::lock_guard<std::mutex> turn(c.write_turn);  // the detached thread is out
    std::fclose(c.file);
  }
  {  // The write fails (a handle that cannot write).
    Cache c;
    c.file = std::fopen(path.c_str(), "rb");
    c.end = 24;
    Check(Store(c, 1) && Store(c, 2), "stores");
    Check(WriteWaitingRecords(c) == 0 && c.read_only && c.waiting.Count() == 0 && c.index.empty() && c.end == 24, "given up");
    Check(!Store(c, 3) && WriteWaitingRecords(c) == 0, "no more are taken");
    std::fclose(c.file);
  }
  {  // Too much waiting: the store writes it itself.
    DkshWriteQueue q;
    const std::vector<uint8_t> big(5u << 20);
    Check(q.Add(1, big) && q.Add(2, big) && q.Add(3, big) && !q.Add(4, big) && !q.Has(4) && q.Count() == 3, "the most that waits");
    q.Done(1);
    Check(!q.Has(1) && q.Has(2) && q.Waiting().front().first == 2 && q.Add(4, big), "room again");
    q.Done(100);
    Check(q.Count() == 0 && q.BytesWaiting() == 0, "all done");
  }
  std::remove(path.c_str());
  std::printf("dksh_write_queue_test: %s\n", bad ? "FAILED" : "ok");
  std::fflush(stdout);
  std::_Exit(bad != 0);
}
