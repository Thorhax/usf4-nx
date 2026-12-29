#!/usr/bin/env python3
"""Port 1929: the GLSL compiler's words (keywords and types that depend on the version) through one function each. Takes the two functions and
the 190 words' numbers out of the lexer (generated and its .ll source) and compares, for every word, version, dialect and extension, what
the lexer returns, stores and reports with what Mesa's own macros did (below, as they came).

    python tools/tests/uam_words_test.py   (clang++ in the PATH)
"""
import os, re, subprocess, sys, tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
UAM = os.path.join(ROOT, 'app', 'thirdparty', 'uam')


def read(*p):
    return open(os.path.join(UAM, *p), encoding='utf-8').read()


gen, src, extras = read('generated', 'glsl', 'glsl_lexer.cpp'), read('mesa-imported', 'glsl', 'glsl_lexer.ll'), read('mesa-imported', 'glsl', 'glsl_parser_extras.h')


def between(text, a, b):
    i = text.index(a)
    return text[i:text.index(b, i)]


ours = between(gen, '#define WORD_VERSIONS', '\nstatic int\nliteral_integer')
if ours != between(src, '#define WORD_VERSIONS', '\nstatic int\nliteral_integer'):
    sys.exit('uam_words_test: the generated lexer and its source are not the same')
version = between(extras, '   bool is_version(unsigned required_glsl_version,', '   bool check_version(')
rules = gen[gen.index('literal_integer(yytext, yyleng'):]
uses = re.findall(r'^\s*((?:KEYWORD|TYPE|DEPRECATED_ES_KEYWORD|DEPRECATED_ES_TYPE)(?:_WITH_ALT)?)\(((?:[^()]|\([^()]*\))*)\)', rules, re.M)
calls = []
for name, args in uses:
    a = [x.strip() for x in args.replace('\n', ' ').split(',')]
    if name.endswith('_WITH_ALT'):
        a[-2] = 'alt'  # (what the extension says)
    a[-1] = '(&types[%d])' % len(calls) if 'TYPE' in name else str(300 + len(calls))
    calls.append('%s(%s)' % (name, ', '.join(a)))
if not 170 < len(calls) < 220:
    sys.exit('uam_words_test: %d words found' % len(calls))

