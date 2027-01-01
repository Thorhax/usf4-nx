#!/usr/bin/env python3
# Port 795 (pgr3-nx's profile tools, 2026-12-15; its out/prof/breakdown.py; named profile_run_breakdown.py beside port 83's profile_breakdown.py): a run's CPU by core, thread, kind of code and function.
# Paths made the base's: the hand-written natives from app/src/cpu/hot/hand.txt, a run as its folder (rex/rex_profile.log and renut_*.log in it).
# breakdown.py RUN ELF OUT.md: the parked run's CPU by core, thread, kind of code and function (the profile's last 10 steady reports)
#   --syms FILE: the symbols from a list (nm's output) when the ELF is stripped (port 795)
import os
import sys,re,bisect,collections,subprocess,glob,statistics as st
run,elf,outp=sys.argv[1:4]
NM=r'C:\devkitPro\devkitA64\bin\aarch64-none-elf-nm.exe'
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
def kind(n):
    m=re.search(r'sub_([0-9A-F]{8})',n)
    if n.startswith('banjo::hand::') or 'banjo::hand::' in n[:60] or (m and m.group(1) in hand and ('sub_' in n[:40] or 'banjo::hot::' in n[:40])): return 'hand-optimised native'
    if 'banjo::hot::' in n[:40] or re.match(r'(__imp__)?sub_[0-9A-F]{8}(?:$|\.)',n): return 'machine (recompiled)'
    return 'native (host)'
def name(off):
    i=bisect.bisect_right(A,off)-1
    if i<0: return '?'
    n=N[i].replace('(anonymous namespace)','{anon}')
    d=0; out=''
    for ch in n:  # the name without its argument list (templates kept)
        if ch=='(' and d==0: break
        d+=ch=='<'; d-=ch=='>'; out+=ch
    return out[:120]
P=glob.glob(os.path.join(run, 'rex', 'rex_profile.log'))[0]
reps=[];cur=None;th=None
for l in open(P,encoding='utf-8',errors='replace'):
    m=re.match(r'==== [\d.]+ s \| mode: \w+ \| game ([\d.]+) fps \| CPU total (\d+)%',l)
    if m: cur=dict(fps=float(m[1]),total=int(m[2]),t={}); reps.append(cur); th=None; continue
    if cur is None: continue
    m=re.match(r'-- thread \d+ "([^"]*?)(#[^"]*)?": CPU ([\d.]+)% \| priority (\w+), preferred core (-?\d+), mask (\w+)',l)
    if m:
        tn=re.sub(r' \((F8|F).*$','',m[1]); th=cur['t'].setdefault(tn,dict(cpu=0.0,prio=m[4],core=int(m[5]),mask=int(m[6],16),pcs=collections.Counter()))
        th['cpu']+=float(m[3]); continue
    if l.startswith('-- '): th=None; continue
    m=re.match(r'\s+[\d.]+%\s+pc image\+0x([0-9a-f]+) x(\d+)',l)
    if m and th is not None: th['pcs'][int(m[1],16)]+=int(m[2])
R=[x for x in reps if x['fps']>=25 and x['total']>=200][-10:]
# the renderer's own fps (the profile's shares and fps are both high by its report's time; ms a frame is right)
L=sorted(glob.glob(os.path.join(run, 'renut_*.log')))[-1]
fps=[float(m[1]) for m in re.finditer(r'\[renut\] [\d.]+ s: \d+ game frames \(([\d.]+) fps\)',open(L,encoding='utf-8',errors='replace').read())][-10:]
true_fps=st.mean(fps)
pf=sum(x['fps'] for x in R)
T={}
for x in R:
    for tn,t in x['t'].items():
        a=T.setdefault(tn,dict(ms=0.0,prio=t['prio'],core=t['core'],mask=t['mask'],pcs=collections.Counter()))
        a['ms']+=t['cpu']*10/pf; a['pcs'].update(t['pcs'])
