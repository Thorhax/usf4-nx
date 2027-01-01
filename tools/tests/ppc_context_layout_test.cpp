// Port 1291 (sdk/include/rex/ppc/context.h): the link register held as guest memory holds it, r0 lr r1 r3 r4 .. in a row, the XER one word.
//   clang++ -std=c++23 -O1 -Isdk/include -Isdk/thirdparty/simde -Isdk/thirdparty/fmt/include -Isdk/thirdparty/spdlog/include
//     tools/tests/ppc_context_layout_test.cpp -o ctx.exe && ./ctx.exe
// and the same with -DREX_CTX_OLD_ORDER -DREX_LR_HOST_ORDER -DREX_XER_THREE_BYTES (the old layout).
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <type_traits>

#include <rex/ppc/context.h>

static int g_bad = 0;
#define CHECK(x) ((x) ? (void)0 : (void)(++g_bad, std::printf("wrong: line %d: %s\n", __LINE__, #x)))

int main() {
  static_assert(std::is_trivially_copyable_v<PPCContext>);
  static_assert(sizeof(PPCContext::lr) == 8);
  PPCContext c{};
  CHECK(c.lr == 0);
  for (uint32_t a : {0u, 1u, 0x82345678u, 0xBCBCBCBCu, 0xFFFFFFFFu}) {
    c.lr = a;
    const uint64_t back = c.lr;
    CHECK(back == a);
    CHECK(uint32_t(c.lr) == a);
    PPCContext d = c;
    CHECK(d.lr == c.lr);
    const auto kept = c.lr;  // a copy of the register itself
    c.lr = 5;
    CHECK(c.lr == 5);
    c.lr = kept;
    CHECK(c.lr == a);
    const uint64_t previous = c.lr;  // function_dispatcher.cpp's way
    c.lr = 0xBCBCBCBC;
    c.lr = previous;
    CHECK(c.lr == a);
#if !defined(REX_LR_HOST_ORDER)
    uint8_t held[4];
    std::memcpy(held, &c.lr, 4);
    CHECK((uint32_t(held[0]) << 24 | uint32_t(held[1]) << 16 | uint32_t(held[2]) << 8 | held[3]) == a);
#endif
  }
  c.xer.so = 1; c.xer.ov = 2; c.xer.ca = 3;
  PPCContext e = c;
  CHECK(e.xer.so == 1 && e.xer.ov == 2 && e.xer.ca == 3);
  // From r4 to r31 and from ctr on nothing moves between the two layouts (tools and assembly count on the rows r14 .. r31, f14 .. f31).
  CHECK(offsetof(PPCContext, r4) == 32 && offsetof(PPCContext, r31) == 248 && offsetof(PPCContext, ctr) == 264);
  CHECK(offsetof(PPCContext, reserved) == 280);
#if !defined(REX_CTX_OLD_ORDER)
  CHECK(offsetof(PPCContext, r0) == 0 && offsetof(PPCContext, lr) == 8 && offsetof(PPCContext, r1) == 16 && offsetof(PPCContext, r3) == 24);
#else
  CHECK(offsetof(PPCContext, r3) == 0 && offsetof(PPCContext, lr) == 256);
#endif
  std::printf(g_bad ? "FAIL (%d)\n" : "OK\n", g_bad);
  return g_bad != 0;
}
