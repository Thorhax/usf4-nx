#include <cstdint>
struct PPCContext { uint64_t r3; };
struct Fast { bool Stopped() const { return false; } bool Open() { return false; } };
namespace hand {
namespace n_A { template <class C, class S> inline bool Native(PPCContext& ctx, uint8_t* base, S& s) { C::sub_B(ctx, base, s); return true; } }
namespace n_B { template <class C, class S> inline bool Native(PPCContext& ctx, uint8_t* base, S& s) { C::sub_X(ctx, base, s); return true; } }
}
template <class S> static void f_sub_B(PPCContext& ctx, uint8_t*, S&) { ctx.r3 += 1; }
template <class S> static void f_sub_X(PPCContext& ctx, uint8_t*, S&) { ctx.r3 += 10; }
#ifdef FORWARD
struct Calls_A;
struct Calls_B;
#endif
struct Calls_A {
  template <class S> static inline void sub_B(PPCContext& ctx, uint8_t* base, S& s) { if (!::hand::n_B::Native<Calls_B>(ctx, base, s)) f_sub_B(ctx, base, s); }
};
struct Calls_B {
  template <class S> static inline void sub_X(PPCContext& ctx, uint8_t* base, S& s) { f_sub_X(ctx, base, s); }
};
int main() { PPCContext c{0}; Fast s; ::hand::n_A::Native<Calls_A>(c, nullptr, s); return int(c.r3); }
