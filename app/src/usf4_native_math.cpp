// Ultra Street Fighter IV: native host/NEON replacements for the hottest VMX128 & math routines
// identified by the 500 Hz Switch CPU profiler (banjo_profiler.log, combat report 5):
//
//   sub_82180E20 (3.3% Main XThread): in-place 4x4 row-major matrix multiply (r3 = r3 * r4)
//   sub_82181448 (3.0% Main XThread): 4x4 matrix inverse (r3 = inv(r4), 1,150 lines of scalar PPC)
//   sub_82180F00 (2.2% Main XThread): out-of-place 4x4 row-major matrix multiply (r3 = r4 * r5)
//   sub_82180F78 (1.8% Main XThread): sincosf(f1, *r3, *r4)
//   sub_82513070 (1.6% Main XThread): double sin(double f1)
//   sub_82513150 (1.0% Main XThread): double cos(double f1)
//   sub_82180FD8 (0.8% Main XThread): vec3 * 4x4 row-major matrix (r3 = [r4.xyz, 1] * r5)
//
// Total measured on Switch: 13.7% of Main XThread (~3.0 ms/frame at 540p combat).
//
// All guest memory accesses preserve exact big-endian float layout.
#include <atomic>
#include <cmath>
#include <cstdint>
#include <cstring>

#include <rex/cvar.h>
#include <rex/hook.h>
#include <rex/ppc.h>
#include <rex/ppc/func.h>

#if defined(__aarch64__)
#include <arm_neon.h>
#endif

REXCVAR_DEFINE_BOOL(usf4_cpu_native_math, true, "SA2 enhancements",
                    "Run USF4's hottest 4x4 matrix, vec3 transform, and sin/cos routines natively (NEON on AArch64)");

extern "C" {
void __imp__sub_821FC690(PPCContext& ctx, uint8_t* base);
void __imp__sub_8277C8C8(PPCContext& ctx, uint8_t* base);
void __imp__sub_827A5438(PPCContext& ctx, uint8_t* base);
void __imp__sub_8218F9E0(PPCContext& ctx, uint8_t* base);
void __imp__sub_827939C0(PPCContext& ctx, uint8_t* base);
void __imp__sub_82782350(PPCContext& ctx, uint8_t* base);
void __imp__sub_8278FE10(PPCContext& ctx, uint8_t* base);
void __imp__sub_827803C8(PPCContext& ctx, uint8_t* base);
void __imp__sub_827561F8(PPCContext& ctx, uint8_t* base);
void __imp__sub_82756268(PPCContext& ctx, uint8_t* base);
void __imp__sub_82756388(PPCContext& ctx, uint8_t* base);
void __imp__sub_827A41E0(PPCContext& ctx, uint8_t* base);
void __imp__sub_827A4138(PPCContext& ctx, uint8_t* base);
void __imp__sub_827A2268(PPCContext& ctx, uint8_t* base);
void __imp__sub_827A21C0(PPCContext& ctx, uint8_t* base);
void __imp__sub_82180F00(PPCContext& ctx, uint8_t* base);
void __imp__sub_82180FD8(PPCContext& ctx, uint8_t* base);
void __imp__sub_821930A0(PPCContext& ctx, uint8_t* base);
void __imp__sub_827A5CC0(PPCContext& ctx, uint8_t* base);
void __imp__sub_82775238(PPCContext& ctx, uint8_t* base);
void __imp__sub_827A5670(PPCContext& ctx, uint8_t* base);
void __imp__sub_82774460(PPCContext& ctx, uint8_t* base);
void __imp__sub_8278FC20(PPCContext& ctx, uint8_t* base);
void __imp__sub_82510378(PPCContext& ctx, uint8_t* base);
void __imp__sub_825100D0(PPCContext& ctx, uint8_t* base);
void __imp__sub_82186ED0(PPCContext& ctx, uint8_t* base);
void __imp__sub_8295DE90(PPCContext& ctx, uint8_t* base);
void __imp__sub_828F0DC0(PPCContext& ctx, uint8_t* base);
void __imp__sub_8218F5F0(PPCContext& ctx, uint8_t* base);
void __imp__sub_8218FFF8(PPCContext& ctx, uint8_t* base);
void __imp__sub_8218F838(PPCContext& ctx, uint8_t* base);
void __imp__sub_8218FEF8(PPCContext& ctx, uint8_t* base);
void __imp__sub_8218F738(PPCContext& ctx, uint8_t* base);
void __imp__sub_82180E20(PPCContext& ctx, uint8_t* base);
void __imp__sub_8218FF98(PPCContext& ctx, uint8_t* base);
}

namespace {

inline float ReadBeF32(const uint8_t* p) {
  uint32_t u;
  std::memcpy(&u, p, 4);
  u = __builtin_bswap32(u);
  float f;
  std::memcpy(&f, &u, 4);
  return f;
}

inline void WriteBeF32(uint8_t* p, float f) {
  uint32_t u;
  std::memcpy(&u, &f, 4);
  u = __builtin_bswap32(u);
  std::memcpy(p, &u, 4);
}

inline uint16_t ReadBeU16(const uint8_t* p) {
  uint16_t u;
  std::memcpy(&u, p, 2);
  return __builtin_bswap16(u);
}

inline void WriteBeU16(uint8_t* p, uint16_t u) {
  u = __builtin_bswap16(u);
  std::memcpy(p, &u, 2);
}

inline uint32_t ReadBeU32(const uint8_t* p) {
  uint32_t u;
  std::memcpy(&u, p, 4);
  return __builtin_bswap32(u);
}

inline void WriteBeU32(uint8_t* p, uint32_t u) {
  u = __builtin_bswap32(u);
  std::memcpy(p, &u, 4);
}

inline void CopyRaw4(uint8_t* dst, const uint8_t* src) {
  uint32_t u;
  std::memcpy(&u, src, 4);
  std::memcpy(dst, &u, 4);
}

inline void DispatchConstPacket(PPCContext& ctx, uint8_t* base, int32_t reg_bias, uint32_t dirty_off) {
  const uint32_t pkt = ctx.r4.u32;
  const uint32_t w4 = ReadBeU32(base + pkt + 4u);
  const uint32_t w8 = ReadBeU32(base + pkt + 8u);
  const uint32_t start = w4 >> 16;
  const uint32_t count = w4 & 0xFFFFu;
  const uint32_t dev = ReadBeU32(base + ctx.r3.u32 + 8u);
  const uint32_t src = pkt + (w8 << 2);
  const uint32_t bit_start = start >> 2;
  const uint32_t bit_end = (start + count - 1u) >> 2;
  const uint32_t span = bit_end - bit_start;
  const uint32_t sh = (span & 0x7Fu) > 63u ? 63u : (span & 0x7Fu);
  const int64_t m = static_cast<int64_t>(0x8000000000000000ULL) >> sh;
  const uint64_t dirty = (bit_start & 0x40u) ? 0ULL : (static_cast<uint64_t>(m) >> (bit_start & 0x7Fu));
  const uint32_t dst_ea = (dev + static_cast<uint32_t>((static_cast<int32_t>(start) + reg_bias) << 4)) & ~0xFu;
  if (count != 0) {
    std::memcpy(base + dst_ea, base + src, count * 16u);
  }
  uint64_t cur;
  std::memcpy(&cur, base + dev + dirty_off, 8);
  cur = __builtin_bswap64(__builtin_bswap64(cur) | dirty);
  std::memcpy(base + dev + dirty_off, &cur, 8);
  ctx.r3.s64 = 0;
}

inline void BuildConstPacket(PPCContext& ctx, uint8_t* base, uint32_t opcode_hi) {
  const uint32_t buf = ReadBeU32(base + ctx.r3.u32 + 8u);
  const uint32_t hdr = ReadBeU32(base + buf + 12u);
  const uint32_t t = hdr + 12u;
  const uint32_t pad = (((t + 15u) & ~15u) - t) & ~3u;
  const uint32_t p = t + pad;
  const uint32_t data_bytes = ctx.r6.u32 << 4;
  const uint32_t end = p + data_bytes;
  WriteBeU32(base + buf + 12u, end);
  WriteBeU32(base + hdr + 0u, static_cast<uint32_t>(static_cast<int32_t>((end - hdr) | opcode_hi) >> 2));
  WriteBeU32(base + hdr + 4u, (ctx.r4.u32 << 16) | ctx.r6.u32);
  WriteBeU32(base + hdr + 8u, static_cast<uint32_t>(static_cast<int32_t>(p - hdr) >> 2));
  if (data_bytes != 0) {
    std::memcpy(base + p, base + ctx.r5.u32, data_bytes);
  }
  ctx.r3.u64 = p;
}

inline void EmitConstPacketRaw(uint8_t* base, uint32_t cmd_ctx, uint32_t opcode_hi, uint32_t reg,
                               const uint8_t* data_be, uint32_t vec_count) {
  const uint32_t buf = ReadBeU32(base + cmd_ctx + 8u);
  const uint32_t hdr = ReadBeU32(base + buf + 12u);
  const uint32_t t = hdr + 12u;
  const uint32_t pad = (((t + 15u) & ~15u) - t) & ~3u;
  const uint32_t p = t + pad;
  const uint32_t data_bytes = vec_count << 4;
  const uint32_t end = p + data_bytes;
  WriteBeU32(base + buf + 12u, end);
  WriteBeU32(base + hdr + 0u, static_cast<uint32_t>(static_cast<int32_t>((end - hdr) | opcode_hi) >> 2));
  WriteBeU32(base + hdr + 4u, (reg << 16) | vec_count);
  WriteBeU32(base + hdr + 8u, static_cast<uint32_t>(static_cast<int32_t>(p - hdr) >> 2));
  if (data_bytes != 0) {
    std::memcpy(base + p, data_be, data_bytes);
  }
}

#if defined(__aarch64__)
inline float32x4_t LoadBeVec4(const uint8_t* p) {
  return vreinterpretq_f32_u8(vrev32q_u8(vld1q_u8(p)));
}

inline void StoreBeVec4(uint8_t* p, float32x4_t v) {
  vst1q_u8(p, vrev32q_u8(vreinterpretq_u8_f32(v)));
}

inline void Mat4MulNative(uint8_t* dst, const uint8_t* a_ptr, const uint8_t* b_ptr) {
  const float32x4_t b0 = LoadBeVec4(b_ptr + 0);
  const float32x4_t b1 = LoadBeVec4(b_ptr + 16);
  const float32x4_t b2 = LoadBeVec4(b_ptr + 32);
  const float32x4_t b3 = LoadBeVec4(b_ptr + 48);

  const float32x4_t a0 = LoadBeVec4(a_ptr + 0);
  const float32x4_t a1 = LoadBeVec4(a_ptr + 16);
  const float32x4_t a2 = LoadBeVec4(a_ptr + 32);
  const float32x4_t a3 = LoadBeVec4(a_ptr + 48);

  auto mul_row = [&](float32x4_t r) {
    float32x4_t res = vmulq_laneq_f32(b0, r, 0);
    res = vfmaq_laneq_f32(res, b1, r, 1);
    res = vfmaq_laneq_f32(res, b2, r, 2);
    res = vfmaq_laneq_f32(res, b3, r, 3);
    return res;
  };

  const float32x4_t c0 = mul_row(a0);
  const float32x4_t c1 = mul_row(a1);
  const float32x4_t c2 = mul_row(a2);
  const float32x4_t c3 = mul_row(a3);

  StoreBeVec4(dst + 0, c0);
  StoreBeVec4(dst + 16, c1);
  StoreBeVec4(dst + 32, c2);
  StoreBeVec4(dst + 48, c3);
}

inline void Mat4MulTransposeNative(uint8_t* dst, const uint8_t* a_ptr, const uint8_t* b_ptr) {
  const float32x4_t b0 = LoadBeVec4(b_ptr + 0);
  const float32x4_t b1 = LoadBeVec4(b_ptr + 16);
  const float32x4_t b2 = LoadBeVec4(b_ptr + 32);
  const float32x4_t b3 = LoadBeVec4(b_ptr + 48);

  const float32x4_t a0 = LoadBeVec4(a_ptr + 0);
  const float32x4_t a1 = LoadBeVec4(a_ptr + 16);
  const float32x4_t a2 = LoadBeVec4(a_ptr + 32);
  const float32x4_t a3 = LoadBeVec4(a_ptr + 48);

  auto mul_row = [&](float32x4_t r) {
    float32x4_t res = vmulq_laneq_f32(b0, r, 0);
    res = vfmaq_laneq_f32(res, b1, r, 1);
    res = vfmaq_laneq_f32(res, b2, r, 2);
    res = vfmaq_laneq_f32(res, b3, r, 3);
    return res;
  };

  const float32x4_t c0 = mul_row(a0);
  const float32x4_t c1 = mul_row(a1);
  const float32x4_t c2 = mul_row(a2);
  const float32x4_t c3 = mul_row(a3);

  const float32x4_t t0 = vtrn1q_f32(c0, c1);
  const float32x4_t t1 = vtrn2q_f32(c0, c1);
  const float32x4_t t2 = vtrn1q_f32(c2, c3);
  const float32x4_t t3 = vtrn2q_f32(c2, c3);

  StoreBeVec4(dst + 0, vcombine_f32(vget_low_f32(t0), vget_low_f32(t2)));
  StoreBeVec4(dst + 16, vcombine_f32(vget_low_f32(t1), vget_low_f32(t3)));
  StoreBeVec4(dst + 32, vcombine_f32(vget_high_f32(t0), vget_high_f32(t2)));
  StoreBeVec4(dst + 48, vcombine_f32(vget_high_f32(t1), vget_high_f32(t3)));
}
#else
inline void Mat4MulNative(uint8_t* dst, const uint8_t* a_ptr, const uint8_t* b_ptr) {
  float a[16], b[16], c[16];
  for (int i = 0; i < 16; ++i) a[i] = ReadBeF32(a_ptr + i * 4);
  for (int i = 0; i < 16; ++i) b[i] = ReadBeF32(b_ptr + i * 4);
  for (int r = 0; r < 4; ++r) {
    for (int k = 0; k < 4; ++k) {
      c[r * 4 + k] = a[r * 4 + 0] * b[0 + k] + a[r * 4 + 1] * b[4 + k] +
                     a[r * 4 + 2] * b[8 + k] + a[r * 4 + 3] * b[12 + k];
    }
  }
  for (int i = 0; i < 16; ++i) WriteBeF32(dst + i * 4, c[i]);
}

inline void Mat4MulTransposeNative(uint8_t* dst, const uint8_t* a_ptr, const uint8_t* b_ptr) {
  float a[16], b[16], c[16];
  for (int i = 0; i < 16; ++i) a[i] = ReadBeF32(a_ptr + i * 4);
  for (int i = 0; i < 16; ++i) b[i] = ReadBeF32(b_ptr + i * 4);
  for (int r = 0; r < 4; ++r) {
    for (int k = 0; k < 4; ++k) {
      c[k * 4 + r] = a[r * 4 + 0] * b[0 + k] + a[r * 4 + 1] * b[4 + k] +
                     a[r * 4 + 2] * b[8 + k] + a[r * 4 + 3] * b[12 + k];
    }
  }
  for (int i = 0; i < 16; ++i) WriteBeF32(dst + i * 4, c[i]);
}
#endif

inline void QuatToMat4Native(uint8_t* dst, const uint8_t* q_ptr) {
  const float x = ReadBeF32(q_ptr + 0);
  const float y = ReadBeF32(q_ptr + 4);
  const float z = ReadBeF32(q_ptr + 8);
  const float w = ReadBeF32(q_ptr + 12);
  const float n2 = z * z + w * w + y * y + x * x;
  const float s = (n2 > 0.0f) ? (2.0f / n2) : 0.0f;
  const float xs = x * s;
  const float ys = y * s;
  const float zs = z * s;
  const float xx = x * xs;
  const float yy = y * ys;
  const float zz = z * zs;
  const float wy = w * ys;
  const float wx = w * xs;
  const float xy = x * ys;
  const float wz = w * zs;
  const float xz = x * zs;
  const float yz = y * zs;
  WriteBeF32(dst + 0,  1.0f - (zz + yy));
  WriteBeF32(dst + 4,  xy + wz);
  WriteBeF32(dst + 8,  xz - wy);
  WriteBeF32(dst + 12, 0.0f);
  WriteBeF32(dst + 16, xy - wz);
  WriteBeF32(dst + 20, 1.0f - (zz + xx));
  WriteBeF32(dst + 24, yz + wx);
  WriteBeF32(dst + 28, 0.0f);
  WriteBeF32(dst + 32, xz + wy);
  WriteBeF32(dst + 36, yz - wx);
  WriteBeF32(dst + 40, 1.0f - (yy + xx));
  WriteBeF32(dst + 44, 0.0f);
  WriteBeF32(dst + 48, 0.0f);
  WriteBeF32(dst + 52, 0.0f);
  WriteBeF32(dst + 56, 0.0f);
  WriteBeF32(dst + 60, 1.0f);
}

inline void EulerToQuatNative(uint8_t* dst, float rx, float ry, float rz) {
  const float ex = rx * 0.5f;
  const float ey = ry * 0.5f;
  const float ez = rz * 0.5f;
  const float sx = std::sin(ex), cx = std::cos(ex);
  const float sy = std::sin(ey), cy = std::cos(ey);
  const float sz = std::sin(ez), cz = std::cos(ez);
  const float cz_cy = cz * cy;
  const float cz_sy = cz * sy;
  const float sz_sy = sz * sy;
  const float sz_cy = sz * cy;
  WriteBeF32(dst + 0,  cz_cy * sx - sz_sy * cx);
  WriteBeF32(dst + 4,  cz_sy * cx + sz_cy * sx);
  WriteBeF32(dst + 8,  sz_cy * cx - cz_sy * sx);
  WriteBeF32(dst + 12, cz_cy * cx + sz_sy * sx);
}

inline void QuatMulNative(uint8_t* dst, const uint8_t* a_ptr, const uint8_t* b_ptr) {
  const float ax = ReadBeF32(a_ptr + 0);
  const float ay = ReadBeF32(a_ptr + 4);
  const float az = ReadBeF32(a_ptr + 8);
  const float aw = ReadBeF32(a_ptr + 12);
  const float bx = ReadBeF32(b_ptr + 0);
  const float by = ReadBeF32(b_ptr + 4);
  const float bz = ReadBeF32(b_ptr + 8);
  const float bw = ReadBeF32(b_ptr + 12);
  const float rx = bx * aw + bz * ay + bw * ax - by * az;
  const float ry = bx * az + by * aw + bw * ay - bz * ax;
  const float rz = by * ax + bz * aw + bw * az - bx * ay;
  const float rw = bw * aw - bx * ax - by * ay - bz * az;
  WriteBeF32(dst + 0,  rx);
  WriteBeF32(dst + 4,  ry);
  WriteBeF32(dst + 8,  rz);
  WriteBeF32(dst + 12, rw);
}

inline void Mat4InverseNative(uint8_t* dst, const uint8_t* src) {
  const float m00 = ReadBeF32(src + 0),  m01 = ReadBeF32(src + 4),  m02 = ReadBeF32(src + 8),  m03 = ReadBeF32(src + 12);
  const float m10 = ReadBeF32(src + 16), m11 = ReadBeF32(src + 20), m12 = ReadBeF32(src + 24), m13 = ReadBeF32(src + 28);
  const float m20 = ReadBeF32(src + 32), m21 = ReadBeF32(src + 36), m22 = ReadBeF32(src + 40), m23 = ReadBeF32(src + 44);
  const float m30 = ReadBeF32(src + 48), m31 = ReadBeF32(src + 52), m32 = ReadBeF32(src + 56), m33 = ReadBeF32(src + 60);

  const float a0 = m00 * m11 - m01 * m10;
  const float a1 = m00 * m12 - m02 * m10;
  const float a2 = m00 * m13 - m03 * m10;
  const float a3 = m01 * m12 - m02 * m11;
  const float a4 = m01 * m13 - m03 * m11;
  const float a5 = m02 * m13 - m03 * m12;
  const float b0 = m20 * m31 - m21 * m30;
  const float b1 = m20 * m32 - m22 * m30;
  const float b2 = m20 * m33 - m23 * m30;
  const float b3 = m21 * m32 - m22 * m31;
  const float b4 = m21 * m33 - m23 * m31;
  const float b5 = m22 * m33 - m23 * m32;

  const float det = a0 * b5 - a1 * b4 + a2 * b3 + a3 * b2 - a4 * b1 + a5 * b0;
  const float inv = 1.0f / det;

  WriteBeF32(dst + 0,  ( m11 * b5 - m12 * b4 + m13 * b3) * inv);
  WriteBeF32(dst + 4,  (-m01 * b5 + m02 * b4 - m03 * b3) * inv);
  WriteBeF32(dst + 8,  ( m31 * a5 - m32 * a4 + m33 * a3) * inv);
  WriteBeF32(dst + 12, (-m21 * a5 + m22 * a4 - m23 * a3) * inv);

  WriteBeF32(dst + 16, (-m10 * b5 + m12 * b2 - m13 * b1) * inv);
  WriteBeF32(dst + 20, ( m00 * b5 - m02 * b2 + m03 * b1) * inv);
  WriteBeF32(dst + 24, (-m30 * a5 + m32 * a2 - m33 * a1) * inv);
  WriteBeF32(dst + 28, ( m20 * a5 - m22 * a2 + m23 * a1) * inv);

  WriteBeF32(dst + 32, ( m10 * b4 - m11 * b2 + m13 * b0) * inv);
  WriteBeF32(dst + 36, (-m00 * b4 + m01 * b2 - m03 * b0) * inv);
  WriteBeF32(dst + 40, ( m30 * a4 - m31 * a2 + m33 * a0) * inv);
  WriteBeF32(dst + 44, (-m20 * a4 + m21 * a2 - m23 * a0) * inv);

  WriteBeF32(dst + 48, (-m10 * b3 + m11 * b1 - m12 * b0) * inv);
  WriteBeF32(dst + 52, ( m00 * b3 - m01 * b1 + m02 * b0) * inv);
  WriteBeF32(dst + 56, (-m30 * a3 + m31 * a1 - m32 * a0) * inv);
  WriteBeF32(dst + 60, ( m20 * a3 - m21 * a1 + m22 * a0) * inv);
}

inline void Vec3TransformNative(uint8_t* dst, const uint8_t* v_ptr, const uint8_t* m_ptr) {
  const float x = ReadBeF32(v_ptr + 0);
  const float y = ReadBeF32(v_ptr + 4);
  const float z = ReadBeF32(v_ptr + 8);
#if defined(__aarch64__)
  const float32x4_t m0 = LoadBeVec4(m_ptr + 0);
  const float32x4_t m1 = LoadBeVec4(m_ptr + 16);
  const float32x4_t m2 = LoadBeVec4(m_ptr + 32);
  const float32x4_t m3 = LoadBeVec4(m_ptr + 48);
  float32x4_t res = vfmaq_n_f32(m3, m0, x);
  res = vfmaq_n_f32(res, m1, y);
  res = vfmaq_n_f32(res, m2, z);
  StoreBeVec4(dst, res);
#else
  for (int i = 0; i < 4; ++i) {
    const float r = ReadBeF32(m_ptr + i * 4) * x + ReadBeF32(m_ptr + 16 + i * 4) * y +
                    ReadBeF32(m_ptr + 32 + i * 4) * z + ReadBeF32(m_ptr + 48 + i * 4);
    WriteBeF32(dst + i * 4, r);
  }
#endif
}

inline bool NativeMathOn() {
  static constinit std::atomic<int8_t> slot{0};
  int8_t v = slot.load(std::memory_order_relaxed);
  if (__builtin_expect(v == 0, 0)) {
    v = REXCVAR_GET(usf4_cpu_native_math) ? 1 : -1;
    slot.store(v, std::memory_order_relaxed);
  }
  return v > 0;
}

}  // namespace

