"""Which research scripts join tgju's Iranian dailies (dated a day early until 2025-08, filler rows until 2023-10) to
a correctly dated series, and which handoff sections quote them. A listing, nothing is re-run (RD_DATA_MAP.md).

For each research/*.py: its tgju inputs (tgju_more.json, tgju_history.json, panel.json and its tgju columns,
calm_forecasts_b.json and fall_risk.json, both built on panel.json's tgju rows), the correctly dated series it reads
beside them (tgju's ons, HistData, TSETMC, fipiran, the seeds, news, CBOE, Neon, exchange Tether), and every line of
the main repo's SP_D_HANDOFF.md / SP_C_HANDOFF.md / PROJECT_MEMORY.md that names it, under its section number.

    python research/rd_dm_tgju_users.py <main repo root>   -> research/data/rd_dm/tgju_users.txt
"""
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = sys.argv[1] if len(sys.argv) > 1 else os.path.join(HERE, "..")
sys.stdout.reconfigure(encoding="utf-8")

TGJU = {"tgju_more": r"tgju_more\.json", "tgju_history": r"tgju_history\.json", "panel": r"panel\.json",
        "calm_forecasts": r"calm_forecasts", "fall_risk": r"fall_risk\.json", "g18()": r"cm\.g18\(|g18\(\)",
        "tgju fetch": r"fetch_daily_candles|tgju\.org", "rd_news_events.series (tgju fetch)": r"from rd_news_events import[^\n]*series",
        "via rd_range_e11 (panel)": r"import rd_range_e11", "via rd_benchmarks (tgju_history)": r"import rd_benchmarks"}
PANEL_COLS = ("g18", "usd", "tether", "coin", "mesghal", "ons_prev", "world18", "gap", "coin_premium", "melted_premium",
              "fi", "tedpix", "flow_power", "news", "gvz_prev", "vix_prev", "net_i", "power_i", "units_flow", "flow_funds")
DATED = {"ons/world": r"\bons\b|ons_prev|world18|\bxau\b", "gap": r"\"gap\"|\['gap'\]|\bgap\b",
         "HistData": r"histdata|HistData|xau_15m", "TSETMC": r"tsetmc|TSETMC|insCode",
         "fipiran": r"fipiran", "fund seed": r"gold_fund_flows|gold_fund_daily|gold_fund",
         "TEDPIX/FI seed": r"tedpix|fixed_income", "news": r"news_days|news_events|\bnews\b",
         "CBOE": r"gvz|vix", "Neon": r"psycopg2|DATABASE_URL|gpm_neon_url", "exchange Tether": r"tether_(wallex|ramzinex|tabdeal)",
         "flows": r"flow_power|net_i|power_i|units_flow"}


def sections(path):
    """[(line number, section label, text)] for a handoff: the label is the last '## N' or '**N.M' seen."""
    out, label = [], "?"
    with open(path, encoding="utf-8") as f:
        for i, line in enumerate(f, 1):
            m = re.match(r"^##+\s+(\d+(?:\.\d+)?)", line) or re.match(r"^\*\*(\d+\.\d+)", line)
            if m:
                label = m.group(1)
            out.append((i, label, line.rstrip()))
    return out


def main():
    docs = {name: sections(os.path.join(ROOT, name)) for name in ("SP_D_HANDOFF.md", "SP_C_HANDOFF.md", "PROJECT_MEMORY.md")
            if os.path.exists(os.path.join(ROOT, name))}
    lines = []
    for fn in sorted(os.listdir(HERE)):
        if not fn.endswith(".py") or fn.startswith("rd_dm_") or fn.startswith("rd_of_") or fn.startswith("rd_pr_"):
            continue
        src = open(os.path.join(HERE, fn), encoding="utf-8", errors="replace").read()
        tg = [k for k, rx in TGJU.items() if re.search(rx, src)]
        if not tg:
            continue
        dated = [k for k, rx in DATED.items() if re.search(rx, src)]
        cols = [c for c in PANEL_COLS if re.search(rf"[\"']{c}[\"']", src)] if "panel" in tg else []
        stem = fn[:-3]
        cites = []
        for name, rows in docs.items():
            for i, label, text in rows:
                if re.search(rf"\b{re.escape(stem)}(\.py)?\b", text):
                    cites.append(f"{name.split('_')[0] if name != 'PROJECT_MEMORY.md' else 'MEM'} {label} (l.{i}): {text.strip()[:220]}")
        lines.append(f"\n{fn}\n   tgju: {', '.join(tg)}\n   beside: {', '.join(dated) or 'tgju only'}"
                     + (f"\n   panel columns named: {', '.join(cols) or 'none by name'}" if "panel" in tg else ""))
        lines += [f"   cited {c}" for c in cites[:8]] + ([f"   ... {len(cites) - 8} more"] if len(cites) > 8 else [])
        if not cites:
            lines.append("   cited nowhere")
    out = "\n".join(lines)
    print(out)
    with open(os.path.join(HERE, "data", "rd_dm", "tgju_users.txt"), "w", encoding="utf-8") as f:
        f.write(out + "\n")


if __name__ == "__main__":
    main()
