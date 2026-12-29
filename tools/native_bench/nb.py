#!/usr/bin/env python3
"""tabletennis-nx (2026-12-27): the bench for hand-written natives (app/src/cpu/hot/natives/n_<ID>.h).

  nb.py setup                    once for a port, and again after new recordings or a new code generation: gathers what the commands
        below need into out/bench and says what is missing. Another port's folders and names: tools/native_bench/bench.json.
  nb.py judge ID [--native "L1*25 L2*4" --copy "L1*100"] [--r3|--f1|--v1|--void] [--fuzz N] [--seconds N] [--keep A-B]   ALL OF IT, with a verdict: exact on every session's calls, on changed
        ones and with other words below r1; no refusal; what no recording ran; the cycles a call, 80 % or less (the passes a call
        of each loop that arm lists; paths gives the original's). Ends with PASS, FAIL or NOT JUDGED and says why.
        --keep A-B: words at these guest addresses are never changed (a sorted table that the game searches by halves).
  nb.py paths ID                 the original's blocks that no recorded call ran, and how often its loops go round.
  nb.py check ID [--fuzz N] [--stale] [--time] [--r3|--f1|--v1|--void] [--from captures2] [--verbose]   PC: every captured call (out/captures/sub_<ID>) and N
        changed ones through the game's own code and the native; memory, registers and store cards compared.
  nb.py pack ID [--fuzz N] [--seed S]   the calls of every session to out/ttr/, for the replay inside the game (tabletennis_replay)
  nb.py arm ID [--func REGEX]    Switch: cross-compiles the native with the game's flags; size, stack use, and every
        innermost loop's cost on a Cortex-A57 (llvm-mca), beside the loops of the machine copy it replaces.
  nb.py asm ID [--func REGEX]    ... its AArch64 listing.   nb.py copyasm ID   the machine copy's listing.
  nb.py ppc ID                   the original's PowerPC instructions with the recompiler's C++ (one function).
  nb.py calls ID                 what the original calls, and who calls it.
  nb.py returns ID               which registers it changes and its callers read after the call: what --r3, --f1, --v1 or --void must say.
        Any other register named here (this compiler may let a caller rely on one) must be left as the original leaves it.
  nb.py peek ID CASE ADDR [N]    N words (default 16) of a capture's memory at guest ADDR, hex and float, before and after.
  nb.py regs ID [CASE]           a capture's registers at the call (r1, r3-r10) and how many pages it touched. (peek and regs: session 1, or --from captures3.)

Each ID builds in out/bench/<ID>/, so several people can work at once on different IDs.
"""
import bisect, collections, concurrent.futures, glob, json, os, re, statistics, struct, subprocess, sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))).replace('\\', '/')
CLANG = 'C:/devkitPro/msys2/clang64/bin/clang++.exe'
MCA = 'C:/devkitPro/msys2/clang64/bin/llvm-mca.exe'
A64 = 'C:/devkitPro/devkitA64/bin/aarch64-none-elf-'
# What differs from port to port; bench.json beside this file overrides any of it.
CONFIG = {
    'raw': 'out/gen_raw_sync',              # the recompiler's output before tools/post_codegen.py: the instructions as comments
    'copy_elf': 'app/out/switch-decl/renut',  # a linked Switch build in which the functions are machine copies, not natives
    'switch_build': 'app/out/switch',       # a configured Switch build folder (build.ninja and its generated headers) ...
    'switch_host': '',                      # ... on this ssh host, if it is not this PC ...
    'switch_host_dir': '',                  # ... in this folder there (the port's root)
    'pc_build': 'app/out/pc',               # the PC build's folder: its generated headers, and the objects of the game's code in it
    'natives_cpp': 'tabletennis_natives.cpp',  # the port's file that includes the natives: they are compiled with its switches
}
if os.path.exists(os.path.dirname(os.path.abspath(__file__)) + '/bench.json'):
    CONFIG.update(json.load(open(os.path.dirname(os.path.abspath(__file__)) + '/bench.json', encoding='utf-8')))
COPY_ELF = os.environ.get('NB_COPY_ELF') or (f"{ROOT}/{CONFIG['copy_elf']}")
RAW = f"{ROOT}/{CONFIG['raw']}"
PC_BUILD = f"{ROOT}/{CONFIG['pc_build']}"
PC_FLAGS = ('--target=x86_64-pc-windows-msvc -fno-char8_t -march=x86-64-v2 -O3 -DNDEBUG -std=gnu++23 -D_DLL -D_MT -Xclang --dependent-lib=msvcrt -msse4.1 '
            '-ffp-contract=off -fno-strict-aliasing -gline-tables-only -gcodeview -fno-math-errno -w -fasync-exceptions').split()


PC_NINJA = ROOT + '/out/bench/pc_build.ninja'


def pc_defines():
    """The switches the PC build compiles the natives with, from its build.ninja: the base adds some with every sync."""
    if not os.path.exists(PC_NINJA): sys.exit('out/bench/pc_build.ninja is missing: run nb.py setup')
    s = open(PC_NINJA, encoding='utf-8', errors='replace').read()
    m = re.search(re.escape(CONFIG['natives_cpp']) + r'\.obj: .*?\n  DEFINES = ([^\n]*)', s, re.S)
    if not m: sys.exit(f"the PC build does not compile {CONFIG['natives_cpp']} ('natives_cpp' in bench.json)")
    return m.group(1).split() + ['-DTT_BENCH=1']


