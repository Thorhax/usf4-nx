// Port 1492: every shape of log statement, printed with its level, category, file, line and function. Built twice by
// log_statement_test.py: with spdlog's call where the statement stands (REX_LOG_OUT_OF_LINE = 0) and with the byte test
// and the out-of-line call (1, the Switch); the outputs must be equal.
#include <atomic>
#include <cstdio>
#include <filesystem>
#include <string>
#include <string_view>
#include <vector>

#include <rex/logging.h>
#include <rex/platform/env.h>
#include <rex/sys_counters.h>
#include <rex/thread.h>

#include <fmt/ranges.h>
#include <spdlog/sinks/base_sink.h>

// What logging.cpp and cvar.cpp ask of the rest of the SDK.
std::optional<std::string> rex::platform::env::get(std::string_view) { return std::nullopt; }
void rex::syscount::Census(uint32_t, uint64_t) {}
void rex::thread::set_current_thread_name(const std::string_view) {}

namespace {
struct Print final : spdlog::sinks::base_sink<spdlog::details::null_mutex> {
  void sink_it_(const spdlog::details::log_msg& m) override {
    const std::string_view path = m.source.filename ? m.source.filename : "?";
    std::printf("%d|%.*s|%s:%d %s|%.*s|\n", int(m.level), int(m.logger_name.size()), m.logger_name.data(),
                std::string(path.substr(path.find_last_of("/\\") + 1)).c_str(), m.source.line,
                m.source.funcname ? m.source.funcname : "?", int(m.payload.size()), m.payload.data());
  }
  void flush_() override {}
};
int g_worked_out = 0;
int Work(int v) { return ++g_worked_out, v; }
enum class Colour : uint8_t { kRed = 3 };
auto format_as(Colour c) { return int(c); }
struct Big { long a[5]; };
struct Bad {};
struct Moved {  // not copyable: by reference
  explicit Moved(int v) : v(v) {}
  Moved(const Moved&) = delete;
  int v;
};
struct Order { uint32_t raw; };  // four bytes, trivially copied
rex::LogCategoryId Other() {
  static const rex::LogCategoryId id = rex::RegisterLogCategory("other");
  return id;
}
}  // namespace
template <> struct fmt::formatter<Big> : fmt::formatter<long> {
  auto format(const Big& b, fmt::format_context& c) const { return fmt::formatter<long>::format(b.a[0] + b.a[4], c); }
};
template <> struct fmt::formatter<Moved> : fmt::formatter<int> {
  auto format(const Moved& b, fmt::format_context& c) const { return fmt::formatter<int>::format(b.v, c); }
};
template <> struct fmt::formatter<Order> : fmt::formatter<uint32_t> {
  auto format(const Order& b, fmt::format_context& c) const { return fmt::formatter<uint32_t>::format(__builtin_bswap32(b.raw), c); }
};
template <> struct fmt::formatter<Bad> : fmt::formatter<int> {
  auto format(const Bad&, fmt::format_context& c) const {
    if (g_worked_out >= 0) throw std::runtime_error("bad formatter");
    return fmt::formatter<int>::format(0, c);
  }
};

struct AtStart {
  AtStart() { REXLOG_INFO("before main: {}", Work(1)); }
} g_at_start;

