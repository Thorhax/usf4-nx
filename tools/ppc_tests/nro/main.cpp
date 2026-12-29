// tw2de_nx (2026-11-01): the PowerPC instruction tests on the Switch.
//
// Xenia's instruction tests (src/xenia/cpu/ppc/testing: inputs, one instruction or a few, the results the Xbox 360
// gives), turned into code by this SDK's code generator (rexglue recompile-tests, with the project's code generator
// options) and built with devkitA64 and the Switch build's flags: what the game's code is, instruction by
// instruction, on the console. tools/ppc_tests/build_ppc_tests.py builds it.
//
// romfs:/tests.bin: per test the function's index, then its operations (set a register / memory, check one);
// romfs:/names.txt: the names; romfs:/known.txt: "name<TAB>why" for the cases whose expectation is not the
// hardware's (see build_ppc_tests.py). The results: on screen, and every failure in
// renut_ppc_tests.txt next to the NRO (renut-ultimate, port 147: the folder the homebrew menu started it from).
#include <switch.h>

#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <string>
#include <vector>

#include "../run_tests.h"

namespace {
void ResetHostFp() {
  uint64_t z = 0;
  __asm__ volatile("msr fpcr, %0" ::"r"(z));
  __asm__ volatile("msr fpsr, %0" ::"r"(z));
}

void WaitForPlus(PadState& pad) {
  printf("\nPress + to exit.\n");
  consoleUpdate(nullptr);
  while (appletMainLoop()) {
    padUpdate(&pad);
    if (padGetButtonsDown(&pad) & HidNpadButton_Plus)
      break;
    svcSleepThread(16'000'000);
  }
}
}  // namespace

int main(int argc, char** argv) {
  consoleInit(nullptr);
  padConfigureInput(1, HidNpadStyleSet_NpadStandard);
  PadState pad;
  padInitializeDefault(&pad);
  printf("renut-ultimate: PowerPC instruction tests (Xenia's, recorded on the Xbox 360)\n\n");
  consoleUpdate(nullptr);

  if (R_FAILED(romfsInit())) {
    printf("romfs: not found\n");
    WaitForPlus(pad);
    consoleExit(nullptr);
    return 1;
  }
  std::vector<uint8_t> data;
  const std::vector<std::string> names = ppctests::ReadLines("romfs:/names.txt");
  if (!ppctests::ReadFile("romfs:/tests.bin", data) || names.empty()) {
    printf("romfs:/tests.bin or names.txt missing\n");
    WaitForPlus(pad);
    consoleExit(nullptr);
    return 1;
  }

  uint8_t* window = static_cast<uint8_t*>(aligned_alloc(0x10000, ppctests::kWindow));
  if (!window) {
    printf("no memory for the guest window\n");
    WaitForPlus(pad);
    consoleExit(nullptr);
    return 1;
  }
  memset(window, 0, ppctests::kWindow);

  // renut-ultimate (port 147): next to the NRO (argv[0], the path the homebrew menu gives), else sdmc:/switch/.
  std::string log_path = "sdmc:/switch/renut_ppc_tests.txt";
  if (argc > 0 && argv[0] && std::strncmp(argv[0], "sdmc:/", 6) == 0) {
    std::string self = argv[0];
    const size_t slash = self.find_last_of('/');
    if (slash != std::string::npos)
      log_path = self.substr(0, slash + 1) + "renut_ppc_tests.txt";
  }
  FILE* log = fopen(log_path.c_str(), "w");
  if (log)
    fprintf(log, "renut-ultimate PowerPC instruction tests: failures (FAIL name: register = got, want expected)\n\n");

  const ppctests::Counts counts =
      ppctests::RunTests(data, names, ppctests::ReadKnown("romfs:/known.txt"), window, log, 12, ResetHostFp, [](int run) {
        printf("  %d tests...\n", run);
        consoleUpdate(nullptr);
      });
  ppctests::Report(counts, log);
  if (log) {
    fclose(log);
    printf("Failures: %s\n", log_path.c_str());
  }
  free(window);
  romfsExit();
  WaitForPlus(pad);
  consoleExit(nullptr);
  return counts.failed ? 1 : 0;
}