def setup():
    """out/bench: recomp.lib (the game's code for the PC), pc_build.ninja (its switches), switch_build.ninja and switch_inc (the Switch
    build's flags and generated headers), pages.bin (every page any recording holds)."""
    b = ROOT + '/out/bench'
    os.makedirs(b, exist_ok=True)
    lacking = []
    objs = sorted(glob.glob(f"{PC_BUILD}/CMakeFiles/renut_recomp.dir/generated/renut_recomp.*.obj"))
    objs = [o for o in objs if os.path.exists(f'{ROOT}/app/generated/{os.path.basename(o)[:-4]}')]  # not those an earlier code generation left
    if objs:
        open(b + '/recomp.rsp', 'w').write('\n'.join('"' + o + '"' for o in objs))
        fail(run([os.path.dirname(CLANG) + '/llvm-lib.exe', '/nologo', '/out:' + b + '/recomp.new', '@' + b + '/recomp.rsp']), 'making recomp.lib')
        os.replace(b + '/recomp.new', b + '/recomp.lib')
        print(f'recomp.lib: {len(objs)} objects of the PC build')
        for old in ('init.obj', 'raw_index.json'):
            if os.path.exists(f'{b}/{old}'): os.remove(f'{b}/{old}')
        import shutil
        found = [PC_BUILD + '/build.ninja']
        if CONFIG['switch_host']:  # the PC program may have been built there as well: the newer build file is the program's
            there = f"{CONFIG['switch_host']}:{CONFIG['switch_host_dir']}/{CONFIG['pc_build']}/build.ninja"
            if run(['scp', '-q', '-p', '-o', 'BatchMode=yes', there, b + '/pc_there.ninja']).returncode == 0: found.append(b + '/pc_there.ninja')
        found = [f for f in found if os.path.exists(f)]
        if found: shutil.copyfile(max(found, key=os.path.getmtime), PC_NINJA)
        else: lacking.append(f"{CONFIG['pc_build']}/build.ninja: configure the PC build first")
    else: lacking.append(f"{CONFIG['pc_build']}: build the port for the PC first")
    what = ['build_stamp', 'builtin_config', 'rexglue-sdk/include']
    if CONFIG['switch_host']:
        there = CONFIG['switch_host_dir'] + '/' + CONFIG['switch_build']
        os.makedirs(b + '/switch_inc', exist_ok=True)
        r = run(['scp', '-q', '-o', 'BatchMode=yes', f"{CONFIG['switch_host']}:{there}/build.ninja", b + '/switch_build.ninja'])
        for w in what:
            os.makedirs(os.path.dirname(f'{b}/switch_inc/{w}'), exist_ok=True)
            r2 = run(['scp', '-q', '-r', '-o', 'BatchMode=yes', f"{CONFIG['switch_host']}:{there}/{w}", os.path.dirname(f'{b}/switch_inc/{w}')])
            r = r2 if r2.returncode else r
        ok = r.returncode == 0
    else:
        import shutil
        src = f"{ROOT}/{CONFIG['switch_build']}"
        ok = os.path.exists(src + '/build.ninja')
        if ok:
            shutil.copy2(src + '/build.ninja', b + '/switch_build.ninja')
            for w in what: shutil.copytree(f'{src}/{w}', f'{b}/switch_inc/{w}', dirs_exist_ok=True)
    if ok: print('switch_build.ninja, switch_inc: the Switch build\'s flags and headers')
    elif os.path.exists(b + '/switch_build.ninja'): print('switch_build.ninja, switch_inc: kept as they are, no Switch build folder found')
    else: lacking.append(f"{CONFIG['switch_build']}/build.ninja: configure a Switch build first (arm, asm and judge's cycles need it)")
    if not os.path.exists(COPY_ELF): lacking.append(f"{CONFIG['copy_elf']}: a linked Switch build with the machine copies (arm, copyasm)")
    if not glob.glob(RAW + '/renut_recomp.*.cpp'): lacking.append(f"{CONFIG['raw']}: keep a copy of app/generated from before tools/post_codegen.py (ppc, calls, paths)")
    for h in ('tt_native_prelude.h', 'tt_simd.h'):
        if not os.path.exists(f'{ROOT}/app/src/cpu/hot/natives/{h}'): lacking.append(f'app/src/cpu/hot/natives/{h}: copy it from natives/tabletennis/fast')
    n = len(glob.glob(ROOT + '/out/captures/sub_*/*.bin'))
    if n: print(run([sys.executable, '-I', ROOT + '/tools/native_bench/pages.py'], cwd=ROOT).stdout.split(' [')[0].strip() + f' in {n} recorded calls')
    else: lacking.append('out/captures: record calls in the PC build (README.md, "Recording")')
    if len(sessions()) < 2: lacking.append('out/captures2: a second session, which no author looks at')
    for l in lacking: print('MISSING: ' + l)
    return 1 if lacking else 0


def switch_flags():
    """DEFINES and FLAGS of a copies' shard in the fast PC's Switch build."""
    s = open(ROOT + '/out/bench/switch_build.ninja', encoding='utf-8', errors='replace').read()
    i = s.index('banjo_hot_shard_0.cpp.obj: ')
    b = s[i:s.index('\n\n', i)]
    d = re.search(r'DEFINES = (.*)', b).group(1).split()
    f = re.search(r'FLAGS = (.*)', b).group(1).split()
    return d + ['-DTT_BENCH=1'], f


def includes(build):
    r = ROOT
    inc = [build + '/build_stamp', r + '/app', r + '/app/src', r + '/app/generated', r + '/sdk/thirdparty/imgui', r + '/app/src/me',
           r + '/app/src/me/masseffect', r + '/sdk/src/core', build + '/builtin_config', r + '/sdk/include',
           build + '/rexglue-sdk/include', r + '/sdk/thirdparty/simde', r + '/sdk/thirdparty/simde/simde',
           r + '/sdk/thirdparty/fmt/include', r + '/sdk/thirdparty/spdlog/include', r + '/sdk/thirdparty/xxHash',
           r + '/sdk/thirdparty/tomlplusplus/include']
    return ['-I' + i for i in inc]


def pc_env():
    """INCLUDE and LIB as vcvars64 sets them (tools/pc_env.bat), found by folder: vcvars itself takes seconds."""
    env = dict(os.environ)
    found = glob.glob('C:/Program Files*/Microsoft Visual Studio/*/*/VC/Tools/MSVC/*')
    if not found: sys.exit('no Visual Studio C++ tools under C:/Program Files*/Microsoft Visual Studio (pc_env in nb.py)')
    vc = max(found, key=lambda v: [int(x) for x in re.findall(r'\d+', os.path.basename(v))])
    kit = 'C:/Program Files (x86)/Windows Kits/10'
    ver = sorted(os.path.basename(v) for v in glob.glob(kit + '/Include/10.*') if os.path.isdir(v + '/ucrt'))[-1]
    env['INCLUDE'] = ';'.join([vc + '/include'] + [f'{kit}/Include/{ver}/{k}' for k in ('ucrt', 'shared', 'um', 'winrt')])
    env['LIB'] = ';'.join([vc + '/lib/x64', f'{kit}/Lib/{ver}/ucrt/x64', f'{kit}/Lib/{ver}/um/x64'])
    return env


def run(cmd, **kw):
    return subprocess.run(cmd, capture_output=True, text=True, errors='replace', **kw)


def write_if_new(path, text):
    if not os.path.exists(path) or open(path, encoding='utf-8').read() != text:
        open(path, 'w', encoding='utf-8', newline='\n').write(text)


def newer(out, deps):
    return not os.path.exists(out) or any(os.path.getmtime(d) > os.path.getmtime(out) for d in deps if os.path.exists(d))


def native_deps(ID):
    """The native's own header and the shared ones (anything here not named n_<another ID>.h)."""
    h = glob.glob(ROOT + '/app/src/cpu/hot/natives/*.h')
    return [p for p in h if not os.path.basename(p).startswith('n_') or os.path.basename(p) == f'n_{ID}.h']


