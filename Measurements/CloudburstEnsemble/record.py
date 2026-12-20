"""Messprogramm fuer das Cloudburst (Stereo, Effektwege 1 und 2 am Quad Cortex).

Start: record.bat (Doppelklick). Ablauf und Verkabelung: PLAN.md.
Spielt auf Ausgang 5/6 (Pedal links/rechts) und 7 (Referenz), nimmt 5/6/7 auf
und speichert takes/NN.wav mit drei Kanaelen: links, rechts, Referenz.
Fenster und Ablauf kommen aus ../LoreP2/record.py.
"""
import math
import os
import subprocess
import threading
import tkinter as tk
import wave
from pathlib import Path
from tkinter import messagebox, ttk

import numpy as np

import lore
import stimulus as st

rec = lore.load("record")
sd = rec.sd
FIRST, CHANNELS = 4, 3  # Kanal 5 bis 7, ab 0 gezaehlt
QC_MCP = Path(os.environ.get("QC_MCP", lore.HERE.parents[2] / "QuadAgent" / "qc-mcp"))


def find_devices():
    """Interfaces mit mindestens 7 Ein- und Ausgaengen, Quad Cortex und ASIO zuerst."""
    found = []
    for d in sd.query_devices():
        if min(d["max_input_channels"], d["max_output_channels"]) >= FIRST + CHANNELS:
            api = sd.query_hostapis(d["hostapi"])["name"]
            is_qc = any(w in d["name"].lower() for w in ("quad", "neural"))
            found.append((not is_qc, api != "ASIO", f"{d['name']}  ({api})", d["index"], api))
    return [f[2:] for f in sorted(found)]


class Recorder:
    """Spielt play (n x 3) ab und nimmt gleichzeitig drei Kanaele auf."""

    def __init__(self, device, api, play):
        if play.ndim == 1:  # App uebergibt das Referenzsignal
            play = st.channels(play)
        self.out = np.concatenate([play, np.zeros((int(rec.TAIL * st.SR), CHANNELS))]).astype(np.float32)
        self.rec = np.zeros_like(self.out)
        self.pos, self.dropouts = 0, 0
        if api == "ASIO":
            self.first, channels = 0, CHANNELS
            extra = sd.AsioSettings(channel_selectors=list(range(FIRST, FIRST + CHANNELS)))
        else:
            self.first, channels, extra = FIRST, FIRST + CHANNELS, None
        self.stream = sd.Stream(samplerate=st.SR, device=(device, device), channels=channels, dtype="float32",
                                extra_settings=extra, callback=self._callback)

    def _callback(self, indata, outdata, frames, time, status):
        outdata[:] = 0
        a, b = self.pos, min(self.pos + frames, len(self.out))
        if status and a > 0:
            self.dropouts += 1
        outdata[:b - a, self.first:self.first + CHANNELS] = self.out[a:b]
        self.rec[a:b] = indata[:b - a, self.first:self.first + CHANNELS]
        self.pos = b

    @property
    def done(self):
        return self.pos >= len(self.out)


def db(x):
    return 20 * np.log10(x + 1e-9)


def side_levels(y, start_left, start_right, seconds):
    """Pegel (dBFS) [Ton links, Ton rechts] x [Ausgang links, Ausgang rechts]."""
    def rms(start):
        a = int(start * st.SR)
        return db(np.sqrt(np.mean(np.square(y[a:a + int(seconds * st.SR), :2]), axis=0)))
    return rms(start_left), rms(start_right)


def wiring_problems(left, right):
    """Nur fuers Patchkabel: Dort muss jede Seite fuer sich bleiben."""
    if left[1] > left[0] and right[0] > right[1]:
        return ["Links und rechts sind vertauscht."]
    if left[0] - left[1] < 20 or right[1] - right[0] < 20:
        return ["Links und rechts sind nicht getrennt. Kabel und Grid prüfen."]
    return []


def check(y, x, cable=False):
    """Grobe Fehler sofort melden, solange man den Take noch wiederholen kann."""
    from analyze import lag_of, shift_to
    problems, peaks = [], np.abs(y).max(axis=0)
    aligned = None
    if peaks[2] < 1e-4:
        problems.append("Kein Signal auf Eingang 7 (Referenz). Grid einrichten.")
    else:
        lag = lag_of(y[:, 2].astype(float), x)
        aligned = np.stack([shift_to(y[:, c], lag, len(x)) for c in range(3)], axis=1)
        if np.corrcoef(aligned[:, 2], x)[0, 1] < 0.99:
            problems.append("Eingang 7 ist nicht das Testsignal. Grid einrichten.")
    for c, name in enumerate(("links (Return 1)", "rechts (Return 2)")):
        if peaks[c] < 1e-4:
            problems.append(f"Kein Signal {name}. Kabel prüfen. Ist das Pedal an?")
        elif peaks[c] > 0.99:
            problems.append(f"Aufnahme {name} übersteuert.")
        elif db(np.sqrt(np.mean(y[int(0.2 * st.SR):int(2.7 * st.SR), c] ** 2))) > -60:
            problems.append(f"Am Anfang war es {name} nicht still: alte Fahne oder starkes Rauschen.")
    if cable and aligned is not None and not problems:
        problems += wiring_problems(*side_levels(aligned, st.SECTIONS["left"][0] + 0.5,
                                                 st.SECTIONS["right"][0] + 0.5, 1.3))
    return float(db(peaks[:2].max())), problems


