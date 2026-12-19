"""Look directly at the raw behaviour: envelopes after the chord and playback position in the sweep."""
import sys
import numpy as np, matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

def bandpass(y,lo,hi):
    n=1<<int(np.ceil(np.log2(len(y)+SR))); f=np.fft.rfftfreq(n,1/SR)
    return np.fft.irfft(np.fft.rfft(y,n)/np.sqrt(1+(lo/np.maximum(f,1e-3))**12)/np.sqrt(1+(f/hi)**12),n)[:len(y)]
def stft(s,nper=4096,hop=480,nfft=16384):
    s=np.pad(s,nper//2); i=np.arange(0,len(s)-nper+1,hop)
    Z=np.fft.rfft(np.stack([s[k:k+nper] for k in i])*np.hanning(nper),nfft,axis=1).T/nper
    return np.fft.rfftfreq(nfft,1/SR),i/SR,Z
import stimulus as st
from analyze import read_wav, lag_of, shift_to
SR=st.SR; x=st.build()
def load(p):
    r=read_wav(p); r=r[0] if isinstance(r,tuple) else r
    r=np.asarray(r); r=r if r.shape[0]>r.shape[1] else r.T
    return shift_to(r[:,0],lag_of(r[:,1],x),len(x))
P={t:load(f"takes/{t}.wav") for t in ("01","03","29")}
M={t:load(f"model/plugin/{t}.wav") for t in ("03","29")}
S=[("Pedal 03 (Time 50, X 50)",P["03"]),("Pedal 29 (Time 100, X 0, Regen 100)",P["29"]),("Modell 03",M["03"]),("Modell 29",M["29"])]
t0=st.SECTIONS["burst"][0]
fig,ax=plt.subplots(4,2,figsize=(16,16))
for k,(n,y) in enumerate(S):
    for lab,lo,hi in (("Grund",190,360),("Okt",400,700),("2Okt",800,1400)):
        b=bandpass(y[int((t0-1)*SR):int((t0+12)*SR)],lo,hi)[SR:11*SR]
        e=10*np.log10(np.mean(b[:len(b)//2400*2400].reshape(-1,2400)**2,1)+1e-14)
        ax[k,0].plot(np.arange(len(e))*.05,e,label=lab)
    ax[k,0].set_title(n);ax[k,0].set_ylim(-100,-15);ax[k,0].grid();ax[k,0].legend();ax[k,0].set_xticks(range(11))
    a=st.SECTIONS["sweep"][0]; s=y[int(a*SR):int((a+14)*SR)]
    f,t,Z=stft(s)
    m=(f>90)&(f<2000); D=20*np.log10(abs(Z[m])+1e-9)
    g=np.geomspace(100,1900,500); D=np.array([np.interp(g,f[m],D[:,i]) for i in range(D.shape[1])]).T
    ax[k,1].pcolormesh(t,g,D,vmin=D.max()-45,vmax=D.max(),cmap="magma",shading="auto")
    ax[k,1].plot(np.linspace(0,8,50),110*8**(np.linspace(0,8,50)/8),"c--",lw=.8); ax[k,1].set_yscale("log"); ax[k,1].set_title("Sweep "+n); ax[k,1].set_xticks(range(15))
plt.tight_layout();plt.savefig("report_first/explore.png",dpi=75)