void Shapes() {
  const int8_t i8 = -5; const uint8_t u8 = 200; const int16_t i16 = -300; const uint16_t u16 = 60000;
  const int32_t i32 = -70000; const uint32_t u32 = 4000000000u; const int64_t i64 = -5000000000; const uint64_t u64 = ~0ull;
  long l = -9; unsigned long ul = 9; long long ll = -10; unsigned long long ull = 10; size_t z = 77;
  char c = 'x'; bool b = true; float f = 0.1f; double d = 0.1; long double ld = 0.5L;
  char array[16] = "array"; char* p = array; const char* cp = "const"; std::string s = "string"; std::string_view sv = "view";
  const std::string cs = "const string"; std::atomic<int> at{12}; void* vp = nullptr; const void* cvp = nullptr;
  std::vector<int> v{1, 2, 3}; Big big{{1, 2, 3, 4, 5}}; Moved moved(8); Order order{0x01020304};
  REXLOG_INFO("a text as it is: {} {{}} %d");
  REXLOG_INFO(cp);
  REXLOG_INFO(s);
  REXLOG_INFO(sv);
  REXLOG_INFO(i32);
  REXLOG_INFO(d);
  REXLOG_WARN("{} {} {} {}", i8, u8, i16, u16);
  REXLOG_WARN("{:X} {:x} {:#x} {:08X}", i8, u8, i16, u16);
  REXLOG_ERROR("{} {} {} {}", i32, u32, i64, u64);
  REXLOG_ERROR("{:X} {:X} {:016X} {:+}", i32, u32, u64, i64);
  REXCPU_INFO("{} {} {} {} {}", l, ul, ll, ull, z);
  REXAPU_INFO("{} {:d} {} {:d} {:x}", c, c, b, b, c);
  REXGPU_INFO("{} {} {} {:.3f} {:e} {:g}", f, d, ld, f, d, d);
  REXKRNL_INFO("{} {} {} {} {} {}", array, p, cp, s, sv, cs);
  REXSYS_INFO("[{:>8}] [{:<8}] [{:^8}] [{:.2}] [{:*^9}] [{:.3}]", array, p, cp, s, sv, cs);
  REXFS_INFO("{} {} {}", vp, cvp, static_cast<const void*>(nullptr));
  REXLOG_INFO("{} {}", at.load(), Colour::kRed);
  REXLOG_INFO("{} {} {}", big, moved, order);
  REXLOG_INFO("{}", fmt::join(v, ", "));
  REXLOG_INFO("{} {}", v, std::string("made here"));
  REXLOG_INFO("{:>{}} {:.{}f}", i32, 12, d, u8 / 50);
  REXLOG_INFO("{1} {0} {1}", s, i32);
  REXLOG_INFO("{a} {b}", fmt::arg("b", 1), fmt::arg("a", "one"));
  REXLOG_INFO(fmt::runtime(std::string("run time {} {}")), 1, "two");
  REXLOG_INFO(fmt::runtime("{:d}"), "a wrong run-time format");
  REXLOG_INFO("{}", std::filesystem::path("a/b.txt").generic_string());
  REXLOG_INFO("{}", Bad{});
  REXLOG_CRITICAL("last {}", 1);
  REXLOG_INFO("{} {} {} {} {} {} {} {} {} {} {} {} {} {} {} {} {}", 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, s);
  [&](auto x) { REXLOG_INFO("in a lambda {}", x); }(i64);
}

int main() {
  std::printf("before main, worked out: %d\n", g_worked_out);
  rex::LogConfig config;
  config.default_level = spdlog::level::info;
  config.log_to_console = false;
  config.extra_sinks.push_back(std::make_shared<Print>());
  config.category_levels["apu"] = spdlog::level::err;
  rex::InitLogging(config);
  spdlog::set_error_handler([](const std::string& what) {
    const size_t dir = what.find_last_of("/\\"), open = what.rfind(" [");
    std::printf("error handler: %s\n", (dir == std::string::npos ? what : what.substr(0, open + 2) + what.substr(dir + 1)).c_str());
  });
  Shapes();
  const auto levels = [&](const char* what) {
    const int before = g_worked_out;
    REXLOG_DEBUG("core debug {}", Work(1));
    REXLOG_INFO("core info {}", Work(1));
    REXAPU_WARN("apu warn {}", Work(1));
    REXAPU_ERROR("apu error {}", Work(1));
    REXLOG_CAT_TRACE(Other(), "other trace {}", Work(1));
    REXLOG_CAT_INFO(Other(), "other info {}", Work(1));
    std::printf("%s: %d worked out\n", what, g_worked_out - before);
  };
  levels("as set up");
  rex::SetCategoryLevel(rex::log::core(), spdlog::level::debug);
  levels("core debug");
  rex::SetAllLevels(spdlog::level::off);
  levels("off");
  rex::SetAllLevels(spdlog::level::trace);
  levels("trace");
  const rex::LogCategoryId child = rex::RegisterLogSubcategory("child", rex::log::gpu());
  REXLOG_CAT_INFO(child, "the child {}", Work(1));
  rex::SetRootLevel(rex::log::gpu(), spdlog::level::err);
  REXLOG_CAT_INFO(child, "the child {}", Work(1));
  REXLOG_CAT_ERROR(child, "the child {}", Work(1));
  config.default_level = spdlog::level::warn;
  config.category_levels.clear();
  rex::InitLogging(config);  // a second time: the levels only
  levels("warn");
  rex::LogCategoryId last{0};
  for (int i = 0; i < 60; ++i) last = rex::RegisterLogCategory(fmt::format("many{}", i).c_str());
  REXLOG_CAT_INFO(last, "past the bytes {}", Work(1));
  REXLOG_CAT_WARN(last, "past the bytes {}", Work(1));
  std::printf("found %d %d, the same number twice %d\n", rex::FindCategory("krnl").has_value(), rex::FindCategory("none").has_value(),
              rex::RegisterLogCategory("fs") == rex::log::fs());
  const int before = g_worked_out;
  rex::ShutdownLogging();
  REXLOG_ERROR("nobody hears this {}", Work(1));
  REXLOG_CAT_ERROR(last, "nor this");
  std::printf("after the end: %d worked out\n", g_worked_out - before);
}
