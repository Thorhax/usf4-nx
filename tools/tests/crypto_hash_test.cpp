// Port 1467 (2026-12-27): the XeCrypt hashes' third-party code (sdk/thirdparty/crypto) after its rounds became loops and its
// block functions left their callers: the published answers of SHA-1 and SHA-256, whole, in pieces of every length and from a
// saved state (as XeCryptShaUpdate goes on with one). Port 1468: the AES key schedule as one loop: FIPS-197's examples for the
// three key sizes, both ways, and the last words of its published schedules.
//
//   clang++ -O2 -std=c++20 -static tools/tests/crypto_hash_test.cpp -o out/crypto_hash_test.exe
#include <algorithm>
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <string>

#include "../../sdk/thirdparty/crypto/TinySHA1.hpp"
#if defined(_WIN32)
#define __APPLE__ 1  // (sha256.cpp asks the compiler for the byte order there; MinGW has no endian.h)
#endif
#include "../../sdk/thirdparty/crypto/sha256.cpp"
#if defined(_WIN32)
#undef __APPLE__
#endif
#include "../../sdk/thirdparty/crypto/rijndael-alg-fst.c"

namespace {
int g_failures = 0;
void Check(const std::string& got, const char* want, const char* what) {
  if (got != want) std::printf("FAILED: %s: %s\n", what, got.c_str()), ++g_failures;
}
std::string Hex(const uint8_t* bytes, size_t n) {
  std::string out;
  char two[3];
  for (size_t i = 0; i < n; ++i) std::snprintf(two, sizeof(two), "%02x", bytes[i]), out += two;
  return out;
}
std::string Sha1(const std::string& text, size_t piece) {
  sha1::SHA1 sha;
  for (size_t at = 0; at < text.size(); at += piece) sha.processBytes(text.data() + at, std::min(piece, text.size() - at));
  sha1::SHA1::digest8_t digest;
  sha.finalize(digest);
  return Hex(digest, 20);
}
std::string Sha1Resumed(const std::string& text, size_t cut) {
  sha1::SHA1 first;
  first.processBytes(text.data(), cut);
  sha1::SHA1 second;
  uint32_t digest32[5];
  std::copy_n(first.getDigest(), 5, digest32);
  second.init(digest32, first.getBlock(), first.getByteCount());
  second.processBytes(text.data() + cut, text.size() - cut);
  sha1::SHA1::digest8_t digest;
  second.finalize(digest);
  return Hex(digest, 20);
}
std::string Sha256(const std::string& text, size_t piece) {
  sha256::SHA256 sha;
  for (size_t at = 0; at < text.size(); at += piece) sha.add(text.data() + at, std::min(piece, text.size() - at));
  return sha.getHash();
}
// FIPS-197 appendix C: the key 00 01 02 ... and the text 00 11 22 ... ff.
void CheckAes(int bits, int rounds, const char* cipher, const char* last_words) {
  uint8_t key[32], text[16], out[16], back[16];
  for (int i = 0; i < 32; ++i) key[i] = uint8_t(i);
  for (int i = 0; i < 16; ++i) text[i] = uint8_t(i * 17);
  u32 rk[4 * (MAXNR + 1)] = {};
  if (rijndaelKeySetupEnc(rk, key, bits) != rounds) std::printf("FAILED: AES-%d rounds\n", bits), ++g_failures;
  char words[36];
  std::snprintf(words, sizeof(words), "%08x%08x%08x%08x", unsigned(rk[4 * rounds]), unsigned(rk[4 * rounds + 1]),
                unsigned(rk[4 * rounds + 2]), unsigned(rk[4 * rounds + 3]));
  Check(words, last_words, "the last round key");
  rijndaelEncrypt(rk, rounds, text, out);
  Check(Hex(out, 16), cipher, "AES encrypt");
  if (rijndaelKeySetupDec(rk, key, bits) != rounds) std::printf("FAILED: AES-%d rounds back\n", bits), ++g_failures;
  rijndaelDecrypt(rk, rounds, out, back);
  Check(Hex(back, 16), "00112233445566778899aabbccddeeff", "AES decrypt");
}
}  // namespace

int main() {
  CheckAes(128, 10, "69c4e0d86a7b0430d8cdb78070b4c55a", "13111d7fe3944a17f307a78b4d2b30c5");
  CheckAes(192, 12, "dda97ca4864cdfe06eaf70a0ec0d7191", "a4970a331a78dc09c418c271e3a41d5d");
  CheckAes(256, 14, "8ea2b7ca516745bfeafc49904b496089", "24fc79ccbf0979e9371ac23c6d68de36");
  {
    u32 rk[4 * (MAXNR + 1)] = {};
    const uint8_t key[32] = {};
    if (rijndaelKeySetupEnc(rk, key, 100) != 0) std::printf("FAILED: a key size AES does not have\n"), ++g_failures;
  }
  struct Case {
    std::string text;
    const char *sha1, *sha256;
  };
  const Case cases[] = {
      {"", "da39a3ee5e6b4b0d3255bfef95601890afd80709",
       "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855"},
      {"abc", "a9993e364706816aba3e25717850c26c9cd0d89d",
       "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"},
      {"abcdbcdecdefdefgefghfghighijhijkijkljklmklmnlmnomnopnopq", "84983e441c3bd26ebaae4aa1f95129e5e54670f1",
       "248d6a61d20638b8e5c026930c3e6039a33ce45964ff2167f6ecedd419db06c1"},
      {std::string(1000000, 'a'), "34aa973cd4c4daa4f61eeb2bdbad27316534016f",
       "cdc76e5c9914fb9281a1c7e284d73e67f1809a48a497200e046d39ccc7112cd0"},
  };
  int n = 0;
  for (const Case& c : cases) {
    for (size_t piece = 1; piece <= 130; piece += c.text.size() > 1000 ? 43 : 1, n += 2) {
      Check(Sha1(c.text, piece), c.sha1, "SHA-1");
      Check(Sha256(c.text, piece), c.sha256, "SHA-256");
    }
    for (size_t cut = 0; cut <= std::min<size_t>(c.text.size(), 200); cut += c.text.size() > 1000 ? 37 : 1, ++n)
      Check(Sha1Resumed(c.text, cut), c.sha1, "SHA-1 resumed");
  }
  if (g_failures)
    std::printf("crypto_hash_test: %d of %d failed\n", g_failures, n);
  else
    std::printf("crypto_hash_test: %d cases ok\n", n);
  return g_failures != 0;
}
