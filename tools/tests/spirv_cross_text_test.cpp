// tools/tests/spirv_cross_text_test.py: the GLSL SPIRV-Cross makes of a file in four forms, or the exception's text.
#include <cstdio>
#include <fstream>
#include <iterator>
#include <string>
#include <vector>
#include "spirv_glsl.hpp"

int main(int argc, char** argv) {
  {
    std::ifstream file(argv[1], std::ios::binary);
    const std::string bytes((std::istreambuf_iterator<char>(file)), {});
    std::vector<uint32_t> words(bytes.size() / 4);
    memcpy(words.data(), bytes.data(), words.size() * 4);
    for (int form = 0; form < 4; ++form) {  // desktop as LSFG is translated, ES, Vulkan's flavour, and old GLSL
      std::string text;
      try {
        spirv_cross::CompilerGLSL compiler(words);
        auto options = compiler.get_common_options();
        options.version = form == 1 ? 310 : form == 3 ? 330 : 460;
        options.es = form == 1;
        options.vulkan_semantics = form == 2;
        options.separate_shader_objects = form == 0;
        options.emit_line_directives = form == 2;
        options.force_temporary = form == 3;
        compiler.set_common_options(options);
        text = compiler.compile();
        text += "\n== made";
      } catch (const std::exception& e) {
        text = std::string("exception: ") + e.what();
      }
      std::printf("== form %d, %zu\n%s\n", form, text.size(), text.c_str());
      std::fflush(stdout);
    }
  }
}
