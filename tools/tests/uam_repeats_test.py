#!/usr/bin/env python3
"""Port 1941: uam leaves out a pixel shader's alternative that can only repeat one it has (compiler_iface.cpp ChooseBest). Port 1942: a
pass over the GLSL that found nothing waits until something has changed (glsl_parser_extras.cpp do_common_optimization).

    python tools/tests/uam_repeats_test.py                                      (the source: every change behind the flags says so)
    python tools/tests/uam_repeats_test.py UAM_EXE GLSL_DIR [--jobs 4] [--limit N]   (also a port's shaders, ps_*.glsl and vs_*.glsl)

With shaders: each is compiled as shipped, with every alternative and pass run (UAM_BANJO_FLAGS2=49152) and with the check
(UAM_CHECK_REPEATS=1: what would be left out is made and must be what it should repeat, or find nothing); a pixel shader with flags
1471, with the pressure passes (2048 ...) and with DomCSE's costly form (64). All three must be the same bytes, and the check must
say nothing.
"""
import argparse, concurrent.futures, os, re, subprocess, sys, tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
CODEGEN = os.path.join(ROOT, 'app', 'thirdparty', 'uam', 'mesa-imported', 'codegen')
FLAGS = 8 | 32 | 512
SETS = [1471, 1471 | 2048 | 8192 | 65536, 1471 | 64]


def source():
    bad = []
    uses = []
    texts = {}
    for name in sorted(os.listdir(CODEGEN)):
        if not name.endswith(('.cpp', '.h')):
            continue
        text = texts[name] = open(os.path.join(CODEGEN, name), encoding='utf-8', errors='replace', newline=None).read()
        code = re.sub(r'//[^\n]*', '', text)
        for m in re.finditer(r'(?:banjoFlags|nv50_ir_get_banjo_flags\(\))\s*&\s*([^);&|?]+)', code):
            number = m[1].strip().rstrip('uU')
            if not number.isdigit():
                bad.append('%s: a test of the flags that this test cannot read: %s' % (name, m[0]))
            elif int(number) & FLAGS:
                uses.append((name, int(number)))
    if sorted(uses) != [('nv50_ir_from_tgsi.cpp', 8), ('nv50_ir_peephole.cpp', 32), ('nv50_ir_peephole.cpp', 512)]:
        bad.append('flags 8, 32 and 512 are read at %s: a new place must call nv50_ir_banjo_acts, and stand in this test' % uses)
    peephole = texts['nv50_ir_peephole.cpp']

    def body(head):
        at = peephole.index(head)
        return re.sub(r'//[^\n]*', '', peephole[at:peephole.index('\n}\n', at)])
    # every statement that changes the program, in the order of the text, behind a note of its flag in the same block or one around it
    for head, flag in (('\nDomCSE::visitBlock(', 32), ('\nTexCluster::visit(', 512)):
        depth, noted, changes = 0, [], 0
        for line in body(head).split('\n'):
            if 'nv50_ir_banjo_acts(%d)' % flag in line:
                noted.append(depth)
            if re.search(r'\.replace\(|delete_Instruction|texDef\(|bb->(?:remove|insert)|setDef|setSrc|->tex\.\w+ *[|&]?= ', line):
                changes += 1
                if not noted:
                    bad.append('%s changes the program before nv50_ir_banjo_acts(%d): %s' % (head.strip(), flag, line.strip()))
            depth += line.count('{') - line.count('}')
            noted = [d for d in noted if d <= depth]
        if not changes:
            bad.append('%s: no change found: the test no longer reads it' % head.strip())
    changing = r'\.replace\(|delete_Instruction|bb->(?:remove|insert)|setDef\(|setSrc\(|new_LValue'
    for m in re.finditer(r'\n(DomCSE|TexCluster)::(\w+)\(', peephole):
        if m[2] not in ('texDef', 'visitBlock') and not (m[1] == 'TexCluster' and m[2] == 'visit') and re.search(changing, body(m[0])):
            bad.append('%s::%s changes the program: say so there, and in this test' % (m[1], m[2]))
    fetch = texts['nv50_ir_from_tgsi.cpp']
    if not re.search(r'if \(found != it->end\(\)\) \{\s*nv50_ir_banjo_acts\(8\);[^\n]*\n\s*return found->second;', fetch) or fetch.count('return found->second') != 1:
        bad.append('Converter::fetchSrc: a hit in interpCache must call nv50_ir_banjo_acts(8)')
    reset = texts['nv50_ir.cpp']
    if reset.count('nv50_ir_banjo_acted_reset();') != 2:  # its declaration, nv50_ir_generate_code
        bad.append('nv50_ir_generate_code must clear the notes once, at its start')
    # port 1942: the rounds' memory is told of every change that is no pass of the round's own list
    parser = open(os.path.join(CODEGEN, '..', 'glsl', 'glsl_parser_extras.cpp'), encoding='utf-8', newline=None).read()
    rounds = parser[parser.index('\ndo_common_optimization('):]
    rounds = rounds[:rounds.index('\n}\n')]
    if not re.search(r'if \(propagate_invariance\(ir\)\)\s*memory->changes\+\+;', rounds):
        bad.append('propagate_invariance changes the program: memory->changes must be counted up')
    if 'OPT(do_dead_code_local' in rounds:
        bad.append("do_dead_code_local's answer is the last block's alone: its *changed must go to memory->changes")
    if len(re.findall(r'^ *OPT\(', rounds, re.M)) + 2 > 32:
        bad.append('optimization_memory::nothing has 32 places, do_common_optimization more passes')
    return bad


