// renut-ultimate (2026-12-12): the BOLT-on-Switch probe (docs/bolt-switch.md, "The probe"). A small libnx program with
// branches, a loop and indirect calls, linked with the RENUT_SWITCH_BOLT layout, so the whole chain (llvm-bolt,
// bolt_nro.py, the runtime, the dump, counters_to_fdata, the optimised build) can be checked in seconds before the
// game. It holds the same renut_bolt_info block and writes the same dump as app/src/renut_bolt.cpp, in C.
// Output beside the NRO's folder sdmc:/switch/bolt-probe/: probe.log (BOOT=OK, the results) and counters_1.bin.
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <sys/stat.h>
#include <switch.h>

struct RenutBoltInfo {
  char magic[8];
  uint64_t version, self, counters, num_counters, ind_call_ptr, ind_tailcall_ptr, ind_call_handler,
      ind_tailcall_handler, ind_table, ind_slots, ind_dropped, num_ind_calls, num_ind_targets, num_funcs;
  uint8_t elf_id[32];
  uint8_t reserved[8];
};
_Static_assert(sizeof(struct RenutBoltInfo) == 160, "bolt_nro.py's INFO_SIZE");

__attribute__((used, aligned(64))) volatile struct RenutBoltInfo renut_bolt_info = {
    {'R', 'N', 'B', 'O', 'L', 'T', 'I', '0'}, 1, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, {0}, {0}};

typedef struct {
  uint64_t target;
  uint32_t site;
  uint32_t state;
  uint64_t count;
} IndSlot;

static FILE *g_log;

// Work with branches the profile should see: a hot path and a cold one, a loop, a switch, indirect calls.
__attribute__((noinline)) static uint64_t step_even(uint64_t x) { return x * 3 + 1; }
__attribute__((noinline)) static uint64_t step_odd(uint64_t x) { return x / 2 + 7; }
__attribute__((noinline)) static uint64_t step_rare(uint64_t x) { return x ^ 0x5555; }
typedef uint64_t (*Step)(uint64_t);
static Step const g_steps[3] = {step_even, step_odd, step_rare};

__attribute__((noinline)) static uint64_t work(uint64_t seed, int n) {
  uint64_t acc = seed;
  for (int i = 0; i < n; i++) {
    int which = (acc % 97 == 0) ? 2 : (int)(acc & 1);  // step_rare about 1 time in 97
    acc = g_steps[which](acc) + (uint64_t)i;           // an indirect call
    switch (acc & 3) {
      case 0: acc += 11; break;
      case 1: acc ^= 0x1234; break;
      default: acc -= 5; break;
    }
  }
  return acc;
}

static void put64(FILE *f, uint64_t v) { fwrite(&v, 8, 1, f); }
static void put32(FILE *f, uint32_t v) { fwrite(&v, 4, 1, f); }

static int dump(const struct RenutBoltInfo *info, uintptr_t base, const char *path) {
  FILE *f = fopen(path, "wb");
  if (!f) return 0;
  // The table is copied first, as renut_bolt.cpp does: the writes below make indirect calls (newlib's stdio), which
  // add entries while the dump runs.
  const IndSlot *table = (const IndSlot *)(base + info->ind_table);
  static IndSlot copy[4096];
  uint64_t records = 0;
  for (uint64_t i = 0; i < info->ind_slots && records < 4096; i++)
    if (table[i].state == 2 && table[i].count) copy[records++] = table[i];
  const uint64_t dropped = *(const uint64_t *)(base + info->ind_dropped);
  unsigned char header[128] = {0};
  FILE *h = fmemopen(header, sizeof header, "wb");
  fwrite("RNBOLTC1", 1, 8, h);
  put32(h, 1);
  put32(h, 128);
  put64(h, info->num_counters);
  put64(h, records);
  put64(h, dropped);
  put64(h, base);
  put64(h, armTicksToNs(armGetSystemTick()) / 1000000ull);
  put64(h, info->num_ind_calls);
  put64(h, info->num_ind_targets);
  put64(h, info->num_funcs);
  fwrite(info->elf_id, 1, 32, h);
  fclose(h);
  fwrite(header, 1, sizeof header, f);
  fwrite((const void *)(base + info->counters), 8, info->num_counters, f);
  for (uint64_t i = 0; i < records; i++) {
    put64(f, copy[i].target - base);
    put32(f, copy[i].site);
    put32(f, 0);
    put64(f, copy[i].count);
  }
  fclose(f);
  fprintf(g_log, "DUMP=%s counters=%llu pairs=%llu dropped=%llu\n", path, (unsigned long long)info->num_counters,
          (unsigned long long)records, (unsigned long long)dropped);
  return 1;
}

int main(int argc, char **argv) {
  (void)argc;
  (void)argv;
  mkdir("sdmc:/switch/bolt-probe", 0777);
  g_log = fopen("sdmc:/switch/bolt-probe/probe.log", "w");
  if (!g_log) return 1;
  fprintf(g_log, "BOOT=OK\n");
  fflush(g_log);

  struct RenutBoltInfo info;
  memcpy(&info, (const void *)&renut_bolt_info, sizeof info);
  const int instrumented = memcmp(info.magic, "RNBOLTI1", 8) == 0;
  uintptr_t base = 0;
  if (instrumented) {
    base = (uintptr_t)&renut_bolt_info - (uintptr_t)info.self;
    *(void **)(base + info.ind_call_ptr) = (void *)(base + info.ind_call_handler);
    *(void **)(base + info.ind_tailcall_ptr) = (void *)(base + info.ind_tailcall_handler);
  }
  fprintf(g_log, "INSTRUMENTED=%d base=0x%lx counters=%llu\n", instrumented, (unsigned long)base,
          (unsigned long long)info.num_counters);
  fflush(g_log);

  const uint64_t t0 = armGetSystemTick();
  uint64_t r = work(12345, 2000000);
  const uint64_t t1 = armGetSystemTick();
  fprintf(g_log, "RESULT=%llu\nTIME_US=%llu\n", (unsigned long long)r,
          (unsigned long long)(armTicksToNs(t1 - t0) / 1000));
  if (instrumented) dump(&info, base, "sdmc:/switch/bolt-probe/counters_1.bin");
  fprintf(g_log, "END=OK\n");
  fclose(g_log);
  return 0;
}
