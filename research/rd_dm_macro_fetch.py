"""D3 and D5: daily US rates and the dollar from FRED, and the FOMC's meeting dates (RD_DATA_MAP.md sections 5 and 7),
through Psiphon's HTTP proxy. Free, no key.

- FRED (fredgraph.csv, no key): DGS10, DGS2 (nominal 10- and 2-year), DFII10 (10-year real), T10YIE (10-year
  breakeven), DTWEXBGS (the broad trade-weighted dollar, daily). -> research/data/rd_dm/fred/{id}.csv
- The FOMC (federalreserve.gov): the meeting calendar page (current and recent years) and the historical page of each
  earlier year from 2014; every meeting's month and days, a star where projections were published, "unscheduled"
  marked. -> research/data/rd_dm/fomc_meetings.json [{"year", "month", "days", "last_day", "sep", "kind", "unscheduled"}]
  kind: "meeting" (scheduled), "unscheduled", or "notation vote" (a written vote, no meeting). The raw pages are kept
  in research/data/rd_dm/fomc_pages/.
- ALFRED's release dates (CPI, rid 10; the Employment Situation, rid 50): every publication date, free, no key.
  -> research/data/rd_dm/releases.json
- BLS's CPI release schedule is tried once and recorded as served or refused (403 on 2026-12-11).

    python research/rd_dm_macro_fetch.py <psiphon http port> [fred|fomc|releases|bls]
"""
import json
import os
import re
import sys
import time
from datetime import date

import requests

HERE = os.path.dirname(os.path.abspath(__file__))
DM = os.path.join(HERE, "data", "rd_dm")
MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October",
          "November", "December"]
sys.stdout.reconfigure(encoding="utf-8")


def session(port):
    s = requests.Session()
    s.trust_env = False
    s.proxies = {"http": f"http://127.0.0.1:{port}", "https": f"http://127.0.0.1:{port}"}
    s.headers.update({"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
                                    "Chrome/120.0 Safari/537.36", "Accept-Language": "en-US,en;q=0.9"})
    return s


def get(s, url, tries=3):
    for k in range(tries):
        try:
            r = s.get(url, timeout=(15, 60))
            return r
        except Exception as e:  # noqa: BLE001
            err = e
            time.sleep(3 + 5 * k)
    raise err


def fred(port):
    s = requests.Session()                    # requests' own User-Agent: FRED's edge closed Psiphon's tunnel on a browser one
    s.trust_env = False
    s.proxies = {"http": f"http://127.0.0.1:{port}", "https": f"http://127.0.0.1:{port}"}
    os.makedirs(os.path.join(DM, "fred"), exist_ok=True)
    for sid in ("DGS10", "DGS2", "DFII10", "T10YIE", "DTWEXBGS"):
        r = get(s, f"https://fred.stlouisfed.org/graph/fredgraph.csv?id={sid}")
        lines = r.text.strip().splitlines()
        ok = r.status_code == 200 and lines and lines[0].lower().startswith("observation_date")
        if ok:
            with open(os.path.join(DM, "fred", f"{sid}.csv"), "w", encoding="utf-8") as f:
                f.write(r.text)
        vals = [l for l in lines[1:] if l.split(",")[-1] not in ("", ".")]
        print(f"FRED {sid}: HTTP {r.status_code}, {len(vals)} values" + (f", {vals[0][:10]} to {vals[-1][:10]}" if ok and vals else ""))
        time.sleep(1)


def meetings_from_calendar(html):
    out = []
    parts = re.split(r'(\d{4}) FOMC Meetings', html)
    for i in range(1, len(parts) - 1, 2):
        y, body = int(parts[i]), parts[i + 1]
        months = re.findall(r'fomc-meeting__month[^>]*>(?:<strong>)?([A-Za-z/]+)', body)
        dates = re.findall(r'fomc-meeting__date[^>]*>([^<]+)', body)
        for m, d in zip(months, dates):
            out.append((y, m.strip(), d.strip()))
    return out


MON_RE = "(January|February|March|April|May|June|July|August|September|October|November|December)"


def month_no(token):
    """'Feb', 'February' -> 2 (the calendar page abbreviates the second month of a meeting that crosses one)."""
    for i, name in enumerate(MONTHS):
        if token.strip().lower()[:3] == name.lower()[:3]:
            return i + 1
    return None


KIND = {"Meeting": "meeting", "(unscheduled)": "unscheduled", "(notation vote)": "notation vote",
        "Conference Call": "unscheduled"}


def meetings_from_history(html, y):
    """(year, month label, days, tail, end month) from each meeting heading: 'March 14-15 Meeting',
    'Jan/Feb 31-1 Meeting', 'April/May 30-1 Meeting', 'October 4 (unscheduled)', '... Conference Call'."""
    out = []
    for m, d1, d2, tail in re.findall(r"panel-heading[^>]*>\s*([A-Za-z/]+)\s+(\d{1,2})(?:\s*-\s*(\d{1,2}))?\s+"
                                      r"(Meeting|\(unscheduled\)|\(notation vote\)|Conference Call)", html):
        ms = [month_no(x) for x in m.split("/")]
        if None in ms:
            continue
        end = ms[-1] if len(ms) > 1 and d2 and int(d2) < int(d1) else ms[0]
        out.append((y, m, f"{d1}-{d2}" if d2 else d1, tail, end))
    return sorted(set(out), key=lambda x: (x[4], int(x[2].split("-")[-1])))


