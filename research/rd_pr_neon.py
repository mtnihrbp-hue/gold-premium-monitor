"""Track C (3-hour /prediction feasibility): production's hourly readings and news, read once from Neon and cached.

Read-only (conn.set_session(readonly=True)), small: the census first prints row counts and the bytes each read would
move, then `--fetch` reads only the columns used. The URL comes from ~/.gpm_neon_url and is never printed.
Run with HTTPS_PROXY unset (Neon is reached directly).

  python research/rd_pr_neon.py            # census only
  python research/rd_pr_neon.py --fetch    # write research/data/rd_pr/*.json
"""
import json
import os
import sys
from datetime import datetime
from decimal import Decimal

import psycopg2

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "data", "rd_pr")
SINCE = "2026-08-04"

READS = {
    "snapshots": ("SELECT id, timestamp, fair_price, premium_percent, world_gold_usd, usd_irr, collection_mode "
                  "FROM market_snapshots WHERE timestamp >= %s ORDER BY timestamp", (SINCE,)),
    "platforms": ("SELECT p.snapshot_id, p.platform_name, p.price_irr FROM platform_prices p "
                  "JOIN market_snapshots s ON s.id = p.snapshot_id WHERE s.timestamp >= %s", (SINCE,)),
    "news": ("SELECT id, timestamp, source, raw_headline, event_type, topic, relevance, expected_usd_direction, "
             "expected_gold_direction, expected_duration, impact, confidence, classification_method, processed_at, "
             "created_at FROM news_events ORDER BY timestamp", ()),
    "observations": ("SELECT instrument, source, timestamp, price, collection_mode FROM price_observations "
                     "WHERE timestamp >= %s ORDER BY timestamp", (SINCE,)),
    "node": ("SELECT source, instrument, observed_at, bid, ask, value, status FROM iran_node_readings "
             "WHERE status = 'OK' ORDER BY observed_at", ()),
    "daily": ("SELECT source, instrument, trade_date, open, high, low, close, collected_at FROM market_daily_candles "
              "WHERE trade_date >= %s ORDER BY trade_date", (SINCE,)),
}


def connect():
    with open(os.path.expanduser("~/.gpm_neon_url"), encoding="utf-8") as f:
        url = f.read().strip()
    conn = psycopg2.connect(url, connect_timeout=20)
    conn.set_session(readonly=True)
    return conn


def plain(v):
    if isinstance(v, Decimal):
        return float(v)
    if isinstance(v, datetime):
        return v.isoformat()
    return v if v is None or isinstance(v, (int, float, str)) else str(v)


def census(cur):
    for name, (sql, args) in READS.items():
        inner = sql.split(" ORDER BY ")[0]
        try:
            cur.execute(f"SELECT COUNT(*), COALESCE(SUM(pg_column_size(t.*)), 0) FROM ({inner}) t", args)
            n, size = cur.fetchone()
            print(f"{name:13s} rows {n:8d}  ~{size / 1e6:6.2f} MB")
        except Exception as e:
            cur.connection.rollback()
            print(f"{name:13s} {type(e).__name__}: {str(e).splitlines()[0][:120]}")
    cur.execute("SELECT collection_mode, COUNT(*) FROM market_snapshots WHERE timestamp >= %s GROUP BY 1", (SINCE,))
    print("snapshot modes:", cur.fetchall())
    for q in ("SELECT source, instrument, COUNT(*), MIN(observed_at), MAX(observed_at) FROM iran_node_readings "
              "GROUP BY 1, 2 ORDER BY 3 DESC",
              "SELECT instrument, source, COUNT(*), MIN(timestamp), MAX(timestamp) FROM price_observations "
              "WHERE timestamp >= '2026-08-04' GROUP BY 1, 2 ORDER BY 3 DESC",
              "SELECT source, instrument, COUNT(*), MIN(trade_date), MAX(trade_date) FROM market_daily_candles GROUP BY 1, 2 ORDER BY 3 DESC",
              "SELECT relevance, impact, COUNT(*) FROM news_events GROUP BY 1, 2 ORDER BY 3 DESC",
              "SELECT MIN(timestamp), MAX(timestamp) FROM news_events"):
        try:
            cur.execute(q)
            for row in cur.fetchall():
                print("  ", [plain(v) for v in row])
        except Exception as e:
            cur.connection.rollback()
            print("  ", type(e).__name__, str(e).splitlines()[0][:120])
        print()


def fetch(cur, names):
    os.makedirs(OUT, exist_ok=True)
    for name in names:
        sql, args = READS[name]
        cur.execute(sql, args)
        cols = [d[0] for d in cur.description]
        rows = [{c: plain(v) for c, v in zip(cols, r)} for r in cur.fetchall()]
        tmp = os.path.join(OUT, name + ".json.tmp")
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(rows, f, ensure_ascii=False)
        os.replace(tmp, os.path.join(OUT, name + ".json"))
        print(f"{name}: {len(rows)} rows, {os.path.getsize(os.path.join(OUT, name + '.json')) / 1e6:.2f} MB")


if __name__ == "__main__":
    conn = connect()
    cur = conn.cursor()
    if "--fetch" in sys.argv:
        names = [a for a in sys.argv[1:] if a in READS] or list(READS)
        fetch(cur, names)
    else:
        census(cur)
    conn.close()
