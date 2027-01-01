"""tests/codegen_batch9_scratch_slots_test.py: i5487 (batch 10; the general form of agent Y's 1790): the scratch slots a loop stores on its way out.

    python tools/tests/codegen_batch9_scratch_slots_test.py          small made-up loops: which slots the rule takes and which not, walked as below
    ... --gen A [--module q5487.py] [--walks N] [--faults N]         a whole generated folder
--gen A: a generated folder in front of the rule. The rule runs on every body of A in memory; the old and the new text of each changed body are then walked side by side, the same way taken in both, and wherever a word
under r1 can be seen (a load, a pointer into the frame, a call, the return) the two frames must hold the same. Each line the rule wrote is then left out once: some walk must notice.
--module: q5487.py (default: the one of tools/batch9); --walks, --faults: walks a body, walks a fault.
RENUT_B9_RULES=<folder>: other rules than tools/batch9."""
import argparse, atexit, collections, contextlib, glob, io, os, random, re, shutil, sys, tempfile
HERE = os.path.dirname(os.path.abspath(__file__)); sys.dont_write_bytecode = True
RULES = next((d for d in (os.environ.get('RENUT_B9_RULES'), os.path.join(HERE, '..', 'batch9'), os.path.join(HERE, '..', 'tools', 'batch9'), HERE) if d and os.path.isfile(os.path.join(d, 'q5487.py'))), None)
OWN = os.path.join(HERE, '..', '..', 'app', 'generated')      # this test's own tree, if it stands in tools/tests of one
def rules(root):
    """the ideas of q5487.py, as the runner loads them"""
    G = {'IDEAS': {}, 'HOT': lambda r: sorted(glob.glob(r + '/app/generated/hot/n_*.h')), '__name__': 'rules'}
    with open(os.path.join(RULES, 'q5487.py'), encoding='utf-8') as f: exec(compile(f.read(), 'q5487.py', 'exec'), G)
    return G['IDEAS'], G
def tree(header, copies):
    """a made-up tree: its header and its hot copies"""
    r = tempfile.mkdtemp(prefix='b9_'); atexit.register(shutil.rmtree, r, True); os.makedirs(r + '/app/generated/hot')
    for p, t in [('renut_pch.h', header)] + [('hot/' + k, v) for k, v in copies.items()]:
        with open(r + '/app/generated/' + p, 'w', encoding='utf-8', newline='') as f: f.write(t)
    return r
def quiet(f, root):
    """the idea's own line, not printed"""
    o = io.StringIO()
    with contextlib.redirect_stdout(o): f(root)
    return int(re.search(r': (\d+) places', o.getvalue())[1])
G = {}
R1=r'(?:l_|ll_|m_|ctx\.)?r1'
CMT=lambda l: re.sub(r'//.*','',l)
ST=re.compile(r'simde_mm_store_si128\(\(simde__m128i\*\)REX_STACK_VEC\((?:REX_R(?:1[ZP]?|QZ?)\(%s(?:\.u32)?\)|%s\.u32), (-\d+), [^;]*?\), (.*)\);\s*$'%(R1,R1)); SC=re.compile(r'^\s*BANJO_HOT_STORE_D_(\w+)\((?:REX_R(?:1[ZP]?|QZ?)\(%s(?:\.u32)?\)|%s\.u32), (-\d+), (.*)\);\s*$'%(R1,R1))
OUT=re.compile(r'\bctx, base\b|\(ctx\b|\breturn\b|\bsub_[0-9A-F]{8}\(|f_sub_|INTERLOCKED|REX_SYNC')
def swapless(e):
    q=re.match(r'^REX_BSWAP128(?:_BY|_TWO)?\((.*?)(?:, rex_sw\w+)?\)$',e.strip()); return ('be',q[1].strip()) if q else ('raw',e.strip())