extern "C" {
bool Usf4NativeMath_82180E20(PPCContext& ctx, uint8_t* base) {
  if (__builtin_expect(!NativeMathOn(), 0)) return false;
  const uint32_t a = ctx.r3.u32 & ~0xFu;
  const uint32_t b = ctx.r4.u32 & ~0xFu;
  Mat4MulNative(base + a, base + a, base + b);
  return true;
}

bool Usf4NativeMath_82180F00(PPCContext& ctx, uint8_t* base) {
  if (__builtin_expect(!NativeMathOn(), 0)) return false;
  const uint32_t out = ctx.r3.u32;
  const uint32_t a = ctx.r4.u32;
  const uint32_t b = ctx.r5.u32;
  Mat4MulNative(base + out, base + a, base + b);
  ctx.r3.u64 = out;
  return true;
}

bool Usf4NativeMath_82180FD8(PPCContext& ctx, uint8_t* base) {
  if (__builtin_expect(!NativeMathOn(), 0)) return false;
  Vec3TransformNative(base + ctx.r3.u32, base + ctx.r4.u32, base + ctx.r5.u32);
  return true;
}

bool Usf4NativeMath_82181448(PPCContext& ctx, uint8_t* base) {
  if (__builtin_expect(!NativeMathOn(), 0)) return false;
  Mat4InverseNative(base + ctx.r3.u32, base + ctx.r4.u32);
  return true;
}

bool Usf4NativeMath_82180F78(PPCContext& ctx, uint8_t* base) {
  if (__builtin_expect(!NativeMathOn(), 0)) return false;
  const float angle = static_cast<float>(ctx.f1.f64);
  WriteBeF32(base + ctx.r3.u32, std::sin(angle));
  WriteBeF32(base + ctx.r4.u32, std::cos(angle));
  return true;
}

bool Usf4NativeMath_82513070(PPCContext& ctx, uint8_t*) {
  if (__builtin_expect(!NativeMathOn(), 0)) return false;
  ctx.f1.f64 = std::sin(ctx.f1.f64);
  return true;
}

bool Usf4NativeMath_82513150(PPCContext& ctx, uint8_t*) {
  if (__builtin_expect(!NativeMathOn(), 0)) return false;
  ctx.f1.f64 = std::cos(ctx.f1.f64);
  return true;
}

bool Usf4NativeMath_821E5610(PPCContext& ctx, uint8_t* base) {
  if (__builtin_expect(!NativeMathOn(), 0)) return false;
  const uint32_t obj = ctx.r3.u32;
  const uint32_t dst_off = static_cast<uint32_t>((static_cast<int32_t>(ctx.r4.s32) + 120) << 4);
  const uint32_t dst_ea = (obj + dst_off) & ~0xFu;
  const uint32_t src_ea = ctx.r5.u32;
  const uint32_t blocks = ctx.r6.u32;
  if (blocks != 0) {
    const uint32_t bytes = blocks * 16u;
    std::memcpy(base + dst_ea, base + src_ea, bytes);
  }
  // *(uint64_t*)(base + obj) |= r7 (big-endian guest 64-bit word)
  uint64_t cur;
  std::memcpy(&cur, base + obj, 8);
  cur = __builtin_bswap64(cur) | ctx.r7.u64;
  cur = __builtin_bswap64(cur);
  std::memcpy(base + obj, &cur, 8);
  return true;
}

bool Usf4NativeMath_821E56E8(PPCContext& ctx, uint8_t* base) {
  if (__builtin_expect(!NativeMathOn(), 0)) return false;
  const uint32_t obj = ctx.r3.u32;
  const uint32_t dst_off = static_cast<uint32_t>((static_cast<int32_t>(ctx.r4.s32) + 376) << 4);
  const uint32_t dst_ea = (obj + dst_off) & ~0xFu;
  const uint32_t src_ea = ctx.r5.u32;
  const uint32_t blocks = ctx.r6.u32;
  if (blocks != 0) {
    std::memcpy(base + dst_ea, base + src_ea, blocks * 16u);
  }
  uint64_t cur;
  std::memcpy(&cur, base + obj + 8u, 8);
  cur = __builtin_bswap64(__builtin_bswap64(cur) | ctx.r7.u64);
  std::memcpy(base + obj + 8u, &cur, 8);
  return true;
}

bool Usf4NativeMath_82753108(PPCContext& ctx, uint8_t* base) {
  if (__builtin_expect(!NativeMathOn(), 0)) return false;
  DispatchConstPacket(ctx, base, 120, 0u);
  return true;
}

bool Usf4NativeMath_82753098(PPCContext& ctx, uint8_t* base) {
  if (__builtin_expect(!NativeMathOn(), 0)) return false;
  DispatchConstPacket(ctx, base, 376, 8u);
  return true;
}

bool Usf4NativeMath_82756388(PPCContext& ctx, uint8_t* base) {
  if (__builtin_expect(!NativeMathOn(), 0)) return false;
  BuildConstPacket(ctx, base, 0x980000u);
  return true;
}

bool Usf4NativeMath_82756268(PPCContext& ctx, uint8_t* base) {
  if (__builtin_expect(!NativeMathOn(), 0)) return false;
  BuildConstPacket(ctx, base, 0xA00000u);
  return true;
}

bool Usf4NativeMath_82756CA8(PPCContext& ctx, uint8_t* base) {
  if (__builtin_expect(!NativeMathOn(), 0)) return false;
  struct AtomicCacheEntry {
    std::atomic<uint32_t> addr{0};
    std::atomic<PPCFunc*> fn{nullptr};
  };
  static AtomicCacheEntry s_tbl1[256];
  static AtomicCacheEntry s_tbl2[256];

  const uint32_t dev_arg = ctx.r3.u32;
  const uint32_t list_obj = ctx.r4.u32;
  uint32_t cur = ReadBeU32(base + list_obj + 16u);
  uint32_t end = ReadBeU32(base + list_obj + 20u);
  const uint32_t cmd_base = ReadBeU32(base + list_obj + 8u);
  const uint8_t* const tbl1_mem = base + 0x82AAA908u;
  const uint8_t* const tbl2_mem = base + 0x82AAA6C8u;

  while (cur != end) {
    uint32_t ptr = cmd_base + (ReadBeU32(base + cur + 4u) << 2);
    uint32_t w = ReadBeU32(base + ptr);
    while (w != 0x10000u) {
      const uint32_t op = w >> 16;
      const uint32_t stride = w & 0xFFFFu;
      const uint32_t fn1_addr = ReadBeU32(tbl1_mem + (op << 2));
      PPCFunc* fn1 = nullptr;
      if (__builtin_expect(op < 256u, 1)) {
        PPCFunc* cached = s_tbl1[op].fn.load(std::memory_order_acquire);
        if (__builtin_expect(cached != nullptr &&
                                 s_tbl1[op].addr.load(std::memory_order_relaxed) == fn1_addr,
                             1)) {
          fn1 = cached;
        }
      }
      if (__builtin_expect(fn1 == nullptr, 0)) {
        fn1 = rex::runtime::ResolveIndirectFunction(fn1_addr);
        if (op < 256u) {
          s_tbl1[op].addr.store(fn1_addr, std::memory_order_relaxed);
          s_tbl1[op].fn.store(fn1, std::memory_order_release);
        }
      }
      ctx.r3.u64 = dev_arg;
      ctx.r4.u64 = ptr;
      ctx.lr = 0x82756D14u;
      fn1(ctx, base);
      if (ctx.r3.u32 != 0) {
        const uint32_t fn2_addr = ReadBeU32(tbl2_mem + (op << 2));
        PPCFunc* fn2 = nullptr;
        if (__builtin_expect(op < 256u, 1)) {
          PPCFunc* cached = s_tbl2[op].fn.load(std::memory_order_acquire);
          if (__builtin_expect(cached != nullptr &&
                                   s_tbl2[op].addr.load(std::memory_order_relaxed) == fn2_addr,
                               1)) {
            fn2 = cached;
          }
        }
        if (__builtin_expect(fn2 == nullptr, 0)) {
          fn2 = rex::runtime::ResolveIndirectFunction(fn2_addr);
          if (op < 256u) {
            s_tbl2[op].addr.store(fn2_addr, std::memory_order_relaxed);
            s_tbl2[op].fn.store(fn2, std::memory_order_release);
          }
        }
        ctx.r3.u64 = dev_arg;
        ctx.r4.u64 = ptr;
        ctx.lr = 0x82756D30u;
        fn2(ctx, base);
      }
      ptr += (stride << 2);
      w = ReadBeU32(base + ptr);
    }
    cur += 8u;
    end = ReadBeU32(base + list_obj + 20u);
  }
  return true;
}

bool Usf4NativeMath_82778F00(PPCContext& ctx, uint8_t* base) {
  if (__builtin_expect(!NativeMathOn(), 0)) return false;
  struct AtomicCacheEntry {
    std::atomic<uint32_t> addr{0};
    std::atomic<PPCFunc*> fn{nullptr};
  };
  static AtomicCacheEntry s_vcache[64];

  auto call_cached = [&](uint32_t fn_addr, uint32_t node, uint32_t arg4, uint32_t lr_ret) {
    const uint32_t slot = (fn_addr >> 2) & 63u;
    PPCFunc* fn = s_vcache[slot].fn.load(std::memory_order_acquire);
    if (__builtin_expect(fn == nullptr ||
                             s_vcache[slot].addr.load(std::memory_order_relaxed) != fn_addr,
                         0)) {
      fn = rex::runtime::ResolveIndirectFunction(fn_addr);
      s_vcache[slot].addr.store(fn_addr, std::memory_order_relaxed);
      s_vcache[slot].fn.store(fn, std::memory_order_release);
    }
    ctx.r3.u64 = node;
    ctx.r4.u64 = arg4;
    ctx.lr = lr_ret;
    fn(ctx, base);
  };

  const uint32_t obj = ctx.r3.u32;
  const uint32_t arg4 = ctx.r4.u32;
  for (uint32_t node = ReadBeU32(base + obj + 0u); node != 0; node = ReadBeU32(base + node + 8u)) {
    const uint32_t vtbl = ReadBeU32(base + node);
    call_cached(ReadBeU32(base + vtbl + 4u), node, arg4, 0x82778F34u);
  }
  for (uint32_t node = ReadBeU32(base + obj + 4u); node != 0; node = ReadBeU32(base + node + 8u)) {
    const uint32_t vtbl = ReadBeU32(base + node);
    call_cached(ReadBeU32(base + vtbl + 16u), node, arg4, 0x82778F60u);
  }
  return true;
}

bool Usf4NativeMath_82784ED8(PPCContext& ctx, uint8_t* base) {
  if (__builtin_expect(!NativeMathOn(), 0)) return false;
  const uint32_t self = ctx.r3.u32;
  const uint32_t t_fixed = ReadBeU32(base + self + 64u);
  const uint32_t anim_hdr = ReadBeU32(base + self + 12u);
  const uint32_t key_int = t_fixed >> 16;
  const uint32_t key_frac = t_fixed & 0xFFFFu;
  float inv65535;
  const uint32_t inv_bits = 0x37800080u;
  std::memcpy(&inv65535, &inv_bits, 4);
  const float time_f = static_cast<float>(key_frac) * inv65535 + static_cast<float>(key_int);
  const uint32_t values_base = anim_hdr + ReadBeU32(base + anim_hdr + 16u);
  const uint32_t track_count = ReadBeU16(base + anim_hdr + 2u);
  const uint32_t out_base = ReadBeU32(base + self + 40u);
  int32_t out_idx = static_cast<int32_t>(ReadBeU32(base + self + 72u));
  uint32_t out = out_base + static_cast<uint32_t>(out_idx * 112);

  for (int32_t i = 0; i < static_cast<int32_t>(track_count); ++i) {
    const uint32_t track = anim_hdr + ReadBeU32(base + anim_hdr + 20u + static_cast<uint32_t>(i) * 4u);
    const uint8_t flags = base[track + 3u];
    const uint32_t nkeys = ReadBeU16(base + track + 4u);

    int32_t mid = (static_cast<int32_t>(nkeys) - 1) >> 1;
    uint32_t k0 = 0;
    uint32_t k1 = 0;

    if (flags & 0x20u) {
      int32_t lo = 0;
      int32_t hi = static_cast<int32_t>(nkeys);
      const uint32_t keys = track + 8u;
      for (;;) {
        const uint32_t off = static_cast<uint32_t>(mid) << 1;
        k0 = ReadBeU16(base + keys + off);
        k1 = ReadBeU16(base + keys + off + 2u);
        if (k0 == key_int || (k0 < key_int && k1 > key_int)) break;
        if (k0 < key_int) { lo = mid + 1; } else { hi = mid; }
        mid = ((hi - lo - 1) >> 1) + lo;
      }
    } else {
      int32_t lo = 0;
      int32_t hi = static_cast<int32_t>(nkeys);
      const uint32_t keys = track + 8u;
      k1 = base[keys + static_cast<uint32_t>(mid) + 1u];
      for (;;) {
        k0 = base[keys + static_cast<uint32_t>(mid)];
        if (k0 == key_int || (k0 < key_int && k1 > key_int)) break;
        if (k0 < key_int) { lo = mid + 1; } else { hi = mid; }
        mid = ((hi - lo - 1) >> 1) + lo;
        k1 = base[keys + static_cast<uint32_t>(mid) + 1u];
      }
    }

    const uint32_t idx1 = static_cast<uint32_t>(mid + 1);
    const uint16_t bone_id = ReadBeU16(base + track + 0u);
    const uint8_t part_id = base[track + 2u];
    if (out_idx < 0 || ReadBeU16(base + out + 100u) != bone_id || base[out + 102u] != part_id) {
      ++out_idx;
      out += 112u;
      std::memcpy(base + out, base + 0x82133920u, 112u);
      WriteBeF32(base + out + 96u, time_f);
      WriteBeU16(base + out + 100u, bone_id);
      base[out + 102u] = part_id;
    }

    base[out + 103u] |= flags;
    const uint32_t comp = flags & 3u;
    const uint32_t idx_tbl = track + ReadBeU16(base + track + 6u);
    WriteBeF32(base + out + (comp + 8u) * 4u, static_cast<float>(k0));
    WriteBeF32(base + out + (comp + 20u) * 4u, static_cast<float>(k1));

    uint32_t base_i, t0_tag, next_base, t1_tag;
    if (flags & 0x40u) {
      const uint32_t e0 = ReadBeU32(base + idx_tbl + static_cast<uint32_t>(mid) * 4u);
      const uint32_t e1 = ReadBeU32(base + idx_tbl + idx1 * 4u);
      base_i = e0 & 0x3FFFFFFFu;
      t0_tag = e0 >> 30;
      next_base = e1 & 0x3FFFFFFFu;
      t1_tag = e1 >> 30;
    } else {
      const uint32_t e0 = ReadBeU16(base + idx_tbl + static_cast<uint32_t>(mid) * 2u);
      const uint32_t e1 = ReadBeU16(base + idx_tbl + idx1 * 2u);
      base_i = e0 & 0x3FFFu;
      t0_tag = e0 >> 14;
      next_base = e1 & 0x3FFFu;
      t1_tag = e1 >> 14;
    }

    CopyRaw4(base + out + comp * 4u, base + values_base + base_i * 4u);
    CopyRaw4(base + out + (comp + 12u) * 4u, base + values_base + next_base * 4u);
    if (t0_tag != 0u) {
      CopyRaw4(base + out + (comp + 4u) * 4u, base + values_base + (base_i + t0_tag) * 4u);
    } else {
      WriteBeU32(base + out + (comp + 4u) * 4u, 0u);
    }
    if (t1_tag != 0u) {
      CopyRaw4(base + out + (comp + 16u) * 4u, base + values_base + (next_base + 1u) * 4u);
    } else {
      WriteBeU32(base + out + (comp + 16u) * 4u, 0u);
    }
  }

  WriteBeU32(base + self + 72u, static_cast<uint32_t>(out_idx + 1));
  return true;
}

bool Usf4NativeMath_82183D60(PPCContext& ctx, uint8_t* base) {
  if (__builtin_expect(!NativeMathOn(), 0)) return false;
  const uint32_t dst = ctx.r3.u32;
  const uint32_t src = ctx.r4.u32;
  const float x = ReadBeF32(base + src + 0u);
  const float y = ReadBeF32(base + src + 4u);
  const float z = ReadBeF32(base + src + 8u);
  const float w = ReadBeF32(base + src + 12u);
  WriteBeF32(base + dst + 0u, x);
  WriteBeF32(base + dst + 4u, y);
  WriteBeF32(base + dst + 8u, z);
  WriteBeF32(base + dst + 12u, w);
  const float len = std::sqrt(y * y + z * z + x * x);
  ctx.f1.f64 = static_cast<double>(len);
  if (len != 0.0f) {
    const float inv = 1.0f / len;
    WriteBeF32(base + dst + 0u, x * inv);
    WriteBeF32(base + dst + 4u, y * inv);
    WriteBeF32(base + dst + 8u, z * inv);
    WriteBeF32(base + dst + 12u, w * inv);
  }
  return true;
}

bool Usf4NativeMath_821DAB40(PPCContext& ctx, uint8_t* base) {
  if (__builtin_expect(!NativeMathOn(), 0)) return false;
  const uint32_t arr = ctx.r3.u32;
  const uint32_t tmp = ctx.r4.u32;
  uint32_t i = ctx.r5.u32;
  uint32_t j = ctx.r6.u32;
  const uint32_t right = ctx.r7.u32;
  const uint32_t left = i;
  const uint32_t left_end = j - 1u;
  const uint32_t total = right - left + 1u;
  uint32_t k = left;
  while (i <= left_end && j <= right) {
    const uint32_t ka = ReadBeU32(base + arr + (i << 3));
    const uint32_t kb = ReadBeU32(base + arr + (j << 3));
    if (ka <= kb) {
      std::memcpy(base + tmp + (k << 3), base + arr + (i << 3), 8);
      ++i;
    } else {
      std::memcpy(base + tmp + (k << 3), base + arr + (j << 3), 8);
      ++j;
    }
    ++k;
  }
  if (i <= left_end) {
    const uint32_t cnt = left_end - i + 1u;
    std::memcpy(base + tmp + (k << 3), base + arr + (i << 3), cnt << 3);
    k += cnt;
  }
  if (j <= right) {
    const uint32_t cnt = right - j + 1u;
    std::memcpy(base + tmp + (k << 3), base + arr + (j << 3), cnt << 3);
  }
  if (total != 0u) {
    std::memcpy(base + arr + (left << 3), base + tmp + (left << 3), total << 3);
  }
  return true;
}

bool Usf4NativeMath_821F0F40(PPCContext& ctx, uint8_t* base) {
  if (__builtin_expect(!NativeMathOn(), 0)) return false;
  const uint32_t dev = ctx.r3.u32;
  const uint32_t slot = ctx.r4.u32;
  const uint32_t tex = ctx.r5.u32;
  const uint64_t dirty_bit = ctx.r6.u64;
  const uint32_t slot_arr_ea = dev + ((slot + 3230u) << 2);
  const uint32_t old_tex = ReadBeU32(base + slot_arr_ea);
  const uint32_t dst_ea = dev + (slot + 48u) * 24u;
  if (tex != 0u) {
    const uint32_t s0 = ReadBeU32(base + tex + 28u);
    const uint32_t s1 = ReadBeU32(base + tex + 32u);
    const uint32_t s2 = ReadBeU32(base + tex + 36u);
    const uint32_t s3 = ReadBeU32(base + tex + 40u);
    const uint32_t s4 = ReadBeU32(base + tex + 44u);
    const uint32_t s5 = ReadBeU32(base + tex + 48u);
    const uint32_t d0 = ReadBeU32(base + dst_ea + 0u);
    const uint32_t d1 = ReadBeU32(base + dst_ea + 4u);
    const uint32_t d3 = ReadBeU32(base + dst_ea + 12u);
    const uint32_t d4 = ReadBeU32(base + dst_ea + 16u);
    const uint32_t d5 = ReadBeU32(base + dst_ea + 20u);

    const uint32_t nd0 = (d0 & 0x003FFC00u) | (s0 & ~0x003FFC00u);
    const uint32_t r10 = (((s1 << 12) | (s1 >> 20)) & 0xFFFu) + 512u;
    const uint32_t nd1 = (d1 & 0x800u) | (((r10 & 0x1000u) + (s1 & 0x1FFFFFFFu)) & ~0x800u);
    const uint32_t nd3 = (d3 & 0x7FF80000u) | (s3 & ~0x7FF80000u);
    const uint32_t r9 = (((s5 << 12) | (s5 >> 20)) & 0xFFFu) + 512u;
    const uint32_t nd5 = (d5 & 0x1FFu) | (((r9 & 0x1000u) + (s5 & 0x1FFFFE00u)) & ~0x1FFu);

    uint32_t nd4 = (d4 & 0xFFFFFC03u) | (s4 & 0x3FCu);
    const uint32_t min_req = (s4 >> 2) & 0xFu;
    const uint32_t min_lim = base[dev + slot + 12356u];
    const uint32_t min_lod = (min_req > min_lim) ? min_req : min_lim;
    nd4 = (nd4 & ~0x3Cu) | (min_lod << 2);
    const uint32_t max_req = (s4 >> 6) & 0xFu;
    const uint32_t max_lim = base[dev + slot + 12382u];
    const uint32_t max_lod = (max_req < max_lim) ? max_req : max_lim;
    nd4 = (nd4 & ~0x3C0u) | (max_lod << 6);

    WriteBeU32(base + dst_ea + 0u, nd0);
    WriteBeU32(base + dst_ea + 4u, nd1);
    WriteBeU32(base + dst_ea + 8u, s2);
    WriteBeU32(base + dst_ea + 12u, nd3);
    WriteBeU32(base + dst_ea + 16u, nd4);
    WriteBeU32(base + dst_ea + 20u, nd5);

    uint64_t dirty;
    std::memcpy(&dirty, base + dev + 24u, 8);
    dirty = __builtin_bswap64(__builtin_bswap64(dirty) | dirty_bit);
    std::memcpy(base + dev + 24u, &dirty, 8);
  } else {
    WriteBeU32(base + dst_ea, ReadBeU32(base + dst_ea) & 0xFFFFFFFCu);
  }
  WriteBeU32(base + slot_arr_ea, tex);
  if (old_tex != 0u) {
    const uint32_t fence = ReadBeU32(base + dev + 11036u);
    if (fence != 0u) {
      WriteBeU32(base + old_tex + 8u, fence);
    } else if ((ReadBeU32(base + dev + 11040u) & ReadBeU32(base + old_tex)) != 0u) {
      uint32_t cur = ReadBeU32(base + dev + 13928u);
      const uint32_t end = ReadBeU32(base + dev + 13932u);
      if (cur >= end) {
        ctx.r3.u64 = dev;
        ctx.lr = 0x821F109Cu;
        __imp__sub_821FC690(ctx, base);
        cur = ctx.r3.u32;
      }
      WriteBeU32(base + cur + 0u, (old_tex >> 2) & 0x3FFFFFFFu);
      WriteBeU32(base + cur + 4u, 0xFFFFFFFFu);
      WriteBeU32(base + dev + 13928u, cur + 8u);
    }
  }
  return true;
}

bool Usf4NativeMath_82774220(PPCContext& ctx, uint8_t* base) {
  if (__builtin_expect(!NativeMathOn(), 0)) return false;
  const uint32_t self = ctx.r3.u32;
  const uint32_t draw_ctx = ctx.r4.u32;
  const uint32_t mat_idx = ctx.r5.u32;
  const uint32_t ovr_arg = ctx.r6.u32;
  const uint32_t cmd_ctx = draw_ctx + 1984u;
  const uint32_t mat_tbl = ReadBeU32(base + ReadBeU32(base + self) + 12u);
  uint32_t mat = ReadBeU32(base + mat_tbl + (mat_idx << 2));
  if (mat == 0u) return true;

  const uint32_t tex_holder = ReadBeU32(base + draw_ctx + 2548u);
  const uint32_t ovr = (ovr_arg != 0u) ? (ovr_arg + 112u) : 0u;
  alignas(16) uint8_t uv_buf[32];
  for (uint32_t k = 0; k < 8u; ++k) {
    WriteBeU32(uv_buf + k * 4u, 0x3F800000u);
  }
  const int32_t count = static_cast<int32_t>(ReadBeU16(base + mat));
  for (int32_t i = 0; i < count; ++i) {
    uint32_t tex_obj;
    if (tex_holder != 0u) {
      const uint32_t sel = base[mat + 5u];
      tex_obj = ReadBeU32(base + ReadBeU32(base + tex_holder + 4u) + (sel << 2));
    } else {
      ctx.lr = 0x82774330u;
      __imp__sub_8277C8C8(ctx, base);
      tex_obj = ReadBeU32(base + ReadBeU32(base + ctx.r3.u32 + 4u));
    }
    if (ReadBeU32(base + tex_obj + 4u) != 0u) {
      const uint32_t cb = ReadBeU32(base + draw_ctx + 2528u);
      const uint32_t p = ReadBeU32(base + cb + 12u);
      WriteBeU32(base + p + 0u, 0x00440003u);
      WriteBeU32(base + p + 4u, static_cast<uint32_t>(i));
      WriteBeU32(base + p + 8u, ReadBeU32(base + tex_obj));
      WriteBeU32(base + cb + 12u, p + 12u);
    }
    const uint32_t b6 = base[mat + 6u];
    const uint32_t w_lo = ReadBeU32(base + 0x82134E60u + ((b6 << 2) & 0x3Cu));
    const uint32_t w_hi = ReadBeU32(base + 0x82134E60u + ((b6 >> 2) & 0x3Cu));
    const uint32_t sampler_w = ((w_hi & 0xFFu) << 24) | ((w_lo & 0xFFu) << 16);
    {
      const uint32_t cb = ReadBeU32(base + cmd_ctx + 544u);
      const uint32_t p = ReadBeU32(base + cb + 12u);
      WriteBeU32(base + p + 0u, 0x00190003u);
      WriteBeU32(base + p + 4u, static_cast<uint32_t>(i));
      WriteBeU32(base + p + 8u, sampler_w);
      WriteBeU32(base + cb + 12u, p + 12u);
    }
    const bool skip_ovr = (ovr != 0u) && ((i & 0x20) == 0) && ((base[ovr + 4u] & (1u << (i & 31))) != 0u);
    if (!skip_ovr) {
      const uint32_t b7 = base[mat + 7u];
      const uint32_t p5 = ReadBeU32(base + 0x82134E6Cu + ((b7 << 2) & 0x3Cu));
      const uint32_t p6 = ReadBeU32(base + 0x82134E6Cu + ((b7 >> 2) & 0x3Cu));
      ctx.r3.u64 = cmd_ctx;
      ctx.r4.u64 = static_cast<uint32_t>(i);
      ctx.r5.u64 = p5;
      ctx.r6.u64 = p6;
      ctx.r7.s64 = 2;
      ctx.r8.s64 = 1;
      ctx.lr = 0x82774400u;
      __imp__sub_827A5438(ctx, base);
    }
    if (i < 4) {
      CopyRaw4(uv_buf + static_cast<uint32_t>(i) * 8u, base + mat + 8u);
      CopyRaw4(uv_buf + static_cast<uint32_t>(i) * 8u + 4u, base + mat + 12u);
    }
    mat += 12u;
  }
  EmitConstPacketRaw(base, draw_ctx + 2520u, 0x980000u, 47u, uv_buf, 1u);
  EmitConstPacketRaw(base, draw_ctx + 2520u, 0x980000u, 48u, uv_buf + 16, 1u);
  return true;
}

bool Usf4NativeMath_8218F738(PPCContext& ctx, uint8_t* base) {
  if (__builtin_expect(!NativeMathOn(), 0)) return false;
  QuatToMat4Native(base + ctx.r3.u32, base + ctx.r4.u32);
  return true;
}

bool Usf4NativeMath_8218F838(PPCContext& ctx, uint8_t* base) {
  if (__builtin_expect(!NativeMathOn(), 0)) return false;
  EulerToQuatNative(base + ctx.r3.u32, static_cast<float>(ctx.f1.f64), static_cast<float>(ctx.f2.f64),
                    static_cast<float>(ctx.f3.f64));
  return true;
}

bool Usf4NativeMath_8218FEF8(PPCContext& ctx, uint8_t* base) {
  if (__builtin_expect(!NativeMathOn(), 0)) return false;
  QuatMulNative(base + ctx.r3.u32, base + ctx.r4.u32, base + ctx.r5.u32);
  return true;
}

bool Usf4NativeMath_82796E70(PPCContext& ctx, uint8_t* base) {
  if (__builtin_expect(!NativeMathOn(), 0)) return false;
  const uint32_t self = ctx.r3.u32;
  const uint32_t bone_idx = ctx.r4.u32;
  const uint32_t state_base = ReadBeU32(base + self + 20u);
  const uint32_t bone_state = state_base + (bone_idx << 6);
  uint32_t flags = ReadBeU32(base + bone_state);
  if (flags & 0x80000000u) {
    ctx.r3.s64 = 1;
    return true;
  }
  const uint32_t bone_def = ReadBeU32(base + ReadBeU32(base + self + 4u) + 8u) + bone_idx * 80u;
  const int32_t parent = static_cast<int16_t>(ReadBeU16(base + bone_def));
  if (parent >= 0 && !(ReadBeU32(base + state_base + (static_cast<uint32_t>(parent) << 6)) & 0x80000000u)) {
    ctx.r3.s64 = 0;
    return true;
  }
  const uint32_t trs_base = ReadBeU32(base + self + 16u);
  const uint32_t trs = trs_base + bone_idx * 48u;
  if (flags & 0x10001u) {
    std::memcpy(base + trs, base + bone_state + 16u, 16);
  } else {
    std::memcpy(base + trs, base + bone_def + 64u, 16);
  }
  if (flags & 0x20002u) {
    float deg2rad;
    const uint32_t d2r_bits = 0x3C8EFA35u;
    std::memcpy(&deg2rad, &d2r_bits, 4);
    EulerToQuatNative(base + trs + 16u, ReadBeF32(base + bone_state + 32u) * deg2rad,
                      ReadBeF32(base + bone_state + 36u) * deg2rad,
                      ReadBeF32(base + bone_state + 40u) * deg2rad);
  } else {
    ctx.r3.u64 = trs + 16u;
    ctx.r4.u64 = bone_def + 16u;
    ctx.lr = 0x82796F58u;
    __imp__sub_8218F9E0(ctx, base);
  }
  if (flags & 0x40004u) {
    std::memcpy(base + trs + 32u, base + bone_state + 48u, 16);
  } else {
    WriteBeU32(base + trs + 32u, 0x3F800000u);
    WriteBeU32(base + trs + 36u, 0x3F800000u);
    WriteBeU32(base + trs + 40u, 0x3F800000u);
    WriteBeU32(base + trs + 44u, 0x3F800000u);
  }
  if (parent >= 0) {
    const uint32_t up = static_cast<uint32_t>(parent);
    if (!(flags & 0x10000u)) {
      const uint32_t world_base = ReadBeU32(base + self + 36u);
      Vec3TransformNative(base + trs, base + trs, base + world_base + (up << 6));
    }
    if (!(flags & 0x20000u)) {
      QuatMulNative(base + trs + 16u, base + trs_base + up * 48u + 16u, base + trs + 16u);
    }
    if (!(flags & 0x40000u)) {
      const uint8_t* ps = base + trs_base + up * 48u + 32u;
      uint8_t* ds = base + trs + 32u;
      WriteBeF32(ds + 0u,  ReadBeF32(ds + 0u)  * ReadBeF32(ps + 0u));
      WriteBeF32(ds + 4u,  ReadBeF32(ds + 4u)  * ReadBeF32(ps + 4u));
      WriteBeF32(ds + 8u,  ReadBeF32(ds + 8u)  * ReadBeF32(ps + 8u));
      WriteBeF32(ds + 12u, ReadBeF32(ds + 12u) * ReadBeF32(ps + 12u));
    }
  }
  const uint32_t wm = ReadBeU32(base + self + 36u) + (bone_idx << 6);
  alignas(16) uint8_t rot_m[64];
  QuatToMat4Native(rot_m, base + trs + 16u);
  const float sx = ReadBeF32(base + trs + 32u);
  const float sy = ReadBeF32(base + trs + 36u);
  const float sz = ReadBeF32(base + trs + 40u);
  for (uint32_t c = 0; c < 4u; ++c) {
    WriteBeF32(base + wm + 0u + c * 4u,  ReadBeF32(rot_m + 0u + c * 4u)  * sx);
    WriteBeF32(base + wm + 16u + c * 4u, ReadBeF32(rot_m + 16u + c * 4u) * sy);
    WriteBeF32(base + wm + 32u + c * 4u, ReadBeF32(rot_m + 32u + c * 4u) * sz);
  }
  std::memcpy(base + wm + 48u, base + trs, 16);
  flags = ReadBeU32(base + bone_state) | 0x80000000u;
  WriteBeU32(base + bone_state, flags);
  ctx.r3.s64 = 1;
  return true;
}

bool Usf4NativeMath_827967B8(PPCContext& ctx, uint8_t* base) {
  if (__builtin_expect(!NativeMathOn(), 0)) return false;
  const uint32_t self = ctx.r3.u32;
  const uint32_t skin_out = ReadBeU32(base + self + 40u);
  if (skin_out == 0u) {
    ctx.r3.s64 = 0;
    return true;
  }
  const uint32_t inv_bind = ReadBeU32(base + ReadBeU32(base + self + 4u) + 12u);
  if (inv_bind == 0u) {
    ctx.r3.s64 = 0;
    return true;
  }
  const int32_t count = static_cast<int32_t>(ReadBeU32(base + self + 52u));
  const uint32_t world_base = ReadBeU32(base + self + 36u);
  for (int32_t i = 0; i < count; ++i) {
    const uint32_t off = static_cast<uint32_t>(i) << 6;
    Mat4MulTransposeNative(base + skin_out + off, base + inv_bind + off, base + world_base + off);
  }
  ctx.r3.s64 = 1;
  return true;
}

bool Usf4NativeMath_82781620(PPCContext& ctx, uint8_t* base) {
  if (__builtin_expect(!NativeMathOn(), 0)) return false;
  const uint32_t self = ctx.r3.u32;
  int32_t idx = static_cast<int32_t>(ReadBeU32(base + self + 20u));
  const int32_t orig_idx = idx;
  const int32_t target = static_cast<int16_t>(ReadBeU16(base + self + 8u));
  const uint32_t arr = ReadBeU32(base + self + 0u);
  const int32_t max_idx = static_cast<int32_t>(ReadBeU32(base + self + 4u)) - 1;
  for (;;) {
    const uint32_t elem = arr + (static_cast<uint32_t>(idx) << 2);
    const int32_t k0 = static_cast<int16_t>(ReadBeU16(base + elem));
    if (k0 > target) {
      --idx;
    } else {
      const int32_t k1 = static_cast<int16_t>(ReadBeU16(base + elem + 4u));
      if (k1 > target) break;
      ++idx;
    }
    if (idx <= 0) {
      idx = 0;
      break;
    }
    if (idx >= max_idx) {
      idx = max_idx;
      break;
    }
  }
  WriteBeU32(base + self + 20u, static_cast<uint32_t>(idx));
  if (idx - orig_idx > 1) {
    --idx;
  }
  WriteBeU32(base + self + 24u, static_cast<uint32_t>(idx));
  return true;
}

bool Usf4NativeMath_8279ADA0(PPCContext& ctx, uint8_t* base) {
  if (__builtin_expect(!NativeMathOn(), 0)) return false;
  const uint32_t self = ctx.r3.u32;
  const uint32_t draw_ctx = ctx.r4.u32;
  ctx.lr = 0x8279ADC0u;
  __imp__sub_827939C0(ctx, base);
  const uint32_t pass_idx = ReadBeU32(base + self + 80u);
  const uint32_t shader_pair = ReadBeU32(base + ReadBeU32(base + ctx.r3.u32 + 4u) + (pass_idx << 2));
  {
    const uint32_t cb = ReadBeU32(base + draw_ctx + 2528u);
    const uint32_t p = ReadBeU32(base + cb + 12u);
    const uint32_t vs = ReadBeU32(base + ReadBeU32(base + shader_pair + 48u) + 4u);
    WriteBeU32(base + p + 0u, 0x00420003u);
    WriteBeU32(base + p + 4u, vs);
    WriteBeU32(base + p + 8u, 0u);
    WriteBeU32(base + cb + 12u, p + 12u);
  }
  {
    const uint32_t cb = ReadBeU32(base + draw_ctx + 2528u);
    const uint32_t p = ReadBeU32(base + cb + 12u);
    const uint32_t ps = ReadBeU32(base + ReadBeU32(base + shader_pair + 52u) + 4u);
    WriteBeU32(base + p + 0u, 0x00430003u);
    WriteBeU32(base + p + 4u, ps);
    WriteBeU32(base + p + 8u, 0u);
    WriteBeU32(base + cb + 12u, p + 12u);
  }
  ctx.r3.u64 = self + 4u;
  ctx.r4.u64 = draw_ctx;
  Usf4NativeMath_82778F00(ctx, base);
  return true;
}

bool Usf4NativeMath_827965E0(PPCContext& ctx, uint8_t* base) {
  if (__builtin_expect(!NativeMathOn(), 0)) return false;
  const uint32_t self = ctx.r3.u32;
  if (ReadBeU32(base + self + 96u) == 0u) return true;
  const uint32_t cur = ReadBeU32(base + self + 64u);
  const uint32_t count = ReadBeU32(base + self + 76u);
  const uint32_t prev = ReadBeU32(base + self + 68u);
  const uint32_t arr = ReadBeU32(base + self + 8u);
  const uint32_t next_raw = cur + 1u;
  const uint32_t next = count ? (next_raw % count) : next_raw;
  WriteBeU32(base + self + 68u, cur);
  WriteBeU32(base + self + 72u, prev);
  WriteBeU32(base + self + 64u, next);
  const uint32_t entry = ReadBeU32(base + arr + (next << 2));
  const uint32_t o0 = ReadBeU32(base + entry + 0u);
  const uint32_t o4 = ReadBeU32(base + entry + 4u);
  const uint32_t o8 = ReadBeU32(base + entry + 8u);
  WriteBeU32(base + self + 28u, o0 + entry);
  WriteBeU32(base + self + 32u, o4 + entry);
  WriteBeU32(base + self + 36u, o8 ? (o8 + entry) : 0u);
  const uint32_t hdr = ReadBeU32(base + self + 4u);
  uint32_t p12 = 0u;
  if (ReadBeU32(base + hdr + 12u) != 0u) {
    const uint32_t o12 = ReadBeU32(base + entry + 12u);
    p12 = o12 ? (o12 + entry) : 0u;
  }
  const uint32_t o16 = ReadBeU32(base + entry + 16u);
  const uint32_t o20 = ReadBeU32(base + entry + 20u);
  WriteBeU32(base + self + 40u, p12);
  WriteBeU32(base + self + 44u, o16 ? (o16 + entry) : 0u);
  WriteBeU32(base + self + 48u, o20 ? (o20 + entry) : 0u);
  WriteBeU32(base + self + 96u, 0u);
  const uint32_t prev_entry = ReadBeU32(base + arr + (cur << 2));
  ctx.r5.u64 = ctx.r4.u32 & ~8u;
  ctx.r3.u64 = entry;
  ctx.r4.u64 = prev_entry;
  __imp__sub_82782350(ctx, base);
  return true;
}

bool Usf4NativeMath_82780A30(PPCContext& ctx, uint8_t* base) {
  if (__builtin_expect(!NativeMathOn(), 0)) return false;
  const uint32_t self = ctx.r3.u32;
  const uint32_t flags = ReadBeU32(base + self + 600u);
  if ((flags & 0x200u) == 0u) {
    ctx.lr = 0x82780A50u;
    __imp__sub_8278FE10(ctx, base);
    const int64_t dt_scale = static_cast<int32_t>(ReadBeU32(base + ctx.r3.u32 + 204u));
    uint32_t ch = self + 188u;
    for (int i = 0; i < 8; ++i, ch += 36u) {
      if (ReadBeU32(base + ch - 8u) != 0u) {
        const int64_t rate = static_cast<int32_t>(ReadBeU32(base + ch + 8u));
        const int32_t delta = static_cast<int32_t>((rate * dt_scale) >> 16);
        const uint32_t cur_t = ReadBeU32(base + ch);
        WriteBeU32(base + ch, cur_t + static_cast<uint32_t>(delta));
      }
    }
  }
  bool any_zero = false;
  for (int i = 0; i < 8; ++i) {
    if (ReadBeU32(base + self + 208u + static_cast<uint32_t>(i * 36)) == 0u) {
      any_zero = true;
      break;
    }
  }
  uint32_t flags604 = ReadBeU32(base + self + 604u);
  if (!any_zero && (flags & 0x100u) == 0u) {
    flags604 |= 2u;
  } else {
    if (!any_zero) {
      const uint32_t sub8 = ReadBeU32(base + self + 8u);
      const uint32_t max_sub = ReadBeU32(base + sub8 + 28u) << 16;
      uint32_t ch = self + 188u;
      for (int i = 0; i < 8; ++i, ch += 36u) {
        if (ReadBeU32(base + ch - 8u) != 0u) {
          WriteBeU32(base + ch, ReadBeU32(base + ch) - max_sub);
        }
      }
    }
    flags604 &= ~2u;
  }
  WriteBeU32(base + self + 604u, flags604);
  constexpr int32_t kMaxLoops = 0x7FFFFFFE;
  uint32_t ch = self + 188u;
  for (int i = 0; i < 8; ++i, ch += 36u) {
    if (ReadBeU32(base + ch - 8u) == 0u) continue;
    int32_t t = static_cast<int32_t>(ReadBeU32(base + ch));
    const int32_t dur = static_cast<int32_t>(ReadBeU32(base + ch + 4u));
    const int32_t loop_flag = static_cast<int32_t>(ReadBeU32(base + ch + 24u));
    if (t >= dur) {
      if (loop_flag != 0) {
        const int32_t q = (dur && !(t == INT32_MIN && dur == -1)) ? (t / dur) : 0;
        t -= q * dur;
        WriteBeU32(base + ch, static_cast<uint32_t>(t));
        int32_t loops = static_cast<int32_t>(ReadBeU32(base + ch + 20u)) + 1;
        if (loops >= kMaxLoops) loops = kMaxLoops;
        WriteBeU32(base + ch + 20u, static_cast<uint32_t>(loops));
      } else {
        WriteBeU32(base + ch, static_cast<uint32_t>(dur));
        WriteBeU32(base + ch + 20u, 1u);
      }
    } else if (t < 0) {
      if (loop_flag != 0) {
        const int32_t q = (dur && !(t == INT32_MIN && dur == -1)) ? (t / dur) : 0;
        t += (1 - q) * dur;
        int32_t loops = static_cast<int32_t>(ReadBeU32(base + ch + 20u)) - 1;
        if (loops < 0) loops = 0;
        WriteBeU32(base + ch, static_cast<uint32_t>(t));
        WriteBeU32(base + ch + 20u, static_cast<uint32_t>(loops));
      } else {
        WriteBeU32(base + ch, 0u);
        WriteBeU32(base + ch + 20u, 0u);
      }
    }
    ctx.r3.u64 = ch - 8u;
    Usf4NativeMath_82781620(ctx, base);
  }
  ctx.r3.u64 = self;
  ctx.lr = 0x82780C1Cu;
  __imp__sub_827803C8(ctx, base);
  return true;
}

bool Usf4NativeMath_82799850(PPCContext& ctx, uint8_t* base) {
  if (__builtin_expect(!NativeMathOn(), 0)) return false;
  const uint32_t mat = ctx.r3.u32;
  const uint32_t draw_ctx = ctx.r4.u32;
  const uint32_t st = draw_ctx + 1984u;
  const uint32_t cb = ReadBeU32(base + st + 544u);
  uint32_t p = ReadBeU32(base + cb + 12u);
  const uint16_t flags = ReadBeU16(base + mat + 112u);

  if (flags & 0x4u) {
    const uint32_t v152 = ReadBeU32(base + mat + 152u);
    const uint32_t v156 = ReadBeU32(base + mat + 156u);
    const uint32_t v160 = ReadBeU32(base + mat + 160u);
    WriteBeU32(base + p + 0u, 0x000E0002u);
    WriteBeU32(base + p + 4u, v152);
    WriteBeU32(base + p + 8u, 0x000F0003u);
    WriteBeU32(base + p + 12u, v156);
    WriteBeU32(base + p + 16u, v160);
    p += 20u;
    WriteBeU32(base + st + 52u, v152);
    WriteBeU32(base + st + 56u, v156);
    WriteBeU32(base + st + 60u, v160);
  }
  if (ReadBeU32(base + mat + 144u) == 0u && (flags & 0x8u) != 0u) {
    WriteBeU32(base + p + 0u, 0x00170003u);
    WriteBeU32(base + p + 4u, 0u);
    WriteBeU32(base + p + 8u, 0x00010001u);
    WriteBeU32(base + p + 12u, 0x00170003u);
    WriteBeU32(base + p + 16u, 1u);
    WriteBeU32(base + p + 20u, 0x00010001u);
    p += 24u;
    WriteBeU32(base + st + 44u, 0x00010001u);
    WriteBeU32(base + st + 48u, 0x00010001u);
  }
  if (flags & 0x1u) {
    const uint32_t v148 = ReadBeU32(base + mat + 148u);
    WriteBeU32(base + p + 0u, 0x00150002u);
    WriteBeU32(base + p + 4u, v148);
    p += 8u;
    WriteBeU32(base + st + 72u, v148);
  }
  if (flags & 0x100u) {
    const uint32_t v180 = ReadBeU32(base + mat + 180u);
    WriteBeU32(base + p + 0u, 0x000A0003u);
    WriteBeU32(base + p + 4u, 1u);
    WriteBeU32(base + p + 8u, v180);
    p += 12u;
    WriteBeU32(base + st + 68u, v180);
  }
  if (flags & 0x20u) {
    const uint32_t v164 = ReadBeU32(base + mat + 164u);
    const uint32_t v168 = ReadBeU32(base + mat + 168u);
    const uint32_t v180 = ReadBeU32(base + mat + 180u);
    WriteBeU32(base + p + 0u, 0x000B0002u);
    WriteBeU32(base + p + 4u, v164);
    WriteBeU32(base + p + 8u, 0x000C0002u);
    WriteBeU32(base + p + 12u, v168);
    WriteBeU32(base + p + 16u, 0x000A0003u);
    WriteBeU32(base + p + 20u, 1u);
    WriteBeU32(base + p + 24u, v180);
    p += 28u;
    WriteBeU32(base + st + 0u, v164);
    WriteBeU32(base + st + 4u, v168);
    WriteBeU32(base + st + 68u, v180);
  }
  WriteBeU32(base + cb + 12u, p);

  const uint32_t r28 = draw_ctx + 16u;
  const uint32_t r26 = ReadBeU32(base + draw_ctx + 1644u);
  const uint32_t orig_sp = ctx.r1.u32;
  ctx.r1.u32 = orig_sp - 192u;
  const uint32_t sp = ctx.r1.u32;
  if ((flags & 0x40u) != 0u && r26 != 0u) {
    WriteBeU32(base + sp + 80u, 0u);
    ctx.r3.u64 = ReadBeU32(base + r28 + 1680u);
    ctx.r4.u64 = 3u;
    ctx.r5.u64 = sp + 80u;
    ctx.lr = 0x82799ACCu;
    __imp__sub_827561F8(ctx, base);
    if (ReadBeU32(base + sp + 80u) != 0u) {
      ctx.r3.u64 = ReadBeU32(base + r28 + 1680u);
      ctx.r4.u64 = 48u;
      ctx.r5.u64 = r28 + 1648u;
      ctx.r6.u64 = 1u;
      ctx.lr = 0x82799AECu;
      __imp__sub_82756268(ctx, base);
    }
  }
  if (r26 != 0u) {
    const uint32_t v172 = ReadBeU32(base + mat + 172u);
    if (v172 != 0u && (flags & 0xCu) != 0u && (flags & 0x40u) != 0u) {
      WriteBeU32(base + r28 + 1632u, v172);
      const uint32_t cb2 = ReadBeU32(base + st + 544u);
      const uint32_t p2 = ReadBeU32(base + cb2 + 12u);
      const uint32_t v180 = ReadBeU32(base + mat + 180u);
      WriteBeU32(base + p2 + 0u, 0x000A0003u);
      WriteBeU32(base + p2 + 4u, 1u);
      WriteBeU32(base + p2 + 8u, v180);
      WriteBeU32(base + cb2 + 12u, p2 + 12u);
      WriteBeU32(base + st + 68u, v180);
    }
  }
  if (ReadBeU32(base + r28 + 1632u) != 0u) {
    WriteBeU32(base + sp + 80u, 0u);
    ctx.r3.u64 = ReadBeU32(base + r28 + 1680u);
    ctx.r4.u64 = 4u;
    ctx.r5.u64 = sp + 80u;
    ctx.lr = 0x82799B70u;
    __imp__sub_827561F8(ctx, base);
    if (ReadBeU32(base + sp + 80u) != 0u) {
      const float f0 = ReadBeF32(base + r28 + 1664u);
      const float f12 = ReadBeF32(base + r28 + 1668u);
      const float diff = f12 - f0;
      const float inv = 1.0f / diff;
      WriteBeF32(base + sp + 96u, f0);
      WriteBeF32(base + sp + 100u, diff);
      WriteBeF32(base + sp + 104u, inv * f12);
      WriteBeF32(base + sp + 108u, inv * -1.0f);
      ctx.r3.u64 = ReadBeU32(base + r28 + 1680u);
      ctx.r4.u64 = 50u;
      ctx.r5.u64 = sp + 96u;
      ctx.r6.u64 = 1u;
      ctx.lr = 0x82799BC8u;
      __imp__sub_82756388(ctx, base);
    }
  }
  if (base[mat + 116u] != 0u) {
    for (uint32_t i = 0; i < 4u; ++i) {
      ctx.r3.u64 = st;
      ctx.r4.u64 = i;
      ctx.r5.u64 = 1u;
      ctx.r6.u64 = 1u;
      ctx.r7.u64 = 2u;
      ctx.r8.u64 = 1u;
      ctx.lr = 0x82799BF0u;
      __imp__sub_827A5438(ctx, base);
    }
  }
  ctx.r1.u32 = orig_sp;
  CopyRaw4(base + st + 108u, base + mat + 128u);
  CopyRaw4(base + st + 112u, base + mat + 132u);
  CopyRaw4(base + st + 116u, base + mat + 136u);
  CopyRaw4(base + st + 120u, base + mat + 140u);
  return true;
}

static inline void UpdateFogFromBoneOrCam(PPCContext& ctx, uint8_t* base,
                                          uint32_t r28, uint32_t r29, uint32_t r27, uint32_t r26,
                                          uint32_t r30, bool subtract_from_far) {
  const uint32_t orig_sp = ctx.r1.u32;
  ctx.r1.u32 = orig_sp - 432u;
  const uint32_t sp = ctx.r1.u32;
  const uint32_t f1688 = ReadBeU32(base + r30 + 1688u);
  if (f1688 & 1u) {
    ctx.r3.u64 = sp + 160u;
    ctx.r4.u64 = r30;
    ctx.r5.u64 = r30 + 64u;
    if (!Usf4NativeMath_82180F00(ctx, base)) {
      ctx.lr = 0x82799FE8u;
      __imp__sub_82180F00(ctx, base);
    }
    std::memcpy(base + r30 + 1696u, base + ctx.r3.u32, 64u);
    WriteBeU32(base + r30 + 1688u, f1688 & ~1u);
  }
  uint8_t view_mat[64];
  std::memcpy(view_mat, base + r30 + 1696u, 64u);
  std::memcpy(base + sp + 160u, view_mat, 64u);
  uint8_t pos_buf[16];
  std::memcpy(pos_buf, base + r28, 16u);
  std::memcpy(base + sp + 144u, pos_buf, 16u);

  if (r29 != 0u && r26 != 0u && ReadBeU32(base + r30 + 1608u) != 0u) {
    const uint32_t p0 = ReadBeU32(base + r29);
    const uint32_t off = r27 << 2;
    const uint32_t t1 = ReadBeU32(base + ReadBeU32(base + p0 + 8u) + off);
    const int32_t idx = static_cast<int32_t>(ReadBeU32(base + ReadBeU32(base + p0 + 24u) + off));
    if (idx >= 0) {
      const uint32_t hdr_off = ((static_cast<uint32_t>(ReadBeU16(base + t1 + 18u)) + 27u) << 1) & ~1u;
      const uint32_t base2 = ReadBeU32(base + r26);
      const uint32_t rel = ReadBeU32(base + base2 + 12u);
      const uint32_t arr_base = rel ? (base2 + rel) : 0u;
      const uint32_t bone_idx = ReadBeU16(base + t1 + hdr_off + (static_cast<uint32_t>(idx) << 1));
      const uint32_t m_addr = arr_base + (bone_idx << 6);
      // Transpose 4x4 bone matrix (rows m[0..3] with last column set to 0,0,0,1)
      uint8_t m_t[64];
      for (int c = 0; c < 3; ++c) {
        CopyRaw4(m_t + c * 16 + 0, base + m_addr + 0 * 16 + c * 4);
        CopyRaw4(m_t + c * 16 + 4, base + m_addr + 1 * 16 + c * 4);
        CopyRaw4(m_t + c * 16 + 8, base + m_addr + 2 * 16 + c * 4);
        WriteBeU32(m_t + c * 16 + 12, 0u);
      }
      CopyRaw4(m_t + 3 * 16 + 0, base + m_addr + 0 * 16 + 12);
      CopyRaw4(m_t + 3 * 16 + 4, base + m_addr + 1 * 16 + 12);
      CopyRaw4(m_t + 3 * 16 + 8, base + m_addr + 2 * 16 + 12);
      WriteBeU32(m_t + 3 * 16 + 12, 0x3F800000u);
      std::memcpy(base + sp + 80u, m_t, 64u);
      ctx.r3.u64 = sp + 224u;
      ctx.r4.u64 = sp + 80u;
      ctx.r5.u64 = sp + 160u;
      if (!Usf4NativeMath_82180F00(ctx, base)) {
        ctx.lr = 0x8279A180u;
        __imp__sub_82180F00(ctx, base);
      }
      std::memcpy(base + sp + 160u, base + ctx.r3.u32, 64u);
    }
  }
  ctx.r3.u64 = sp + 144u;
  ctx.r4.u64 = sp + 144u;
  ctx.r5.u64 = sp + 160u;
  if (!Usf4NativeMath_82180FD8(ctx, base)) {
    ctx.lr = 0x8279A1ACu;
    __imp__sub_82180FD8(ctx, base);
  }
  const uint32_t f1688_b = ReadBeU32(base + r30 + 1688u);
  if (f1688_b & 0x10u) {
    const float f0 = ReadBeF32(base + r30 + 168u);
    const float f13 = ReadBeF32(base + r30 + 184u);
    const float k = -(f13 / f0);
    const float m = -((f0 * k) / (1.0f - f0));
    WriteBeU32(base + r30 + 1688u, f1688_b & ~0x10u);
    WriteBeF32(base + r30 + 1952u, k);
    WriteBeF32(base + r30 + 1956u, m);
  }
  const float z = ReadBeF32(base + sp + 152u);
  const float f3 = ReadBeF32(base + r30 + 1956u);
  const float f1 = subtract_from_far ? (f3 - z) : z;
  const float f2 = ReadBeF32(base + r30 + 1952u);
  ctx.r3.u64 = r30 + 1968u;
  ctx.f1.f64 = f1;
  ctx.f2.f64 = f2;
  ctx.f3.f64 = f3;
  ctx.lr = 0x8279A430u;
  __imp__sub_827A41E0(ctx, base);
  ctx.r1.u32 = orig_sp;
}

bool Usf4NativeMath_82799E98(PPCContext& ctx, uint8_t* base) {
  if (__builtin_expect(!NativeMathOn(), 0)) return false;
  const uint32_t mat = ctx.r3.u32;
  const uint32_t draw_ctx = ctx.r4.u32;
  const uint32_t r28 = ctx.r5.u32;
  const uint32_t r29 = ctx.r6.u32;
  const uint32_t r27 = ctx.r7.u32;
  const uint32_t r26 = ctx.r8.u32;
  const uint32_t st = draw_ctx + 1984u;
  const uint32_t mode = ReadBeU32(base + draw_ctx + 2100u);
  if (mode != 0u && mode != 2u) {
    ctx.r3.u64 = 0u;
    return true;
  }
  const uint16_t flags = ReadBeU16(base + mat + 112u);
  const uint32_t dc_flags = ReadBeU32(base + draw_ctx + 2544u);
  if (flags & 0xF80u) {
    if (dc_flags & 0x80u) {
      uint32_t tech_off = 0u;
      if (flags & 0x200u) tech_off = 284u;
      else if (flags & 0x400u) tech_off = 288u;
      else if (flags & 0x800u) tech_off = 292u;
      else if (flags & 0x180u) tech_off = 280u;
      if (tech_off != 0u) WriteBeU32(base + st + 112u, ReadBeU32(base + st + tech_off));
    }
  } else if ((flags & 0x8u) != 0u && (dc_flags & 0x10u) != 0u) {
    WriteBeU32(base + st + 112u, ReadBeU32(base + st + 276u));
  }

  constexpr uint32_t kFogCacheAddr = 0x82AACB2Cu;
  if (flags & 0x8u) {
    const uint8_t sub_type = base[mat + 115u];
    if (sub_type == 0u) {
      WriteBeU32(base + st + 116u, 5u);
      if (dc_flags & 0x4u) {
        if (flags & 0x1000u) {
          WriteBeU32(base + st + 120u, ReadBeU32(base + kFogCacheAddr));
        } else {
          UpdateFogFromBoneOrCam(ctx, base, r28, r29, r27, r26, draw_ctx + 16u,
                                 /*subtract_from_far=*/false);
        }
      } else {
        WriteBeU32(base + st + 120u, 1u);
      }
      ctx.r3.u64 = st;
      ctx.lr = 0x8279A444u;
      __imp__sub_827A4138(ctx, base);
      WriteBeU32(base + kFogCacheAddr, ReadBeU32(base + st + 120u));
      ctx.r3.u64 = 4u;
      return true;
    } else if (sub_type == 1u) {
      WriteBeU32(base + st + 116u, 6u);
    } else if (sub_type == 2u) {
      WriteBeU32(base + st + 116u, 7u);
    }
  } else if (flags & 0x4u) {
    WriteBeU32(base + st + 116u, 4u);
  }
  UpdateFogFromBoneOrCam(ctx, base, r28, r29, r27, r26, draw_ctx + 16u,
                         /*subtract_from_far=*/true);
  ctx.r3.u64 = st;
  ctx.lr = 0x8279A444u;
  __imp__sub_827A4138(ctx, base);
  WriteBeU32(base + kFogCacheAddr, ReadBeU32(base + st + 120u));
  ctx.r3.u64 = 4u;
  return true;
}

bool Usf4NativeMath_8279A460(PPCContext& ctx, uint8_t* base) {
  if (__builtin_expect(!NativeMathOn(), 0)) return false;
  const uint32_t mat = ctx.r3.u32;
  const uint32_t draw_ctx = ctx.r4.u32;
  const uint32_t st = draw_ctx + 1984u;
  CopyRaw4(base + mat + 128u, base + draw_ctx + 2092u);
  CopyRaw4(base + mat + 132u, base + draw_ctx + 2096u);
  CopyRaw4(base + mat + 136u, base + draw_ctx + 2100u);
  CopyRaw4(base + mat + 140u, base + draw_ctx + 2104u);
  if (ctx.r6.u32 == 0u || ctx.r8.u32 == 0u) {
    ctx.r6.u64 = 0u;
    ctx.r7.u64 = 0xFFFFFFFFFFFFFFFFull;
    ctx.r8.u64 = 0u;
  }
  ctx.r3.u64 = mat;
  ctx.r4.u64 = draw_ctx;
  Usf4NativeMath_82799E98(ctx, base);
  const uint32_t ret = ctx.r3.u32;
  uint32_t r22 = ret;
  const uint16_t flags = ReadBeU16(base + mat + 112u);
  const uint32_t m144 = ret & 0x4u;
  WriteBeU32(base + mat + 144u, m144);

  const uint32_t cb = ReadBeU32(base + st + 544u);
  uint32_t p = ReadBeU32(base + cb + 12u);

  if (flags & 0x4u) {
    CopyRaw4(base + mat + 152u, base + st + 52u);
    CopyRaw4(base + mat + 156u, base + st + 56u);
    CopyRaw4(base + mat + 160u, base + st + 60u);
    const uint32_t b114 = base[mat + 114u];
    WriteBeU32(base + p + 0u, 0x000E0002u);
    WriteBeU32(base + p + 4u, 1u);
    WriteBeU32(base + p + 8u, 0x000F0003u);
    WriteBeU32(base + p + 12u, 6u);
    WriteBeU32(base + p + 16u, b114);
    p += 20u;
    WriteBeU32(base + st + 52u, 1u);
    WriteBeU32(base + st + 56u, 6u);
    WriteBeU32(base + st + 60u, b114);
  } else {
    const uint32_t s52 = ReadBeU32(base + st + 52u);
    const uint32_t s56 = ReadBeU32(base + st + 56u);
    const uint32_t s60 = ReadBeU32(base + st + 60u);
    WriteBeU32(base + p + 0u, 0x000E0002u);
    WriteBeU32(base + p + 4u, s52);
    WriteBeU32(base + p + 8u, 0x000F0003u);
    WriteBeU32(base + p + 12u, s56);
    WriteBeU32(base + p + 16u, s60);
    p += 20u;
  }

  if (m144 == 0u) {
    if (flags & 0x8u) {
      const uint8_t sub_type = base[mat + 115u];
      uint32_t val = 0u;
      bool emit = true;
      if (sub_type == 0u) val = 0x07060706u;
      else if (sub_type == 1u) val = 0x01060106u;
      else if (sub_type == 2u) val = 0x01860186u;
      else emit = false;
      if (emit) {
        WriteBeU32(base + p + 0u, 0x00170003u);
        WriteBeU32(base + p + 4u, 0u);
        WriteBeU32(base + p + 8u, val);
        WriteBeU32(base + p + 12u, 0x00170003u);
        WriteBeU32(base + p + 16u, 1u);
        WriteBeU32(base + p + 20u, val);
        p += 24u;
        WriteBeU32(base + st + 44u, val);
        WriteBeU32(base + st + 48u, val);
      }
    } else {
      const uint32_t s44 = ReadBeU32(base + st + 44u);
      const uint32_t s48 = ReadBeU32(base + st + 48u);
      WriteBeU32(base + p + 0u, 0x00170003u);
      WriteBeU32(base + p + 4u, 0u);
      WriteBeU32(base + p + 8u, s44);
      WriteBeU32(base + p + 12u, 0x00170003u);
      WriteBeU32(base + p + 16u, 1u);
      WriteBeU32(base + p + 20u, s48);
      p += 24u;
    }
  }

  if (ReadBeU32(base + draw_ctx + 2544u) & 0x40u) {
    WriteBeU32(base + p + 0u, 0x00100002u);
    WriteBeU32(base + p + 4u, ReadBeU32(base + st + 12u));
    WriteBeU32(base + p + 8u, 0x00110004u);
    CopyRaw4(base + p + 12u, base + st + 16u);
    CopyRaw4(base + p + 16u, base + st + 20u);
    CopyRaw4(base + p + 20u, base + st + 24u);
    WriteBeU32(base + p + 24u, 0x00120002u);
    WriteBeU32(base + p + 28u, ReadBeU32(base + st + 28u));
    WriteBeU32(base + p + 32u, 0x00130004u);
    CopyRaw4(base + p + 36u, base + st + 32u);
    CopyRaw4(base + p + 40u, base + st + 36u);
    CopyRaw4(base + p + 44u, base + st + 40u);
    p += 48u;
  }

  if (flags & 0x1u) {
    CopyRaw4(base + mat + 148u, base + st + 72u);
    if (flags & 0x2u) r22 |= 1u;
    if ((r22 & 1u) == 0u) {
      WriteBeU32(base + p + 0u, 0x00150002u);
      WriteBeU32(base + p + 4u, 0u);
      p += 8u;
      WriteBeU32(base + st + 72u, 0u);
    }
  } else {
    WriteBeU32(base + p + 0u, 0x00150002u);
    WriteBeU32(base + p + 4u, ReadBeU32(base + st + 72u));
    p += 8u;
  }

  if (flags & 0x100u) {
    CopyRaw4(base + mat + 180u, base + st + 68u);
    WriteBeU32(base + p + 0u, 0x000A0003u);
    WriteBeU32(base + p + 4u, 1u);
    WriteBeU32(base + p + 8u, 8u);
    p += 12u;
    WriteBeU32(base + st + 68u, 8u);
  }

  if (flags & 0x20u) {
    CopyRaw4(base + mat + 164u, base + st + 0u);
    CopyRaw4(base + mat + 168u, base + st + 4u);
    WriteBeU32(base + p + 0u, 0x000B0002u);
    WriteBeU32(base + p + 4u, 1u);
    WriteBeU32(base + p + 8u, 0x000C0002u);
    WriteBeU32(base + p + 12u, 0u);
    p += 16u;
    WriteBeU32(base + st + 0u, 1u);
    WriteBeU32(base + st + 4u, 0u);
    CopyRaw4(base + mat + 180u, base + st + 68u);
    WriteBeU32(base + p + 0u, 0x000A0003u);
    WriteBeU32(base + p + 4u, 1u);
    WriteBeU32(base + p + 8u, 7u);
    p += 12u;
    WriteBeU32(base + st + 68u, 7u);
  } else {
    WriteBeU32(base + p + 0u, 0x000B0002u);
    WriteBeU32(base + p + 4u, ReadBeU32(base + st + 0u));
    WriteBeU32(base + p + 8u, 0x000C0002u);
    WriteBeU32(base + p + 12u, ReadBeU32(base + st + 4u));
    WriteBeU32(base + p + 16u, 0x000A0003u);
    WriteBeU32(base + p + 20u, 1u);
    WriteBeU32(base + p + 24u, ReadBeU32(base + st + 68u));
    p += 28u;
  }
  WriteBeU32(base + cb + 12u, p);

  CopyRaw4(base + draw_ctx + 2676u, base + mat + 124u);
  const uint32_t r24 = draw_ctx + 16u;
  const uint32_t r26 = ReadBeU32(base + draw_ctx + 1644u);
  if ((flags & 0x40u) != 0u && r26 != 0u) {
    ctx.r3.u64 = r24;
    ctx.r4.u64 = 1u;
    ctx.lr = 0x8279A9D4u;
    __imp__sub_827A2268(ctx, base);
  }
  const uint32_t r11_1632 = ReadBeU32(base + r24 + 1632u);
  WriteBeU32(base + mat + 172u, r11_1632);
  if (r26 != 0u && r11_1632 != 0u && (flags & 0xCu) != 0u && (flags & 0x40u) != 0u) {
    WriteBeU32(base + r24 + 1632u, 0u);
    if ((flags & 0x20u) == 0u) {
      CopyRaw4(base + mat + 180u, base + st + 68u);
    }
    const uint32_t cb2 = ReadBeU32(base + st + 544u);
    const uint32_t p2 = ReadBeU32(base + cb2 + 12u);
    WriteBeU32(base + p2 + 0u, 0x000A0003u);
    WriteBeU32(base + p2 + 4u, 1u);
    WriteBeU32(base + p2 + 8u, 7u);
    WriteBeU32(base + cb2 + 12u, p2 + 12u);
    WriteBeU32(base + st + 68u, 7u);
  }
  if (ReadBeU32(base + r24 + 1632u) != 0u) {
    ctx.r3.u64 = r24;
    ctx.r4.u64 = 1u;
    ctx.lr = 0x8279AA60u;
    __imp__sub_827A21C0(ctx, base);
  }
  const uint8_t mask = base[mat + 116u];
  if (mask != 0u) {
    for (uint32_t i = 0; i < 4u; ++i) {
      if ((mask & (1u << i)) != 0u) {
        const uint32_t idx = base[mat + 117u + i];
        ctx.r3.u64 = st;
        ctx.r4.u64 = i;
        ctx.r5.u64 = ReadBeU32(base + 0x821333C4u + (idx << 2));
        ctx.r6.u64 = 2u;
        ctx.r7.u64 = ReadBeU32(base + 0x821333D8u + (idx << 2));
        ctx.r8.u64 = 1u << idx;
        ctx.lr = 0x8279AAB4u;
        __imp__sub_827A5438(ctx, base);
      }
    }
  }
  ctx.r3.u64 = r22;
  return true;
}

bool Usf4NativeMath_82785D68(PPCContext& ctx, uint8_t* base) {
  if (__builtin_expect(!NativeMathOn(), 0)) return false;
  const uint32_t self = ctx.r3.u32;
  const int32_t count = static_cast<int32_t>(ReadBeU32(base + self + 72u));
  if (count <= 0) return true;
  const uint32_t mode = ReadBeU32(base + self + 56u);
  uint32_t ptr = ReadBeU32(base + self + 40u);
  const uint32_t target_hdr = ReadBeU32(base + self + 48u);

  if (mode == 8u) {
    const float t = ReadBeF32(base + ptr + 96u);
    for (int32_t i = 0; i < count; ++i, ptr += 112u) {
      const int16_t bone = static_cast<int16_t>(ReadBeU16(base + ptr + 100u));
      const uint8_t slot = base[ptr + 102u];
      const uint8_t flag = base[ptr + 103u];
      const uint32_t arr = ReadBeU32(base + target_hdr + 0u);
      const uint32_t stride = ReadBeU32(base + target_hdr + 8u);
      const uint32_t row = arr + (static_cast<uint32_t>(bone * static_cast<int32_t>(stride)) << 4);
      const uint32_t dst = row + ((static_cast<uint32_t>(slot) + 1u) << 4);
      for (uint32_t k = 0; k < 4u; ++k) {
        const float y0 = ReadBeF32(base + ptr + 0u + k * 4u);
        const float t0 = ReadBeF32(base + ptr + 32u + k * 4u);
        const float y1 = ReadBeF32(base + ptr + 48u + k * 4u);
        const float t1 = ReadBeF32(base + ptr + 80u + k * 4u);
        const float inv_dt = 1.0f / (t1 - t0);
        const float val = ((y1 - y0) * (t - t0)) * inv_dt + y0;
        WriteBeF32(base + dst + k * 4u, val);
      }
      const uint32_t bit = ((flag & 0x10u) ? 0x10000u : 1u) << slot;
      WriteBeU32(base + row + 0u, ReadBeU32(base + row + 0u) | bit);
      WriteBeU32(base + row + 4u, 1u);
    }
    return true;
  }
  if (mode == 4u) {
    for (int32_t i = 0; i < count; ++i, ptr += 112u) {
      const int16_t bone = static_cast<int16_t>(ReadBeU16(base + ptr + 100u));
      const uint8_t slot = base[ptr + 102u];
      const uint8_t flag = base[ptr + 103u];
      const uint32_t arr = ReadBeU32(base + target_hdr + 0u);
      const uint32_t stride = ReadBeU32(base + target_hdr + 8u);
      const uint32_t row = arr + (static_cast<uint32_t>(bone * static_cast<int32_t>(stride)) << 4);
      const uint32_t dst = row + ((static_cast<uint32_t>(slot) + 1u) << 4);
      std::memcpy(base + dst, base + ptr, 16u);
      const uint32_t bit = ((flag & 0x10u) ? 0x10000u : 1u) << slot;
      WriteBeU32(base + row + 0u, ReadBeU32(base + row + 0u) | bit);
      WriteBeU32(base + row + 4u, 1u);
    }
    return true;
  }
  if (mode == 0u) {
    constexpr float kHuge = 4294967296.0f;
    const float t = ReadBeF32(base + ptr + 96u);
    for (int32_t i = 0; i < count; ++i, ptr += 112u) {
      const int16_t bone = static_cast<int16_t>(ReadBeU16(base + ptr + 100u));
      const uint8_t slot = base[ptr + 102u];
      const uint8_t flag = base[ptr + 103u];
      const uint32_t arr = ReadBeU32(base + target_hdr + 0u);
      const uint32_t stride = ReadBeU32(base + target_hdr + 8u);
      const uint32_t row = arr + (static_cast<uint32_t>(bone * static_cast<int32_t>(stride)) << 4);
      const uint32_t dst = row + ((static_cast<uint32_t>(slot) + 1u) << 4);
      for (uint32_t k = 0; k < 4u; ++k) {
        const float y0 = ReadBeF32(base + ptr + 0u + k * 4u);
        const float m0 = ReadBeF32(base + ptr + 16u + k * 4u);
        const float t0 = ReadBeF32(base + ptr + 32u + k * 4u);
        const float y1 = ReadBeF32(base + ptr + 48u + k * 4u);
        const float m1 = ReadBeF32(base + ptr + 64u + k * 4u);
        const float t1 = ReadBeF32(base + ptr + 80u + k * 4u);
        const float u = t - t0;
        const float dt = t1 - t0;
        const float dt_safe = (dt == 0.0f) ? kHuge : dt;
        const float inv_dt = 1.0f / dt_safe;
        const float s = u * inv_dt;
        const float sm1 = s - 1.0f;
        const float s2 = s * s;
        const float su = s * u;
        const float sm1u = sm1 * u;
        const float h11 = su * sm1;
        const float h10 = h11 - sm1u;
        const float h01 = s2 * (2.0f * sm1 - 1.0f);
        const float val = ((y0 + h01 * (y0 - y1)) + h10 * m0) + h11 * m1;
        WriteBeF32(base + dst + k * 4u, val);
      }
      const uint32_t bit = ((flag & 0x10u) ? 0x10000u : 1u) << slot;
      WriteBeU32(base + row + 0u, ReadBeU32(base + row + 0u) | bit);
      WriteBeU32(base + row + 4u, 1u);
    }
    return true;
  }
  return true;
}

bool Usf4NativeMath_82513390(PPCContext& ctx, uint8_t*) {
  if (__builtin_expect(!NativeMathOn(), 0)) return false;
  ctx.f1.f64 = std::atan2(ctx.f1.f64, ctx.f2.f64);
  return true;
}

bool Usf4NativeMath_8218FF98(PPCContext& ctx, uint8_t* base) {
  if (__builtin_expect(!NativeMathOn(), 0)) return false;
  const uint32_t obj = ctx.r3.u32;
  const uint32_t out = ctx.r4.u32;
  const uint32_t idx_off = (ctx.r5.u32 << 6) & 0xFFFFFFC0u;
  const uint32_t mat_a = ReadBeU32(base + obj + 36u) + idx_off;
  const uint32_t mat_b = ReadBeU32(base + obj + 28u);
  Mat4MulNative(base + out, base + mat_a, base + mat_b);
  return true;
}

bool Usf4NativeMath_8276C358(PPCContext& ctx, uint8_t* base) {
  if (__builtin_expect(!NativeMathOn(), 0)) return false;
  const uint32_t tbl = ctx.r3.u32;
  const uint32_t key = ctx.r4.u32;
  const uint8_t shift = base[tbl + 7u];
  const uint32_t cap = (shift & 0x20u) ? 0u : (1u << (shift & 0x3Fu));
  const uint32_t mask = cap - 1u;
  const uint32_t h = ReadBeU32(base + key + 8u);
  uint32_t node = ReadBeU32(base + tbl + 16u) + (mask & h) * 20u;
  for (;;) {
    if (ReadBeU32(base + node + 12u) == 4u && ReadBeU32(base + node + 8u) == key) {
      ctx.r3.u64 = node;
      return true;
    }
    node = ReadBeU32(base + node + 16u);
    if (node == 0u) {
      ctx.r3.u64 = 0x820D9F74u;
      return true;
    }
  }
}

bool Usf4NativeMath_827A5438(PPCContext& ctx, uint8_t* base) {
  if (__builtin_expect(!NativeMathOn(), 0)) return false;
  const uint32_t obj = ctx.r3.u32;
  const uint32_t a4 = ctx.r4.u32;
  const uint32_t a5 = ctx.r5.u32;
  const uint32_t a6 = ctx.r6.u32;
  const uint32_t a7 = ctx.r7.u32;
  const uint32_t a8 = ctx.r8.u32;
  const uint32_t packed = (static_cast<int32_t>(a5) == 3)
                              ? 0x02020201u
                              : (((a5 & 0xFFu) << 24) | ((a6 & 0xFFu) << 16) | ((a7 & 0xFFu) << 8));
  const uint32_t hdr = ReadBeU32(base + obj + 544u);
  uint32_t p = ReadBeU32(base + hdr + 12u);
  WriteBeU32(base + p + 0u, 0x001A0003u);
  WriteBeU32(base + p + 4u, a4);
  WriteBeU32(base + p + 8u, packed);
  p += 12u;
  WriteBeU32(base + p + 0u, 0x001B0003u);
  WriteBeU32(base + p + 4u, a4);
  WriteBeU32(base + p + 8u, a8);
  p += 12u;
  WriteBeU32(base + hdr + 12u, p);
  return true;
}

bool Usf4NativeMath_821CB480(PPCContext& ctx, uint8_t* base) {
  if (__builtin_expect(!NativeMathOn(), 0)) return false;
  const uint32_t old_r1 = ctx.r1.u32;
  const uint32_t frame = old_r1 - 208u;
  ctx.r1.u32 = frame;
  const uint32_t obj = ctx.r3.u32;
  const uint32_t mat_src = ctx.r4.u32 + 16u;
  const uint32_t mat_tmp = frame + 112u;
  const uint32_t vec_tmp = frame + 80u;
  const uint32_t vec_neg = frame + 96u;
  std::memcpy(base + mat_tmp, base + mat_src, 64u);
  std::memset(base + frame + 160u, 0, 12u);
  Mat4InverseNative(base + mat_tmp, base + mat_tmp);
  const int32_t idx = static_cast<int32_t>(ReadBeU32(base + obj + 12u));
  if (idx >= 0 && idx < 4) {
    const uint32_t v_src = mat_src + ((static_cast<uint32_t>(idx) + 32u) << 4);
    std::memcpy(base + vec_tmp, base + v_src, 16u);
  } else {
    std::memcpy(base + vec_tmp, base + 0x82133F00u, 16u);
  }
  ctx.r3.u64 = vec_tmp;
  ctx.r4.u64 = mat_tmp;
  __imp__sub_821930A0(ctx, base);
  const float x = -ReadBeF32(base + vec_tmp + 0u);
  const float y = -ReadBeF32(base + vec_tmp + 4u);
  const float z = -ReadBeF32(base + vec_tmp + 8u);
  const float w = -ReadBeF32(base + vec_tmp + 12u);
  WriteBeF32(base + vec_neg + 0u, x);
  WriteBeF32(base + vec_neg + 4u, y);
  WriteBeF32(base + vec_neg + 8u, z);
  WriteBeF32(base + vec_neg + 12u, w);
  std::memcpy(base + vec_tmp, base + vec_neg, 16u);
  ctx.r3.u64 = ReadBeU32(base + mat_src + 1680u);
  ctx.r4.u64 = 64u;
  ctx.r5.u64 = vec_tmp;
  ctx.r6.u64 = 1u;
  if (!Usf4NativeMath_82756388(ctx, base)) {
    __imp__sub_82756388(ctx, base);
  }
  ctx.r1.u32 = old_r1;
  return true;
}

bool Usf4NativeMath_821EE468(PPCContext& ctx, uint8_t* base) {
  if (__builtin_expect(!NativeMathOn(), 0)) return false;
  const uint32_t old_r1 = ctx.r1.u32;
  const uint32_t frame = old_r1 - 144u;
  ctx.r1.u32 = frame;
  const uint32_t dev = ctx.r3.u32;
  const uint32_t slot = ctx.r4.u32;
  const uint32_t tex = ctx.r5.u32;
  const uint32_t a6 = ctx.r6.u32;
  const uint32_t a7 = ctx.r7.u32;
  const uint64_t a8 = ctx.r8.u64;
  if (tex != 0u) {
    const uint32_t rev = 17u - slot;
    const uint32_t t_off = ReadBeU32(base + tex + 24u) + a6;
    const uint32_t t_sz = ReadBeU32(base + tex + 28u) - a6;
    const uint32_t flag_bit = (((t_off >> 20) & 0xFFFu) + 512u) & 0x1000u;
    const uint32_t desc_val = flag_bit + (t_off & 0x1FFFFFFFu);
    WriteBeU32(base + dev + ((rev + 222u) << 3), desc_val);
    WriteBeU32(base + dev + (rev << 3) + 1780u, t_sz);
    uint64_t mask24;
    std::memcpy(&mask24, base + dev + 24u, 8);
    mask24 = __builtin_bswap64(__builtin_bswap64(mask24) | a8);
    std::memcpy(base + dev + 24u, &mask24, 8);
  }
  const uint32_t slot_off = ((slot + 3209u) << 2);
  const uint32_t prev = ReadBeU32(base + dev + slot_off);
  if (prev != 0u) {
    const uint32_t v11036 = ReadBeU32(base + dev + 11036u);
    if (v11036 != 0u) {
      WriteBeU32(base + prev + 8u, v11036);
    } else if ((ReadBeU32(base + dev + 11040u) & ReadBeU32(base + prev)) != 0u) {
      uint32_t cur = ReadBeU32(base + dev + 13928u);
      const uint32_t end = ReadBeU32(base + dev + 13932u);
      if (cur >= end) {
        ctx.r3.u64 = dev;
        __imp__sub_821FC690(ctx, base);
        cur = ctx.r3.u32;
      }
      const uint32_t prev_hi = ReadBeU32(base + frame + 80u) & 0x80000000u;
      WriteBeU32(base + cur + 0u, prev_hi | ((prev >> 2) & 0x3FFFFFFFu));
      WriteBeU32(base + cur + 4u, 0xFFFFFFFFu);
      WriteBeU32(base + dev + 13928u, cur + 8u);
    }
  }
  WriteBeU32(base + dev + slot_off, tex);
  const uint32_t s_byte = dev + slot;
  base[s_byte + 12904u] = static_cast<uint8_t>((a7 >> 2) & 0xFFu);
  const uint32_t s_val = (a7 >> 2) & 0x3FFFFFFFu;
  if (s_val != 0u && s_val != static_cast<uint32_t>(base[s_byte + 12264u])) {
    uint64_t mask16;
    std::memcpy(&mask16, base + dev + 16u, 8);
    mask16 = __builtin_bswap64(__builtin_bswap64(mask16) | 0x80000ull);
    std::memcpy(base + dev + 16u, &mask16, 8);
  }
  ctx.r1.u32 = old_r1;
  return true;
}

bool Usf4NativeMath_82775238(PPCContext& ctx, uint8_t* base) {
  if (__builtin_expect(!NativeMathOn(), 0)) return false;
  const uint32_t old_r1 = ctx.r1.u32;
  const uint32_t frame = old_r1 - 336u;
  ctx.r1.u32 = frame;
  const uint32_t obj = ctx.r3.u32;
  const uint32_t ctx_obj = ctx.r4.u32;
  const uint32_t params = ctx.r5.u32;
  const uint32_t p0 = ReadBeU32(base + params);
  const uint32_t bit = (ReadBeU32(base + ctx_obj + 2544u) >> 3) & 1u;
  const uint32_t arg7 = ReadBeU32(base + ReadBeU32(base + obj) + 4u);
  if (bit != 0u) {
    std::memcpy(base + frame + 96u, base + ctx_obj + 2564u, 40u);
    std::memcpy(base + frame + 144u, base + ctx_obj + 2608u, 64u);
    if (ReadBeU32(base + p0 + 36u) == 0u) {
      std::memcpy(base + frame + 208u, base + ctx_obj + 16u, 64u);
      ctx.r3.u64 = frame + 80u;
      ctx.r4.u64 = frame + 208u;
      ctx.r5.u64 = frame + 144u;
      ctx.r6.u64 = frame + 96u;
      ctx.r7.u64 = arg7;
      __imp__sub_827A5670(ctx, base);
      if (ctx.r3.s32 == 0) {
        ctx.r1.u32 = old_r1;
        return true;
      }
    }
  }
  for (int32_t i = 0; i < static_cast<int32_t>(ReadBeU32(base + obj + 8u)); ++i) {
    ctx.r3.u64 = obj;
    ctx.r4.u64 = ctx_obj;
    ctx.r5.u64 = params;
    ctx.r6.u64 = static_cast<uint32_t>(i);
    __imp__sub_82774460(ctx, base);
  }
  ctx.r1.u32 = old_r1;
  return true;
}

bool Usf4NativeMath_82775308(PPCContext& ctx, uint8_t* base) {
  if (__builtin_expect(!NativeMathOn(), 0)) return false;
  const uint32_t old_r1 = ctx.r1.u32;
  const uint32_t frame = old_r1 - 208u;
  ctx.r1.u32 = frame;
  const uint32_t obj = ctx.r3.u32;
  const uint32_t ctx_obj = ctx.r4.u32;
  const uint32_t params = ctx.r5.u32;
  const uint32_t p0 = ReadBeU32(base + params + 0u);
  const uint32_t p1 = ReadBeU32(base + params + 4u);
  if (ReadBeU32(base + p0 + 36u) == 0u) {
    const uint32_t dst = ctx_obj + 16u;
    const uint32_t m_b = ReadBeU32(base + p0 + 0u) + p0;
    const uint32_t off = ReadBeU32(base + p0 + 8u);
    const uint32_t m_base = (off != 0u) ? (off + p0) : 0u;
    const int16_t bone = static_cast<int16_t>(
        ReadBeU16(base + ReadBeU32(base + ReadBeU32(base + obj)) + 4u));
    const uint32_t m_a = (static_cast<uint32_t>(bone) << 6) + m_base;
    Mat4MulNative(base + dst, base + m_a, base + m_b);
    WriteBeU32(base + dst + 1688u, ReadBeU32(base + dst + 1688u) | 3u);
    if ((ReadBeU32(base + ctx_obj + 2544u) & 0x20u) != 0u) {
      const uint32_t m_b2 = ReadBeU32(base + p1 + 0u) + p1;
      Mat4MulNative(base + dst + 320u, base + m_a, base + m_b2);
    }
    __imp__sub_827A5CC0(ctx, base);
    const uint32_t st = ctx.r3.u32;
    WriteBeU32(base + st + 2728u, ReadBeU32(base + st + 2728u) + 1u);
  }
  for (int32_t i = 0; i < static_cast<int32_t>(ReadBeU32(base + obj + 8u)); ++i) {
    const uint32_t arr = ReadBeU32(base + obj + 4u);
    ctx.r3.u64 = ReadBeU32(base + arr + static_cast<uint32_t>(i) * 4u);
    ctx.r4.u64 = ctx_obj;
    ctx.r5.u64 = params;
    if (!Usf4NativeMath_82775238(ctx, base)) {
      __imp__sub_82775238(ctx, base);
    }
  }
  ctx.r1.u32 = old_r1;
  return true;
}

// =============================================================================
// Batch 5: ~2.9% of Main XThread (~0.49 ms/frame)
// =============================================================================

static inline float Vec3NormalizeRaw(float dst[4], const float src[4]) {
  const float x = src[0], y = src[1], z = src[2], w = src[3];
  const float len = std::sqrt(y * y + z * z + x * x);
  if (len != 0.0f) {
    const float inv = 1.0f / len;
    dst[0] = x * inv;
    dst[1] = y * inv;
    dst[2] = z * inv;
    dst[3] = w * inv;
  } else {
    dst[0] = x;
    dst[1] = y;
    dst[2] = z;
    dst[3] = w;
  }
  return len;
}

bool Usf4NativeMath_8278FE10(PPCContext& ctx, uint8_t* base) {
  if (__builtin_expect(!NativeMathOn(), 0)) return false;
  constexpr uint32_t kFlagEa = 0x82C503D4u;
  constexpr uint32_t kAtExitArg = 0x82A6AF30u;
  constexpr uint32_t kSingletonEa = 0x82B7D530u;
  const uint32_t f = ReadBeU32(base + kFlagEa);
  if (__builtin_expect((f & 1u) == 0u, 0)) {
    const uint32_t old_r1 = ctx.r1.u32;
    ctx.r1.u32 = old_r1 - 96u;
    WriteBeU32(base + kFlagEa, f | 1u);
    __imp__sub_8278FC20(ctx, base);
    ctx.r3.u64 = kAtExitArg;
    __imp__sub_82510378(ctx, base);
    ctx.r1.u32 = old_r1;
  }
  ctx.r3.u64 = kSingletonEa;
  return true;
}

bool Usf4NativeMath_827A21C0(PPCContext& ctx, uint8_t* base) {
  if (__builtin_expect(!NativeMathOn(), 0)) return false;
  const uint32_t old_r1 = ctx.r1.u32;
  const uint32_t frame = old_r1 - 128u;
  ctx.r1.u32 = frame;
  const uint32_t obj = ctx.r3.u32;
  WriteBeU32(base + frame + 156u, ctx.r4.u32);
  const uint32_t lock_obj = ReadBeU32(base + 0x82A88B70u);
  ctx.r3.u64 = ReadBeU32(base + obj + 1680u);
  ctx.r4.s64 = 4;
  ctx.r5.u64 = frame + 156u;
  __imp__sub_827561F8(ctx, base);
  if (ReadBeU32(base + frame + 156u) != 0u) {
    const float a = ReadBeF32(base + obj + 1664u);
    const float b = ReadBeF32(base + obj + 1668u);
    const float d = b - a;
    const float inv = 1.0f / d;
    WriteBeF32(base + frame + 80u, a);
    WriteBeF32(base + frame + 84u, d);
    WriteBeF32(base + frame + 88u, inv * b);
    WriteBeF32(base + frame + 92u, inv * -1.0f);
    ctx.r3.u64 = ReadBeU32(base + obj + 1680u);
    ctx.r4.s64 = 50;
    ctx.r5.u64 = frame + 80u;
    ctx.r6.s64 = 1;
    if (!Usf4NativeMath_82756388(ctx, base)) {
      __imp__sub_82756388(ctx, base);
    }
  }
  ctx.r3.u64 = lock_obj;
  __imp__sub_825100D0(ctx, base);
  ctx.r1.u32 = old_r1;
  return true;
}

bool Usf4NativeMath_827A5670(PPCContext& ctx, uint8_t* base) {
  if (__builtin_expect(!NativeMathOn(), 0)) return false;
  const uint32_t out_ea = ctx.r3.u32;
  const uint32_t m1_ea = ctx.r4.u32;
  const uint32_t m2_ea = ctx.r5.u32;
  const uint32_t bounds_ea = ctx.r6.u32;
  const uint32_t frustum_ea = ctx.r7.u32;

  Vec3TransformNative(base + out_ea, base + frustum_ea, base + m1_ea);
  Vec3TransformNative(base + out_ea, base + out_ea, base + m2_ea);
  const float x = ReadBeF32(base + out_ea + 0u);
  const float y = ReadBeF32(base + out_ea + 4u);
  const float z = ReadBeF32(base + out_ea + 8u);
  const float b8 = ReadBeF32(base + bounds_ea + 8u);
  const float f12 = ReadBeF32(base + frustum_ea + 12u);
  const float f9 = (z - b8) + f12;
  if (f9 < 0.0f) {
    ctx.r3.s64 = 0;
    return true;
  }
  const float f10 = (z - ReadBeF32(base + bounds_ea + 12u)) - f12;
  if (f10 > 0.0f) {
    ctx.r3.s64 = 0;
    return true;
  }

  const float b16 = ReadBeF32(base + bounds_ea + 16u);
  const float b20 = ReadBeF32(base + bounds_ea + 20u);
  const float b24 = ReadBeF32(base + bounds_ea + 24u);
  const float b28 = ReadBeF32(base + bounds_ea + 28u);
  const float f6 = ReadBeF32(base + frustum_ea + 28u);

  const float t0 = b20 * z - b16 * x;
  const float t1 = b16 * x + b20 * z;
  const float t2 = b28 * z - b24 * y;
  const float t3 = b24 * y + b28 * z;
  const float d0 = t0 * t0 - f6;
  const float d1 = t1 * t1 - f6;
  const float d2 = t2 * t2 - f6;
  const float d3 = t3 * t3 - f6;

  auto fbits = [](float fv) -> uint32_t {
    uint32_t u;
    std::memcpy(&u, &fv, 4);
    return u;
  };
  const uint32_t ut0 = fbits(t0), ut1 = fbits(t1), ut2 = fbits(t2), ut3 = fbits(t3);
  const uint32_t ud0 = fbits(d0), ud1 = fbits(d1), ud2 = fbits(d2), ud3 = fbits(d3);
  const uint32_t out_mask = (ut0 & ~ud0) | (ut1 & ~ud1) | (ut2 & ~ud2) | (ut3 & ~ud3);
  if (static_cast<int32_t>(out_mask) < 0) {
    ctx.r3.s64 = 0;
    return true;
  }
  const uint32_t span_mask = ud0 | ud1 | ud2 | ud3;
  if (static_cast<int32_t>(span_mask) < 0) {
    ctx.r3.s64 = -1;
    return true;
  }
  const float f0 = ReadBeF32(base + frustum_ea + 44u);
  if (f9 < f0 || -f10 < f0) {
    ctx.r3.s64 = -1;
    return true;
  }
  ctx.r3.s64 = 1;
  return true;
}

bool Usf4NativeMath_8277F348(PPCContext& ctx, uint8_t* base) {
  if (__builtin_expect(!NativeMathOn(), 0)) return false;
  const uint32_t obj = ctx.r3.u32;
  const uint32_t pos = ctx.r4.u32;
  const uint32_t size = ctx.r5.u32;

  const float w0 = ReadBeF32(base + size + 8u);
  const float w1 = ReadBeF32(base + size + 12u);
  const float ang = ReadBeF32(base + size + 16u);
  const float rx0 = ReadBeF32(base + obj + 16u) * w0;
  const float rx1 = ReadBeF32(base + obj + 24u) * w0;
  const float ry0 = ReadBeF32(base + obj + 20u) * w1;
  const float ry1 = ReadBeF32(base + obj + 28u) * w1;
  const float px = ReadBeF32(base + pos + 0u);
  const float py = ReadBeF32(base + pos + 4u);

  if (ang != 0.0f) {
    constexpr float kDegToRad = 0.017453292f;  // 0x3C8EFA35
    const float rad = ang * kDegToRad;
    const float s = std::sinf(rad);
    const float c = std::cosf(rad);
    const float c0 = px + rx0 * c;
    const float c1 = px + rx1 * c;
    const float c2 = py + ry0 * c;
    const float c3 = py + ry1 * c;
    const float s0 = rx0 * s;
    const float s1 = rx1 * s;
    const float s2 = ry0 * s;
    const float s3 = ry1 * s;
    WriteBeF32(base + obj + 32u, c0 - s2);
    WriteBeF32(base + obj + 88u, c0 - s3);
    WriteBeF32(base + obj + 116u, c1 - s3);
    WriteBeF32(base + obj + 60u, c1 - s2);
    WriteBeF32(base + obj + 36u, s0 + c2);
    WriteBeF32(base + obj + 64u, s1 + c2);
    WriteBeF32(base + obj + 92u, s0 + c3);
    WriteBeF32(base + obj + 120u, s1 + c3);
  } else {
    const float x0 = px + rx0;
    const float x1 = px + rx1;
    const float y0 = py + ry0;
    const float y1 = py + ry1;
    WriteBeF32(base + obj + 32u, x0);
    WriteBeF32(base + obj + 88u, x0);
    WriteBeF32(base + obj + 60u, x1);
    WriteBeF32(base + obj + 116u, x1);
    WriteBeF32(base + obj + 36u, y0);
    WriteBeF32(base + obj + 64u, y0);
    WriteBeF32(base + obj + 92u, y1);
    WriteBeF32(base + obj + 120u, y1);
  }

  WriteBeU32(base + obj + 40u, 0u);
  WriteBeU32(base + obj + 68u, 0u);
  WriteBeU32(base + obj + 96u, 0u);
  WriteBeU32(base + obj + 124u, 0u);
  WriteBeF32(base + obj + 144u, px);
  WriteBeF32(base + obj + 148u, py);
  const float pz = ReadBeF32(base + pos + 8u);
  const int32_t zi = static_cast<int32_t>(rex::ppc::fctiwz(static_cast<double>(pz * 65536.0f)));
  WriteBeU32(base + obj + 152u, static_cast<uint32_t>(zi));
  return true;
}

bool Usf4NativeMath_82782350(PPCContext& ctx, uint8_t* base) {
  if (__builtin_expect(!NativeMathOn(), 0)) return false;
  const uint32_t dst = ctx.r3.u32;
  const uint32_t src = ctx.r4.u32;
  const uint32_t mask = ctx.r5.u32;

  if (mask & 0x01u) {
    std::memcpy(base + dst + ReadBeU32(base + dst + 0u),
                base + src + ReadBeU32(base + src + 0u), 64u);
  }
  if (mask & 0x02u) {
    std::memcpy(base + dst + ReadBeU32(base + dst + 4u),
                base + src + ReadBeU32(base + src + 4u), 64u);
  }
  if (mask & 0x0Cu) {
    const uint32_t n0 = ReadBeU32(base + dst + 24u) << 6;
    const uint32_t n1 = ReadBeU32(base + src + 24u) << 6;
    const uint32_t n = (n0 < n1) ? n0 : n1;
    if (mask & 0x04u) {
      const uint32_t so = ReadBeU32(base + src + 8u);
      const uint32_t doff = ReadBeU32(base + dst + 8u);
      if (n != 0u) {
        std::memcpy(base + (doff ? (dst + doff) : 0u),
                    base + (so ? (src + so) : 0u), n);
      }
    }
    if (mask & 0x08u) {
      const uint32_t so = ReadBeU32(base + src + 12u);
      const uint32_t doff = ReadBeU32(base + dst + 12u);
      if (n != 0u) {
        std::memcpy(base + (doff ? (dst + doff) : 0u),
                    base + (so ? (src + so) : 0u), n);
      }
      CopyRaw4(base + dst + 36u, base + src + 36u);
    }
  }
  if (mask & 0x10u) {
    const uint32_t n0 = ((ReadBeU32(base + dst + 28u) << 2) + 15u) & ~15u;
    const uint32_t n1 = ((ReadBeU32(base + src + 28u) << 2) + 15u) & ~15u;
    const uint32_t n = (n0 < n1) ? n0 : n1;
    const uint32_t so = ReadBeU32(base + src + 16u);
    const uint32_t doff = ReadBeU32(base + dst + 16u);
    if (n != 0u) {
      std::memcpy(base + (doff ? (dst + doff) : 0u),
                  base + (so ? (src + so) : 0u), n);
    }
  }
  if (mask & 0x20u) {
    const uint32_t n0 = ReadBeU32(base + dst + 32u) * 144u;
    const uint32_t n1 = ReadBeU32(base + src + 32u) * 144u;
    const uint32_t n = (n0 < n1) ? n0 : n1;
    const uint32_t so = ReadBeU32(base + src + 20u);
    const uint32_t doff = ReadBeU32(base + dst + 20u);
    if (n != 0u) {
      std::memcpy(base + (doff ? (dst + doff) : 0u),
                  base + (so ? (src + so) : 0u), n);
    }
  }
  return true;
}

bool Usf4NativeMath_828BABA0(PPCContext& ctx, uint8_t* base) {
  if (__builtin_expect(!NativeMathOn(), 0)) return false;
  const uint32_t obj = ctx.r3.u32;
  const uint32_t sph = ctx.r4.u32;
  const uint32_t out = ctx.r5.u32;

  const float p0[4] = {
      ReadBeF32(base + obj + 0u), ReadBeF32(base + obj + 4u),
      ReadBeF32(base + obj + 8u), ReadBeF32(base + obj + 12u),
  };
  const float p1[4] = {
      ReadBeF32(base + obj + 16u), ReadBeF32(base + obj + 20u),
      ReadBeF32(base + obj + 24u), ReadBeF32(base + obj + 28u),
  };
  const float c[4] = {
      ReadBeF32(base + sph + 64u), ReadBeF32(base + sph + 68u),
      ReadBeF32(base + sph + 72u), ReadBeF32(base + sph + 76u),
  };
  const float seg[4] = {p1[0] - p0[0], p1[1] - p0[1], p1[2] - p0[2], p1[3] - p0[3]};
  const float diff[4] = {c[0] - p0[0], c[1] - p0[1], c[2] - p0[2], c[3] - p0[3]};
  const uint32_t sph_info = ReadBeU32(base + sph + 192u);
  const float radius = ReadBeF32(base + sph_info + 8u) + ReadBeF32(base + obj + 32u);

  float dir[4];
  const float seg_len = Vec3NormalizeRaw(dir, seg);
  const float t = diff[0] * dir[0] + diff[1] * dir[1] + diff[2] * dir[2];
  const float closest[4] = {
      diff[0] - t * dir[0],
      diff[1] - t * dir[1],
      diff[2] - t * dir[2],
      diff[3] - t * dir[3],
  };
  float nrm[4];
  float dist = Vec3NormalizeRaw(nrm, closest);
  if (dist < radius && t > 0.0f && t < seg_len) {
    WriteBeF32(base + out + 0u, nrm[0]);
    WriteBeF32(base + out + 4u, nrm[1]);
    WriteBeF32(base + out + 8u, nrm[2]);
    WriteBeF32(base + out + 12u, nrm[3]);
    WriteBeF32(base + out + 32u, radius - dist);
    WriteBeU32(base + out + 36u, 1u);
    WriteBeU32(base + out + 40u, obj);
    ctx.r3.s64 = 1;
    return true;
  }

  dist = Vec3NormalizeRaw(nrm, diff);
  if (dist < radius) {
    WriteBeF32(base + out + 0u, nrm[0]);
    WriteBeF32(base + out + 4u, nrm[1]);
    WriteBeF32(base + out + 8u, nrm[2]);
    WriteBeF32(base + out + 12u, nrm[3]);
    WriteBeF32(base + out + 32u, radius - dist);
    WriteBeU32(base + out + 36u, 1u);
    WriteBeU32(base + out + 40u, obj);
    ctx.r3.s64 = 1;
    return true;
  }

  const float diff1[4] = {c[0] - p1[0], c[1] - p1[1], c[2] - p1[2], c[3] - p1[3]};
  dist = Vec3NormalizeRaw(nrm, diff1);
  if (dist < radius) {
    WriteBeF32(base + out + 0u, nrm[0]);
    WriteBeF32(base + out + 4u, nrm[1]);
    WriteBeF32(base + out + 8u, nrm[2]);
    WriteBeF32(base + out + 12u, nrm[3]);
    WriteBeF32(base + out + 32u, radius - dist);
    WriteBeU32(base + out + 36u, 1u);
    WriteBeU32(base + out + 40u, obj);
    ctx.r3.s64 = 1;
    return true;
  }

  WriteBeF32(base + out + 0u, nrm[0]);
  WriteBeF32(base + out + 4u, nrm[1]);
  WriteBeF32(base + out + 8u, nrm[2]);
  WriteBeF32(base + out + 12u, nrm[3]);
  ctx.r3.s64 = 0;
  return true;
}

bool Usf4NativeMath_82966988(PPCContext& ctx, uint8_t* base) {
  if (__builtin_expect(!NativeMathOn(), 0)) return false;
  const uint32_t old_r1 = ctx.r1.u32;
  const uint32_t frame = old_r1 - 160u;
  ctx.r1.u32 = frame;
  const uint32_t obj = ctx.r3.u32;
  std::memcpy(base + obj, base + ctx.r4.u32, 64u);
  const uint32_t mid = obj + 64u;
  ctx.r3.u64 = obj;
  ctx.r4.u64 = mid;
  ctx.r5.s64 = 4;
  ctx.r6.u64 = base[frame + 80u];
  __imp__sub_82186ED0(ctx, base);

  auto swap16 = [&](uint32_t a, uint32_t b) {
    uint8_t t[16];
    std::memcpy(t, base + a, 16);
    std::memcpy(base + a, base + b, 16);
    std::memcpy(base + b, t, 16);
  };
  if (ReadBeF32(base + obj + 0u) > ReadBeF32(base + obj + 16u)) {
    swap16(obj + 0u, obj + 16u);
  }
  if (ReadBeF32(base + obj + 48u) > ReadBeF32(base + obj + 32u)) {
    swap16(obj + 48u, obj + 32u);
  }
  for (uint32_t i = 0; i < 4u; ++i) {
    const uint32_t a = obj + (((i + 1u) & 3u) << 4);
    const uint32_t b = obj + (i << 4);
    const uint32_t dst = obj + 80u + (i << 4);
    WriteBeF32(base + dst + 0u, ReadBeF32(base + a + 0u) - ReadBeF32(base + b + 0u));
    WriteBeF32(base + dst + 4u, ReadBeF32(base + a + 4u) - ReadBeF32(base + b + 4u));
    WriteBeF32(base + dst + 8u, 0.0f);
    WriteBeF32(base + dst + 12u, ReadBeF32(base + a + 12u) - ReadBeF32(base + b + 12u));
  }
  float cx = 0.0f, cy = 0.0f, cz = 0.0f, cw = 0.0f;
  for (uint32_t i = 0; i < 4u; ++i) {
    const uint32_t p = obj + (i << 4);
    cx += ReadBeF32(base + p + 0u);
    cy += ReadBeF32(base + p + 4u);
    cz += ReadBeF32(base + p + 8u);
    cw += ReadBeF32(base + p + 12u);
  }
  cx *= 0.25f;
  cy *= 0.25f;
  cz *= 0.25f;
  cw *= 0.25f;
  WriteBeF32(base + mid + 0u, cx);
  WriteBeF32(base + mid + 4u, cy);
  WriteBeF32(base + mid + 8u, cz);
  WriteBeF32(base + mid + 12u, cw);

  const float my = ReadBeF32(base + obj + 68u);
  float max_d2 = 0.0f;
  for (uint32_t i = 0; i < 4u; ++i) {
    const uint32_t p = obj + (i << 4);
    const float dx = ReadBeF32(base + p + 0u) - cx;
    const float dy = ReadBeF32(base + p + 4u) - my;
    const float d2 = dy * dy + dx * dx;
    if (d2 > max_d2) max_d2 = d2;
  }
  constexpr float kEps = 1.1920928955078125e-07f;  // 0x34000000
  WriteBeF32(base + obj + 144u, (max_d2 > kEps) ? std::sqrtf(max_d2) : 0.0f);
  ctx.r1.u32 = old_r1;
  return true;
}

bool Usf4NativeMath_828F25E0(PPCContext& ctx, uint8_t* base) {
  if (__builtin_expect(!NativeMathOn(), 0)) return false;
  const uint32_t obj = ctx.r3.u32;
  if ((ReadBeU32(base + obj + 56u) & 1u) == 0u &&
      (ReadBeU32(base + obj + 60u) & 0x60u) == 0u) {
    return true;
  }
  const uint32_t old_r1 = ctx.r1.u32;
  const uint32_t frame = old_r1 - 336u;
  ctx.r1.u32 = frame;

  // Identity matrix into frame+144
  std::memset(base + frame + 144u, 0, 64u);
  WriteBeF32(base + frame + 144u + 0u, 1.0f);
  WriteBeF32(base + frame + 144u + 20u, 1.0f);
  WriteBeF32(base + frame + 144u + 40u, 1.0f);
  WriteBeF32(base + frame + 144u + 60u, 1.0f);

  const uint32_t parent = ReadBeU32(base + obj + 344u);
  if (parent != 0u) {
    ctx.r3.u64 = ReadBeU32(base + parent + 68u);
    ctx.r4.u64 = obj + 96u;
    ctx.r5.u64 = ReadBeU32(base + obj + 356u);
    if (!Usf4NativeMath_8218FF98(ctx, base)) __imp__sub_8218FF98(ctx, base);
    __imp__sub_8295DE90(ctx, base);
    const uint32_t vt = ReadBeU32(base + ctx.r3.u32);
    const uint32_t fn = ReadBeU32(base + vt + 84u);
    ctx.r4.s64 = 1;
    ctx.lr = 0x828F2664;
    if (auto* f = rex::runtime::ResolveIndirectFunction(fn)) {
      f(ctx, base);
    } else {
      ctx.r1.u32 = old_r1;
      return false;
    }
    Mat4MulNative(base + obj + 96u, base + obj + 96u, base + ctx.r3.u32 + 80u);
    std::memcpy(base + frame + 144u, base + obj + 96u, 64u);
  }

  __imp__sub_8295DE90(ctx, base);
  const uint32_t vt = ReadBeU32(base + ctx.r3.u32);
  const uint32_t fn = ReadBeU32(base + vt + 84u);
  ctx.r4.s64 = 1;
  ctx.lr = 0x828F2730;
  if (auto* f = rex::runtime::ResolveIndirectFunction(fn)) {
    f(ctx, base);
  } else {
    ctx.r1.u32 = old_r1;
    return false;
  }
  Mat4MulNative(base + frame + 144u, base + frame + 144u, base + ctx.r3.u32 + 16u);

  if (ReadBeU32(base + obj + 60u) & 0x40u) {
    ctx.r3.u64 = obj;
    ctx.r4.u64 = frame + 144u;
    __imp__sub_828F0DC0(ctx, base);
  }
  ctx.r3.u64 = frame + 80u;
  ctx.f1.f64 = static_cast<double>(ReadBeF32(base + obj + 176u));
  ctx.f2.f64 = static_cast<double>(ReadBeF32(base + obj + 180u));
  ctx.f3.f64 = static_cast<double>(ReadBeF32(base + obj + 184u));
  __imp__sub_8218F5F0(ctx, base);
  WriteBeF32(base + obj + 172u, 1.0f);
  CopyRaw4(base + frame + 128u, base + obj + 160u);
  CopyRaw4(base + frame + 132u, base + obj + 164u);
  CopyRaw4(base + frame + 136u, base + obj + 168u);
  WriteBeF32(base + frame + 140u, 1.0f);
  Mat4MulNative(base + frame + 144u, base + frame + 80u, base + frame + 144u);

  const uint32_t c0 = ReadBeU32(base + obj + 68u);
  if (c0 != 0u) {
    ctx.r3.u64 = c0;
    ctx.r4.u64 = frame + 144u;
    __imp__sub_8218FFF8(ctx, base);
  }
  const uint32_t c1 = ReadBeU32(base + obj + 88u);
  if (c1 != 0u) {
    ctx.r3.u64 = c1;
    ctx.r4.u64 = frame + 144u;
    __imp__sub_8218FFF8(ctx, base);
  }
  WriteBeU32(base + obj + 56u, ReadBeU32(base + obj + 56u) & ~1u);
  ctx.r1.u32 = old_r1;
  return true;
}

bool Usf4NativeMath_82796B58(PPCContext& ctx, uint8_t* base) {
  if (__builtin_expect(!NativeMathOn(), 0)) return false;
  const uint32_t obj = ctx.r3.u32;
  const int32_t idx = ctx.r4.s32;
  const uint32_t info = ReadBeU32(base + obj + 4u);
  const uint32_t node_base = ReadBeU32(base + info + 8u);
  const uint32_t node = node_base + static_cast<uint32_t>(idx * 80);
  const int16_t parent_idx = static_cast<int16_t>(ReadBeU16(base + node));
  if (parent_idx < 0) {
    ctx.r3.s64 = 0;
    return true;
  }
  const uint32_t off64 = static_cast<uint32_t>(idx) << 6;
  const uint32_t anim_ea = ReadBeU32(base + obj + 20u) + off64;
  const uint32_t flags = ReadBeU32(base + anim_ea);
  if (flags & 0x70000000u) {
    ctx.r3.s64 = 0;
    return true;
  }
  const uint32_t old_r1 = ctx.r1.u32;
  const uint32_t frame = old_r1 - 240u;
  ctx.r1.u32 = frame;

  const uint32_t trs_base = ReadBeU32(base + obj + 16u);
  const uint32_t trs = trs_base + static_cast<uint32_t>(idx * 48);
  const uint32_t mat_base = ReadBeU32(base + obj + 36u);
  const uint32_t parent_mat = mat_base + (static_cast<uint32_t>(parent_idx) << 6);

  if (flags & 0x10000u) {
    std::memcpy(base + trs, base + anim_ea + 16u, 16u);
  } else {
    const uint32_t vsrc_ea = (flags & 1u) ? (anim_ea + 16u) : (node + 64u);
    Vec3TransformNative(base + trs, base + vsrc_ea, base + parent_mat);
  }

  constexpr float kDegToRad = 0.017453292f;  // 0x3C8EFA35
  const uint32_t qdst = trs + 16u;
  if (flags & 0x20000u) {
    ctx.r3.u64 = qdst;
    ctx.f1.f64 = static_cast<double>(ReadBeF32(base + anim_ea + 32u) * kDegToRad);
    ctx.f2.f64 = static_cast<double>(ReadBeF32(base + anim_ea + 36u) * kDegToRad);
    ctx.f3.f64 = static_cast<double>(ReadBeF32(base + anim_ea + 40u) * kDegToRad);
    if (!Usf4NativeMath_8218F838(ctx, base)) __imp__sub_8218F838(ctx, base);
  } else {
    ctx.r3.u64 = qdst;
    if (flags & 0x2u) {
      ctx.f1.f64 = static_cast<double>(ReadBeF32(base + anim_ea + 32u) * kDegToRad);
      ctx.f2.f64 = static_cast<double>(ReadBeF32(base + anim_ea + 36u) * kDegToRad);
      ctx.f3.f64 = static_cast<double>(ReadBeF32(base + anim_ea + 40u) * kDegToRad);
      if (!Usf4NativeMath_8218F838(ctx, base)) __imp__sub_8218F838(ctx, base);
    } else {
      ctx.r4.u64 = node + 16u;
      __imp__sub_8218F9E0(ctx, base);
    }
    const uint32_t parent_trs = trs_base + static_cast<uint32_t>(parent_idx * 48);
    ctx.r3.u64 = frame + 80u;
    ctx.r4.u64 = parent_trs + 16u;
    ctx.r5.u64 = qdst;
    if (!Usf4NativeMath_8218FEF8(ctx, base)) __imp__sub_8218FEF8(ctx, base);
    std::memcpy(base + qdst, base + ctx.r3.u32, 16u);
  }

  if (flags & 0x40000u) {
    std::memcpy(base + trs + 32u, base + anim_ea + 48u, 16u);
  } else {
    const uint32_t parent_trs = trs_base + static_cast<uint32_t>(parent_idx * 48);
    if (flags & 0x4u) {
      WriteBeF32(base + trs + 32u, ReadBeF32(base + anim_ea + 48u) * ReadBeF32(base + parent_trs + 32u));
      WriteBeF32(base + trs + 36u, ReadBeF32(base + anim_ea + 52u) * ReadBeF32(base + parent_trs + 36u));
      WriteBeF32(base + trs + 40u, ReadBeF32(base + anim_ea + 56u) * ReadBeF32(base + parent_trs + 40u));
      WriteBeF32(base + trs + 44u, ReadBeF32(base + anim_ea + 60u) * ReadBeF32(base + parent_trs + 44u));
    } else {
      std::memcpy(base + trs + 32u, base + parent_trs + 32u, 16u);
    }
  }

  const uint32_t dst_mat = mat_base + off64;
  std::memset(base + dst_mat, 0, 64u);
  WriteBeF32(base + dst_mat + 0u, ReadBeF32(base + trs + 32u));
  WriteBeF32(base + dst_mat + 20u, ReadBeF32(base + trs + 36u));
  WriteBeF32(base + dst_mat + 40u, ReadBeF32(base + trs + 40u));
  WriteBeF32(base + dst_mat + 60u, 1.0f);

  ctx.r3.u64 = frame + 96u;
  ctx.r4.u64 = qdst;
  if (!Usf4NativeMath_8218F738(ctx, base)) __imp__sub_8218F738(ctx, base);
  Mat4MulNative(base + dst_mat, base + dst_mat, base + frame + 96u);
  std::memcpy(base + dst_mat + 48u, base + trs, 16u);
  WriteBeU32(base + anim_ea, ReadBeU32(base + anim_ea) | 0x80000000u);
  ctx.r3.s64 = 1;
  ctx.r1.u32 = old_r1;
  return true;
}
}  // extern "C"
