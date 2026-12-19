"""Write the measurement routing into the QC's working grid. Saves nothing."""
import json, sys, time
from qc_mcp import server as s
# row: (in, out) - 8/9 = USB In 5/6, 5 = Return 2, 9 = Send 2, 10/11 = USB Out 5/6
WANT = {0: (8, 9), 1: (5, 10), 2: (9, 11), 3: (0, 0)}
r = s.connect(mode="direct")
if "error" in r:
    sys.exit(r["error"])
try:
    qc = s._conn()
    pos = s.current_preset_position()
    bp = qc.get_current_preset()
    if pos.get("position") != 73 or any(c["blocks"] for c in s._preset_summary(bp)["chains"]):
        sys.exit(f"Not the empty preset any more, nothing written: {pos}")
    for row, (i, o) in WANT.items():
        print(s.set_lane_routing(row, i, o)); time.sleep(0.2)
    time.sleep(1)
    got = {c["row"]: (c["in_port"], c["out_port"]) for c in s._preset_summary(qc.get_current_preset())["chains"]}
    print("read back", got, "OK" if got == WANT else "MISMATCH")
finally:
    s.disconnect()