def tu(ID, d):
    p = f'{d}/native.cpp'
    write_if_new(p, f'''#define REX_GUEST_TU 1
#include "cpu/hot/natives/tt_native_prelude.h"
#include "cpu/hot/natives/n_{ID}.h"
#if defined(_WIN32)
REX_EXTERN(__imp__sub_{ID});
extern "C" void tt_bench_original(PPCContext& ctx, uint8_t* base) {{ __imp__sub_{ID}(ctx, base); }}
extern "C" bool tt_bench_native(PPCContext& ctx, uint8_t* base) {{ return tt::native::n_{ID}(ctx, base); }}
#else
bool (*tt_bench_keep)(PPCContext&, uint8_t*) = &tt::native::n_{ID};
#endif
''')
    return p


def fail(r, what):
    if r.returncode:
        text = (r.stderr + r.stdout).replace(ROOT + '/', '')
        sys.exit(f'{what} failed:\n' + '\n'.join(l for l in text.splitlines() if l.strip())[:6000])


def build_pc(ID, more=(), name='replay'):
    d = f'{ROOT}/out/bench/{ID}'
    os.makedirs(d, exist_ok=True)
    src = tu(ID, d)
    flags = pc_defines() + PC_FLAGS + includes(PC_BUILD)
    shared = ROOT + '/out/bench/replay.obj'
    if newer(shared, [ROOT + '/tools/native_bench/replay.cpp', PC_NINJA]):
        tmp = f'{d}/replay.obj'
        fail(run([CLANG, *flags, '-c', ROOT + '/tools/native_bench/replay.cpp', '-o', tmp], env=pc_env()), 'compiling the bench')
        os.replace(tmp, shared)
    stubs = ROOT + '/out/bench/stubs.obj'
    if newer(stubs, [ROOT + '/tools/native_bench/stubs.cpp']):
        tmp = f'{d}/stubs.obj'
        fail(run([CLANG, '--target=x86_64-pc-windows-msvc', '-O2', '-D_DLL', '-D_MT', '-c', ROOT + '/tools/native_bench/stubs.cpp', '-o', tmp],
                 env=pc_env()), 'compiling the stubs')
        os.replace(tmp, stubs)
    init = ROOT + '/out/bench/init.obj'  # PPCFuncMappings: what an indirect call can reach
    if not os.path.exists(init):
        tmp = f'{d}/init.obj'
        fail(run([CLANG, *flags, '-c', ROOT + '/app/generated/renut_init.cpp', '-o', tmp], env=pc_env()), 'compiling the function list')
        os.replace(tmp, init)
    hooks = ROOT + '/out/bench/hooks.obj'
    if newer(hooks, [ROOT + '/tools/native_bench/hooks.cpp', PC_NINJA]):
        tmp = f'{d}/hooks.obj'
        fail(run([CLANG, *flags, '-c', ROOT + '/tools/native_bench/hooks.cpp', '-o', tmp], env=pc_env()), 'compiling the hooks')
        os.replace(tmp, hooks)
    obj = f'{d}/native.obj'
    if newer(obj, [src, *native_deps(ID), PC_NINJA]):
        fail(run([CLANG, *flags, '-c', src, '-o', obj], env=pc_env()), 'compiling the native for the PC')
    exe = f'{d}/{name}.exe'
    lib = ROOT + '/out/bench/recomp.lib'
    if newer(exe, [obj, shared, stubs, init, hooks, lib, *more]):
        r = run([CLANG, '--target=x86_64-pc-windows-msvc', '-fuse-ld=lld', '-nostartfiles', '-nostdlib', '-gcodeview', shared, obj, *more, stubs, init, hooks, lib, '-Wl,/subsystem:console',
                 '-Wl,/force:unresolved', '-Wl,/opt:ref', '-Wl,/debug:none', f'-Wl,/map:{d}/{name}.map', '-lmsvcrt', '-lucrt', '-lvcruntime', '-lmsvcprt', '-lkernel32',
                 '-loldnames', '-o', exe], env=pc_env())
        if not os.path.exists(exe) or 'error:' in r.stderr and 'undefined symbol' not in r.stderr:
            fail(r, 'linking') if r.returncode else None
        write_if_new(f'{d}/unresolved.txt', '\n'.join(sorted(set(re.findall(r'undefined symbol: (.*)', r.stderr)))))
    return exe


def named(ID, text):
    """'rva 1402A75' with the function it lies in, from the linker's map."""
    if 'rva ' not in text: return text
    at = []
    for l in open(f'{ROOT}/out/bench/{ID}/replay.map', encoding='utf-8', errors='replace'):
        m = re.match(r'^ [0-9a-f]{4}:[0-9a-f]{8} +(\S+) +([0-9a-f]{16})', l)
        if m: at.append((int(m.group(2), 16) - 0x140000000, m.group(1)))
    at.sort()
    keys = [a for a, _ in at]

    def one(m):
        v = int(m.group(1), 16)
        i = bisect.bisect_right(keys, v) - 1
        return m.group(0) + (f' ({at[i][1]}+{v - at[i][0]:#x})' if 0 <= i and v - at[i][0] < 0x40000 else '')
    return re.sub(r'rva ([0-9A-F]+)', one, text)


def sessions(ID=None):
    """The folders of recordings under out/, oldest first: captures, captures2, captures3 ... (those that hold calls of ID)."""
    found = [d for d in os.listdir(ROOT + '/out') if re.fullmatch(r'captures\d*', d)]
    return sorted((d for d in found if ID is None or os.path.isdir(f'{ROOT}/out/{d}/sub_{ID}')), key=lambda d: int(d[8:] or 1))


def check(ID, args):
    exe = build_pc(ID)
    where = 'captures'
    if '--from' in args:  # another folder of recordings under out/ (captures2, captures3 ...: later sessions)
        i = args.index('--from')
        where = args[i + 1]
        args = args[:i] + args[i + 2:]
    returns = returned(ID, args)
    print(said_returned(ID, returns))
    args = [a for a in args if a not in (*RETURNS, '--void')] + (returns or [])
    r = run([exe, f'{ROOT}/out/{where}/sub_{ID}', *args])
    print(named(ID, (r.stdout + r.stderr).rstrip()))
    if r.returncode not in (0, 1): print('exit', hex(r.returncode & 0xFFFFFFFF))
    return r.returncode


RETURNS = ('--r3', '--f1', '--v1')


def returned(ID, args=()):
    """What the function returns: --r3, --f1, --v1 or --void in args, else exact= in its line of hand.txt. None: nobody says."""
    said = [a for a in RETURNS if a in args]
    if said or '--void' in args: return said
    m = re.search(rf'(?m)^(?:sub_)?{ID}\b([^#\n]*)', open(f'{ROOT}/app/src/cpu/hot/hand.txt', encoding='utf-8').read())
    if not m: return None
    e = re.search(r'\bexact=(\S+)', m.group(1))
    return [f'--{x}' for x in (e.group(1).split(',') if e else []) if f'--{x}' in RETURNS]


