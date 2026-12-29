"""codegen_batch9_vector_base_test.py: idea 808b (tools/batch9/q808.py: the aligned vector accesses of a straight stretch share one masked base) on small functions, and on two trees.

    python tools/tests/codegen_batch9_vector_base_test.py                       small cases (a second)
    python tools/tests/codegen_batch9_vector_base_test.py OLD_GEN NEW_GEN [--faults N]   two app/generated folders, without and with the rule: every place, by another way than the rule's own

(1) Text: with `rex_vbN = REX_ADDR_D((u32)(ea), 0);`, the declaration line and `(rex_vbN + (k))` -> REX_RAW_ADDR(ea) put back, each body is the old one. (2) Meaning: the old body's lines from a base's making to each of its uses are run on random registers
(any statement that is not read gives its targets new random values, a call gives every register new ones), and `ea` at the use must be `ea` at the making + k, k a multiple of 16, with nothing but straight code in between (no label, jump, else, no block left).
--faults N: N planted faults (another displacement, another base, a register changed in between) must all be seen.RENUT_B9_RULES=<folder>: other rules than tools/batch9.
"""
import sys,re,glob,os,random
HEAD=re.compile(r'^(?!\t)(?!//)(?!#)[^\n;=]*\bvoid ((?:f_|o_)?sub_[0-9A-F]{8})\('); MK=re.compile(r'(rex_vb\d+) = REX_ADDR_D\(\(u32\)\(ea\), 0\); '); US=re.compile(r'\((rex_vb\d+) \+ \((-?\d+)\)\)'); DE=re.compile(r'^\tdecltype\(base \+ 0\) rex_vb0(?:, rex_vb\d+)*;$')
REG=r'(?:l_|ll_|m_|t_|ctx\.)?r\d+'; M=2**64-1; rnd=random.Random(8)
def bodies(t):
    L=[l.rstrip('\r') for l in t.split('\n')]; i=0; q=None
    while i<len(L):
        m=HEAD.match(L[i])
        if m and not L[i].rstrip().endswith(';'):
            j=i+1
            while not L[j].startswith('}'): j+=1
            yield m[1],L[i+1:j]; i=j
        i+=1
def value(e,S):
    """an integer expression of registers, numbers, + - & | ~ << >> and casts; None where it holds anything else"""
    e=re.sub(r'\bREX_ONE_SUM\(|\bREX_LOW_\(',lambda m:'one(' if 'ONE' in m[0] else 'low(',e); bad=[0]
    def r(m):
        if m[1] not in S: S[m[1]]=rnd.getrandbits(64)
        v=S[m[1]]; w=m[2]; return str({'u64':v,'s64':v,'u32':v&0xFFFFFFFF,'s32':((v&0xFFFFFFFF)^0x80000000)-0x80000000}[w])
    if re.search(r'REX_LOAD|\[|\?|\bif\b|"',e): return None
    e=re.sub(r'(?<![\w.])(%s)\.([us](?:64|32))\b'%REG,r,e); e=re.sub(r'(?<![\w.])(rex_[a-z]+\d+|rex_c\w*)\b',lambda m:str(S.setdefault(m[1],rnd.getrandbits(32))),e); e=re.sub(r'\bea\b',lambda m:str(S.setdefault('ea',rnd.getrandbits(32))),e); e=re.sub(r'\((?:u32|uint32_t)\)\(([^()]*)\)',r'((\1)&0xFFFFFFFF)',e); e=re.sub(r'(?<=[0-9A-Fa-f])(?:ull|u|U|ll)\b','',e); e=re.sub(r'\((?:u?int64_t)\)','',e)
    if re.search(r'[A-Za-z_]\w*',re.sub(r'0x[0-9A-Fa-f]+|\b(?:one|low)\(','',e)): return None
    try: return eval(e,{'one':lambda x:x&0xFFFFFFFF if 0 else x,'low':lambda x:x&0xFFFFFFFF})
    except Exception: return None
