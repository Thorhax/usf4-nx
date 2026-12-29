"""codegen_batch9_kept_stub_test.py: rule i5815 (the stub behind a promoted site's guards asks the shared words itself), on the stub's own text: a small model of its instructions runs both forms.
RENUT_B9_RULES = folder with ca.py (default: tools/batch9 beside this folder), RENUT_B9_P = p.py's folder (default: the same)"""
import os,re,sys,random,tempfile,shutil,unittest,contextlib,io
T=os.path.dirname(os.path.dirname(os.path.abspath(__file__))); R=os.environ.get('RENUT_B9_RULES') or os.path.join(T,'batch9'); sys.path[:0]=[R,T]
import importlib
ca=importlib.import_module(os.environ.get('RENUT_B9_CA','ca')); sys.path[:0]=[os.environ.get('RENUT_B9_P') or R]
if not hasattr(ca,'HOT'): ca.HOT=lambda root: __import__('glob').glob(root+'/app/generated/hot/n_*.h')  # (tools/codegen_batch9.py gives the rules this name)
import p as P
M=(1<<64)-1; TARGETS=0x7100000000; ANCHOR=0x7000400000; CTX=0x5550; BASE=0x8_0000_0000
HEAD='''extern "C" __attribute__((visibility("hidden"))) uint64_t rex_targets[2048];
[[gnu::always_inline]] static inline uint64_t rex_target_word_(uint32_t t) {
  return *(const volatile uint64_t*)((const char*)rex_targets + (size_t)((t ^ (t >> 10)) & (2047u * 8u)));
}
[[gnu::always_inline]] static inline PPCFunc* rex_word_function_(uint64_t word) {
  return (PPCFunc*)(rex_anchor_() + ((int64_t)word >> 32));
}
[[gnu::noinline]] inline void RexCallTarget(PPCContext& ctx, uint8_t* base, uint32_t t) {
  const uint64_t word = rex_target_word_(t);
  if ((uint32_t)word == t) [[likely]] return rex_word_function_(word)(ctx, base);
  return RexCallTargetMiss(ctx, base, t);
}
#define REX_CALL_INDIRECT_FUNC_AT_COLD(function, site, x) RexCallTarget(ctx, base, (uint32_t)(x))
'''
def tree(d):
    os.makedirs(d+'/app/generated/hot',exist_ok=True); q=d+'/app/generated/renut_pch.h'; open(q,'w',encoding='utf-8',newline='\n').write(HEAD); return q
def run(f,*a):
    o=io.StringIO()
    with contextlib.redirect_stdout(o): f(*a)
    return o.getvalue()