def said_returned(ID, returns):
    return ('the return value: NOT COMPARED, say what it returns: --r3, --f1, --v1 or --void (nb.py returns shows it)' if returns is None else
            'the return value: ' + (' '.join(a[2:] for a in returns) + ' compared' if returns else 'none, as hand.txt or --void says'))


def pack(ID, args):
    """out/ttr/sub_<ID>_<session>.ttr: the calls for the replay inside the game (tabletennis_replay). They hold game memory."""
    out = f'{ROOT}/out/ttr'
    os.makedirs(out, exist_ok=True)
    if '--fuzz' not in args: args = [*args, '--fuzz', '1500']
    if '--pack-cases' not in args: args = [*args, '--pack-cases', '1000']
    bad = 0
    only = None  # --from S: that session alone
    if '--from' in args:
        i = args.index('--from')
        only, args = args[i + 1], [*args[:i], *args[i + 2:]]
    for where in [only] if only else sessions(ID):
        bad |= check(ID, ['--from', where, *args, '--pack', f'{out}/sub_{ID}_{where[8:] or 1}.ttr', '--pack-id', ID])
    return bad


def build_arm(ID):
    d = f'{ROOT}/out/bench/{ID}'
    os.makedirs(d, exist_ok=True)
    src = tu(ID, d)
    obj = f'{d}/native.o'
    if newer(obj, [src, *native_deps(ID)]):
        de, fl = switch_flags()
        inc = includes(ROOT + '/out/bench/switch_inc') + ['-isystem', 'C:/devkitPro/libnx/include', '-isystem', 'C:/devkitPro/portlibs/switch/include']
        fail(run([A64 + 'g++.exe', *de, *fl, '-w', *inc, '-c', src, '-o', obj]), 'cross-compiling the native')
    return obj


BR = re.compile(r'^(b|b\.\w+|cbz|cbnz|tbz|tbnz)$')


def listing(path, want=None, rng=None):
    """{name: [(address, text, target)]} of an object's functions."""
    cmd = [A64 + 'objdump.exe', '-d', '-r', '-C', '--no-show-raw-insn']
    if rng: cmd += [f'--start-address={rng[0]:#x}', f'--stop-address={rng[1]:#x}']
    out = {}
    name = None
    for l in run(cmd + [path]).stdout.splitlines():
        m = re.match(r'^([0-9a-f]+) <(.*)>:$', l)
        if m:
            name = m.group(2)
            out[name] = []
            continue
        m = re.match(r'^\s+([0-9a-f]+):\t(.*)', l)
        if m and name and not re.match(r'^\s*R_AARCH64', m.group(2)):
            text = re.sub(r'\s*//.*', '', m.group(2))
            op = text.split()[0]
            t = None
            if BR.match(op):
                q = re.search(r'\b([0-9a-f]+)(?: <|$)', text)
                t = int(q.group(1), 16) if q else None
            out[name].append((int(m.group(1), 16), re.sub(r'\s*<.*', '', text), t))
    return {k: v for k, v in out.items() if v and (not want or re.search(want, k))}


def mca(ins, it=60):
    body = []
    for i in ins:
        op = i.split()[0]
        if BR.match(op) or op in ('bl', 'blr', 'ret', 'br', 'udf', 'nop'): continue
        if op in ('adrp', 'adr'): i = 'mov ' + i.split()[1].rstrip(',') + ', #0'
        body.append(re.sub(r'#0x([0-9a-f]+)', lambda m: '#' + str(int(m.group(1), 16)), i))
    if not body: return 0.0, 0
    r = subprocess.run([MCA, '-mtriple=aarch64', '-mcpu=cortex-a57', f'-iterations={it}', '-instruction-info=0', '-resource-pressure=0'],
                       input='\n'.join(body) + '\n', capture_output=True, text=True)
    m = re.search(r'Total Cycles:\s+(\d+)', r.stdout)
    if not m: return -1.0, len(body)
    return int(m.group(1)) / it, len(body)


def loops(ins):
    """Loops as (first index, last index): each backward branch's target with its nearest such branch. Branches back from the
    out-of-line blocks behind a function's end (a rare path returning into the loop) are left out: targets inside a loop."""
    at = {a: i for i, (a, _, _) in enumerate(ins)}
    back = [(at[t], i) for i, (a, _, t) in enumerate(ins) if t in at and at[t] <= i]
    last = {}
    for s, e in back: last[s] = min(e, last.get(s, 1 << 30))
    out = []
    for s, e in sorted(last.items()):
        # a real loop: entered from above by falling through or by a jump to its test; a rare block's way back starts behind a
        # ret or an unconditional branch and holds nothing but that block
        if any(s2 < s <= e2 and e > e2 for s2, e2 in out): continue
        out.append((s, e))
    return out


def report(funcs, title):
    print(title)
    for name, ins in funcs.items():
        ops = collections.Counter(i.split()[0] for _, i, _ in ins)
        spill = sum(1 for _, i, _ in ins if '[sp' in i)
        frame = sum(int(x, 0) for _, i, _ in ins for x in re.findall(r'^sub\s+sp, sp, #(\S+)', i))
        calls = ops['bl'] + ops['blr']
        print(f'  {name[:110]}\n    {len(ins)} instructions, {spill} of them on the stack, frame {frame}, {calls} calls')
        L = loops(ins)
        for k, (s, e) in enumerate(L, 1):
            body = [t for _, t, _ in ins[s:e + 1]]
            if len(body) < 4: continue
            c, n = mca(body)
            fp = sum(1 for t in body if re.match(r'f[a-z]', t) and '.4s' in t or re.match(r'f(add|sub|mul|madd|msub|div|sqrt)', t))
            sp = sum(1 for t in body if '[sp' in t)
            inner = sum(1 for s2, e2 in L if (s2, e2) != (s, e) and s <= s2 and e2 <= e)
            print(f'    L{k}: loop at +{ins[s][0] - ins[0][0]:#x}' + (f' (with {inner} loops in it, each counted once)' if inner else '') + f': {len(body)} instructions ({fp} float, {sp} stack): {c:.0f} A57 cycles a pass')


def symbols(elf):
    out = run([A64 + 'nm.exe', '-S', '-C', '--defined-only', elf]).stdout
    return [(int(p[0], 16), int(p[1], 16), p[3]) for p in (l.split(' ', 3) for l in out.splitlines()) if len(p) == 4 and p[2] in 'tTwW']


