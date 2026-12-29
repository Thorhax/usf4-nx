"""Behind port 1759 (28 December 2026): a program that never ends is not given to the GPU, whoever made it.

    python tools/tests/program_end_test.py [UAM_EXE] [CACHE.bin...]

Builds tools/tests/program_end_test.cpp and asks it about made-up DKSH files (each way to go wrong, every length cut short), beside
tools/deko3d_host_shader.py's lost_end, which looks at the host's shaders when the program is built: the two must agree. With a uam that has
port 1759: the shaders of uam_lost_end_test.py, compiled with and without the mend. With DKSH caches (out/deko3d_shaders/deko3d_shaders.bin
when it is there): every program, none may be refused that lost_end takes. Then that the engine asks: plume's loadCode before anything is
copied for the GPU, the cache's lookup before a record is handed out, which drops the record so that the compiled one is stored."""
import importlib.util, os, random, re, struct, subprocess, sys, tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, os.path.join(ROOT, 'tools'))
sys.path.insert(0, HERE)
import deko3d_host_shader

NOP, EXIT, KIL = 0x50B0000000070F00, 0xE30000000007000F, 0xE33000000007000F
JUMPS = {'BRA': 0xE24, 'PRET': 0xE27, 'SSY': 0xE29, 'PBK': 0xE2A, 'PCNT': 0xE2B}


def jump(op, at, to):
    """A jump at byte 'at' of the code to byte 'to'."""
    return op << 52 | ((to - at - 8) & 0xFFFFFF) << 20 | 0x7000F


def dksh(code, kind=1, consts=b'', entry=0):
    """A DKSH file (uam's dksh.h) of one program: control part 256 bytes, the program header at 64."""
    body = b'' if kind == 5 else bytes(0x50)
    body = bytes(entry) + body + struct.pack('<%dQ' % len(code), *code)
    where = len(body)
    body += consts
    head = struct.pack('<6I', 0x48534B44, 24, 256, len(body), 64, 1)
    program = struct.pack('<6I', kind, entry, 8, where if consts else 0, len(consts), 0)
    return (head.ljust(64, b'\0') + program).ljust(256, b'\0') + body


def made_up():
    """(name, file, whether it ends)"""
    plain = [0, NOP, NOP, NOP, 0, NOP, EXIT, NOP]
    out = [('ends', dksh(plain), True), ('a compute program', dksh(plain, 5), True), ('a vertex program', dksh(plain, 0), True),
           ('constants behind the code', dksh(plain, consts=struct.pack('<4Q', jump(0xE24, 0, 8), 1, 2, 3)), True),
           ('an entry further in', dksh(plain, entry=128), True),
           ('no EXIT', dksh([0, NOP, NOP, NOP, 0, NOP, NOP, NOP]), False),
           ('the only EXIT among the constants', dksh([0, NOP, NOP, NOP], consts=struct.pack('<4Q', 0, EXIT, 0, 0)), False),
           ('the only EXIT where a scheduling word is', dksh([0, NOP, NOP, NOP, EXIT, NOP, NOP, NOP]), False),
           ('a kill alone', dksh([0, NOP, KIL, NOP]), False)]
    for name, op in JUMPS.items():
        def with_jump(to, at=3):
            code = [0, NOP, NOP, NOP, 0, NOP, NOP, NOP, 0, NOP, EXIT, NOP]
            code[at] = jump(op, 8 * at, to)
            return dksh(code)
        out += [(name + ' forward', with_jump(80), True), (name + ' back to the second instruction', with_jump(16, 7), True),
                (name + ' to the last word', with_jump(88), True), (name + ' to the start', with_jump(8, 7), False),
                (name + ' to the first scheduling word', with_jump(0, 7), False), (name + ' before the code', with_jump(-64), False),
                (name + ' behind the code', with_jump(96), False)]
    return out


