// uam_builtins_test.cpp (port 1940; uam_builtins_test.py builds it): prints every built-in function whose name stands in the file argv[1]:
// each signature, where it is available (a bit for each language version, stage and set of extensions), and its body as Mesa prints it.
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <fstream>
#include <string>
#include <vector>
#define private public
#include "ir.h"
#undef private
#include "ir_print_visitor.h"
#include "main/mtypes.h"
#include "builtin_functions.h"
#include "glsl_parser_extras.h"
#include "glsl_symbol_table.h"
#include "uam_api.h"

int main(int argc, char** argv) {
    uam::init(true);
    uam::compile(uam::Stage::Vertex, "#version 460\nvoid main() { gl_Position = vec4(1.0); }\n");
    _mesa_glsl_initialize_builtin_functions();
    gl_context* const ctx = static_cast<gl_context*>(calloc(1, sizeof(gl_context)));
    // states a predicate may be asked with: only what the predicates read is set
    std::vector<_mesa_glsl_parse_state*> states;
    const int versions[][2] = {{110, 0}, {120, 0}, {130, 0}, {140, 0}, {150, 0}, {330, 0}, {400, 0}, {420, 0}, {430, 0}, {450, 0}, {460, 0},
                               {100, 1}, {300, 1}, {310, 1}, {320, 1}};
    for (const auto& v : versions)
        for (gl_shader_stage stage : {MESA_SHADER_VERTEX, MESA_SHADER_FRAGMENT, MESA_SHADER_COMPUTE})
            for (int extensions = 0; extensions < 2; extensions++) {
                _mesa_glsl_parse_state* s = static_cast<_mesa_glsl_parse_state*>(calloc(1, sizeof(_mesa_glsl_parse_state)));
                char* from = reinterpret_cast<char*>(&s->ARB_ES3_1_compatibility_enable);
                memset(from, extensions, reinterpret_cast<char*>(&s->NV_viewport_array2_warn) + 1 - from);
                s->language_version = v[0];
                s->es_shader = v[1] != 0;
                s->stage = stage;
                const_cast<gl_context*&>(s->ctx) = ctx;
                s->extensions = &ctx->Extensions;
                states.push_back(s);
            }
    std::ifstream list(argv[1]);
    std::string name;
    int functions = 0, signatures = 0;
    while (std::getline(list, name)) {
        while (!name.empty() && name.back() == '\r') name.pop_back();
        ir_function* f = _mesa_glsl_get_builtin_function(name.c_str());
        printf("== %s\n", name.c_str());
        if (!f) continue;
        functions++;
        foreach_in_list(ir_function_signature, g, &f->signatures) {
            signatures++;
            printf("[%d %d %d] ", g->is_builtin(), g->is_defined, int(g->intrinsic_id));
            for (_mesa_glsl_parse_state* s : states) putchar(g->builtin_avail(s) ? '1' : '0');
            putchar(' ');
            ir_print_visitor v(stdout);
            g->accept(&v);
            putchar('\n');
        }
    }
    fprintf(stderr, "%d functions, %d signatures\n", functions, signatures);
}
