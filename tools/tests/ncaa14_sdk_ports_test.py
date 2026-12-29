#!/usr/bin/env python3
"""Ports 893-899 (ncaa14-nx's SDK and renderer fixes): source-structure checks, one function per port.

A key must be DEFINED exactly once, at the scope its readers use (a REXCVAR_DECLARE at file scope against a define
inside a namespace is a link error that -fsyntax-only cannot see), and each fix must stay behind it.
Run: python tools/tests/ncaa14_sdk_ports_test.py
"""
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
failures = 0


def read(rel):
    return open(os.path.join(ROOT, rel), 'rb').read().decode('utf-8').replace('\r\n', '\n')


def check(ok, what):
    global failures
    if not ok:
        print('FAIL:', what)
        failures += 1


def defined_once(key, files):
    n = sum(len(re.findall(r'REXCVAR_DEFINE_\w+\(\s*%s\b' % re.escape(key), read(f))) for f in files)
    return n == 1


def declared_where_defined(key, define_file, other_files):
    """Every file that declares the key must be one the define is visible from: the same file, or a file that
    declares it at global scope against a global-scope define (the define is not inside a namespace block)."""
    text = read(define_file)
    at = re.search(r'REXCVAR_DEFINE_\w+\(\s*%s\b' % re.escape(key), text).start()
    depth = 0
    for line in text[:at].split('\n'):
        depth += len(re.findall(r'^\s*namespace\b[^;{]*\{', line)) - len(re.findall(r'^\s*\}\s*(//.*)?\s*namespace|^\s*\}\s*//\s*namespace', line))
    in_namespace = depth > 0
    for f in other_files:
        if re.search(r'REXCVAR_DECLARE\(\s*\w+\s*,\s*%s\s*\)' % re.escape(key), read(f)):
            check(not in_namespace, '%s: declared in %s but defined inside a namespace in %s' % (key, f, define_file))


def port_893():
    f = 'sdk/src/core/fiber_posix.cpp'
    t = read(f)
    check(defined_once('fiber_guard_no_context', [f]), '893: fiber_guard_no_context defined once')
    check('!from && target && REXCVAR_GET(fiber_guard_no_context)' in t, '893: SwitchTo refuses with no current fiber')
    check('if (tls_current_ == this)' in t and 'else if (is_thread_fiber_)' in t, '893: Destroy clears only its own pointer; the old form behind the key')


def port_894():
    f = 'sdk/src/filesystem/devices/host_path_file.cpp'
    t = read(f)
    check(defined_once('host_file_size_update_on_write', [f]), '894: host_file_size_update_on_write defined once')
    check('entry_ && out_bytes_written && REXCVAR_GET(host_file_size_update_on_write)' in t, '894: null guards and the key')
    check('uint64_t(byte_offset) + uint64_t(*out_bytes_written) > uint64_t(entry_->size())' in t,
          '894: only a write past the cached end asks the disk')


def port_895():
    f = 'sdk/src/filesystem/virtual_file_system.cpp'
    t = read(f)
    check(defined_once('vfs_open_canonical_path', [f]), '895: vfs_open_canonical_path defined once')
    start = t.index('X_STATUS VirtualFileSystem::OpenFile(')
    body = t[start:t.index('\nX_STATUS ', start + 10) if '\nX_STATUS ' in t[start + 10:] else len(t)]
    check('const std::string_view open_path = canonical_on ? std::string_view(canonical_path) : path;' in body,
          '895: one open_path, the old path behind the key')
    # Every lookup and the create use open_path; the caller's path is for log lines only.
    uses = re.findall(r'(utf8_find_base_guest_path|utf8_find_name_from_guest_path|ResolvePath|GetChild|CreatePath)\(([^)]*)\)', body)
    bad = [(fn, arg) for fn, arg in uses if arg.strip() == 'path']
    check(not bad, '895: no lookup still takes the raw path: %s' % bad)


def port_896():
    f = 'sdk/src/kernel/xam/xam_enum.cpp'
    t = read(f)
    check(defined_once('xam_create_enumerator_empty', [f]), '896: xam_create_enumerator_empty defined once')
    declared_where_defined('xam_create_enumerator_empty', f, ['sdk/src/kernel/xam/apps/xmp_app.cpp'])
    check('item_size > 0x100000u || items_per_enumerate > 0x10000u' in t, '896: the sizes are range-checked')
    check('!handle_out.guest_address()' in t, '896: a null out handle is refused')
    check('*handle_out = e->handle();' in t and 'AppendItem' not in t[t.index('XamCreateEnumeratorHandle_entry'):t.index('XamGetPrivateEnumStructureFromHandle_entry')],
          '896: the enumerator stays empty')
    g = 'sdk/src/kernel/xam/apps/xmp_app.cpp'
    u = read(g)
    check(defined_once('xmp_create_title_playlist_enumerator', [g]), '896: xmp_create_title_playlist_enumerator defined once')
    check('case 0x00070025:' in u and 'buffer_length < 12' in u, '896: the XMP message checks its buffer')


