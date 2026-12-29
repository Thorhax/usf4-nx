// Port 1200 (fh1-nx, KazekiKitten and santiagax99): plume_deko3d_ctrl_chunks.h against a model of deko3d 0.5.0's command
// buffer (dk::detail::CmdBuf's appendCtrlCmd, clear and destructor, with its field offsets, from libdeko3d.a's disassembly).
//   clang++ -std=c++20 -O2 -static -I app/thirdparty/plume tools/tests/dk_ctrl_chunks_test.cpp -o t.exe && ./t.exe
#include "plume_deko3d_ctrl_chunks.h"

#include <cstddef>
#include <cstdio>
#include <cstdlib>
#include <map>
#include <set>

namespace cc = plume::ctrl_chunks;

static int g_bad = 0;
static void check(bool good, const char *what) {
    if (!good) {
        std::printf("FAIL: %s\n", what);
        ++g_bad;
    }
}

static std::set<void *> g_alive;
static size_t g_allocs = 0;
static void *Alloc(size_t n) {
    void *p = _aligned_malloc((n + 15) & ~size_t(15), 16);
    g_alive.insert(p);
    ++g_allocs;
    return p;
}
static void Free(void *p) {
    check(g_alive.erase(p) == 1, "freed once, and only what was given");
    _aligned_free(p);
}

struct Chunk {
    Chunk *next;
    size_t size;
};
struct CmdBuf {
    void *a[4] = {};             // +0
    Chunk *current = nullptr;    // +32
    Chunk *free_list = nullptr;  // +40
    void *gpfifo = nullptr, *start = nullptr;
    char *pos = nullptr, *end = nullptr;  // +64, +72

    void *append(size_t n) {
        if (size_t(end - pos) < n || !pos) {
            const size_t want = std::max<size_t>(n + 16, 0x3F0);
            Chunk **link = &free_list, *c = free_list;
            while (c && c->size < want) {  // (deko3d compares the chunk's size with the request and its head)
                link = &c->next;
                c = c->next;
            }
            if (c)
                *link = c->next;
            else {
                c = static_cast<Chunk *>(Alloc(want + 16));
                c->size = want;
            }
            c->next = current;
            current = c;
            pos = reinterpret_cast<char *>(c + 1);
            end = reinterpret_cast<char *>(c) + c->size;
        }
        void *p = pos;
        pos += n;
        return p;
    }
    void clear() {  // dkCmdBufClear
        if (Chunk *c = current) {
            c->next = free_list;
            free_list = c;
            current = nullptr;
        }
        gpfifo = start = nullptr;
        pos = end = nullptr;
    }
    ~CmdBuf() {  // dkCmdBufDestroy
        clear();
        for (Chunk *c = free_list; c;) {
            Chunk *n = c->next;
            Free(c);
            c = n;
        }
    }
};
static_assert(offsetof(CmdBuf, current) == cc::kCurrentAt && offsetof(CmdBuf, free_list) == cc::kFreeAt);

static void record(CmdBuf &c, int n, size_t bytes = 140) {
    for (int i = 0; i < n; i++)
        std::memset(c.append(bytes), 0xA5, bytes);
}
static size_t chain(const void *first) {
    size_t n = 0;
    for (const void *c = first; c; c = cc::loadPointer(c, 0))
        ++n;
    return n;
}
static void freeLost() {
    for (void *p : g_alive)
        _aligned_free(p);
    g_alive.clear();
}

int main() {
    {   // the loss itself, so that the model is known to show it
        {
            CmdBuf c;
            for (int f = 0; f < 100; f++) {
                c.clear();
                record(c, 100);
            }
        }
        check(g_alive.size() > 1000, "deko3d's own clear loses chunks, and its destructor cannot free them");
        freeLost();
    }
    {   // with the rule: the first frame's chunks serve every frame, and the destroy frees them all
        CmdBuf *c = new CmdBuf;
        g_allocs = 0;
        size_t first = 0;
        for (int f = 0; f < 1000; f++) {
            const int kept = cc::keepOlder(c);
            check(kept >= 0, "the model's chunks are taken for chunks");
            c->clear();
            record(*c, f == 500 ? 250 : 100);
            if (f == 0)
                first = g_allocs;
            if (f == 499)
                check(g_allocs == first, "500 equal frames: no allocation after the first");
            check(chain(c->current) + chain(c->free_list) == g_alive.size(), "every block is on one of the two lists");
        }
        check(g_allocs <= first * 3 && g_allocs > first, "one longer frame adds its own chunks, once");
        cc::keepOlder(c);
        delete c;
        check(g_alive.empty(), "nothing left after the destroy");
        freeLost();
    }
    {   // lists of one chunk and empty ones: nothing to do, nothing changed
        CmdBuf c;
        check(cc::keepOlder(&c) == 0, "an empty buffer");
        record(c, 1);
        Chunk *const cur = c.current;
        check(cc::keepOlder(&c) == 0 && c.current == cur && !c.free_list && !cur->next, "one chunk is deko3d's own clear");
        c.clear();
        check(cc::keepOlder(&c) == 0 && c.free_list == cur, "a cleared buffer");
    }
    check(g_alive.empty(), "the destructor's frees");
    {   // two clears in a row, big chunks among the small ones, an old free list behind the new chunks
        CmdBuf *c = new CmdBuf;
        record(*c, 30);
        c->append(5000);
        record(*c, 30);
        cc::keepOlder(c);
        c->clear();
        const size_t all = chain(c->free_list);
        cc::keepOlder(c);
        c->clear();
        check(chain(c->free_list) == all, "a second clear changes nothing");
        g_allocs = 0;
        record(*c, 8);
        c->append(5000);
        check(g_allocs == 0, "the big chunk is found again");
        cc::keepOlder(c);
        c->clear();
        check(chain(c->free_list) == all, "an old free list stays behind the new chunks");
        delete c;
        check(g_alive.empty(), "nothing left");
    }
    {   // not a chunk list: nothing is written
        CmdBuf c;
        record(c, 40);
        Chunk *const newest = c.current, *const older = newest->next;
        const size_t size = older->size;
        older->size = 7;
        check(cc::keepOlder(&c) == -1 && c.current == newest && newest->next == older && !c.free_list,
              "a chunk with an impossible size: refused, nothing changed");
        older->size = size;
        Chunk *const end = older->next;
        older->next = older;  // a loop
        check(cc::keepOlder(&c) == -1 && !c.free_list, "a list that never ends: refused");
        older->next = end;
        cc::keepOlder(&c);
    }
    check(g_alive.empty(), "nothing left at the end");
    std::puts(g_bad ? "dk_ctrl_chunks_test: FAILED" : "dk_ctrl_chunks_test: all passed");
    return g_bad != 0;
}