def dksh(uam, src, flags, more):
    env = {k: v for k, v in os.environ.items() if not k.startswith('UAM_')}
    env.update(UAM_BANJO_FLAGS=str(flags), **more)
    with tempfile.TemporaryDirectory() as tmp:
        out = os.path.join(tmp, 'o.dksh')
        r = subprocess.run([uam, '-s', 'vert' if os.path.basename(src).startswith('vs_') else 'frag', '-o', out, src], env=env, capture_output=True, text=True, timeout=900)
        return open(out, 'rb').read() if r.returncode == 0 and os.path.isfile(out) else None, r.stdout + r.stderr


def one(uam, src, flags):
    a, said = dksh(uam, src, flags, {})
    b, said_all = dksh(uam, src, flags, {'UAM_BANJO_FLAGS2': '49152'})
    c, said_check = dksh(uam, src, flags, {'UAM_CHECK_REPEATS': '1'})
    return os.path.basename(src), flags, a is not None, a == b and said == said_all, a == c and 'UAM_CHECK_REPEATS' not in said_check


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('uam', nargs='?')
    ap.add_argument('glsl', nargs='?')
    ap.add_argument('--jobs', type=int, default=4)
    ap.add_argument('--limit', type=int, default=0)
    a = ap.parse_args()
    bad = source()
    for line in bad:
        print('uam_repeats_test:', line)
    if a.uam and a.glsl:
        files = sorted(os.path.join(a.glsl, f) for f in os.listdir(a.glsl) if f.startswith(('ps_', 'vs_')) and f.endswith('.glsl'))[:a.limit or None]
        with concurrent.futures.ThreadPoolExecutor(a.jobs) as pool:
            made = [j.result() for j in [pool.submit(one, a.uam, f, s) for f in files for s in (SETS if os.path.basename(f).startswith('ps_') else SETS[:1])]]
        for name, flags, ok, same, check in made:
            if not same or not check:
                bad.append(name)
                print('uam_repeats_test: %s, flags %d: %s' % (name, flags, 'other bytes than with every run made' if not same else 'the check found something'))
        print('uam_repeats_test: %d compiles of %d shaders, %d of them good' % (len(made), len(files), sum(m[2] for m in made)))
        if not any(m[2] for m in made):
            bad.append('nothing compiled')
    print('uam_repeats_test:', 'FAILED' if bad else 'ok' + ('' if a.uam and a.glsl else ' (the source only)'))
    return 1 if bad else 0


if __name__ == '__main__':
    sys.exit(main())
