// Port 1920: renut::UnpackBytes and renut::gpu::UnpackHostShader against constants packed by tools/pack_bytes.py: what comes out is what
// went in, and a frame that is damaged, short, or packed with another dictionary gives nothing and a reason, never wrong bytes.
// packed_bytes_test.py makes packed_bytes_cases.h, builds this and runs it.
#include <cstdio>

#include "app/thirdparty/smaa/AreaTex.h"
#include "app/thirdparty/smaa/AreaTexPacked.h"
#include "app/src/renut_engine/gpu/shaders/host/host_shader_dictionary.h"
#include "packed_bytes_cases.h"
#include "renut_engine/gpu/backend/host_shader_blob.h"

static int g_fails = 0;
static void Check(const char *what, bool ok) {
  if (!ok) {
    ++g_fails;
    std::printf("FAIL: %s\n", what);
  }
}

namespace renut::gpu {
const std::vector<uint8_t> &HostShaderDictionary() {
  static const std::vector<uint8_t> d = UnpackBytes(g_host_shader_dictionary, sizeof(g_host_shader_dictionary),
                                                    g_host_shader_dictionary_size, nullptr, nullptr);
  return d;
}
} // namespace renut::gpu

int main() {
  using namespace renut;
  const char *why = "";
  const std::vector<uint8_t> area = UnpackBytes(areaTexPacked, sizeof(areaTexPacked), areaTexPacked_size, nullptr, &why);
  Check("SMAA's area texture", area.size() == sizeof(areaTexBytes) && std::memcmp(area.data(), areaTexBytes, area.size()) == 0);
  Check("the dictionary", gpu::HostShaderDictionary().size() == g_host_shader_dictionary_size);

  const std::span<const uint8_t> packed(kPackedShader), plain(kPlainShader);
  Check("packed is told from plain", gpu::HostShaderPacked(packed) && !gpu::HostShaderPacked(plain) && !gpu::HostShaderPacked(packed.first(8)));
  const std::vector<uint8_t> blob = gpu::UnpackHostShader(packed, &why);
  Check("a host shader", blob.size() == plain.size() && std::memcmp(blob.data(), plain.data(), blob.size()) == 0);

  // Every byte of it damaged in turn (the frame carries a checksum), and every shorter length.
  std::vector<uint8_t> bad(packed.begin(), packed.end());
  bool wrong = false, silent = false;
  for (size_t i = 0; i < bad.size(); ++i) {
    bad[i] ^= 0x55;
    why = nullptr;
    const std::vector<uint8_t> b = gpu::UnpackHostShader(bad, &why);
    wrong |= !b.empty() && b != blob;
    silent |= b.empty() && !why;
    bad[i] ^= 0x55;
  }
  for (size_t n = 0; n < bad.size(); ++n) {
    why = nullptr;
    const std::vector<uint8_t> b = gpu::UnpackHostShader(packed.first(n), &why);
    wrong |= !b.empty();
    silent |= !why;
  }
  Check("damage never gives wrong bytes", !wrong);
  Check("damage always gives a reason", !silent);

  const std::span<const uint8_t> frame = packed.subspan(sizeof(gpu::PackedHostShader));
  std::vector<uint8_t> other = gpu::HostShaderDictionary();
  for (size_t i = other.size() / 2; i < other.size(); ++i)
    other[i] ^= 0xFF;
  Check("without the dictionary: nothing", UnpackBytes(frame.data(), frame.size(), plain.size(), nullptr, nullptr).empty());
  Check("another dictionary: nothing", UnpackBytes(frame.data(), frame.size(), plain.size(), &other, nullptr).empty());
  Check("another size: nothing", UnpackBytes(areaTexPacked, sizeof(areaTexPacked), areaTexPacked_size + 1, nullptr, nullptr).empty() &&
                                     UnpackBytes(areaTexPacked, sizeof(areaTexPacked), areaTexPacked_size - 1, nullptr, nullptr).empty());
  std::printf("packed_bytes_test: %s\n", g_fails ? "FAILED" : "ok");
  return g_fails != 0;
}
