"""Testsignal fuer den Messplan (PLAN.md, Abschnitt 4).

Aufruf:  python stimulus.py
Erzeugt: stimulus.wav (48 kHz, 24 Bit, beide Kanaele gleich, fuer die DAW)
         stimulus.f32 (mono, fuer render_model)
analyze.py importiert SECTIONS und build() von hier, damit Testsignal und
Auswertung nicht auseinanderlaufen koennen.
"""
import wave
from pathlib import Path

import numpy as np

SR = 48000
CHORD = (220.0, 277.18, 329.63)
# Absichtlich krumm: gestimmte Toene liegen fast auf einem gemeinsamen Raster,
# dann laesst sich das Fenster des Reverse-Delays nicht eindeutig bestimmen.
TONES = (113.3, 151.9, 207.1, 331.7, 457.3)
TONE_ON, TONE_OFF = 4.0, 4.0
SWEEP_F0, SWEEP_F1, SWEEP_LEN = 110.0, 880.0, 8.0

# Name -> (Start, Laenge) in Sekunden, jeweils mit Ausklang.
_LENGTHS = [
    ("silence", 3.0), ("burst", 21.0),
    ("burst_low", 13.0), ("burst_high", 13.0),
    ("tones", len(TONES) * (TONE_ON + TONE_OFF)),
    ("noise", 15.0), ("sweep", 15.0),
]
SECTIONS, _t = {}, 0.0
for _name, _len in _LENGTHS:
    SECTIONS[_name] = (_t, _len)
    _t += _len
TOTAL = _t


def db(x):
    return 10.0 ** (x / 20.0)


def fade(x, ms=10.0):
    n = int(SR * ms / 1000)
    ramp = 0.5 - 0.5 * np.cos(np.pi * np.arange(n) / n)
    x[:n] *= ramp
    x[-n:] *= ramp[::-1]
    return x


def chord_burst(peak_db):
    t = np.arange(SR) / SR
    x = sum(np.sin(2 * np.pi * f * t) for f in CHORD)
    return fade(x / np.abs(x).max() * db(peak_db))


def pink(seconds, rms_db):
    n = int(SR * seconds)
    spec = np.fft.rfft(np.random.default_rng(1).standard_normal(n))
    f = np.maximum(np.fft.rfftfreq(n, 1 / SR), 1.0)
    spec /= np.sqrt(f)
    spec[f < 30] = 0
    x = np.fft.irfft(spec, n)
    return fade(x / np.sqrt(np.mean(x**2)) * db(rms_db))


def build():
    out = np.zeros(int(TOTAL * SR))

    def put(x, at):
        i = int(round(at * SR))
        out[i:i + len(x)] += x

    put(chord_burst(-18), SECTIONS["burst"][0])
    put(chord_burst(-30), SECTIONS["burst_low"][0])
    put(chord_burst(-6), SECTIONS["burst_high"][0])
    t = np.arange(int(TONE_ON * SR)) / SR
    for k, f in enumerate(TONES):
        put(fade(db(-18) * np.sin(2 * np.pi * f * t)), SECTIONS["tones"][0] + k * (TONE_ON + TONE_OFF))
    put(pink(5.0, -24), SECTIONS["noise"][0])
    t = np.arange(int(SWEEP_LEN * SR)) / SR
    k = np.log(SWEEP_F1 / SWEEP_F0) / SWEEP_LEN
    put(fade(db(-18) * np.sin(2 * np.pi * SWEEP_F0 * (np.exp(k * t) - 1) / k)), SECTIONS["sweep"][0])
    return out


if __name__ == "__main__":
    here = Path(__file__).parent
    x = build()
    assert np.abs(x).max() < 0.9
    x.astype("<f4").tofile(here / "stimulus.f32")
    i24 = np.repeat(np.round(x * 8388607).astype("<i4"), 2)
    raw = i24.view(np.uint8).reshape(-1, 4)[:, :3].tobytes()
    with wave.open(str(here / "stimulus.wav"), "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(3)
        w.setframerate(SR)
        w.writeframes(raw)
    print(f"stimulus.wav: {TOTAL:.0f} s, Spitze {20 * np.log10(np.abs(x).max()):.1f} dBFS")
