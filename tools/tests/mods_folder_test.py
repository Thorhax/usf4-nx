"""Port 1950 (2026-12-28): the mods folder on real folders. The real sources (mods.cpp, the host folder's device, entries, files and index, the
virtual file system) with settings, log and codecs replaced by a few lines, on a game folder, a title update and a mods folder made here:
what the game reads, sees in a listing and in a size, with one mod, two for one file, new files and folders, packed ones, a changed
program; the saved index holds the game's own files alone; without the folder, and in a folder the game may write to, nothing changes.
Afterwards the game's folder is byte for byte what it was.

  python tools/tests/mods_folder_test.py
"""
import hashlib, os, pathlib, shutil, subprocess, sys, tempfile

ROOT = pathlib.Path(__file__).resolve().parents[2]
CVAR = r"""#pragma once
#include <cstdint>
#include <functional>
#include <string>
#include <string_view>
#include <vector>
namespace rex::cvar {
enum class Lifecycle { kInitOnly, kHotReload, kRequiresRestart };
struct Key {
  Key lifecycle(Lifecycle) const { return {}; }
  Key range(double, double) const { return {}; }
  Key allowed(std::vector<std::string>) const { return {}; }
};
}
#define REXCVAR_KEY_(type, name, value) type FLAGS_##name = value; [[maybe_unused]] static const ::rex::cvar::Key key_##name = ::rex::cvar::Key{}
#define REXCVAR_DEFINE_BOOL(name, value, group, text) REXCVAR_KEY_(bool, name, value)
#define REXCVAR_DEFINE_INT32(name, value, group, text) REXCVAR_KEY_(int32_t, name, value)
#define REXCVAR_DEFINE_STRING(name, value, group, text) REXCVAR_KEY_(std::string, name, value)
#define REXCVAR_DECLARE(type, name) extern type FLAGS_##name
#define REXCVAR_GET(name) FLAGS_##name
"""
LOGGING = r"""#pragma once
#include <string>
#include <fmt/format.h>
void TestLog(char level, std::string line);
#define TEST_LOG_(level, ...) TestLog(level, fmt::format(__VA_ARGS__))
#define REXFS_TRACE(...) ((void)0)
#define REXFS_DEBUG(...) ((void)0)
#define REXFS_INFO(...) TEST_LOG_('I', __VA_ARGS__)
#define REXFS_WARN(...) TEST_LOG_('W', __VA_ARGS__)
#define REXFS_ERROR(...) TEST_LOG_('E', __VA_ARGS__)
#define REXLOG_INFO REXFS_INFO
#define REXLOG_WARN REXFS_WARN
#define REXLOG_ERROR REXFS_ERROR
namespace spdlog::level { enum level_enum { trace, debug }; }
namespace rex::log { inline int fs() { return 0; } }
namespace rex {
struct TestLogger { bool should_log(spdlog::level::level_enum) const { return false; } };
inline const TestLogger* GetLoggerRaw(int) { return nullptr; }
}
"""
MAIN = r"""
#include <chrono>
#include <cstdio>
#include <cstring>
#include <fstream>
#include <iterator>
#include <span>
#include <string>
#include <vector>
#include <rex/cvar.h>
#include <rex/filesystem/devices/host_path_device.h>
#include <rex/filesystem/devices/host_path_entry.h>
#include <rex/filesystem/file.h>
#include <rex/filesystem/lz4_blocks.h>
#include <rex/filesystem/mods.h>
#include <rex/filesystem/opus_pcm.h>
#include <rex/filesystem/read_filter.h>
#include <rex/filesystem/sfd_hevc.h>
#include <rex/filesystem/vfs.h>
#include <rex/filesystem/xmo.h>
#include <rex/memory/mapped_memory.h>
#include <rex/thread.h>
#include "../../sdk/src/filesystem/devices/startup_trace.h"

namespace fs = std::filesystem;
using namespace rex::filesystem;
using rex::X_STATUS;
REXCVAR_DECLARE(std::string, mods_off);
static std::vector<std::string> g_log;
void TestLog(char level, std::string line) { g_log.push_back(std::string(1, level) + " " + line); }
static bool Logged(const char* part) {
  for (const auto& l : g_log) if (l.find(part) != std::string::npos) return true;
  return false;
}

// The codecs: a packed file here is "LZ4B" and the file itself.
namespace rex::filesystem {
static std::string Text(const fs::path& p) {
  std::ifstream in(p, std::ios::binary);
  return {std::istreambuf_iterator<char>(in), std::istreambuf_iterator<char>()};
}
bool ReadLz4BlocksSize(const fs::path& p, uint64_t* size) {
  const std::string t = Text(p);
  if (!t.starts_with("LZ4B")) return false;
  *size = t.size() - 4;
  return true;
}
struct Unpacked final : FileHandle {
  explicit Unpacked(std::string t) : FileHandle({}), text(std::move(t)) {}
  std::string text;
  bool Read(size_t at, void* to, size_t want, size_t* got) override {
    *got = at < text.size() ? std::min(want, text.size() - at) : 0;
    std::memcpy(to, text.data() + at, *got);
    return *got != 0;
  }
  bool Write(size_t, const void*, size_t, size_t*) override { return false; }
  bool SetLength(size_t) override { return false; }
  void Flush() override {}
};
std::unique_ptr<FileHandle> OpenLz4Blocks(std::unique_ptr<FileHandle> h) {
  std::string t(1 << 16, '\0');
  size_t got = 0;
  h->Read(0, t.data(), t.size(), &got);
  t.resize(got);
  return t.starts_with("LZ4B") ? std::make_unique<Unpacked>(t.substr(4)) : nullptr;
}
static bool Ends(std::string_view name, std::string_view suffix) { return name.size() > suffix.size() && name.ends_with(suffix); }
bool HasLz4BlocksSuffix(std::string_view name) { return Ends(name, ".lz4b"); }
bool HasOpusPcmSuffix(std::string_view name) { return Ends(name, ".opcm"); }
bool HasXmoSuffix(std::string_view name) { return Ends(name, ".xmo"); }
bool HasXmopSuffix(std::string_view name) { return Ends(name, ".xmop"); }
bool HasSfdHevcSuffix(std::string_view name) { return Ends(name, ".hevc"); }
bool ReadXmoSize(const fs::path&, uint64_t*) { return false; }
bool ReadXmopSize(const fs::path&, uint64_t*) { return false; }
bool ReadOpusPcmSize(const fs::path&, uint64_t*) { return false; }
bool ReadSfdHevcSize(const fs::path&, uint64_t*) { return false; }
std::unique_ptr<FileHandle> OpenXmo(std::unique_ptr<FileHandle>) { return nullptr; }
std::unique_ptr<FileHandle> OpenXmop(std::unique_ptr<FileHandle>) { return nullptr; }
std::unique_ptr<FileHandle> OpenOpusPcm(std::unique_ptr<FileHandle>) { return nullptr; }
std::unique_ptr<FileHandle> OpenSfdHevc(std::unique_ptr<FileHandle>) { return nullptr; }
namespace startup_trace {
static int g_mounts = 0;
void OnMount(HostPathDevice*) { ++g_mounts; }
uint32_t OnOpen(HostPathDevice*, const std::string&) { return 0; }
bool OnRead(uint32_t, uint64_t, std::span<uint8_t>, size_t*) { return false; }
std::unique_ptr<FileHandle> TakePreopened(HostPathDevice*, const std::string&) { return nullptr; }
bool VerifyEnabled() { return false; }
void ReportVerify(uint32_t, uint64_t, size_t, bool) {}
}  // namespace startup_trace
}  // namespace rex::filesystem
// Not reached here: a file mapped into memory, the thread that reads ahead.
namespace rex::memory {
std::unique_ptr<MappedMemory> MappedMemory::Open(const fs::path&, Mode, size_t, size_t) { return nullptr; }
}
namespace rex::thread {
std::unique_ptr<Thread> Thread::Create(CreationParameters, std::function<void()>) { return nullptr; }
}
static int wrong = 0;
static void Is(const std::string& what, const std::string& got, const std::string& want) {
  if (got != want) ++wrong, std::printf("WRONG %s: '%s', not '%s'\n", what.c_str(), got.c_str(), want.c_str());
}
static void Yes(const char* what, bool ok) {
  if (!ok) ++wrong, std::printf("WRONG %s\n", what);
}
static void Put(const fs::path& p, const std::string& t) {
  fs::create_directories(p.parent_path());
  std::ofstream(p, std::ios::binary) << t;
}

struct Game {  // as Runtime::SetupVfs mounts it
  VirtualFileSystem vfs;
  HostPathDevice* device = nullptr;
  std::unique_ptr<mods::ModSet> mods;
  Game(const fs::path& at, bool read_only = true) {
    g_log.clear();
    startup_trace::g_mounts = 0;
    mods = mods::ModSet::Find(at / "mods");
    Mount("\\Device\\Harddisk0\\Partition1", at / "game", "game:", read_only, false);
    if (fs::exists(at / "update")) Mount("\\Device\\Harddisk0\\PartitionUpdate", at / "update", "update:", true, true);
    if (mods) mods->Report();
  }
  void Mount(const char* mount, const fs::path& root, const char* link, bool read_only, bool update) {
    auto made = std::make_unique<HostPathDevice>(mount, root, read_only);
    made->UseMods(mods.get(), update);
    Yes("mounted", made->Initialize());
    if (!update) device = made.get();
    vfs.RegisterDevice(std::move(made));
    vfs.RegisterSymbolicLink(link, mount);
  }
  std::string Read(const char* path) {
    File* file = nullptr;
    FileAction action;
    if (vfs.OpenFile(nullptr, path, FileDisposition::kOpen, FileAccess::kGenericRead, false, true, &file, &action) != X_STATUS_SUCCESS) return "(none)";
    std::string t(1 << 16, '\0');
    size_t got = 0;
    file->ReadSync(std::span<uint8_t>(reinterpret_cast<uint8_t*>(t.data()), t.size()), 0, &got);
    t.resize(got);
    Is(std::string("the size of ") + path, std::to_string(vfs.ResolvePath(path)->size()), std::to_string(t.size()));
    file->Destroy();
    return t;
  }
  std::string List(const char* path) {
    std::string names;
    Entry* const folder = vfs.ResolvePath(path);
    for (const auto& child : folder->children()) names += (names.empty() ? "" : " ") + child->name() + ":" + std::to_string(child->size());
    return names;
  }
};

int main(int, char** v) {
  const fs::path at = v[1], game = at / "game", mod = at / "mods";
  Put(game / "default.xex", "program");
  Put(game / "readme.dat", "readme");
  Put(game / "media/cars/a.bin", "car a");
  Put(game / "media/cars/b.bin", "car b");
  Put(game / "media/cars/Big.pak", "big");
  Put(game / "media/tracks/a.bin", "track a");
  Put(game / "packed/c.bin.lz4b", "LZ4Bpacked c");
  Put(game / "packed/d.bin.lz4b", "LZ4Bpacked d");

  const auto plain = [&](Game& g, const char* when) {
    Is(when, g.Read("game:\\media\\cars\\a.bin") + g.Read("game:\\readme.dat") + g.Read("game:\\packed\\c.bin"), "car areadmepacked c");
    Is(when, g.List("game:\\media\\cars"), "a.bin:5 b.bin:5 Big.pak:3");
    Yes("the reads of the start as before", startup_trace::g_mounts == 1 && !g.mods);
  };
  { Game g(at); plain(g, "no mods folder"); }
  fs::create_directories(mod);
  { Game g(at); plain(g, "an empty mods folder"); Yes("nothing written", fs::is_empty(mod)); }
  Yes("the index is in use", Logged("index ") && Logged("validated"));
  Put(mod / "readme.txt", "how to");
  { Game g(at); plain(g, "no mod in it"); }

  Put(mod / "10 last/media/cars/a.bin", "a of 10");
  Put(mod / "2 first/Files/MEDIA/Cars/A.BIN", "a of 2, longer");
  Put(mod / "2 first/media/cars/new.bin", "new");
  Put(mod / "2 first/media/boats/x/y.bin", "boat");
  Put(mod / "2 first/loose/b.bin", "b by name");
  Put(mod / "2 first/a.bin", "which a?");
  Put(mod / "2 first/default.xex", "other program");
  Put(mod / "2 first/how to.txt", "text");
  Put(mod / "2 first/nothing.bin", "nothing");
  Put(mod / "2 first/media/cars/._new.bin", "litter");
  Put(mod / "3 packed/packed/c.bin", "plain c");
  Put(mod / "3 packed/media/cars/Big.pak.lz4b", "LZ4Bpacked big");
  Put(mod / "3 packed/packed/d.bin.lz4b", "no such packing");
  Put(mod / "4 two/media/tracks/a.bin", "track of 4");
  Put(mod / "4 two/Other version/media/tracks/a.bin", "other track of 4");
  Put(mod / "5.off/readme.dat", "off");
  Put(mod / "Not This/readme.dat", "off too");
  Put(mod / "later.zip", "zip");
  FLAGS_mods_off = "not this | something";
  for (int run = 0; run < 2; ++run) {  // (the second one from the index)
    Game g(at);
    Is("two mods, the later one", g.Read("game:\\media\\cars\\a.bin"), "a of 10");
    Is("a loose file by its name", g.Read("game:\\media\\cars\\b.bin"), "b by name");
    Is("a new file", g.Read("game:\\media\\cars\\new.bin"), "new");
    Is("a new folder", g.Read("game:\\MEDIA\\boats\\X\\y.bin"), "boat");
    Is("not there", g.Read("game:\\media\\boats\\z.bin") + g.Read("game:\\nothing.bin"), "(none)(none)");
    Is("a plain file for a packed one", g.Read("game:\\packed\\c.bin"), "plain c");
    Is("a packed file for a plain one", g.Read("game:\\media\\cars\\Big.pak"), "packed big");
    Is("a packed file that is none", g.Read("game:\\packed\\d.bin"), "packed d");
    Is("the fuller path of one mod", g.Read("game:\\media\\tracks\\a.bin"), "track of 4");
    Is("the program", g.Read("game:\\default.xex"), "program");
    Is("switched off", g.Read("game:\\readme.dat"), "readme");
    Is("the listing", g.List("game:\\media\\cars"), "a.bin:7 b.bin:9 Big.pak:10 new.bin:3");
    Is("the new folder's", g.List("game:\\media") + " / " + g.List("game:\\media\\boats\\x"), "cars:0 tracks:0 boats:0 / y.bin:4");
    Entry* const a = g.vfs.ResolvePath("game:\\media\\cars\\a.bin");
    Is("its path is the game's", a->absolute_path(), "\\Device\\Harddisk0\\Partition1\\media\\cars\\a.bin");
    Yes("its times are the file's", a->write_timestamp() != 0);
    File* file = nullptr;
    Yes("no writing", a->Open(FileAccess::kFileWriteData, &file) != X_STATUS_SUCCESS && !file && !a->Delete());
    Yes("no reads made ahead", startup_trace::g_mounts == 0);
    Yes("from the index", Logged("validated") && !Logged("full scan"));
    for (const char* part : {"W mods: 2 first: default.xex: not used: the game's program", "W mods: 2 first: a.bin: the game has 2 files of this name",
                             "W mods: 2 first: nothing.bin: the game has no such file", "W mods: later.zip: still packed", "I mods: 5.off: switched off",
                             "I mods: Not This: switched off", "W mods: 4 two: Other version/media/tracks/a.bin is not used: media/tracks/a.bin is",
                             "W mods: 3 packed: packed/d.bin could not be put in place of packed\\d.bin",
                             "I mods: 2 first: 2 replaced, 2 added, 1 of them replaced again by a mod further down, 1 not used",
                             "I mods: 10 last: 1 replaced, 0 added"})
      Yes(part, Logged(part));
    Yes("texts are no reason for a warning", !Logged("how to.txt"));
    const std::string report = Text(mod / "mods.log");
    Yes("mods.log", report.find("+ media\\cars\\new.bin <- media/cars/new.bin") != std::string::npos && report.find("later.zip: not used") != std::string::npos);
  }

  // The title update: replaced there too, nothing added.
  Put(at / "update/media/cars/a.bin", "a of the update");
  Put(at / "update/patch.bin", "patch");
  Put(at / "update/media/tracks/a.bin", "track of the update");
  Put(mod / "10 last/patch.bin", "patch of 10");
  {
    Game g(at);
    Is("the update's", g.Read("update:\\media\\cars\\a.bin") + g.Read("game:\\media\\cars\\a.bin") + g.Read("update:\\patch.bin"), "a of 10a of 10patch of 10");
    Is("nothing new in it", g.List("update:\\media\\cars") + " " + g.List("update:\\"), "a.bin:7 media:0 patch.bin:11");
    Yes("said", Logged("I mods: 10 last: 1 replaced, 0 added, 2 in the title update"));
    int twice = 0;
    for (const auto& a : g_log)
      for (const auto& b : g_log) twice += &a != &b && a == b;
    Yes("each thing once", twice == 0);
    Yes("no reads made ahead", startup_trace::g_mounts == 0);
  }
  fs::remove_all(at / "update");

  // The app's own copy of a file (SetHostFileOverride) gives way to the player's mod, and is there without it.
  Put(at / "own/b.bin", "the app's b");
  SetHostFileOverride("/media/cars/b.bin", at / "own/b.bin");
  Put(mod / "10 last/media/cars/b.bin", "b of 10");
  { Game g(at); Is("a mod before the app's own", g.Read("game:\\media\\cars\\b.bin"), "b of 10"); }

  // A port's hook: a file of its own in place, and the paths it is told.
  static std::string told;
  static fs::path made;
  made = at / "own/index.tmp";
  Put(made, "index made again");
  mods::SetPlacedHook([](HostPathDevice& device, const std::vector<std::string>& placed) {
    for (const auto& p : placed) told += p + " ";
    Yes("the hook's file", mods::PutFile(device, "readme.dat", made) && !mods::PutFile(device, "media\\cars", made) &&
                               !mods::PutFile(device, "default.xex", made) && !mods::PutFile(device, "x.dat", made.parent_path() / "no") &&
                               !mods::PutFile(device, "x.dat", made.parent_path()));
  });
  { Game g(at); Is("the hook's file", g.Read("game:\\readme.dat"), "index made again"); }
  Yes("the hook's paths", told.find("media\\boats\\x\\y.bin ") != std::string::npos && told.find("MEDIA\\Cars\\A.BIN ") != std::string::npos);
  mods::SetPlacedHook(nullptr);

  // A folder the game may write to: its own files.
  {
    Game g(at, false);
    Is("a folder it may write to", g.Read("game:\\media\\cars\\a.bin"), "car a");
    Yes("said so", Logged("allow_game_relative_writes"));
  }
  // The report is written when it changes only.
  { Game g(at); }
  const auto time = fs::last_write_time(mod / "mods.log") - std::chrono::hours(1);
  fs::last_write_time(mod / "mods.log", time);
  { Game g(at); }
  Yes("mods.log left alone", fs::last_write_time(mod / "mods.log") == time);
  fs::remove_all(mod);
  { Game g(at); Is("without them again", g.Read("game:\\media\\cars\\a.bin") + g.Read("game:\\media\\cars\\new.bin"), "car a(none)"); }

  // Many: a thousand files in one folder, half of them of a mod's.
  for (int i = 0; i < 1000; ++i) Put(game / ("many/f" + std::to_string(i) + ".bin"), "g");
  for (int i = 0; i < 1000; i += 2) Put(mod / ("m/many/F" + std::to_string(i) + ".bin"), "mod" + std::to_string(i));
  {
    Game g(at);
    bool ok = true;
    for (int i = 0; i < 1000; ++i) ok &= g.Read(("game:\\many\\f" + std::to_string(i) + ".bin").c_str()) == (i % 2 ? "g" : "mod" + std::to_string(i));
    Yes("many files", ok && g.vfs.ResolvePath("game:\\many")->child_count() == 1000);
  }
  std::printf("mods_folder_test: %s\n", wrong ? "FAILED" : "ok");
  return wrong != 0;
}
"""
UNITS = ['filesystem/mods.cpp', 'filesystem/device.cpp', 'filesystem/entry.cpp', 'filesystem/virtual_file_system.cpp', 'filesystem/read_filter.cpp',
         'filesystem/devices/host_path_device.cpp', 'filesystem/devices/host_path_entry.cpp', 'filesystem/devices/host_path_file.cpp',
         'filesystem/devices/host_path_index.cpp', 'core/filesystem.cpp', 'core/filesystem_win.cpp',
         'core/filesystem_wildcard.cpp', 'core/string_buffer.cpp', 'core/mutex.cpp', 'core/utf8.cpp']


