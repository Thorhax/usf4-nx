// Port 1470 (host code round, 2026-12-27): sdk/src/kernel/export_rows.h: the packed export tables of xam, xbdm and xboxkrnl make the same
// exports, at the same ordinals, as the arrays of Export objects before (the first of two rows with one ordinal wins).
//
//   clang++ -std=c++23 -O1 -I sdk/include -I sdk/thirdparty/simde -I sdk/thirdparty/fmt/include -I sdk/thirdparty/spdlog/include tools/tests/export_rows_test.cpp -o out/export_rows_test.exe
#include <cstdio>
#include <cstring>
#include <vector>

#include <rex/assert.h>
#include "../../sdk/src/kernel/export_rows.h"

using rex::runtime::Export;

#define XE_EXPORT(module, ordinal, name, type) {ordinal, Export::Type::type, #name}
constexpr rex::kernel::ExportRow kXam[] = {
#include "../../sdk/src/kernel/xam/export_table.inc"
};
constexpr rex::kernel::ExportRow kXbdm[] = {
#include "../../sdk/src/kernel/xbdm/export_table.inc"
};
constexpr rex::kernel::ExportRow kXboxkrnl[] = {
#include "../../sdk/src/kernel/xboxkrnl/export_table.inc"
};
#undef XE_EXPORT
#define XE_EXPORT(module, ordinal, name, type) Export(ordinal, Export::Type::type, #name)
static Export g_xam[] = {
#include "../../sdk/src/kernel/xam/export_table.inc"
};
static Export g_xbdm[] = {
#include "../../sdk/src/kernel/xbdm/export_table.inc"
};
static Export g_xboxkrnl[] = {
#include "../../sdk/src/kernel/xboxkrnl/export_table.inc"
};

template <const auto& kRows, size_t N>
static int Check(const char* module, Export (&before)[N]) {
  static constexpr auto packed = rex::kernel::PackExports<kRows>();
  std::vector<Export*> want(4096), got(4096);
  for (Export& e : before)
    if (!want[e.ordinal]) want[e.ordinal] = &e;
  rex::kernel::AddExports(packed, got);
  int bad = 0, there = 0;
  for (size_t i = 0; i < want.size(); ++i) {
    if (!want[i] && !got[i]) continue;
    ++there;
    if (!want[i] || !got[i] || want[i]->ordinal != got[i]->ordinal || want[i]->type != got[i]->type || want[i]->tags != got[i]->tags ||
        std::strcmp(want[i]->name, got[i]->name) != 0 || want[i]->function_data.call_count != got[i]->function_data.call_count) {
      std::printf("%s: ordinal %zu differs\n", module, i);
      ++bad;
    }
  }
  std::printf("%s: %zu rows, %d ordinals, %d differ; %zu bytes\n", module, N, there, bad, sizeof(packed));
  return bad;
}

int main() {
  const int bad = Check<kXam>("xam", g_xam) + Check<kXbdm>("xbdm", g_xbdm) + Check<kXboxkrnl>("xboxkrnl", g_xboxkrnl);
  std::printf("%s\n", bad ? "FAIL" : "ok");
  return bad ? 1 : 0;
}
