"""Re-run a research script, its code unchanged, on tgju's labels (old) or on research's one series (prod:
production's fetch on true dates, fillers dropped; RD_ORDERFLOW.md 6.9, RD_DATA_MAP.md section 1).

The script's own tgju inputs are swapped, nothing else:
- `research/data/tgju_history.json`, read through open(): old = the file as it is; prod = the same keys from
  `rd_dm/tgju_prod_corrected.json` (geram18, price_dollar_rl), world gold `ons` from the file itself (dated correctly).
- `rd_news_events.series(key)`, production's live fetch: old = production's fetch on tgju's labels
  (`rd_dm/tgju_prod_raw.json` for 18K and the dollar, `tgju_more.json` for the rest); prod = the corrected copy
  (Tether and the coins from `tgju_more_corrected.json`).
Both bases are cut at UNTIL, so a difference is the dates and the fillers, not the span.

RD_OVERLAY=DIR (optional) keeps a chain of scripts apart from research/data: every file the script writes under
research/data goes to DIR instead, and a read takes DIR's copy when there is one. A base's own panel is placed in
DIR as panel.json before the chain runs, so nothing shared is overwritten.

    python research/rd_dm_rerun.py SCRIPT BASE UNTIL     SCRIPT: research/x.py, or COMMIT:research/x.py (main repo)
"""
import builtins
import io
import json
import os
import subprocess
import sys
from datetime import date

HERE = os.path.dirname(os.path.abspath(__file__))
MAIN = os.path.join(HERE, "..", "..", "gold-premium-monitor")
DATA = os.path.join(HERE, "data")
sys.path.insert(0, HERE)


def load(name):
    with open(os.path.join(DATA, name), encoding="utf-8") as f:
        return json.load(f)


def rows_until(rows, until):
    return [r for r in rows if r["date"] <= until]


def sources(base, until):
    hist = load("tgju_history.json")
    if base == "old":
        raw = load(os.path.join("rd_dm", "tgju_prod_raw.json"))
        more = load("tgju_more.json")
        live = {k: rows_until(raw.get(k) or more[k], until) for k in set(more) | set(raw)}
        hist_new = {k: rows_until(v, until) for k, v in hist.items()}
    else:
        corr = load(os.path.join("rd_dm", "tgju_prod_corrected.json"))
        live = {k: rows_until(v, until) for k, v in corr.items()}
        hist_new = {k: rows_until(corr[k] if k != "ons" else v, until) for k, v in hist.items()}
    return hist_new, live


def main():
    spec, base, until = sys.argv[1], sys.argv[2], sys.argv[3]
    assert base in ("old", "prod")
    if ":" in spec and not os.path.exists(spec):
        commit, path = spec.split(":", 1)
        src = subprocess.run(["git", "-C", MAIN, "show", f"{commit}:{path}"], capture_output=True, text=True,
                             encoding="utf-8", check=True).stdout
    else:
        commit, path = None, spec
        src = open(os.path.join(HERE, "..", path), encoding="utf-8").read()
    hist_new, live = sources(base, until)
    hist_text = json.dumps(hist_new)

    _open = builtins.open
    overlay = os.environ.get("RD_OVERLAY")
    data_abs = os.path.abspath(DATA)

    def fake_open(file, *a, **k):
        mode = a[0] if a else k.get("mode", "r")
        writing = any(c in str(mode) for c in "wax+")
        if isinstance(file, str) and os.path.basename(file) == "tgju_history.json" and not writing:
            return io.StringIO(hist_text)
        if overlay and isinstance(file, str) and os.path.abspath(file).startswith(data_abs + os.sep):
            alt = os.path.join(overlay, os.path.relpath(os.path.abspath(file), data_abs))
            if writing:
                os.makedirs(os.path.dirname(alt), exist_ok=True)
                return _open(alt, *a, **k)
            if os.path.exists(alt):
                return _open(alt, *a, **k)
        return _open(file, *a, **k)
    builtins.open = fake_open

    def fake_series(key):
        return {date.fromisoformat(r["date"]): float(r["close"]) for r in live[key] if r.get("close") and r["close"] > 0}

    import rd_news_events
    rd_news_events.series = fake_series
    src = src.replace("def series(key):", "def _orig_series(key):", 1)
    g = {"__name__": "__main__", "__file__": os.path.join(HERE, os.path.basename(path)), "series": fake_series}
    sys.argv = [g["__file__"]]
    print(f"[rerun {spec} on {base}, tgju to {until}]", flush=True)
    exec(compile(src, g["__file__"], "exec"), g)


if __name__ == "__main__":
    main()
