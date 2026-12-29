#!/usr/bin/env python3
"""Port 1670: the way from a handle straight to a semaphore's word (rex/system/util/handle_words.h, rex/thread/lasting_words.h).

The table's own code runs here: SetHandleWord, ClearHandleWord and PublishWord are taken out of
sdk/src/system/util/object_table.cpp and built around the real headers with a small object and table; what the two imports do
with a word is SemaphoreOf + TryTake / TryGive, as in xboxkrnl_threading.cpp. Checked:
  rules    published only for a handle that still names the object; a second handle; a closed one; a slot used again by
           something that is no semaphore; a slot past the array; a second table; more semaphores than lasting words.
  events   port 1672: an event in the same entry, by its handle and by a header in the game's memory; the room for them.
  threads  five threads poll and release through handles while a sixth closes and creates semaphores in the same slots: each
           word's units add up, a word whose semaphore is gone refuses, and a thread that was told of a close finds no word.
  source   every place that changes a table entry's object says so to the array.
    python tools/tests/handle_words_test.py [seconds]
"""
import os
import re
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
CLANG = 'C:/devkitPro/msys2/clang64/bin/clang++.exe'


def body(text, head):
    """the function that starts with `head`, up to its closing brace in the first column"""
    a = text.index(head)
    return text[a:text.index('\n}\n', a) + 3]


def main():
    src = open(os.path.join(ROOT, 'sdk/src/system/util/object_table.cpp'), encoding='utf-8').read().replace('\r\n', '\n')
    parts = [body(src, 'void ObjectTable::SetHandleWord('), body(src, 'void ObjectTable::ClearHandleWord('),
             body(src, 'void ObjectTable::PublishWord(')]
    parts.insert(0, body(src, 'static bool MakeEventLast('))  # port 1672
    # source: the entry's object is written in these functions only, and each of them tells the array
    for head, call in (('X_STATUS ObjectTable::AddHandle(', 'SetHandleWord(slot, object)'),
                       ('X_STATUS ObjectTable::RemoveHandleLocked(', 'ClearHandleWord(GetHandleSlot(handle))'),
                       ('void ObjectTable::PurgeAllObjects(', 'ClearHandleWord(slot)'),
                       ('void ObjectTable::Reset(', 'ClearHandleWord(slot)')):
        assert call in body(src, head), head
    writes = len(re.findall(r'(?:entry\.|entry->|\]\.)object = ', src))
    assert writes == 5, 'entry.object is written in %d places, 5 were known (AddHandle, RemoveHandleLocked, PurgeAllObjects, ' \
                        'RestoreHandle and the comment in Restore)' % writes
    threading = open(os.path.join(ROOT, 'sdk/src/core/threading_posix.cpp'), encoding='utf-8').read()
    assert 'word_.Retire();' in threading and 'LastingWords<SemaphoreWord>::Make(count, maximum, true)' in threading

    code = open(os.path.join(ROOT, 'tools/tests/handle_words_test_main.h'), encoding='utf-8').read()
    code = code.replace('//@PARTS@', '\n'.join(parts))
    with tempfile.TemporaryDirectory() as d:
        cpp, exe = os.path.join(d, 't.cpp'), os.path.join(d, 't.exe')
        open(cpp, 'w', encoding='utf-8').write(code)
        r = subprocess.run([CLANG, '-O2', '-std=c++23', '-static', '-Wall', '-Wno-unknown-attributes', '-I',
                            os.path.join(ROOT, 'sdk/include'), cpp, '-o', exe], capture_output=True, text=True)
        if r.returncode:
            sys.exit(r.stdout + r.stderr)
        r = subprocess.run([exe] + sys.argv[1:], capture_output=True, text=True, timeout=160)
        print(r.stdout.strip())
        if r.returncode:
            sys.exit('handle_words_test: FAILED ' + r.stderr)
    print('handle_words_test: ok')


if __name__ == '__main__':
    main()