def model(text,t,words,seed):
    """runs the stub; the called function spoils what a call may spoil; returns (calls, registers, sp)"""
    a=text.index('"rex_call_target_kept:'); b=text.index('.size rex_call_target_kept',a); I=[]; lab={}
    for l in ''.join(re.findall(r'"((?:[^"\\]|\\.)*)"',text[a:b])).replace('\\n','\n').replace('\\t','\t').split('\n'):
        l=l.strip()
        if re.match(r'\w+:$',l): lab.setdefault(l[:-1],len(I))
        elif l and l[0]!='.': I.append(l)
    rnd=random.Random(seed); X={i:rnd.getrandbits(64) for i in range(31)}; Q={i:rnd.getrandbits(128) for i in range(32)}; X[1]=BASE; X[2]=rnd.getrandbits(32)<<32|t; X[27]=CTX; X[30]=0xAAAA; sp=0x1000; mem={}; calls=[]; pc=0; zf=False; x0=(dict(X),dict(Q))
    val=lambda n:(X[int(n[1:])]&(0xFFFFFFFF if n[0]=='w' else M))
    def spoil():
        for i in list(range(0,18)): X[i]=rnd.getrandbits(64)
        for i in list(range(0,8))+list(range(16,32)): Q[i]=rnd.getrandbits(128)
        for i in range(8,16): Q[i]=Q[i]&M|rnd.getrandbits(64)<<64
    for _ in range(300):
        l=I[pc]; pc+=1; o,_,r=l.partition(' '); z=[y.strip() for y in re.split(r',(?![^\[]*\])',r)]
        if o in('stp','ldp'):
            n=16 if z[0][0]=='q' else 8; ad=sp+int(re.search(r'#(\d+)',z[2])[1]); f=Q if z[0][0]=='q' else X
            assert 0x1000-288<=ad and ad+2*n<=0x1000 and sp==0x1000-288, 'outside the frame'
            for k in(0,1):
                if o=='stp': mem[ad+k*n]=f[int(z[k][1:])]
                else: f[int(z[k][1:])]=mem[ad+k*n]
        elif o in('sub','add') and z[0]=='sp': sp+=int(z[2][1:])*(1 if o=='add' else -1)
        elif o=='eor': X[int(z[0][1:])]=(val(z[1])^val(z[2])>>int(z[3].split('#')[1]))&0xFFFFFFFF
        elif o=='and': X[int(z[0][1:])]=val(z[1])&int(z[2][1:],16)
        elif o=='adrp': X[int(z[0][1:])]={'rex_targets':TARGETS+0x123,'RexSiteAnchor':ANCHOR}[z[1]]&~0xFFF
        elif o=='add' and z[2].startswith(':lo12:'): assert z[2]==':lo12:rex_targets'; X[int(z[0][1:])]=val(z[1])+0x123
        elif o=='add': v=val(z[2]); v-=(v>>63)<<64; X[int(z[0][1:])]=(val(z[1])+(v>>int(z[3].split('#')[1])))&M
        elif o=='ldr': g=re.match(r'\[(x\d+), (w\d+), uxtw\]$',z[1]); X[int(z[0][1:])]=words[(val(g[1])+val(g[2])-TARGETS-0x123)//8]
        elif o=='mov': X[int(z[0][1:])]=val(z[1])
        elif o=='cmp': zf=val(z[0])==val(z[1])
        elif o=='b.ne': pc=pc if zf else lab[z[0][:-1]]
        elif o=='b': pc=lab[z[0][:-1]]
        elif o=='bl':
            assert z[0]=='rex_call_target_kept_c' and sp%16==0; w=words[((t>>3)^(t>>13))&2047]; calls.append((X[0],X[1],X[2]&0xFFFFFFFF,'found' if w&0xFFFFFFFF==t else 'looked up')); 
            if w&0xFFFFFFFF==t: calls[-1]=(X[0],X[1],(ANCHOR+((w-((w>>63)<<64))>>32))&M)
            spoil(); X[30]=pc
        elif o=='blr': assert sp%16==0; calls.append((X[0],X[1],val(z[0]))); spoil(); X[30]=pc
        elif o=='ret': assert sp==0x1000 and X[30]==0xAAAA; X.pop(16); x0[0].pop(16); keep=lambda q:{i:q[i] for i in range(8,16)}; assert X==x0[0] and keep(Q)==keep(x0[1]),'a register changed'; return calls
        else: raise AssertionError('no model of '+l)
    raise AssertionError('no return')
class Test(unittest.TestCase):
    def setUp(s): s.d=tempfile.mkdtemp()
    def tearDown(s): shutil.rmtree(s.d)
    def test_same_call(s):
        q=tree(s.d); run(P.i530b_cold_call_keeps_integers,s.d); a=open(q).read(); assert '1 place' in run(ca.i5815_kept_stub_asks_itself,s.d); b=open(q).read(); assert a!=b
        rnd=random.Random(5)
        for i in range(400):
            t=0x82000000+rnd.randrange(0x200000)*4; w=[rnd.getrandbits(64) for _ in range(2048)]; k=((t>>3)^(t>>13))&2047; off=rnd.choice([-1,1])*rnd.randrange(1,1<<30)
            if i%4: w[k]=(off&0xFFFFFFFF)<<32|t
            x=model(a,t,w,i); y=model(b,t,w,i); s.assertEqual(x,y); s.assertEqual(len(y),1); s.assertEqual(y[0][:2],(CTX,BASE))
            if i%4: s.assertEqual(y[0][2],ANCHOR+off)
    def test_twice_and_line_ends(s):
        q=tree(s.d); run(P.i530b_cold_call_keeps_integers,s.d); t=open(q).read(); open(q,'w',newline='\r\n').write(t); run(ca.i5815_kept_stub_asks_itself,s.d); b=open(q,'rb').read(); assert b.count(b'\n')==b.count(b'\r\n'); assert ' 0 places' in run(ca.i5815_kept_stub_asks_itself,s.d); assert open(q,'rb').read()==b
    def test_other_forms_stay(s):
        for x,y in (('(t >> 10)','(t >> 9)'),('stp x16, x17','stp x17, x16'),('mov x0, x27','mov x0, x26'),('rex_targets[2048]','rex_targets[4096]')):
            q=tree(s.d); run(P.i530b_cold_call_keeps_integers,s.d); t=open(q).read(); assert x in t; t=t.replace(x,y); open(q,'w').write(t); assert ' 0 places' in run(ca.i5815_kept_stub_asks_itself,s.d); assert open(q).read()==t
if __name__=='__main__': unittest.main()
