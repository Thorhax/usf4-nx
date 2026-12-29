#!/usr/bin/env python3
# Port 795 (pgr3-nx's profile tools, 2026-12-15; its out/prof/chain.py): where the address of each sampled load in machine code came from.
# Paths made the base's: the hand-written natives from app/src/cpu/hot/hand.txt, a run as its folder (rex/rex_profile.log and renut_*.log in it).
# chain.py LABEL PROFILE ELF "thread" MIN_CPU: where the address of each sampled load in machine code came from (the 24 instructions before it)
#   --syms FILE: the symbols from a list (nm's output) when the ELF is stripped (port 795)
import sys,re,struct,bisect,subprocess,collections,os,tempfile
label,prof,elf,thread=sys.argv[1:5]; mincpu=float(sys.argv[5]); W=24
BIN='C:/devkitPro/devkitA64/bin/aarch64-none-elf-'
def _symbols(elf):
    """(addresses, names) of the functions, sorted: nm on the ELF, or (port 795) a symbol list given with --syms FILE (nm's output,
    with or without sizes, demangled here through c++filt), for a stripped ELF whose code bytes are still the build's."""
    if '--syms' in sys.argv:
        rows = []
        for l in open(sys.argv[sys.argv.index('--syms') + 1], encoding='utf-8', errors='replace'):
            p = l.split()
            if len(p) >= 3 and p[-2] in ('t', 'T', 'w', 'W'):
                rows.append((int(p[0], 16), p[-1]))
        rows.sort()
        names = subprocess.run([BIN_ + 'c++filt.exe'], input='\n'.join(n for _, n in rows), capture_output=True, text=True,
                               errors='replace').stdout.splitlines()
        if len(names) != len(rows):
            names = [n for _, n in rows]
        return [a for a, _ in rows], names
    A, N = [], []
    for l in subprocess.run([BIN_ + 'nm.exe', '-n', '-C', '--defined-only', elf], capture_output=True, text=True, errors='replace').stdout.splitlines():
        p = l.split(' ', 2)
        if len(p) == 3 and p[1] in 'tTwW': A.append(int(p[0], 16)); N.append(p[2])
    return A, N
BIN_ = 'C:/devkitPro/devkitA64/bin/aarch64-none-elf-'
A, N = _symbols(elf)
hand=set(re.findall(r'(?m)^([0-9A-F]{8})\b',open(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'app', 'src', 'cpu', 'hot', 'hand.txt')).read()))
def machine(n):
    m=re.search(r'sub_([0-9A-F]{8})',n)
    if 'banjo::hand::' in n or (m and m.group(1) in hand): return False
    return bool(re.match(r'(__imp__)?sub_[0-9A-F]{8}(?:$|\.)',n) or 'banjo::hot::' in n[:30])
pcs=collections.Counter(); take=False
for l in open(prof,encoding='utf-8',errors='replace'):
    m=re.match(r'-- thread \d+ "([^"]*)": CPU ([\d.]+)%',l)
    if m: take=m[1].startswith(thread) and float(m[2])>=mincpu; continue
    if l.startswith('-- ') or l.startswith('===='): take=False; continue
    m=re.match(r'\s+[\d.]+%\s+pc image\+0x([0-9a-f]+) x(\d+)',l)
    if m and take: pcs[int(m[1],16)]+=int(m[2])
e=open(elf,'rb').read(); phoff=struct.unpack_from('<Q',e,0x20)[0]; phn=struct.unpack_from('<H',e,0x38)[0]; segs=[]
for i in range(phn):
    t,fl,off,va,pa,fs,ms,al=struct.unpack_from('<IIQQQQQQ',e,phoff+56*i)
    if t==1: segs.append((va,off,fs))
def raw(va,n):
    for v,o,s in segs:
        if v<=va and va+n<=v+s: return e[o+va-v:o+va-v+n]
    return b'\0'*n
todo=[]
for pc,c in pcs.items():
    i=bisect.bisect_right(A,pc)-1
    if i<0 or not machine(N[i]): continue
    start=max(A[i],pc-4*W); todo.append((pc,c,start))
blob=b''; where=[]
for pc,c,start in todo: where.append(len(blob)); blob+=raw(start,pc+4-start)
fd,path=tempfile.mkstemp(suffix='.bin'); os.write(fd,blob); os.close(fd)
dis=subprocess.run([BIN+'objdump.exe','-D','-b','binary','-m','aarch64',path],capture_output=True,text=True).stdout; os.remove(path)
ins={}
for l in dis.splitlines():
    m=re.match(r'\s*([0-9a-f]+):\s+[0-9a-f]{8}\s+(\S+)\s*(.*?)\s*(//.*)?$',l)
    if m: ins[int(m[1],16)]=(m[2],m[3])
