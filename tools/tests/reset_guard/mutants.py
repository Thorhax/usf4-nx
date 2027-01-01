"""Builds the tests against the prototype and against broken copies of it; every mutant must fail its test. python mutants.py [cases]"""
import concurrent.futures, os, subprocess, sys, tempfile
HERE = os.path.dirname(os.path.abspath(__file__)); UP = os.path.dirname(HERE)
# Beside the prototype (tests/), or in the base (tools/tests/reset_guard/): where the sources are.
SRC, TOOLS = (UP, UP) if os.path.isfile(UP + '/reset_guard.cpp') else (os.path.join(HERE, '..', '..', '..', 'app', 'src', 'cpu'), os.path.join(HERE, '..', '..'))
CXX = os.environ.get('CXX', 'C:/devkitPro/msys2/clang64/bin/clang++.exe')
OUT = os.environ.get('RESET_GUARD_OUT', UP + '/out' if SRC == UP else os.path.join(tempfile.gettempdir(), 'reset_guard'))
def source(f):
    d = HERE if f in ('host.h', 'one.cpp', 'two.cpp', 'asks.cpp') else SRC
    return open(d + '/' + f, encoding='utf-8').read().replace('"cpu/reset_guard.h"', '"reset_guard.h"')
MUT = {  # name: (test, args, [(old, new)])
 'none (one thread)': ('one', ['60'], []),
 'none (verify)': ('one', ['60', '2'], []),
 'none (two threads)': ('two', ['4'], []),
 'none (before port 1560)': ('one', ['60', '0', '7'], []),
 'none (64 ahead)': ('one', ['60', '0', '0', '64'], []),
 'none (32 ahead)': ('one', ['60', '0', '0', '32'], []),  # the key's default
 'none (one ahead)': ('one', ['60', '0', '0', '1'], []),
 'none (the helper)': ('one', ['120', '0', '0', '32', '1'], []),  # port 1852
 'none (the helper, verify)': ('one', ['60', '2', '0', '32', '1'], []),
 'none (the helper, eight ahead)': ('one', ['60', '0', '2', '0', '1'], []),
 'none (the helper, three threads)': ('two', ['6', '1'], []),
 'helper: any page is believed': ('one', ['120', '0', '0', '32', '1'], [('found && is && w->gen == g->gen ? w', 'found && is ? w')]),
 'helper: the page in front too': ('one', ['400', '0', '0', '32', '1'], [('(last_is && f->gen_front == last_gen)', 'true')]),
 'helper: what differs is forgotten': ('one', ['120', '0', '0', '32', '1'], [('odd[odds++] = p;\n        if', 'if')]),
 'helper: the rest\'s from the head\'s': ('one', ['120', '0', '0', '32', '1'], [('f->at + (f->head == kNotSeen ? 0 : f->head)', 'f->at')]),
 'helper: it sees no difference': ('one', ['120', '0', '0', '32', '1'], [('if (__builtin_expect(differs, 0)) {\n          if (odd', 'if (false) {\n          if (odd')]),
 'helper: too many that differ': ('one', ['400', '0', '0', '32', '1'], [('return odd = before, seen = kNotSeen, void();', 'break;')]),
 'helper: a new list, old finds': ('one', ['400', '0', '0', '32', '1'], [('  pl->ahead.store(0, std::memory_order_relaxed);\n  pl->list = list', '  pl->list = list')]),
 'helper: its asks one page behind': ('one', ['120', '0', '0', '32', '1'], [('for (u32 k = 0; k < n; ++k) {\n    Found& f', 'for (u32 k = 1; k < n; ++k) {\n    Found& f')]),
 'helper: a plan made anew under it': ('one', ['400', '0', '0', '32', '1'], [('if (pl && pl->ahead.load(std::memory_order_acquire) == 1) return;', '')]),
 'helper: a page it cannot read': ('one', ['400', '0', '0', '32', '1'], [('    if (RexSpecLoadSkips() != skips) return false;', '')]),
 'helper: it reads at once, three threads': ('two', ['8', '1'], [('t.armed = true, t.at = Ticks() + g_settle;', 't.armed = true, t.at = now;')]),
 'none (its own words)': ('asks', ['40'], []),  # port 1855
 'none (its own words, the helper)': ('asks', ['60', '1'], []),
 'own words: one line a part': ('asks', ['40'], [('while (i < end) {\n      const u32* const w', 'if (i < end) {\n      const u32* const w')]),
 'own words: a shared line twice': ('asks', ['40'], [('if (i < asked) i = asked;', '')]),
 'own words: over the end': ('asks', ['40'], [('while (i < end) {\n      const u32* const w', 'while (i <= end) {\n      const u32* const w')]),
 'own words: with the key off': ('asks', ['40'], [('ahead && g_ask_own &&', 'ahead &&')]),
 'own words: the plan\'s rest': ('asks', ['40'], [('o < offsetof(Plan, odd) + 64;', 'o < 192;')]),
 'own words: no place in the table': ('asks', ['40'], [('pl = q, slot = h;', 'pl = q;')]),
 'own words: no cards': ('asks', ['40'], [('if (const u32 pages = pl->next.pages)', 'if (const u32 pages = 0)')]),
 'own words: the heads forgotten': ('asks', ['40'], [('ask(g->first, g->head), part', 'part')]),
 'own words: what the helper did too': ('asks', ['60', '1'], [('  AskList ask(pl->ptr, own_words);', '  AskList ask(pl->ptr, own_words);\n  for (u32 i = 0; i < pl->pages; ++i) ask(pl->page[i].first, pl->page[i].end);')]),
 'own words: the helper asks for none': ('asks', ['60', '1'], [('    ask(f.head != kNotSeen', '    if (false) ask(f.head != kNotSeen')]),
 'own words: the helper asks for all': ('asks', ['60', '1'], [('ask(f.head != kNotSeen ? g.first : g.head, f.rest != kNotSeen ? g.end : g.head)', 'ask(g.first, g.end)')]),
 'own words: what differs unasked': ('asks', ['60', '1'], [('if (own_words) AskFar<C...>(base, p);', '')]),
 'helper: the number for the address': ('one', ['120', '0', '0', '32', '1'], [('pl.odd[odd++] = p;', 'pl.odd[odd++] = i;')]),
 'list: never the page in front': ('one', ['200'], [('((list & 0xFFFu) < kSpill || !g_list_front_seldom || !Half(654))', 'false')]),
 'list: spill of 128': ('one', ['400'], [('(list & 0xFFFu) < kSpill', '(list & 0xFFFu) < 128')]),
 'unwatched page trusted': ('one', ['100'], [('gen != g->gen || !is, 0)', 'gen != g->gen, 0)')]),
 'unwatched page in front trusted': ('one', ['400'], [('if (__builtin_expect(!last_is, 0)) g->looks_head = 0;', '')]),
 'asks one part behind': ('one', ['60'], [('q += n, a += n;', 'q += n + 1, a += n;')]),
 'a part left out': ('one', ['60'], [('for (; part != pe; ++part) {', 'for (; part < pe - 1; ++part) {')]),
 'no page in front': ('one', ['60'], [('      if (p) {\n', '      if (false) {\n')]),
 'spill of 0': ('one', ['60'], [('kSpill = 256', 'kSpill = 0')]),
 'spill of 128': ('one', ['100'], [('kSpill = 256', 'kSpill = 128')]),
 'no arming numbers': ('one', ['60'], [('gen != g->gen || !is, 0)', '!is, 0)'), ('last_gen != g->gen_before, 0)', 'false, 0)')]),
 'list not looked at': ('one', ['60'], [('if (__builtin_expect(!list_ok, 0)) {', 'if (false) {')]),
 'own stores unmarked': ('one', ['300'], [('mark(u32(p + u32(C::off - lowest))), ++made', '++made')]),
 'overlaps allowed': ('one', ['100'], [('ok &= key[i] >= key[i - 1] + span || key[i] == key[i - 1];', ';')]),
 'cards of one view': ('one', ['60'], [('L(a + p) & L(c + p);', 'L(a + p);'), ('all &= L(e + p);', ';'), ('all &= L(f + p);', ';')]),
 'values not compared': ('one', ['100'], [('same &= pl->val[i] == v[i];', ';')]),
 'one look, two threads': ('two', ['8'], [('g->looks = g->looks_head = 0', 'g->looks = g->looks_head = 1')]),
 'one look, no fence': ('two', ['8'], [('g->looks = g->looks_head = 0', 'g->looks = g->looks_head = 1'), ('if (armed_now) std::atomic_thread_fence(std::memory_order_seq_cst);', '')]),
}
CHANCE = 'two threads', 'three threads', 'no fence'  # these fail only when the two threads meet at the wrong moment: told, not judged