def copy_ranges(ID):
    s = [x for x in symbols(COPY_ELF) if x[2] == 'sub_' + ID or f'f_sub_{ID}<' in x[2]]
    s = [x for x in s if x[2] == 'sub_' + ID or f'n_{ID}::' in x[2]] or s      # not the one built into a caller: it takes its arguments another way
    return sorted(s, key=lambda x: -x[1])[:1]


def arm(ID, func):
    report(listing(build_arm(ID), func or rf'n_{ID}|{ID}'), 'THE NATIVE (Switch flags)')
    for a, z, n in copy_ranges(ID):
        report(listing(COPY_ELF, None, (a, a + z)), 'THE MACHINE COPY IT REPLACES (switch-decl)')
    print('A pass of an innermost loop, in cycles, straight line (no cache misses, branches taken as they stand): multiply '
          'by the real pass counts. Compare the cost per item, not per pass.')


def find_raw(ID):
    idx = ROOT + '/out/bench/raw_index.json'
    if not os.path.exists(idx):
        t = {}
        for f in glob.glob(RAW + '/renut_recomp.*.cpp'):
            s = open(f, encoding='utf-8', errors='replace').read()
            for m in re.finditer(r'^DEFINE_REX_FUNC\((\w+)\) \{', s, re.M): t[m.group(1)] = (os.path.basename(f), m.start())
        json.dump(t, open(idx, 'w'))
    t = json.load(open(idx))
    return t.get('sub_' + ID)


def raw(ID):
    w = find_raw(ID)
    if not w: sys.exit('no such function')
    s = open(f'{RAW}/{w[0]}', encoding='utf-8', errors='replace').read()
    e = s.index('\n}\n', w[1])
    return s[w[1]:e + 3]


def ppc(ID):
    print(re.sub(r'^\tPPC\w+ \w+\{\};\n', '', raw(ID), flags=re.M))


def calls(ID):
    s = raw(ID)
    print('calls:', ', '.join(sorted(set(re.findall(r'\b(sub_[0-9A-F]{8}|__imp__\w+)\(ctx, base\)', s)))) or 'nothing')
    print('indirect calls:', s.count('REX_CALL_INDIRECT_FUNC'))
    who = []
    for f in glob.glob(RAW + '/renut_recomp.*.cpp'):
        t = open(f, encoding='utf-8', errors='replace').read()
        if f'sub_{ID}(ctx, base)' not in t: continue
        heads = [(m.start(), m.group(1)) for m in re.finditer(r'^DEFINE_REX_FUNC\((\w+)\)', t, re.M)]
        for m in re.finditer(rf'\bsub_{ID}\(ctx, base\)', t):
            who.append(heads[bisect.bisect_right(heads, (m.start(), 'z')) - 1][1])
    print('called by:', ', '.join(f'{k} x{v}' for k, v in collections.Counter(who).most_common(20)) or 'nobody directly')


def uses(line, reg):
    """(does this line of the recompiler's C++ read ctx.reg, does it write it)"""
    c = line.split('//')[0]
    if f'ctx.{reg}.' not in c: return False, False
    m = re.match(rf'\s*ctx\.{reg}\.\w+(?:\[\d+\])? = (.*)', c)
    if m: return f'ctx.{reg}.' in m.group(1), True
    m = re.match(rf'\s*simde_mm_store\w*\([^,]*ctx\.{reg}\.[^,]*,(.*)', c)
    if m: return f'ctx.{reg}.' in m.group(1), True
    return True, False


def after(body, at, reg):
    """What happens first to ctx.reg from line `at` on, over every path: {('read', the line), ('call', who), ('return', '')}; nothing: it is dead."""
    labels = {m.group(1): k for k, m in ((k, re.match(r'^loc_(\w+):', l)) for k, l in enumerate(body)) if m}
    seen, todo, out = set(), [at], set()
    while todo:
        k = todo.pop()
        while k not in seen:
            seen.add(k)
            if k >= len(body):
                out.add(('return', ''))
                break
            l = body[k]
            m = re.match(r'\s*(sub_\w{8}|__\w+)\(ctx, base\);', l)
            if m and not re.match('__(save|rest)', m.group(1)) or 'REX_CALL_INDIRECT' in l:
                out.add(('call', m.group(1) if m else 'an indirect call'))
                break
            read, write = uses(l, reg)
            text = body[k - 1].strip() if body[k - 1].startswith('\t// ') else ''
            if text == f'// mr {reg},{reg}' or at == 0 and re.match(rf'// std {reg},\d+\(r1\)$', text):
                read = write = False  # a filler; a function with a variable number of arguments keeps all of them on entry
            if read: out.add(('read', body[k - 1].strip()[3:] if body[k - 1].startswith('\t// ') else l.strip()))
            if read or write: break
            g = re.search(r'goto loc_(\w+);', l)
            if g and g.group(1) in labels: todo.append(labels[g.group(1)])
            if re.search(r'\breturn;', l): out.add(('return', ''))
            if re.match(r'\s*(goto \w+|return);', l): break
            k += 1
    return out