REG=re.compile(r'\b(?:([wx])(\d+)|(sp|wsp))\b')
def regs(s): return ['sp' if m[3] else 'r'+m[2] for m in REG.finditer(s)]
LOAD=re.compile(r'(ldr|ldp|ldur|ldrs|ldnp)'); STORE=re.compile(r'(str|stp|stur|stnp|st1|st2)'); NODEF=re.compile(r'(cmp|cmn|tst|ccmp|ccmn|fcmp|fccmp|b|b\..*|cbz|cbnz|tbz|tbnz|ret|br|nop|prfm|msr|hint)$')
def parse(op,args):
    # -> (kind, defs, srcs, base)
    if op in('bl','blr'): return ('call',['r%d'%i for i in range(19)]+['r30'],[],None)
    if STORE.match(op) or NODEF.match(op): return ('other',[],[],None)
    b=args.find('[')
    if LOAD.match(op) and b>=0:
        inside=regs(args[b:args.find(']')]); d=regs(args[:b])
        return ('load',d,inside,inside[0] if inside else None)
    parts=args.split(',',1); d=regs(parts[0]); s=regs(parts[1]) if len(parts)>1 else []
    if op.startswith('ld1'): return ('load',[],regs(args[b:]),None)
    return ('rev' if op.startswith('rev') else 'alu',d,s,None)
def trace(seq,idx,reg,depth=0):
    # where reg's value at seq[idx] came from: a set of ('mem'|'ctx'|'stack'|'call'|'early'), and whether a rev lay on the way
    if reg in('sp','r27','r28') or depth>8: return {'early'},False
    for j in range(idx-1,-1,-1):
        k,d,s,base=seq[j]
        if reg in d:
            if k=='call': return {'call'},False
            if k=='load': return {'stack' if base=='sp' else 'ctx' if base=='r27' else 'mem'},False
            out=set(); rv=(k=='rev')
            for r in s:
                o,v=trace(seq,j,r,depth+1); out|=o; rv|=v
            return (out or {'early'}),rv
    return {'early'},False
K=collections.Counter(); ctxoff=collections.Counter(); m=0; dist=collections.Counter(); deep=collections.Counter()
for (pc,c,start),at in zip(todo,where):
    n=(pc+4-start)//4; seq=[parse(*ins.get(at+4*i,('?',''))) for i in range(n)]; raw_i=[ins.get(at+4*i,('?','')) for i in range(n)]
    m+=c; k,d,s,base=seq[-1]; op,args=raw_i[-1]
    if k!='load':
        # a sample right after a load whose result this instruction needs counts with the load before it
        K['not a load']+=c; continue
    if base=='r27':
        K['the load of a guest register from the context (x27)']+=c
        mo=re.search(r'#(\d+)',args); off=int(mo[1]) if mo else 0; ctxoff[off]+=c; continue
    if base=='sp': K['the reload of a spilled value from the stack']+=c; continue
    src=set(); rv=False
    for r in s:
        o,v=trace(seq,n-1,r); src|=o; rv|=v
    if 'mem' in src:
        K['a load whose address was itself just loaded from memory (a chain link)'+(', through a byte swap' if rv else ', no swap')]+=c
        # how many links back within the window
        links=0; cur=s; idx=n-1
        # count consecutive mem links (approximate): follow the first mem-def register
        def nxt(idx,rs,depth=0):
            for r in rs:
                if r in('sp','r27','r28'): continue
                for j in range(idx-1,-1,-1):
                    kk,dd,ss,bb=seq[j]
                    if r in dd:
                        if kk=='load' and bb not in('sp','r27'): return j,ss
                        if kk in('alu','rev') and depth<8:
                            q=nxt(j,ss,depth+1)
                            if q: return q
                        break
            return None
        q=nxt(idx,cur)
        while q and links<6: links+=1; q=nxt(q[0],q[1])
        deep[min(links,4)]+=c
    elif 'ctx' in src: K['a load whose address came from a guest register reloaded from the context']+=c
    elif 'stack' in src: K['a load whose address came from a stack reload']+=c
    elif 'call' in src: K['a load whose address a call returned']+=c
    else: K['a load whose address was known early (not from a recent load)']+=c
print('== %s: %d samples in machine code'%(label,m))
for k,c in K.most_common(): print('   %5.1f %%  %s'%(100*c/m,k))
ch=sum(c for k,c in K.items() if 'chain link' in k)
print('   chain links by how many loads feed each other in a row (within %d instructions): '%W+', '.join('%s%d: %.1f %%'%('' if d<4 else '>=',d,100*c/m) for d,c in sorted(deep.items())))
def rn(off):
    return {0:'r3',8:'r0',16:'r1',24:'r2'}.get(off,('r%d'%(off//8) if 32<=off<=248 else {256:'lr',264:'ctr',272:'xer'}.get(off,'+%d (cr / fp / vector)'%off)))
t=sum(ctxoff.values())
print('   guest registers loaded from the context: '+', '.join('%s %.1f %%'%(rn(o),100*c/m) for o,c in ctxoff.most_common(10)))
