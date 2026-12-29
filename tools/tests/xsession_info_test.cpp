// Port 528 (mw3-nx v1.0.1): rex/kernel/xam/xsession_info.h, the XSESSION_INFO XSessionCreate fills for a host session.
//  - The 60 bytes: a system-link XNKID (top nibble 0, "\nRX", the id's low 40 bits), 127.0.0.1 in network order at
//    +8, no online address or port, MAC CC x 6 at +18, abOnline zero, the key at +44; nothing written past 60.
//  - Filled for a host session (flag 0x1) or a zero id; a join with an id kept as the title gave it.
//  - Ids 1 and 2 differ; a key of zeros is made non-zero; the nonce is non-zero and differs by id.
//
// Build: clang++ -std=c++20 -O2 -static -I sdk/include tools/tests/xsession_info_test.cpp -o xsi && ./xsi (exit 0: all pass)
#include "rex/kernel/xam/xsession_info.h"

#include <cstdio>
#include <cstring>

using namespace rex::kernel::xam;

namespace {

int failures = 0;

void Check(bool ok, const char *what) {
  if (!ok) {
    std::printf("FAIL: %s\n", what);
    ++failures;
  }
}

}  // namespace

int main() {
  // The layout.
  uint8_t buf[kXSessionInfoBytes + 8];
  std::memset(buf, 0x77, sizeof(buf));
  uint8_t key[16];
  for (int i = 0; i < 16; ++i)
    key[i] = uint8_t(0x10 + i);
  FillSessionInfo(buf, 0x0102030405ull, key);
  Check((buf[0] & 0xF0) == 0x00, "XNKID top nibble 0 (system link)");
  Check(buf[0] == 0x0A && buf[1] == 0x52 && buf[2] == 0x58, "XNKID prefix");
  Check(buf[3] == 0x01 && buf[4] == 0x02 && buf[5] == 0x03 && buf[6] == 0x04 && buf[7] == 0x05, "XNKID id bytes");
  Check(buf[8] == 127 && buf[9] == 0 && buf[10] == 0 && buf[11] == 1, "ina 127.0.0.1 in network order");
  bool online_zero = true;
  for (int i = 12; i < 18; ++i)
    online_zero = online_zero && buf[i] == 0;
  Check(online_zero, "inaOnline and wPortOnline zero");
  bool mac = true;
  for (int i = 18; i < 24; ++i)
    mac = mac && buf[i] == 0xCC;
  Check(mac, "abEnet CC x 6 at +18 (as XNetGetTitleXnAddr)");
  bool ab_online = true;
  for (int i = 24; i < 44; ++i)
    ab_online = ab_online && buf[i] == 0;
  Check(ab_online, "abOnline zero");
  Check(std::memcmp(buf + 44, key, 16) == 0, "XNKEY at +44");
  bool guard = true;
  for (size_t i = kXSessionInfoBytes; i < sizeof(buf); ++i)
    guard = guard && buf[i] == 0x77;
  Check(guard, "nothing written past 60 bytes");

  // When it is filled.
  uint8_t info[kXSessionInfoBytes] = {};
  Check(SessionInfoWanted(0, info), "a zero id is filled");
  Check(SessionInfoWanted(kXSessionCreateHost, info), "a host session is filled");
  info[5] = 9;
  Check(!SessionInfoWanted(0, info), "a join with an id is left as given");
  Check(SessionInfoWanted(kXSessionCreateHost | 0x20, info), "a host session with flags besides is filled");

  // Ids, keys, nonces.
  uint8_t a[8], b[8];
  MakeSystemLinkXnkid(a, 1);
  MakeSystemLinkXnkid(b, 2);
  Check(std::memcmp(a, b, 8) != 0, "ids 1 and 2 differ");
  Check(!XnkidIsZero(a), "an id is never zero");
  uint8_t zero_key[16] = {};
  NonZeroKey(zero_key);
  bool any = false;
  for (uint8_t v : zero_key)
    any = any || v;
  Check(any, "a zero key is made non-zero");
  uint8_t kept_key[16] = {0, 0, 5};
  NonZeroKey(kept_key);
  Check(kept_key[0] == 0 && kept_key[2] == 5, "a non-zero key is kept");
  Check(SessionNonce(1) != 0 && SessionNonce(1) != SessionNonce(2), "nonces non-zero, by id");

  if (failures) {
    std::printf("xsession_info: %d failed\n", failures);
    return 1;
  }
  std::printf("xsession_info: all pass\n");
  return 0;
}
