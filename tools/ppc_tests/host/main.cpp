// Port 1151 (2026-12-26): the PowerPC instruction tests as a PC program (build_ppc_tests.py --host), so that a change of
// the code generator or of the instruction helpers (sdk/include/rex/ppc) can be checked in a minute without a console.
// The Switch homebrew (nro/) stays the last word: here the generated code is x64's, or, with --neon, the AArch64 branches
// of the helpers through simde's NEON (host/neon_forms.h).
//
//   renut_ppc_tests <folder with tests.bin, names.txt, known.txt> [log file]      exit code 1 when a test failed
#include <cstdio>
#include <cstdlib>
#include <string>
#include <vector>

#include "../run_tests.h"

#if defined(__x86_64__) || defined(_M_X64)
#include <xmmintrin.h>
static void ResetHostFp() { _mm_setcsr(0x1F80); }  // all exceptions masked, to nearest, denormals kept
#else
#include <cfenv>
static void ResetHostFp() { std::fesetenv(FE_DFL_ENV); }
#endif

int main(int argc, char** argv) {
  if (argc < 2) {
    printf("usage: renut_ppc_tests <folder with tests.bin, names.txt, known.txt> [log file]\n");
    return 2;
  }
  const std::string dir = std::string(argv[1]) + "/";
  std::vector<uint8_t> data;
  const std::vector<std::string> names = ppctests::ReadLines((dir + "names.txt").c_str());
  if (!ppctests::ReadFile((dir + "tests.bin").c_str(), data) || names.empty()) {
    printf("%stests.bin or names.txt missing\n", dir.c_str());
    return 2;
  }
  // The generated code takes for granted that the memory's base is a multiple of 32 (REX_FUNC_PROLOGUE).
  std::vector<uint8_t> memory(ppctests::kWindow + 0x10000);
  uint8_t* window = reinterpret_cast<uint8_t*>((reinterpret_cast<uintptr_t>(memory.data()) + 0xFFFF) & ~uintptr_t(0xFFFF));
  FILE* log = argc > 2 ? fopen(argv[2], "w") : nullptr;
  if (log)
    fprintf(log, "renut-ultimate PowerPC instruction tests on the PC: failures (FAIL name: register = got, want expected)\n\n");
  const ppctests::Counts counts = ppctests::RunTests(data, names, ppctests::ReadKnown((dir + "known.txt").c_str()), window,
                                                     log, 40, ResetHostFp, [](int run) { printf("  %d tests...\n", run); });
  ppctests::Report(counts, log);
  if (log) {
    fclose(log);
    printf("Failures: %s\n", argv[2]);
  }
  return counts.failed ? 1 : 0;
}
