"""Wertet die Ensemble-Takes aus.

  python evaluate.py [--takes takes] [--out report]

Ergebnis: report/report.md, harmonics.png, sweep.png.
"""
import argparse
import csv
import sys
import wave
from pathlib import Path

import numpy as np

import lore
import stimulus as st

an = lore.load("analyze")  # setzt auch das Matplotlib-Backend
import matplotlib.pyplot as plt

SR, HERE = st.SR, lore.HERE
PARTIALS = range(1, 17)
FMAX = 18000.0
WIDTH = 8.0  # Hz um jeden Teilton


def partial_power(seg, f, n):
    return an.band_power(seg, n * f, WIDTH) if n * f < FMAX else np.nan


def room(y, x):
    """Frequenzgang des Halls (dB) bei einzelnen Frequenzen, aus dem Rauschen in Take 02.

    Der Hall hat schmale Loecher, ein Terzmittel laege bei einem Sinus mehrere dB
    daneben. Voraussetzung: Er aendert sich zeitlich nicht (Mod 0).
    """
    a, b = an.cut(x, "noise"), an.cut(y, "noise")
    n = 2 * len(a)
    X, Y = np.fft.rfft(a, n), np.fft.rfft(b, n)
    p = np.abs(X) ** 2
    ir = np.fft.irfft(Y * np.conj(X) / (p + 1e-4 * np.median(p)), n)[:SR]
    h, fr = np.abs(np.fft.rfft(ir, 1 << 19)), np.fft.rfftfreq(1 << 19, 1 / SR)
    return lambda f: 20 * np.log10(np.interp(f, fr, h) + 1e-9)


def harmonics(y, x, hall):
    """dB je Ton und Teilton, relativ zum Eingangston, Frequenzgang des Halls abgezogen."""
    rows = []
    for k, f in enumerate(st.TONES):
        t0 = k * st.TONE_STEP
        ref = an.dbp(an.power(an.cut(x, "tones", t0 + 0.7, 1.2)))
        seg = an.cut(y, "tones", t0 + 0.7, 1.2)
        rows.append([an.dbp(partial_power(seg, f, n)) - ref - hall(n * f) if n * f < FMAX else np.nan
                     for n in PARTIALS])
    return np.array(rows)


def level_series(y, x):
    """Summe der Teiltoene 2-16 relativ zum Eingang, je Eingangspegel."""
    out = []
    for k in range(len(st.LEVELS)):
        t0 = k * st.LEVEL_STEP
        seg = an.cut(y, "levels", t0 + 0.5, 0.9)
        p = np.nansum([partial_power(seg, st.BASE, n) for n in PARTIALS if n > 1])
        out.append(an.dbp(p) - an.dbp(an.power(an.cut(x, "levels", t0 + 0.5, 0.9))))
    return out


def envelope_times(y, length_index, partials):
    """Zeit (ms) bis 50 % und 90 % der Amplitude und Abklingen auf 10 % nach Tonende."""
    win, hop = int(0.0273 * SR), int(0.001 * SR)  # 6 Perioden von 220 Hz: Teiltoene bleiben getrennt
    s0 = int((st.SECTIONS["bursts"][0] + length_index * st.BURST_STEP) * SR)
    seg = y[s0 - win:s0 + int((st.BURST_STEP - 0.1) * SR)]
    t = (np.arange(len(seg)) - win) / SR
    w = np.hanning(win)
    env = 0.0
    for n in partials:
        c = np.convolve(seg * np.exp(-2j * np.pi * n * st.BASE * t), w / w.sum(), "same")
        env = env + np.abs(c[::hop]) ** 2
    env, t = np.sqrt(env), t[::hop] * 1000
    top = env.max()
    up = lambda q: float(t[np.argmax(env >= q * top)])
    end = st.BURSTS[length_index] * 1000
    late = np.nonzero(env >= 0.1 * top)[0][-1]
    return up(0.5), up(0.9), float(t[late] - end)


def modulation(y):
    """Staerkster Anteil (Cent) und mittlere Streuung (Cent) je Teilton im Dauerton."""
    seg = an.cut(y, "long", 1.5, 6.0)
    win = np.blackman(len(seg))
    s = np.abs(np.fft.rfft(seg * win, 1 << 20)) ** 2
    fr = np.fft.rfftfreq(1 << 20, 1 / SR)
    out = []
    for n in range(1, 9):
        m = np.abs(fr - n * st.BASE) < 30
        c, p = 1200 * np.log2(fr[m] / (n * st.BASE)), s[m]
        mean = np.sum(c * p) / p.sum()
        out.append((float(c[np.argmax(p)]), float(np.sqrt(np.sum((c - mean) ** 2 * p) / p.sum()))))
    return out


