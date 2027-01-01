// Port 2049: rex/system/bad_call_sites.h, the calls through a null object that bad_call_skip_sites passes over.
//
// Build: clang++ -std=c++20 -O2 -static -I sdk/include tools/tests/bad_call_sites_test.cpp -o bcs && ./bcs
#include "rex/system/bad_call_sites.h"

#include <cstdio>

using rex::system::BadCallSites;
using rex::system::SkipBadCall;

static int failures = 0;
static void Check(bool ok, const char* what) {
  std::printf("%s %s\n", ok ? "ok  " : "FAIL", what);
  failures += !ok;
}

int main() {
  using List = std::vector<uint32_t>;
  Check(BadCallSites("").empty() && BadCallSites(" , ,").empty(), "nothing listed: every bad call stops");
  Check(BadCallSites("838D2B40") == List{0x838D2B40} && BadCallSites(" 0x838d2b40 ,82000004\t") == (List{0x838D2B40, 0x82000004}), "words with 0x, blanks and small letters");
  Check(BadCallSites("sub_838D2B40,838D2B41,0,838D2B400,82 00,82000008x,82000010") == List{0x82000010}, "what is no address of an instruction is left out, the rest stays");
  const List sites = BadCallSites("838D2B40");
  Check(SkipBadCall(sites, 0, 0x838D2B40) && SkipBadCall(sites, 0xFFFF, 0x838D2B40), "a null target from the listed place");
  Check(!SkipBadCall(sites, 0x10000, 0x838D2B40) && !SkipBadCall(sites, 0x80C10054, 0x838D2B40), "any other target from there stops");
  Check(!SkipBadCall(sites, 0, 0x838D2B44) && !SkipBadCall({}, 0, 0), "and any other place");
  std::printf("bad_call_sites_test: %s\n", failures ? "FAILED" : "all hold");
  return failures != 0;
}