def main():
    bad = 0
    uam = [a for a in sys.argv[1:] if a.lower().endswith('.exe')]
    caches = [a for a in sys.argv[1:] if a not in uam]
    own = os.path.join(ROOT, 'out/deko3d_shaders/deko3d_shaders.bin')
    caches += [own] if not caches and os.path.exists(own) else []
    with tempfile.TemporaryDirectory() as tmp:
        exe = os.path.join(tmp, 'program_end_test.exe')
        subprocess.run(['clang++', '-std=c++17', '-O1', '-Wall', '-Werror', '-I', os.path.join(ROOT, 'app/thirdparty/plume'),
                        os.path.join(HERE, 'program_end_test.cpp'), '-o', exe], check=True)

        def ask(files):
            names = []
            for i, d in enumerate(files):
                names.append('%d.dksh' % i)
                with open(os.path.join(tmp, names[-1]), 'wb') as f:
                    f.write(d)
            said = []
            for at in range(0, len(names), 500):
                said += subprocess.run([exe] + names[at:at + 500], cwd=tmp, check=True, capture_output=True, text=True).stdout.split()
            assert len(said) == len(files)
            return [s == '1' for s in said]

        cases = made_up()
        for (name, d, want), got in zip(cases, ask([d for _, d, _ in cases])):
            tool = not deko3d_host_shader.lost_end(d)
            if got != want or tool != want:
                bad += 1
                print('FAIL  %s: ends %d, the header says %d, the tool %d' % (name, want, got, tool))
        # Cut short or with a header that points anywhere: refused or read inside the file (nothing to compare with but no crash).
        whole = cases[0][1]
        cut = [whole[:n] for n in range(0, len(whole), 4)]
        if any(ask(cut)):
            bad += 1
            print('FAIL  a file cut short is said to end')
        rng = random.Random(1759)
        wild = []
        for _ in range(1500):
            d = bytearray(whole)
            struct.pack_into('<I', d, rng.choice((8, 12, 16, 64, 68, 76, 80)), rng.choice((rng.getrandbits(32), rng.randrange(600), 0xFFFFFFFF)))
            wild.append(bytes(d))
        ask(wild)
        print('%d made-up programs, %d cut short, %d with a wild header' % (len(cases), len(cut), len(wild)))

        if uam:
            import uam_lost_end_test as lost
            src, out = os.path.join(tmp, 's.glsl'), os.path.join(tmp, 'o.dksh')
            for name, (text, had) in lost.SHADERS.items():
                with open(src, 'w', encoding='utf-8') as f:
                    f.write(lost.HEAD % text)
                files = [lost.compile_one(os.path.abspath(uam[0]), src, 'frag', off, out) for off in (False, True)]
                if None in files or ask(files) != [True, not had]:
                    bad += 1
                    print('FAIL  uam: %s' % name)
            print('uam: %d shaders, compiled with the mend and without' % len(lost.SHADERS))
        for cache in caches:
            import deko3d_variant_cache
            programs = [bytes(d) for _, d in sorted(deko3d_variant_cache.read_cache(cache).items())]
            said = ask(programs)
            wrong = sum(got == bool(deko3d_host_shader.lost_end(d)) for got, d in zip(said, programs))
            bad += wrong != 0
            print('%s: %d programs, %d never end, %d where the header and the tool differ' % (os.path.basename(cache), len(programs), said.count(False), wrong))

    def text(path):
        with open(os.path.join(ROOT, path), encoding='utf-8') as f:
            return f.read()

    plume = text('app/thirdparty/plume/plume_deko3d.cpp')
    load = plume[plume.index('bool Deko3DDevice::loadCode('):]
    load = load[:load.index('\n    }\n')]
    engine = text('app/src/renut_engine/gpu/banjo_renut_deko3d.cpp')
    checks = {
        'loadCode asks before it copies the code': re.search(r'if \(!Deko3DProgramEnds\(dksh\.data\(\), dksh\.size\(\)\)\) \{[^}]*return false;', load)
        and load.index('Deko3DProgramEnds(') < load.index('memcpy(static_cast<uint8_t *>(dkMemBlockGetCpuAddr'),
        'the only way a shader object is made': plume.count('dkShaderInitialize(') == 1 and 'dkShaderInitialize(' in load,
        "the cache's lookup asks": re.search(r'SetDeko3DShaderCache\(\s*OnlyWhatEnds\(\[\]\(uint64_t key', engine),
        'a record that never ends is dropped': re.search(r'bool CachedProgramEnds\([^{]*\{[^}]*return true;[^}]*\{[^}]*c\.index\.erase\(key\);', engine),
    }
    for name, ok in checks.items():
        if not ok:
            bad += 1
            print('FAIL  %s' % name)
    print('%d FAILED' % bad if bad else 'ALL OK')
    return bad != 0


if __name__ == '__main__':
    sys.exit(main())
