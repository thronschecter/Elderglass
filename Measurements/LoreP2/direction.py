"""Fit the reverse-delay sawtooth to the sweep; play direction of the octave. args: name=wav ..."""
import sys, numpy as np
import explore as e
SR=e.SR; a=e.st.SECTIONS["sweep"][0]
def run(n,y):
    s=y[int(a*SR):int((a+9)*SR)]; f,t,Z=e.stft(s,2048,240,16384); A=abs(Z)
    sel=np.where((t>3)&(t<7.9))[0]; T=t[sel]
    def along(lag,mul):
        u=T-lag; ff=110*mul*8**(u/8); i=ff/(f[1]); k=i.astype(int).clip(0,len(f)-2); w=i-k
        return np.log(A[k,sel]*(1-w)+A[k+1,sel]*w+1e-7).mean()
    best=[]
    for P in np.arange(.15,1.1,.002):
        for ph in np.arange(0,P,.01): best.append((along(2*((T-ph)%P),1),P,ph))
    best.sort(reverse=True); P,ph=best[0][1:]
    print(f"{n}: segment {P*1000:.0f} ms, score {best[0][0]:.2f}, best other (not multiple) {next(b[0] for b in best if abs(b[1]/P-round(b[1]/P))>.06 and abs(P/b[1]-round(P/b[1]))>.06):.2f}")
    fw=max((along(np.full_like(T,L),2),round(float(L),3)) for L in np.arange(.2,2.2,.005))
    bw=max((along(L+2*((T-q)%P),2),round(float(L),2)) for L in np.arange(-.1,1.2,.02) for q in np.arange(0,P,.015))
    print(f"   octave: forwards {fw[0]:.2f} at age {fw[1]*1000:.0f} ms ({fw[1]/P:.2f} segments) | backwards {bw[0]:.2f} -> {'FORWARDS' if fw[0]>bw[0] else 'BACKWARDS'} by {abs(fw[0]-bw[0])*8.686:.1f} dB")
for arg in sys.argv[1:]:
    n,p=arg.split("=",1); run(n,e.load(p))
