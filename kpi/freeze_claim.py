"""The claims register's checks, and the one tool that re-freezes it (SP_D_HANDOFF.md 125.4 #3, 128.15).

`kpi/claims_register.json` holds the printed claims that carry a research verdict: the line a reader sees, the
renderer function that prints it, the constants behind its figure, R&D's evidence and its verdict. The prose and the
measurements stay in RD_DATA_MAP.md section 9 (R&D's, on `rd-orderflow`); each entry points to its subsection.

What main can check, and the KPI does (`kpi_coherence`, tests 90-94):
  - a renderer function's source is the one frozen when its verdict was given (sha256 of its text, found by `ast`);
  - each constant, imported from its module, still has the value the verdict was given on;
  - the printed words are still in the renderer function;
  - the entry is whole, and a `changed` line is either corrected or marked open for the owner.
What it cannot: the evidence scripts and data live on `rd-orderflow` and research data is never pushed, so the
register keeps R&D's commit and the data's sha256 as recorded metadata. Re-verifying is R&D's: it runs the script at
that commit.

A source that changed after its verdict FAILS the KPI until R&D re-verifies and the entry is re-frozen:

    python kpi/freeze_claim.py <id> --note "why"        (or --all)

The tool rewrites only `sha256` of each renderer and `value` of each constant, and the `frozen_on` date and log. It
never writes a verdict, a verdict date or the evidence: those are edited by hand, by whoever holds the verdict.
Add `--dry` to see what would change.
"""

import ast
import hashlib
import importlib
import io
import json
import os
import re
import sys
from datetime import date

KPI_DIR = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(KPI_DIR)
SRC = os.path.join(ROOT, "src")
REGISTER_PATH = os.path.join(KPI_DIR, "claims_register.json")
HANDOFF = os.path.join(ROOT, "SP_D_HANDOFF.md")

VERDICTS = ("holds", "changed", "no evidence")
STATUSES = ("closed", "open")
FIELDS = ("id", "surface", "printed", "map_ref", "verdict", "verdict_note", "verdict_date", "verdict_by", "status",
          "evidence", "renderers", "frozen_on")
SHA256 = re.compile(r"^[0-9a-f]{64}$")
COMMIT = re.compile(r"^[0-9a-f]{7,40}$")


def local_now():
    if SRC not in sys.path:
        sys.path.insert(0, SRC)
    from timeutil import local_now as now
    return now()


def load(path=REGISTER_PATH):
    with io.open(path, encoding="utf-8") as f:
        return json.load(f)


def save(register, path=REGISTER_PATH):
    with io.open(path, "w", encoding="utf-8", newline="\n") as f:
        json.dump(register, f, indent=2, ensure_ascii=False)
        f.write("\n")


def function_source(path, qualname):
    """The text of one function, as `ast` finds it (decorators included): line endings unified and trailing blanks
    cut, so a checkout's line endings never change it. Raises LookupError when it is not found exactly once."""
    with io.open(os.path.join(ROOT, path), encoding="utf-8") as f:          # universal newlines: CRLF reads as LF
        text = f.read()
    tree, parts, found = ast.parse(text), qualname.split("."), []

    def walk(body, rest):
        for node in body:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and node.name == rest[0]:
                if len(rest) == 1:
                    found.append(node)
                else:
                    walk(node.body, rest[1:])

    walk(tree.body, parts)
    if len(found) != 1:
        raise LookupError(f"{path}: {qualname} found {len(found)} times")
    node = found[0]
    start = min([node.lineno] + [d.lineno for d in node.decorator_list])
    return "\n".join(line.rstrip() for line in text.split("\n")[start - 1:node.end_lineno])


def function_hash(path, qualname):
    return hashlib.sha256(function_source(path, qualname).encode("utf-8")).hexdigest()


def normalise(value):
    """A constant as the register stores it: JSON's view of it (tuples are lists, sets are sorted lists)."""
    return json.loads(json.dumps(value, default=lambda o: sorted(o) if isinstance(o, (set, frozenset)) else repr(o)))


def constant_value(module, name):
    if SRC not in sys.path:
        sys.path.insert(0, SRC)
    return normalise(getattr(importlib.import_module(module), name))


