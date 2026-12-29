#!/usr/bin/env python3
"""Port 1737: who writes the game's memory from the host marks its store cards (sdk/include/rex/system/xmemory.h).

1. The list: every kernel export and CRT hook of sdk/src/kernel that is given a guest pointer stands in export_cards.txt under what
   it does with it. One that is missing there, one under "marks" whose body calls no marking function, and one under "reads" that
   writes, fail: whoever adds an export says there whether it fills a buffer of the game's, and marks it if it does.
2. The calls: the CRT's string hooks, XeCrypt's buffers, the network's receives and the XMA ring, compiled as they stand and run on a
   small window of guest memory (export_cards_test.cpp).

    python tools/tests/export_cards_test.py [--clang CLANG++] [--mutants [--from N] [--to N]] [--print]
"""
import argparse
import glob
import os
import re
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SRC = ROOT + '/sdk/src/'
LIST = ROOT + '/tools/tests/export_cards.txt'
MARKS = r'MarkExportWrite|MarkExportWritePhysical|MarkStoreCards\w*|MarkHostWrite|MarkReceived'
STRING, CRYPT, NET = 'kernel/crt/string.cpp', 'kernel/xboxkrnl/xboxkrnl_crypt.cpp', 'kernel/xam/xam_net.cpp'


def read(path):
    return open(path, encoding='utf-8', errors='replace').read().replace('\r\n', '\n')


def bare(text):
    """The text without comments and with empty strings, every place as it was."""
    blank = lambda m: re.sub(r'[^\n]', ' ', m[0]) if m[0][0] == '/' else '"' + ' ' * (len(m[0]) - 2) + '"'
    return re.sub(r'//[^\n]*|/\*.*?\*/|"(?:\\.|[^"\\\n])*"', blank, text, flags=re.S)


def closing(text, at, pair):
    depth = 1
    while depth:
        depth += {pair[0]: 1, pair[1]: -1}.get(text[at], 0)
        at += 1
    return at


def bodies(text, name):
    """(parameters, body, start, end) of each definition of a function in the bare text."""
    for m in re.finditer(r'(?<![\w.>:])' + re.escape(name) + r'\s*\(', text):
        end = closing(text, m.end(), '()')
        opened = re.match(r'\s*(?:const\s*)?(?:noexcept\s*)?\{', text[end:])
        if opened:
            stop = closing(text, end + opened.end(), '{}')
            yield text[m.end():end - 1], text[end + opened.end():stop - 1], m.start(), stop


def function(text, name):
    """A function's whole text, from the start of its line to its last brace."""
    _, _, at, end = next(bodies(bare(text), name))
    return text[text.rindex('\n', 0, at) + 1:end] + '\n'


def writes(names, body):
    """What the body does to the memory of its pointer parameters, as far as its text says it by itself."""
    found = set()
    for n in names:
        n = r'\b' + n
        for what, pattern in (
                ('a field', n + r'\s*->\s*[\w.\[\]>-]+\s*(?:=[^=]|[-+|&^]=)'),
                ('a value', r'(?<![\w)])\*\s*' + n + r'\s*(?:=[^=]|[-+|&^]=)'),
                ('by index', n + r'\s*\[[^\]]*\]\s*(?:=[^=]|[-+|&^]=)'),
                ('Zero', n + r'\s*\.\s*Zero\s*\('),
                ('a copy', r'(?:memcpy|memmove|memset|strncpy|strcpy|copy_truncating|copy_and_swap\w*|store_and_swap\w*)(?:<[^<>]*>)?'
                           r'\s*\(\s*(?:\([^()]*\)|static_cast<[^<>]*>\s*\(|\s)*' + n + r'\b')):
            if re.search(pattern, body):
                found.add(what)
    return found


def plain(name):
    return name.removeprefix('__imp__')


