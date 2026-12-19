"""Short check of wiring and levels: silence, chord -18 dBFS, chord -6 dBFS. Saves nothing."""
import sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parents[1]))
import numpy as np
import record, stimulus as st
from analyze import lag_of
SR = st.SR
t = np.arange(SR) / SR
chord = sum(np.sin(2*np.pi*f*t) for f in (220, 277, 330)) * np.hanning(SR) ** .25
chord /= np.abs(chord).max()
x = np.concatenate([np.zeros(2*SR), chord*10**(-18/20), np.zeros(5*SR), chord*10**(-6/20), np.zeros(5*SR)]).astype(np.float32)
label, dev, api = record.find_devices()[0]
r = record.Recorder(dev, api, x)
r.stream.start()
t0 = time.time()
while not r.done and time.time() - t0 < 30:
    time.sleep(.1)
r.stream.close()
db = lambda v: 20*np.log10(v + 1e-9)
print(label, "done", r.done, "dropouts", r.dropouts)
lag = lag_of(r.rec[:, 1].astype(float), np.pad(x, (0, len(r.rec)-len(x)))[:len(r.rec)])
print("reference lag", lag, "samples")
for n, a, b in (("silence", .2, 1.9), ("chord -18", 2, 3.2), ("tail 18", 3.3, 7.9), ("chord -6", 8, 9.2), ("tail 6", 9.3, 13.9)):
    s = r.rec[int(a*SR):int(b*SR)]
    print(f"{n:10} pedal peak {db(np.abs(s[:,0]).max()):7.1f} rms {db(np.sqrt((s[:,0]**2).mean())):7.1f} | ref peak {db(np.abs(s[:,1]).max()):7.1f}")
