"""Port 1741: what a fast draw reads of a shader is on the first two lines of the shader's record, its cache entry not read for it.
The record's order of fields (guest/resources.h, compiled here as 64-bit code lays it out), the summary's copies of the entry's masks,
and that the fast draw asks the copies."""
import os
import re
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
GPU = ROOT + '/app/src/renut_engine/gpu/'

HEAD = r'''
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <memory>
using u8 = uint8_t; using u32 = uint32_t; using u64 = uint64_t;
namespace d3d { struct Shader { u8 bytes[24]; }; constexpr u32 kMaxStreams = 16; }
namespace plume { struct RenderShader; }
enum class RecordKind : u32 { VertexShader };
struct ShaderCacheEntry; struct VertexDeclarationRecord {};
'''
MAIN = r'''
#define AT(field) offsetof(ShaderRecord, field)
#define IN(field) (AT(draw_summary) + offsetof(ShaderRecord::DrawSummary, field))
int main() {
  struct { const char *name; size_t at, size; int line; } fields[] = {
#define F(field, line) {#field, AT(field), sizeof(ShaderRecord::field), line},
#define S(field, line) {#field, IN(field), sizeof(ShaderRecord::DrawSummary::field), line},
      F(hash, 0) F(entry, 0) F(look_mark, 0) F(last_binding, 0) F(fetch_3d_mask, 0)
      F(host, 1) F(copies_fetch, 1) F(bool_spec_state, 1) F(unread_ask, 1)
      S(used, 1) S(groups, 1) S(literal_runs, 1) S(texture_fetches, 1) S(memory_fetches, 1) S(shader_flags, 1) S(alpha_value, 1)
      S(alpha_register, 1) S(alpha_source, 1) S(fast_case, 1) S(known, 1) S(has_literals, 1) S(reads_vertex_id, 1) S(bound_fetches, 1)
      S(used_words, 2) S(valid, 2)};
  int bad = 0;
  for (const auto &f : fields)
    if (int(f.at / 64) != f.line || int((f.at + f.size - 1) / 64) != f.line)
      std::printf("%s is at %zu, not on line %d\n", f.name, f.at, f.line), ++bad;
  // Who draws with the declaration bound to the shader reads its pointer and the first streams' strides: one line.
  if (AT(bound_declaration) / 64 != AT(bound_strides) / 64)
    std::printf("the bound declaration and its strides are apart\n"), ++bad;
  return bad != 0;
}
'''


def between(text, start, end):
    a = text.index(start)
    return text[a:text.index(end, a)]


def main():
    records = open(GPU + 'guest/resources.h', encoding='utf-8').read()
    draw = open(GPU + 'render/draw.cpp', encoding='utf-8').read()
    # The record up to the first field that needs the program's own types.
    record = between(records, 'struct ShaderRecord {', '  std::mutex host_mutex;') + '};\n'
    bad = 0
    with tempfile.TemporaryDirectory() as d:
        open(d + '/t.cpp', 'w', encoding='utf-8').write(HEAD + record + MAIN)
        subprocess.check_call(['clang++', '-std=c++20', '-Wno-invalid-offsetof', '-o', d + '/t.exe', d + '/t.cpp'])
        bad += subprocess.call([d + '/t.exe'])
    made = between(draw, 'const GroupSummary &MakeDrawSummary(const ShaderRecord &r) {', '\n}\n')
    for copy, of in (('texture_fetches', 'textureFetchMask'), ('memory_fetches', 'vertexFetchMemoryMask'), ('shader_flags', 'shaderFlags')):
        if 'g.%s = r.entry ? r.entry->%s : 0;' % (copy, of) not in made:
            print('the summary has no copy of', of)
            bad += 1
    fast = between(draw, 'int FastDrawLocked(const u8 *device_state', '\n}\n')
    fast = re.sub(r'//[^\n]*', '', fast)
    for read in re.findall(r'entry->\w+', fast):
        if read != 'entry->floatConstants':  # (its address only)
            print('FastDrawLocked reads the cache entry:', read)
            bad += 1
    print('FAILED' if bad else 'ALL OK')
    return 1 if bad else 0


if __name__ == '__main__':
    sys.exit(main())