def exports(texts):
    """name -> (file, function, [guest pointer parameters], body, raw)"""
    out = {}
    for file, whole in texts.items():
        text = bare(whole)
        for m in re.finditer(r'^REX_(?:EXPORT|HOOK)\(\s*(\w+)\s*,\s*([\w:]+)\s*\)', text, re.M):
            fn = m[2].split('::')[-1]
            found = next(bodies(text, fn), None)
            if not found:
                out[plain(m[1])] = (file, fn, ['?'], '', False)
                continue
            params, body = found[0], found[1]
            pointers = [re.sub(r'\s*=.*', '', p).split()[-1].lstrip('*&') for p in re.split(r',(?![^<]*>)', params)
                        if re.search(r'\bmapped_|ppc_ptr_t|\*', p)]
            if pointers or re.search(r'Translate(?:Virtual|Physical)|GuestPtr', body):
                out[plain(m[1])] = (file, fn, pointers, body, False)
        for m in re.finditer(r'^REX_HOOK_RAW\(\s*(\w+)\s*\)\s*\{', text, re.M):
            out[plain(m[1])] = (file, m[1], [], text[m.end():closing(text, m.end(), '{}') - 1], True)
    return out


def listed(text):
    """name -> its heading's first word"""
    out, kind = {}, None
    for line in text.split('\n'):
        line = line.split('#')[0].rstrip()
        if not line:
            continue
        if not line[0].isspace():
            kind = line.split(':')[0]
            continue
        for name in line.split():
            if name in out:
                print('export_cards.txt: twice:', name)
                out[name] = '?'
            else:
                out[name] = kind
    return out


KINDS = ('marks', 'marked below', 'result', 'filled', 'reads')


def check_list(texts, table):
    faults = []
    have, said = exports(texts), listed(table)
    for name in sorted(set(have) - set(said)):
        faults.append('%s (%s) is given a guest pointer and is not in tools/tests/export_cards.txt: does it fill a buffer of the '
                      "game's? Then it calls MarkExportWrite behind its last byte." % (name, have[name][0]))
    for name in sorted(set(said) - set(have)):
        faults.append('%s stands in export_cards.txt and is no export with a guest pointer any more' % name)
    for name in sorted(set(said) & set(have)):
        file, fn, pointers, body, raw = have[name]
        kind = said[name]
        if kind not in KINDS:
            faults.append('%s: no such heading: %s' % (name, kind))
        marks = re.search(r'\b(?:%s)\s*\(' % MARKS, body)
        if kind == 'marks' and not marks:
            faults.append('%s (%s) stands under "marks" and calls none of the marking functions' % (name, file))
        if kind != 'marks' and marks:
            faults.append('%s (%s) marks: it belongs under "marks"' % (name, file))
        wrote = writes(pointers, body)
        if kind == 'reads' and wrote:
            faults.append('%s (%s) stands under "reads" and writes: %s' % (name, file, ', '.join(sorted(wrote))))
        if kind == 'marked below':
            below = [f for f in set(re.findall(r'\b(\w+)\s*\(', body)) for b in bodies(bare(texts[file]), f)
                     if re.search(r'\b(?:%s)\s*\(' % MARKS, b[1])]
            if not below and not re.search(r'->\s*(?:Read|ReadScatter)\s*\(', body):
                faults.append('%s (%s) stands under "marked below" and calls nothing that marks' % (name, file))
    return faults


