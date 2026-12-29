// Port 1174 (mf2_nx): plume_deko3d_cond.h: a draw is left out only when its image is overwritten before any read, in the
// same list. A random stream of draws, reads, overwrites and list ends over a few images against a plain model.
//   clang++ -std=c++20 -O2 -I app/thirdparty/plume tools/tests/deko3d_cond_draws_test.cpp
#include <cstdio>
#include <cstdlib>
#include <random>
#include <vector>

#include "plume_deko3d_cond.h"

using plume::Deko3DCondDraws;

static int fails = 0;
#define CHECK(c) do { if (!(c)) { std::printf("FAILED line %d: %s\n", __LINE__, #c); ++fails; } } while (0)

int main() {
    {  // the plain cases
        Deko3DCondDraws d;
        uint32_t numbers = 0, a = 0, b = 0;
        d.made(a, 5, numbers);
        CHECK(d.overwritten(b) == -1);
        CHECK(d.overwritten(a) == 5);
        CHECK(d.overwritten(a) == -1);  // once
        d.made(a, 6, numbers);
        Deko3DCondDraws::read(a);
        CHECK(d.overwritten(a) == -1);
        d.made(a, 7, numbers);
        d.listEnds();
        CHECK(d.overwritten(a) == -1);  // submitted
        d.made(a, 8, numbers);
        d.readUnknown();
        CHECK(d.overwritten(a) == -1);
        d.made(a, 9, numbers);
        d.made(a, 10, numbers);  // drawn twice: only the last is known (the first stays)
        CHECK(d.overwritten(a) == 10);
        numbers = 0xFFFFFFFFu;  // wraps past 0
        d.listEnds();
        d.made(a, 11, numbers);
        CHECK(a != 0);
        CHECK(d.overwritten(a) == 11);
    }
    std::mt19937 rng(1174);
    for (int run = 0; run < 2000; run++) {
        Deko3DCondDraws d;
        uint32_t numbers = rng(), image[6] = {};
        struct Draw { int image; bool read = false, left_out = false; int list; };
        std::vector<Draw> draws;
        std::vector<int> last(6, -1);  // the draw an image's content comes from
        int list = 0;
        for (int i = 0; i < 400; i++) {
            const int t = int(rng() % 6);
            switch (rng() % 8) {
            case 0: case 1: case 2:
                if (!d.full()) {
                    d.made(image[t], uint32_t(draws.size()), numbers);
                    last[t] = int(draws.size());
                    draws.push_back({t, false, false, list});
                }
                break;
            case 3: case 4:
                Deko3DCondDraws::read(image[t]);
                if (last[t] >= 0) {
                    CHECK(!draws[last[t]].left_out);  // never read after it was left out
                    draws[last[t]].read = true;
                }
                break;
            case 5: case 6: {
                const int32_t e = d.overwritten(image[t]);
                if (e >= 0) {
                    CHECK(e == last[t]);
                    CHECK(!draws[e].read);
                    CHECK(draws[e].list == list);
                    CHECK(!draws[e].left_out);
                    draws[e].left_out = true;
                } else if (last[t] >= 0) {  // nothing missed either
                    CHECK(draws[last[t]].read || draws[last[t]].list != list || draws[last[t]].left_out);
                }
                last[t] = -1;
                break;
            }
            case 7:
                if (rng() % 8 == 0) {
                    d.listEnds();
                    ++list;
                } else if (rng() % 8 == 0) {
                    d.readUnknown();
                    for (int k = 0; k < 6; k++)
                        if (last[k] >= 0)
                            draws[last[k]].read = true;
                }
                break;
            }
        }
    }
    std::printf(fails ? "%d checks failed\n" : "deko3d_cond_draws_test: all passed\n", fails);
    return fails ? 1 : 0;
}
