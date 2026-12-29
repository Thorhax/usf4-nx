#!/usr/bin/env python3
"""Port 2002 (splatterhouse-nx, 2026-12-28): XamEnumerate with an overlapped is complete when it returns ERROR_IO_PENDING. The function's own text
from sdk/src/kernel/xam/xam_enum.cpp, compiled with stand-ins for the kernel, in both settings of the key.
    python tools/tests/xam_enumerate_inline_test.py
"""
import os
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
CXX = os.path.join(os.environ.get('LLVM_BIN', r'C:\devkitPro\msys2\clang64\bin'), 'clang++.exe')
text = open(os.path.join(ROOT, 'sdk/src/kernel/xam/xam_enum.cpp'), encoding='utf-8').read()
at = text.index('uint32_t xeXamEnumerate(')
body = text[at:text.index('\n}\n', at) + 3]

PROGRAM = r"""
#include <cstdint>
#include <cstdio>
#include <functional>
#include <vector>
using X_RESULT = uint32_t;
constexpr uint32_t X_ERROR_SUCCESS = 0, X_ERROR_INVALID_HANDLE = 6, X_ERROR_INVALID_PARAMETER = 87, X_ERROR_IO_PENDING = 997, X_ERROR_NO_MORE_FILES = 18;
constexpr uint32_t X_HRESULT_FROM_WIN32(uint32_t e) { return e ? 0x80070000u | e : 0; }
#define assert_true(x) ((void)0)
#define assert_always() ((void)0)
#define REXCVAR_GET(x) x
bool xam_enumerate_inline = INLINE;
struct mapped_void {
  uint8_t* p; uint32_t a;
  explicit operator bool() const { return p; }
  uint32_t guest_address() const { return a; }
  template <typename T> T as() const { return T(p); }
};
struct XEnumerator {
  int left = 3;
  X_RESULT WriteItems(uint32_t, uint8_t* to, uint32_t* count) {
    if (!left) return X_ERROR_NO_MORE_FILES;
    *to = uint8_t(left--); *count = 1; return X_ERROR_SUCCESS;
  }
} list;
struct Objects { template <typename T> T* LookupObject(uint32_t h) { return h == 5 ? &list : nullptr; } } objects;
struct Overlapped { uint32_t result = 0xDEAD, error = 0xDEAD, length = 0xDEAD; int times = 0; } overlapped[2];
struct State {
  std::vector<std::function<void()>> later;
  void CompleteOverlappedImmediateEx(uint32_t o, uint32_t r, uint32_t e, uint32_t l) { overlapped[o - 1] = {r, e, l, overlapped[o - 1].times + 1}; }
  void CompleteOverlappedDeferredEx(std::function<X_RESULT(uint32_t&, uint32_t&)> run, uint32_t o) {
    overlapped[o - 1].result = X_ERROR_IO_PENDING;
    later.push_back([=, this] { uint32_t e = 0, l = 0; auto r = run(e, l); CompleteOverlappedImmediateEx(o, r, e, l); });
  }
} state;
#define REX_KERNEL_OBJECTS() (&objects)
#define REX_KERNEL_STATE() (&state)
@BODY@
int bad = 0;
void Check(bool ok, const char* what) { std::printf("%s  %s (inline %d)\n", ok ? "ok  " : "FAIL", what, INLINE); bad += !ok; }
int main() {
  uint8_t item = 0;
  mapped_void to{&item, 0x1000};
  Overlapped& o = overlapped[0];
  Check(xeXamEnumerate(5, 0, to, 1, nullptr, 1) == X_ERROR_IO_PENDING, "the answer is ERROR_IO_PENDING");
  if (INLINE) Check(o.result == 0 && o.length == 1 && o.error == 0 && item == 3 && state.later.empty(), "complete at the return, the item is there");
  else Check(o.result == X_ERROR_IO_PENDING && !item && state.later.size() == 1, "still to be done by the dispatch thread");
  for (auto& f : state.later) f();
  state.later.clear();
  Check(o.result == 0 && o.length == 1 && item == 3 && o.times == 1, "completed once");
  for (int i = 0; i < 3; ++i) { xeXamEnumerate(5, 0, to, 1, nullptr, 1); for (auto& f : state.later) f(); state.later.clear(); }
  Check(o.result == X_ERROR_NO_MORE_FILES && o.error == 0x80070012u && o.length == 0, "the end of the list");
  xeXamEnumerate(5, 0, mapped_void{nullptr, 0}, 1, nullptr, 2);
  for (auto& f : state.later) f();
  Check(overlapped[1].result == X_ERROR_INVALID_PARAMETER && overlapped[1].length == 0, "no buffer");
  const int before = o.times;
  Check(xeXamEnumerate(4, 0, to, 1, nullptr, 1) == X_ERROR_INVALID_HANDLE && o.times == before, "no such list: refused, the overlapped not touched");
  uint32_t count = 9;
  Check(xeXamEnumerate(5, 0, to, 1, &count, 0) == X_ERROR_NO_MORE_FILES && count == 0, "without an overlapped as before");
  return bad != 0;
}
"""

if not os.path.exists(CXX):
    print('SKIPPED: no %s' % CXX)
    sys.exit(0)
bad = 0
with tempfile.TemporaryDirectory() as d:
    for inline in (1, 0):
        src, exe = os.path.join(d, 't.cpp'), os.path.join(d, 't%d.exe' % inline)
        open(src, 'w').write(PROGRAM.replace('@BODY@', body))
        subprocess.run([CXX, '-std=c++20', '-O1', '-static', '-DINLINE=%d' % inline, src, '-o', exe], check=True,
                       env=dict(os.environ, PATH=os.path.dirname(CXX) + os.pathsep + os.environ['PATH']))
        bad += subprocess.run([exe]).returncode != 0
declared = '"XamEnumerate' in text and 'REXCVAR_DEFINE_BOOL(xam_enumerate_inline, true,' in text
print(('ok  ' if declared else 'FAIL') + '  the key, on by default')
print('PASS' if not bad and declared else 'FAILED')
sys.exit(bad != 0 or not declared)
