"""Richtet das Stereo-Routing der Messung im leeren Grid des Quad Cortex ein.

Wird von record.py mit dem Python aus qc-mcp gestartet. Speichert kein Preset:
Preset neu laden stellt den alten Stand her. Enthaelt das Grid Bloecke, wird
nichts geschrieben. Der Stand davor landet in qc/*.json.
"""
import datetime
import json
import sys
import time
from pathlib import Path

from google.protobuf.json_format import MessageToDict
from qc_mcp import server as s

# Zeile: (Eingang, Ausgang), Nummern aus ProductionAutomation.proto in qc-mcp
WANT = {0: (12, 3),   # USB In 5/6  -> Send 1/2
        1: (6, 14),   # Return 1/2  -> USB Out 5/6
        2: (10, 12),  # USB In 7    -> USB Out 7 (Referenz)
        3: (0, 0)}
NEUTRAL = {"input_block": {"BYPASS": 1.0, "INPUT GAIN": 0.0},  # Gate aus, 0 dB
           "output_block": {"VOLUME": 0.0, "PAN": 0.5, "MUTE": 0.0, "SOLO": 0.0}}


def routing(preset):
    return {c["row"]: (c["in_port"], c["out_port"]) for c in preset["chains"]}


def main():
    r = s.connect(mode="direct")
    if "error" in r:
        return f"Keine Verbindung zum Quad Cortex: {r['error']}"
    try:
        qc = s._conn()
        bp = qc.get_current_preset()
        if bp is None:
            return "Das Preset lässt sich nicht lesen. Nichts geändert."
        before = s._preset_summary(bp)
        if any(c["blocks"] for c in before["chains"]):
            return (f"Das geladene Preset \"{before['name']}\" enthält Blöcke. Nichts geändert.\n"
                    "Bitte am Quad Cortex ein leeres Preset laden und noch einmal klicken.")
        io = qc.read_message("IOSettings")
        out = Path(__file__).parent / "qc" / f"vorher-{datetime.datetime.now():%Y%m%d-%H%M%S}.json"
        out.parent.mkdir(exist_ok=True)
        out.write_text(json.dumps({"position": s.current_preset_position(), "preset": before,
                                   "io": MessageToDict(io, preserving_proto_field_name=True) if io else None},
                                  indent=1, default=str), encoding="utf-8")
        for row, (i, o) in WANT.items():
            qc.set_routing(row, in_portid=i, out_portid=o)
            time.sleep(0.2)
        time.sleep(1)
        after = s._preset_summary(qc.get_current_preset())
        if routing(after) != WANT:
            return f"Das Routing kam nicht richtig an: {routing(after)}"
        hints = []
        for c in after["chains"][:3]:
            for block, want in NEUTRAL.items():
                have = (c.get(block) or {}).get("params", {})
                hints += [f"Zeile {c['row'] + 1}: {k} steht auf {have[k]:g} statt {v:g}"
                          for k, v in want.items() if k in have and abs(have[k] - v) > 1e-3]
        ports = io.settings if io else None
        for level, a, b, name in (
                ({p.output_port_id: p.level for p in ports.out_port} if ports else {}, 8, 9, "Send"),
                ({p.input_port_id: p.level for p in ports.in_port} if ports else {}, 4, 5, "Return")):
            if a not in level or b not in level:
                hints.append(f"Pegel von {name} 1/2 nicht lesbar, bitte am Gerät vergleichen")
            elif abs(level[a] - level[b]) > 0.005:
                hints.append(f"{name} 1 und {name} 2 haben verschiedene Pegel: {level[a]:.3f} / {level[b]:.3f}")
        print("Grid eingerichtet und geprüft. Das Preset ist nicht gespeichert.")
        print("\n".join(hints))
        return 0
    finally:
        s.disconnect()


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    result = main()
    if result:
        print(result)
        sys.exit(1)
