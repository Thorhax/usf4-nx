#!/usr/bin/env python3
"""Port 1298 (kernel_event_state_read): asking for an event's state changes nothing.

XEvent::Signaled, Query and Save of sdk/src/system/xevent.cpp are compiled as they are and run on two real events: Windows'
own (Win32Event of threading_win.cpp, its NtQueryEvent included) and the lock and byte of the Switch's (Set, Reset and State
as threading_posix.cpp has them). For both kinds, manual and auto reset:
 - the state answered is right, and stays: no wait and no Set is made;
 - a thread that resets between the old form's wait and its Set: undone with the key off (as before), kept with it on;
 - four seconds of two threads that ask while a third sets, resets, polls and pulses: a reset stays, one Set lets one poll
   through and not two;
 - a platform that cannot tell falls back to the old form.

    python tools/tests/event_state_read_test.py        (Windows; needs clang++: devkitPro's msys2 clang64, or on PATH)
"""
import os
import re
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def read(path):
    return open(os.path.join(ROOT, path), encoding='utf-8').read()


HEAD = r"""
#include <windows.h>
#include <atomic>
#include <chrono>
#include <cstdint>
#include <cstdio>
#include <functional>
#include <memory>
#include <mutex>
#include <thread>
#include <vector>
static bool g_key = true;
static std::atomic<int> g_waits{0}, g_sets{0};
static std::function<void()> g_between;  // run between a wait and what follows it
#define REXCVAR_GET(name) g_key
#define REXSYS_DEBUG(...) (void)0
namespace rex::thread {
enum class WaitResult { kSuccess, kTimeout, kFailed };
struct Event {
  virtual ~Event() = default;
  virtual void Set() = 0;
  virtual void Reset() = 0;
  virtual void Pulse() = 0;
  virtual bool ReadState(bool* out_signaled) { return false; }
  virtual bool Poll() = 0;  // (the wait of no time)
};
static WaitResult Wait(Event* e, bool, std::chrono::milliseconds) {
  ++g_waits;
  const bool got = e->Poll();
  if (g_between) g_between();
  return got ? WaitResult::kSuccess : WaitResult::kTimeout;
}
template <typename T> struct Win32Handle : T {
  explicit Win32Handle(HANDLE handle) : handle_(handle) {}
  ~Win32Handle() override { CloseHandle(handle_); }
  bool Poll() override { return WaitForSingleObject(handle_, 0) == WAIT_OBJECT_0; }
  HANDLE handle_;
};
@WIN32@
using ConditionHold = std::lock_guard<std::mutex>;
struct Condition {
  std::mutex mutex_; bool signal_, manual_reset_;
  void Signal() { ConditionHold lock(mutex_); signal_ = true; }
  bool Poll() { ConditionHold lock(mutex_); const bool on = signal_; if (!manual_reset_) signal_ = false; return on; }
@POSIX_CONDITION@
};
struct PosixEvent : Event {
  PosixEvent(bool manual, bool on) { handle_.signal_ = on; handle_.manual_reset_ = manual; }
  void Set() override { handle_.Signal(); }
  void Reset() override { handle_.Reset(); }
  void Pulse() override { handle_.Signal(); handle_.Reset(); }
  bool Poll() override { return handle_.Poll(); }
@POSIX_READ@
  Condition handle_;
};
}
namespace stream { struct ByteStream { std::vector<uint8_t> bytes; template <typename T> void Write(T v) { bytes.push_back(uint8_t(v)); } }; }
struct XEvent {
  uint32_t handle() const { return 0; }
  void SaveObject(stream::ByteStream*) {}
  bool Signaled();
  void Query(uint32_t* out_type, uint32_t* out_state);
  bool Save(stream::ByteStream* stream);
  bool manual_reset_ = false;
  std::unique_ptr<rex::thread::Event> event_;
};
"""

