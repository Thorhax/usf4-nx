// Port 2072: whole paths, devices and paths beside the program (sdk/include/rex/filesystem/device_path_rule.h).
//   clang++ -std=c++20 -O2 -I sdk/include tools/tests/device_path_test.cpp && ./a.exe
#include <cstdio>
#include <string>

#include <rex/filesystem/device_path_rule.h>

using namespace rex::filesystem;

static_assert(DeviceNameLength("sdmc:/dlc") == 4 && DeviceNameLength("romfs:/") == 5 && DeviceNameLength("usbhs0:/x") == 6);
static_assert(DeviceNameLength("C:/dlc") == 0 && DeviceNameLength("dlc") == 0 && DeviceNameLength("/dlc") == 0);
static_assert(DeviceNameLength("") == 0 && DeviceNameLength("sdmc:") == 0 && DeviceNameLength("sdmc:x") == 0);
static_assert(DeviceNameLength("a/sdmc:/x") == 0 && DeviceNameLength(":/x") == 0 && DeviceNameLength("sd mc:/x") == 0);
static_assert(WithoutCard("sdmc:/a/b") == "/a/b" && WithoutCard("sdmc:/") == "/" && WithoutCard("/a") == "/a");
static_assert(WithoutCard("romfs:/a") == "romfs:/a" && WithoutCard("save:/a") == "save:/a" && WithoutCard("sdmc2:/a") == "sdmc2:/a");

static int failed = 0;
static void Is(const char* folder, const char* path, bool devices, const char* want) {
  const std::string got = PathFrom(folder, path, devices).generic_string();
  if (got != want) {
    std::printf("FAILED: %s below %s: %s, not %s\n", path, folder, got.c_str(), want);
    ++failed;
  }
}

int main() {
  Is("/switch/game", "sdmc:/dlc", true, "/dlc");
  Is("/switch/game", "sdmc:/", true, "/");
  Is("/switch/game", "romfs:/packs", true, "romfs:/packs");
  Is("/switch/game", "dlc", true, "/switch/game/dlc");
  Is("/switch/game", "packs/hd", true, "/switch/game/packs/hd");
  Is("/switch/game", "sdmc:", true, "/switch/game/sdmc:");
  Is("C:/game", "dlc", false, "C:/game/dlc");
#ifdef _WIN32
  Is("C:/game", "D:/dlc", false, "D:/dlc");
  Is("C:/game", "D:/dlc", true, "D:/dlc");  // (a drive is no device)
#else
  Is("/game", "/dlc", false, "/dlc");
  Is("/switch/game", "/dlc", true, "/dlc");
#endif
  if (!failed) std::printf("device_path_test: all passed\n");
  return failed != 0;
}