MUTANTS = [
    # file, the text, what becomes of it, what is broken; the calls' test must see it
    (STRING, '  MarkExportWrite(dst, n);\n', '', 'strncpy marks nothing'),
    (STRING, '  MarkExportWrite(dst, n);\n', '  MarkExportWrite(dst, std::strlen(dst));\n', 'strncpy marks the text alone'),
    (STRING, '    MarkExportWrite(at++, 1);', '    MarkExportWrite(token, 1), ++at;', 'strtok marks the token\'s start'),
    (STRING, '    MarkExportWrite(dst, 1);\n', '', 'strcpy_s without a source marks nothing'),
    (STRING, '  MarkExportWrite(dst, bytes);\n  return end ? 0 : kErange;', '  if (end) MarkExportWrite(dst, bytes);\n  return end ? 0 : kErange;', 'strcpy_s of a text too long marks nothing'),
    (STRING, '  MarkExportWrite(dst, bytes);\n  return end ? 0 : kErange;', '  MarkExportWrite(dst, bytes - 1);\n  return end ? 0 : kErange;', 'strcpy_s leaves its 0'),
    (STRING, '  std::strcpy(dst, src);\n  MarkExportWrite(dst, bytes);\n', '  std::strcpy(dst, src);\n', 'lstrcpyA marks nothing'),
    (STRING, '  std::strcpy(dst, src);\n  MarkExportWrite(dst, bytes);\n', '  std::strcpy(dst, src);\n  MarkExportWrite(dst, bytes - 1);\n', 'lstrcpyA leaves its 0'),
    (STRING, '      MarkExportWrite(dst, (size_t(i) + 1) * 2);\n', '      MarkExportWrite(dst, size_t(i) * 2);\n', 'wcsncpy_s leaves its 0'),
    (STRING, '  MarkExportWrite(dst, bytes + 1);\n', '', 'lstrcpynA marks nothing'),
    (STRING, '  MarkExportWrite(dst, bytes + 1);\n', '  MarkExportWrite(dst, bytes);\n', 'lstrcpynA leaves its 0'),
    (STRING, '  MarkExportWrite(end, bytes);\n', '  MarkExportWrite(dst, bytes);\n', 'lstrcatA marks the text before'),
    (STRING, '  MarkExportWrite(dst, size_t(d - dst) * 2);\n', '  MarkExportWrite(src, size_t(d - dst) * 2);\n', 'wcscpy marks its source'),
    (STRING, '  MarkExportWrite(dest, size_t(d - dest) * 2);\n', '  MarkExportWrite(dest, size_t(d - dest));\n', 'wcsncpy marks half'),
    (STRING, '  MarkExportWrite(dst, size_t(dstsz) * 2);\n', '', 'wcsncpy_s of a text too long marks nothing'),
    (STRING, '    MarkExportWrite(dst, 2);\n', '', 'wcsncpy_s without a source marks nothing'),
    (CRYPT, '  MarkExportWrite(data.host_address(), size);\n', '', 'RC4 marks nothing'),
    (CRYPT, '  MarkExportWrite(qw_out.host_address(), size_t(size) * 8);\n', '  MarkExportWrite(qw_out.host_address(), size);\n', 'the swap counts bytes'),
    (CRYPT, '  MarkExportWrite(buf.host_address(), buf_size);\n', '', 'random bytes are not marked'),
    (CRYPT, '  MarkExportWrite(out.host_address(), 8);\n', '', 'DES3 ECB marks nothing'),
    (CRYPT, '  MarkExportWrite(out.host_address(), size_t(inp_size / 8) * 8);\n', '  MarkExportWrite(out.host_address(), inp_size / 8);\n', 'DES3 CBC counts blocks'),
    (CRYPT, '  MarkExportWrite(out_ptr.host_address(), 16);\n', '', 'AES ECB marks nothing'),
    (CRYPT, '  MarkExportWrite(out_ptr.host_address(), size_t(out - out_ptr.as<uint8_t*>()));', '  MarkExportWrite(out_ptr.host_address(), 16);', 'AES CBC marks one block'),
    (NET, '  MarkReceived(buf_ptr, buf_len, ret, socket->offline());\n  if (ret < 0)', '  if (ret < 0)', 'recv marks nothing'),
    (NET, '    rex::memory::MarkExportWrite(to, n);', '', 'a queued datagram is not marked'),
    (NET, 'std::min(uint32_t(ret), length)', 'length', 'a receive marks the whole buffer'),
    ('system/xmemory.cpp', '  if (length && ExportWriteCardsOn()) MarkHostWrite', '  if (length) MarkHostWrite', 'the key does nothing'),
    ('system/xmemory.cpp', '  if (!length || !ExportWriteCardsOn()) return;', '  if (!length) return;', 'the key does nothing for the ring'),
    ('system/xmemory.cpp', 'physical_address & 0x1FFFFFFFu;\n  std::atomic', 'physical_address;\n  std::atomic', 'a view\'s bits stay in the ring\'s address'),
    ('system/xmemory.cpp', 'std::min<size_t>(length, 0x20000000u - physical)', 'length', 'marks beyond physical memory'),
    ('../include/rex/audio/xma/output_rule.h', '    if (after) piece(0u, after);\n', '', 'the ring\'s second piece is left'),
    ('../include/rex/audio/xma/output_rule.h', 'if (!wrote || ', 'if (', 'a pass that wrote nothing marks all'),
    ('../include/rex/audio/xma/output_rule.h', 'if (before < after) {', 'if (before <= after) {', 'a full ring marks nothing'),
]


