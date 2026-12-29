#!/usr/bin/env python3
"""Port 1466: a listener without notifications is answered from its count (sdk/include/rex/system/xnotifylistener.h).

The class of the header and the functions of xnotifylistener.cpp are compiled as they are, with small stand-ins for the kernel
around them, and driven: nothing in it, one, many, more than are taken, by "any" and by id, ids the mask or the version turns
away, a saved state, 400,000 random calls beside the form before (the list alone asked, always in the region), and two threads
that queue while two take: nothing is lost, taken twice or out of order, and an empty listener does not enter the region.

    python tools/tests/notify_listener_count_test.py        (needs clang++: devkitPro's msys2 clang64, or on PATH)
"""
import os
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

HEAD = r"""
#include <atomic>
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <deque>
#include <memory>
#include <mutex>
#include <random>
#include <thread>
#include <vector>
#define REXCVAR_GET(name) g_key
#define REXSYS_INFO(...) (void)0
#define assert_false(x) (void)0
#define assert_not_null(x) (void)0
#define static_assert_size(a, b) static_assert(sizeof(a) == (b))
static bool g_key = true;
static std::atomic<unsigned> g_entered{0};
namespace rex {
template <typename F> bool LatchedFlag(std::atomic<int8_t>&, F read) { return read(); }  // (read again at every use)
namespace stream {
struct ByteStream {
  std::vector<uint8_t> bytes; size_t at = 0;
  template <typename T> void Write(T v) { const auto* p = reinterpret_cast<const uint8_t*>(&v); bytes.insert(bytes.end(), p, p + sizeof(T)); }
  template <typename T> T Read() { T v; std::memcpy(&v, &bytes[at], sizeof(T)); at += sizeof(T); return v; }
};
}
namespace thread {
struct WaitHandle { virtual ~WaitHandle() = default; };
struct Event : WaitHandle {
  std::atomic<bool> signaled{false};
  static std::unique_ptr<Event> CreateManualResetEvent(bool) { return std::make_unique<Event>(); }
  void Set() { signaled = true; }
  void Reset() { signaled = false; }
};
struct global_critical_region {
  static std::recursive_mutex& mutex() { static std::recursive_mutex m; return m; }
  std::unique_lock<std::recursive_mutex> Acquire() { ++g_entered; return std::unique_lock<std::recursive_mutex>(mutex()); }
};
}
namespace system {
using XNotificationID = uint32_t;
class XNotifyListener;
struct KernelState { void RegisterNotifyListener(XNotifyListener*) {} };
template <typename T> struct object_ref { explicit object_ref(T* p) : p(p) {} std::unique_ptr<T> p; T* operator->() { return p.get(); } };
struct XObject {
  enum class Type { NotifyListener };
  XObject(KernelState* k, Type) : kernel_state_(k) {}
  virtual ~XObject() = default;
  uint32_t handle() const { return 0; }
  void SaveObject(stream::ByteStream*) {}
  void RestoreObject(stream::ByteStream*) {}
  virtual thread::WaitHandle* GetWaitHandle() { return nullptr; }
  bool Signaled() { return static_cast<thread::Event*>(GetWaitHandle())->signaled; }
  KernelState* kernel_state_;
};
"""

