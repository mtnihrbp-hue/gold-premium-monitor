"""panel.json rebuilt on tgju's corrected dates (RD_DATA_MAP.md section 1): build_panel.py's own rules, unchanged,
with its tgju inputs taken from research/data/rd_dm/tgju_more_corrected.json (fillers dropped, rows re-dated; world
gold "ons" unchanged). The other columns (seed, flows, news, CBOE) were dated correctly and are rebuilt as they were.

    python research/rd_dm_panel_corrected.py   -> research/data/rd_dm/panel_corrected.json
"""
import json
import os
import sys
from datetime import date

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import build_panel as bp  # noqa: E402

inputs = list(bp.load_inputs())
with open(os.path.join(HERE, "data", "rd_dm", "tgju_more_corrected.json"), encoding="utf-8") as f:
    raw = json.load(f)
inputs[0] = {k: [(date.fromisoformat(r["date"]), float(r["close"])) for r in v if r.get("close")] for k, v in raw.items()}
rows = bp.build(*inputs)
path = os.path.join(HERE, "data", "rd_dm", "panel_corrected.json")
with open(path + ".tmp", "w", encoding="utf-8") as f:
    json.dump({"rules": bp.RULES, "rows": rows, "note": "tgju inputs on corrected dates"}, f, ensure_ascii=False)
os.replace(path + ".tmp", path)
print(f"{len(rows)} days, {rows[0]['date']} to {rows[-1]['date']}")