def returns(ID):
    """Which registers a caller reads after the call, as far as direct calls show it: the result, and whatever the game's compiler let
    a caller rely on (with link-time code generation it knows what a callee leaves alone)."""
    funcs, sites = {}, collections.defaultdict(list)
    for f in glob.glob(RAW + '/renut_recomp.*.cpp'):
        for m in re.finditer(r'^DEFINE_REX_FUNC\((\w+)\) \{\n(.*?)^\}\n', open(f, encoding='utf-8', errors='replace').read(), re.M | re.S):
            funcs[m.group(1)] = m.group(2).split('\n')
    for n, b in funcs.items():
        for k, l in enumerate(b):
            m = re.search(r'\bsub_(\w{8})\(ctx, base\);', l) if '(ctx, base);' in l else None
            if m: sites[m.group(1)].append((n, k))
    argument = {}

    def takes(fn, reg, depth=0):  # is reg an argument of fn? None: cannot tell
        if (fn, reg) in argument: return argument[fn, reg]
        argument[fn, reg] = False
        if fn not in funcs: v = None
        else:
            o = after(funcs[fn], 0, reg)
            v = any(k == 'read' for k, _ in o)
            if not v:
                deep = [takes(x, reg, depth + 1) if x in funcs and depth < 6 else None for k, x in o if k == 'call']
                v = True if True in deep else None if None in deep else False
        argument[fn, reg] = v
        return v
    writes = {}

    def written(fn):  # by fn and what it calls: None = it calls something unknown
        todo, seen, out, unknown = [fn], set(), set(), False
        while todo:
            x = todo.pop()
            if x in seen: continue
            seen.add(x)
            if x not in funcs:
                unknown = unknown or not re.match('__(save|rest)', x)
                continue
            if x not in writes:
                t = '\n'.join(l.split('//')[0] for l in funcs[x])
                writes[x] = (set(re.findall(r'ctx\.(\w+)\.\w+(?:\[\d+\])? = ', t)) | set(re.findall(r'simde_mm_store\w*\([^,;]*ctx\.(\w+)\.', t)),
                             set(re.findall(r'\b(sub_\w{8}|__\w+)\(ctx, base\)', t)), 'REX_CALL_INDIRECT' in t)
            w, c, ind = writes[x]
            out |= w
            todo += c
            unknown = unknown or ind
        return out, unknown
    own, unknown = written('sub_' + ID)
    main_ = ('r3', 'f1', 'v1')
    others = [f'r{i}' for i in (0, *range(4, 12))] + [f'f{i}' for i in (0, *range(2, 14))] + [f'v{i}' for i in (0, *range(2, 14), *range(32, 64))] + [f'cr{i}' for i in (0, 1, 5, 6, 7)] + ['ctr', 'xer']
    if not sites[ID]: print('nobody calls it directly: look at who reads its address (a vtable, a table of functions)')
    for reg in (*main_, *others):
        if reg not in own and not unknown: continue  # the original leaves it as it was, and so does a native
        found, doubt, seen, todo = [], [], set(), [(ID, 0)]
        while todo:
            fn, up = todo.pop()
            if fn in seen: continue
            seen.add(fn)
            if up and not sites[fn]: doubt.append(f'sub_{fn} hands it on to callers that call by address')
            for n, k in sites[fn]:
                for kind, x in after(funcs[n], k + 1, reg):
                    if kind == 'read': found.append(f'{n}: {x}')
                    elif kind == 'return': todo.append((n[4:], up + 1)) if up < 4 and n.startswith('sub_') else doubt.append(f'{n} hands it on')
                    else:
                        t = takes(x, reg)
                        if t: found.append(f'{n}: an argument of {x}')
                        elif t is None: doubt.append(f'{n}: may be an argument of {x}')
        found, doubt = sorted(set(found)), sorted(set(doubt))
        if reg not in main_ and not found: continue
        if reg not in own: reg += ' (written by a callee, if at all)'
        print(f'{reg}: ' + (f'READ after the call by {len(found)}: ' + '; '.join(found[:4]) if found else
                            f'nobody seen to read it, {len(doubt)} places cannot be told: ' + '; '.join(doubt[:3]) if doubt else 'nobody reads it'))


def functions_of(text):
    return set(re.findall(r'\bsub_([0-9A-F]{8})\(ctx, base\)', text))


def blocks_of(ID, first, counted):
    """The original's text with a counter at the start of every block (numbers from `first`), and the blocks: [address, instructions,
    how it is entered]. Every instruction is one comment line of the recompiler's text, four bytes of code."""
    out, blocks = [], []
    at, last, wrong = int(ID, 16), '', 0

    def start(how):
        if blocks and blocks[-1][0] == at: return
        blocks.append([at, 0, how])
        out.append(f'\ttt_hits[{first + len(blocks) - 1}]++;')
    lines = raw(ID).splitlines()
    begun = False
    for l in lines[1:-1]:
        m = re.match(r'^loc_([0-9A-F]{8}):', l)
        if m:
            wrong += int(m.group(1), 16) != at and not last.startswith('bctr')  # (a jump table lies behind that one)
            at = int(m.group(1), 16)
            out.append(l + ';')
            start('a jump')
            continue
        if l.startswith('\t// '):
            if not begun:
                begun = True
                start('the call')
            blocks[-1][1] += 1
            last = l[4:].strip()
            at += 4
        for c in counted:
            l = l.replace(f'sub_{c}(ctx, base)', f'tt_counted_{c}(ctx, base)')
        out.append(l)
        if re.match(r'^\t+if \(.*\) (goto \w+|return);', l): start(f'not taking `{last}`')
    return '\n'.join(out), blocks, wrong


def back_jumps(ID):
    """The original's loops: {the first block's address}."""
    at, out = int(ID, 16), set()
    for l in raw(ID).splitlines():
        m = re.match(r'^loc_([0-9A-F]{8}):', l)
        if m: at = int(m.group(1), 16)
        if l.startswith('\t// '): at += 4
        m = re.search(r'goto loc_([0-9A-F]{8});', l)
        if m and int(m.group(1), 16) < at: out.add(int(m.group(1), 16))
    return out


def replaced(ID):
    """The functions whose work the native does itself: the original and what it calls, but for what the native calls too, what the
    renderer replaces (hooks.cpp) and what the bench lacks."""
    code = ''
    for p in native_deps(ID): code += re.sub(r'//.*', '', open(p, encoding='utf-8').read()) if os.path.basename(p).startswith('n_') else ''
    theirs = set(re.findall(r'sub_([0-9A-F]{8})', code)) - {ID}
    theirs |= set(re.findall(r'HOOK\(([0-9A-F]{8})\)', open(ROOT + '/tools/native_bench/hooks.cpp', encoding='utf-8').read()))
    seen, todo = [], [ID]
    while todo and len(seen) < 40:
        x = todo.pop(0)
        if x in seen or (x != ID and x in theirs) or not find_raw(x): continue
        seen.append(x)
        todo += sorted(functions_of(raw(x)))
    return seen


def count_paths(ID):
    """[(function, its blocks, the first one's number)], and a list of counts for each recorded call that runs in the bench."""
    d = f'{ROOT}/out/bench/{ID}'
    ids = replaced(ID)
    text, funcs, n = [], [], 0
    for x in ids:
        body, blocks, wrong = blocks_of(x, n, ids)
        if wrong: print(f'  (sub_{x}: {wrong} labels are not where the count of instructions puts them: addresses in it are rough)')
        text.append(f'extern "C" void tt_counted_{x}(PPCContext& __restrict ctx, uint8_t* base) {{\n{body}\n}}\n')
        funcs.append((x, blocks, n))
        n += len(blocks)
    called = sorted(set(re.findall(r'\b((?:sub_[0-9A-F]{8}|__\w+))\(ctx, base\)', '\n'.join(text))))
    head = '#define REX_GUEST_TU 1\n#include "renut_pch.h"\n' + f'static uint64_t tt_hits[{n}];\n'
    head += 'extern "C" uint64_t* tt_bench_blocks(uint32_t* n) { return *n = %d, tt_hits; }\n' % n
    head += ''.join(f'REX_EXTERN({c});\n' for c in called)
    head += ''.join(f'extern "C" void tt_counted_{x}(PPCContext& __restrict ctx, uint8_t* base);\n' for x in ids)
    src, obj = f'{d}/paths.cpp', f'{d}/paths.obj'
    build_pc(ID)
    write_if_new(src, head + '\n'.join(text) + f'extern "C" void tt_bench_counted(PPCContext& ctx, uint8_t* base) {{ tt_counted_{ID}(ctx, base); }}\n')
    if newer(obj, [src]):
        fail(run([CLANG, *pc_defines(), *PC_FLAGS, *includes(PC_BUILD), '-c', src, '-o', obj], env=pc_env()), 'compiling the counted original')
    exe = build_pc(ID, [obj], 'paths')
    calls_, notes = [], []
    for where in sessions(ID):
        r = run([exe, f'{ROOT}/out/{where}/sub_{ID}', '--paths'])
        calls_ += [[int(v) for v in l.split()[2:]] for l in r.stdout.splitlines() if l.startswith('BLOCKS ')]
        notes += [where + ': ' + l[7:] for l in r.stdout.splitlines() if l.startswith('PATHS: ')] or [f'{where}: no result: {(r.stdout + r.stderr)[-300:]}']
    return funcs, calls_, notes