def fomc(s):
    rows = []
    cal = get(s, "https://www.federalreserve.gov/monetarypolicy/fomccalendars.htm")
    os.makedirs(os.path.join(DM, "fomc_pages"), exist_ok=True)
    with open(os.path.join(DM, "fomc_pages", "fomccalendars.htm"), "w", encoding="utf-8") as f:
        f.write(cal.text)
    seen_years = set()
    for y, m, d in meetings_from_calendar(cal.text):
        sep = "*" in d
        kind = "notation vote" if "notation" in d.lower() else "unscheduled" if "unscheduled" in d.lower() else "meeting"
        days = re.sub(r"[^0-9\-]", "", d.split("(")[0])
        ms = [month_no(x) for x in m.split("/")]
        if not days or None in ms:
            continue
        last = int(days.split("-")[-1])
        # 'Jan/Feb' '31-1' ends in the second month; a one-month label ends in its month
        mon = ms[-1] if len(ms) > 1 and last < int(days.split("-")[0]) else ms[0]
        rows.append({"year": y, "month": m, "days": days, "last_day": date(y, mon, last).isoformat(),
                     "sep": sep, "kind": kind, "unscheduled": kind != "meeting", "source": "fomccalendars.htm"})
        seen_years.add(y)
    for y in range(2014, 2030):
        if y in seen_years:
            continue
        r = get(s, f"https://www.federalreserve.gov/monetarypolicy/fomchistorical{y}.htm")
        if r.status_code != 200:
            continue
        with open(os.path.join(DM, "fomc_pages", f"fomchistorical{y}.htm"), "w", encoding="utf-8") as f:
            f.write(r.text)
        for _, m, d, tail, mon in meetings_from_history(r.text, y):
            last = int(d.split("-")[-1])
            rows.append({"year": y, "month": m, "days": d, "last_day": date(y, mon, last).isoformat(),
                         "sep": None, "kind": KIND[tail], "unscheduled": tail != "Meeting",
                         "source": f"fomchistorical{y}.htm"})
        time.sleep(1)
    rows.sort(key=lambda r: r["last_day"])
    with open(os.path.join(DM, "fomc_meetings.json"), "w", encoding="utf-8") as f:
        json.dump(rows, f, indent=1)
    by = {}
    for r in rows:
        by.setdefault(r["year"], []).append(r)
    print("FOMC meetings: " + "  ".join(f"{y}: {sum(1 for x in v if x['kind'] == 'meeting')}+"
                                        f"{sum(1 for x in v if x['kind'] == 'unscheduled')}u+"
                                        f"{sum(1 for x in v if x['kind'] == 'notation vote')}n"
                                        for y, v in sorted(by.items())))


RELEASES = {"cpi": 10, "employment": 50}      # ALFRED release ids: Consumer Price Index; Employment Situation (payrolls)


def releases(port):
    """Every date each release was published, from ALFRED's release-dates text (free, no key; BLS's own schedule
    answers 403 through Psiphon). -> research/data/rd_dm/releases/{name}.txt (as served) and releases.json
    {name: [dates]}, the dates from 2014."""
    s = requests.Session()                    # requests' own User-Agent, as FRED
    s.trust_env = False
    s.proxies = {"http": f"http://127.0.0.1:{port}", "https": f"http://127.0.0.1:{port}"}
    os.makedirs(os.path.join(DM, "releases"), exist_ok=True)
    out = {}
    for name, rid in RELEASES.items():
        r = get(s, f"https://alfred.stlouisfed.org/release/downloaddates?rid={rid}&ff=txt")
        with open(os.path.join(DM, "releases", f"{name}.txt"), "w", encoding="utf-8") as f:
            f.write(r.text)
        lines = r.text.splitlines()
        start = max(i for i, l in enumerate(lines) if l.strip().startswith("Release Dates") or l.strip() == "Date") \
            if any(l.strip().startswith("Release Dates") or l.strip() == "Date" for l in lines) else 0
        dates = sorted({l.strip() for l in lines[start:] if re.fullmatch(r"\d{4}-\d{2}-\d{2}", l.strip())})
        out[name] = [d for d in dates if d >= "2014-01-01"]
        print(f"ALFRED {name} (rid {rid}): HTTP {r.status_code}, {len(dates)} dates, {dates[0] if dates else '-'} to "
              f"{dates[-1] if dates else '-'}; from 2014: {len(out[name])}")
        time.sleep(1)
    with open(os.path.join(DM, "releases.json"), "w", encoding="utf-8") as f:
        json.dump(out, f, indent=1)


def bls(s):
    for url in ("https://www.bls.gov/schedule/news_release/cpi.htm", "https://www.bls.gov/bls/news-release/cpi.htm"):
        r = get(s, url)
        print(f"BLS {url}: HTTP {r.status_code}, {len(r.content)} bytes")


if __name__ == "__main__":
    s = session(int(sys.argv[1]))
    only = sys.argv[2] if len(sys.argv) > 2 else None          # 'fomc' reruns the meeting dates alone
    if only in (None, "fred"):
        fred(int(sys.argv[1]))
    if only in (None, "fomc"):
        fomc(s)
    if only in (None, "releases"):
        releases(int(sys.argv[1]))
    if only in (None, "bls"):
        bls(s)
