#!/usr/bin/env python3
"""trail_test.cpp, built and run (rex/trail.h, the memory predictor's trail). --mutants: port 1847's forms broken on purpose, each has to be seen."""
import os, shutil, subprocess, sys, tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
CXX = os.environ.get('CLANGXX') or shutil.which('clang++') or 'C:/devkitPro/msys2/clang64/bin/clang++.exe'
H = 'sdk/include/rex/trail.h'
MUTANTS = [  # what, old, new
    ('no more visits ahead on a faster core', 'const uint32_t at = mhz < kTunedMhz ? kTunedMhz : mhz >', 'const uint32_t at = true ? kTunedMhz : mhz >'),
    ('a slow core asks less far', 'mhz < kTunedMhz ? kTunedMhz : mhz >', 'mhz >'),
    ('a load on trial is never asked for', 'const uint32_t lead = trial ? 1u << 26 : 0, last = lead + kLine;\n', 'const uint32_t lead = 0, last = kLine;\n'),
    ('the off half asks for a load on trial', 'const uint32_t lead = trial ? 1u << 26 : 0, last = lead + kLine;\n', 'const uint32_t lead = 1u << 26, last = lead + kLine;\n'),
    ('the same, one at a time', 'const uint32_t lead = trial ? 1u << 26 : 0, last = lead + kLine;  //', 'const uint32_t lead = 1u << 26, last = lead + kLine;  //'),
    ('the same beside fans', 'if (c == kTrial >> 26 && trial) c = 0;', 'if (c == kTrial >> 26) c = 0;'),
    ('never beside fans', 'if (c == kTrial >> 26 && trial) c = 0;', ''),
    ('what is no line is asked for', ' : e + lead <= last);\n        uint32_t put', ' : true);\n        uint32_t put'),
    ('a line asked for a moment ago asks again', '((word - q) & 0xE3FFu) != 0 && (kA', '((word - q) & 0xFFFFu) != 0 && (kA'),
    ('what does not ask is noted all the same', 'uint32_t put = asks_now ? word : q;', 'uint32_t put = word;'),
    ('a batch goes over the budget', 'Lesser(Lesser(to - at, asks), Lesser(kBatch, kSize - i))', 'Lesser(to - at, Lesser(kBatch, kSize - i))'),
    ('a batch goes over the ring\'s end', 'Lesser(kBatch, kSize - i)', 'kBatch'),
    ('the asks are not counted off', '      asks -= uint32_t(out - lines);\n', ''),
    ('the asks backwards', 'for (const uint32_t* l = lines; l != out; ++l) ask(*l);', 'for (const uint32_t* l = out; l != lines;) ask(*--l);'),
    ('a look asks for more than it may', '      asks -= uint32_t(counts.asked - before);\n', ''),
    ('a look does not say that asks are left', '*left = more | open;', '*left = more;'),
    ('a look does not say that entries are left', '*left = more | open;', '*left = open;'),
    ('the last turn asks for one step only', 'const uint32_t some = more && took < most ? Lesser(step, asks) : asks;', 'const uint32_t some = Lesser(step, asks);'),
    ('a look goes over its entries', 'Follow(end, Lesser(step, most - took), &more)', 'Follow(end, step, &more)'),
    ('1853: nothing is late', 'on_ && passed > 0) counts.late', 'false) counts.late'),
    ('1853: every call counts again', '      seen_ = n + there;\n', ''),
    ('1853: another place counts beyond what has come', 'counts.late += Lesser(uint32_t(passed), fresh);', 'counts.late += uint32_t(passed);'),
    ('1903: the next one of the last round is not known behind a new object', 'if (n == stop || (on && Line<kAddresses>(ring[n & kMask]) == Line<kAddresses>(ring[r & kMask]))) {', 'if (n == stop) {'),
    ('1903: the sixteen entries from one place too far', 'next.Take<kAddresses>(ring + first);', 'next.Take<kAddresses>(ring + first + 1);'),
    ('1903: a new object is not written down', '      const uint32_t f = *Slot(h), age = (n - f) & kMask;\n      FoundAt(h, n);\n', '      const uint32_t f = *Slot(h), age = (n - f) & kMask;\n'),
    ('1903: the new objects are not counted', '          counts.lost += n - from, ++counts.same;\n', '          ++counts.same;\n'),
    ('1901: a new place is asked for at once', 'if (n - jumped_ < kHold && took_ < kMuch) return false;', ''),
    ('1901: a new place is never held long enough', 'if (n - jumped_ < kHold && took_ < kMuch) return false;', 'if (n - jumped_ < 4000 && took_ < kMuch) return false;'),
    ('1901: held after a look at very many too', 'n - jumped_ < kHold && took_ < kMuch', 'n - jumped_ < 5000 && (n - jumped_ < kHold || took_ > 40)'),
    ('1901: no piece is remembered', 'pieces_[left_++ % kPieces] = {asked_ - Lesser(asked_ - began_, kLately), asked_, n};', ''),
    ('1901: a piece reaches round the ring', 'asked_ - Lesser(asked_ - began_, kLately)', 'began_'),
    ('1900: nothing is learnt', '    addresses ? LearnAs<true>() : LearnAs<false>();\n', ''),
    ('1900: the last ring but half', 'for (uint32_t m = (n_ - kKeep + 7) & ~7u;', 'for (uint32_t m = (n_ - kKeep / 3 + 7) & ~7u;'),
    ('1900: the others are back at once', 'if (step == 1 && patient && ++calm < runahead::Share::kParts) return step;', ''),
    ('1900: the work beside waits a second too', 'return step == 0 || calm; }', 'return step == 0; }'),
    ('1900: the first is the first of the moment', 'askers[k].visits) * (askers[k].first ? 1.33 : 1.0);', 'askers[k].visits);'),
    ('1900: the first by the visits whatever the judge said', 'judged &= askers[k].judged;', 'judged = false;'),
    ('1900: the first by the shares without a verdict', '(judged ? askers[k].worth : askers[k].visits)', 'askers[k].worth'),
    ('1900: they never come back', '++calm < runahead::Share::kParts', '++calm'),
    ('1900: the thread is forgotten for ever', '    Skip(end);\n    addresses', '    on_ = false;\n    addresses'),
    ('a new place is asked for at once', '      if (more && took < most && n_ - jumped_ < 4 * step) continue;', '      if (false) continue;'),
]