def paths(ID, quiet=False):
    """Prints what no recorded call ran and the loops' passes; returns (instructions never run, all)."""
    funcs, runs, notes = count_paths(ID)
    for n in notes: print('  ' + n)
    if not runs: return None
    never = total = 0
    for x, blocks, first in funcs:
        hit = [sum(c[first + i] for c in runs) for i in range(len(blocks))]
        size = sum(b[1] for b in blocks)
        miss = sum(b[1] for b, h in zip(blocks, hit) if not h)
        total += size
        never += miss
        if not hit[0]:
            print(f'  sub_{x}: never called ({size} instructions)')
            continue
        print(f'  sub_{x}: {size} instructions, {miss} never run by a recorded call' + (':' if miss else ''))
        i = 0
        while i < len(blocks):
            if hit[i]:
                i += 1
                continue
            k = i
            while k < len(blocks) and not hit[k]: k += 1
            n = sum(b[1] for b in blocks[i:k])
            print(f'    {blocks[i][0]:08X}-{blocks[k - 1][0] + 4 * blocks[k - 1][1] - 4:08X}  {n:4d} instructions, entered by {blocks[i][2]}')
            i = k
        if quiet: continue
        loops_ = back_jumps(x)
        for i, b in enumerate(blocks):
            if b[0] in loops_ and hit[i]:
                v = [c[first + i] for c in runs]
                print(f'    loop at {b[0]:08X}: {statistics.mean(v):.4g} passes a call (median {statistics.median(v):g}, {min(v)} to {max(v)})')
    return never, total


def cost(funcs, spec):
    """Cycles a call: each loop's pass times its passes ("L1*25 L3*4"), and all code outside the named loops once ("once": no loop)."""
    want = {int(k): float(n) for k, n in re.findall(r'L(\d+)\*([\d.]+)', spec)}
    name, ins = max(funcs.items(), key=lambda kv: len(kv[1]))
    L = loops(ins)
    if (not want and spec.strip() != 'once') or max(want, default=0) > len(L): sys.exit(f'"{spec}": loops are L1 to L{len(L)} (nb.py arm {name})')
    inside, sum_ = set(), 0.0
    for k, n in want.items():
        s, e = L[k - 1]
        inner = {i for j in want if j != k for i in range(L[j - 1][0], L[j - 1][1] + 1) if s <= L[j - 1][0] and L[j - 1][1] <= e}
        body = [i for i in range(s, e + 1) if i not in inner]  # a named loop inside is counted by its own passes
        inside |= set(range(s, e + 1))
        sum_ += n * mca([ins[i][1] for i in body])[0]
    rest = [ins[i][1] for i in range(len(ins)) if i not in inside]
    return sum_, mca(rest)[0]


def judge(ID, args):
    def value(flag, default=None):
        return args[args.index(flag) + 1] if flag in args else default
    fuzz = value('--fuzz', '20000')
    returns = returned(ID, args)
    exe = build_pc(ID)
    jobs = [(w, k) for k, w in enumerate(sessions(ID), 1)]
    keep = [x for i, a in enumerate(args[:-1]) if a == '--keep' for x in ('--keep', args[i + 1])]
    jobs += [(w, len(jobs) + 1 + k) for k, (w, _) in enumerate(jobs[:max(0, 3 - len(jobs))])]  # three seeds at least
    if not jobs: sys.exit(f'no recorded call of sub_{ID} under out/captures*')
    with concurrent.futures.ThreadPoolExecutor(4) as pool:
        outs = list(pool.map(lambda j: run([exe, f'{ROOT}/out/{j[0]}/sub_{ID}', *(returns or []), *keep, '--stale', '--fuzz', fuzz, '--seed', str(j[1]), '--seconds', value('--seconds', '40')]), jobs))
    bad, open_ = [], []
    print(said_returned(ID, returns))
    if returns is None: open_.append(said_returned(ID, returns))
    for (w, seed), r in zip(jobs, outs):
        text = named(ID, r.stdout + r.stderr)
        for key, what in (('REAL CALLS', 'recorded calls'), ('OTHER WORDS BELOW r1', 'calls with other words below r1'), ('FUZZED CALLS', 'changed calls')):
            m = re.search(key + r': (\d+) equal, (\d+) differ, (\d+) declined, (\d+) native faults', text)
            if not m:
                bad.append(f'{w}, seed {seed}: no result for the {what}: {text[-300:]}')
                continue
            eq, di, de, fa = map(int, m.groups())
            print(f'{w}, seed {seed}: {what}: {eq} equal, {di} differ, {de} refused, {fa} faults')
            nan = re.search(r'ONLY NANS: in (\d+)', text) if key == 'FUZZED CALLS' else None
            if nan:
                di -= int(nan.group(1))
                open_.append(f'in {nan.group(1)} changed calls ({w}, seed {seed}) nothing differs but which NaN is left where two meet: allowed, say so in the comment')
            if key == 'FUZZED CALLS' and eq + int(m.group(2)) + de + fa < int(fuzz) // 2:
                open_.append(f'{eq + int(m.group(2)) + de + fa} changed calls ({w}, seed {seed}) in the time given: --seconds N for more')
            if di or fa: bad.append(f'{di} {what} differ and {fa} fault ({w}, seed {seed})')
            if de and key != 'FUZZED CALLS': bad.append(f'{de} {what} are refused ({w}): the machine copy does them')
            if de and key == 'FUZZED CALLS': open_.append(f'{de} of {eq + di + de + fa} changed calls are refused: can the game make such a call?')
            if key == 'REAL CALLS' and eq + di + de + fa == 0: bad.append(f'no recorded call runs in the bench ({w})')
    if len({w for w, _ in jobs}) < 2: open_.append('only one session of recordings: record a second one (out/captures2), which nobody looks at while writing')
    header = open(f'{ROOT}/app/src/cpu/hot/natives/n_{ID}.h', encoding='utf-8').read()
    declines = [i for i, l in enumerate(header.splitlines(), 1) if 'return false' in re.sub(r'//.*', '', l)]
    if declines: print(f'the native can refuse a call at line {", ".join(map(str, declines))}: count them in the game (tabletennis_native_timing)')
    print('what no recorded call ran:')
    p = paths(ID, quiet=True)
    if p is None: open_.append('the paths could not be counted')
    elif p[0]: open_.append(f'{p[0]} of {p[1]} instructions of the original were never run by a recorded call: the native\'s answer there is unproven')
    if value('--native') and value('--copy'):
        a, a1 = cost(listing(build_arm(ID), rf'n_{ID}|{ID}'), value('--native'))
        rng = copy_ranges(ID)
        b, b1 = cost(listing(COPY_ELF, None, (rng[0][0], rng[0][0] + rng[0][1])), value('--copy')) if rng else (0, 0)
        if not rng: open_.append('no machine copy in COPY_ELF to compare with')
        else:
            # The code outside the loops holds rare paths as well, so it is held against the native only: a range, and its worse end.
            print(f'cycles a call (llvm-mca, Cortex-A57): native {a:.0f} in the named loops, copy {b:.0f}; all other code once: {a1:.0f}, {b1:.0f}')
            low, pc = (100 * a / b, 100 * (a + a1) / b) if a and b else (100 * (a + a1) / (b + b1),) * 2
            print(f'  = {low:.0f} % of the copy' + (f', {pc:.0f} % if every line outside the native\'s loops ran in every call' if pc - low >= 1 else ''))
            if low > 80: bad.append(f'{low:.0f} % of the copy\'s cycles: 80 % is the most, 50 % the aim')
            elif pc > 80: open_.append(f'{low:.0f} to {pc:.0f} % of the copy\'s cycles: what a call does outside the loops decides; count its real path by hand')
            elif pc > 50: open_.append(f'{low:.0f} to {pc:.0f} % of the copy\'s cycles: the console may show little of it (aim: 50 % or less)')
    else: open_.append('the cycles: give the passes a call of each loop, --native "L1*N ..." --copy "L1*N ..." (nb.py arm lists the loops, nb.py paths the original\'s passes)')
    for t in bad: print('FAIL: ' + t)
    for t in open_: print('LOOK: ' + t)
    verdict = 'FAIL' if bad else 'NOT JUDGED' if any(t.startswith(('the cycles', 'no machine copy', 'the paths', 'the return value', 'only one session')) for t in open_) else 'PASS'
    print(f'{verdict}: sub_{ID}' + (' (read each LOOK line and answer it in the comment at the top of the native)' if open_ and not bad else ''))
    return 0 if verdict == 'PASS' else 1