def cores(t):
    m=t['mask']; c=[str(i) for i in range(4) if m>>i&1]
    return ('core '+c[0]) if len(c)==1 else ('cores '+'-'.join([c[0],c[-1]]) if len(c)>2 else 'cores '+','.join(c))
out=[]; W=lambda s='':out.append(s)
W('# CPU by core, thread, kind of code and function: run `%s`'%run); W()
W('The profile\'s last %d steady reports (one sample a millisecond per thread). Times are **ms of CPU in a frame** (33.3 ms is one core all the time at %.1f fps); share of a core = ms x fps / 1000.'%(len(R),true_fps)); W()
W('Kinds of code: **machine** = the game\'s own PowerPC code recompiled (`sub_...`, and the build\'s specialised copies of hot game functions, which mostly keep that name); **hand-optimised native** = the hand-written natives of `hand.txt` (counted where they are inlined into their function\'s copy) and `banjo::hand`; **native (host)** = everything else written in C++ for the Switch: renderer, runtime, audio decoding, libc, kernel calls.'); W()
order=sorted(T,key=lambda k:-T[k]['ms'])
# per core
W('## By core'); W()
byc=collections.defaultdict(float)
for tn in order: byc[cores(T[tn])]+=T[tn]['ms']
W('| Core(s) | ms a frame | Threads (ms a frame) |'); W('|---|---|---|')
for c in [c for c in sorted(byc,key=lambda c:-byc[c]) if byc[c]>=0.3]:
    ts=', '.join('%s %.1f'%(tn,T[tn]['ms']) for tn in order if cores(T[tn])==c and T[tn]['ms']>=0.3)
    W('| %s | %.1f | %s |'%(c,byc[c],ts))
W(); W('Game threads may run on any of cores 0-2 (mask 0x7): the profile does not say which core each of their samples ran on.'); W()
# per thread and kind
W('## By thread and kind of code'); W()
kinds=['machine (recompiled)','hand-optimised native','native (host)']
W('| Thread | Core(s), priority | ms a frame | '+' | '.join(kinds)+' |'); W('|---|---|---|'+'---|'*len(kinds))
tot=collections.Counter(); fun={}
for tn in order:
    t=T[tn]
    if t['ms']<0.3: continue
    s=sum(t['pcs'].values()) or 1; k=collections.Counter(); f=collections.Counter()
    for pc,c in t['pcs'].items():
        n=name(pc); k[kind(n)]+=c; f[(n,kind(n))]+=c
    fun[tn]=(t,s,f)
    for kk in kinds: tot[kk]+=t['ms']*k[kk]/s
    W('| %s | %s, %s | %.2f | '%(tn,cores(t),t['prio'],t['ms'])+' | '.join(('%.2f'%(t['ms']*k[kk]/s)) if k[kk] else '-' for kk in kinds)+' |')
W('| **All** | | **%.2f** | '%sum(T[tn]['ms'] for tn in order if T[tn]['ms']>=0.3)+' | '.join('**%.2f**'%tot[kk] for kk in kinds)+' |'); W()
W('## The functions of each thread'); W()
for tn in order:
    if tn not in fun: continue
    t,s,f=fun[tn]
    W('### %s (%.2f ms a frame, %s)'%(tn,t['ms'],cores(t))); W()
    W('| ms a frame | % of the thread | Kind | Function |'); W('|---|---|---|---|')
    shown=0
    for (n,k),c in f.most_common(12):
        W('| %.2f | %.1f | %s | `%s` |'%(t['ms']*c/s,100*c/s,k,n.replace('|','\\|'))); shown+=c
    if s>shown: W('| %.2f | %.1f | | the rest (%d functions) |'%(t['ms']*(s-shown)/s,100*(s-shown)/s,len(f)-min(12,len(f))))
    W()
open(outp,'w',encoding='utf-8',newline='\n').write('\n'.join(out)+'\n')
print('\n'.join(out[:40]))