def port_897():
    f = 'sdk/src/kernel/xboxkrnl/xboxkrnl_io.cpp'
    t = read(f)
    check(defined_once('stfs_create_device_utility', [f]), '897: stfs_create_device_utility defined once')
    body = t[t.index('u32 StfsCreateDevice_entry'):t.index('u32 StfsControlDevice_entry')]
    check('return X_STATUS_UNSUCCESSFUL' not in body, '897: no failure is passed to the title (the stub answered success)')
    check('UtilityDeviceMountPath(index)' in body and 'host_path.empty()' in body, '897: the capped names from the rules header')


def port_898():
    f = 'sdk/src/kernel/xboxkrnl/xboxkrnl_io.cpp'
    t = read(f)
    check(defined_once('ncaa14_io_complete_after_iosb', [f]), '898: ncaa14_io_complete_after_iosb defined once')
    body = t[t.index('u32 NtReadFile_entry'):t.index('u32 NtReadFileScatter_entry')]
    check('/*notify_completion=*/!complete_after_iosb' in body, '898: Read does not notify while the key is on')
    set_at = body.index('ev->Set(0, false);')
    done_at = body.index('file->CompleteIo(')
    check(set_at < done_at, '898: the completion is told after the event is set')
    check(body.index('StoreIoStatus(IosbHost(io_status_block), result, bytes_read') < done_at, '898: ... and after the status block is written')
    check('complete_after_iosb && signal_event && file' in body, '898: only the synchronous branch that read, and a file')
    check('void XFile::CompleteIo(' in read('sdk/src/system/xfile.cpp') and 'void CompleteIo(' in read('sdk/include/rex/system/xfile.h'),
          '898: CompleteIo declared and defined')


def port_899():
    u = 'app/src/renut_engine/gpu/ultimate.cpp'
    check(defined_once('ncaa14_deko3d_zero_stream_slot', [u]), '899: ncaa14_deko3d_zero_stream_slot defined once')
    # A define inside a namespace against a read outside it is a link error that -fsyntax-only cannot see: the define
    # sits before this file's first namespace block, and the key is read in the same file only.
    t = read(u)
    check(t.index('REXCVAR_DEFINE_BOOL(ncaa14_deko3d_zero_stream_slot') < t.index('\nnamespace '), '899: defined at file scope')
    check('REXCVAR_DECLARE(bool, ncaa14_deko3d_zero_stream_slot)' not in ''.join(
        read(f) for f in ['app/src/renut_engine/gpu/ultimate.h', 'app/src/renut_engine/gpu/render/vertex_format.cpp']),
        '899: read through Deko3DZeroStreamSlotOn only')
    d = read('app/src/renut_engine/gpu/render/draw.cpp')
    # (port 1427: both binds go through BindZeroStream; ports 1615 and 1619: and those of the two short ways; tt_range_objects: and the range objects')
    check(d.count('return BindZeroStream(cmd, layout);') + d.count('if (!BindZeroStream(cmd, layout))') == 5 and
          'const u32 slot = layout.zero_slot;' in d, '899: all five zero binds use the layout\'s slot')
    check('plume::RenderInputSlot zero_slot(kZeroStreamSlot, 0)' not in d, '899: no bind left on the fixed slot')
    check('const bool fixed = slot == kZeroStreamSlot;' in d and 'if (fixed && g_bound.zero_bound && ZeroStreamOnceOn())' in d and
          'g_bound.zero_bound = fixed;' in d, '899: "bound once a list" only for slot 16')
    v = read('app/src/renut_engine/gpu/render/vertex_format.cpp')
    check('layout.zero_slot, ' in v and 'kZeroStreamSlot,\n' not in v.split('RENUT_ROW(usage')[-1][:400], '899: the missing-input elements name the layout slot')
    p = read('app/src/renut_engine/gpu/render/pipeline.cpp')
    check('!layout.streams[e.slotIndex].used' in p, '899: the raw-input scan leaves the zero stream\'s elements alone')


def port_901():
    for f, lib in (('sdk/cmake/rexglue_switch.cmake', 'DEVKITPRO'), ('app/thirdparty/plume/CMakeLists.txt', 'PLUME_SWITCH_PORTLIBS_ROOT')):
        t = read(f)
        check('EXISTS "${%s}/portlibs/switch/lib/libz.a"' % lib in t or 'EXISTS "${%s}/portlibs/switch/lib/libz.a")' % lib in t,
              '901: %s links z only when libz.a exists' % f)
        check(not re.search(r'target_link_libraries\([^)]*\b z nx\b', t.split('REXGLUE_SWITCH_NVK_SDK}/lib/libvulkan.a')[0]),
              '901: no unconditional "z nx" in the no-NVK branch of %s' % f)


def main():
    port_893()
    port_894()
    port_895()
    port_896()
    port_897()
    port_898()
    port_899()
    port_901()
    print('ncaa14_sdk_ports_test: %s' % ('ok' if not failures else '%d failures' % failures))
    return 1 if failures else 0


if __name__ == '__main__':
    sys.exit(main())
