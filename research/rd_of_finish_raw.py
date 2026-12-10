"""Finish the raw download without any Claude session (main session's request, 2026-12-10, both sessions near their
usage limit). Started detached; runs on its own:

  round 1..3: start the six parts (rd_of_fetch_raw.py; each skips verified files), wait until all have exited, then
              verify the whole record (rd_of_verify_raw.py --quarantine: a file failing its check is set aside as .badN
              and asked for again next round). Complete -> stop early. Between rounds, 5 minutes' pause.
  then:       research/data/rd_of/DOWNLOADS_DONE: per fund and kind, sessions expected (TSETMC's daily list), saved and
              verified, missing with TSETMC's last answer, and bytes on disk; headed COMPLETE, or COMPLETE EXCEPT the
              listed sessions.

The STOP flag (research/data/rd_of/STOP) stops it: the parts see the flag and exit after their current file; the
finisher waits for them, logs "stopped", and exits. Its log: research/data/rd_of/finish.log.

    python research/rd_of_finish_raw.py
"""
import os
import subprocess
import sys
import time
from datetime import datetime

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
import rd_of_stop as stop  # noqa: E402

OF = os.path.join(HERE, "data", "rd_of")
A, T = "34144395039913458", "46700660505281786"
# Pauses set from the first 10 minutes' measured rates (1.57 requests a second over six parts, A1 and T1 held back by
# their pause, A4 by Ayyar's 30 MB sessions), so the parts end together and TSETMC sees about 2 requests a second.
PARTS = {"A1": [A, "--to", "20231231", "--gap", "0.8"],
         "A2": [A, "--from", "20240101", "--to", "20241231", "--gap", "0.5"],
         "A3": [A, "--from", "20250101", "--to", "20251231", "--gap", "0.3"],
         "A4": [A, "--from", "20260101", "--to", "20260630", "--gap", "0.3"],
         "A5": [A, "--from", "20260701", "--gap", "0.3"],
         "T1": [T, "--to", "20231231", "--gap", "0.8"],
         "T2": [T, "--from", "20240101", "--gap", "0.5"]}
LOG = os.path.join(OF, "finish.log")


def log(msg):
    line = f"{datetime.now():%Y-%m-%d %H:%M:%S} {msg}"
    with open(LOG, "a", encoding="utf-8") as f:
        f.write(line + "\n")
    print(line, flush=True)


def run_parts(rnd):
    procs = {}
    for name, args in PARTS.items():
        out = open(os.path.join(OF, f"raw_{name}.log"), "a", encoding="utf-8")
        procs[name] = subprocess.Popen([sys.executable, os.path.join(HERE, "rd_of_fetch_raw.py"), *args, "--part", name],
                                       cwd=ROOT, stdout=out, stderr=subprocess.STDOUT)
    log(f"round {rnd}: started {', '.join(procs)}")
    while any(p.poll() is None for p in procs.values()):
        time.sleep(10)
    log(f"round {rnd}: all parts exited (codes {', '.join(f'{k} {p.returncode}' for k, p in procs.items())})")


def verify(rnd):
    r = subprocess.run([sys.executable, os.path.join(HERE, "rd_of_verify_raw.py"), "--quarantine"], cwd=ROOT,
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    with open(os.path.join(OF, f"verify_round{rnd}.txt"), "w", encoding="utf-8") as f:
        f.write(r.stdout + r.stderr)
    complete = "\nCOMPLETE" in r.stdout and "NOT COMPLETE" not in r.stdout
    log(f"round {rnd}: verification {'COMPLETE' if complete else 'not complete'} (verify_round{rnd}.txt)")
    return complete


def main():
    log("finisher started")
    complete = False
    for rnd in (1, 2, 3):
        if stop.requested():
            log(f"stopped before round {rnd}")
            return
        run_parts(rnd)
        if stop.requested():
            log(f"stopped in round {rnd} (the parts saved what they had)")
            return
        complete = verify(rnd)
        if complete or rnd == 3:
            break
        if stop.nap(300):
            log(f"stopped after round {rnd}")
            return
    src = os.path.join(OF, "DOWNLOADS_DONE" if complete else "DOWNLOADS_STATUS")
    body = open(src, encoding="utf-8").read()
    head = ("COMPLETE: every session TSETMC lists has both files, each verified.\n" if complete else
            "COMPLETE EXCEPT the sessions listed below as missing or failing (TSETMC's last answer beside each), "
            "after 3 rounds.\n")
    target = os.path.join(OF, "DOWNLOADS_DONE")
    with open(target + ".tmp", "w", encoding="utf-8") as f:
        f.write(head + body)
    os.replace(target + ".tmp", target)
    log(f"DOWNLOADS_DONE written ({'complete' if complete else 'complete except listed sessions'})")


if __name__ == "__main__":
    main()
