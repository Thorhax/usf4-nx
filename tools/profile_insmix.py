#!/usr/bin/env python3
# Port 795 (pgr3-nx's profile tools, 2026-12-15; its out/prof/insmix.py): the kinds of instruction a thread's samples land on in machine (recompiled) code.
# Paths made the base's: the hand-written natives from app/src/cpu/hot/hand.txt, a run as its folder (rex/rex_profile.log and renut_*.log in it).
# insmix.py LABEL PROFILE ELF "thread" [MIN_CPU]: the kinds of instruction a thread's samples land on in machine (recompiled) code
#   --syms FILE: the symbols from a list (nm's output) when the ELF is stripped (port 795)
import sys,re,struct,bisect,subprocess,collections,os,tempfile
label,prof,elf,thread=sys.argv[1:5]; mincpu=float(sys.argv[5]) if len(sys.argv)>5 else 15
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
def fn(pc):
    i=bisect.bisect_right(A,pc)-1; return N[i] if i>=0 else '?'
def machine(n):
    m=re.search(r'sub_([0-9A-F]{8})',n)
    if 'banjo::hand::' in n or (m and m.group(1) in hand): return False
    return bool(re.match(r'(__imp__)?sub_[0-9A-F]{8}(?:$|\.)',n) or n.startswith('banjo::hot::n_') or 'banjo::hot::' in n[:30])
# samples: the thread's pc lines in the reports where it used at least MIN_CPU % of a core
pcs=collections.Counter(); on=False; take=False; nrep=0
for l in open(prof,encoding='utf-8',errors='replace'):
    m=re.match(r'-- thread \d+ "([^"]*)": CPU ([\d.]+)%',l)
    if m: on=m[1].startswith(thread); take=on and float(m[2])>=mincpu; nrep+=take; continue
    if l.startswith('-- ') or l.startswith('===='): on=take=False; continue
    m=re.match(r'\s+[\d.]+%\s+pc image\+0x([0-9a-f]+) x(\d+)',l)
    if m and take: pcs[int(m[1],16)]+=int(m[2])
total=sum(pcs.values()); mach={pc:c for pc,c in pcs.items() if machine(fn(pc))}
# the bytes: ELF program headers
e=open(elf,'rb').read(); phoff=struct.unpack_from('<Q',e,0x20)[0]; phn=struct.unpack_from('<H',e,0x38)[0]; segs=[]
for i in range(phn):
    t,fl,off,va,pa,fs,ms,al=struct.unpack_from('<IIQQQQQQ',e,phoff+56*i)
    if t==1: segs.append((va,off,fs))
def word(va):
    for v,o,s in segs:
        if v<=va<v+s: return e[o+va-v:o+va-v+4]
    return b'\0\0\0\0'
blob=b''.join(word(pc-4)+word(pc) for pc in sorted(mach))
fd,path=tempfile.mkstemp(suffix='.bin'); os.write(fd,blob); os.close(fd)
dis=subprocess.run([BIN+'objdump.exe','-D','-b','binary','-m','aarch64',path],capture_output=True,text=True).stdout; os.remove(path)
ins={}
for l in dis.splitlines():
    m=re.match(r'\s*([0-9a-f]+):\s+[0-9a-f]{8}\s+(\S+)\s*(.*)$',l)
    if m: ins[int(m[1],16)]=(m[2],m[3])
def kind(op,args):
    if re.match(r'(ldx|stx|ldax|stlx|cas|ldadd|ldclr|ldeor|ldset|swp|ldar|stlr)',op): return 'atomic'
    if op.startswith('prfm'): return 'prefetch'
    if re.match(r'(ldr|ldp|ldur|ld1|ld2|ld3|ld4|ldnp|ldtr)',op): return 'load'
    if re.match(r'(str|stp|stur|st1|st2|st3|st4|stnp)',op): return 'store'
    if re.match(r'(b|bl|br|blr|ret|cbz|cbnz|tbz|tbnz)$|b\.',op): return 'branch'
    if re.match(r'rev',op): return 'byte swap'
    if re.match(r'f|scvtf|ucvtf',op) or re.search(r'\b[vqsdh]\d+\b',args): return 'fp / simd'
    if op in('nop','udf','.inst','hint') or op.startswith('.'): return 'other'
    return 'integer alu'
def base(args):
    m=re.search(r'\[(\w+)',args); return m.group(1) if m else ''
K=collections.Counter(); after_load=0; bases=collections.Counter(); prev_k=collections.Counter(); ops=collections.Counter()
for i,pc in enumerate(sorted(mach)):
    c=mach[pc]; op,args=ins.get(8*i+4,('?','')); pop,pargs=ins.get(8*i,('?',''))
    k=kind(op,args); K[k]+=c; ops[op]+=c; pk=kind(pop,pargs); prev_k[pk]+=c
    if pk in('load','atomic'): after_load+=c
    if k in('load','store'):
        b=base(args); bases[('x27 (guest registers)' if b=='x27' else 'sp (stack)' if b=='sp' else 'other (guest / host memory)')]+=c
m=sum(mach.values())
print('== %s: %d reports, %d samples of the thread, %d (%.0f %%) in machine code'%(label,nrep,total,m,100*m/max(1,total)))
for k,c in K.most_common(): print('   %-12s %5.1f %%'%(k,100*c/m))
print('   right after a load or atomic: %.1f %% (a sample lands on the instruction after a slow one)'%(100*after_load/m))
print('   loads and stores by base register:',', '.join('%s %.1f %%'%(b,100*c/m) for b,c in bases.most_common()))
print('   top instructions:',', '.join('%s %.1f'%(o,100*c/m) for o,c in ops.most_common(14)))