MAIN = r"""
using rex::thread::Event;
template <typename Base> struct Counted : Base {
  using Base::Base;
  void Set() override { ++g_sets; Base::Set(); }
};
struct Dumb : Counted<rex::thread::PosixEvent> {
  using Counted::Counted;
  bool ReadState(bool*) override { return false; }
};
static std::unique_ptr<Event> Make(int which, bool manual, bool on) {
  if (which == 0) return std::make_unique<Counted<rex::thread::Win32Event>>(CreateEventW(nullptr, manual, on, nullptr));
  if (which == 1) return std::make_unique<Counted<rex::thread::PosixEvent>>(manual, on);
  return std::make_unique<Dumb>(manual, on);
}
static int bad = 0, cases = 0;
static void Check(bool ok, const char* what, int which, int manual) {
  ++cases;
  if (!ok && ++bad < 20) std::printf("FAIL: %s (event %d, %s)\n", what, which, manual ? "manual" : "auto");
}
int main() {
  for (int which = 0; which < 3; ++which) for (int manual = 0; manual < 2; ++manual) {
    const bool reads = which < 2;
    for (int key = 0; key < 2; ++key) for (int on = 0; on < 2; ++on) {
      g_key = key;
      XEvent e; e.manual_reset_ = manual; e.event_ = Make(which, manual, on);
      g_waits = g_sets = 0;
      uint32_t type = 9, state = 9;
      for (int i = 0; i < 3; ++i) { e.Query(&type, &state); Check(state == uint32_t(on) && type == uint32_t(!manual), "the state answered", which, manual); }
      stream::ByteStream s; e.Save(&s);
      Check(s.bytes == std::vector<uint8_t>{uint8_t(on), uint8_t(manual)}, "the state saved", which, manual);
      if (key && reads) Check(g_waits == 0 && g_sets == 0, "neither a wait nor a Set", which, manual);
      else Check(g_waits == 4 && g_sets == 4 * on, "key off, or no way to read: as before", which, manual);
      Check(e.event_->Poll() == bool(on), "the signal is still there", which, manual);
      Check(e.event_->Poll() == (on && manual), "and only once", which, manual);
      e.Query(nullptr, nullptr);
    }
    // Another thread resets while the state is asked for.
    for (int key = 0; key < 2; ++key) {
      g_key = key;
      XEvent e; e.manual_reset_ = manual; e.event_ = Make(which, manual, true);
      bool done = false;
      const auto reset = [&] { if (!done) done = true, std::thread([&] { e.event_->Reset(); }).join(); };
      g_between = reset;
      uint32_t state = 9; e.Query(nullptr, &state);
      g_between = nullptr;
      reset();
      Check(state == 1 && e.event_->Poll() == !(key && reads), key ? "a reset in between stays" : "key off: as before", which, manual);
    }
    // Two threads ask all the time.
    if (!reads) continue;
    g_key = true;
    XEvent e; e.manual_reset_ = manual; e.event_ = Make(which, manual, false);
    std::atomic<bool> stop{false}; std::atomic<uint64_t> asked{0};
    std::vector<std::thread> askers;
    for (int i = 0; i < 2; ++i) askers.emplace_back([&] { while (!stop) { uint32_t s; e.Query(nullptr, &s); ++asked; } });
    int wrong = 0; uint32_t rounds = 0;
    const auto end = std::chrono::steady_clock::now() + std::chrono::seconds(1);
    while (std::chrono::steady_clock::now() < end) for (int i = 0; i < 100; ++i, ++rounds) {
      uint32_t s = 9;
      e.event_->Set(); e.Query(nullptr, &s); wrong += s != 1;
      if (manual) { wrong += !e.event_->Poll(); e.event_->Reset(); }
      else wrong += !e.event_->Poll();
      for (volatile int spin = 0; spin < i; ++spin) {}
      wrong += e.event_->Poll();
      e.event_->Pulse(); wrong += e.event_->Poll();
    }
    stop = true; for (auto& t : askers) t.join();
    Check(!wrong && rounds > 100 && asked > 100, "two threads that ask change nothing", which, manual);
  }
  std::printf("event_state_read_test: %d cases, %s\n", cases, bad ? "FAIL" : "ok");
  return bad != 0;
}
"""


def function(text, head, end='\n}\n'):
    a = text.index(head)
    return text[a:text.index(end, a) + len(end)]


def main():
    event, posix, horizon, windows = (read('sdk/src/' + p) for p in (
        'system/xevent.cpp', 'core/threading_posix.cpp', 'core/threading_posix_horizon_waits.cpp', 'core/threading_win.cpp'))
    assert 'REXCVAR_DEFINE_BOOL(kernel_event_state_read, true, "Kernel",' in event
    assert event.count('Wait(event_.get()') == 2  # the fallback, and SyncHeaderReset's (kevent_guest_reset)
    condition = posix[posix.index('class PosixCondition<Event>'):]
    of_event = function(posix, 'class PosixEvent :', '\n};\n')
    reset, state = (function(condition, h, '\n  }\n') for h in ('  void Reset() {', '  bool State() {'))
    posix_read = function(of_event, '  bool ReadState(', '\n  }\n')
    # The other kernel-wait file (REX_THREADING_HORIZON_WAITS): the same two functions, its own way to take the lock.
    other = function(horizon[horizon.index('PosixCondition<Event>'):], '  bool State() {', '\n  }\n')
    assert re.sub(r'\s+', ' ', other) == (' bool State() { auto lock = std::unique_lock<std::mutex>(mutex_, std::defer_lock); '
                                          'LockConditionMutex(lock); return signal_; } ')
    assert '*out_signaled = handle_.State();' in function(horizon, 'class PosixEvent :', '\n};\n')
    win32 = windows[windows.index("// Port 1298: ntdll's NtQueryEvent"):windows.index('std::unique_ptr<Event> Event::CreateManualResetEvent')]
    head = HEAD.replace('@WIN32@', win32).replace('@POSIX_CONDITION@', reset + state).replace('@POSIX_READ@', posix_read)
    parts = [function(event, h) for h in ('bool XEvent::Signaled(', 'void XEvent::Query(', 'bool XEvent::Save(')]
    clang = shutil.which('clang++') or r'C:\devkitPro\msys2\clang64\bin\clang++.exe'
    env = dict(os.environ)
    env['PATH'] = os.path.dirname(clang) + os.pathsep + env.get('PATH', '')
    with tempfile.TemporaryDirectory() as tmp:
        cpp, exe = os.path.join(tmp, 't.cpp'), os.path.join(tmp, 't.exe')
        with open(cpp, 'w', encoding='utf-8') as f:
            f.write(head + '\n'.join(parts) + MAIN)
        subprocess.run([clang, '-std=c++20', '-O2', '-static', '-w', cpp, '-o', exe], check=True, env=env)
        return subprocess.run([exe]).returncode


if __name__ == '__main__':
    sys.exit(main())
