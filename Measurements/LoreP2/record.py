"""Spielt das Testsignal ueber den Quad Cortex ab und nimmt die Takes auf.

Start: record.bat (Doppelklick) oder  python record.py
Braucht: pip install numpy matplotlib sounddevice

Ausgang 5 -> Pedal, Ausgang 6 -> Referenz; Eingang 5 <- Pedal, Eingang 6 <- Referenz
(Grid-Belegung: PLAN.md, Abschnitt 3). Ergebnis: takes/NN.wav fuer analyze.py.
"""
import csv
import os
import tkinter as tk
import wave
from pathlib import Path
from tkinter import messagebox, ttk

os.environ["SD_ENABLE_ASIO"] = "1"  # muss vor dem Import stehen
import numpy as np
import sounddevice as sd

import stimulus as st

HERE = Path(__file__).parent
TAKES = HERE / "takes"
FIRST = 4           # Kanal 5 (ab 0 gezaehlt): Pedal, der naechste: Referenz
TAIL = 1.0          # Nachlauf in s, faengt die Laufzeit des Interfaces auf


def find_devices():
    """Alle Interfaces mit mindestens 6 Ein- und Ausgängen, ASIO zuerst."""
    found = []
    for d in sd.query_devices():
        if min(d["max_input_channels"], d["max_output_channels"]) >= FIRST + 2:
            api = sd.query_hostapis(d["hostapi"])["name"]
            found.append((api != "ASIO", f"{d['name']}  ({api})", d["index"], api))
    return [f[1:] for f in sorted(found)]


class Recorder:
    """Eine Aufnahme: spielt x auf beiden Kanaelen und nimmt gleichzeitig auf."""

    def __init__(self, device, api, x):
        n = len(x) + int(TAIL * st.SR)
        self.out = np.zeros(n, np.float32)
        self.out[:len(x)] = x
        self.rec = np.zeros((n, 2), np.float32)
        self.pos, self.dropouts = 0, 0
        if api == "ASIO":
            self.first, channels = 0, 2
            extra = sd.AsioSettings(channel_selectors=[FIRST, FIRST + 1])
        else:
            self.first, channels, extra = FIRST, FIRST + 2, None
        self.stream = sd.Stream(samplerate=st.SR, device=(device, device), channels=channels, dtype="float32",
                                extra_settings=extra, callback=self._callback)

    def _callback(self, indata, outdata, frames, time, status):
        outdata[:] = 0
        a, b = self.pos, min(self.pos + frames, len(self.out))
        if status and a > 0:
            self.dropouts += 1
        outdata[:b - a, self.first:self.first + 2] = self.out[a:b, None]
        self.rec[a:b] = indata[:b - a, self.first:self.first + 2]
        self.pos = b

    @property
    def done(self):
        return self.pos >= len(self.out)


def check(rec, x):
    """Grobe Fehler sofort melden, solange man den Take noch wiederholen kann."""
    from analyze import cut, dbp, lag_of, power, shift_to  # laedt matplotlib, daher erst hier
    problems = []
    if np.abs(rec[:, 1]).max() < 1e-4:
        problems.append("Kein Signal auf Eingang 6 (Referenz). Grid-Zeile 3 prüfen.")
    else:
        ref = shift_to(rec[:, 1], lag_of(rec[:, 1].astype(float), x), len(x))
        if np.corrcoef(ref, x)[0, 1] < 0.99:
            problems.append("Eingang 6 ist nicht das Testsignal. Grid-Belegung prüfen.")
    peak = float(np.abs(rec[:, 0]).max())
    if peak < 1e-4:
        problems.append("Kein Signal auf Eingang 5 (Pedal). Kabel und Grid-Zeilen 1 und 2 prüfen.")
    elif peak > 0.99:
        problems.append("Eingang 5 übersteuert.")
    elif dbp(power(cut(rec[:, 0], "silence", 0.2, 2.5))) > -60:
        problems.append("Am Anfang war es nicht still: alte Fahne oder starkes Rauschen.")
    return 20 * np.log10(peak + 1e-9), problems


