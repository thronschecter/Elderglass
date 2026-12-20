"""Testsignal fuer die Ensemble-Messung (PLAN.md, Abschnitt 4).

record.py spielt build() ab, evaluate.py schneidet die Takes nach SECTIONS.
"""
import numpy as np

SR = 48000
REF_DB = -18.0  # Spitze der Sinustoene, wie beim Lore-Messplatz
TONES = (82.41, 110.0, 146.83, 196.0, 246.94, 329.63, 440.0, 659.26, 987.77, 1318.51)
TONE_ON, TONE_STEP = 2.0, 3.5
LEVELS = (-48, -42, -36, -30, -24, -18, -12, -6)
LEVEL_ON, LEVEL_STEP = 1.5, 2.5
BASE = 220.0  # Ton fuer Pegelreihe, Dauerton, Paare und Bursts
PAIRS = (1, 2, 3, 7, 12)  # Halbtoene ueber BASE
PAIR_ON, PAIR_STEP = 2.0, 3.0
BURSTS = (0.02, 0.1, 0.5)
BURST_STEP = 2.0
SWEEP_F0, SWEEP_F1, SWEEP_LEN = 60.0, 2000.0, 30.0
PLUCKS = ((82.41,), (220.0,), (329.63,), (110.0, 164.81, 220.0, 277.18, 329.63))
PLUCK_STEP = 4.0

# Name -> (Start, Laenge) in Sekunden, jeweils mit Ausklang.
_LENGTHS = [
    ("silence", 3.0),
    ("tones", len(TONES) * TONE_STEP),
    ("levels", len(LEVELS) * LEVEL_STEP),
    ("long", 10.0),
    ("pairs", len(PAIRS) * PAIR_STEP),
    ("bursts", len(BURSTS) * BURST_STEP),
    ("sweep", SWEEP_LEN + 2.0),
    ("plucks", len(PLUCKS) * PLUCK_STEP),
    ("noise", 8.0),
    ("left", 3.5),   # nur auf dem linken Eingang
    ("right", 3.5),  # nur auf dem rechten Eingang
]
SECTIONS, _t = {}, 0.0
for _name, _len in _LENGTHS:
    SECTIONS[_name] = (_t, _len)
    _t += _len
TOTAL = _t


def db(x):
    return 10.0 ** (x / 20.0)


def fade(x, ms=5.0):
    n = int(SR * ms / 1000)
    ramp = 0.5 - 0.5 * np.cos(np.pi * np.arange(n) / n)
    x[:n] *= ramp
    x[-n:] *= ramp[::-1]
    return x


def sine(f, seconds, level_db=REF_DB):
    t = np.arange(int(seconds * SR)) / SR
    return fade(db(level_db) * np.sin(2 * np.pi * f * t))


def pluck(f, seconds=3.0):
    """Gezupfte Saite: Obertoene 1/n, hohe klingen schneller aus."""
    t = np.arange(int(seconds * SR)) / SR
    x = sum(np.sin(0.2 * np.pi * n) / n * np.exp(-t * (1.0 + 0.25 * n)) * np.sin(2 * np.pi * n * f * t)
            for n in range(1, int(min(30, 8000 / f)) + 1))
    return fade(x, 2.0)


def pink(seconds, rms_db):
    n = int(SR * seconds)
    spec = np.fft.rfft(np.random.default_rng(1).standard_normal(n))
    f = np.maximum(np.fft.rfftfreq(n, 1 / SR), 1.0)
    spec /= np.sqrt(f)
    spec[f < 30] = 0
    x = np.fft.irfft(spec, n)
    return fade(x / np.sqrt(np.mean(x**2)) * db(rms_db))


def build():
    """Referenzsignal, mono. Was das Pedal bekommt, steht in channels()."""
    out = np.zeros(int(round(TOTAL * SR)))

    def put(x, section, offset=0.0):
        i = int(round((SECTIONS[section][0] + offset) * SR))
        out[i:i + len(x)] += x

    for k, f in enumerate(TONES):
        put(sine(f, TONE_ON), "tones", k * TONE_STEP)
    for k, level in enumerate(LEVELS):
        put(sine(BASE, LEVEL_ON, level), "levels", k * LEVEL_STEP)
    put(sine(BASE, 8.0), "long")
    for k, semi in enumerate(PAIRS):
        for f in (BASE, BASE * 2 ** (semi / 12)):
            put(sine(f, PAIR_ON, REF_DB - 6), "pairs", k * PAIR_STEP)
    for k, length in enumerate(BURSTS):
        put(sine(BASE, length), "bursts", k * BURST_STEP)
    t = np.arange(int(SWEEP_LEN * SR)) / SR
    k = np.log(SWEEP_F1 / SWEEP_F0) / SWEEP_LEN
    put(fade(db(REF_DB) * np.sin(2 * np.pi * SWEEP_F0 * (np.exp(k * t) - 1) / k)), "sweep")
    for k, notes in enumerate(PLUCKS):
        x = sum(pluck(f) for f in notes)
        put(x / np.abs(x).max() * db(-12), "plucks", k * PLUCK_STEP)
    put(pink(5.0, -24), "noise")
    put(sine(BASE, TONE_ON), "left")
    put(sine(BASE, TONE_ON), "right")
    return out


def channels(x):
    """Aus dem Referenzsignal: (links, rechts, Referenz). Beide Seiten sind
    gleich, nur in "left" und "right" schweigt die jeweils andere."""
    out = np.repeat(np.asarray(x)[:, None], 3, axis=1)
    for name, silent in (("left", 1), ("right", 0)):
        a = int(round(SECTIONS[name][0] * SR))
        out[a:a + int(SECTIONS[name][1] * SR), silent] = 0
    return out