FROM = 'captures'  # peek and regs: --from


def load(ID, case):
    p = f'{ROOT}/out/{FROM}/sub_{ID}/{int(case):03d}.bin'
    b = open(p, 'rb').read()
    _, cs, n, _ = struct.unpack_from('<4I', b, 0)
    at = 16 + 2 * cs
    pages = {}
    for i in range(n):
        idx, _ = struct.unpack_from('<2I', b, at)
        pages[idx] = (b[at + 8:at + 8 + 4096], b[at + 8 + 4096:at + 8 + 8192])
        at += 8 + 8192
    return b[16:16 + cs], b[16 + cs:16 + 2 * cs], pages


def peek(ID, case, addr, n=16):
    _, _, pages = load(ID, case)
    a = int(addr, 16)
    for k in range(int(n)):
        x = a + 4 * k
        h = x + (0x1000 if x >= 0xE0000000 else 0)
        pg = pages.get(h >> 12)
        if not pg:
            print(f'{x:08X}: page not touched by this call')
            continue
        o = h & 0xFFF
        u, v = (struct.unpack_from('>I', q, o)[0] for q in pg)
        f = struct.unpack('>f', struct.pack('>I', u))[0]
        print(f'{x:08X}: {u:08X} {f:<14.7g}' + (f' -> {v:08X} {struct.unpack(">f", struct.pack(">I", v))[0]:.7g}' if u != v else ''))


def regs(ID, case=None):
    fs = sorted(glob.glob(f'{ROOT}/out/{FROM}/sub_{ID}/*.bin'))
    for f in fs if case is None else [f'{ROOT}/out/{FROM}/sub_{ID}/{int(case):03d}.bin']:
        c, _, pages = load(ID, int(os.path.basename(f)[:3]))
        order = struct.unpack_from('<I', open(f, 'rb').read(16), 12)[0]  # PPCContext's own (kOrder in tabletennis_capture.h)
        g = dict(zip([[3, 0, 1, 2], [0, 'lr', 1, 3]][order] + [*range(4, 32)], struct.unpack_from('<32Q', c, 0)))
        print(os.path.basename(f)[:3], ' '.join(f'r{i}={g[i] & 0xFFFFFFFF:08X}' for i in (1, 3, 4, 5, 6, 7, 8, 9, 10)), f'{len(pages)} pages')


if __name__ == '__main__':
    if sys.argv[1:] == ['setup']: sys.exit(setup())
    if len(sys.argv) < 3: sys.exit(__doc__)
    cmd, ID, rest = sys.argv[1], sys.argv[2].upper().replace('SUB_', ''), sys.argv[3:]
    func = rest[rest.index('--func') + 1] if '--func' in rest else None
    if cmd in ('peek', 'regs') and '--from' in rest:
        i = rest.index('--from')
        FROM = rest[i + 1]
        del rest[i:i + 2]
    if cmd == 'check': sys.exit(check(ID, rest))
    if cmd == 'judge': sys.exit(judge(ID, rest))
    if cmd == 'pack': sys.exit(pack(ID, rest))
    if cmd == 'paths': paths(ID)
    elif cmd == 'arm': arm(ID, func)
    elif cmd in ('asm', 'copyasm'):
        L = listing(build_arm(ID), func or rf'n_{ID}|{ID}') if cmd == 'asm' else {n: listing(COPY_ELF, None, (a, a + z)) for a, z, n in copy_ranges(ID)}
        if cmd == 'copyasm': L = {k: v for x in L.values() for k, v in x.items()}
        for n, ins in L.items():
            print(n)
            for a, t, _ in ins: print(f'  {a - ins[0][0]:5x}: {t}')
    elif cmd == 'ppc': ppc(ID)
    elif cmd == 'calls': calls(ID)
    elif cmd == 'returns': returns(ID)
    elif cmd == 'peek': peek(ID, *rest)
    elif cmd == 'regs': regs(ID, *rest)
    else: sys.exit(__doc__)
