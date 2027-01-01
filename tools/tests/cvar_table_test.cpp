// Port 1490: cvars as constant records (rex/cvar.h, REX_CVAR_TABLE) against the other form, definition by definition.
// Built twice by cvar_table_test.py (-DREX_CVAR_TABLE=0 and =1); both programs must print the same.
#include <cstdio>
#include <cstring>
#include <string>
#include <vector>

#include <rex/cvar.h>

#if REX_CVAR_TABLE
#include "../../sdk/src/core/cvar_table.h"
#endif

using namespace rex::cvar;

namespace rex::string {  // (sdk/src/core/utf8.cpp's, for the plain text of this test)
bool utf8_starts_with(std::string_view a, std::string_view b) { return a.starts_with(b); }
bool utf8_ends_with(std::string_view a, std::string_view b) { return a.ends_with(b); }
}  // namespace rex::string

static std::string g_said;
static bool Even(std::string_view v) { return v.size() % 2 == 0; }
#define ON_HERE(a, b) a
constexpr int kPriority = 0x2D;
#define t_named_as_a_macro 5  // (the name must be pasted, not expanded)

REXCVAR_DEFINE_BOOL(t_on, true, "A/B", "One");
REXCVAR_DEFINE_BOOL(t_off, ON_HERE(false, true), "A", "Two " "parts").lifecycle(Lifecycle::kInitOnly);
REXCVAR_DEFINE_BOOL(t_int_bool, 3 > 2, "A", "").debug_only();
REXCVAR_DEFINE_INT32(t_int, -7, "B", "int").range(-10, 10.5);
REXCVAR_DEFINE_INT32(t_prio, kPriority, "B", "named").range(0, 63).lifecycle(Lifecycle::kRequiresRestart);
REXCVAR_DEFINE_INT32(t_wide, 0x80000001u, "B", "an unsigned literal in an int: its text is the literal's");
REXCVAR_DEFINE_INT64(t_int64, -5000000000ll, "B", "int64");
REXCVAR_DEFINE_UINT32(t_uint, 0xFFFFFFFFu, "C", "uint").validator([](std::string_view v) { return v != "13"; });
REXCVAR_DEFINE_UINT64(t_uint64, 0xFFFFFFFFFFFFFFFFull, "C", "uint64");
REXCVAR_DEFINE_DOUBLE(t_double, 0.1, "D", "double").range(0.0, 1.0);
REXCVAR_DEFINE_DOUBLE(t_double_int, 2, "D", "an int literal: its text is 2");
REXCVAR_DEFINE_STRING(t_text, "info", "E", "text").allowed({"trace", "info", "off"}).lifecycle(Lifecycle::kInitOnly);
REXCVAR_DEFINE_STRING(t_empty, "", "E", "empty").validator(Even).allowed({"", "ab"}).range(1, 2);
REXCVAR_DEFINE_STRING(t_long, "a default longer than the fifteen bytes a string holds in itself", "E", "long");
REXCVAR_DEFINE_INT32(t_named_as_a_macro, 9, "F", "macro");
// Port 1922: the descriptions stand packed; every kind of byte comes back.
REXCVAR_DEFINE_BOOL(t_words, true, "T", "Switch: the renderer's draws take the game's own way, as before. Off by default. 0: off; 1 to 16: every "
                    "one of them (not read: this build has the copies in place), and the the the  ,, .. a\tb\nc");
REXCVAR_DEFINE_BOOL(t_bytes, true, "T", "\x01\x02\x08\x0b\x0c\x1f\x7f\x80\xff \xc3\xa9t\xc3\xa9 \xe2\x86\x92 !\"#$%&'()*+,-./0123456789:;<=>?@ABCXYZ[\\]^_`abcxyz{|}~");
constexpr const char* kSaid = "Bulk localized copy of sub_82265D50: 0 console samples, 4 instructions";
REXCVAR_DEFINE_INT32(t_said, 1, "T", kSaid);
REXCVAR_DEFINE_COMMAND(t_command, []() { g_said += "ran;"; }, "G", "command");
REXCVAR_DEFINE_COMMAND_ARGS(t_command_args, [](std::string_view a) { g_said += std::string(a) + ";"; }, "G", "with args");

// (declared again, as a header would)
REXCVAR_DECLARE(bool, t_on);
REXCVAR_DECLARE(std::string, t_text);
bool& (*const accessor)() = &FLAGS_t_on_storage_;  // a table of accessors keeps working

