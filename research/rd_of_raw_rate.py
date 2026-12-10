"""The raw download's measured rates, from the fetchers' own logs (raw/{ins}/answers_*.jsonl): over the last
`minutes` (default 10), for each part and kind, the requests answered, the files kept, the sessions an hour and the MB
an hour (raw, as downloaded); and TSETMC's request rate across all parts (each logged answer is at least one request).

    python research/rd_of_raw_rate.py [minutes]
"""
import glob
import json
import os
import sys
from collections import defaultdict
from datetime import datetime, timedelta

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import rd_of_fetch_raw as fr  # noqa: E402

minutes = float(sys.argv[1]) if len(sys.argv) > 1 else 10.0
since = datetime.now() - timedelta(minutes=minutes)
rows = defaultdict(lambda: {"kept": 0, "bytes": 0, "answers": 0, "not kept": 0})
total_answers = 0
for ins, name in fr.FUNDS.items():
    for p in glob.glob(os.path.join(fr.RAW, ins, "answers_*.jsonl")):
        part = os.path.basename(p)[8:-6]
        for line in open(p, encoding="utf-8"):
            a = json.loads(line)
            if datetime.fromisoformat(a["at"]) < since:
                continue
            r = rows[(name, part, a["kind"])]
            r["answers"] += 1
            total_answers += 1
            if a["answer"].startswith("ok"):
                r["kept"] += 1
                r["bytes"] += a["bytes"]
            else:
                r["not kept"] += 1
h = minutes / 60
print(f"the last {minutes:.0f} minutes, to {datetime.now():%H:%M:%S}")
by_kind = defaultdict(lambda: [0, 0])
for (name, part, kind), r in sorted(rows.items()):
    by_kind[kind][0] += r["kept"]
    by_kind[kind][1] += r["bytes"]
    print(f"   {name} {part:6} {kind:6}: {r['kept']:4} kept, {r['not kept']:3} not kept -> {r['kept'] / h:6.0f} sessions/h, "
          f"{r['bytes'] / 1e6 / h:7.0f} MB/h")
for kind, (k, b) in by_kind.items():
    print(f"   ALL {kind:6}: {k / h:.0f} sessions/h, {b / 1e6 / h:.0f} MB/h")
print(f"   TSETMC: at least {total_answers / (minutes * 60):.2f} requests a second (logged answers; retries inside an answer "
      f"not counted)")
