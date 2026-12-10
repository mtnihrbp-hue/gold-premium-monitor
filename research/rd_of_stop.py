"""The stop flag of the RD_ORDERFLOW study (owner's protocol, 2026-12-10): every fetcher and long script checks for
research/data/rd_of/STOP between units of work (a session, a day, a request's retry), finishes the unit, flushes its
checkpoint (atomically: a temp file, then a rename), logs "stopped at <item> <time>" and exits. Waits are taken in
one-second naps that end on the flag."""
import os
import sys
import time
from datetime import datetime

HERE = os.path.dirname(os.path.abspath(__file__))
FLAG = os.path.join(HERE, "data", "rd_of", "STOP")


def requested():
    return os.path.exists(FLAG)


def nap(seconds):
    """Sleep up to `seconds`, in one-second steps; True if the flag ended it."""
    end = time.time() + seconds
    while time.time() < end:
        if requested():
            return True
        time.sleep(min(1.0, max(0.0, end - time.time())))
    return requested()


def stopped(item):
    print(f"stopped at {item} {datetime.now():%Y-%m-%d %H:%M:%S}", flush=True)
    sys.exit(0)
