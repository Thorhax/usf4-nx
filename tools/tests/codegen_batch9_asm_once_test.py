"""codegen_batch9_asm_once_test.py: rule i5816 (the header's asm functions stand between .ifndef and .endif, so that an LTO link defines each once). RENUT_B9_RULES = folder with ca.py (default: tools/batch9 beside this folder)"""
import os,re,sys,tempfile,shutil,unittest,contextlib,io,subprocess,importlib
T=os.path.dirname(os.path.dirname(os.path.abspath(__file__))); sys.path[:0]=[os.environ.get('RENUT_B9_RULES') or os.path.join(T,'batch9'),T]
ca=importlib.import_module(os.environ.get('RENUT_B9_CA','ca')); GXX=os.environ.get('DEVKITPRO_GXX') or 'C:/devkitPro/devkitA64/bin/aarch64-none-elf-g++.exe'
if not hasattr(ca,'HOT'): ca.HOT=lambda root: __import__('glob').glob(root+'/app/generated/hot/n_*.h')  # (tools/codegen_batch9.py gives the rules this name)
if not os.path.exists(GXX): GXX=shutil.which('aarch64-none-elf-g++') or '/opt/devkitpro/devkitA64/bin/aarch64-none-elf-g++'
HEAD=r'''#define REX_FORGET() __asm__("" : : : "memory")
__asm__(
    "\t.pushsection .text.unlikely.one_kept,\"axG\",%progbits,one_kept,comdat\n"
    "\t.weak one_kept\none_kept:\n\tret\n\t.popsection\n");
#define REX_BULK_BEGIN_(n) ".pushsection .text.hot.rex_bulk." n ", \"axG\", %progbits, " n ", comdat\n.p2align 5\n.weak " n "\n.hidden " n "\n.type " n ", %function\n" n ":\n"
#define REX_BULK_END_(n) ".size " n ", . - " n "\n.popsection\n"
__asm__(REX_BULK_BEGIN_("RexBulkTwo")
    "\tret\n" REX_BULK_END_("RexBulkTwo"));
__asm__(".pushsection .text.RexThree,\"axG\",@progbits,RexThree,comdat\n\t.weak RexThree\nRexThree:\n"
        "\tret\n\t.popsection");
__asm__(".globl plain_word");
inline void body() {
  __asm__("bl one_kept" : : : "x30");
}
'''
class Test(unittest.TestCase):
    def setUp(s): s.d=tempfile.mkdtemp(); os.makedirs(s.d+'/app/generated/hot'); s.q=s.d+'/app/generated/renut_pch.h'
    def tearDown(s): shutil.rmtree(s.d)
    def rule(s,text):
        open(s.q,'w',encoding='utf-8',newline='').write(text); o=io.StringIO()
        with contextlib.redirect_stdout(o): ca.i5816_asm_functions_once(s.d)
        return o.getvalue(),open(s.q,encoding='utf-8',newline='').read()
    def test_text(s):
        for t in (HEAD,HEAD.replace('\n','\r\n')):
            o,a=s.rule(t); s.assertIn(': 3 places',o); s.assertEqual(re.findall(r'\.ifndef (\w+)',a),['one_kept','RexBulkTwo','RexThree']); s.assertEqual(a.count('.endif'),3)
            s.assertEqual(re.sub(r'"\.ifndef \w+\\n" | "\\n\.endif\\n"','',a),t); o,b=s.rule(a); s.assertIn(': 0 places',o); s.assertEqual(a,b)
    @unittest.skipUnless(os.path.exists(GXX),'no Switch compiler here')
    def test_link(s):
        def link(lto):
            O=[]
            for n in 'ab':
                c='%s/%s.cpp'%(s.d,n); open(c,'w').write('#include "app/generated/renut_pch.h"\nextern "C" void f%s() { __asm__("bl one_kept\\n\\tbl RexBulkTwo\\n\\tbl RexThree" : : : "x30"); }\n'%n)
                subprocess.run([GXX,'-O2','-I',s.d,'-c',c,'-o',c+'.o']+lto,check=True,capture_output=True); O.append(c+'.o')
            r=subprocess.run([GXX,'-O2','-r','-nostdlib']+(lto and ['-flto=1','-flinker-output=nolto-rel'])+O+['-o',s.d+'/r.o'],capture_output=True,text=True); return r.returncode,r.stderr
        lto=['-flto','-fno-fat-lto-objects']; open(s.q,'w').write(HEAD); s.assertEqual(link([])[0],0); k,e=link(lto); s.assertNotEqual(k,0); s.assertIn('already defined',e)
        s.rule(HEAD); s.assertEqual(link([])[0],0); s.assertEqual(link(lto),(0,''))
if __name__=='__main__': unittest.main()
