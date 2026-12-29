// Port 1926: an export found among the records of the section rex_exports (sdk/include/rex/ppc/export_records.h), as the Switch's linker lays them.
// Build: clang++ -std=c++20 -O2 -static -I sdk/include tools/tests/export_records_test.cpp -o export_records_test.exe
#define REX_EXPORT_RECORDS 1
#include <rex/ppc/export_records.h>

#include <cstdint>
#include <cstdio>
#include <string>
#include <vector>

using namespace rex::ppc::detail;
using Func = void(int);

template <int I>
void Fn(int) {}

struct Section {
  alignas(8) char bytes[4096];
  size_t n = 0;
  template <typename R>
  void Add(const R& record, size_t zeroes = 0) {
    std::memcpy(bytes + n, static_cast<const void*>(&record), sizeof record);
    n += sizeof record;
    std::memset(bytes + n, 0, zeroes);
    n += zeroes;
  }
};
#define RECORD(name, i) static constinit ExportRecord<Func, StubLength(name)> i##_record{&Fn<__COUNTER__>, {name}}

RECORD("__imp__XamA", a);
RECORD("__imp__XamAb", b);
RECORD("XamAbc", c);  // (no import: found as it is written, not under "__imp__XamAbc")
RECORD("__imp__", d);
RECORD("__imp__XamAbcdefghijklmnopqrstuvwxyz_0123456789", e);
RECORD("__imp__XamAbc", f);
RECORD("", g);

int main() {
  int bad = 0;
  auto check = [&](bool ok, const char* what) {
    if (!ok) ++bad, std::printf("FAIL %s\n", what);
  };
  static_assert(StubLength("__imp__XamA") == 5 && StubLength("XamA") == 5 && StubLength("__imp_XamA") == 11 && StubLength("__imp__") == 1);
  static_assert(sizeof(a_record) == 16 && sizeof(b_record) == 16 && sizeof(ExportRecord<Func, 7>) == 24);
  Section s;
  std::memset(s.bytes, 0, 16);
  s.n = 16;  // (zeroes in front, between and behind)
  s.Add(a_record), s.Add(b_record, 8), s.Add(c_record), s.Add(d_record, 24), s.Add(e_record), s.Add(f_record), s.Add(g_record, 16);
  auto find = [&](const char* name) { return FindExport<Func>(s.bytes, s.bytes + s.n, name); };
  check(find("__imp__XamA") == a_record.func && find("__imp__XamAb") == b_record.func && find("XamAbc") == c_record.func, "names");
  check(find("__imp__") == d_record.func && find("__imp__XamAbcdefghijklmnopqrstuvwxyz_0123456789") == e_record.func, "short and long");
  check(find("__imp__XamAbc") == f_record.func && find("") == g_record.func, "with and without the prefix");
  check(!find("XamA") && !find("__imp__XamAbcd") && !find("__imp__xamA") && !find("_imp__XamA"), "none");
  check(!FindExport<Func>(nullptr, nullptr, "__imp__XamA") && !FindExport<Func>(s.bytes, s.bytes + 16, "__imp__XamA"), "no records");
  // What a stub reads from the address of its flag alone.
  for (auto* seen : {&a_record.stub.seen, &e_record.stub.seen, &d_record.stub.seen})
    check(std::string(StubPrefixOf(seen)) == "__imp__", "prefix");
  check(std::string(StubPrefixOf(&c_record.stub.seen)) + StubNameOf(&c_record.stub.seen) == "XamAbc", "a name of its own");
  check(std::string(StubPrefixOf(&b_record.stub.seen)) + StubNameOf(&b_record.stub.seen) == "__imp__XamAb", "a whole name");
  a_record.stub.seen = true;  // (a stub's call changes only its flag)
  s.n = 0, s.Add(a_record);
  check(find("__imp__XamA") == a_record.func, "after a call");
  std::printf("export_records_test: %s\n", bad ? "FAILED" : "ok");
  return bad != 0;
}
