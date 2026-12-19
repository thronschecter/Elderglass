"""Read-only: save the QC's I/O settings, loaded preset and position as JSON.

    <qc-mcp>/.venv/Scripts/python.exe snapshot.py <out.json>
"""
import datetime, json, os, sys
from google.protobuf.json_format import MessageToDict
from qc_mcp import server as s

out = sys.argv[1]
if os.path.exists(out):
    sys.exit(f"{out} exists, not overwritten")
r = s.connect(mode="direct")
if "error" in r:
    sys.exit(r["error"])
try:
    qc = s._conn()
    raw = qc.read_message("IOSettings")
    bp = qc.get_current_preset()
    data = {"time": datetime.datetime.now().isoformat(timespec="seconds"),
            "connection": r, "position": s.current_preset_position(),
            "master_and_eq": {"global_eq": qc.read_global_eq()},
            "io_undo": s._io_snapshot(qc),
            "io_raw": MessageToDict(raw, preserving_proto_field_name=True),
            "preset": s._preset_summary(bp) if bp else None,
            "preset_raw": MessageToDict(bp, preserving_proto_field_name=True) if bp else None}
    json.dump(data, open(out, "w", encoding="utf8"), indent=1, default=str)
    print(json.dumps({k: v for k, v in data.items() if k not in ("preset_raw", "io_raw")}, indent=1, default=str)[:14000])
finally:
    s.disconnect()