def save(path, y):
    path.parent.mkdir(exist_ok=True)
    i24 = np.round(np.clip(y.astype(np.float64), -1, 1) * 8388607).astype("<i4")
    tmp = path.with_suffix(".tmp")
    with wave.open(str(tmp), "wb") as w:
        w.setnchannels(CHANNELS)
        w.setsampwidth(3)
        w.setframerate(st.SR)
        w.writeframes(i24.reshape(-1).view(np.uint8).reshape(-1, 4)[:, :3].tobytes())
    tmp.replace(path)  # ein alter Take geht erst verloren, wenn der neue vollstaendig ist


def settings_text(t):
    if t["source"] == "cable":
        return "Ohne Pedal: zwei Patchkabel, Send 1 → Return 1 und Send 2 → Return 2"
    return f"ENSEMBLE {t['ensemble']}" + (f", mp Level {t['level']}" if t["level"] != "-" else "")


TEST_LEFT, TEST_RIGHT, TEST_ON = 0.5, 3.0, 1.0  # s, dazwischen klingt der Hall aus


def test_signal():
    play = np.zeros((int(5.5 * st.SR), CHANNELS))
    for c, start in ((0, TEST_LEFT), (1, TEST_RIGHT)):
        tone, a = st.sine(440.0, TEST_ON), int(start * st.SR)
        play[a:a + len(tone), c] = tone
        play[a:a + len(tone), 2] = tone
    return play


def test_report(y, cable):
    peaks = np.abs(y).max(axis=0)
    if peaks[2] < 1e-4:
        return False, "Kein Signal auf der Referenz (Kanal 7). Zuerst das Grid einrichten."
    delay = int(np.argmax(np.abs(y[:, 2]) > 0.2 * peaks[2])) / st.SR - TEST_LEFT
    left, right = side_levels(y, TEST_LEFT + delay + 0.2, TEST_RIGHT + delay + 0.2, 0.7)
    text = (f"Ton links:  Return 1 {left[0]:.0f} dB, Return 2 {left[1]:.0f} dB\n"
            f"Ton rechts: Return 1 {right[0]:.0f} dB, Return 2 {right[1]:.0f} dB")
    if peaks[:2].min() < 1e-4:
        missing = " und ".join(n for p, n in zip(peaks, ("Return 1", "Return 2")) if p < 1e-4)
        return False, f"{text}\nKein Signal an {missing}. Kabel prüfen. Ist das Pedal an?"
    problems = wiring_problems(left, right) if cable else []
    if not cable and min(max(left), max(right)) < -60:
        problems = ["Eine Seite kommt nicht an. Kabel prüfen, I/O-Schalter auf stereo."]
    return not problems, text + "\n" + (" ".join(problems) or "Verkabelung in Ordnung.")


