#!/usr/bin/env python3
"""Port 1293 (kernel_event_keeps_type): an event made by the kernel for the game knows its type.

Initialize, Query, Save and Restore of sdk/src/system/xevent.cpp are compiled as they are, with small stand-ins, and driven:
a manual-reset event answers type 0 and comes back from a saved state as one, an auto-reset one answers 1; both keep their
signal through a query and a save; native_header_ stays empty (kevent_guest_reset is about events in the game's memory only);
a state saved before (its byte says auto) is read as it was; with the key off everything is as before.

    python tools/tests/event_keeps_type_test.py        (needs clang++: devkitPro's msys2 clang64, or on PATH)
"""
import os
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SOURCE = os.path.join(ROOT, 'sdk', 'src', 'system', 'xevent.cpp')

HEAD = r"""
#include <chrono>
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <memory>
#include <vector>
static bool g_key = true;
#define REXCVAR_GET(name) g_key
#define REXSYS_DEBUG(...) (void)0
#define assert_false(x) (void)0
#define assert_not_null(x) (void)0
#define assert_always() (void)0
namespace rex::thread {
enum class WaitResult { kSuccess, kTimeout, kFailed };
struct Event {
  bool manual, signaled;
  static std::unique_ptr<Event> CreateManualResetEvent(bool s) { return std::unique_ptr<Event>(new Event{true, s}); }
  static std::unique_ptr<Event> CreateAutoResetEvent(bool s) { return std::unique_ptr<Event>(new Event{false, s}); }
  void Set() { signaled = true; }
  bool ReadState(bool* out) { *out = signaled; return true; }  // port 1298
};
static WaitResult Wait(Event* e, bool, std::chrono::milliseconds) {
  if (!e->signaled) return WaitResult::kTimeout;
  if (!e->manual) e->signaled = false;
  return WaitResult::kSuccess;
}
}
namespace stream {
struct ByteStream {
  std::vector<uint8_t> bytes; size_t at = 0;
  template <typename T> void Write(T v) { bytes.push_back(uint8_t(v)); }
  template <typename T> T Read() { return T(bytes[at++]); }
};
}
struct KernelState {};
struct X_KEVENT {};
struct X_DISPATCH_HEADER;
template <typename T> using object_ref = std::unique_ptr<T>;
struct XEvent {
  explicit XEvent(KernelState*) {}
  template <typename T> void CreateNative() {}
  uint32_t handle() const { return 0; }
  void SaveObject(stream::ByteStream*) {}
  void RestoreObject(stream::ByteStream*) {}
  void Initialize(bool manual_reset, bool initial_state);
  void Query(uint32_t* out_type, uint32_t* out_state);
  bool Signaled();
  bool Save(stream::ByteStream* stream);
  static object_ref<XEvent> Restore(KernelState* kernel_state, stream::ByteStream* stream);
  KernelState* kernel_state_ = nullptr;
  bool manual_reset_ = false;
  X_DISPATCH_HEADER* native_header_ = nullptr;
  std::unique_ptr<rex::thread::Event> event_;
};
"""

MAIN = r"""
int main() {
  int bad = 0, cases = 0;
  auto check = [&](bool ok, const char* what) { ++cases; if (!ok) { std::printf("FAIL: %s\n", what); ++bad; } };
  for (int key = 1; key >= 0; --key) for (int manual = 0; manual < 2; ++manual) for (int on = 0; on < 2; ++on) {
    g_key = key;
    XEvent e(nullptr);
    e.Initialize(manual, on);
    check(e.event_->manual == bool(manual) && e.event_->signaled == bool(on), "the host event's kind and first state");
    check(!e.native_header_, "no header of the game's");
    uint32_t type = 9, state = 9;
    e.Query(&type, &state);
    check(type == (key && manual ? 0u : 1u), "the type answered");
    check(state == uint32_t(on) && e.event_->signaled == bool(on), "the state answered, the signal kept");
    stream::ByteStream s;
    e.Save(&s);
    check(e.event_->signaled == bool(on), "the signal kept through a save");
    check(s.bytes.size() == 2 && s.bytes[0] == on, "the stream's form");
    auto back = XEvent::Restore(nullptr, &s);
    check(back->event_->manual == bool(key && manual) && back->event_->signaled == bool(on), "restored");
    back->Query(&type, &state);
    check(type == (key && manual ? 0u : 1u) && state == uint32_t(on), "restored: the type answered");
  }
  g_key = true;
  stream::ByteStream old;
  old.bytes = {1, 0};
  auto back = XEvent::Restore(nullptr, &old);
  check(!back->event_->manual && back->event_->signaled && !back->manual_reset_, "a state saved before");
  std::printf("event_keeps_type_test: %d cases, %s\n", cases, bad ? "FAIL" : "ok");
  return bad != 0;
}
"""


def function(text, head):
    a = text.index(head)
    return text[a:text.index('\n}\n', a) + 3]


def main():
    text = open(SOURCE, encoding='utf-8').read()
    at = text.index('REXCVAR_DEFINE_BOOL(kernel_event_keeps_type, true, "Kernel",')
    assert at < text.index('void XEvent::Initialize(')
    parts = [function(text, h) for h in ('void XEvent::Initialize(', 'bool XEvent::Signaled(', 'void XEvent::Query(', 'bool XEvent::Save(',
                                         'object_ref<XEvent> XEvent::Restore(')]
    clang = shutil.which('clang++') or r'C:\devkitPro\msys2\clang64\bin\clang++.exe'
    env = dict(os.environ)
    env['PATH'] = os.path.dirname(clang) + os.pathsep + env.get('PATH', '')
    with tempfile.TemporaryDirectory() as tmp:
        cpp, exe = os.path.join(tmp, 't.cpp'), os.path.join(tmp, 't.exe')
        with open(cpp, 'w', encoding='utf-8') as f:
            f.write(HEAD + '\n'.join(parts) + MAIN)
        subprocess.run([clang, '-std=c++20', '-O1', '-static', '-w', cpp, '-o', exe], check=True, env=env)
        return subprocess.run([exe]).returncode


if __name__ == '__main__':
    sys.exit(main())
