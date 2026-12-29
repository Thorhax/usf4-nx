// Port 1477 (host code round, 2026-12-27): sdk/src/filesystem/devices/stand_in_rule.h against the chain of questions HostPathEntry::Create had
// before, on every name made of up to four of the suffixes (in any case) and every pattern of answers.
//   clang++ -std=c++20 -O2 tools/tests/stand_in_rule_test.cpp -o t && ./t
#include <cstdio>
#include <string>
#include <vector>

#include "../../sdk/src/filesystem/devices/stand_in_rule.h"

using namespace rex::filesystem;

struct Asked {
  std::vector<int> rows;  // which files were opened, in order
  bool operator==(const Asked&) const = default;
};
struct Result {
  bool lz4 = false, xmo = false, xmop = false, opcm = false, hevc = false;
  uint64_t size = 0;
  std::string name;
  Asked asked;
};

static bool Has(std::string_view name, std::string_view suffix) {  // HasLz4BlocksSuffix and its four copies
  if (name.size() <= suffix.size()) return false;
  const std::string_view tail = name.substr(name.size() - suffix.size());
  for (size_t i = 0; i < tail.size(); ++i) {
    char c = tail[i];
    if (c >= 'A' && c <= 'Z') c = char(c - 'A' + 'a');
    if (c != suffix[i]) return false;
  }
  return true;
}

static Result Before(std::string name, uint32_t answers) {
  Result r;
  const auto is = [&](int row, uint64_t* size) {
    r.asked.rows.push_back(row);
    if (!(answers >> row & 1)) return false;
    *size = 100 + uint64_t(row);
    return true;
  };
  const std::string_view kLz4 = ".lz4b";
  const bool packed_hevc_name = Has(name, kLz4) && Has(std::string_view(name).substr(0, name.size() - kLz4.size()), ".hevc");
  bool packed_hevc = false, packed_xmop = false;
  uint64_t packed_hevc_size = 0, packed_xmop_size = 0;
  if (packed_hevc_name && is(0, &packed_hevc_size)) packed_hevc = true, name.resize(name.size() - 10);
  const bool packed_xmop_name = Has(name, kLz4) && Has(std::string_view(name).substr(0, name.size() - kLz4.size()), ".xmop");
  if (packed_xmop_name && is(1, &packed_xmop_size)) packed_xmop = true, name.resize(name.size() - 10);
  if (!packed_hevc_name && !packed_xmop_name && Has(name, kLz4) && is(2, &r.size)) r.lz4 = true, name.resize(name.size() - 5);
  if (Has(name, ".xmo") || Has(name, ".xmop")) {
    const bool pack = Has(name, ".xmop");
    if (is(pack ? 4 : 3, &r.size)) (pack ? r.xmop : r.xmo) = true, name.resize(name.size() - (pack ? 5 : 4));
  }
  if (Has(name, ".opcm") && is(5, &r.size)) r.opcm = true, name.resize(name.size() - 5);
  if (Has(name, ".hevc") && is(6, &r.size)) r.hevc = true, name.resize(name.size() - 5);
  if (packed_hevc) r.hevc = true, r.size = packed_hevc_size;
  if (packed_xmop) r.xmop = true, r.size = packed_xmop_size;
  r.name = name;
  return r;
}

static Result Now(std::string name, uint32_t answers) {
  Result r;
  const StandIn s = FindStandIn(name, [&](uint32_t row, uint64_t* size) {
    r.asked.rows.push_back(int(row));
    if (!(answers >> row & 1)) return false;
    *size = 100 + row;
    return true;
  });
  r.lz4 = s.kinds & 1, r.xmo = s.kinds & 2, r.xmop = s.kinds & 4, r.opcm = s.kinds & 8, r.hevc = s.kinds & 16;
  r.size = s.size, r.name = name;
  return r;
}

int main() {
  const char* const kParts[] = {"", ".lz4b", ".xmo", ".xmop", ".opcm", ".hevc", ".LZ4B", ".Hevc", ".sfd", "x"};
  size_t checks = 0, bad = 0;
  for (const char* base : {"", "A", "movie.sfd", "dir.xmo.b"})
    for (const char* a : kParts)
      for (const char* b : kParts)
        for (const char* c : kParts)
          for (const char* d : kParts)
            for (uint32_t answers = 0; answers < 128; ++answers) {
              const std::string name = std::string(base) + a + b + c + d;
              const Result x = Before(name, answers), y = Now(name, answers);
              const bool any = x.lz4 || x.xmo || x.xmop || x.opcm || x.hevc;
              ++checks;
              if (x.lz4 != y.lz4 || x.xmo != y.xmo || x.xmop != y.xmop || x.opcm != y.opcm || x.hevc != y.hevc ||
                  (any && x.size != y.size) || x.name != y.name || !(x.asked == y.asked)) {
                if (++bad < 10) std::printf("differs: '%s' answers %02x\n", name.c_str(), answers);
              }
            }
  std::printf("%zu checks, %zu differ\n", checks, bad);
  return bad != 0;
}