class App(rec.App):
    def __init__(self, root):
        self.testing = False
        self.panel = None
        super().__init__(root)
        root.title("Cloudburst Ensemble Messung")
        tools = ttk.Frame(root, padding=(14, 0, 14, 14))
        tools.grid(sticky="w")
        self.setup_button = ttk.Button(tools, text="Quad Cortex einrichten", command=self.setup_qc)
        self.setup_button.grid(row=0, column=0)
        self.test_button = ttk.Button(tools, text="Verkabelung testen (6 s)", command=self.test)
        self.test_button.grid(row=0, column=1, padx=8)
        self.panel = tk.Canvas(root, width=548, height=150, highlightthickness=0, bg="#23262d")
        self.panel.grid(padx=14, pady=(0, 14))
        self.show_take()
        self.lock(False)

    def current(self):
        return self.takes[self.take.current()]

    def show_take(self):
        super().show_take()
        if self.panel:
            self.draw(self.current())

    def draw(self, t):
        c = self.panel
        c.delete("all")
        if t["source"] == "cable":
            c.create_text(274, 75, fill="#e8d9a8", font=("Segoe UI", 12), justify="center",
                          text="Send 1  ———  Return 1\n\nSend 2  ———  Return 2")
            return
        knobs = (("Decay", int(t["decay"])), ("Pre-Delay", 0), ("Mix", 100), ("Tone", 50), ("Mod", 0))
        for k, (name, value) in enumerate(knobs):
            x, y, angle = 50 + 78 * k, 62, math.radians(-150 + 3 * value)
            c.create_oval(x - 26, y - 26, x + 26, y + 26, fill="#3a3f4a", outline="#8a8f99", width=2)
            c.create_line(x, y, x + 23 * math.sin(angle), y - 23 * math.cos(angle), fill="#f0c869", width=4)
            c.create_text(x, y + 42, text=name, fill="#ffffff", font=("Segoe UI", 9))
            c.create_text(x, y + 58, text=str(value), fill="#b8bcc6", font=("Segoe UI", 9))
        for x, name, options, active in ((430, "Ensemble", ("off", "mp", "forte"), t["ensemble"]),
                                         (505, "I/O hinten", ("mono", "mono→st", "stereo"), "stereo")):
            c.create_text(x, 22, text=name, fill="#ffffff", font=("Segoe UI", 9))
            for k, option in enumerate(options):
                on = option == active
                c.create_rectangle(x - 33, 36 + 28 * k, x + 33, 60 + 28 * k, outline="#8a8f99",
                                   fill="#f0c869" if on else "#3a3f4a")
                c.create_text(x, 48 + 28 * k, text=option, fill="#23262d" if on else "#b8bcc6", font=("Segoe UI", 9))

    def scan(self, first=False):
        super().scan(first)
        if not self.devices:
            self.status["text"] = ("Kein Interface mit 7 Ein- und Ausgängen gefunden. "
                                   "Quad Cortex anschließen, dann 'Neu suchen'.")

    def lock(self, busy):
        super().lock(busy)
        if self.panel:
            self.setup_button["state"] = "disabled" if busy else "normal"
            ready = not busy and self.devices
            self.test_button["state"] = "normal" if ready else "disabled"
            if not busy and not self.devices:
                self.button["state"] = "disabled"

    def stop(self):
        self.testing = False
        super().stop()

    def test(self):
        _, device, api = self.devices[self.device.current()]
        try:
            self.recorder = Recorder(device, api, test_signal())
            self.recorder.stream.start()
        except Exception as e:  # Treiberfehler jeder Art gehoeren ins Fenster
            self.stop()
            messagebox.showerror("Interface lässt sich nicht öffnen",
                                 f"{e}\n\nLäuft noch eine DAW? Steht der Quad Cortex auf 48 kHz?")
            return
        self.testing, self.last_pos, self.stalled = True, -1, 0
        self.lock(True)
        self.poll()

    def finish(self, r):
        if not self.testing:
            # check() muss wissen, ob gerade das Patchkabel gemessen wird
            cable = self.current()["source"] == "cable"
            rec.check = lambda y, x: check(y, x, cable)
            super().finish(r)
            return
        self.stop()
        ok, text = test_report(r.rec, self.current()["source"] == "cable")
        self.status["text"] = text
        (messagebox.showinfo if ok else messagebox.showwarning)("Verkabelung", text)

    def setup_qc(self):
        python = QC_MCP / ".venv" / "Scripts" / "python.exe"
        if not python.exists():
            messagebox.showerror("qc-mcp fehlt", f"{python} gibt es nicht.\nOrdner in der Variablen QC_MCP angeben.")
            return
        if not messagebox.askokcancel("Quad Cortex einrichten",
                                      "Am Quad Cortex muss ein leeres Preset geladen und Cortex Control geschlossen "
                                      "sein.\n\nDas Programm setzt nur das Routing des Grids und speichert kein Preset."):
            return
        self.lock(True)
        self.button["state"] = "disabled"
        self.status["text"] = "Richte den Quad Cortex ein ..."
        result = []

        def work():
            try:
                p = subprocess.run([str(python), str(lore.HERE / "qc_setup.py")], capture_output=True, text=True,
                                   encoding="utf-8", errors="replace", timeout=90,
                                   creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
                result.append((p.returncode == 0, p.stdout.strip() or p.stderr.strip()[-600:]))
            except (OSError, subprocess.TimeoutExpired) as e:
                result.append((False, str(e)))

        def wait():
            if not result:
                self.root.after(100, wait)
                return
            ok, text = result[0]
            self.lock(False)
            self.status["text"] = text
            (messagebox.showinfo if ok else messagebox.showwarning)("Quad Cortex", text)

        threading.Thread(target=work, daemon=True).start()
        wait()


# Die App aus LoreP2 arbeitet mit den Stereo-Fassungen von hier.
rec.HERE, rec.TAKES = lore.HERE, lore.HERE / "takes"
rec.Recorder, rec.find_devices, rec.save, rec.settings_text = Recorder, find_devices, save, settings_text

if __name__ == "__main__":
    root = tk.Tk()
    App(root)
    root.mainloop()
