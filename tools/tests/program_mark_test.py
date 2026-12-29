"""Port 1285: a pixel shader that tests depth early has code of its own.

Builds tools/tests/program_mark_test.cpp (made-up files), then, where a DKSH cache is there (out/deko3d_shaders/deko3d_shaders.bin
or the path given), goes through all its programs: only early ones change, by one stall cycle, and none is left with the
code of another program."""
import collections, os, struct, subprocess, sys, tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, 'tools'))


def main():
    with tempfile.TemporaryDirectory() as tmp:
        exe = os.path.join(tmp, 'program_mark_test.exe')
        subprocess.run(['clang++', '-std=c++20', '-O1', '-Wall', '-I', os.path.join(ROOT, 'app/thirdparty/plume'),
                        os.path.join(ROOT, 'tools/tests/program_mark_test.cpp'), '-o', exe], check=True)
        if subprocess.run([exe]).returncode:
            return 1
        cache = sys.argv[1] if len(sys.argv) > 1 else os.path.join(ROOT, 'out/deko3d_shaders/deko3d_shaders.bin')
        if not os.path.exists(cache):
            print('no DKSH cache here: only the made-up files')
            return 0
        import deko3d_variant_cache
        entries = deko3d_variant_cache.read_cache(cache)
        names = []
        for i, (key, d) in enumerate(sorted(entries.items())):
            names.append((key, bytes(d), '%d.dksh' % i))
            open(os.path.join(tmp, names[-1][2]), 'wb').write(d)
        said = {}
        for at in range(0, len(names), 200):
            out = subprocess.run([exe] + [n for _, _, n in names[at:at + 200]], cwd=tmp, check=True, capture_output=True, text=True).stdout
            for line in out.splitlines():
                name, off, before, after = line.split()
                said[name] = (int(off), int(before, 16), int(after, 16))
        bad = early = 0
        before_twins, after_twins = collections.defaultdict(set), collections.defaultdict(set)
        for key, d, name in names:
            control, code, programs = struct.unpack_from('<3I', d, 8)
            kind = struct.unpack_from('<I', d, programs)[0]
            is_early = kind == 1 and d[programs + 25] != 0
            off, old, new = said[name]
            early += is_early
            if bool(off) != is_early:
                bad += 1
                print('FAIL  %016X: early %d, changed at %d' % (key, is_early, off))
                continue
            text = d[control:control + code]
            before_twins[text].add(is_early)
            if off:
                stalls = [((new >> (21 * i)) & 0x1FFFFF) - ((old >> (21 * i)) & 0x1FFFFF) for i in range(3)]
                if sorted(stalls) != [0, 0, 1]:
                    bad += 1
                    print('FAIL  %016X: %s' % (key, stalls))
                text = text[:off - control] + struct.pack('<Q', new) + text[off - control + 8:]
            after_twins[text].add(is_early)
        mixed = [sum(len(v) == 2 for v in t.values()) for t in (before_twins, after_twins)]
        print('%d programs, %d early; codes that stood for both kinds: %d before, %d now' % (len(names), early, *mixed))
        if mixed[1]:
            bad += 1
        print('%d FAILED' % bad if bad else 'ALL OK')
        return bad != 0


if __name__ == '__main__':
    sys.exit(main())