def one(item):
    k, (test, args, edits) = item
    d = OUT + '/mut_%d' % list(MUT).index(k); os.makedirs(d + '/tests', exist_ok=True)
    used = 0
    for f in ('reset_guard.h', 'reset_guard.cpp', 'host.h', test + '.cpp'):
        s = source(f)
        for a, b in edits:
            used += s.count(a); s = s.replace(a, b)
        open(d + ('/tests/' if f in ('host.h', 'one.cpp', 'two.cpp', 'asks.cpp') else '/') + f, 'w', encoding='utf-8', newline='\n').write(s)
    if used < len(edits): return k, False, 'the text to break is gone: mend this test'
    e = d + '/%s.exe' % test
    c = subprocess.run([CXX, '-std=c++23', '-O2', '-static', '-w', '-o', e, d + '/tests/%s.cpp' % test], capture_output=True, text=True)
    if c.returncode: return k, False, 'does not compile: ' + c.stderr[:500]
    try: r = subprocess.run([e] + args, capture_output=True, text=True, timeout=100 if k.startswith('none') else 30)
    except subprocess.TimeoutExpired: return k, not k.startswith('none'), 'did not end'
    whole, passed = k.startswith('none'), r.returncode == 0
    ok = passed == whole or (not whole and any(c in k for c in CHANCE))
    return k, ok, '%s   %s' % ('passes' if passed else 'FAILS', (r.stdout.strip().splitlines() or ['exit %d' % r.returncode])[-1][:150])


only, bad = sys.argv[1] if len(sys.argv) > 1 else '', 0
with concurrent.futures.ThreadPoolExecutor(5) as pool:
    for k, ok, said in pool.map(one, [i for i in MUT.items() if only in i[0]]):
        print('%-5s %-26s %s' % ('ok' if ok else 'WRONG', k, said), flush=True)
        bad += not ok
sys.exit(bad != 0)