def pair_residue(y):
    """Anteil (dB) der Energie oberhalb beider Grundtoene, der kein Oberton eines der Toene ist."""
    out = []
    for k, semi in enumerate(st.PAIRS):
        seg = an.cut(y, "pairs", k * st.PAIR_STEP + 0.7, 1.2)
        s = np.abs(np.fft.rfft(seg * np.hanning(len(seg)))) ** 2
        fr = np.fft.rfftfreq(len(seg), 1 / SR)
        f2 = st.BASE * 2 ** (semi / 12)
        near = np.zeros(len(fr), bool)
        for f in (st.BASE, f2):
            near |= np.abs(fr - np.maximum(np.round(fr / f), 1) * f) < 5
        band = (fr > 1.2 * f2) & (fr < 6000)
        out.append(an.dbp(s[band & ~near].sum()) - an.dbp(s[band].sum()))
    return out


def read_take(path):
    """Drei Kanaele, 24 Bit, wie record.py sie schreibt: links, rechts, Referenz."""
    with wave.open(str(path), "rb") as w:
        if (w.getnchannels(), w.getsampwidth(), w.getframerate()) != (3, 3, SR):
            sys.exit(f"{path}: kein Take aus record.py (3 Kanäle, 24 Bit, {SR} Hz)")
        raw = np.frombuffer(w.readframes(w.getnframes()), np.uint8).reshape(-1, 3)
    b = np.zeros((len(raw), 4), np.uint8)
    b[:, 1:] = raw
    return (b.reshape(-1).view("<i4") / 2147483648.0).reshape(-1, 3)


def calibrate(d, x):
    """Verstaerkung und Laufzeit je Seite aus dem Patchkabel-Take, gegen die Referenz."""
    ref_lag = an.lag_of(d[:, 2], x)
    out = []
    for c in range(2):
        lag = an.lag_of(d[:, c], x) - ref_lag
        y = an.shift_to(d[:, c], ref_lag + lag, len(x))
        s = an.cut(x, "noise", 0, 5)
        out.append((float(np.dot(an.cut(y, "noise", 0, 5), s) / np.dot(s, s)), lag))
    return out


def load(folder, name, cal, x):
    """Take als (links, rechts), ausgerichtet und auf die Schleife korrigiert."""
    d = read_take(folder / f"{name}.wav")
    ref_lag = an.lag_of(d[:, 2], x)
    if np.corrcoef(an.shift_to(d[:, 2], ref_lag, len(x)), x)[0, 1] < 0.99:
        sys.exit(f"Take {name}: Referenzkanal passt nicht zum Testsignal")
    return [an.shift_to(d[:, c], ref_lag + lag, len(x)) / gain for c, (gain, lag) in enumerate(cal)]


def side_table(y, x):
    """Ton nur links / nur rechts: Grundton und Obertoene an beiden Ausgaengen, dB zum Eingang."""
    out = []
    for name in ("left", "right"):
        ref = an.dbp(an.power(an.cut(x, name, 0.7, 1.2)))
        for side in y:
            seg = an.cut(side, name, 0.7, 1.2)
            p = [partial_power(seg, st.BASE, n) for n in PARTIALS]
            out += [an.dbp(p[0]) - ref, an.dbp(np.nansum(p[1:])) - ref]
    return out


def plot_harmonics(path, data, takes):
    fig, ax = plt.subplots(figsize=(8, 4))
    for t, h in data.items():
        ax.plot(list(PARTIALS), np.nanmedian(h, axis=0), marker="o", ms=4, lw=1.6, label=f"{t}  {takes[t]['purpose']}")
    ax.set_xlabel("Teilton")
    ax.set_ylabel("dB zum Eingangston (Median)")
    an.style(ax)
    ax.legend(fontsize=8, frameon=False)
    fig.tight_layout()
    fig.savefig(path, dpi=130)
    plt.close(fig)