def save(path, rec):
    path.parent.mkdir(exist_ok=True)
    i24 = np.round(np.clip(rec.astype(np.float64), -1, 1) * 8388607).astype("<i4")
    tmp = path.with_suffix(".tmp")
    with wave.open(str(tmp), "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(3)
        w.setframerate(st.SR)
        w.writeframes(i24.reshape(-1).view(np.uint8).reshape(-1, 4)[:, :3].tobytes())
    tmp.replace(path)  # ein alter Take geht erst verloren, wenn der neue vollstaendig ist


def settings_text(t):
    if t["source"] == "cable":
        return "Patchkabel zwischen Send 2 und Return 2, ohne Pedal"
    knobs = [f"{n} {t[k]}" for n, k in (("Feedback", "feedback"), ("Regen", "regen"), ("X", "x"),
                                        ("Tone", "tone"), ("Time", "time"), ("Mix", "mix"))]
    return "Programm 2, Mod 0\n" + ",  ".join(knobs)


class App:
    def __init__(self, root):
        self.root, self.recorder, self.x = root, None, st.build()
        with open(HERE / "takes.csv", newline="", encoding="utf-8") as f:
            self.takes = list(csv.DictReader(f))
        root.title("Lore P2 Messung")
        root.resizable(False, False)
        f = ttk.Frame(root, padding=14)
        f.grid()
        ttk.Label(f, text="Interface").grid(row=0, column=0, sticky="w")
        self.device = ttk.Combobox(f, state="readonly", width=46)
        self.device.grid(row=0, column=1, padx=8, pady=4)
        self.rescan = ttk.Button(f, text="Neu suchen", command=self.scan)
        self.rescan.grid(row=0, column=2)
        ttk.Label(f, text="Test").grid(row=1, column=0, sticky="w")
        self.take = ttk.Combobox(f, state="readonly", width=46, height=len(self.takes))
        self.take.grid(row=1, column=1, padx=8, pady=4)
        self.take.bind("<<ComboboxSelected>>", lambda _: self.show_take())
        self.button = ttk.Button(f, text="Start", command=self.toggle)
        self.button.grid(row=1, column=2, sticky="ew")
        self.knobs = ttk.Label(f, font=("Segoe UI", 11, "bold"), wraplength=520)
        self.knobs.grid(row=2, column=0, columnspan=3, sticky="w", pady=(10, 8))
        self.bar = ttk.Progressbar(f, length=520)
        self.bar.grid(row=3, column=0, columnspan=3, sticky="ew")
        self.status = ttk.Label(f, wraplength=520)
        self.status.grid(row=4, column=0, columnspan=3, sticky="w", pady=(8, 0))
        root.protocol("WM_DELETE_WINDOW", self.close)
        self.select_next(0)
        self.scan(first=True)

    def path(self, i):
        return TAKES / f"{self.takes[i]['take']}.wav"

    def select_next(self, start):
        """Naechsten Take ohne Aufnahme waehlen und die Haken auffrischen."""
        self.take["values"] = [f"{'✓' if self.path(i).exists() else '   '} {t['take']}  {t['purpose']}"
                               for i, t in enumerate(self.takes)]
        order = [*range(start, len(self.takes)), *range(start)]
        self.take.current(next((i for i in order if not self.path(i).exists()), start % len(self.takes)))
        self.show_take()

    def show_take(self):
        self.take.selection_clear()
        self.knobs["text"] = settings_text(self.takes[self.take.current()])

    def scan(self, first=False):
        if not first:  # PortAudio kennt nur Geraete, die beim Start da waren
            sd._terminate()
            sd._initialize()
        self.devices = find_devices()
        self.device["values"] = [d[0] for d in self.devices]
        if self.devices:
            self.device.current(0)
            self.status["text"] = "Bereit. Vor dem Start warten, bis das Pedal still ist."
        else:
            self.device.set("")
            self.status["text"] = "Kein Interface mit 6 Ein- und Ausgängen gefunden. Quad Cortex anschließen, dann 'Neu suchen'."
        self.button["state"] = "normal" if self.devices else "disabled"

    def lock(self, busy):
        for w in (self.device, self.take):
            w["state"] = "disabled" if busy else "readonly"
        self.rescan["state"] = "disabled" if busy else "normal"
        self.button["text"] = "Abbrechen" if busy else "Start"

    def toggle(self):
        if self.recorder:
            self.stop()
            self.status["text"] = "Abgebrochen, nichts gespeichert."
            return
        i = self.take.current()
        if self.path(i).exists() and not messagebox.askyesno(
                "Take ersetzen?", f"Take {self.takes[i]['take']} gibt es schon. Durch eine neue Aufnahme ersetzen?"):
            return
        _, device, api = self.devices[self.device.current()]
        try:
            self.recorder = Recorder(device, api, self.x)
            self.recorder.stream.start()
        except Exception as e:  # Treiberfehler jeder Art gehoeren ins Fenster
            self.stop()
            messagebox.showerror("Interface lässt sich nicht öffnen",
                                 f"{e}\n\nLäuft noch eine DAW? Steht der Quad Cortex auf 48 kHz?")
            return
        self.last_pos, self.stalled = -1, 0
        self.lock(True)
        self.poll()

    def stop(self):
        if self.recorder:
            self.recorder.stream.close()
        self.recorder = None
        self.lock(False)
        self.bar["value"] = 0

    def poll(self):
        r = self.recorder
        if not r:
            return
        if r.done:
            self.finish(r)
            return
        self.stalled = self.stalled + 1 if r.pos == self.last_pos else 0
        self.last_pos = r.pos
        if self.stalled > 30:  # 3 s ohne Daten
            self.stop()
            self.status["text"] = "Abgebrochen: Das Interface liefert keine Daten mehr. Nichts gespeichert."
            return
        self.bar["value"] = 100 * r.pos / len(r.out)
        self.status["text"] = f"Aufnahme läuft, noch {(len(r.out) - r.pos) // st.SR + 1} s. Regler nicht bewegen."
        self.root.after(100, self.poll)

    def finish(self, r):
        self.stop()
        i = self.take.current()
        name = self.takes[i]["take"]
        self.status["text"] = "Prüfe Aufnahme ..."
        self.root.update_idletasks()
        peak, problems = check(r.rec, self.x)
        if r.dropouts:
            problems.append(f"{r.dropouts} Aussetzer. Puffergröße im Treiber erhöhen.")
        if problems and not messagebox.askyesno(
                "Aufnahme auffällig", "\n".join(problems) + f"\n\nTake {name} trotzdem speichern?", default="no"):
            self.status["text"] = f"Take {name} verworfen. " + " ".join(problems)
            return
        try:
            save(self.path(i), r.rec)
        except OSError as e:
            messagebox.showerror("Speichern fehlgeschlagen", str(e))
            self.status["text"] = f"Take {name} nicht gespeichert."
            return
        self.select_next(i + 1)
        self.status["text"] = f"Take {name} gespeichert, Spitze {peak:.1f} dBFS."

    def close(self):
        self.stop()
        self.root.destroy()


if __name__ == "__main__":
    root = tk.Tk()
    App(root)
    root.mainloop()
