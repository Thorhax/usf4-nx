// Port 605 (2026-12-08; kanelynch-nx c06723c): sdk/include/rex/kernel/xam/wsa_wait_rule.h, WSAWaitForMultipleEvents'
// wait type, slices and results.
//   clang++ -std=c++20 -O2 -I sdk/include tools/tests/wsa_wait_rule_test.cpp -o wwr.exe && ./wwr.exe
#include <rex/kernel/xam/wsa_wait_rule.h>

#include <cstdio>

namespace ww = rex::kernel::xam::wsa_wait;

static int g_failed = 0;
#define CHECK(c)                                                  \
  do {                                                            \
    if (!(c)) {                                                   \
      std::printf("FAIL line %d: %s\n", __LINE__, #c);            \
      ++g_failed;                                                 \
    }                                                             \
  } while (0)

int main() {
  // fWaitAll TRUE waits for all (NT 0), FALSE for any (NT 1): the old code passed fWaitAll as it was
  CHECK(ww::NtWaitType(1) == 0 && ww::NtWaitType(0) == 1 && ww::NtWaitType(7) == 0);
  CHECK(ww::SliceMs(true, 0) == 10 && ww::SliceMs(false, 25) == 10 && ww::SliceMs(false, 3) == 3);

  // a finite wait: 25 ms in slices of 10, 10, 5, then WSA_WAIT_TIMEOUT
  uint32_t left = 25;
  ww::Step s = ww::OnStatus(ww::kStatusTimeout, false, left, ww::SliceMs(false, left));
  CHECK(!s.done && left == 15);
  s = ww::OnStatus(ww::kStatusTimeout, false, left, ww::SliceMs(false, left));
  CHECK(!s.done && left == 5);
  s = ww::OnStatus(ww::kStatusTimeout, false, left, ww::SliceMs(false, left));
  CHECK(s.done && !s.failed && s.value == ww::kWaitTimeout && left == 0);
  // a zero timeout: one slice of 0 ms, then the timeout
  left = 0;
  s = ww::OnStatus(ww::kStatusTimeout, false, left, ww::SliceMs(false, left));
  CHECK(s.done && s.value == ww::kWaitTimeout);
  // forever: a slice's timeout goes on, the count untouched
  left = ww::kInfinite;
  s = ww::OnStatus(ww::kStatusTimeout, true, left, ww::kSliceMs);
  CHECK(!s.done && left == ww::kInfinite);

  // the event that ended the wait: its index (the old code returned 0 for any)
  left = 100;
  CHECK(ww::OnStatus(0, false, left, 10).value == 0 && ww::OnStatus(5, false, left, 10).value == 5);
  CHECK(ww::OnStatus(63, false, left, 10).done && ww::OnStatus(63, false, left, 10).value == 63);
  // abandoned: as Windows returns it
  CHECK(ww::OnStatus(0x80 + 3, false, left, 10).value == 0x83);
  // an APC or an alert: WSA_WAIT_IO_COMPLETION
  CHECK(ww::OnStatus(ww::kStatusUserApc, false, left, 10).value == ww::kWaitIoCompletion);
  CHECK(ww::OnStatus(ww::kStatusAlerted, false, left, 10).value == ww::kWaitIoCompletion);
  // a failure: WSA_WAIT_FAILED, the caller sets the error
  const ww::Step f = ww::OnStatus(0xC0000008u, false, left, 10);
  CHECK(f.done && f.failed && f.value == ww::kWaitFailed);
  CHECK(left == 100);  // none of those counted time down

  if (g_failed == 0)
    std::printf("wsa_wait_rule_test: PASS\n");
  return g_failed ? 1 : 0;
}