def build(folder, change=None):
    text = open(os.path.join(ROOT, H), encoding='utf-8', newline='').read().replace('\r\n', '\n')
    if change:
        if text.count(change[0]) != 1:
            return None, '%d times in the file: %r' % (text.count(change[0]), change[0])
        text = text.replace(*change)
    os.makedirs(os.path.join(folder, 'rex'), exist_ok=True)
    with open(os.path.join(folder, 'rex', 'trail.h'), 'w', encoding='utf-8', newline='\n') as f:
        f.write(text)
    exe = os.path.join(folder, 'trail_test.exe')
    r = subprocess.run([CXX, '-std=c++23', '-O2', '-static', '-I' + folder, '-I' + os.path.join(ROOT, 'sdk/include'),
                        os.path.join(ROOT, 'tools/tests/trail_test.cpp'), '-o', exe], capture_output=True, text=True)
    return (exe, '') if r.returncode == 0 else (None, r.stderr[-600:])


def main():
    if not os.path.exists(CXX):
        print('no clang++: skipped')
        return 0
    trail = open(os.path.join(ROOT, 'sdk/src/core/trail.cpp'), encoding='utf-8').read()
    tuning = open(os.path.join(ROOT, 'app/src/renut_engine/gpu/banjo_renut_tuning.cpp'), encoding='utf-8').read()
    if 'rex_runahead_ab_off_ == 6 ? 0 : turns;' not in trail or 'target == 678 ? 6' not in tuning or \
            'rex_runahead_ab_off_ == 8);' not in trail or 'target == 688 ? 8' not in tuning or 'follower.trial = trial,' not in trail or \
            'rex_runahead_ab_off_ == 11);' not in trail or 'target >= 1300 && target <= 1304 ? target - 1290' not in tuning or \
            'one->follower.once = once;' not in trail or 'p.once = REXCVAR_GET(memory_trail_once);' not in trail:
        print('trail_test: FAIL (the in-run A/B 678, 688 or 1301 is not joined up)')
        return 1
    bad = 0
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        exe, why = build(tmp)
        if not exe:
            print('trail_test: FAIL (does not compile)\n' + why)
            return 1
        bad = subprocess.run([exe]).returncode != 0
        if '--mutants' in sys.argv:
            seen = 0
            for i, (what, old, new) in enumerate(MUTANTS):
                exe, why = build(os.path.join(tmp, 'm%d' % i), (old, new))
                try:
                    code = subprocess.run([exe], capture_output=True, timeout=120).returncode if exe else 0
                except subprocess.TimeoutExpired:
                    code = 1
                seen += code != 0
                print('%-55s %s' % (what, 'seen' if code else 'NOT SEEN ' + why))
            print('%d of %d broken forms seen' % (seen, len(MUTANTS)))
            bad |= seen != len(MUTANTS)
    return int(bad)


if __name__ == '__main__':
    sys.exit(main())
