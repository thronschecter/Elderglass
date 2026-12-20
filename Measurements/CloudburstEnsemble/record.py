"""Spielt das Testsignal ueber den Quad Cortex ab und nimmt die Takes auf.

Start: record.bat (Doppelklick). Aufbau und Verkabelung: PLAN.md, Abschnitt 3.
Das Fenster und die Pruefungen kommen aus ../LoreP2/record.py.
"""
import tkinter as tk

import lore

rec = lore.load("record")


def settings_text(t):
    if t["source"] == "cable":
        return "Patchkabel zwischen Send 2 und Return 2, ohne Pedal"
    level = f" (Level Adjust: {t['level']})" if t["level"] != "-" else ""
    return (f"ENSEMBLE {t['ensemble']}{level},  Decay {t['decay']}\n"
            "Pre-Delay 0,  Mod 0,  Tone 50,  Mix 100")


rec.HERE, rec.TAKES, rec.settings_text = lore.HERE, lore.HERE / "takes", settings_text

if __name__ == "__main__":
    root = tk.Tk()
    rec.App(root)
    root.title("Cloudburst Ensemble Messung")
    root.mainloop()