def step(l,S):
    """one line of straight code; False where it is not straight"""
    t=l.split('  // ')[0].strip()
    if not t or t.startswith('//') or re.fullmatch(r's\.Hit\(\d+\);',t) or t=='if (s.Stopped()) return;': return True
    if re.match(r'\w+:|#|case |default',t) or re.search(r'\bgoto\b|\belse\b|\bswitch\b|\bbreak\b|\bcontinue\b|\bwhile\b|\bfor\b',t) or t.count('{')!=t.count('}'): return False
    if re.search(r'\breturn\b',re.sub(r'if \(s\.\w+\(\)\) return;','',t)) and not re.match(r'if \(',t): return False
    if re.search(r'\b(?:f_|o_|__imp__)?sub_[0-9A-F]{8}\(|RexCall|REX_PROMOTED_CALL|REX_CALL|\bctx\b(?!\.)',t): S.clear(); return True
    a=re.fullmatch(r'(ea|(%s)\.([us]64)|rex_\w+) = ([^;]*);'%REG,t)
    if a:
        n=a[2] or a[1]; v=value(a[4],S)
        if v is None: S[n]=rnd.getrandbits(64 if a[2] else 32)
        else: S[n]=v&(M if a[2] else 0xFFFFFFFF)
        return True
    for n in re.findall(r'(?<![\w.])(%s)\.\w+ (?:[-+|&^]|<<|>>)?= '%REG,t): S[n]=rnd.getrandbits(64)
    if re.search(r'(?<!\w)ea (?:[-+|&^])?= ',t): S['ea']=rnd.getrandbits(32)
    for n in re.findall(r'[&](%s)\b|\b(%s)(?=[,)])'%(REG,REG),t):
        for k in n:
            if k: S[k]=rnd.getrandbits(64)   # handed on whole: may be written
    return True
def check(o,n):
    """None, or what is wrong"""
    if n and DE.match(n[0]): n=n[1:]
    if len(o)!=len(n): return 'lines %d %d'%(len(o),len(n)),0
    back=[US.sub('REX_RAW_ADDR(ea)',MK.sub('',l)) for l in n]
    if back!=o: return 'text: '+next(b for a,b in zip(o,back) if a!=b)[:120],0
    mk={}; uses=0
    for i,l in enumerate(n):
        m=MK.search(l)
        if m:
            if m[1] in mk: return 'made twice '+m[1],0
            mk[m[1]]=i
        for v,k in US.findall(l):
            if v not in mk: return 'used before made '+v,0
            uses+=1; k=int(k); a=mk[v]
            for t in range(3):
                S={}; S['ea']=rnd.getrandbits(32)
                # the lines in front of the making that give `ea` and its registers a meaning: from the last line that is not straight
                b=a
                while b>0 and a-b<400 and step(o[b-1],{}): b-=1
                for x in range(b,a): step(o[x],S)
                e0=S.get('ea',None)
                for x in range(a,i):
                    if not step(o[x],S): return 'not straight between: '+o[x].strip()[:100],0
                e1=S.get('ea',None)
                if k%16 or e0 is None or e1 is None or e0%16 or (e1-e0-k)&0xFFFFFFFF: return 'address %s: %s + %d in line %s'%(v,e0,k,l.strip()[:120]),0
    return None,uses
def small():
    """the shapes the rule must take, and those it must leave"""
    import importlib.util, tempfile, shutil
    here = os.path.dirname(os.path.abspath(__file__)); rules = os.environ.get('RENUT_B9_RULES') or os.path.join(os.path.dirname(here), 'batch9'); T = tempfile.mkdtemp(); os.makedirs(T + '/app/generated/hot')
    ld = lambda n: '\tsimde_mm_store_si128((simde__m128i*)l_v%d.u8, REX_BSWAP32X4(simde_mm_load_si128((simde__m128i*)REX_RAW_ADDR(ea))));' % n
    st = '\tif (s.Note((u32)(ea), 16)) simde_mm_store_si128((simde__m128i*)REX_RAW_ADDR(ea), REX_BSWAP32X4(simde_mm_load_si128((simde__m128i*)l_v1.u8)));'
    ea = lambda r, k: '\tea = (%s.u32%s) & ~0xF;' % (r, ' + %du' % k if k else '')
    C = {'loads': (3, [ea('l_r3', 0), ld(1), ea('l_r3', 16), ld(2), ea('l_r3', 48), ld(3)]),
         'stepped': (2, [ea('l_r3', 0), ld(1), '\tl_r3.s64 = l_r3.s64 + 32;', ea('l_r3', 0), ld(2)]),
         'stores': (2, [ea('l_r4', 0), st, '\tif (s.Stopped()) return;', ea('l_r4', 16), st, '\tif (s.Stopped()) return;']),
         'label between': (0, ['\tif (cr6.eq) goto loc_82000010;', ea('l_r3', 0), ld(1), 'loc_82000010:', ea('l_r3', 16), ld(2)]),
         'no multiple of 16': (0, [ea('l_r3', 0), ld(1), ea('l_r3', 8), ld(2)]),
         'pointer read anew': (0, [ea('l_r3', 0), ld(1), '\tl_r3.u64 = REX_LOAD_D_U32(l_r3.u32, 4);', ea('l_r3', 16), ld(2)]),
         'call between': (0, [ea('l_r3', 0), ld(1), '\t{ f_sub_82000100(ctx, base, s, l_r3); if (s.Stopped()) return; }', ea('l_r3', 16), ld(2)]),
         'one alone': (0, [ea('l_r3', 0), ld(1)])}
    text = '#pragma once\n' + ''.join('static inline void f_sub_8200%04X(PPCContext& ctx, uint8_t* base, S& s, PPCRegister& l_r3, PPCRegister& l_r4) {\n%s\n}\n' % (n * 256, '\n'.join(v[1])) for n, v in enumerate(C.values()))
    p = T + '/app/generated/hot/n_82000000.h'; open(p, 'w', newline='').write(text)
    sp = importlib.util.spec_from_file_location('q808', rules + '/q808.py'); m = importlib.util.module_from_spec(sp); m.HOT = lambda root: [p]; m.IDEAS = {}; sp.loader.exec_module(m); m.i808b_aligned_vectors_one_base(T)
    new = open(p, newline='').read(); bad = 0
    for (name, (want, _)), (h, a), (_, b) in zip(C.items(), bodies(text), bodies(new)):
        got = sum(len(US.findall(l)) for l in b); w = check(a, b)[0] if a != b else None; ok = got == want and w is None; bad += not ok; print('  %-20s %d places, %s' % (name, got, 'ok' if ok else 'WRONG (wanted %d) %s' % (want, w)))
    m.i808b_aligned_vectors_one_base(T); bad += open(p, newline='').read() != new; shutil.rmtree(T); print('small cases:', 'ok' if not bad else '%d WRONG' % bad); return bad