def pieces(t):
    """The generated files of the calls' test out of the sources."""
    h, x = t['../include/rex/system/xmemory.h'], t['system/xmemory.cpp']
    at = h.index('inline void MarkStoreCardsAt(')
    cards = h[at:h.index('// Port 1737 (memory_export_write_cards', at)].replace('void NoteHostStoreCards(u32 guest_address, u32 length) noexcept;', '')
    cards += function(x, 'MarkHostWrite')
    cards += 'static bool ExportWriteCardsOn() noexcept { return Latched(); }\n'
    cards += function(x, 'MarkExportWrite') + function(x, 'MarkExportWritePhysical')
    assert cards.count('std::atomic_thread_fence(std::memory_order_release);\n') == 2
    cards = cards.replace('std::atomic_thread_fence(std::memory_order_release);\n', 'AtMark();\n')
    s, c, n = t[STRING], t[CRYPT], t[NET]
    string = '#include <strings.h>\n' + s[s.index('namespace rex::kernel::crt {'):s.index('REX_HOOK(')].replace('REX_PLATFORM_WIN32', '0')
    at = c.index('typedef struct {\n  uint8_t S[256];')
    crypt = c[at:c.index('typedef struct {', at + 8)] + function(c, 'XeCryptBnQw_SwapDwQwLeBe_entry')
    crypt += c[c.index('void XeCryptRandom_entry('):c.index('void XeCryptHmacSha_entry(')]
    net = function(n, 'TakeDatagram') + function(n, 'MarkReceived') + function(n, 'NetDll_recv_entry') + function(n, 'NetDll_recvfrom_entry')
    net = net.replace('REX_PLATFORM_WIN32', '0')  # (the Switch's ways, here and in the strings)
    return {'cards.inc': cards, 'string.inc': string, 'crypt.inc': crypt, 'net.inc': net,
            'rex/audio/xma/output_rule.h': t['../include/rex/audio/xma/output_rule.h']}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--clang', default='C:/devkitPro/msys2/clang64/bin/clang++.exe')
    ap.add_argument('--mutants', action='store_true')
    ap.add_argument('--from', dest='first', type=int, default=0)
    ap.add_argument('--to', type=int, default=len(MUTANTS))
    ap.add_argument('--print', action='store_true', help='the exports with what the text says of them, for export_cards.txt')
    a = ap.parse_args()
    files = [os.path.relpath(f, SRC).replace('\\', '/') for f in sorted(glob.glob(SRC + 'kernel/**/*.cpp', recursive=True))]
    texts = {f: read(SRC + f) for f in files}
    if a.print:
        for name, (file, fn, pointers, body, raw) in exports(texts).items():
            print(name, os.path.basename(file), 'MARKS' if re.search(MARKS, body) else ', '.join(sorted(writes(pointers, body))) or '-')
        return 0
    table = read(LIST)
    faults = check_list(texts, table)
    for f in faults:
        print('export_cards_test:', f)
    # the list's own test: a new export, a mark taken away, a writer called a reader
    new = dict(texts)
    new[NET] += '\nu32 NetDll_new_entry(u32 caller, mapped_void out, u32 size) {\n  std::memset(out, 0, size);\n  return 0;\n}\nREX_EXPORT(__imp__NetDll_new, rex::kernel::xam::NetDll_new_entry)\n'
    less = dict(texts)
    less[CRYPT] = less[CRYPT].replace('  MarkExportWrite(data.host_address(), size);\n', '')
    seen = [len(check_list(new, table)) > len(faults), len(check_list(less, table)) > len(faults),
            len(check_list(new, table + '\nreads:\n  NetDll_new\n')) > len(faults)]
    if not all(seen):
        faults.append('the list does not see its own broken forms: %s' % seen)
        print('export_cards_test:', faults[-1])
    x = read(SRC + 'audio/xma_context.cpp')
    work = bare(function(x, 'XmaContext::Work') if 'XmaContext::Work(' not in x else x[x.index('XmaContext::Work('):])
    order = [work.index('mark_written = '), work.index('mark_written();'), work.index('mark_written();', work.index('mark_written();') + 5)]
    stores = [m.start() for m in re.finditer(r'data\.output_buffer_write_offset = output_rb', work)]
    if not (len(stores) == 2 and order[1] < stores[0] < order[2] < stores[1]):
        faults.append('xma_context.cpp: each way that says where the output ends marks it first')
        print('export_cards_test:', faults[-1])
    print('export_cards_test (list): %d exports and hooks with a guest pointer: %s' % (len(listed(table)), 'FAILED' if faults else 'ok'))
    if faults:
        return 1

    clang = a.clang if os.path.exists(a.clang) else shutil.which('clang++')
    if not clang:
        print('export_cards_test (calls): skipped: no clang++ (--clang)')
        return 0
    t = {f: read(SRC + f) for f in {m[0] for m in MUTANTS} | {'../include/rex/system/xmemory.h', '../include/rex/audio/xma/output_rule.h'}}
    third = ROOT + '/sdk/thirdparty'
    with tempfile.TemporaryDirectory() as tmp:
        def make(*args):
            p = subprocess.run([clang, *args], capture_output=True, text=True)
            if p.returncode:
                sys.exit(p.stderr[:4000])
        make('-O1', '-w', '-x', 'c', '-c', third + '/aes_128/aes.c', '-o', tmp + '/aes.o')
        make('-std=c++23', '-O1', '-w', '-I', ROOT + '/sdk/include', '-c', SRC + 'core/ring_buffer.cpp', '-o', tmp + '/ring.o')

        def run(texts_):
            for name, text in pieces(texts_).items():
                os.makedirs(os.path.dirname(tmp + '/' + name), exist_ok=True)
                open(tmp + '/' + name, 'w', encoding='utf-8', newline='\n').write(text)
            make('-std=c++23', '-O1', '-static', '-w', '-I', tmp, '-I', ROOT + '/sdk/include', '-I', third, ROOT + '/tools/tests/export_cards_test.cpp',
                 tmp + '/aes.o', tmp + '/ring.o', '-o', tmp + '/t.exe')
            return subprocess.run([tmp + '/t.exe'], capture_output=True, text=True, timeout=120)
        p = run(t)
        print(p.stdout.strip())
        if p.returncode or not a.mutants:
            return 1 if p.returncode else 0
        missed = []
        for file, old, new_, what in MUTANTS[a.first:a.to]:
            if t[file].count(old) != 1:
                sys.exit('export_cards_test: %d times in %s: %s' % (t[file].count(old), file, old))
            if run({**t, file: t[file].replace(old, new_)}).returncode == 0:
                missed.append(what)
        print('export_cards_test: %d broken ways, %d not seen %s' % (len(MUTANTS[a.first:a.to]), len(missed), missed or ''))
        return 1 if missed else 0


if __name__ == '__main__':
    sys.exit(main())