MESA = r'''
#define KEYWORD(rg, re, ag, ae, token) KEYWORD_WITH_ALT(rg, re, ag, ae, false, token)
#define KEYWORD_WITH_ALT(rg, re, ag, ae, alt_expr, token) \
   do { \
      if (yyextra->is_version(ag, ae) || (alt_expr)) { \
         return token; \
      } else if (yyextra->is_version(rg, re)) { \
         _mesa_glsl_error(yylloc, yyextra, "illegal use of reserved word `%s'", yytext); \
         return ERROR_TOK; \
      } else { \
         return classify_identifier(yyextra, yytext, yyleng, yylval); \
      } \
   } while (0)
#define TYPE_WITH_ALT(rg, re, ag, ae, alt_expr, gtype) \
   do { \
      if (yyextra->is_version(ag, ae) || (alt_expr)) { \
         yylval->type = gtype; \
         return BASIC_TYPE_TOK; \
      } else if (yyextra->is_version(rg, re)) { \
         _mesa_glsl_error(yylloc, yyextra, "illegal use of reserved word `%s'", yytext); \
         return ERROR_TOK; \
      } else { \
         return classify_identifier(yyextra, yytext, yyleng, yylval); \
      } \
   } while (0)
#define TYPE(rg, re, ag, ae, gtype) TYPE_WITH_ALT(rg, re, ag, ae, false, gtype)
#define DEPRECATED_ES_KEYWORD(token) \
   do { \
      if (yyextra->is_version(0, 300)) { \
         _mesa_glsl_error(yylloc, yyextra, "illegal use of reserved word `%s'", yytext); \
         return ERROR_TOK; \
      } else { \
         return token; \
      } \
   } while (0)
#define DEPRECATED_ES_TYPE_WITH_ALT(alt_expr, gtype) \
   do { \
      if (yyextra->is_version(0, 300)) { \
         _mesa_glsl_error(yylloc, yyextra, "illegal use of reserved word `%s'", yytext); \
         return ERROR_TOK; \
      } else if (alt_expr) { \
         yylval->type = gtype; \
         return BASIC_TYPE_TOK; \
      } else { \
         return classify_identifier(yyextra, yytext, yyleng, yylval); \
      } \
   } while (0)
#define DEPRECATED_ES_TYPE(gtype) DEPRECATED_ES_TYPE_WITH_ALT(true, gtype)
'''
switch = '\n'.join('case %d: %s; break;' % (i, c) for i, c in enumerate(calls))
WAY = 'namespace %s {\n%s\nint Word(int word, _mesa_glsl_parse_state* yyextra, YYSTYPE* yylval, YYLTYPE* yylloc, const char* yytext, int yyleng, bool alt) {\n  switch (word) {\n%s\n  }\n  return -1;\n}\n}\n%s\n'
undef = '\n'.join('#undef ' + n for n in ('KEYWORD', 'KEYWORD_WITH_ALT', 'TYPE', 'TYPE_WITH_ALT', 'DEPRECATED_ES_KEYWORD', 'DEPRECATED_ES_TYPE', 'DEPRECATED_ES_TYPE_WITH_ALT'))
MAIN = r'''
#include <cstdarg>
#include <cstdio>
#include <cstring>
#include <string>
struct glsl_type { int n; };
struct YYSTYPE { const glsl_type* type; };
struct YYLTYPE { int line; };
enum { ERROR_TOK = 1, BASIC_TYPE_TOK = 2, IDENTIFIER = 3 };
struct _mesa_glsl_parse_state {
  bool es_shader; unsigned forced_language_version, language_version;
''' + version + r'''
};
glsl_type types[400];
std::string said;
void _mesa_glsl_error(YYLTYPE* at, _mesa_glsl_parse_state*, const char* f, ...) {
  char b[200]; va_list l; va_start(l, f); vsnprintf(b, sizeof b, f, l); va_end(l); said += std::to_string(at->line) + b;
}
int classify_identifier(_mesa_glsl_parse_state*, const char* t, unsigned n, YYSTYPE* v) { said += "id " + std::string(t, n); return IDENTIFIER; }
''' + WAY % ('ours', ours, switch, undef) + WAY % ('mesa', MESA, switch, undef) + r'''
int main() {
  long n = 0, bad = 0, kinds[4] = {};
  for (int word = 0; word < WORDS; ++word)
    for (int es = 0; es < 2; ++es)
      for (unsigned forced : {0u, 100u, 130u, 300u, 460u})
        for (unsigned v = 90; v <= 470; v += 5)
          for (int alt = 0; alt < 2; ++alt) {
            _mesa_glsl_parse_state s{es != 0, forced, v};
            glsl_type before{7};
            YYSTYPE a{&before}, b{&before};
            YYLTYPE at{int(v)};
            said.clear();
            const int x = ours::Word(word, &s, &a, &at, "theWord", 7, alt);
            const std::string first = said;
            said.clear();
            const int y = mesa::Word(word, &s, &b, &at, "theWord", 7, alt);
            bad += x != y || a.type != b.type || first != said;
            ++kinds[y > 3 ? 0 : y];
            ++n;
          }
  std::printf("uam_words_test: %d words, %ld questions (%ld keywords, %ld types, %ld reserved, %ld names): %ld different\n", WORDS, n, kinds[0], kinds[2], kinds[1], kinds[3], bad);
  return bad || !kinds[0] || !kinds[1] || !kinds[2] || !kinds[3];
}
'''
with tempfile.TemporaryDirectory() as t:
    open(os.path.join(t, 'm.cpp'), 'w', encoding='utf-8').write(MAIN)
    exe = os.path.join(t, 'm.exe')
    subprocess.run(['clang++', '-std=c++17', '-O1', '-static', '-w', '-DWORDS=%d' % len(calls), os.path.join(t, 'm.cpp'), '-o', exe], check=True)
    sys.exit(subprocess.run([exe]).returncode)
