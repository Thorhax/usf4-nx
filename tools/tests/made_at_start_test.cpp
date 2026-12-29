// Port 1493: rex/made_at_start.h. The elements of a MadeAtStart<T> table are what T's own are, at the same places, and a read
// or a write through T goes to them.
#include <rex/made_at_start.h>

#include <cstdint>
#include <cstdio>
#include <vector>

struct Entry {
  uint64_t frame = UINT64_MAX;
  const void* key = nullptr;
  bool on = true;
  int8_t state = -1;
  uint32_t words[5];       // (no value of its own: zero in a table of the program)
  uint8_t bytes[40] = {};
  std::vector<int> list;
};
Entry g_plain[300];
rex::MadeAtStart<Entry> g_made[300];

struct One {
  int half = 1;
  uint32_t big[4096];
};
rex::MadeAtStart<One> g_one;

static int Differ(const Entry& a, const Entry& b) {
  int d = a.frame != b.frame || a.key != b.key || a.on != b.on || a.state != b.state || a.list != b.list;
  for (int i = 0; i < 5; ++i) d |= a.words[i] != b.words[i];
  for (int i = 0; i < 40; ++i) d |= a.bytes[i] != b.bytes[i];
  return d;
}

int main() {
  static_assert(sizeof(g_made) == sizeof(g_plain) && alignof(rex::MadeAtStart<Entry>) == alignof(Entry));
  int bad = 0;
  for (int i = 0; i < 300; ++i) bad += Differ(g_plain[i], g_made[i]);
  if (g_one.half != 1) ++bad;
  for (uint32_t w : g_one.big) bad += w != 0;
  Entry& e = g_made[7];
  e.frame = 5;
  e.list.push_back(3);
  bad += reinterpret_cast<const char*>(&e) != reinterpret_cast<const char*>(g_made) + 7 * sizeof(Entry);
  int seen = 0;
  for (const Entry& x : g_made) seen += x.frame == 5 && x.list.size() == 1;
  bad += seen != 1;
  g_made[7] = {};
  bad += Differ(g_plain[7], g_made[7]);
  std::printf("made_at_start_test: %d wrong: %s\n", bad, bad ? "FAILED" : "ok");
  return bad != 0;
}
