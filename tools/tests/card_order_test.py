"""Port 1286: a store first, then its page's card (tools/card_order.py, and the macros of tools/store_cards.py and
sdk/include/rex/ppc/interlocked.h)."""
import os, re, shutil, subprocess, sys, tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
TOOL = os.path.join(ROOT, 'tools', 'card_order.py')
sys.path.insert(0, os.path.join(ROOT, 'tools'))
import card_order as co

bad = 0


def check(ok, what):
    global bad
    print('%s  %s' % ('ok  ' if ok else 'FAIL', what))
    bad += not ok


VEC = 'simde_mm_store_si128((simde__m128i*)REX_RAW_ADDR(ea), REX_BSWAP128(simde_mm_load_si128((simde__m128i*)ctx.v0.u8)))'
LINES = {
    '\tREX_CARD(ea), %s;' % VEC: '\t%s, REX_CARD(ea);' % VEC,
    '\tea = l_r3.u32 & ~0x7F; REX_CARD(ea), memset((void*)REX_RAW_ADDR(ea), 0, 128); s.x++;': '\tea = l_r3.u32 & ~0x7F; memset((void*)REX_RAW_ADDR(ea), 0, 128), REX_CARD(ea); s.x++;',
    '\tREX_CARD(ea), REX_DCBZ128(REX_RAW_ADDR(ea)); REX_CARD(ea), REX_DCBZ128(REX_RAW_ADDR(ea));': '\tREX_DCBZ128(REX_RAW_ADDR(ea)), REX_CARD(ea); REX_DCBZ128(REX_RAW_ADDR(ea)), REX_CARD(ea);',
}
OTHERS = ['\tREX_STORE_U32(ea, l_r3.u32); REX_CARD(ea);', '\t%s;' % VEC, '\tREX_STACK_VEC_CARD(ea), %s;' % VEC, '\tREX_CARD(ea), simde_mm_store_si128((simde__m128i*)REX_RAW_ADDR(ea),',
          '\tREX_BATCH8_ALWAYS_CARD(ea), %s;' % VEC]
for old, new in LINES.items():
    check(co.turn(old)[0] == new, 'turned: ' + old.strip()[:60])
    check(co.turn(new) == (new, 0), '  a second time: nothing')
    check(co.turn_back(new)[0] == old, '  and back to the letter')
for l in OTHERS:
    check(co.turn(l) == (l, 0) and co.turn_back(l) == (l, 0), 'left alone: ' + l.strip()[:60])

with tempfile.TemporaryDirectory() as tmp:
    os.makedirs(tmp + '/hot')
    text = 'static void f_1() {\r\n' + '\r\n'.join(list(LINES) + OTHERS) + '\r\n}\r\n'
    for name in ('/hot/n_1.h', '/renut_recomp.1.cpp', '/renut_pch.h'):
        open(tmp + name, 'w', encoding='utf-8', newline='').write(text)
    run = lambda *a: subprocess.run([sys.executable, TOOL, '--gen', tmp, *a], check=True, capture_output=True, text=True).stdout.strip()
    said = run()
    check(said == 'card_order: 8 cards behind their stores in 2 files', said)
    check(open(tmp + '/renut_pch.h', encoding='utf-8', newline='').read() == text, 'the pch is not touched')
    check(run() == 'card_order: 0 cards behind their stores in 0 files', 'a second run finds nothing')
    run('--restore')
    check(all(open(tmp + n, encoding='utf-8', newline='').read() == text for n in ('/hot/n_1.h', '/renut_recomp.1.cpp')), '--restore: the same bytes')

# the macros: every card of an interlocked form and of a compare-and-swap comes after the swap
il = open(os.path.join(ROOT, 'sdk/include/rex/ppc/interlocked.h'), encoding='utf-8').read()
for m in re.finditer(r'#define REX_INTERLOCKED_(ADD|SET)\([^)]*CARD\)(.*?)while \(0\)', il, re.S):
    swap = max(m[2].rfind('Interlocked' + w) for w in ('AddBoth<', 'Add<', 'Set<'))
    check(0 < swap < m[2].index('CARD(rex_il_ea_)'), 'REX_INTERLOCKED_%s marks behind its swap' % m[1])
clang = shutil.which('clang++')
if clang:
    block = open(os.path.join(ROOT, 'app/src/cpu/banjo_hot_card_runs.h'), encoding='utf-8').read()
    macro = block[block.index('#ifndef REX_CAS_AND_CARD'):block.index('#if defined(REX_CARD_BIT_TEST)', block.index('#ifndef REX_CAS_AND_CARD'))]
    src = '''#include <cstdio>
static int step, card_at, cas_at; static bool Cas(bool r) { cas_at = ++step; return r; } static void Card() { card_at = ++step; }
%s
int main() { bool a = REX_CAS_AND_CARD(Card(), Cas(true)); bool first = cas_at < card_at; bool b = REX_CAS_AND_CARD(Card(), Cas(false));
  std::printf("%%d %%d %%d", a, b, first && cas_at < card_at); }''' % macro
    with tempfile.TemporaryDirectory() as tmp:
        for flag, want in (([], '1 0 1'), (['-DRENUT_CARD_BEFORE_CAS'], '1 0 0')):
            open(tmp + '/t.cpp', 'w').write(src)
            subprocess.run([clang, '-std=c++20', *flag, tmp + '/t.cpp', '-o', tmp + '/t.exe'], check=True)
            check(subprocess.run([tmp + '/t.exe'], capture_output=True, text=True).stdout == want, 'the swap, its answer, then the card %s' % flag)
print('%d FAILED' % bad if bad else 'ALL OK')
sys.exit(bad != 0)