def walk(old,new,a,b,rnd,skip=None,lim=1500):
    """None, or the line where the two memories differ"""
    lab={}
    for i in range(a,b):
        g=re.match(r'^(loc_\w+):',old[i])
        if g: lab[g[1]]=i
    O={}; N={}; var={}; ptr={}; i=a+1; n=0; t=0; jumped=False
    def put(mem,off,size,v): [mem.__setitem__(off+k,(v,k)) for k in range(0,size,4)]
    def stmts(s,at):
        for k,q in enumerate(re.findall(r'(if \(s\.Note\(.*?16\)\) simde_mm_store_si128\(.*?\);|BANJO_HOT_STORE_D_\w+\(.*?\);|rex_slot\w+ = .*?;)(?=\s|$)',s)):
            if skip==(at,k): continue
            x=ST.search(q); y=SC.match(q); z=re.match(r'(rex_slot\w+) = (.*);$',q)
            if x: put_v(int(x[1]),16,swapless(x[2]))
            elif y: put_v(int(y[2]),8 if '64' in y[1] else 4,('w',re.sub(r'^std::bit_cast<u32>\((.*)\)$',r'\1',y[3])))
            elif z:
                d=[int(v) for v in re.findall(r'\), (-\d+)',z[2])]; size=16 if 'si128' in z[2] else 8 if 'U64' in z[2] else 4; var[z[1]]=[N.get(d[0]+k) for k in range(0,size,4)]
    def put_v(off,size,v):
        w=var.get(v[1]) or ['?']*4
        for k in range(0,size,4): N[off+k]=w[k//4]
    def see(off,size): return any(O.get(x)!=N.get(x) for x in range((off)&~3,off+size,4))
    while i<b and n<lim:
        n+=1; o=CMT(old[i]).rstrip('\r'); P=new[i].split('\n'); own=P[-1]; own_c=CMT(own).rstrip('\r'); pre=[p for p in P[:-1]]
        if not jumped:      # (what stands in front of a label is on the way that falls into it, a jump passes it)
            for j,p in enumerate(pre): stmts(CMT(p),(i,j))
        jumped=False
        x=ST.search(o); y=SC.match(o); t+=1
        if x and re.match(r'^\s*if \(s\.Note',o) or y:
            off,size,v=(int(x[1]),16,swapless(x[2])[1]) if x else (int(y[2]),8 if '64' in y[1] else 4,y[3]); W=[(v,t,k) for k in range(0,size,4)]
            for k in range(0,size,4): O[off+k]=W[k//4]
            z=re.match(r'^\s*(rex_slot\w+) = (.*);\s*$',own_c)
            if z: assert re.sub(r'^(?:float|REX_SINGLE_AS_STORED)\((.*)\)$',r'\1',z[2])==v,(z[2],v); var[z[1]]=W
            else:
                for k in range(0,size,4): N[off+k]=W[k//4]
            i+=1; continue
        # what this line sees
        e=o
        while True:      # the last argument of a lane macro is not read behind the rule
            g=re.search(r'REX_STACK_(?:LANE|LANE_PLAIN|WORD)(_R)?\((\w+), (\d), ',e)
            if not g: break
            j=g.end(); d=1
            while d: d+={'(':1,')':-1}.get(e[j],0); j+=1
            e=e[:g.start()]+'LANE'+e[j:]
        S=[]
        if not re.search(r'read out of the register below',own):
            S+=[(int(k),8 if 'U64' in e or 'F64' in e else 16 if 'si128' in e or 'VEC(' in e else 4) for k in re.findall(r'(?:REX_R(?:1[ZP]?|QZ?)\(%s(?:\.u32)?\)|%s\.u32), (-\d+)'%(R1,R1),re.sub(r'ea = REX_STACK_VEC_EA\([^;]*;','',e))]
        q=re.match(r'^\s*(\w+)\.[us]64 = (?:REX_ONE_SUM\()?%s\.[us]64 \+ (-?\d+)\)?;\s*$'%R1,o)
        if q: ptr[q[1]]=int(q[2])
        else:
            for r in list(ptr):
                g=re.match(r'^\s*(?:ctx\.)?(\w+)(?:\.u(?:32|64))? = (?:ctx\.)?%s(?:\.u(?:32|64))?;\s*$'%re.escape(r),o)
                if g: ptr[g[1]]=ptr[r]
                g=re.match(r'^\s*ea = \(%s\.u32(?: \+ (\d+)u)?\) & ~0xF;\s*$'%re.escape(r),o)
                if g: ptr['ea']=ptr[r]+int(g[1] or 0)&~15
                elif re.search(r'\b%s\b'%re.escape(r),re.sub(r'^\s*%s(?:\.\w+)? = '%re.escape(r),'',o)) and re.search(r'load_si128|LOAD_SPLAT|REX_RAW_ADDR|STORE|REX_LOAD',o): S.append((ptr[r]&~15,16))
            for r in list(ptr):
                if re.search(r'(?<![\w.])%s(?:\.\w+)? = '%re.escape(r),o) and not re.match(r'^\s*(?:ctx\.)?\w+(?:\.u(?:32|64))? = (?:ctx\.)?(?:%s)(?:\.u(?:32|64))?;'%'|'.join(map(re.escape,ptr)),o) and not re.match(r'^\s*ea = \((?:%s)\.u32'%'|'.join(map(re.escape,ptr)),o): del ptr[r]
        if any(see(*k) for k in S): return i
        if OUT.search(o) and 's.Stopped' not in o and any(O.get(x)!=N.get(x) for x in set(O)|set(N)): return i
        g=re.match(r'^\s*if \(.*\bgoto (loc_\w+);',o); h=re.match(r'^\s*goto (loc_\w+);',o); sw='switch' in o
        if re.match(r'^\s*(?:\[\[\w+\]\] )?return;',o): return None
        if h: i=lab[h[1]]; jumped=True; continue
        if g and rnd.random()<.5:
            k=re.search(r'\{ (rex_slot.*|if \(s\.Note.*|BANJO_HOT.*) goto loc_\w+; \}',own_c)
            if k: stmts(k[1],(i,'g'))
            i=lab[g[1]]; jumped=True; continue
        i+=1
    return None
def whole(gen, walks, faults):
    """every body of a generated folder in front of the rule: what was counted"""
    tot=collections.Counter()
    for p in sorted(glob.glob(gen+'/hot/n_*.h')):
        s=open(p,encoding='utf-8',newline='').read(); L=s.split('\n'); 
        for a,b,nm,par in G['bodies'](L):
            old=L[a:b]; k=G['slots_on_the_way_out'](L,a,b,nm,par)
            if not k: continue
            tot['bodies']+=1; tot['places']+=k; new=L[a:b]; rnd=random.Random(5487); W=walks; bad=[walk(old,new,0,b-a,rnd) for _ in range(W)]; tot['walks']+=W; tot['differ']+=sum(x is not None for x in bad)
            if any(x is not None for x in bad): x=next(x for x in bad if x is not None); print(p[-12:],nm,'line',x,old[x][:160])
            F=[]
            for i,l in enumerate(new):
                P=l.split('\n')
                for j,q in enumerate(P[:-1]):
                    if '// 5487' in q and '{};' not in q: F.append(((i,j),0))
                g=re.search(r'\{ (rex_slot.*|if \(s\.Note.*|BANJO_HOT.*) goto',CMT(P[-1]))
                if g: F+= [((i,'g'),z) for z in range(len(re.findall(r'(?:rex_slot\w+ = |STORE_D_\w+\(|store_si128)',g[1])))]
            for f in F: seen=any(walk(old,new,0,b-a,random.Random(z),f) is not None for z in range(faults)); tot['faults']+=1; tot['faults seen']+=seen; (print('  not seen:',nm,f,new[f[0][0]][:200].replace('\n',' | ')) if not seen else None)
    return tot
V = 'if (s.Note((u32)(ea), 16)) simde_mm_store_si128((simde__m128i*)REX_STACK_VEC(REX_R1(l_r1.u32), %d, ea), REX_BSWAP128(simde_mm_load_si128((simde__m128i*)%s.u8)));'
def vec(d, v): return '\tea = REX_STACK_VEC_EA(l_r1.u32, %d, (r9.u32) & ~0xF);\n\t' % d + V % (d, v) + '\n'
def word(d, r): return '\tBANJO_HOT_STORE_D_U32(REX_R1(l_r1.u32), %d, %s.u32);\n' % (d, r)
TURN = '\tr10.s64 = r10.s64 + -1;\n\tcr6.compare<uint32_t>(r10.u32, 0, xer);\n\tif (!cr6.eq) goto loc_82000010;\n'; LOOP = '\tr10.s64 = 8;\nloc_82000010:\n\ts.Hit(1);\n\tl_v0 = l_v1;\n'
OUT_ = '\tcr6.compare<uint32_t>(r11.u32, 0, xer);\n\tif (cr6.eq) goto loc_82000040;\n\ts.Hit(2);\n'; END = '\ts.Hit(3);\n%s\treturn;\nloc_82000040:\n\ts.Hit(4);\n%s\treturn;\n'
READ = '\tr8.u64 = REX_LOAD_D_U32(REX_R1(l_r1.u32), %d);\n'
CASES = [      # name, text, places the rule takes
    ('a vector, one way out', LOOP + vec(-128, 'l_v0') + TURN + END % ('', ''), 1),
    ('a vector, two ways out', LOOP + vec(-128, 'l_v0') + OUT_ + TURN + END % ('', ''), 1),
    ('two vectors, read on one way out', LOOP + vec(-128, 'l_v0') + vec(-144, 'l_v1') + OUT_ + TURN + END % (READ % -124, ''), 2),
    ('a word, stored behind the way out', LOOP + OUT_ + word(-96, 'r11') + TURN + END % ('', READ % -96), 1),
    ('stored twice a turn, two values', LOOP + vec(-128, 'l_v0') + OUT_ + vec(-128, 'l_v1') + TURN + END % ('', ''), 2),
    ('read on every turn', LOOP + vec(-128, 'l_v0') + READ % -128 + '\tr7.u64 = r7.u64 + r8.u64;\n' + TURN + END % ('', ''), 0),
    ('a call on every turn', LOOP + vec(-128, 'l_v0') + '\tsub_82000100(ctx, base);\n' + TURN + END % ('', ''), 0),
    ('a pointer to it goes into memory', LOOP + '\tr9.s64 = l_r1.s64 + -128;\n\tBANJO_HOT_STORE_D_U32(REX_RQ(r31), 0, r9.u32);\n' + vec(-128, 'l_v0') + TURN + END % ('', ''), 0),
    ("the caller's frame", LOOP + vec(128, 'l_v0') + TURN + END % ('', ''), 0),
    ('read on every turn through REX_R1P(l_r1.u32)', LOOP + vec(-128, 'l_v0') + '\tr8.u64 = REX_LOAD_D_U32(REX_R1P(l_r1.u32), -124);\n\tr7.u64 = r7.u64 + r8.u64;\n' + TURN + END % ('', ''), 0),
    ('read on every turn through REX_R1Z(l_r1)', LOOP + vec(-128, 'l_v0') + '\tr8.u64 = REX_LOAD_D_U32(REX_R1Z(l_r1), -124);\n\tr7.u64 = r7.u64 + r8.u64;\n' + TURN + END % ('', ''), 0),
    ('read on every turn through REX_RQ(l_r1)', LOOP + vec(-128, 'l_v0') + '\tr8.u64 = REX_LOAD_D_U32(REX_RQ(l_r1), -124);\n\tr7.u64 = r7.u64 + r8.u64;\n' + TURN + END % ('', ''), 0),
    ('read on every turn through REX_RQZ(l_r1)', LOOP + vec(-128, 'l_v0') + '\tr8.u64 = REX_LOAD_D_U32(REX_RQZ(l_r1), -124);\n\tr7.u64 = r7.u64 + r8.u64;\n' + TURN + END % ('', ''), 0),
    ('read on every turn through l_r1.u32', LOOP + vec(-128, 'l_v0') + '\tr8.u64 = REX_LOAD_D_U32(l_r1.u32, -124);\n\tr7.u64 = r7.u64 + r8.u64;\n' + TURN + END % ('', ''), 0),
    ('read on every turn through a copy of the register', '\tr9.u64 = l_r1.u64;\n' + LOOP + vec(-128, 'l_v0').replace('r9', 'r6') + '\tr8.u64 = REX_LOAD_D_U32(r9.u32, -124);\n\tr7.u64 = r7.u64 + r8.u64;\n' + TURN + END % ('', ''), 0),
    ('read on every turn through a second name of the register', '\tPPCRegister m_r1{};\n\tm_r1.u64 = l_r1.u64 - 160;\n' + LOOP + vec(-128, 'l_v0') + '\tr8.u64 = REX_LOAD_D_U32(REX_RQ(m_r1), 36);\n\tr7.u64 = r7.u64 + r8.u64;\n' + TURN + END % ('', ''), 0),
    ('a word of it written over in another form', LOOP + vec(-128, 'l_v0') + '\tBANJO_HOT_STORE_D_U32(REX_RQ(l_r1), -124, r11.u32);\n' + TURN + END % ('', READ % -124), 0),
    ('the register in forms that reach no slot', '\tctx.r1.u64 = l_r1.u64;\n' + LOOP + vec(-128, 'l_v0') + '\tr8.u64 = REX_LOAD_D_U32(REX_RQ(l_r1), 96);\n\tr7.u64 = REX_LOAD_U32(t6__0 ? l_r1.u32 : r31.u32 + 4);\n' + TURN + END % ('', ''), 1),
    ('no loop', '\tl_v0 = l_v1;\n' + vec(-128, 'l_v0') + OUT_ + 'loc_82000010:\n' + END % ('', ''), 0),
]
def small():
    """the made-up loops: how many faults"""
    H = 'template <class S>\n[[gnu::always_inline]] static inline void f_sub_%s(PPCContext& __restrict ctx, uint8_t* base, [[maybe_unused]] S& s) {\n\tPPCRegister l_r1 = ctx.r1;\n\ts.Hit(0);\n'; bad = 0; tot = collections.Counter()
    for n, (name, t, want) in enumerate(CASES):
        a = '820000%02X' % n; r = tree('', {'n_%s.h' % a: H % a + t + '}\n'}); x = whole(r + '/app/generated', 300, 400); tot.update(x)
        if x['places'] != want: bad += 1; print('FAIL: %s: %d places, expected %d' % (name, x['places'], want))
        if x['differ'] or x['faults'] != x['faults seen'] or want and not x['faults']: bad += 1; print('FAIL: %s: %s' % (name, dict(x)))
        f = G['IDEAS']['i5487_scratch_slots_stored_on_the_way_out']
        if quiet(f, r) != want or want and quiet(f, r): bad += 1; print('FAIL: %s: as the runner calls it, or a second time' % name)
    print('%d made-up loops, %d walks, %d of %d faults seen: %d wrong' % (len(CASES), tot['walks'], tot['faults seen'], tot['faults'], bad)); return bad
def main():
    global G, RULES
    ap = argparse.ArgumentParser(); ap.add_argument('--gen'); ap.add_argument('--module'); ap.add_argument('--walks', type=int, default=400); ap.add_argument('--faults', type=int, default=4000); a = ap.parse_args()
    if a.module and os.path.basename(a.module) != 'q5487.py': ap.error('--module: a file named q5487.py')
    if a.module: RULES = os.path.dirname(os.path.abspath(a.module))
    if not RULES: print('OK; skipped: everything (no q5487.py)'); return 0
    G = rules('')[1]
    if not a.gen: bad = small(); print(('FAILED' if bad else 'OK') + '; skipped: the walks over a whole generated folder (--gen A)'); return int(bool(bad))
    tot = whole(a.gen, a.walks, a.faults); print(dict(tot)); ok = tot['places'] and not tot['differ'] and tot['faults'] - tot['faults seen'] <= tot['faults'] // 20
    print('OK' if ok else 'FAILED'); return int(not ok)
if __name__ == '__main__': sys.exit(main())