MAIN = r"""
}  // namespace system
}  // namespace rex
using rex::system::XNotifyListener;

struct Before {  // the form before port 1466
  std::deque<std::pair<uint32_t, uint32_t>> list; bool signaled = false;
  void Put(uint32_t id, uint32_t data, uint64_t mask, uint32_t version) {
    if (!(mask >> ((id >> 25) & 63) & 1) || ((id >> 16) & 511) > version) return;
    list.push_back({id, data}); signaled = true;
  }
  bool Any(uint32_t* id, uint32_t* data) {
    if (list.empty()) return false;
    *id = list.front().first; *data = list.front().second; list.pop_front();
    if (list.empty()) signaled = false;
    return true;
  }
  bool One(uint32_t id, uint32_t* data) {
    if (list.empty()) return false;
    for (auto it = list.begin(); it != list.end(); ++it) {
      if (it->first != id) continue;
      *data = it->second; list.erase(it);
      if (list.empty()) signaled = false;
      return true;
    }
    if (g_key) signaled = false;
    return false;
  }
};

static int bad = 0;
#define CHECK(x) do { if (!(x)) { if (++bad < 20) std::printf("FAILED line %d: %s\n", __LINE__, #x); } } while (0)

int main() {
  rex::system::KernelState kernel;
  constexpr uint64_t kMask = 0b1011; constexpr uint32_t kVersion = 2;
  const auto Id = [](uint32_t area, uint32_t version, uint32_t local) { return area << 25 | version << 16 | local; };
  uint32_t id = 77, data = 78;
  {
    XNotifyListener l(&kernel); l.Initialize(kMask, kVersion);
    // Empty: false, the answers untouched, the region not entered.
    const unsigned entered = g_entered;
    CHECK(!l.DequeueNotification(&id, &data)); CHECK(!l.DequeueNotification(Id(0, 0, 1), &data));
    CHECK(id == 77 && data == 78 && g_entered == entered && !l.Signaled());
    // Turned away: still empty.
    l.EnqueueNotification(Id(2, 0, 1), 1); l.EnqueueNotification(Id(0, 3, 1), 1);
    CHECK(!l.DequeueNotification(&id, &data) && g_entered == entered && !l.Signaled());
    // One, and empty again.
    l.EnqueueNotification(Id(0, 0, 1), 5); CHECK(l.Signaled());
    CHECK(l.DequeueNotification(&id, &data) && id == Id(0, 0, 1) && data == 5 && !l.Signaled());
    CHECK(!l.DequeueNotification(&id, &data));
    // Many, some taken from the middle, saved and restored, then all.
    for (uint32_t i = 0; i < 1000; ++i) l.EnqueueNotification(Id(i & 1, i % 3, i), i);
    for (uint32_t i = 300; i < 400; ++i) CHECK(l.DequeueNotification(Id(i & 1, i % 3, i), &data) && data == i);
    rex::stream::ByteStream s; l.Save(&s);
    auto r = XNotifyListener::Restore(&kernel, &s);
    CHECK(s.at == s.bytes.size() && r->mask() == kMask && r->max_version() == kVersion);
    for (uint32_t i = 0; i < 1000; ++i) {
      if (i >= 300 && i < 400) continue;
      CHECK(l.DequeueNotification(&id, &data) && id == Id(i & 1, i % 3, i) && data == i);
      CHECK(r->DequeueNotification(&id, &data) && id == Id(i & 1, i % 3, i) && data == i);
    }
    CHECK(!l.DequeueNotification(&id, &data) && !r->DequeueNotification(&id, &data) && !l.Signaled());
  }
  std::mt19937 rng(1466);
  for (int key = 0; key < 2; ++key) {
    g_key = key != 0;
    XNotifyListener l(&kernel); l.Initialize(kMask, kVersion); Before b;
    for (int i = 0; i < 200000; ++i) {
      const uint32_t n = Id(rng() % 4, rng() % 4, rng() % 3), what = rng() % 8;
      uint32_t a = 1, c = 2, d = 1, e = 2;
      if (what < ((i >> 10 & 1) ? 5u : 2u)) { const uint32_t v = rng(); l.EnqueueNotification(n, v); b.Put(n, v, kMask, kVersion); }
      else if (what & 1) { CHECK(l.DequeueNotification(n, &c) == b.One(n, &e)); }
      else { CHECK(l.DequeueNotification(&a, &c) == b.Any(&d, &e)); }
      CHECK(a == d && c == e && l.Signaled() == b.signaled);
    }
  }
  {  // Threads: every notification comes out once, those of one thread in their order for each reader.
    XNotifyListener l(&kernel); l.Initialize(kMask, kVersion);
    constexpr uint32_t kEach = 60000; std::atomic<uint32_t> taken{0}; std::vector<std::atomic<uint8_t>> seen(2 * kEach);
    std::vector<std::thread> t;
    for (uint32_t w = 0; w < 2; ++w) t.emplace_back([&, w] { for (uint32_t i = 0; i < kEach; ++i) { l.EnqueueNotification(Id(w, 0, 1), i); if (!(i % 64)) std::this_thread::yield(); } });
    for (int k = 0; k < 2; ++k) t.emplace_back([&] {
      int64_t last[2] = {-1, -1}; uint32_t i, v;
      while (taken < 2 * kEach) {
        if (!l.DequeueNotification(&i, &v)) { std::this_thread::yield(); continue; }
        const uint32_t w = i >> 25; if (w > 1 || v >= kEach) { ++bad; continue; }
        if (int64_t(v) <= last[w] || seen[w * kEach + v].exchange(1)) ++bad;
        last[w] = v; ++taken;
      }
    });
    for (auto& x : t) x.join();
    CHECK(!l.DequeueNotification(&id, &data) && !l.Signaled());
  }
  std::printf(bad ? "%d FAILED\n" : "notify_listener_count_test: ok\n", bad);
  return bad != 0;
}
"""


def main():
    header = open(os.path.join(ROOT, 'sdk/include/rex/system/xnotifylistener.h'), encoding='utf-8').read()
    source = open(os.path.join(ROOT, 'sdk/src/system/xnotifylistener.cpp'), encoding='utf-8').read()
    space = 'namespace rex::system {'
    parts = [t[t.index(space) + len(space):t.rindex('}  // namespace rex::system')] for t in (header, source)]
    cxx = shutil.which('clang++') or 'C:/devkitPro/msys2/clang64/bin/clang++.exe'
    with tempfile.TemporaryDirectory() as folder:
        cpp, exe = os.path.join(folder, 't.cpp'), os.path.join(folder, 't.exe')
        open(cpp, 'w', encoding='utf-8').write(HEAD + parts[0] + parts[1] + MAIN)
        env = dict(os.environ, PATH=os.path.dirname(cxx) + os.pathsep + os.environ['PATH'])
        if subprocess.run([cxx, '-std=c++23', '-O2', '-pthread', '-o', exe, cpp], env=env).returncode:
            return 1
        return subprocess.run([exe], env=env).returncode


if __name__ == '__main__':
    sys.exit(main())
