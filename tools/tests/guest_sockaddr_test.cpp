// Port 1034: rex/net/guest_sockaddr.h (burnout-nx): the guest's Winsock structures against a host's sockets.
//
// Build: clang++ -std=c++20 -O2 -static -I sdk/include tools/tests/guest_sockaddr_test.cpp -o gsa && ./gsa
#include "rex/net/guest_sockaddr.h"

#include <cstdio>

using namespace rex::net;

namespace {
int failures = 0;
void Check(bool ok, const char* what) {
  if (!ok) {
    std::printf("FAIL: %s\n", what);
    ++failures;
  }
}
// Winsock's and Linux's, and BSD's (libnx).
struct WinIn {
  uint16_t sin_family, sin_port;
  uint32_t sin_addr;
  char sin_zero[8];
};
struct BsdIn {
  uint8_t sin_len, sin_family;
  uint16_t sin_port;
  uint32_t sin_addr;
  char sin_zero[8];
};
template <typename In>
bool Bytes(const In& in, const uint8_t (&want)[16]) {
  static_assert(sizeof(In) == 16);
  return std::memcmp(&in, want, 16) == 0;
}
}  // namespace

int main() {
  // The address 0xC0000207 (a documentation address), port 1000 (0x03E8). Little-endian hosts.
  Check(Bytes(NativeIn<WinIn>(1000, 0xC0000207u), {2, 0, 3, 0xE8, 192, 0, 2, 7}), "Winsock's layout");
  Check(Bytes(NativeIn<BsdIn>(1000, 0xC0000207u), {16, 2, 3, 0xE8, 192, 0, 2, 7}), "BSD's: the length, an 8-bit family");
  const BsdIn in = NativeIn<BsdIn>(1000, 0xC0000207u);
  Check(PortOf(in) == 1000 && AddressOf(in) == 0xC0000207u, "and back");

  const char guest[14] = {3, char(0xE8), char(192), 0, 2, 7, 9, 9, 9, 9, 9, 9, 9, 9};
  Check(Bytes(NativeInFromSaData<BsdIn>(guest), {16, 2, 3, 0xE8, 192, 0, 2, 7}), "connect's sockaddr");
  char out[14];
  SaDataFromNativeIn(in, out);
  bool zeros = true;
  for (int i = 6; i < 14; ++i) zeros &= out[i] == 0;
  Check(std::memcmp(out, guest, 6) == 0 && zeros, "accept's sockaddr");

  Check(GuestOptionKind(0xFFFF, 0x0020) == GuestOption::kInt && GuestOptionKind(6, 1) == GuestOption::kInt, "numbers");
  Check(GuestOptionKind(0xFFFF, 0x0080) == GuestOption::kLinger && GuestOptionKind(0xFFFF, 0xFF7F) == GuestOption::kDontLinger,
        "linger");
  Check(GuestOptionKind(0xFFFF, 0x1006) == GuestOption::kTimeout, "a timeout");
  Check(GuestOptionKind(0xFFFF, 0x5801) == GuestOption::kUnknown && GuestOptionKind(6, 2) == GuestOption::kUnknown &&
            GuestOptionKind(17, 1) == GuestOption::kUnknown,
        "others go as they are");

  Check(HighestPlusOne(0, 5) == 6 && HighestPlusOne(6, 2) == 6 && HighestPlusOne(0, 0) == 1, "select's count");
  Check(HighestPlusOne(3, -1) == 3 && HighestPlusOne(3, 0x100000000ll) == 3, "no descriptor: not counted");
  if (failures == 0) std::printf("guest_sockaddr_test: ok\n");
  return failures ? 1 : 0;
}
