#!/usr/bin/env python3
"""kanelynch-nx (2026-12-05): checks what the game read through a NAME.opcm (the SDK's opus_pcm_dump: every read
written into a folder at its offset) against the original NAME, sound by sound: the stored bytes equal, and for each
PCM range the game read, the lag of the best match (it must be 0) and the SNR at lag 0, full band and below 4 kHz
(Opus is perceptual: its full-band waveform SNR is 14-20 dB at any bitrate, docs/media-compression.md section 6; the
low band shows a wrong channel order or byte order at once).

  python tools/opcm_compare.py ORIGINAL DUMP OPCM [--max 40]

The dump holds zeros where the game read nothing; a range whose dumped bytes are all zero is skipped.
"""
import argparse
import struct
import sys

import numpy as np


def segments(opcm):
    h = opcm[:64]
    if h[:8] != b'RXOPCM01':
        sys.exit('not an .opcm file')
    nstreams, size, nseg = struct.unpack_from('<IQI', h, 12)
    seg_off, str_off, stored_off = struct.unpack_from('<QQQ', h, 32)
    streams = []
    for i in range(nstreams):
        ch, bits, rate, flags = struct.unpack_from('<HHII', opcm, str_off + 48 * i)
        streams.append({'ch': ch, 'rate': rate, 'big': flags & 1})
    segs = []
    for i in range(nseg):
        off, ln, kind, st, src = struct.unpack_from('<QQIIQ', opcm, seg_off + 32 * i)
        segs.append((off, ln, kind, st, src))
    return size, streams, segs, stored_off


def lowpass(x, n=6):  # a box filter of n samples at 32 kHz: about 4 kHz and down
    k = np.ones(n) / n
    return np.convolve(x, k, mode='same')


def snr(a, b):
    e = np.sum((a - b) ** 2)
    return 99.0 if e == 0 else 10 * np.log10(max(np.sum(a ** 2), 1e-9) / e)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('original')
    ap.add_argument('dump')
    ap.add_argument('opcm')
    ap.add_argument('--max', type=int, default=40)
    a = ap.parse_args()
    opcm = open(a.opcm, 'rb').read()
    size, streams, segs, stored_off = segments(opcm)
    orig = open(a.original, 'rb')
    dump = open(a.dump, 'rb').read()
    bad_stored = 0
    shown = 0
    lags = {}
    worst = []
    for off, ln, kind, st, src in segs:
        got = dump[off:off + ln]
        if not any(got):
            continue
        orig.seek(off)
        want = orig.read(ln)
        if kind == 0:
            if got != want[:len(got)]:
                bad_stored += 1
            continue
        s = streams[st]
        ch = s['ch']
        fb = 2 * ch
        n = (min(len(got), len(want)) // fb) * fb
        dt = '>i2' if s['big'] else '<i2'
        x = np.frombuffer(want[:n], dt).astype(np.float64).reshape(-1, ch)
        y = np.frombuffer(got[:n], dt).astype(np.float64).reshape(-1, ch)
        # the dump is zero where the game did not read: compare where it did
        live = np.any(y != 0, axis=1)
        if live.sum() < 2048:
            continue
        x, y = x[live], y[live]
        res = []
        for c in range(ch):
            xs, ys = x[:, c], y[:, c]
            m = min(len(xs), 32000)
            mid = len(xs) // 2 - m // 2
            seg_x, seg_y = xs[mid:mid + m], ys[mid:mid + m]
            best = max(range(-32, 33), key=lambda L: float(np.dot(seg_x[64:-64], np.roll(seg_y, L)[64:-64])))
            res.append((best, snr(xs, ys), snr(lowpass(xs), lowpass(ys))))
        lag = max(abs(r[0]) for r in res)
        lags[lag] = lags.get(lag, 0) + 1
        low = min(r[2] for r in res)
        worst.append((low, off, ch, s['rate'], [round(r[1], 1) for r in res]))
        if shown < a.max:
            shown += 1
            print(f'@{off:#x} {ln} bytes, {ch} ch {s["rate"]} Hz: lag {[r[0] for r in res]}, SNR full '
                  f'{[round(r[1], 1) for r in res]} dB, <4 kHz {[round(r[2], 1) for r in res]} dB')
    worst.sort()
    print(f'stored segments that differ: {bad_stored}; lags {lags}; PCM ranges compared: {len(worst)}')
    if worst:
        lows = np.array([w[0] for w in worst])
        print(f'<4 kHz SNR: median {np.median(lows):.1f} dB, worst {lows[0]:.1f} dB; the 5 worst:')
        for w in worst[:5]:
            print('  ', w)


if __name__ == '__main__':
    main()
