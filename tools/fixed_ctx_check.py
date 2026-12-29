"""renut-ultimate (2026-12-14, game-code idea 267; sdk/include/rex/ppc/fixed_ctx.h): looks through a linked Switch program (the unstripped ELF,
app/out/switch/renut) for what would break the guest registers' fixed place, x27:

  1. a function of the game that writes x27, or loads a saved one: the compiler did not know that the register is taken (GCC 16 forgets it
     when the declaration comes out of a precompiled header);
  2. host code that calls a function of the game by name without RexGuestCall. A call through a pointer cannot be seen here: the build option
     RENUT_FIXED_CTX_CHECK finds those while the game runs.

A hook of the port has its function's name and is host code: its addresses come from the sources (--src).

A second program in the same executable whose code still takes its registers by argument (pgr3-nx's Geometry Wars) is no business of this check:
--leave-out takes guest addresses (82000000-820FFFFF, both ends with it) or a regular expression for the whole name, as often as needed.

  python tools/fixed_ctx_check.py ELF [--src app/src] [--objdump PATH] [--leave-out WHAT ...]        exit code 1 when it finds one"""
import argparse
import collections
import os
import re
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import unhooked_d3d_check  # noqa: E402

GAME = re.compile(r'^(?:__imp__)?sub_[0-9A-F]{8}(?:$|\.)')
# banjo-nx (2026-12-19): a game whose generated functions keep names (N&B: rex_XapiFormatObjectAttributes, meInternalFree)
# has them in the generated table (renut_init.cpp); they are the game's too, as sub_<ADDRESS> is. Read once, if there.
TABLE = re.compile(r'\{ 0x[0-9A-Fa-f]{8}, ([A-Za-z_][A-Za-z0-9_]*) \}')
# Port 979 (banjo-nx's sync): RENUT_TOOLS_NAMED_FUNCS=0: sub_<ADDRESS> only, and a call of a hooked function counted, as before.
NAMED_FUNCS = os.environ.get('RENUT_TOOLS_NAMED_FUNCS', '1') != '0'
_NAMED = None


def is_game(name):
    global _NAMED
    if GAME.match(name):
        return True
    if not NAMED_FUNCS:
        return False
    if _NAMED is None:
        path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'app', 'generated', 'renut_init.cpp')
        text = open(path, encoding='utf-8', errors='replace').read() if os.path.isfile(path) else ''
        _NAMED = {n for n in TABLE.findall(text) if not n.startswith('sub_')}
    base = name.split('.')[0]
    if base.startswith('__imp__'):
        base = base[len('__imp__'):]
    return base in _NAMED
COPY = re.compile(r'banjo::hot::n_|^inl_sub_|^tiny_sub_')
GAME_CODE = []  # tabletennis-nx (2026-12-27): --game-code, hand-written natives compiled in a file of their own
LINE = re.compile(r'^\s*([0-9a-f]+):\t(\S+)\s*(.*)$')
READS = ('st', 'cmp', 'cmn', 'cbz', 'cbnz', 'tst', 'tbz', 'tbnz', 'ccmp', 'ccmn', 'prf', 'b', 'msr', 'fcmp')


def writes(op, args):
    """does this instruction change x27? (its value stored somewhere is fine: the registers' address, handed on in a structure)"""
    if re.search(r'\[x27\](?:, )|\[x27[^\]]*\]!', args):
        return True
    if op.startswith(READS) and not op.startswith(('bic', 'bf')):
        return False
    r = [x.strip() for x in args.split(',')]
    return r[0] in ('x27', 'w27') or (op.startswith('ldp') and r[1] in ('x27', 'w27'))


def leaves_out(what):
    """a test for a function's name: the address ranges and expressions of --leave-out"""
    ranges, names = [], []
    for w in what:
        m = re.fullmatch(r'(?:0x)?([0-9A-Fa-f]{8})-(?:0x)?([0-9A-Fa-f]{8})', w)
        if m:
            ranges.append((int(m.group(1), 16), int(m.group(2), 16)))
        else:
            names.append(re.compile(w))

    def test(fn):
        m = re.search(r'sub_([0-9A-F]{8})', fn)
        return any(n.fullmatch(fn) for n in names) or bool(m) and any(a <= int(m.group(1), 16) <= b for a, b in ranges)
    return test


def look(lines, hooks=(), out=lambda fn: False):
    """(functions that write x27: their first such line; host functions that call the game: what). `out`: names that are passed over"""
    wrong, calls, fn, game, games = {}, collections.defaultdict(set), '', False, 0
    for l in lines:
        if l.endswith('>:\n'):
            fn = l[l.index('<') + 1:-3]
            game = bool(is_game(fn) or COPY.search(fn) or any(g.search(fn) for g in GAME_CODE)) and fn.split('.')[0] not in hooks
            if game and out(fn):
                game = None     # neither the game's nor the host's
            games += bool(game)
            continue
        m = LINE.match(l)
        if not m:
            continue
        op, args = m.group(2), m.group(3)
        if game and '27' in args and re.search(r'\b[xw]27\b', args) and fn not in wrong and writes(op, args):
            wrong[fn] = '%s %s' % (op, args)
        elif game is False and op in ('bl', 'b') and '<' in args:
            t = args[args.index('<') + 1:args.rindex('>')]
            # banjo-nx (2026-12-19): a hooked function's name is its hook, host code (the game's own is __imp__).
            if is_game(t) and (not NAMED_FUNCS or t.split('.')[0] not in hooks) and not out(t) and 'banjo::hand::' not in fn and 'xstart' not in fn:
                calls[fn].add(t)
    return wrong, calls, games


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('elf')
    ap.add_argument('--src', default=os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'app', 'src'))
    ap.add_argument('--objdump', default='C:/devkitPro/devkitA64/bin/aarch64-none-elf-objdump.exe')
    ap.add_argument('--leave-out', nargs='+', default=[], metavar='WHAT', help='functions that are not the game\'s: an address range or an expression for the name')
    ap.add_argument('--game-code', nargs='+', default=[], metavar='EXPR', help='names (demangled) that are the game\'s code too: '
                    'hand-written natives compiled in a file of their own, not inside a copy. Such a file needs rex/ppc/fixed_ctx.h after the '
                    'precompiled header; without it the compiler uses x27 and a native that calls the game hands it a wrong context '
                    '(Table Tennis: a crash only the Switch\'s own code showed)')
    a = ap.parse_args()
    GAME_CODE.extend(re.compile(e) for e in a.game_code)
    p = subprocess.Popen([a.objdump, '-d', '--no-show-raw-insn', '-C', a.elf], stdout=subprocess.PIPE, text=True, encoding='utf-8', errors='replace', bufsize=1 << 20)
    wrong, calls, games = look(p.stdout, unhooked_d3d_check.bound(a.src), leaves_out(a.leave_out))
    if not games:
        sys.exit('fixed_ctx_check: no function of the game in %s: not the unstripped program?' % a.elf)
    print('fixed_ctx_check: %d functions of the game; %d change x27, %d host functions call the game without RexGuestCall' % (games, len(wrong), len(calls)))
    for f, l in list(wrong.items())[:12]:
        print('  %s: %s' % (f[:110], l))
    for f, t in list(calls.items())[:12]:
        print('  %s calls %s' % (f[:110], ', '.join(sorted(t)[:3])))
    return 1 if wrong or calls else 0


if __name__ == '__main__':
    sys.exit(main())
