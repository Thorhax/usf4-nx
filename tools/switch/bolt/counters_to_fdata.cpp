// renut-ultimate (2026-12-11): the Switch's BOLT counter dumps to BOLT's .fdata, on a Linux x86-64 PC (WSL).
//
// The Switch runtime (bolt_rt_switch.*) only counts; it never writes a profile. BOLT's own runtime (bolt/runtime/
// instr.cpp) knows how: it reads the instrumentation tables BOLT left in the instrumented ELF (.bolt.instr.tables),
// infers the edges it did not count from the ones it did (a spanning tree) and writes .fdata. That code is built here,
// unchanged, for the PC: this file includes instr.cpp, fills its counters and indirect-call tables from a merged dump
// (counters_to_fdata.py makes it from the Switch's bolt/counters_<N>.bin files and checks they belong to the ELF), and
// calls its __bolt_instr_data_dump with the ELF's bytes. instr.cpp brings its own memcpy and system calls, so this is a
// freestanding program with its own _start (build_converter.sh).
//
//   counters_to_fdata INSTRUMENTED_ELF MERGED_DUMP OUT.fdata
//
// The merged dump (little-endian):
//   "RNBOLTM1", u64 num_counters, u64 num_records, u32 num_ind_calls, u32 num_ind_targets, u32 num_funcs, u32 0,
//   u64 counters[num_counters], { u64 target (link address), u32 site, u32 0, u64 count } records[num_records]

// BOLT's runtime declares its counters as an array the instrumented binary defines; here it is a large array in .bss
// (pages untouched stay unallocated), filled from the dump.
#define __bolt_instr_locations renut_bolt_counters
#include "instr.cpp"
#undef __bolt_instr_locations

static constexpr uint64_t kMaxCounters = 1ull << 27;  // 1 GB of address space, used only as far as the dump fills

extern "C" {
uint64_t renut_bolt_counters[kMaxCounters];
uint32_t __bolt_num_counters;
uint32_t __bolt_instr_num_ind_calls;
uint32_t __bolt_instr_num_ind_targets;
uint32_t __bolt_instr_num_funcs;
uint32_t __bolt_instr_sleep_time;
bool __bolt_instr_no_counters_clear;
bool __bolt_instr_conservative = true;  // the hash tables lock instead of skipping (one thread here anyway)
bool __bolt_instr_wait_forks;
char __bolt_instr_filename[4096];
char __bolt_instr_binpath[4096];
bool __bolt_instr_use_pid;
void (*__bolt_ind_call_counter_func_pointer)();
void (*__bolt_ind_tailcall_counter_func_pointer)();
void __bolt_start_trampoline() {}
uint64_t __hot_end;  // the anchor of instr.cpp's getTextBaseAddress (its setup, never run here)
void __bolt_fini_trampoline() {}
}

namespace {

void fail(const char *what) {
  report("counters_to_fdata: ");
  report(what);
  report("\n");
  __exit(1);
}

const uint8_t *mapFile(const char *path, uint64_t &size) {
  const int64_t fd = static_cast<int64_t>(__open(path, O_RDONLY, 0666));
  if (fd < 0) {
    report(path);
    report(": ");
    fail("cannot open");
  }
  size = __lseek(fd, 0, SEEK_END);
  void *p = __mmap(0, size, PROT_READ, MAP_PRIVATE, fd, 0);
  if (p == MAP_FAILED) fail("mmap failed");
  return static_cast<const uint8_t *>(p);
}

template <typename T> T get(const uint8_t *p) {
  T v;
  memcpy(&v, p, sizeof(T));
  return v;
}

}  // namespace

extern "C" int tool_main(int argc, char **argv) {
  if (argc != 4) fail("usage: counters_to_fdata INSTRUMENTED_ELF MERGED_DUMP OUT.fdata");
  uint64_t elf_size = 0, dump_size = 0;
  const uint8_t *elf = mapFile(argv[1], elf_size);
  const uint8_t *dump = mapFile(argv[2], dump_size);
  if (dump_size < 40 || compareStr(reinterpret_cast<const char *>(dump), "RNBOLTM1", 8) != 0)
    fail("not a merged dump (RNBOLTM1)");
  const uint64_t num_counters = get<uint64_t>(dump + 8);
  const uint64_t num_records = get<uint64_t>(dump + 16);
  __bolt_instr_num_ind_calls = get<uint32_t>(dump + 24);
  __bolt_instr_num_ind_targets = get<uint32_t>(dump + 28);
  __bolt_instr_num_funcs = get<uint32_t>(dump + 32);
  if (num_counters > kMaxCounters) fail("more counters than this tool holds (kMaxCounters)");
  if (dump_size != 40 + num_counters * 8 + num_records * 24) fail("the dump's size does not match its header");
  __bolt_num_counters = static_cast<uint32_t>(num_counters);
  memcpy(renut_bolt_counters, dump + 40, num_counters * 8);

  // instr.cpp's setup, without its fork and its mmap of the counters: the allocator and one hash table per
  // indirect call site.
  GlobalMetadataStorage = __mmap(0, 4096, PROT_READ | PROT_WRITE, MAP_PRIVATE | MAP_ANONYMOUS, -1, 0);
  if (GlobalMetadataStorage == MAP_FAILED) fail("mmap failed");
  GlobalAlloc = new (GlobalMetadataStorage) BumpPtrAllocator;
  GlobalAlloc->setMaxSize(0x40000000);
  GlobalWriteProfileMutex = new (*GlobalAlloc, 0) Mutex();
  if (__bolt_instr_num_ind_calls > 0)
    GlobalIndCallCounters = new (*GlobalAlloc, 0) IndirectCallHashTable[__bolt_instr_num_ind_calls];
  TextBaseAddress = 0;  // the dump's targets are link addresses already

  const uint8_t *rec = dump + 40 + num_counters * 8;
  uint64_t unknown_sites = 0;
  for (uint64_t i = 0; i < num_records; ++i, rec += 24) {
    const uint64_t target = get<uint64_t>(rec);
    const uint32_t site = get<uint32_t>(rec + 8);
    const uint64_t count = get<uint64_t>(rec + 16);
    if (site >= __bolt_instr_num_ind_calls) {
      ++unknown_sites;
      continue;
    }
    GlobalIndCallCounters[site].get(target, *GlobalAlloc).Val += count;
  }
  if (unknown_sites) reportNumber("counters_to_fdata: records with an unknown call site: ", unknown_sites, 10);

  const int64_t out = static_cast<int64_t>(__open(argv[3], O_WRONLY | O_TRUNC | O_CREAT, 0666));
  if (out < 0) fail("cannot write the .fdata file");
  __bolt_instr_data_dump(static_cast<int>(out), nullptr, elf, elf_size);
  __close(out);
  return 0;
}

// The process entry: argc and argv from the stack, as the kernel leaves them.
extern "C" __attribute__((naked, noreturn)) void _start() {
  __asm__ __volatile__("xor %%rbp, %%rbp\n"
                       "mov (%%rsp), %%rdi\n"
                       "lea 8(%%rsp), %%rsi\n"
                       "and $-16, %%rsp\n"
                       "call tool_main\n"
                       "mov %%eax, %%edi\n"
                       "mov $60, %%eax\n"
                       "syscall\n" ::: "memory");
}