def plot_sweeps(path, ys, takes):
    fig, axs = plt.subplots(1, len(ys), figsize=(4.5 * len(ys), 4.5), squeeze=False, sharey=True)
    for ax, (t, y) in zip(axs[0], ys.items()):
        seg, size = an.cut(y, "sweep"), 4096
        fr = np.lib.stride_tricks.sliding_window_view(seg, size)[::2400] * np.hanning(size)
        z = 20 * np.log10(np.abs(np.fft.rfft(fr, axis=1)).T + 1e-6)[:1025]
        ax.imshow(z, origin="lower", aspect="auto", extent=(0, len(seg) / SR, 0, 12.0), cmap="Blues",
                  vmin=z.max() - 80, vmax=z.max())
        ax.set_title(f"{t}  {takes[t]['purpose']}", fontsize=9, loc="left")
        ax.set_xlabel("s")
    axs[0][0].set_ylabel("kHz")
    fig.tight_layout()
    fig.savefig(path, dpi=130)
    plt.close(fig)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--takes", type=Path, default=HERE / "takes")
    ap.add_argument("--out", type=Path, default=HERE / "report")
    a = ap.parse_args()
    with open(HERE / "takes.csv", newline="", encoding="utf-8") as f:
        takes = {r["take"]: r for r in csv.DictReader(f)}
    for need in ("01", "02"):
        if not (a.takes / f"{need}.wav").exists():
            sys.exit(f"Take {need} fehlt, ohne ihn ist keine Auswertung möglich.")
    x = st.build()
    cal = calibrate(read_take(a.takes / "01.wav"), x)
    stereo = {t: load(a.takes, t, cal, x) for t in takes if t != "01" and (a.takes / f"{t}.wav").exists()}
    ys = {t: y[0] for t, y in stereo.items()}
    halls = [room(y, x) for y in stereo["02"]]
    # Mittel beider Seiten, jede gegen ihren eigenen Hall: gleicht Loecher im Hall aus
    harm = {t: np.mean([harmonics(y, x, h) for y, h in zip(both, halls)], axis=0) for t, both in stereo.items()}
    num, name = an.num, lambda t: [t, takes[t]["purpose"]]

    md = ["# Auswertung Cloudburst Ensemble\n", "Schleife: " + ", ".join(
              f"{side} {20 * np.log10(abs(g)):+.2f} dB, {lag} Samples" for side, (g, lag) in zip(("links", "rechts"), cal)) + "\n",
          "Teiltonpegel sind das Mittel beider Seiten, alles Weitere stammt vom linken Ausgang.\n",
          "## Teiltöne eines Sinus\n",
          "Median über alle Töne, dB relativ zum Eingangston, Frequenzgang des Halls abgezogen. "
          "Take 02 zeigt den Messboden.\n",
          an.table(["Take", "Stellung"] + [str(n) for n in PARTIALS],
                   [name(t) + [num(v) for v in np.nanmedian(h, axis=0)] for t, h in harm.items()])]
    for t in [t for t in ("03", "05") if t in harm]:
        md += [f"### Take {t} je Ton\n",
               an.table(["Hz"] + [str(n) for n in PARTIALS],
                        [[f"{f:.0f}"] + [num(v) for v in row] for f, row in zip(st.TONES, harm[t])])]
    md += ["## Pegelabhängigkeit\n", "Teiltöne 2-16 von 220 Hz relativ zum Eingang. Gleich bleibende Werte: linear.\n",
           an.table(["Take", "Stellung"] + [f"{v} dBFS" for v in st.LEVELS],
                    [name(t) + [num(v) for v in level_series(y, x)] for t, y in ys.items()]),
           "## Einschwingen und Ausklingen (Burst 500 ms, 220 Hz)\n",
           "Zeiten in ms ab Tonbeginn, Ausklang ab Tonende bis 10 %. Grundton in Take 02 = Hall allein. "
           "Auflösung etwa 15 ms.\n",
           an.table(["Take", "Stellung", "Grundton 50 %", "90 %", "Ausklang", "Obertöne 50 %", "90 %", "Ausklang"],
                    [name(t) + [num(v, 0) for v in envelope_times(y, 2, [1])]
                     + ([num(v, 0) for v in envelope_times(y, 2, range(2, 9))] if t != "02" else ["-"] * 3)
                     for t, y in ys.items()]),
           "## Schwebung und Verstimmung (Dauerton 220 Hz)\n", "Je Teilton: stärkster Anteil / Streuung in Cent.\n",
           an.table(["Take", "Stellung"] + [str(n) for n in range(1, 9)],
                    [name(t) + [f"{c:+.1f} / {s:.1f}" for c, s in modulation(y)] for t, y in ys.items() if t != "02"]),
           "## Zweiklänge\n",
           "Energie über den Grundtönen, die zu keinem der beiden Töne gehört (dB zur Gesamtenergie dort). "
           "Hohe Werte: Beide Töne liegen im selben Band und mischen sich.\n",
           an.table(["Take", "Stellung"] + [f"{s} Halbtöne" for s in st.PAIRS],
                    [name(t) + [num(v) for v in pair_residue(y)] for t, y in ys.items() if t != "02"]),
           "## Stereo\n",
           "Ton nur auf einem Eingang, dB zum Eingangston: Grundton / Obertöne 2-16 je Ausgang. "
           "Auch der Hall verteilt den Ton auf beide Seiten (Take 02). Verteilen sich die Obertöne ähnlich "
           "wie der Grundton, arbeitet Ensemble je Seite getrennt. Sind sie links und rechts gleich laut, "
           "egal woher der Ton kommt, bildet es vorher die Mono-Summe.\n",
           an.table(["Take", "Stellung", "Ton links: Ausgang links", "Ausgang rechts", "Ton rechts: Ausgang links", "Ausgang rechts"],
                    [name(t) + [f"{num(v[i])} / {num(v[i + 1])}" for i in (0, 2, 4, 6)]
                     for t, y in stereo.items() for v in [side_table(y, x)]]),
           "![Teiltöne](harmonics.png)\n", "![Sweep](sweep.png)\n"]
    a.out.mkdir(parents=True, exist_ok=True)
    plot_harmonics(a.out / "harmonics.png", harm, takes)
    plot_sweeps(a.out / "sweep.png", {t: ys[t] for t in ("02", "03", "05") if t in ys}, takes)
    (a.out / "report.md").write_text("\n".join(md), encoding="utf-8")
    print(a.out / "report.md", f"({len(ys)} Takes)")


if __name__ == "__main__":
    main()