if __name__=='__main__':
    if len(sys.argv)<3: sys.exit(small())
    o,n=sys.argv[1:3]; N=int(sys.argv[sys.argv.index('--faults')+1]) if '--faults' in sys.argv else 0; bad=k=x=u=0; P=[]
    for q in sorted(glob.glob(n+'/hot/n_*.h')):
        t=open(q,encoding='utf-8',newline='').read(); s=open(o+'/hot/'+os.path.basename(q),encoding='utf-8',newline='').read()
        if s==t: continue
        k+=1; A,B=list(bodies(s)),list(bodies(t)); assert [a[0] for a in A]==[b[0] for b in B]
        ra,rb=s.split('\n'),[l for l in t.split('\n') if not DE.match(l.rstrip('\r'))]; assert len(ra)==len(rb),q
        for (h,a),(_,b) in zip(A,B):
            if a==b: continue
            x+=1; w,c=check(a,b); u+=c
            if w: bad+=1; print(os.path.basename(q),h,w) if bad<=12 else 0
            else: P.append((a,b))
    print('%d copies, %d bodies, %d accesses: %d differ'%(k,x,u,bad))
    if N:
        seen=[0]*3; did=[0]*3
        for f in range(N):
            a,b=rnd.choice(P); a,b=list(a),list(b); kind=f%3
            if kind==0: # another displacement
                i=rnd.choice([i for i,l in enumerate(b) if US.search(l)]); b[i]=US.sub(lambda m:'(%s + (%d))'%(m[1],int(m[2])+rnd.choice((16,-16,48))),b[i],1)
            elif kind==1: # another base
                c=[(i,m[1]) for i,l in enumerate(b) for m in US.finditer(l) if not MK.search(l)]; vs=sorted({m[1] for l in b for m in MK.finditer(l)})
                if len(vs)<2: continue
                i,v=rnd.choice(c); w=rnd.choice([z for z in vs if z!=v]); b[i]=b[i].replace('(%s + '%v,'(%s + '%w)
            else: # the register of the address changes in between, in both texts
                c=[(i,m[1]) for i,l in enumerate(b) for m in US.finditer(l) if not MK.search(l)]; i,v=rnd.choice(c); j=next(j for j,l in enumerate(b) if '%s = REX_ADDR_D('%v in l); e=[x for x in range(i,j,-1) if re.match(r'\tea = ',b[x])]
                if not e: continue
                r=re.search(REG,b[e[0]]); 
                if not r: continue
                z='\t%s.s64 = %s.s64 + 16;'%(r[0],r[0]); d=1 if DE.match(b[0]) else 0; b.insert(e[0],z); a.insert(e[0]-d,z)
            did[kind]+=1; seen[kind]+=check(a,b)[0] is not None
        print('faults planted and seen: displacement %d/%d, base %d/%d, register changed %d/%d'%(seen[0],did[0],seen[1],did[1],seen[2],did[2]))
    sys.exit(bad)
