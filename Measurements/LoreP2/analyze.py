"""Wertet Takes aus und stellt Pedal und Modell nebeneinander.

  python analyze.py --pedal takes --model model/plugin --out report
  python analyze.py --model model/plugin          (nur das Modell)

Ergebnis: report/report.md plus Bilder. Beide Ordner enthalten NN.wav mit
Kanal 1 = Geraet, Kanal 2 = Referenz (Testsignal).
"""
import argparse
import csv
import functools
import struct
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

import stimulus as st

SR = st.SR
HERE = Path(__file__).parent
WINDOWS = [(0, 1), (1, 2), (2, 4), (4, 8), (8, 16)]
BANDS = [250, 500, 1000, 2000, 4000]
THIRDS = [1000 * 2 ** (k / 3) for k in range(-11, 13)]
EPS = 1e-20


def read_wav(path):
    """PCM 16/24/32 und Float, auch WAVE_FORMAT_EXTENSIBLE (DAW-Exporte)."""
    data = Path(path).read_bytes()
    if data[:4] not in (b"RIFF", b"RF64") or data[8:12] != b"WAVE":
        raise ValueError("keine WAV-Datei")
    pos, fmt, body = 12, None, None
    while pos + 8 <= len(data):
        cid, size = data[pos:pos + 4], struct.unpack("<I", data[pos + 4:pos + 8])[0]
        if cid == b"fmt ":
            fmt = data[pos + 8:pos + 8 + size]
        elif cid == b"data":
            body = data[pos + 8:pos + 8 + size]  # zu grosse Angaben kuerzt Python selbst
        pos += 8 + size + (size & 1)
    if fmt is None or body is None:
        raise ValueError("WAV ohne fmt- oder data-Teil")
    tag, ch, rate, _, _, bits = struct.unpack("<HHIIHH", fmt[:16])
    if tag == 0xFFFE:
        tag = struct.unpack("<H", fmt[24:26])[0]
    if rate != SR:
        raise ValueError(f"{rate} Hz statt {SR} Hz")
    if ch != 2:
        raise ValueError(f"{ch} Kanaele statt 2 (Pedal, Referenz)")
    body = body[:len(body) // (ch * bits // 8) * (ch * bits // 8)]
    if tag == 3 and bits == 32:
        x = np.frombuffer(body, "<f4").astype(np.float64)
    elif tag == 1 and bits == 16:
        x = np.frombuffer(body, "<i2") / 32768.0
    elif tag == 1 and bits == 32:
        x = np.frombuffer(body, "<i4") / 2147483648.0
    elif tag == 1 and bits == 24:
        b = np.frombuffer(body, np.uint8).reshape(-1, 3)
        x = np.zeros((len(b), 4), np.uint8)
        x[:, 1:] = b
        x = x.reshape(-1).view("<i4") / 2147483648.0
    else:
        raise ValueError(f"Format {tag}/{bits} Bit nicht unterstuetzt")
    return x.reshape(-1, 2)


@functools.lru_cache(maxsize=1)
def reference():
    return st.build()


def lag_of(y, x):
    """Versatz von y gegen x in Samples (Kreuzkorrelation der ersten 50 s)."""
    y, x = y[:50 * SR], x[:40 * SR]
    n = 1 << int(np.ceil(np.log2(len(x) + len(y))))
    c = np.fft.irfft(np.fft.rfft(y, n) * np.conj(np.fft.rfft(x, n)), n)
    i = int(np.argmax(np.abs(c)))
    return i if i < n // 2 else i - n


def shift_to(y, lag, n):
    out = np.zeros(n)
    a, b = max(0, lag), min(len(y), lag + n)
    if b > a:
        out[a - lag:b - lag] = y[a:b]
    return out


def cut(y, name, start=0.0, length=None):
    s, l = st.SECTIONS[name]
    a = int((s + start) * SR)
    return y[a:a + int((l - start if length is None else length) * SR)]


def power(x):
    return float(np.mean(np.square(x))) if len(x) else 0.0


def dbp(p):
    return 10 * np.log10(p + EPS)


def burst_levels(y, x, name):
    """Pegel je Zeitfenster relativ zum Pegel des 1 s langen Akkords."""
    ref = dbp(power(cut(x, name, 0, 1)))
    end = st.SECTIONS[name][1]
    return [dbp(power(cut(y, name, a, b - a))) - ref if b <= end else np.nan for a, b in WINDOWS]


def envelope(y, name, seconds, hop=0.05):
    seg = cut(y, name, 0, seconds)
    n = int(hop * SR)
    seg = seg[:len(seg) // n * n].reshape(-1, n)
    return np.arange(len(seg)) * hop + hop / 2, dbp(np.mean(seg**2, axis=1))


def band_power(x, f, width):
    """Leistung von x in f +- width Hz."""
    w = np.hanning(len(x))
    s = np.abs(np.fft.rfft(x * w)) ** 2
    fr = np.fft.rfftfreq(len(x), 1 / SR)
    m = np.abs(fr - f) <= width
    return 2 * s[m].sum() / (len(x) * np.sum(w**2))


def partials(x, f):
    """Verstimmung um f: (staerkster Anteil in Cent, mittlere Abweichung in Cent,
    Anteile als Liste von (Hz, dB relativ zum staerksten))."""
    n = 1 << 18
    s = np.abs(np.fft.rfft(x * np.blackman(len(x)), n))
    fr = np.fft.rfftfreq(n, 1 / SR)
    m = np.abs(fr - f) <= min(60.0, 0.18 * f)
    s, fr = s[m], fr[m]
    cents = 1200 * np.log2(fr / f)
    pk = [i for i in range(1, len(s) - 1) if s[i] >= s[i - 1] and s[i] > s[i + 1] and s[i] > 0.1 * s.max()]
    mean = float(np.sum(np.abs(cents) * s**2) / np.sum(s**2))
    return float(cents[int(np.argmax(s))]), mean, [(float(fr[i]), float(20 * np.log10(s[i] / s.max()))) for i in pk]


def tone_metrics(y, x):
    rows = []
    for k, f in enumerate(st.TONES):
        t0 = k * (st.TONE_ON + st.TONE_OFF)
        steady, ref = cut(y, "tones", t0 + 1, 3), power(cut(x, "tones", t0 + 1, 3))
        row = {"f": f, "lev": [dbp(band_power(steady, f * m, min(60.0, 0.18 * f * m))) - dbp(ref) for m in (1, 2, 4)]}
        row["p1"], row["p2"] = partials(steady, f), partials(steady, 2 * f)
        rows.append(row)
    return rows


def bandpass(x, lo, hi):
    n = 1 << int(np.ceil(np.log2(len(x) + SR // 4)))
    f = np.fft.rfftfreq(n, 1 / SR)
    g = 1 / np.sqrt((1 + (lo / np.maximum(f, 1e-3)) ** 8) * (1 + (f / hi) ** 8))
    return np.fft.irfft(np.fft.rfft(x, n) * g, n)[:len(x)]


def reverb_times(y):
    """RT60 je Oktave aus dem Ausklang des Rauschens (T20 aus -5..-25 dB)."""
    out = []
    for fc in BANDS:
        e = bandpass(cut(y, "noise"), fc / np.sqrt(2), fc * np.sqrt(2)) ** 2
        noise = np.mean(e[-SR:])
        e = e[int(5.0 * SR):]
        n = int(0.02 * SR)
        p = e[:len(e) // n * n].reshape(-1, n).mean(axis=1)
        # nur bis 10 dB ueber dem Pegel der letzten Sekunde
        above = np.nonzero(p < 10 * noise)[0]
        end = above[0] if len(above) else len(p)
        sch = np.cumsum(p[:end][::-1])[::-1]
        d = 10 * np.log10(sch / sch[0] + EPS) if len(sch) else np.array([])
        sel = np.nonzero((d <= -5) & (d >= -25))[0]
        if len(sel) < 5 or d[sel[-1]] > -20 or dbp(p[0]) - dbp(noise) < 35:
            out.append(np.nan)  # Ausklang laenger als die Aufnahmepause
        else:
            out.append(-60 / np.polyfit(sel * 0.02, d[sel], 1)[0])
    return out


def transfer(y, x):
    """Terzpegel des Rauschens relativ zum Testsignal, in dB."""
    a, b = cut(y, "noise", 1, 4), cut(x, "noise", 1, 4)
    sa, sb = np.abs(np.fft.rfft(a)) ** 2, np.abs(np.fft.rfft(b)) ** 2
    f = np.fft.rfftfreq(len(a), 1 / SR)
    r = []
    for fc in THIRDS:
        m = (f >= fc * 2 ** (-1 / 6)) & (f < fc * 2 ** (1 / 6))
        r.append(dbp(sa[m].sum()) - dbp(sb[m].sum()))
    return r


def reverse_grid(y):
    """Abstand, in dem das Reverse-Delay neue Lesekoepfe startet (ms), und wie
    gut er passt (0..1).

    Ein Kopf, der alle P Sekunden startet und rueckwaerts liest, macht aus einem
    Dauerton f Anteile, fuer die f + f_aus ein Vielfaches von 1/P ist. P ist die
    Zeit, bei der das fuer alle fuenf Toene zugleich gilt.
    """
    p = np.arange(0.015, 1.1, 0.00005)
    total = np.zeros(len(p))
    n = 1 << 18
    for k, f in enumerate(st.TONES):
        x = cut(y, "tones", k * (st.TONE_ON + st.TONE_OFF) + 1, 3)
        w = np.hanning(len(x))
        s = np.abs(np.fft.rfft(x * w, n)) ** 2
        fr = np.fft.rfftfreq(n, 1 / SR)
        m = np.abs(fr - f) <= 0.35 * f
        s, g = s[m] / (s[m].sum() + EPS), fr[m] + f
        keep = s > 1e-5
        c = np.array([np.sum(s[keep] * np.cos(2 * np.pi * g[keep] * q)) for q in p])
        # Das endliche Fenster daempft grosse P, das wird hier ausgeglichen.
        d = (p * SR).astype(int)
        acf = np.fft.irfft(np.abs(np.fft.rfft(w, 2 * len(w))) ** 2)[:len(w)]
        total += c / (acf[d] / acf[0]) / len(st.TONES)
    # Wo schon die unveraenderten Testtoene aufs Raster passen, sagt P nichts aus.
    plain = np.mean([np.cos(4 * np.pi * f * p) for f in st.TONES], axis=0)
    total[plain > 0.5] = 0
    best = int(np.nonzero(total >= 0.9 * total.max())[0][0])  # P statt Vielfachem
    while best + 1 < len(total) and total[best + 1] > total[best]:
        best += 1
    return 1000 * p[best], float(total[best])


def octave_centroids(y):
    """Zeitlicher Schwerpunkt (s) von Grundton und 1. Oktave nach dem Akkord,
    samt Pegelabstand der Oktave in dB. Laeuft Regen durch das Delay, kommt
    die Oktave im Mittel um eine Delayzeit spaeter."""
    seg = cut(y, "burst", 0, 20)
    n, hop = int(0.2 * SR), int(0.1 * SR)
    fr = np.lib.stride_tricks.sliding_window_view(seg, n)[::hop] * np.hanning(n)
    s = np.abs(np.fft.rfft(fr, axis=1)) ** 2
    f = np.fft.rfftfreq(n, 1 / SR)
    t = np.arange(len(s)) * 0.1 + 0.1
    out = []
    for group in ((220.0, 277.18), (440.0, 554.36)):
        e = sum(s[:, np.abs(f - g) <= 20].sum(axis=1) for g in group)
        out.append((float(np.sum(t * e) / (np.sum(e) + EPS)), dbp(e.sum())))
    return out[0][0], out[1][0], out[1][1] - out[0][1]


def analyze_take(args):
    path, gain, loop_lag, want_spec = args
    d = read_wav(path)
    x = reference()
    lag = lag_of(d[:, 1], x)
    n = len(x)
    clip = float(np.abs(d[:, 0]).max())
    ref = shift_to(d[:, 1], lag, n)
    r = {"clip": clip, "short": len(d) - lag < n - SR // 10,
         "ref_ok": float(np.corrcoef(ref, x)[0, 1]) > 0.99}
    y = shift_to(d[:, 0], lag + loop_lag, n) / gain
    r["noise"] = dbp(power(cut(y, "silence", 0.2, 2.5)))
    r["burst"] = burst_levels(y, x, "burst")
    r["burst_low"] = burst_levels(y, x, "burst_low")
    r["burst_high"] = burst_levels(y, x, "burst_high")
    r["env"] = envelope(y, "burst", 16.0)
    r["tones"] = tone_metrics(y, x)
    r["rt"] = reverb_times(y)
    r["transfer"] = transfer(y, x)
    r["grid"] = reverse_grid(y)
    r["oct"] = octave_centroids(y)
    if want_spec:
        seg = cut(y, "sweep", 0, 13)
        size, hop = 8192, 2048
        fr = np.lib.stride_tricks.sliding_window_view(seg, size)[::hop] * np.hanning(size)
        s = np.abs(np.fft.rfft(fr, axis=1))[:, :int(4000 * size / SR)]
        r["spec"] = 20 * np.log10(s.T + 1e-9)
    return r


def cable_calibration(folder):
    """Verstaerkung und Laufzeit der Schleife aus Take 01."""
    d = read_wav(folder / "01.wav")
    lag = lag_of(d[:, 0], d[:, 1])
    n = len(d) - abs(lag)
    a, b = shift_to(d[:, 0], lag, n), d[:n, 1]
    return float(np.dot(a, b) / np.dot(b, b)), lag


def load_set(folder, takes, pool):
    if not folder:
        return {}
    gain, lag = 1.0, 0
    if (folder / "01.wav").exists():
        gain, lag = cable_calibration(folder)
        print(f"{folder}: Schleife {20 * np.log10(abs(gain)):+.2f} dB, {lag} Samples")
    else:
        print(f"WARNUNG: {folder}/01.wav fehlt, Pegel nicht kalibriert", file=sys.stderr)
    jobs = {t: pool.submit(analyze_take, (folder / f"{t}.wav", gain, lag, t in SPEC_TAKES))
            for t in takes if t != "01" and (folder / f"{t}.wav").exists()}
    out = {}
    for t, j in jobs.items():
        try:
            out[t] = j.result()
        except ValueError as e:
            sys.exit(f"{folder}/{t}.wav: {e}")
    return out


SPEC_TAKES = {"03", "07", "11", "17", "26", "29"}
COLORS = {"pedal": "#257de0", "model": "#f47230"}
NAMES = {"pedal": "Pedal", "model": "Modell"}


def style(ax):
    ax.grid(True, color="#e6e6e6", lw=0.6)
    ax.set_axisbelow(True)
    for s in ("top", "right"):
        ax.spines[s].set_visible(False)
    for s in ("left", "bottom"):
        ax.spines[s].set_color("#bbbbbb")
    ax.tick_params(colors="#666666", labelsize=8)


def panel_plot(path, title, ids, sets, takes, curve, xlabel, ylabel, ylim, logx=False):
    """Ein Feld pro Take, darin Pedal gegen Modell."""
    ids = [t for t in ids if any(t in s for s in sets.values())]
    if not ids:
        return False
    fig, axs = plt.subplots(1, len(ids), figsize=(3.1 * len(ids), 3.3), sharey=True, squeeze=False)
    for ax, t in zip(axs[0], ids):
        for name, s in sets.items():
            if t in s:
                ax.plot(*curve(s[t]), color=COLORS[name], lw=2, label=NAMES[name])
        ax.set_title(f"{t}  {takes[t]['purpose']}", fontsize=9, color="#191919", loc="left")
        ax.set_xlabel(xlabel, fontsize=8, color="#666666")
        ax.set_ylim(*ylim)
        if logx:
            ax.set_xscale("log")
            ax.set_xticks([100, 1000, 10000], ["100", "1k", "10k"])
        style(ax)
    axs[0][0].set_ylabel(ylabel, fontsize=8, color="#666666")
    fig.suptitle(title, fontsize=11, color="#191919", x=0.01, ha="left")
    if len(sets) > 1:
        fig.legend([plt.Line2D([], [], color=COLORS[n], lw=2) for n in sets], [NAMES[n] for n in sets], loc="upper right", ncols=2, frameon=False, fontsize=9)
    fig.tight_layout()
    fig.savefig(path, dpi=130)
    plt.close(fig)
    return True


def spectrograms(path, sets, takes):
    ids = [t for t in sorted(SPEC_TAKES) if any(t in s for s in sets.values())]
    if not ids:
        return False
    fig, axs = plt.subplots(len(sets), len(ids), figsize=(3.1 * len(ids), 3.0 * len(sets)), squeeze=False,
                            sharex=True, sharey=True)
    cmap = matplotlib.colors.LinearSegmentedColormap.from_list("b", ["#ffffff", "#cce3fd", "#84b9f3", "#257de0", "#0e3d7e"])
    for row, (name, s) in zip(axs, sets.items()):
        for ax, t in zip(row, ids):
            if t in s:
                z = s[t]["spec"]
                ax.imshow(z, origin="lower", aspect="auto", extent=(0, 13, 0, 4000), cmap=cmap,
                          vmin=z.max() - 55, vmax=z.max())
            ax.set_yscale("symlog", linthresh=100)
            ax.set_ylim(90, 4000)
            ax.set_yticks([110, 220, 440, 880, 1760, 3520], ["110", "220", "440", "880", "1760", "3520"])
            ax.minorticks_off()
            ax.set_title(f"{NAMES[name]} {t}  {takes[t]['purpose']}", fontsize=9, loc="left", color="#191919")
            style(ax)
        row[0].set_ylabel("Hz", fontsize=8, color="#666666")
    for ax in axs[-1]:
        ax.set_xlabel("s", fontsize=8, color="#666666")
    fig.suptitle("Sweep 110-880 Hz (je Bild auf das eigene Maximum bezogen, 55 dB Umfang)", fontsize=11, x=0.01, ha="left")
    fig.tight_layout()
    fig.savefig(path, dpi=130)
    plt.close(fig)
    return True


def num(v, digits=1):
    return "-" if v is None or not np.isfinite(v) else f"{v:.{digits}f}"


def table(head, rows):
    return "\n".join(["| " + " | ".join(head) + " |", "|" + "---|" * len(head)]
                     + ["| " + " | ".join(r) + " |" for r in rows]) + "\n"


def report(out, sets, takes):
    out.mkdir(parents=True, exist_ok=True)
    both = [(t, n, sets[n][t]) for t in takes for n in sets if t in sets[n]]
    md = ["# Auswertung Lore Programm 2\n"]
    warn = []
    for t, n, r in both:
        tag = f"{NAMES[n]} {t}"
        if n == "pedal" and r["clip"] > 0.98:
            warn.append(f"{tag}: Aufnahme uebersteuert")
        if r["short"]:
            warn.append(f"{tag}: Aufnahme zu kurz, spaete Werte unbrauchbar")
        if not r["ref_ok"]:
            warn.append(f"{tag}: Referenzkanal passt nicht zum Testsignal (Kanal vertauscht? altes stimulus.wav?)")
        if r["noise"] > -60:
            warn.append(f"{tag}: {r['noise']:.0f} dBFS in der Stille am Anfang, alte Fahne?")
    if warn:
        md += ["## Warnungen\n"] + [f"- {w}" for w in warn] + [""]
    if len(sets) == 2 and all("03" in s and "27" in s for s in sets.values()):
        d = [abs(a - b) for a, b in zip(sets["pedal"]["03"]["burst"], sets["pedal"]["27"]["burst"])]
        md.append(f"Messstreuung Pedal (Take 27 gegen 03): bis {max(d[:4]):.1f} dB in den Fenstern bis 8 s.\n")

    def label(t, n):
        return [t, NAMES[n], takes[t]["purpose"]]

    win = [f"{a}-{b} s" for a, b in WINDOWS]
    md += ["## Akkord-Burst: Pegel in dB relativ zum Eingang (F1, F2, F3)\n",
           table(["Take", "", "Stellung"] + win, [label(t, n) + [num(v) for v in r["burst"]] for t, n, r in both])]
    def tone_cells(r):
        q = r["tones"]
        lev = [np.mean([v["lev"][i] for v in q]) for i in range(3)]
        has = lev[1] - lev[0] > -40  # sonst ist die "Oktave" nur Rauschen
        return ([num(v) for v in lev] + [num(np.mean([abs(v["p1"][0]) for v in q]))]
                + [num(np.mean([abs(v["p2"][0]) for v in q]) if has else np.nan),
                   num(np.mean([v["p2"][1] for v in q]) if has else np.nan)])

    md += ["## Einzeltoene: Oktaven und Verstimmung (F3, F4)\n",
           "Mittel ueber die fuenf Toene. Pegel in dB relativ zum Eingang. Verstimmung in Cent: "
           "staerkster Anteil, bei der Oktave auch das leistungsgewichtete Mittel aller Anteile.\n",
           table(["Take", "", "Stellung", "Grundton", "+1 Okt.", "+2 Okt.", "Verst. Grundton", "Verst. Oktave",
                  "Verst. Oktave Mittel"],
                 [label(t, n) + tone_cells(r) for t, n, r in both])]
    md += ["## Weg von Regen (F5)\n",
           "Zeitlicher Schwerpunkt nach dem Akkord. Am deutlichsten ist Take 29 (Time Maximum, X 0): "
           "Kommt die Oktave rund eine Delayzeit nach dem Grundton, laeuft Regen durch das Delay. "
           "Kommt sie fast gleichzeitig, laeuft Regen nur um den Hall.\n",
           table(["Take", "", "Stellung", "Grundton s", "Oktave s", "Abstand s", "Oktave dB zum Grundton"],
                 [label(t, n) + [num(r["oct"][0], 2), num(r["oct"][1], 2), num(r["oct"][1] - r["oct"][0], 2), num(r["oct"][2])]
                  for t, n, r in both if r["oct"][2] > -40])]
    key = [(t, n, r) for t, n, r in both if t in ("03", "09", "11")]
    md += ["### Anteile um die Oktave, je Ton\n",
           table(["Take", "", "Eingang Hz", "Soll Hz", "Anteile Hz (dB)"],
                 [[t, NAMES[n], f"{q['f']:.1f}", f"{2 * q['f']:.1f}",
                   ", ".join(f"{f:.1f} ({d:.0f})" for f, d in sorted(q["p2"][2], key=lambda p: -p[1])[:5])]
                  for t, n, r in key for q in r["tones"]])]
    md += ["## Saettigung (F6)\n",
           "Aenderung der relativen Pegel gegen den -18-dB-Burst. Saettigung heisst: bei -30 dB positiv, bei -6 dB negativ. "
           "Einzelwerte bis etwa 4 dB entstehen auch ohne Saettigung, weil jeder Burst das Reverse-Fenster anders trifft.\n",
           table(["Take", "", "Stellung"] + [f"-30 dB: {w}" for w in win[:4]] + [f"-6 dB: {w}" for w in win[:4]],
                 [label(t, n) + [num(a - b) for k in ("burst_low", "burst_high")
                                 for a, b in zip(r[k][:4], r["burst"][:4])] for t, n, r in both])]
    md += ["## Hallzeit RT60 in s (F7)\n", "'-' = Ausklang laenger als die Messpause oder zu leise.\n",
           table(["Take", "", "Stellung"] + [f"{b} Hz" for b in BANDS],
                 [label(t, n) + [num(v) for v in r["rt"]] for t, n, r in both])]
    md += ["## Reverse-Fenster (F7)\n",
           "Abstand der Lesekoepfe. Bei unserem Modell die Delayzeit. '-' = nicht bestimmbar (Guete unter 0,7), am besten klappt es bei X 0.\n",
           table(["Take", "", "Stellung", "Abstand ms", "Guete"],
                 [label(t, n) + [num(r["grid"][0] if r["grid"][1] >= 0.7 else np.nan), num(r["grid"][1], 2)] for t, n, r in both])]
    env = lambda r: r["env"]
    md.append("## Bilder\n")
    for file, title, ids in (("feedback.png", "Feedback: Pegelverlauf nach dem Akkord", ["03", "04", "05", "06", "07"]),
                             ("regen.png", "Regen: Pegelverlauf nach dem Akkord", ["03", "08", "09", "10", "11"])):
        if panel_plot(out / file, title, ids, sets, takes, env, "s", "dBFS", (-100, -10)):
            md.append(f"![{title}]({file})\n")
    if panel_plot(out / "tone.png", "Tone: Terzpegel des Rauschens", ["20", "21", "03", "22", "23"], sets, takes,
                  lambda r: (THIRDS, r["transfer"]), "Hz", "dB", (-60, 15), logx=True):
        md.append("![Tone](tone.png)\n")
    if spectrograms(out / "sweep.png", sets, takes):
        md.append("![Sweep](sweep.png)\n")
        md.append("Lesehilfe: Rueckwaerts gespielte Stuecke fallen, statt zu steigen. Die Oktave "
                  "laeuft eine Oktave hoeher parallel mit.\n")
    (out / "report.md").write_text("\n".join(md), encoding="utf-8")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--pedal", type=Path)
    ap.add_argument("--model", type=Path)
    ap.add_argument("--out", type=Path, default=HERE / "report")
    a = ap.parse_args()
    if not a.pedal and not a.model:
        ap.error("--pedal oder --model angeben")
    for p in (a.pedal, a.model):
        if p and not p.is_dir():
            ap.error(f"{p} gibt es nicht")
    with open(HERE / "takes.csv", newline="", encoding="utf-8") as f:
        takes = {r["take"]: r for r in csv.DictReader(f)}
    with ProcessPoolExecutor(max_workers=6) as pool:
        sets = {n: s for n, p in (("pedal", a.pedal), ("model", a.model)) if (s := load_set(p, takes, pool))}
    if not sets:
        sys.exit("keine Takes gefunden")
    report(a.out, sets, takes)
    print(f"{a.out / 'report.md'}: " + ", ".join(f"{NAMES[n]} {len(s)} Takes" for n, s in sets.items()))


if __name__ == "__main__":
    main()
