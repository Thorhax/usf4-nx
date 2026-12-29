#!/usr/bin/env python3
"""Port 1659 (host code round 2, 2026-12-27): the kept jobs of a kick's conversions (backend/job_shelf.h).

One thread takes jobs, fills them and hands them on; another checks every number in them, in their order, and gives them back. A taken job is
empty, is nobody else's, and none is lost; once the lists have their room nothing more is allocated while the other thread keeps up; when it is
held up, jobs are made for one use and freed. A shelf that gives a job back before it is cleared must be found.
"""
import os, shutil, subprocess, sys, tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
HEADER = os.path.join(HERE, '..', '..', 'app', 'src', 'renut_engine', 'gpu', 'backend', 'job_shelf.h')

TEST = r'''
#include "job_shelf.h"
#include <chrono>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <deque>
#include <mutex>
#include <new>
#include <random>
#include <thread>
#include <vector>
static std::atomic<uint64_t> g_news{0}; static thread_local bool t_count = false;
void *operator new(size_t n) { if (t_count) ++g_news; return std::malloc(n); }
void operator delete(void *p) noexcept { std::free(p); }
void operator delete(void *p, size_t) noexcept { std::free(p); }
struct Job { std::vector<uint64_t> numbers; std::vector<uint32_t> others; uint64_t first = 0;
  void Clear() { numbers.clear(); others.clear(); } };
using Shelf = renut::gpu::JobShelf<Job, 4>;
int main() {
  Shelf &shelf = *new Shelf;
  std::mutex m; std::vector<Shelf::Place *> queue; queue.reserve(1 << 16); size_t at = 0;
  std::atomic<uint64_t> bad{0}, done{0}; std::atomic<bool> held{false}, over{false};
  constexpr uint64_t kJobs = 60000;
  std::thread other([&] {
    std::minstd_rand r(3);
    for (uint64_t n = 0; n < kJobs;) {
      Shelf::Place *job = nullptr;
      if (!held) { std::lock_guard lock(m); if (at < queue.size()) job = queue[at++]; }
      if (!job) { std::this_thread::yield(); continue; }
      if (job->first != n || job->numbers.size() != 1 + n % 40 || job->others.size() != n % 7) ++bad;
      for (size_t i = 0; i < job->numbers.size(); ++i) bad += job->numbers[i] != n * 100 + i;
      if (r() % 64 == 0) std::this_thread::yield();
      Shelf::Give(job);
      done.store(++n);
    }
  });
  uint64_t kept = 0, made = 0, steady = 0;
  for (uint64_t n = 0; n < kJobs; ++n) {
    const bool behind = n / 1000 % 10 == 9;  // (now and then the other thread is held up for eight jobs)
    held = behind && n % 16 < 8;
    if (!behind) while (done.load() + 2 < n) std::this_thread::yield();
    const uint64_t before = g_news; t_count = true;
    Shelf::Place *job = shelf.Take();
    if (!job->numbers.empty() || !job->others.empty()) ++bad;
    job->first = n;
    for (size_t i = 0; i < 1 + n % 40; ++i) job->numbers.push_back(n * 100 + i);
    job->others.assign(n % 7, 5u);
    t_count = false;
    (job->kept ? kept : made) += 1;
    if (!behind && n > 5000 && n % 1000 > 100) steady += g_news - before;
    { std::lock_guard lock(m); queue.push_back(job); }
  }
  held = false; other.join();
  const bool ok = !bad && kept + made == kJobs && made && !steady;
  std::printf("%s: %llu wrong, %llu kept jobs, %llu made for one use, %llu allocations while the other thread keeps up\n", ok ? "ok" : "FAIL",
              (unsigned long long)bad.load(), (unsigned long long)kept, (unsigned long long)made, (unsigned long long)steady);
  std::fflush(stdout); std::_Exit(!ok);
}
'''


def main():
    cxx = os.environ.get('CXX') or shutil.which('clang++') or shutil.which('g++') or \
        next((p for p in (r'C:\devkitPro\msys2\clang64\bin\clang++.exe',) if os.path.exists(p)), None)
    if not cxx:
        print('SKIP: no host C++ compiler')
        return 0
    text = open(HEADER, encoding='utf-8').read().replace('\r\n', '\n')
    early = text.replace('    job->Clear();\n    job->out.store(false, std::memory_order_release);\n', '    job->out.store(false, std::memory_order_release);\n')
    assert early != text
    failed = 0
    with tempfile.TemporaryDirectory() as d:
        for name, header, want in (('the program\'s', text, 0), ('not cleared', early, 1)):
            open(os.path.join(d, 'job_shelf.h'), 'w', encoding='utf-8').write(header)
            src, exe = os.path.join(d, 't.cpp'), os.path.join(d, 't%d.exe' % want)
            open(src, 'w', encoding='utf-8').write(TEST)
            r = subprocess.run([cxx, '-std=c++20', '-O2', '-w', '-o', exe, src] + (['-static'] if os.name == 'nt' else ['-pthread']), capture_output=True, text=True)
            if r.returncode:
                print(r.stderr[:3000])
                return 1
            r = subprocess.run([exe], capture_output=True, text=True, timeout=100)
            good = (r.returncode != 0) == bool(want)
            failed += not good
            print(f'{"ok  " if good else "FAIL"} {name}: {r.stdout.strip()}{" (as it must)" if want else ""}')
    print('FAIL' if failed else 'ALL OK')
    return failed != 0


if __name__ == '__main__':
    sys.exit(main())
