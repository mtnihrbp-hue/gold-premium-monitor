"""The forward test's calm forecasts of the days after the stored file's end (research/engine_today.fill_from_ledger).

R3 and R10 train only on rows that have a calm forecast, and the file on the branch forward-ledger ends 2026-10-29, so
the missing days are filled from the ledger's own lines. A data repair under the frozen rule, not a change to it: the
lines already written must come out as they did.
"""

import json
import math
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "research"))

import engine_today  # noqa: E402

LINE_1209 = "7c39e9115c4b1ca3f682688b8968787047bbc6ea"  # forward-ledger: the commit of the line for 2026-12-09
INPUTS = ("tgju_more.json", "gvz.csv", "vix.csv", "macro.json", "calm_forecasts_b.json", "flows_daily.json",
          "news_days.jsonl", "shadow_ledger.jsonl", "shadow_ledger_v2.jsonl")

# one engine run in the scratch copy; "off" runs it as it was before the repair
CHILD = """
import io, json, os, sys
from contextlib import redirect_stdout
sys.path.insert(0, "research")
import build_panel, engine_today
with redirect_stdout(io.StringIO()):
    build_panel.main()
    if sys.argv[1] == "off":
        engine_today.fill_from_ledger = lambda calm_series, ledgers=None: 0
    sys.argv = ["engine_today.py", "--no-refresh"]
    engine_today.main()
print(open(engine_today.LEDGER, encoding="utf-8").read().strip().splitlines()[-1])
"""


def _show(path):
    return subprocess.run(["git", "-C", ROOT, "show", f"{LINE_1209}:data/{path}"], check=True, capture_output=True).stdout


class TestFillFromLedger(unittest.TestCase):
    def test_a_missing_day_is_filled_and_a_stored_one_kept(self):
        with tempfile.TemporaryDirectory() as tmp:
            first, second = os.path.join(tmp, "v1.jsonl"), os.path.join(tmp, "v2.jsonl")
            for path, rows in ((first, [("2026-10-29", 0.02), ("2026-10-31", 0.03)]), (second, [("2026-11-03", 0.01)])):
                with open(path, "w", encoding="utf-8") as f:
                    f.writelines(json.dumps({"date": d, "calm_daily_vol": v}) + "\n" for d, v in rows)
            calm = {"2026-10-29": {"X": -4.0, "H": -3.9}}
            filled = engine_today.fill_from_ledger(calm, (first, second, os.path.join(tmp, "none.jsonl")))
        self.assertEqual(filled, 2)
        self.assertEqual(calm["2026-10-29"], {"X": -4.0, "H": -3.9})
        self.assertAlmostEqual(calm["2026-10-31"]["X"], math.log(0.03))
        self.assertAlmostEqual(calm["2026-11-03"]["X"], math.log(0.01))

    def test_the_engine_fills_before_it_scores(self):
        with open(os.path.join(ROOT, "research", "engine_today.py"), encoding="utf-8") as f:
            body = f.read()
        body = body[body.index("def main():"):body.index("def record(")]
        self.assertLess(body.index("fill_from_ledger(calm_series)"), body.index("record(rows[:k + 1]"))

    def test_the_line_of_12_09_is_rebuilt_unchanged(self):
        """From the branch's own inputs. Skipped where the branch was not fetched (CI's shallow clone):
        git fetch origin forward-ledger."""
        try:
            blobs = {name: _show(name) for name in INPUTS}
        except (OSError, subprocess.CalledProcessError):
            self.skipTest("forward-ledger is not fetched")
        stored = json.loads(blobs["shadow_ledger_v2.jsonl"].decode("utf-8").strip().splitlines()[-1])
        self.assertEqual(stored["date"], "2026-12-09")
        before = b"".join(blobs["shadow_ledger_v2.jsonl"].splitlines(keepends=True)[:-1])
        built = {}
        for mode in ("off", "on"):
            with tempfile.TemporaryDirectory() as tmp:
                shutil.copytree(os.path.join(ROOT, "src", "seed"), os.path.join(tmp, "src", "seed"))
                shutil.copytree(os.path.join(ROOT, "research"), os.path.join(tmp, "research"),
                                ignore=lambda folder, names: [n for n in names if not n.endswith(".py")])
                data = os.path.join(tmp, "research", "data")
                os.makedirs(data, exist_ok=True)
                for name, blob in blobs.items():
                    with open(os.path.join(data, name), "wb") as f:
                        f.write(before if name == "shadow_ledger_v2.jsonl" else blob)
                run = subprocess.run([sys.executable, "-W", "ignore", "-c", CHILD, mode], cwd=tmp, capture_output=True,
                                     text=True, encoding="utf-8", env=dict(os.environ, PYTHONIOENCODING="utf-8"))
                self.assertEqual(run.returncode, 0, run.stderr[-2000:])
                built[mode] = json.loads(run.stdout.strip().splitlines()[-1])
                built[mode].pop("recorded_at")
        self.assertEqual(built["on"], built["off"], "the repair changes nothing already written")
        for key in ("calm_daily_vol", "R3", "R10"):      # the runner's library pins may differ from this machine's
            self.assertAlmostEqual(built["on"][key], stored[key], places=9, msg=key)
        for key in ("date", "g18", "usd", "inputs_last", "state", "action", "entry", "rule"):
            self.assertEqual(built["on"][key], stored[key], key)


if __name__ == "__main__":
    unittest.main()