def _label(claim, extra=""):
    return f"claim '{claim.get('id')}' (verdict {claim.get('verdict_date')}){extra}"


def problems_retired(register, handoff=HANDOFF):
    """A retired claim is kept for the record: its words are printed no more, and it names the decision."""
    out, live = [], {c.get("id") for c in register.get("claims", [])}
    with io.open(handoff, encoding="utf-8") as f:
        headings = f.read()
    for claim in register.get("retired", []):
        if claim.get("id") in live:
            out.append(_label(claim, ": both retired and live"))
        ref = str(claim.get("retired_in"))
        if not (claim.get("retired_on") and re.search(r"^#+ " + re.escape(ref) + r"(?=[ .])", headings, re.M)):
            out.append(_label(claim, ": retired without a date or the section that decided it"))
        for r in claim.get("renderers", []):
            try:
                source = function_source(r["file"], r["function"])
            except (LookupError, OSError):
                continue                                                # the renderer is gone with its words
            for words in r.get("contains", []):
                if words in source:
                    out.append(_label(claim, f": retired, but {r['file']}::{r['function']} still prints {words!r}"))
    return out


def problems_shape(register, handoff=HANDOFF):
    """The entry is whole; its verdict is one of three; a changed line is corrected or open for the owner."""
    out, seen = [], set()
    with io.open(handoff, encoding="utf-8") as f:
        headings = f.read()

    def section(ref):
        return re.search(r"^#+ " + re.escape(str(ref)) + r"(?=[ .])", headings, re.M) is not None

    for claim in register.get("claims", []):
        missing = [k for k in FIELDS if k not in claim]
        if missing:
            out.append(_label(claim, f": fields missing {missing}"))
            continue
        if claim["id"] in seen:
            out.append(_label(claim, ": id repeated"))
        seen.add(claim["id"])
        if claim["verdict"] not in VERDICTS:
            out.append(_label(claim, f": verdict {claim['verdict']!r} is not one of {VERDICTS}"))
        if claim["status"] not in STATUSES:
            out.append(_label(claim, f": status {claim['status']!r} is not one of {STATUSES}"))
        try:
            if date.fromisoformat(claim["frozen_on"]) < date.fromisoformat(claim["verdict_date"]):
                out.append(_label(claim, ": frozen before its verdict"))
        except ValueError:
            out.append(_label(claim, ": verdict_date or frozen_on is not a date"))
        if not claim["renderers"]:
            out.append(_label(claim, ": no renderer named"))
        for r in claim["renderers"]:
            if not (r.get("file") and r.get("function") and r.get("contains") and SHA256.match(r.get("sha256", ""))):
                out.append(_label(claim, f": renderer {r.get('function')} lacks file, function, contains or sha256"))
        for c in claim.get("constants", []):
            if not (c.get("module") and c.get("name") and "value" in c):
                out.append(_label(claim, f": constant {c.get('name')} lacks module, name or value"))
        ev = claim["evidence"]
        if not (ev.get("scripts") and all(COMMIT.match(s.get("commit", "")) and s.get("path") for s in ev["scripts"])):
            out.append(_label(claim, ": evidence names no script with its commit on rd-orderflow"))
        if not all(SHA256.match(d.get("sha256", "")) and d.get("path") for d in ev.get("data", [])):
            out.append(_label(claim, ": a data file lacks its path or sha256"))
        # an open line is held for the owner and says where; a changed line is corrected or open, never neither
        if claim["status"] == "open" and not section(claim.get("open_ref", "")):
            out.append(_label(claim, f": open, but open_ref {claim.get('open_ref')!r} is no section of SP_D_HANDOFF.md"))
        if claim["verdict"] == "changed" and claim["status"] != "open":
            refs = claim.get("corrected_in") or []
            if not refs or not all(section(r) for r in refs):
                out.append(_label(claim, ": changed, neither corrected (corrected_in a section of SP_D_HANDOFF.md) "
                                         "nor open for the owner"))
    return out


