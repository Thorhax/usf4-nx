"""Inspect a Switch RXSTRC01 startup trace and estimate HostPathFile read-ahead traffic.

The trace contains requested ranges and issue times, not durations or handle IDs.
Model one handle per path, reset on open. Ignore the exact-range cache and short
reads other than EOF. Compare against the real [io] paths counters before tuning.
"""
import argparse
from collections import Counter, defaultdict
from pathlib import Path
import struct

MIB = 1024 * 1024
EVENT = struct.Struct("<BxHIQII")


def read_trace(path):
    data = path.read_bytes()
    magic, version, files, count, flags = struct.unpack_from("<8sIIII", data)
    if (magic, version, flags) != (b"RXSTRC01", 1, 0):
        raise ValueError("expected RXSTRC01 version 1")
    checksum = 1469598103934665603
    for byte in data[:-8]:
        checksum = ((checksum ^ byte) * 1099511628211) & ((1 << 64) - 1)
    if checksum != struct.unpack_from("<Q", data, len(data) - 8)[0]:
        raise ValueError("startup trace checksum failed")
    names = []
    pos = 24
    for _ in range(files):
        length, = struct.unpack_from("<H", data, pos)
        pos += 2
        name = data[pos:pos + length].decode(errors="replace")
        pos += length
        size, _ = struct.unpack_from("<QQ", data, pos)
        pos += 16
        names.append((name, size))
    if pos + count * EVENT.size + 8 != len(data):
        raise ValueError("unexpected startup trace length")
    return names, list(EVENT.iter_unpack(data[pos:-8]))


def replay(files, events, kib):
    windows = {}
    counts = Counter()
    for kind, _, file, offset, length, _ in events:
        if kind == 1:
            windows.pop(file, None)
            continue
        if not length:
            continue
        name, size = files[file]
        capacity = max(kib, 512) if kib and name.lower().endswith(".bik") else kib
        window, lo, hi, hits, fills = windows.get(file, (capacity * 1024, 0, 0, 0, 0))
        if length <= window // 4:
            if lo <= offset and offset + length <= hi:
                hits += 1
                counts["hit"] += 1
            else:
                lo, hi = offset, min(size, offset + window)
                fills += 1
                counts["fill"] += 1
                counts["bytes"] += max(0, hi - lo)
                if fills >= 8 and hits < fills:
                    window = 0
            windows[file] = window, lo, hi, hits, fills
            if offset + length <= hi:
                continue
        counts["direct"] += 1
        counts["bytes"] += max(0, min(length, size - offset))
    return counts


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("trace", type=Path)
    parser.add_argument("--until", type=float, help="seconds from mount")
    parser.add_argument("--timeline", action="store_true", help="group requests by second and file")
    args = parser.parse_args()
    files, events = read_trace(args.trace)
    if args.until is not None:
        events = [e for e in events if e[-1] < args.until * 1e6]
    groups = defaultdict(list)
    for kind, _, file, _, size, us in events:
        if not kind:
            groups[us // 1000000 if args.timeline else 0, file].append((us, size))
    print("first s   last s    reads    MiB    <=4KiB  file")
    for (_, file), rows in sorted(groups.items()):
        print(f"{rows[0][0]/1e6:7.3f} {rows[-1][0]/1e6:8.3f} {len(rows):8} "
              f"{sum(n for _, n in rows)/MIB:7.2f} {sum(n <= 4096 for _, n in rows):7}  {files[file][0]}")
    print("    KiB     hits    fills   direct  estimated MiB before range cache")
    for kb in (0, 32, 64, 128, 256, 512, 1024):
        c = replay(files, events, kb)
        print(f"{kb:7} {c['hit']:8} {c['fill']:8} {c['direct']:8} {c['bytes']/MIB:10.2f}")


if __name__ == "__main__":
    main()