def digest(folder):
    h = hashlib.sha256()
    for at, folders, files in os.walk(folder):
        folders.sort()
        for f in sorted(files):
            p = os.path.join(at, f)
            h.update(os.path.relpath(p, folder).encode() + open(p, 'rb').read())
    return h.hexdigest()


def main():
    if os.name != 'nt':
        print('mods_folder_test: skipped (its file system is filesystem_win.cpp)')
        return 0
    runtime = (ROOT / 'sdk/src/system/runtime.cpp').read_text(encoding='utf-8')
    setup = runtime[runtime.index('bool Runtime::SetupVfs()'):runtime.index('Runtime::LoadXexImage(')]
    assert setup.index('FindMods()') < setup.index('mods.get(), false)') < setup.index('mods.get(), true)') < setup.index('mods->Report()')
    find = runtime[runtime.index('FindMods() {'):runtime.index('bool Runtime::SetupVfs()')]
    assert find.index('PathFrom(rex::filesystem::GetExecutableFolder(), folder)') < find.index('ModSet::Find(folder)') < find.index('SetReadOnlyGameRoot(folder)')
    env = dict(os.environ, PATH='C:/devkitPro/msys2/clang64/bin' + os.pathsep + os.environ['PATH'])
    with tempfile.TemporaryDirectory() as t:
        t = pathlib.Path(t)
        (t / 'stub/rex').mkdir(parents=True)
        (t / 'stub/rex/cvar.h').write_text(CVAR)
        (t / 'stub/rex/logging.h').write_text(LOGGING)
        (t / 'main.cpp').write_text(MAIN.replace('../../sdk', (ROOT / 'sdk').as_posix()), encoding='utf-8')
        third = ROOT / 'sdk/thirdparty'
        r = subprocess.run([shutil.which('clang++', path=env['PATH']) or 'clang++', '-std=c++23', '-O1', '-static', '-fno-char8_t', '-DFMT_HEADER_ONLY', '-I', str(t / 'stub'), '-I', str(ROOT / 'sdk/include'),
                            '-I', str(third / 'fmt/include'), '-I', str(third / 'utfcpp/source'), '-I', str(third / 'simde'), str(t / 'main.cpp')]
                           + [str(ROOT / 'sdk/src' / u) for u in UNITS] + ['-o', str(t / 't.exe'), '-lshell32', '-lole32', '-luuid', '-lsynchronization'],
                           env=env, capture_output=True, text=True)
        if r.returncode:
            print(r.stdout[-3000:] + r.stderr[-6000:])
            return 1
        (t / 'run').mkdir()
        r = subprocess.run([str(t / 't.exe'), str(t / 'run')], env=env, capture_output=True, text=True)
        print((r.stdout + r.stderr).strip())
        return r.returncode


if __name__ == '__main__':
    sys.exit(main())