def problems_frozen(register):
    """Each renderer function is the text frozen at the verdict."""
    out = []
    for claim in register.get("claims", []):
        for r in claim.get("renderers", []):
            try:
                now = function_hash(r["file"], r["function"])
            except (LookupError, OSError, SyntaxError) as e:
                out.append(_label(claim, f": {r.get('file')}::{r.get('function')} cannot be read ({e})"))
                continue
            if now != r.get("sha256"):
                out.append(_label(claim, f": {r['file']}::{r['function']} changed after the verdict of "
                                         f"{claim['verdict_date']}: R&D re-verifies, then `python kpi/freeze_claim.py "
                                         f"{claim['id']} --note ...`"))
    return out


def problems_constants(register):
    """Each constant, imported, has the value the verdict was given on."""
    out = []
    for claim in register.get("claims", []):
        for c in claim.get("constants", []):
            try:
                now = constant_value(c["module"], c["name"])
            except Exception as e:                                           # an import that fails is a failure
                out.append(_label(claim, f": {c['module']}.{c['name']} cannot be read ({e})"))
                continue
            if now != c["value"]:
                out.append(_label(claim, f": {c['module']}.{c['name']} is {now!r}, the verdict was given on "
                                         f"{c['value']!r}"))
    return out


def problems_printed(register):
    """The printed words are still in the renderer function that prints them."""
    out = []
    for claim in register.get("claims", []):
        for r in claim.get("renderers", []):
            try:
                text = function_source(r["file"], r["function"])
            except (LookupError, OSError, SyntaxError) as e:
                out.append(_label(claim, f": {r.get('file')}::{r.get('function')} cannot be read ({e})"))
                continue
            for words in r.get("contains", []):
                if words not in text:
                    out.append(_label(claim, f": {r['file']}::{r['function']} no longer prints {words!r}"))
    return out


def open_claims(register):
    """The lines still printed whose verdict is held for the owner, each with the section that says so."""
    return [c for c in register.get("claims", []) if c.get("status") == "open"]


def freeze(register, ids, note, dry=False):
    """Refreeze the renderers' text and the constants' values of `ids` from the code as it is. Returns what changed.
    Writes nothing else: not a verdict, not a date of one, not the evidence."""
    changes = []
    for claim in register["claims"]:
        if claim["id"] not in ids:
            continue
        own = []
        for r in claim["renderers"]:
            source = function_source(r["file"], r["function"])
            for words in r["contains"]:
                if words not in source:
                    raise SystemExit(f"{claim['id']}: {r['function']} no longer prints {words!r}: change `contains` "
                                     "by hand once its words are agreed, then freeze")
            now = hashlib.sha256(source.encode("utf-8")).hexdigest()
            if now != r["sha256"]:
                own.append(f"{claim['id']}: {r['file']}::{r['function']} {r['sha256'][:10] or 'new'} -> {now[:10]}")
                r["sha256"] = now
        for c in claim.get("constants", []):
            now = constant_value(c["module"], c["name"])
            if now != c.get("value"):
                own.append(f"{claim['id']}: {c['module']}.{c['name']} {c.get('value')!r} -> {now!r}")
                c["value"] = now
        if own and not dry:
            claim["frozen_on"] = local_now().date().isoformat()          # a verdict's date is a Tehran day
            claim.setdefault("freeze_log", []).append({"on": claim["frozen_on"], "note": note})
        changes += own
    return changes


def main(argv):
    import argparse
    parser = argparse.ArgumentParser(description="Re-freeze a claim's renderers and constants (never a verdict).")
    parser.add_argument("ids", nargs="*", help="claim ids")
    parser.add_argument("--all", action="store_true")
    parser.add_argument("--dry", action="store_true", help="show what would change, write nothing")
    parser.add_argument("--note", default="", help="why it is re-frozen (required unless --dry)")
    args = parser.parse_args(argv)
    register = load()
    known = [c["id"] for c in register["claims"]]
    ids = known if args.all else args.ids
    if not ids or any(i not in known for i in ids):
        print("ids:", ", ".join(known))
        return 2
    if not args.dry and not args.note:
        print('--note "why this is re-frozen" is required (or --dry)')
        return 2
    changes = freeze(register, ids, args.note, args.dry)
    print("\n".join(changes) or "nothing changed")
    if changes and not args.dry:
        save(register)
        print("written: kpi/claims_register.json (verdicts untouched: edit them by hand if R&D changed one)")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