static std::vector<FlagEntry> entries;
#if REX_CVAR_TABLE
static uint32_t last_order = 0;
template <typename R>
static void Take(const R& record) {
  // In the order of the file, and found again behind zeroes the linker may leave.
  if (entries.size() && record.def.order <= last_order) std::printf("ORDER\n");
  last_order = record.def.order;
  if (record.def.bytes != sizeof(record) || record.def.unit != FlagUnit(__BASE_FILE__)) std::printf("HEAD\n");
  alignas(8) char buffer[24 + sizeof(record) + 16] = {};
  std::memcpy(buffer + 24, &record, sizeof(record));
  const FlagDef* found = NextFlag(buffer, buffer + sizeof(buffer));
  if (reinterpret_cast<const char*>(found) != buffer + 24) std::printf("NEXT\n");
  if (NextFlag(buffer + 24 + found->bytes, buffer + sizeof(buffer))) std::printf("PAST\n");
  entries.push_back(EntryOf(record.def));
}
static void Collect() {
#define X(n) Take(_cvar_reg_##n);
  X(t_on) X(t_off) X(t_int_bool) X(t_int) X(t_prio) X(t_wide) X(t_int64) X(t_uint) X(t_uint64) X(t_double) X(t_double_int)
  X(t_text) X(t_empty) X(t_long)
#undef t_named_as_a_macro
  X(t_named_as_a_macro) X(t_words) X(t_bytes) X(t_said) X(t_command) X(t_command_args)
}
#else
static std::vector<FlagEntry>& Registered() {
  static std::vector<FlagEntry> v;
  return v;
}
namespace rex::cvar {
std::optional<size_t> RegisterFlag(FlagEntry e) {
  Registered().push_back(std::move(e));
  return Registered().size() - 1;
}
void UnregisterFlag(std::string_view) {}
void FlagRegistrar::apply_(std::function<void(FlagEntry&)> fn) { fn(Registered().back()); }
}  // namespace rex::cvar
static void Collect() { entries = Registered(); }
#undef t_named_as_a_macro
#endif

static void Values() {
  std::printf("  = %d %d %d %d %d %d %lld %u %llu %g %g [%s] [%s] [%s] %d\n", REXCVAR_GET(t_on), REXCVAR_GET(t_off),
              REXCVAR_GET(t_int_bool), REXCVAR_GET(t_int), REXCVAR_GET(t_prio), REXCVAR_GET(t_wide),
              (long long)REXCVAR_GET(t_int64), REXCVAR_GET(t_uint), (unsigned long long)REXCVAR_GET(t_uint64),
              REXCVAR_GET(t_double), REXCVAR_GET(t_double_int), REXCVAR_GET(t_text).c_str(), REXCVAR_GET(t_empty).c_str(),
              REXCVAR_GET(t_long).c_str(), REXCVAR_GET(t_named_as_a_macro));
}

// What a description may be made of, copied and moved (a key binding registers its own at run time).
static void Texts() {
  const FlagText none, plain = std::string("a text of its own"), nothing = "";
  FlagText copy = plain, moved = std::move(copy);
  copy = "again";
  std::printf("texts %d%d%d%d [%s] [%s] [%s] [%s]\n", none.empty(), plain.empty(), nothing.empty(), entries[2].description.empty(),
              none.str().c_str(), plain.str().c_str(), moved.str().c_str(), copy.str().c_str());
}

int main() {
  Collect();
  Texts();
  Values();
  static const char* const texts[] = {"true", "false", "1", "0", "", "-3", "0x10", "13", "4294967295", "4294967296", "1.5",
                                      "abc", "18446744073709551616", "-9223372036854775808", "2 ", " 2", "trace", "0.25x"};
  for (FlagEntry& e : entries) {
    std::printf("%s|%d|%s|%s|%d|%d|%s|%s|%d", e.name.c_str(), int(e.type), e.category.c_str(), e.description.str().c_str(),
                int(e.lifecycle), int(e.is_debug_only), e.default_value.c_str(), e.getter().c_str(), int(e.source));
    if (e.constraints.min) std::printf("|min %g", *e.constraints.min);
    if (e.constraints.max) std::printf("|max %g", *e.constraints.max);
    for (const std::string& a : e.constraints.allowed_values) std::printf("|may %s", a.c_str());
    if (e.constraints.custom_validator)
      std::printf("|valid %d %d", e.constraints.custom_validator("13"), e.constraints.custom_validator("123"));
    std::printf("\n");
    for (const char* t : texts) std::printf("  %s: %d %s\n", t, e.setter(t), e.getter().c_str());
    Values();
    if (!e.command_callback) std::printf("NO CALLBACK\n");
    else e.command_callback("some words");
  }
  std::printf("%s\n", g_said.c_str());
  REXCVAR_SET(t_on, true);
  REXCVAR_SET(t_text, "off");
  std::printf("%d %d %s\n", accessor(), &accessor() == &REXCVAR_GET(t_on), REXCVAR_GET(t_text).c_str());
}
