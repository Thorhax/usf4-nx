"""Port 956 (hydro-thunder-nx 92606f50): the PC tools of the build and of two scripts on a host that is not Windows.

  - app/cmake/banjo_renut_gpu.cmake: spirv-cross and uam get ".exe" only when CMAKE_HOST_WIN32; the variable is set in both branches before it is used;
  - tools/nvir_equiv.py: uam.exe on Windows, uam elsewhere (the module is imported with os.name as the host's and the other one);
  - tools/pgo_merge.py: the gcov tool's Windows path is unchanged; elsewhere $DEVKITPRO's, else /opt/devkitpro.
Run: python tools/tests/host_exe_suffix_test.py
"""
import os
import re
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def read(*p):
    with open(os.path.join(ROOT, *p), encoding='utf-8', newline='') as f:
        return f.read().replace('\r\n', '\n')


class HostExe(unittest.TestCase):
    def test_cmake(self):
        t = read('app', 'cmake', 'banjo_renut_gpu.cmake')
        a = t.index('if(CMAKE_HOST_WIN32)\n        set(_banjo_host_exe ".exe")')
        self.assertIn('else()\n        set(_banjo_host_exe "")\n    endif()', t[a:a + 200])
        self.assertLess(a, t.index('spirv-cross${_banjo_host_exe}'))
        self.assertLess(a, t.index('uam${_banjo_host_exe}'))
        self.assertNotIn('spirv-cross.exe', t)
        self.assertNotIn('uam.exe"', t)

    def test_nvir_equiv(self):
        t = read('tools', 'nvir_equiv.py')
        self.assertRegex(t, r"UAM = os\.path\.join\(ROOT, 'out', 'deko3d_tools', 'uam-build', 'uam\.exe' if os\.name == 'nt' else 'uam'\)")

    def test_pgo_merge(self):
        t = read('tools', 'pgo_merge.py')
        m = re.search(r"TOOL = \((.*?)\)\n", t, re.S)
        self.assertIsNotNone(m)
        ns = {'os': os}
        exec('TOOL = (' + m.group(1) + ')', ns)  # on this host
        if os.name == 'nt':
            self.assertEqual(ns['TOOL'], 'C:/devkitPro/devkitA64/bin/aarch64-none-elf-gcov-tool.exe')
        else:
            self.assertTrue(ns['TOOL'].endswith('devkitA64/bin/aarch64-none-elf-gcov-tool'))
        for name, value in (('nt', 'C:/devkitPro/devkitA64/bin/aarch64-none-elf-gcov-tool.exe'),):
            class FakeOs:
                pass
            fake = FakeOs()
            fake.name = name
            fake.environ = {}
            fake.path = os.path
            ns2 = {'os': fake}
            exec('TOOL = (' + m.group(1) + ')', ns2)
            self.assertEqual(ns2['TOOL'], value)
        fake = FakeOs()
        fake.name = 'posix'
        fake.environ = {'DEVKITPRO': '/x/devkitpro'}
        fake.path = os.path
        ns3 = {'os': fake}
        exec('TOOL = (' + m.group(1) + ')', ns3)
        self.assertEqual(ns3['TOOL'].replace('\\', '/'), '/x/devkitpro/devkitA64/bin/aarch64-none-elf-gcov-tool')
        fake.environ = {}
        ns4 = {'os': fake}
        exec('TOOL = (' + m.group(1) + ')', ns4)
        self.assertEqual(ns4['TOOL'].replace('\\', '/'), '/opt/devkitpro/devkitA64/bin/aarch64-none-elf-gcov-tool')


if __name__ == '__main__':
    unittest.main()
