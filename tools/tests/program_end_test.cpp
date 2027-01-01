// Behind port 1759: a program that never ends is not loaded (app/thirdparty/plume/plume_deko3d_program_end.h). Run by program_end_test.py:
//   program_end_test FILE...    for each DKSH file "1" (ends) or "0", one a line
#include "plume_deko3d_program_end.h"

#include <cstdio>
#include <vector>

int main(int argc, char **argv) {
    for (int i = 1; i < argc; i++) {
        std::vector<uint8_t> d;
        if (FILE *f = std::fopen(argv[i], "rb")) {
            uint8_t part[4096];
            for (size_t n; (n = std::fread(part, 1, sizeof(part), f)) > 0;)
                d.insert(d.end(), part, part + n);
            std::fclose(f);
        }
        // (its own block, no byte behind the file: a read past the end is the sanitizer's)
        std::printf("%d\n", int(plume::Deko3DProgramEnds(d.data(), d.size())));
    }
}
