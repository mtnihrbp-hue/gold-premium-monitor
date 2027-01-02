"""KPI - cross-cutting coherence.

Every other KPI file checks one module or one surface against the market. This one
checks modules and surfaces **against each other**, because that is where this
project's defects actually live.

The case that produced this file: on 2026-09-21 `Deep discount` meant 3.29% in UPDATE
and 3.70% in ANALYZE and the push. Each surface was correct on its own, each had
passing KPIs, and the contradiction existed only in the space between them. It was
caught by a human reading three production messages side by side. Nothing in a suite
of 25 files landed on it, and nothing would have, because an assertion that spans two
modules has to be written on purpose.

Auditing for that one defect then turned up three more of the same shape, all older,
and this file was written before any of them were fixed:

    valuation_state was CHEAP on 364 of 364 rows (fixed threshold) while the
    percentile band stored in the same row read EXPENSIVE on 54 of 134
    -- closed in SP-C.15, both now come from one classifier

    caluclator/valuation.py read config keys `buy_premium` / `sell_premium`,
    which do not exist -- config.json defines `buy_premium_percent` /
    `sell_premium_percent` -- so it silently used its own defaults and the
    configured sell threshold of 3.0 had never been in effect
    -- closed in SP-C.15

    valuation_context_json is computed and persisted on every run and nothing
    in src/ reads it
    -- still registered, now as a deliberate audit record

Two of the three closed on the first change made after this file existed, and closing
them failed the suite until their register entries were retired. That is the intended
behaviour, not a nuisance: see below.

--------------------------------------------------------------------------------
The register
--------------------------------------------------------------------------------

Divergences that are known and accepted live in `ACCEPTED` below. They are not
silence: every entry names the two things that disagree, why the gap is tolerated,
and the document that records it, and `test_30` onwards enforce all three.

Critically, an entry whose divergence has been **fixed** makes this file fail. A
register that can quietly go stale is a second copy of the problem it exists to
prevent -- which is exactly how `PROJECT_MEMORY.md` came to record
`valuation_state read CHEAP on every reading` as resolved on 2026-09-15 while
production kept writing CHEAP every hour.
"""

import inspect
import json
import os
import re
import sys
import unittest
from datetime import datetime, timedelta
from pathlib import Path

os.environ.setdefault("DATABASE_URL", "sqlite:///:memory:")   # test_111 opens an in-memory database; run_all sets the same
SRC_DIR = os.path.join(os.path.dirname(__file__), "..", "src")
sys.path.insert(0, SRC_DIR)

REPO = Path(__file__).resolve().parent.parent
SRC = REPO / "src"

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

import database.connection as db_conn

_TEST_ENGINE = create_engine("sqlite:///:memory:", echo=False)
_TestSessionLocal = sessionmaker(
    autocommit=False, autoflush=False, bind=_TEST_ENGINE, expire_on_commit=False
)


def _test_get_session():
    return _TestSessionLocal()


db_conn.get_session = _test_get_session

from database.models import Base, MarketSnapshot, PlatformPrice
Base.metadata.create_all(bind=_TEST_ENGINE)

from analysis import analyze_report as ar
from analysis import bubble_position as bp
from analysis import push_trigger as pt
from caluclator.valuation import classify_valuation

NOW = datetime(2026, 9, 21, 12, 0, 0)
FAIR = 240_000_000

# The shape of the real record, 2026-09-21: 437 readings, every one a discount,
# sizes from 0.83% to 5.40%, median 3.12%. Classifiers are exercised against this
# rather than against a tidy synthetic spread, because a classifier that looks
# healthy on a uniform sample and collapses on the real one is the exact failure
# this project has shipped four times.
PRODUCTION_SHAPE = [0.83, 1.20, 1.55, 1.90, 2.10, 2.35, 2.50, 2.68, 2.80, 2.95,
                    3.05, 3.12, 3.20, 3.30, 3.42, 3.55, 3.64, 3.70, 3.85, 4.00,
                    4.20, 4.45, 4.70, 4.90, 5.05, 5.40]

# The same market on the *stored* basis: premium_percent is computed from the single
# cheapest gram platform (until 2026-12-11 of every platform, as these rows were), so it runs deeper -- -8.19% to -1.52% across all 438 rows. It is
# a separate constant because the decision leg ranks the stored column while
# every displayed figure comes from the trimmed basis, and feeding a classifier the
# wrong one of the two is itself the divergence this file is about.
#
# Note where the -1.5 buy threshold falls against that range: outside it. Zero of 438
# readings are shallower. The boundary has never been crossed.
STORED_PREMIUM_SHAPE = [-1.52, -1.70, -1.95, -2.20, -2.48, -2.75, -3.00, -3.28,
                        -3.55, -3.80, -4.10, -4.40, -4.75, -5.10, -5.50, -6.00,
                        -6.55, -7.10, -7.60, -8.19]


# ---------------------------------------------------------------------------
# The register of accepted divergences
# ---------------------------------------------------------------------------

ACCEPTED = {
    "valuation_context_unwired": {
        "what": "market_states.valuation_context_json is written every run and "
                "read by nothing in src/",
        "why": "Deliberately an audit record rather than an input. It captures what "
               "the system knew when a decision was made so the scorecard can "
               "attribute an outcome later; a consumer inside src/ would make the "
               "decision depend on its own audit trail.",
        "doc": ("SP_C_HANDOFF.md", "26.6"),
    },
    "structure_leg_fires_rarely": {
        "what": "market_states.structure_state is DISCOUNT_DOMINANT on 365 of 367 "
                "rows -- a rare-event detector rather than a classifier that "
                "separates the typical reading",
        "why": "Deliberately left alone. Measured over 440 snapshots, the three "
               "candidate replacements (platform spread, cheapest-to-median gap, "
               "breadth) all sit within one standard error of chance at z = -0.98, "
               "0.07 and 1.40, while the incumbent separates at z = -2.04 on the "
               "seven days it does fire. Replacing a leg of the decision matrix "
               "with a measured non-signal would be worse than leaving a rare one "
               "in place. Review when the non-DISCOUNT_DOMINANT count reaches 30.",
        "doc": ("SP_C_HANDOFF.md", "28.1"),
    },
    "news_llm_path_never_ran": {
        "what": "news_events.classification_method is KEYWORD on all 1441 rows; "
                "the LLM classification path has never executed",
        "why": "The keyword rules were repaired in SP-C.16 and now abstain honestly "
               "rather than mislabel. Whether an LLM layer is wired at all is a "
               "product decision with a cost attached, and "
               "skills/llm-news-intelligence.md forbids it acquiring any "
               "calculation or decision authority regardless.",
        "doc": ("SP_C_HANDOFF.md", "27.5"),
    },
    "displayed_gap_vs_stored_premium": {
        "what": "the discount shown to a reader (WallGold's price alone) against "
                "market_snapshots.premium_percent (the single cheapest gram platform)",
        "why": "Deliberate and long-standing. Changing the stored column "
               "invalidates 177 analysis snapshots and 525 outcome evaluations, "
               "so it is its own phase with its own backfill.",
        "doc": ("SP_C_HANDOFF.md", "15.1"),
    },
    "threshold_pool_vs_ranking_pool": {
        "what": "the deep-discount level is drawn from the settled non-user pool; "
                "`Bigger than X%` ranks against the scheduled-preferred pool",
        "why": "Ranking and thresholding answer different questions and only the "
               "threshold is acted on. Unifying would drop the agreed scheduled "
               "gate or cut ANALYZE's episode sample from 265 readings to 99.",
        "doc": ("SP_C_HANDOFF.md", "24.4"),
    },
}


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------

def _seed(readings):
    session = _test_get_session()
    session.query(PlatformPrice).delete()
    session.query(MarketSnapshot).delete()
    for timestamp, mode, size in readings:
        basis = FAIR * (1 - size / 100.0)
        snapshot = MarketSnapshot(
            timestamp=timestamp, world_gold_usd=4300.0, usd_irr=230_000.0,
            fair_price=FAIR, premium_percent=-size, collection_mode=mode,
        )
        session.add(snapshot)
        session.flush()
        for index, name in enumerate(("WallGold", "B", "C", "D")):
            price = basis if index < 3 else basis * 1.05
            session.add(PlatformPrice(snapshot_id=snapshot.id, platform_name=name,
                                      timestamp=timestamp, price_irr=price))
    session.commit()
    session.close()


def _hourly(sizes, start=None, mode="scheduled"):
    base = start or (NOW - timedelta(hours=len(sizes) + 14))
    return [(base + timedelta(hours=i), mode, v) for i, v in enumerate(sizes)]


def _python_files(*subdirs):
    roots = [SRC / d for d in subdirs] if subdirs else [SRC]
    for root in roots:
        for path in root.rglob("*.py"):
            if "tests" in path.parts:
                continue
            yield path


def _read(path):
    return path.read_text(encoding="utf-8", errors="replace")


def _code(path):
    """The file with comments and string literals removed.

    Scanning raw text for a symbol counts the prose that discusses it. The first
    version of `test_25` reported `valuation_context_json` as wired because a
    docstring in `caluclator/valuation.py` explains why it is not -- a test passing
    for the exact reason it exists to catch. This file is about assertions that span
    modules; an assertion that cannot tell code from a comment spans nothing.
    """
    import io as _io
    import tokenize as _tokenize

    source = _read(path)
    kept = []
    try:
        for token in _tokenize.generate_tokens(_io.StringIO(source).readline):
            if token.type in (_tokenize.COMMENT, _tokenize.STRING):
                continue
            kept.append(token.string)
    except (_tokenize.TokenError, IndentationError, SyntaxError):
        return source
    return "\n".join(kept)


def _calls_and_rebinds(source):
    """The functions a file calls, and the names it rebinds: assignment targets
    (each element of a tuple assignment too) and the targets of `patch(...)`.

    Read from the syntax tree, not the text. `test_27` matched text against
    `_code`, whose tokens are joined by newlines, so `get_invi_price(` never
    matched and the test could not fail (SP_D_HANDOFF.md 37.8).
    """
    import ast as _ast

    calls, rebinds = set(), set()
    for node in _ast.walk(_ast.parse(source)):
        if isinstance(node, _ast.Call):
            func = node.func
            name = func.attr if isinstance(func, _ast.Attribute) else getattr(func, "id", "")
            calls.add(name)
            if name == "patch" and node.args and isinstance(node.args[0], _ast.Constant):
                rebinds.add(str(node.args[0].value))
        elif isinstance(node, _ast.Assign):
            for target in node.targets:
                for element in (target.elts if isinstance(target, _ast.Tuple) else [target]):
                    rebinds.add(_ast.unparse(element))
    return calls, rebinds


def _config():
    return json.loads((REPO / "config" / "config.json").read_text(encoding="utf-8"))


class KPICoherence(unittest.TestCase):

    # -- 1. one concept, one definition ---------------------------------------

    def test_01_the_deep_level_has_one_definition(self):
        """UPDATE, ANALYZE and the push must not each own a rank. They did, and the
        same two words carried 3.29% and 3.70% on 2026-09-21."""
        self.assertEqual(ar.DEEP_ZONE_PERCENTILE, bp.DEEP_DISCOUNT_PERCENTILE)
        self.assertEqual(pt.FIRE_PERCENTILE, bp.DEEP_DISCOUNT_PERCENTILE)

    def test_02_equal_constants_are_not_enough_each_must_call_the_resolver(self):
        """Three constants that agree are three definitions that currently agree.
        Each surface has to reach the same function."""
        self.assertIn("deep_discount_threshold(reference_readings(",
                      inspect.getsource(bp.resolve_relative_valuation))
        self.assertIn("deep_discount_threshold(series)",
                      inspect.getsource(pt.resolve_push_thresholds))
        self.assertIn("deep_discount_threshold(series)",
                      inspect.getsource(ar.resolve_deep_zone))

    def test_03_the_three_surfaces_resolve_to_the_same_number(self):
        """The assertion that would have caught the defect. One dataset, three
        surfaces, one value."""
        _seed(_hourly(PRODUCTION_SHAPE * 3))
        session = _test_get_session()
        end = ar.to_utc(datetime.combine(ar.local_date(NOW), datetime.min.time()))
        pool = bp.reference_readings(
            bp.basis_series(session, end - timedelta(days=30), NOW), end)

        shared = bp.deep_discount_threshold(pool)
        zone = ar.resolve_deep_zone(session, current_gap=-3.0, now=NOW).threshold
        fire = pt.resolve_push_thresholds(session, now=NOW).fire_at

        self.assertIsNotNone(shared)
        self.assertAlmostEqual(shared, zone, places=9)
        self.assertAlmostEqual(shared, fire, places=9)

    def test_04_update_prints_the_number_the_push_acts_on(self):
        """The rule this file exists to enforce: the number a reader is shown is the
        number the system acts on."""
        _seed(_hourly(PRODUCTION_SHAPE * 3))
        session = _test_get_session()
        valuation = bp.resolve_relative_valuation(
            session,
            markets={n: {"price": FAIR * 0.97, "status": "OK"} for n in ("WallGold", "B", "C")},
            fair_price=FAIR, now=NOW)
        fire = pt.resolve_push_thresholds(session, now=NOW).fire_at
        self.assertEqual(valuation.status, "OK")
        self.assertAlmostEqual(valuation.deep_at, fire, places=9)

    def test_05_no_module_keeps_its_own_copy_of_a_shared_formula(self):
        """`analyze_report._percentile` was a byte-identical copy of
        `bubble_position._value_at_percentile`. One concept, two definitions, is the
        shape every disagreement in this system has started as."""
        idiom = re.compile(r"int\(\s*percentile\s*/\s*100")
        owners = []
        for path in _python_files("analysis", "caluclator", "alerts"):
            body = _read(path)
            for match in re.finditer(r"^def (\w+)\(.*?(?=^def |\Z)",
                                     body, re.S | re.M):
                if idiom.search(match.group(0)):
                    owners.append(f"{path.stem}.{match.group(1)}")
        self.assertEqual(sorted(owners), ["bubble_position._value_at_percentile"],
                         f"the percentile formula is defined in more than one "
                         f"place: {owners}")

    # -- 2. configuration actually reaching the code --------------------------

    def test_10_every_threshold_key_the_code_reads_exists_in_config(self):
        """A key that does not exist falls back to a hardcoded default in silence.
        `caluclator/valuation.py` reads `sell_premium`, config defines
        `sell_premium_percent`, and the configured 3.0 has never been in effect --
        editing config.json does nothing to it."""
        # Scoped to caluclator/, which is where the dict genuinely is
        # config["thresholds"]. analysis/regime.py also calls `thresholds.get`, but
        # on its own calibrated stress dict -- a different object with different
        # keys, and counting it here would be a false positive.
        configured = set(_config().get("thresholds", {}))
        pattern = re.compile(r"thresholds\.get\(\s*[\"'](\w+)[\"']")
        missing = {}
        for path in _python_files("caluclator"):
            for key in pattern.findall(_code(path)):
                if key not in configured:
                    missing.setdefault(path.name, set()).add(key)

        self.assertEqual({k: sorted(v) for k, v in missing.items()}, {},
                         "a module reads a threshold key config does not define")

    def test_11_the_configured_bounds_actually_reach_the_classifier(self):
        """Not enough that the keys exist -- the values must change the answer.
        `sell_premium_percent` was 3.0 in config and 2.0 in effect for months,
        because the lookup missed and fell through to a hardcoded default."""
        thresholds = _config()["thresholds"]
        sell_at = thresholds["sell_premium_percent"]
        kw = dict(cheap_rank=40, expensive_rank=80,
                  buy_at=thresholds["buy_premium_percent"])
        self.assertEqual(
            classify_valuation(95, sell_at, sell_at=sell_at, **kw), "EXPENSIVE")
        self.assertEqual(
            classify_valuation(95, sell_at - 0.01, sell_at=sell_at, **kw), "FAIR",
            "the configured sell threshold does not bind")

    # -- 3. two classifiers of one concept ------------------------------------

    def test_12_the_valuation_leg_is_not_a_constant(self):
        """The repo's own rule, made executable. This column read CHEAP on 364 of
        364 rows because its threshold sat 0.02 pp outside the observed range of
        438 readings, and no test noticed for months."""
        thresholds = _config()["thresholds"]
        ordered = sorted(STORED_PREMIUM_SHAPE)
        states = {
            classify_valuation(
                bp._percentile_of(value, ordered), value,
                cheap_rank=bp.CHEAP_PERCENTILE,
                expensive_rank=bp.EXPENSIVE_PERCENTILE,
                buy_at=thresholds["buy_premium_percent"],
                sell_at=thresholds["sell_premium_percent"])
            for value in ordered
        }
        self.assertGreater(len(states), 1,
                           "the valuation leg is a constant over the real record")
        self.assertIn("CHEAP", states)
        self.assertIn("FAIR", states)

    def test_13_a_discount_is_never_labelled_expensive(self):
        """EXPENSIVE asserts the market is above fair value, and the conflict matrix
        turns EXPENSIVE + WEAKENING into SELL. On rank alone this engine would have
        issued SELL on a market trading 1.5% below fair value."""
        thresholds = _config()["thresholds"]
        ordered = sorted(STORED_PREMIUM_SHAPE)
        for value in ordered:
            state = classify_valuation(
                bp._percentile_of(value, ordered), value,
                cheap_rank=bp.CHEAP_PERCENTILE,
                expensive_rank=bp.EXPENSIVE_PERCENTILE,
                buy_at=thresholds["buy_premium_percent"],
                sell_at=thresholds["sell_premium_percent"])
            if value < 0:
                self.assertNotEqual(state, "EXPENSIVE", f"{value} is a discount")

    def test_14_one_reading_cannot_carry_two_valuations(self):
        """`valuation_state` and the band in `valuation_context_json` labelled the
        same row and disagreed on 114 of 134 -- CHEAP in the column, EXPENSIVE in
        the JSON, the same moment. Both now come from one function."""
        self.assertIn("classify_valuation(",
                      inspect.getsource(bp._classify_band),
                      "the band must delegate, not classify")
        self.assertIn("classify_valuation(",
                      inspect.getsource(bp.resolve_decision_valuation),
                      "the decision leg must delegate, not classify")
        self.assertNotIn("evaluate_valuation",
                         _read(SRC / "caluclator" / "signal_state.py"),
                         "the fixed-threshold classifier is back in the pipeline")

    def test_15_the_valuation_leg_abstains_rather_than_guessing(self):
        """There is deliberately no fixed-threshold fallback. A fallback that always
        answers is how this leg became a constant."""
        _seed(_hourly([2.0, 2.5, 3.0]))
        result = bp.resolve_decision_valuation(
            _test_get_session(), -3.0, _config()["thresholds"], now=NOW)
        self.assertEqual(result.state, "UNKNOWN")
        self.assertEqual(result.status, "INSUFFICIENT_DATA")
        from caluclator.conflict import evaluate_conflict
        self.assertEqual(
            evaluate_conflict("UNKNOWN", "IMPROVING", "DISCOUNT_DOMINANT")[1],
            "UNKNOWN", "an unknown valuation must abstain, not default to WAIT")

    def test_16_the_valuation_reference_is_settled_and_excludes_user_rows(self):
        """Same discipline as the deep-discount level. A reference containing today
        moves under the reading being measured, and the reader pressing Update must
        not move the level the decision engine is judged against."""
        source = inspect.getsource(bp.resolve_decision_valuation)
        self.assertIn("reference_readings(series, reference_end, stale)", source)
        self.assertIn("local_date(now)", source)

    def test_17_the_leg_and_the_reader_rank_on_their_own_basis(self):
        """The decision leg ranks the stored min-based premium against a window of
        stored min-based premiums. Ranking it against the trimmed-basis window every
        displayed figure uses would move it 0.55 pp on median with no market
        movement -- LESSONS_LEARNED section 8."""
        source = inspect.getsource(bp.resolve_decision_valuation)
        self.assertIn("stored_premium_series(", source)
        self.assertNotIn("basis_series(", source)

    def test_18_every_ranked_quantity_uses_the_settled_pool(self):
        """`resolve_bubble_position` ranked against a window that ran to `now`,
        counted the reader's own clicks, and read the machine clock -- the SP-C.5
        and SP-C.7 defects, fixed once in a sibling function and never back-ported.
        Nothing decided on it, but it fed the audit record that accompanies the
        decision, so the audit was ranked differently from the thing it audited."""
        for resolver in (bp.resolve_bubble_position, bp.resolve_decision_valuation):
            source = inspect.getsource(resolver)
            self.assertIn("reference_readings(", source,
                          f"{resolver.__name__} builds its own pool")
            self.assertIn("local_date(now)", source,
                          f"{resolver.__name__} does not settle its window")

    # -- 3b. one clock, one tolerance -----------------------------------------

    def test_19_nothing_reads_the_machine_clock(self):
        """Everything stored is UTC. `datetime.now()` returns the runner's local
        time, so a filter written against it is correct only while the runner
        happens to be UTC -- which every CI runner is, and this workstation is not.
        `kpi_pre_sp_c2.test_13` proved it: a two-hour lookback reached back five and
        a half hours here and passed in CI."""
        # any read of the machine clock: datetime.now(), and datetime.now passed uncalled, as a
        # dataclass default -- two SignalState and HistoricalQuery stamps did that until 2026-10-16
        # (SP_D_HANDOFF.md section 37.3). datetime.now(timezone.utc) is UTC and allowed.
        clock = re.compile(r"datetime\.now\b(?!\(\s*timezone\.utc\s*\))")
        offenders = []
        for path in _python_files():
            if clock.search(_code(path)):
                offenders.append(path.name)
        self.assertEqual(sorted(offenders), [],
                         "use datetime.utcnow(); see timeutil for local dates")

    def test_20_shared_tolerances_are_defined_once(self):
        """0.05 existed as UNCHANGED_DEADBAND_PP, INCONCLUSIVE_DEADBAND_PP and
        BUBBLE_MOVEMENT_DEADBAND_PP across four modules, and 0.5 as
        COMPARABLE_BAND_FRACTION in two. Four names for one idea is four
        definitions that happen to agree."""
        import ast
        owners = {}
        for path in _python_files():
            try:
                tree = ast.parse(_read(path))
            except SyntaxError:
                continue
            for node in tree.body:
                if not isinstance(node, ast.Assign):
                    continue
                if not isinstance(node.value, ast.Constant):
                    continue
                if not isinstance(node.value.value, (int, float)):
                    continue
                for target in node.targets:
                    if isinstance(target, ast.Name) and (
                            "DEADBAND" in target.id or "BAND_FRACTION" in target.id):
                        owners.setdefault(target.id, []).append(path.name)
        self.assertEqual(
            {k: sorted(v) for k, v in owners.items()},
            {"UNCHANGED_DEADBAND_PP": ["tolerances.py"],
             "COMPARABLE_BAND_FRACTION": ["tolerances.py"]},
            "a shared tolerance is defined outside tolerances.py")
        from tolerances import UNCHANGED_DEADBAND_PP, COMPARABLE_BAND_FRACTION
        import analysis.decision_scorecard as ds
        import update.baseline_resolver as br
        self.assertIs(ds.INCONCLUSIVE_DEADBAND_PP, UNCHANGED_DEADBAND_PP)
        self.assertIs(br.BUBBLE_MOVEMENT_DEADBAND_PP, UNCHANGED_DEADBAND_PP)
        self.assertIs(ar.COMPARABLE_BAND_FRACTION, COMPARABLE_BAND_FRACTION)
        self.assertIs(bp.COMPARABLE_BAND_FRACTION, COMPARABLE_BAND_FRACTION)

    # -- 4. a direction claim needs a direction -------------------------------

    def test_20_a_magnitude_never_carries_a_direction_claim(self):
        """`evaluate_push` compared abs(gap), so a premium would have alerted under
        the heading DEEP DISCOUNT. Latent only because all 437 readings on record are
        discounts -- the sample held no counterexample, so nothing could expose it."""
        thresholds = pt.PushThresholds(fire_at=3.7, rearm_at=3.2, band_pp=0.5,
                                       noise_pp=0.33, sample_size=200, status="OK")
        self.assertTrue(pt.evaluate_push(-4.5, thresholds, armed=True).should_fire)
        premium = pt.evaluate_push(+4.5, thresholds, armed=True)
        self.assertFalse(premium.should_fire)
        self.assertEqual(premium.reason, "NOT_A_DISCOUNT")

    def test_21_rearming_stays_sign_blind(self):
        """Fail-open. A gate held closed that then meets a premium must re-arm, or
        the market can return to a deep discount and find it still shut."""
        held = pt.evaluate_push(
            +4.5, pt.PushThresholds(fire_at=3.7, rearm_at=3.2, band_pp=0.5,
                                    noise_pp=0.33, sample_size=200, status="OK"),
            armed=False)
        self.assertTrue(held.armed_after)

    def test_22_a_threshold_compared_against_readings_is_never_rounded(self):
        """Gaps land on values like 8.999999999999996. Rounding the level to 9.0
        lifted it above its own source readings and a zone containing eight of them
        measured zero episodes."""
        base = datetime(2026, 9, 1)
        quiet = [(base + timedelta(hours=i), "scheduled", -2.0000000000000018)
                 for i in range(30)]
        deep = [(base + timedelta(hours=40 + i), "scheduled", -8.999999999999996)
                for i in range(8)]
        level = bp.deep_discount_threshold(quiet + deep)
        self.assertEqual(len([g for _, _, g in deep if abs(g) >= level]), 8)

    # -- 5. computed and persisted means consumed -----------------------------

    def test_25_a_persisted_analysis_artifact_has_a_consumer(self):
        """Built but not wired, nine times before this. A value computed on every run
        and read by nothing is a fix that was never applied."""
        writers = {"models.py", "repository.py", "main.py"}
        unwired = []
        for column in ("valuation_context_json",):
            # An attribute read or a key lookup, not a bare mention. The first
            # version of this test counted the prose in two docstrings that discuss
            # the column as consumers of it, and passed for the wrong reason.
            access = re.compile(rf"""\.{column}\b|\[\s*["']{column}["']\s*\]""")
            readers = [p.name for p in _python_files()
                       if access.search(_code(p)) and p.name not in writers]
            if not readers:
                unwired.append(column)
        expected = (["valuation_context_json"]
                    if "valuation_context_unwired" in ACCEPTED else [])
        self.assertEqual(unwired, expected,
                         "a persisted analysis artifact has no consumer")

    def test_26_the_structure_leg_is_a_rare_event_detector(self):
        """Registered, not fixed -- and the rare case must stay reachable.

        Across the whole discount range the leg returns one value, which is why it
        reads DISCOUNT_DOMINANT on 365 of 367 rows. That is not the same as useless:
        on the seven days it fires the other way the outcomes differ sharply
        (z = -2.04, against -0.98 / 0.07 / 1.40 for the three candidate
        replacements). Anyone simplifying this function must keep PREMIUM_DOMINANT
        and MIXED reachable.
        """
        if "structure_leg_fires_rarely" not in ACCEPTED:
            self.skipTest("entry retired")
        from caluclator.structure import evaluate_structure
        fair = 240_000_000

        def state(fractions):
            markets = {str(i): {"price": fair * (1 + f), "status": "OK"}
                       for i, f in enumerate(fractions)}
            return evaluate_structure(markets, fair)["state"]

        # Every discount, however deep, gives the same answer -- the constant.
        across = {state([-d / 100] * 5) for d in (0.8, 2.0, 3.5, 5.0, 8.0)}
        self.assertEqual(across, {"DISCOUNT_DOMINANT"},
                         "the leg now separates ordinary readings -- retire the "
                         "register entry and delete this test")

        # But the rare cases are still reachable, and they carry the signal.
        self.assertEqual(state([0.01] * 5), "PREMIUM_DOMINANT")
        self.assertEqual(state([-0.02, -0.02, 0.01, 0.01, 0.01]), "PREMIUM_DOMINANT")
        self.assertEqual(state([-0.02, -0.02, -0.02, 0.01, 0.01]), "DISCOUNT_DOMINANT")

    def test_27_no_kpi_reaches_the_live_network(self):
        """A KPI that fetches a live page is a network test wearing a unit test's
        name. It goes red when a site is slow, unreachable or geoblocked, and it
        cannot fail for the reason it was written -- a healthy network makes the
        error path unreachable.

        This has now happened twice in the same file. `kpi_pre_sp_c4.test_15` was
        de-networked earlier and carries a docstring about it; `test_13` beside it
        was still calling invi.ir and asserting status == "OK", and took the suite
        red mid-session. Both are substituted now.

        The rule: a KPI may name a collector entry point only if the same file also
        rebinds the transport it uses.

        Until 2026-10-16 this matched text that had no `name(` in it and passed on
        every file; it is read from the syntax tree now, and a sample offender below
        must be caught (SP_D_HANDOFF.md 37.8).
        """
        entry_points = {
            "get_invi_price": ("requests.get",),
            "get_world_gold_price": ("requests.get", "SOURCES"),
            "get_usd_sell_rate": ("subprocess.run",),
            "get_market_prices": ("COLLECTORS",),
            "fetch_feed": ("requests.get", "feedparser.parse"),
            "ceasefire_odds": ("requests.get",),
            "fetch_since": ("requests.get",),
        }

        def offenders_in(source):
            calls, rebinds = _calls_and_rebinds(source)
            found = []
            for symbol, transports in entry_points.items():
                if symbol in calls and not any(
                        name == t or name.endswith("." + t) for name in rebinds for t in transports):
                    found.append(symbol)
            return found

        self.assertEqual(offenders_in("import collector.invi as invi\ninvi.get_invi_price()\n"),
                         ["get_invi_price"], "the check cannot see an unsubstituted call")
        self.assertEqual(offenders_in("import collector.invi as invi\n"
                                      "invi.requests.get, x = fake, 1\ninvi.get_invi_price()\n"), [])
        offenders, checked = [], 0
        for path in sorted(REPO.glob("kpi/*.py")):
            found = offenders_in(_read(path))
            checked += bool(_calls_and_rebinds(_read(path))[0] & set(entry_points))
            offenders += [f"{path.name}:{symbol}" for symbol in found]
        self.assertGreater(checked, 0, "no KPI calls a collector: the check has nothing to read")
        self.assertEqual(offenders, [],
                         "a KPI calls a collector without substituting its transport")

    def test_28_the_second_platform_is_judged_by_the_valuation_classifier(self):
        """The confirmation check ranks the second-cheapest platform, and it must say
        "heavily discounted" by exactly the rule the valuation leg uses: the one
        classifier, the one percentile helper, the one settled non-user pool. A
        second copy of any of the three is how `Deep discount` came to mean two
        numbers (SP_C_HANDOFF.md sections 24 and 38)."""
        # `_code` keeps one token per line, so a call is matched as its tokens.
        body = _code(SRC / "analysis" / "confirmation.py")
        for shared in ("classify_valuation", "_percentile_of", "reference_readings"):
            self.assertIn(f"{shared}\n(", body, f"confirmation no longer calls {shared}")
        for name in ("classify_valuation", "_percentile_of", "reference_readings"):
            self.assertNotIn(f"def\n{name}", body, f"confirmation defines its own {name}")
        for constant in ("CHEAP_PERCENTILE", "MIN_OBSERVATIONS", "DEFAULT_WINDOW_DAYS"):
            self.assertNotIn(f"\n{constant}\n=\n", body,
                             f"confirmation restates {constant} instead of importing it")

    def test_29_every_signal_passes_through_confirmation(self):
        """A BUY/SELL candidate reaches the final decision only through the
        confirmation check, and a BUY reaches the reader only through its own
        message. The first live BUY (2026-09-29) was sent on one stale quote because
        nothing stood between the candidate and the alert (SP_C_HANDOFF.md 37)."""
        body = _code(SRC / "main.py")
        self.assertIn("_resolve_signal_confirmation\n(", body)
        self.assertIn("confirmation\n=\nconfirmation", body,
                      "main builds the decision without its confirmation")
        self.assertIn("_send_buy_signal\n(", body,
                      "a BUY no longer reaches the reader through its own message")

    def test_33_the_model_and_the_schema_agree_that_a_news_link_is_text(self):
        """news_events.url was VARCHAR(500) in the model, the target schema and
        production, and Google News and percent-encoded Persian links are longer: 45
        items failed to save in six runs on 2026-09-30, each item lost entirely.
        Production was widened by sql/neon_migration_news_url.sql. The model and the
        target schema must say the same, or a rebuild reintroduces the limit
        (SP_C_HANDOFF.md section 40)."""
        from sqlalchemy import Text
        from database.models import NewsEvent
        column = NewsEvent.__table__.c.url.type
        self.assertIsInstance(column, Text, "the model limits news_events.url again")
        self.assertIsNone(getattr(column, "length", None))

        schema = (REPO / "sql" / "neon_schema.sql").read_text(encoding="utf-8")
        block = schema[schema.index("CREATE TABLE IF NOT EXISTS news_events"):]
        block = block[:block.index(");")]
        self.assertRegex(block, r"\burl TEXT\b", "the target schema limits news_events.url again")

        migration = (REPO / "sql" / "neon_migration_news_url.sql").read_text(encoding="utf-8")
        self.assertIn("ALTER TABLE news_events ALTER COLUMN url TYPE TEXT", migration)

    def test_34_the_model_the_schema_and_the_migration_declare_one_candle_table(self):
        """market_daily_candles was created in production by
        sql/neon_migration_daily_candles.sql (SP_C_HANDOFF.md section 41.6). The model
        is what the code writes, the target schema is what a rebuild creates, and the
        migration is what production has. A column in one and not the others fails a
        write in production or disappears in a rebuild; an identity that differs lets
        the same trading day be stored twice."""
        from database.models import MarketDailyCandle
        table = MarketDailyCandle.__table__
        model_columns = {column.name for column in table.columns}
        identity = [c for c in table.constraints
                    if c.name == "uq_market_daily_candles_identity"]
        self.assertEqual(len(identity), 1, "the model lost its identity constraint")
        self.assertEqual([column.name for column in identity[0].columns],
                         ["source", "instrument", "trade_date"])

        sources = {
            "target schema": (REPO / "sql" / "neon_schema.sql").read_text(encoding="utf-8"),
            "migration": (REPO / "sql" / "neon_migration_daily_candles.sql").read_text(encoding="utf-8"),
        }
        for name, sql in sources.items():
            block = sql[sql.index("CREATE TABLE IF NOT EXISTS market_daily_candles"):]
            block = block[:block.index(");")]
            sql_columns = set(re.findall(r"^\s+([a-z_]+)\s+[A-Z]", block, re.MULTILINE))
            sql_columns.discard("CONSTRAINT")
            self.assertEqual(sql_columns, model_columns, f"the {name} and the model disagree")
            self.assertIn("CONSTRAINT uq_market_daily_candles_identity "
                          "UNIQUE (source, instrument, trade_date)", block,
                          f"the {name} has a different identity")

    def test_35_the_iran_node_table_is_one_table_and_its_role_only_inserts(self):
        """iran_node_readings was created in production by sql/neon_migration_iran_node.sql
        (SP_D_HANDOFF.md section 30). The node writes it through the role iran_node from a
        phone, so the role must be made by SQL and may only INSERT: a role made through
        Neon's API joins neon_superuser, which reads and writes every table."""
        from database.models import IranNodeReading
        model_columns = {column.name for column in IranNodeReading.__table__.columns}
        migration = (REPO / "sql" / "neon_migration_iran_node.sql").read_text(encoding="utf-8")
        sources = {"target schema": (REPO / "sql" / "neon_schema.sql").read_text(encoding="utf-8"),
                   "migration": migration}
        for name, sql in sources.items():
            block = sql[sql.index("CREATE TABLE IF NOT EXISTS iran_node_readings"):]
            block = block[:block.index(");")]
            sql_columns = set(re.findall(r"^\s+([a-z_]+)\s+[A-Z]", block, re.MULTILINE))
            self.assertEqual(sql_columns, model_columns, f"the {name} and the model disagree")
        self.assertIn("CREATE ROLE iran_node WITH LOGIN", migration)
        self.assertIn("GRANT INSERT ON iran_node_readings TO iran_node", migration)
        grants = re.findall(r"GRANT\s+(\w+)\s+ON\s+(?!SCHEMA|SEQUENCE)", migration)
        self.assertEqual(set(grants), {"INSERT"}, "the node's role may only insert")

    # -- 6. the register must stay honest -------------------------------------

    def test_36_no_hourly_reader_pulls_the_snapshots_json_it_does_not_read(self):
        """Neon's free plan suspended production on 2026-10-13 21:00 Tehran: 5.92 GB of outbound
        transfer against 5 GB a month (SP_D_HANDOFF.md section 34). Every hourly run read the last
        week's analysis snapshots whole -- six JSON documents a row -- to use an id, a timestamp, a
        regime or four prices: the outcome backfill twice over, the regime features up to 500 rows,
        the evidence package's outcome context. Each now loads only what it reads; the SQL they send
        must not name the documents."""
        from sqlalchemy import event
        from analysis import outcome_evaluator
        from database.models import AnalysisSnapshot
        from intelligence import features
        heavy = ("evidence_package_json", "features_json", "analysis_read_model_json",
                 "intelligence_result_json", "technical_state_json", "data_quality_json")
        session = _test_get_session()
        session.query(AnalysisSnapshot).delete()
        session.add(AnalysisSnapshot(analysis_timestamp=datetime.utcnow() - timedelta(hours=30),
                                     source_run_id="kpi-coherence-36", regime_state="NORMAL",
                                     xau_usd=4100, usd_irr=263000, rep_gold_price=262_000_000,
                                     premium_percent=-1.5, evidence_package_json={"big": "x" * 1000}))
        session.commit()
        session.close()
        sent = []
        listener = lambda conn, cursor, statement, params, context, many: sent.append(statement)
        event.listen(_TEST_ENGINE, "before_cursor_execute", listener)
        try:
            outcome_evaluator.backfill_outcome_evaluations(hours=168)
            features._build_regime_features("NORMAL", None, datetime.utcnow())
        finally:
            event.remove(_TEST_ENGINE, "before_cursor_execute", listener)
        reads = [s for s in sent if "FROM analysis_snapshots" in s]
        self.assertTrue(reads, "the readers ran against the snapshots")
        for statement in reads:
            for column in heavy:
                self.assertNotIn(column, statement, f"an hourly reader selects {column} again")
        from analysis import evidence_package
        self.assertIn('columns=("id", "analysis_timestamp")', inspect.getsource(evidence_package))
        session = _test_get_session()
        session.query(AnalysisSnapshot).delete()
        session.commit()
        session.close()

    def test_37_the_daily_candles_are_read_once_and_then_only_the_new_days(self):
        """The same week's second cut (SP_D_HANDOFF.md section 34): tgju's candles, about 26,000 rows
        a run, are kept between runs (persistence/candle_cache.py). Unchanged, a run reads none of
        them; a new day reads that day; a copy that disagrees is dropped and the instrument reread.
        Every read gives exactly what a direct read gives."""
        import tempfile
        from datetime import date as _date
        from sqlalchemy import event
        from database.models import MarketDailyCandle
        from persistence import candle_cache as cc
        from analysis import direction
        import main

        def add(day, close):
            s = _test_get_session()
            s.add(MarketDailyCandle(source="tgju", instrument="KPI37", trade_date=day, trade_date_jalali="",
                                    open=close, high=close + 1, low=close - 1, close=close, unit="IRR",
                                    source_quality="COMPLETE", collected_at=datetime(2026, 10, 15)))
            s.commit()
            s.close()

        def read():
            sent.clear()
            s = _test_get_session()
            try:
                return [(r.trade_date, r.open, r.high, r.low, r.close, r.source_quality)
                        for r in cc.candles(s, "tgju", "KPI37")]
            finally:
                s.close()

        def direct():
            os.environ.pop("CANDLE_CACHE_FILE", None)
            try:
                return read()
            finally:
                os.environ["CANDLE_CACHE_FILE"] = path

        for k in range(5):
            add(_date(2026, 10, 1) + timedelta(days=k), 100.0 + k)
        path = os.path.join(tempfile.mkdtemp(), "candle_cache.json")
        os.environ["CANDLE_CACHE_FILE"] = path
        sent = []
        listener = lambda conn, cursor, statement, params, context, many: sent.append(statement)
        event.listen(_TEST_ENGINE, "before_cursor_execute", listener)
        rows_read = lambda: [s for s in sent if "market_daily_candles.open" in s]
        try:
            first = read()
            self.assertEqual(first, direct())
            self.assertTrue(os.path.exists(path), "the copy is written")
            second = read()
            self.assertEqual(second, first)
            self.assertEqual(rows_read(), [], "an unchanged instrument reads no candle rows")
            add(_date(2026, 10, 6), 110.0)
            third = read()
            third_reads = rows_read()
            self.assertEqual(third, direct())
            self.assertEqual(len(third_reads), 1)
            self.assertIn("trade_date >", third_reads[0], "only the days after the copy's")
            s = _test_get_session()
            s.query(MarketDailyCandle).filter(MarketDailyCandle.instrument == "KPI37",
                                              MarketDailyCandle.trade_date == _date(2026, 10, 2)).delete()
            s.commit()
            s.close()
            fourth = read()
            self.assertEqual(fourth, direct(), "a copy that disagrees is dropped and the instrument reread")
        finally:
            event.remove(_TEST_ENGINE, "before_cursor_execute", listener)
            os.environ.pop("CANDLE_CACHE_FILE", None)
            s = _test_get_session()
            s.query(MarketDailyCandle).filter(MarketDailyCandle.instrument == "KPI37").delete()
            s.commit()
            s.close()
        self.assertIn('candles(session, "tgju", instrument)', inspect.getsource(direction.load_series))
        self.assertIn('candles(session, "tgju", GOLD)', inspect.getsource(main._room_state))
        workflow = (REPO / ".github" / "workflows" / "gold-monitor.yml").read_text(encoding="utf-8")
        self.assertIn("candle_cache.json", workflow.split("Cache pip packages")[0], "kept with state.json")
        self.assertIn("CANDLE_CACHE_FILE: candle_cache.json", workflow)

    def test_30_every_accepted_divergence_names_both_sides_and_a_reason(self):
        for key, entry in ACCEPTED.items():
            self.assertTrue(entry.get("what"), f"{key} does not say what diverges")
            self.assertTrue(entry.get("why"), f"{key} does not say why it is accepted")
            self.assertGreater(len(entry["why"]), 40,
                               f"{key}: 'why' is too short to be a reason")

    def test_31_every_accepted_divergence_cites_a_document_that_says_so(self):
        """An entry without a document is a defect with better manners."""
        for key, entry in ACCEPTED.items():
            filename, marker = entry["doc"]
            path = REPO / filename
            self.assertTrue(path.exists(), f"{key} cites a missing file {filename}")
            self.assertIn(marker, _read(path),
                          f"{key} cites {filename} '{marker}', which is not there")

    def test_32_the_register_is_not_a_dumping_ground(self):
        """Not a hard limit on correctness, a limit on drift. If this fails, the
        answer is to close entries, not to raise the number."""
        self.assertLessEqual(len(ACCEPTED), 8,
                             "accepted divergences are accumulating faster than "
                             "they are being closed")


    # -- the spool (SP_D_HANDOFF.md section 35.4) ------------------------------------------

    def _spool_file(self):
        import tempfile
        path = os.path.join(tempfile.mkdtemp(), "record_spool.jsonl")
        os.environ["RECORD_SPOOL_FILE"] = path
        self.addCleanup(os.environ.pop, "RECORD_SPOOL_FILE", None)
        return path

    @staticmethod
    def _quota_error():
        from sqlalchemy.exc import OperationalError
        return OperationalError("INSERT", {}, Exception("Your project has exceeded the data transfer quota"))

    def test_38_what_the_database_cannot_take_is_held_and_written_back_once(self):
        """Neon refused every connection from 2026-10-13 21:00 to the month's end, and each run's reading,
        observations and the room's inputs were lost. Held instead, they are written back by the next run
        that reaches the database, with their original times, and never twice."""
        import io
        from contextlib import redirect_stdout
        from datetime import date as _date
        from caluclator.signal_state import SignalState
        from collector import tablokhani
        from database import repository as repo
        from database.models import MarketDailyCandle, MarketState, PriceObservation
        from persistence import spool
        import main

        path = self._spool_file()
        when = datetime(2026, 10, 14, 10, 30, 17, 123456)
        state = SignalState(premium=-1.74, fair_price=FAIR, lowest_price=FAIR * 0.98, valuation="UNKNOWN",
                            final_decision="WAIT", reason="held: no rank", timestamp=when)
        prices = [{"platform_name": "Milli", "price_irr": FAIR * 0.98, "change_irr": None},
                  {"platform_name": "Goldika", "price_irr": FAIR * 1.01, "change_irr": None}]
        self.assertTrue(main._hold_reading(when, FAIR, -1.74, 4157.0, 266_800.0, state, prices, "scheduled"))

        class Down:  # a session whose every write fails as Neon's did
            def __init__(self, error):
                self.error = error
            def add(self, _):
                pass
            def commit(self):
                raise self.error
            def rollback(self):
                pass
            def close(self):
                pass

        from sqlalchemy.exc import IntegrityError
        real_session, real_save, real_collect = repo.get_session, repo.save_daily_candles, tablokhani.collect
        try:
            with redirect_stdout(io.StringIO()):
                repo.get_session = lambda: Down(self._quota_error())
                self.assertEqual(repo.save_price_observation("USD/IRR", "bonbast", when, 266_800.0, "FRESH", "run-1",
                                                             "SINGLE", "scheduled"), -1)
                repo.get_session = lambda: Down(IntegrityError("INSERT", {}, Exception("a rejected row")))
                repo.save_price_observation("USD/IRR", "bonbast", when, 1.0, "FRESH", "run-1", "SINGLE", "scheduled")
                repo.get_session = real_session

                def refused(*args, **kwargs):
                    raise self._quota_error()
                repo.save_daily_candles = refused
                tablokhani.collect = lambda: {"afran_close": 55_210.0, "tedpix": 3_150_000.0, "tse_state": "closed",
                                              "afran": None, "funds": {}, "errors": []}
                main._collect_room_inputs(datetime(2026, 10, 14, 11, 0))      # 14:30 Tehran: no etfbaz yet
                main._collect_room_inputs(datetime(2026, 10, 14, 12, 0))      # the next run: already held today
        finally:
            repo.get_session, repo.save_daily_candles, tablokhani.collect = real_session, real_save, real_collect

        entries = spool.held()
        self.assertEqual([e["kind"] for e in entries], ["reading", "observation", "candles", "candles"],
                         "an unreachable database is held; a row it rejects is not")
        self.assertEqual(entries[0]["payload"]["snapshot"]["timestamp"], when, "times come back as they were")

        s = _test_get_session()
        try:
            written = spool.flush(s, repo.spool_writers(s, entries), entries)
        finally:
            s.close()
        self.assertEqual(written, (4, 0, 0))
        self.assertFalse(os.path.exists(path), "a written spool is removed")
        s = _test_get_session()
        try:
            snaps = s.query(MarketSnapshot).filter(MarketSnapshot.timestamp == when).all()
            self.assertEqual([(x.collection_mode, round(float(x.premium_percent), 2)) for x in snaps], [("scheduled", -1.74)])
            self.assertEqual(sorted(p.platform_name for p in s.query(PlatformPrice).filter(PlatformPrice.snapshot_id == snaps[0].id)),
                             ["Goldika", "Milli"])
            st = s.query(MarketState).filter(MarketState.snapshot_id == snaps[0].id).one()
            self.assertEqual((st.final_decision, st.valuation_state, st.timestamp), ("WAIT", "UNKNOWN", when))
            self.assertEqual(s.query(PriceObservation).filter(PriceObservation.timestamp == when).count(), 1)
            days = {r.instrument: float(r.close) for r in s.query(MarketDailyCandle).filter(
                MarketDailyCandle.trade_date == _date(2026, 10, 14), MarketDailyCandle.instrument.in_(["AFRAN_LAST", "TSE_TEDPIX"]))}
            self.assertEqual(days, {"AFRAN_LAST": 55_210.0, "TSE_TEDPIX": 3_150_000.0})
        finally:
            s.close()

        # a flush that stored its writes but ended before the file was rewritten: held again, stored once
        for e in entries:
            spool.hold(e["kind"], e["payload"])
        s = _test_get_session()
        try:
            again = spool.held()
            spool.flush(s, repo.spool_writers(s, again), again)
            self.assertEqual(s.query(MarketSnapshot).filter(MarketSnapshot.timestamp == when).count(), 1)
            self.assertEqual(s.query(PriceObservation).filter(PriceObservation.timestamp == when).count(), 1)
            self.assertEqual(s.query(MarketDailyCandle).filter(MarketDailyCandle.trade_date == _date(2026, 10, 14),
                                                              MarketDailyCandle.instrument == "AFRAN_LAST").count(), 1)
        finally:
            s.close()

    def test_39_an_unreachable_database_stops_the_flush_and_a_rejected_write_is_dropped(self):
        from persistence import spool
        path = self._spool_file()

        class Book:  # a session that keeps what was committed
            def __init__(self):
                self.pending, self.stored = [], []
            def commit(self):
                self.stored += self.pending
                self.pending = []
            def rollback(self):
                self.pending = []

        def write(session, payload):
            if payload == "rejected":
                raise ValueError("a row the database rejects")
            if payload == "down":
                raise self._quota_error()
            session.pending.append(payload)

        def run(payloads, clock=None):
            if os.path.exists(path):
                os.remove(path)
            for p in payloads:
                spool.hold("observation", p)
            book = Book()
            entries = spool.held()
            out = (spool.flush(book, {"observation": write}, entries, clock=clock) if clock
                   else spool.flush(book, {"observation": write}, entries))
            return out, book.stored, [e["payload"] for e in spool.held()]

        self.assertEqual(run(["a", "rejected", "b"]), ((2, 1, 0), ["a", "b"], []),
                         "a rejected batch is retried one by one and only the rejected write dropped")
        self.assertEqual(run(["a", "down", "b"]), ((0, 0, 3), [], ["a", "down", "b"]),
                         "an unreachable database keeps everything not written")
        many = [f"o{k}" for k in range(spool.BATCH + 5)]
        ticks = iter([0, 0, spool.FLUSH_SECONDS + 1])
        out, stored, left = run(many, clock=lambda: next(ticks))
        self.assertEqual((out, stored, left), ((spool.BATCH, 0, 5), many[:spool.BATCH], many[spool.BATCH:]),
                         "a run writes for a bounded time; the rest wait for the next")

    def test_40_the_spool_is_wired_where_the_record_is_written(self):
        import inspect
        import main
        run = inspect.getsource(main.main)
        self.assertIn("if is_scheduled:\n        _flush_spool(config)", run, "write-back on scheduled runs, not on a reader's Update")
        self.assertLess(run.index("_flush_spool(config)"), run.index("now = datetime.utcnow()"),
                        "before the run takes its time: a write-back can last minutes")
        self.assertLess(run.index("_flush_spool(config)"), run.index("_recent_platform_history("),
                        "before the stale-quote check reads the platform history")
        self.assertIn("if unreachable(e) and _hold_reading(", run)
        flush = inspect.getsource(main._flush_spool)
        self.assertLess(flush.index("_recheck_held("), flush.index("spool.flush("),
                        "held readings meet the stale-quote rules before anything is written (section 37.1)")
        workflow = (REPO / ".github" / "workflows" / "gold-monitor.yml").read_text(encoding="utf-8")
        self.assertIn("RECORD_SPOOL_FILE: record_spool.jsonl", workflow)
        self.assertIn("            record_spool.jsonl\n", workflow.replace("\r\n", "\n"), "kept in the cache between runs")


    def test_41_held_readings_meet_the_stale_quote_rules_before_they_are_written(self):
        """Readings held while Neon was down skipped the repeat and jump rules, which need the stored
        history (SP_D_HANDOFF.md sections 35.12, 37.1). At the write-back each is judged as its run would
        have been, so a frozen copy held during the outage never reaches the database."""
        import io
        from contextlib import redirect_stdout
        import main

        s = _test_get_session()
        # off the hour: _seed's readings are on the hour, and a reading's time and mode are its key (A8)
        start = datetime(2026, 9, 20, 6, 7)
        offsets = {"WallGold": 1.000, "Milli": 0.992, "Goldika": 1.010, "Ayyareh": 0.998}
        frozen = None
        try:
            for k in range(15 * 12):                                   # 15 days, every 2 hours
                ts = start + timedelta(hours=2 * k)
                base = 250_000_000 * (1 + 0.0004 * k)
                snap = MarketSnapshot(collection_mode="scheduled", timestamp=ts, fair_price=base * 1.03,
                                      premium_percent=-3.0)
                s.add(snap)
                s.flush()
                for name, off in offsets.items():
                    s.add(PlatformPrice(snapshot_id=snap.id, platform_name=name, price_irr=base * off, timestamp=ts))
                if k == 100:
                    frozen = base * offsets["Ayyareh"]                 # what Ayyareh's copy will repeat
            s.commit()
            last_base = 250_000_000 * (1 + 0.0004 * 179)
            held, observations = [], []
            for h in range(2):
                ts = start + timedelta(hours=2 * 180 + h)
                moved = last_base * 1.04
                prices = {name: moved * off for name, off in offsets.items()}
                prices["Ayyareh"] = frozen                              # a copy from days ago, far below the rest
                fair = moved * 1.03
                held.append({"kind": "reading", "payload": {
                    "snapshot": {"timestamp": ts, "fair_price": fair, "premium_percent": (frozen / fair - 1) * 100,
                                 "world_gold_usd": 4100.0, "usd_irr": 2_650_000.0, "signal": "WAIT",
                                 "confidence": None, "collection_mode": "scheduled"},
                    "platform_prices": [{"platform_name": n, "price_irr": p, "change_irr": None} for n, p in prices.items()],
                    "state": {"platform_low": frozen, "structure_state": "DISCOUNT_DOMINANT", "final_decision": "WAIT"}}})
                for n, p in prices.items():
                    observations.append({"kind": "observation", "payload": {
                        "instrument": "REP_IRAN_GOLD", "source": n.lower(), "timestamp": ts, "price": p}})
            with redirect_stdout(io.StringIO()) as out:
                kept, deferred = main._recheck_held(s, held + observations)
        finally:
            s.rollback()
            s.close()
        self.assertEqual(deferred, 2, "the frozen copy, in both held readings")
        self.assertIn("deferred Ayyareh", out.getvalue())
        readings = [e["payload"] for e in kept if e["kind"] == "reading"]
        self.assertEqual(len(readings), 2)
        for r in readings:
            names = {pp["platform_name"] for pp in r["platform_prices"]}
            self.assertEqual(names, {"WallGold", "Milli", "Goldika"})
            low = min(pp["price_irr"] for pp in r["platform_prices"])
            self.assertAlmostEqual(r["snapshot"]["premium_percent"], (low / r["snapshot"]["fair_price"] - 1) * 100)
            self.assertAlmostEqual(r["state"]["platform_low"], low, msg="the state's platform fields follow")
        sources = {(e["payload"]["source"]) for e in kept if e["kind"] == "observation"}
        self.assertEqual(sources, {"wallgold", "milli", "goldika"}, "its observations leave with it")

    def test_42_a_held_reading_left_without_enough_platforms_is_dropped(self):
        import io
        from contextlib import redirect_stdout
        import main
        from validation import data as v

        real = v.MIN_WORKING_SOURCES
        held = [{"kind": "reading", "payload": {
            "snapshot": {"timestamp": datetime(2026, 10, 20, 8), "fair_price": 100.0, "premium_percent": -3.0,
                         "collection_mode": "scheduled"},
            "platform_prices": [{"platform_name": "A", "price_irr": 97.0}, {"platform_name": "B", "price_irr": 96.0}]}},
            {"kind": "observation", "payload": {"instrument": "XAUUSD", "source": "kitco",
                                                "timestamp": datetime(2026, 10, 20, 8), "price": 4100.0}}]
        import database.repository as repo
        real_history, real_defer = repo.get_recent_platform_prices, v.defer_stale_quotes

        def defer(valid, history, now, holds=None):
            valid.pop("B")
            return [("B", "a copy")]
        try:
            repo.get_recent_platform_prices = lambda session, since: []
            v.defer_stale_quotes = defer
            with redirect_stdout(io.StringIO()):
                kept, deferred = main._recheck_held(None, held)
        finally:
            repo.get_recent_platform_prices, v.defer_stale_quotes = real_history, real_defer
        self.assertEqual(real, v.MIN_WORKING_SOURCES)
        self.assertEqual((kept, deferred), ([], 1), "fewer than the minimum: the run would have skipped it, and so do we")


    def test_43_the_analysis_wing_parts_nothing_reads_are_parked_by_config(self):
        """Owner 2026-10-16: the wing is to be rethought, not retired. Meanwhile the interpretation chain,
        the C.14A candles and the C.14B forecasts -- read by nothing a reader sees or the decision uses,
        about 80% of each run -- are parked by config.json; the snapshot's core and the outcome
        evaluations, which the scorecard needs, run (SP_D_HANDOFF.md section 37.2)."""
        import inspect as _inspect
        from analysis import snapshot_builder as sb
        cfg = json.loads((REPO / "config" / "config.json").read_text(encoding="utf-8"))
        wing = cfg["analysis_wing"]
        self.assertEqual((wing["interpretation"], wing["candles"], wing["forecasts"]), (False, False, False))
        self.assertIn("section 37.2", wing["parked_2026_10_16"])
        src = _inspect.getsource(sb.build_analysis_snapshot)
        self.assertIn('wing.get("candles", True)', src, "absent, everything runs as before")
        self.assertIn('wing.get("forecasts", True)', src)
        self.assertIn('wing.get("interpretation", True)', src)
        self.assertNotIn("_Parked", src[src.index("run_outcome_evaluation_for_snapshot"):src.index("backfill_outcome_evaluations")],
                         "the outcome evaluations are never parked")

    def test_44_analyze_says_the_database_is_out_of_reach(self):
        import io
        from contextlib import redirect_stdout
        import main
        import alerts.telegram as tg
        sent, saved = [], (main._database_reachable, tg._send)
        try:
            main._database_reachable = lambda: False
            tg._send = sent.append
            with redirect_stdout(io.StringIO()):
                main._send_analyze_report()
        finally:
            main._database_reachable, tg._send = saved
        self.assertEqual(len(sent), 1)
        self.assertIn("out of reach", sent[0])
        self.assertNotIn("Not enough history", sent[0], "the history was never the problem")


    def test_45_two_sided_platforms_store_both_sides_and_the_representative_chain_keeps_one(self):
        """Both price sides where a platform publishes them (owner 2026-10-16: "collecting both sides is better";
        SP_D_HANDOFF.md section 37.7). Ayyareh stays one row: the representative chain reads its latest
        observation without a side."""
        import io
        from contextlib import redirect_stdout
        import main
        from analysis.representative_price import FALLBACK_CHAIN
        calls, real = [], main.save_price_observation
        main.save_price_observation = lambda **k: calls.append((k["source"], k["quote_side"], k["price"])) or 1
        markets = {name: {"status": "OK", "price": 100.0, "buy": 101.0, "sell": 99.0}
                   for name in ("Goldika", "Daric", "Taline", "Ayyareh")}
        markets["Milli"] = {"status": "OK", "price": 98.0}
        try:
            with redirect_stdout(io.StringIO()):
                main._save_price_observations(markets, None, None, datetime(2026, 10, 16, 8), 15, "run")
        finally:
            main.save_price_observation = real
        sides = {}
        for source, side, price in calls:
            sides.setdefault(source, set()).add(side)
        for name in main.TWO_SIDED_OBSERVED:
            self.assertEqual(sides[name.lower()], {"BUY", "SELL"}, name)
        self.assertEqual(sides["ayyareh"], {"SINGLE"})
        self.assertEqual(sides["milli"], {"SINGLE"})
        self.assertFalse({n.lower() for n in main.TWO_SIDED_OBSERVED} & set(FALLBACK_CHAIN),
                         "no platform of the representative chain is stored two-sided")

    def test_46_taline_reads_its_two_sides(self):
        from collector.taline import sides
        page = "قیمت خرید طلا: ۲۶,۲۹۴,۷۰۰ قیمت فروش طلا: ۲۶,۰۸۵,۲۰۰ تومان"
        self.assertEqual(sides(page), {"buy": 262_947_000.0, "sell": 260_852_000.0}, "Persian digits, toman to rial")
        self.assertEqual(sides("قیمت خرید طلا: ۲۶,۰۰۰ قیمت فروش طلا: ۲۷,۰۰۰"), {}, "a sell above the buy is not trusted")
        self.assertEqual(sides("no prices here"), {})


    # -- the record mirror (SP_D_HANDOFF.md section 37.12) ------------------------------

    def _mirror_file(self, reachable):
        """A copy in a temporary file, with Neon's reachability fixed for the test."""
        import tempfile
        from persistence import mirror
        path = os.path.join(tempfile.mkdtemp(), "record_mirror.sqlite")
        os.environ["RECORD_MIRROR_FILE"] = path
        mirror._engine, mirror._reachable = None, reachable

        def reset():
            os.environ.pop("RECORD_MIRROR_FILE", None)
            if mirror._engine is not None:
                mirror._engine.dispose()
            mirror._engine, mirror._reachable = None, None
        self.addCleanup(reset)
        return mirror

    @staticmethod
    def _seventy_days():
        """Six readings a day for 70 days, sized like production's record."""
        start = NOW - timedelta(days=70)
        return [(start + timedelta(hours=4 * i), "scheduled", PRODUCTION_SHAPE[i % len(PRODUCTION_SHAPE)])
                for i in range(70 * 6)]

    def test_47_the_mirror_copies_sixty_days_then_only_what_is_new(self):
        """A scheduled run that reaches Neon copies the last 61 days of readings and their platform
        prices; the next copies only the readings added since; a week later it copies everything
        again, which is how a row corrected in place reaches the copy."""
        from sqlalchemy import func, select
        mirror = self._mirror_file(reachable=True)
        _seed(self._seventy_days())
        source = _test_get_session()
        try:
            copied = mirror.refresh(source, NOW)
            window = source.query(MarketSnapshot).filter(
                MarketSnapshot.timestamp >= NOW - timedelta(days=mirror.WINDOW_DAYS)).count()
            self.assertEqual(copied, window * 5, "each reading and its four platform prices")
            with mirror._mirror_engine().connect() as m:
                snap = MarketSnapshot.__table__
                self.assertEqual(m.execute(select(func.count()).select_from(snap)).scalar(), window)
                oldest = m.execute(select(func.min(snap.c.timestamp))).scalar()
            self.assertGreaterEqual(oldest, NOW - timedelta(days=mirror.WINDOW_DAYS), "nothing older than the window")

            later = NOW + timedelta(hours=1)
            added = MarketSnapshot(timestamp=later, world_gold_usd=4300.0, usd_irr=230_000.0,
                                   fair_price=FAIR, premium_percent=-3.0, collection_mode="scheduled")
            source.add(added)
            source.flush()
            source.add(PlatformPrice(snapshot_id=added.id, platform_name="A", timestamp=later,
                                     price_irr=FAIR * 0.97))
            first = source.query(MarketSnapshot).order_by(MarketSnapshot.timestamp.desc()).offset(5).first()
            first.premium_percent = -9.99          # a correction made in place, as section 45's were
            source.commit()
            self.assertEqual(mirror.refresh(source, later), 2, "only the new reading and its price")
            with mirror._mirror_engine().connect() as m:
                kept = m.execute(select(snap.c.premium_percent).where(snap.c.id == first.id)).scalar()
            self.assertNotAlmostEqual(float(kept), -9.99, msg="an in-place correction waits for the weekly copy")

            week = NOW + timedelta(days=mirror.REBUILD_DAYS, hours=2)
            mirror.refresh(source, week)
            with mirror._mirror_engine().connect() as m:
                kept = m.execute(select(snap.c.premium_percent).where(snap.c.id == first.id)).scalar()
            self.assertAlmostEqual(float(kept), -9.99, msg="the weekly copy carries it")
            self.assertEqual(mirror.built_at(), week)
        finally:
            source.close()

    def test_48_reads_come_from_the_copy_only_when_neon_is_out_of_reach_and_answer_the_same(self):
        """Out of reach, the valuation rank, the platform history and UPDATE's readers get the copy,
        and it gives the answers Neon gives. In reach, or unset, they get Neon as before. The copy
        refuses to write."""
        import main
        from database.repository import get_recent_platform_prices
        from analysis.bubble_position import resolve_decision_valuation
        mirror = self._mirror_file(reachable=True)
        _seed(self._seventy_days())
        source = _test_get_session()
        mirror.refresh(source, NOW)
        thresholds = _config()["thresholds"]
        since = NOW - timedelta(days=60)

        neon = main._read_session()
        self.assertIs(neon.bind, _TEST_ENGINE, "Neon in reach: Neon")
        neon.close()

        mirror._reachable = False
        copy = main._read_session()
        try:
            self.assertIsNot(copy.bind, _TEST_ENGINE, "Neon out of reach: the copy")
            self.assertEqual([(t, n, float(p)) for _, t, n, p in get_recent_platform_prices(copy, since)],
                             [(t, n, float(p)) for _, t, n, p in get_recent_platform_prices(source, since)],
                             "the stale-quote rules see the same history")
            on_neon = resolve_decision_valuation(source, -4.2, thresholds, now=NOW)
            on_copy = resolve_decision_valuation(copy, -4.2, thresholds, now=NOW)
            self.assertEqual((on_copy.state, on_copy.percentile, on_copy.sample_size),
                             (on_neon.state, on_neon.percentile, on_neon.sample_size),
                             "the valuation leg ranks the same reading the same way")
            self.assertNotEqual(on_copy.state, "UNKNOWN", "and it has a rank to give")
            copy.add(MarketSnapshot(timestamp=NOW, fair_price=FAIR, premium_percent=-1.0, collection_mode="user"))
            with self.assertRaises(RuntimeError):
                copy.commit()
        finally:
            copy.close()
            source.close()

        os.environ.pop("RECORD_MIRROR_FILE")
        unset = main._read_session()
        self.assertIs(unset.bind, _TEST_ENGINE, "unset: Neon, as before")
        unset.close()

    def test_49_a_held_reading_reaches_the_next_runs_reads_and_the_rebuild_drops_it(self):
        """A reading the spool holds is added to the copy under a negative id, so the stale-quote rules
        and the rank of the next run see it. When Neon answers again the copy is rebuilt from Neon,
        where the spool has written it, and the negative ids go. Without a copy made from Neon nothing
        is added: a copy of the outage alone would rank a reading against a few hours."""
        import io
        from contextlib import redirect_stdout
        from sqlalchemy import func, select
        from caluclator.signal_state import SignalState
        from database.repository import get_recent_platform_prices
        import main

        self._spool_file()
        mirror = self._mirror_file(reachable=False)
        when = NOW + timedelta(hours=3)
        state = SignalState(premium=-3.1, fair_price=FAIR, lowest_price=FAIR * 0.969, valuation="FAIR",
                            final_decision="WAIT", reason="held", timestamp=when)
        prices = [{"platform_name": "A", "price_irr": FAIR * 0.969, "change_irr": None},
                  {"platform_name": "B", "price_irr": FAIR * 0.975, "change_irr": None}]
        self.assertTrue(main._hold_reading(when, FAIR, -3.1, 4300.0, 230_000.0, state, prices, "scheduled"))
        self.assertIsNone(mirror.built_at())
        with mirror._mirror_engine().connect() as m:
            self.assertEqual(m.execute(select(func.count()).select_from(MarketSnapshot.__table__)).scalar(), 0,
                             "no copy from Neon: nothing added")

        _seed(self._seventy_days())
        source = _test_get_session()
        mirror._reachable = True
        mirror.refresh(source, NOW)
        mirror._reachable = False
        self.assertTrue(main._hold_reading(when, FAIR, -3.1, 4300.0, 230_000.0, state, prices, "scheduled"))
        copy = main._read_session()
        try:
            rows = get_recent_platform_prices(copy, NOW)
            self.assertEqual(sorted((n, round(float(p))) for sid, t, n, p in rows if sid < 0),
                             sorted((r["platform_name"], round(r["price_irr"])) for r in prices),
                             "the held reading is in the next run's history")
        finally:
            copy.close()

        mirror._reachable = True
        with redirect_stdout(io.StringIO()):
            mirror.refresh(source, when + timedelta(hours=1))
        with mirror._mirror_engine().connect() as m:
            snap = MarketSnapshot.__table__
            self.assertEqual(m.execute(select(func.count()).select_from(snap).where(snap.c.id < 0)).scalar(), 0,
                             "rebuilt from Neon once it answers")
        source.close()

    def test_50_only_the_reads_the_copy_can_answer_use_it(self):
        """The copy holds two tables, so only their readers ask for it. The deep-discount push stays as the
        owner parked it during an outage; PAPER, ANALYZE and Direction do not read the copy; every writer
        keeps Neon's session and the spool."""
        import main
        from update import baseline_resolver
        readers = {"_resolve_decision_valuation", "_resolve_presentation_context", "main"}
        for name in readers:
            self.assertIn("_read_session()", inspect.getsource(getattr(main, name)), name)
        for name in ("_recent_platform_history", "_resolve_signal_confirmation"):
            self.assertIn("_history_session(_read_session)", inspect.getsource(getattr(main, name)), name)
        # section 104: the copy while Neon answers; in an outage the push keeps Neon, so it stays parked
        self.assertIn("_history_session(get_session)", inspect.getsource(main._evaluate_deep_discount_push))
        for name in ("_evaluate_deep_discount_push", "_paper_run", "_send_analyze_report", "_direction_precompute",
                     "_send_direction_report", "_flush_spool", "_save_price_observations", "_collect_tgju_candles"):
            self.assertNotIn("_read_session()", inspect.getsource(getattr(main, name)), name)
        self.assertIn("read_session()", inspect.getsource(baseline_resolver.resolve_update_baselines))
        self.assertIn("_refresh_mirror(now)", inspect.getsource(main.main))
        workflow = (REPO / ".github" / "workflows" / "gold-monitor.yml").read_text(encoding="utf-8")
        self.assertIn("path: record_mirror.sqlite\n          key: gold-monitor-mirror-", workflow.replace("\r\n", "\n"),
                      "cached in its own entry")
        self.assertIn("RECORD_MIRROR_FILE: record_mirror.sqlite", workflow)

    def test_52_the_state_cache_keeps_its_list_of_files(self):
        """A cache entry belongs to its exact list of paths. Adding record_mirror.sqlite to the state's
        list made every earlier entry invisible: the run of 2026-10-16 12:30 UTC started from an empty
        state.json and spool, and the readings held since 10-15 were out of reach (SP_D_HANDOFF.md section
        37.14). The list is fixed; a new file gets its own cache step."""
        import re as _re
        workflow = (REPO / ".github" / "workflows" / "gold-monitor.yml").read_text(encoding="utf-8").replace("\r\n", "\n")
        step = workflow.split("- name: Restore State\n", 1)[1].split("\n      - name:", 1)[0]
        paths = _re.search(r"path: \|\n((?:            \S+\n)+)", step).group(1).split()
        self.assertEqual(paths, ["state.json", "candle_cache.json", "record_spool.jsonl"])
        self.assertIn("key: gold-monitor-state-${{ github.run_id }}", step)

    def test_51_news_is_held_once_while_the_database_is_out_of_reach_and_written_back_once(self):
        """The feeds keep only their latest items, so news a run cannot store is lost (SP_D_HANDOFF.md
        section 37.11); the owner, 2026-10-16: "spool". A save that finds Neon out of reach holds the
        item; its key keeps the next runs from holding it again; the write-back stores it once, with its
        own time, and skips an item already stored. News stops at its own ceiling, which leaves the rest
        of the spool to the record."""
        import io
        from contextlib import redirect_stdout
        from database import repository as repo
        from database.models import NewsEvent
        from persistence import spool

        self._spool_file()
        published = datetime(2026, 10, 16, 12, 25, 20)
        item = {"published_at": published, "source": "tasnimnews.ir/feeds/7", "url": "https://www.tasnimnews.ir/a",
                "dedup_key": "kpi51-a", "title": "a held headline", "summary": "s", "event_type": "UNKNOWN",
                "relevance": "UNKNOWN", "classification_method": "KEYWORD"}

        class Down:
            def __init__(self, error):
                self.error = error
            def add(self, _):
                pass
            def commit(self):
                raise self.error
            def rollback(self):
                pass
            def close(self):
                pass

        real = repo.get_session
        try:
            repo.get_session = lambda: Down(self._quota_error())
            with redirect_stdout(io.StringIO()):
                self.assertEqual(repo.save_news_event(item), 0, "held, not failed")
        finally:
            repo.get_session = real
        self.assertEqual(spool.held_keys("news", "dedup_key"), {"kpi51-a"})

        s = _test_get_session()
        try:
            s.query(NewsEvent).filter(NewsEvent.dedup_key.like("kpi51-%")).delete(synchronize_session=False)
            s.add(NewsEvent(timestamp=published, source="x", dedup_key="kpi51-b", raw_headline="already stored",
                            event_type="UNKNOWN", relevance="UNKNOWN", classification_method="KEYWORD",
                            processed_at=published))
            s.commit()
            self.assertTrue(repo.hold_news_event({**item, "dedup_key": "kpi51-b", "title": "stored before"}))
            entries = spool.held()
            with redirect_stdout(io.StringIO()):
                written, dropped, left = spool.flush(s, repo.spool_writers(s, entries), entries)
            self.assertEqual((written, dropped, left), (2, 0, 0))
            rows = s.query(NewsEvent).filter(NewsEvent.dedup_key.like("kpi51-%")).all()
            self.assertEqual(sorted(r.dedup_key for r in rows), ["kpi51-a", "kpi51-b"], "each once")
            held_row = [r for r in rows if r.dedup_key == "kpi51-a"][0]
            self.assertEqual((held_row.timestamp, held_row.source), (published, "tasnimnews.ir/feeds/7"))
            s.query(NewsEvent).filter(NewsEvent.dedup_key.like("kpi51-%")).delete(synchronize_session=False)
            s.commit()
        finally:
            s.close()

        ceiling = spool.NEWS_MAX_BYTES
        try:
            spool.NEWS_MAX_BYTES = 10
            self.assertTrue(spool.hold("observation", {"timestamp": published}), "the record still fits")
            self.assertFalse(repo.hold_news_event(item), "news stops at its own ceiling")
        finally:
            spool.NEWS_MAX_BYTES = ceiling


    # -- the SERVICE notice (SP_D_HANDOFF.md section 37.15) ------------------------------

    def test_53_a_service_change_is_announced_once_after_two_runs(self):
        """Every run of the October outage finished green, so Telegram's Status said all was well (the
        owner: "the user should be informed of any possible outage"). A change is announced once two
        scheduled runs agree, dated from the first; an outage under way is dated by the spool's oldest
        held write; the reader is told what still works, what waits, and when Neon's allowance returns."""
        from analysis import service
        from alerts.telegram_service import build_message, status_line
        quota = "Your project has exceeded the data transfer quota. Upgrade your plan to increase limits."
        markets = dict({f"P{k}": {"status": "OK"} for k in range(9)}, WallGold={"status": "OK"})
        held_since = datetime(2026, 10, 13, 17, 30)                       # 21:00 Tehran
        config = {"nightly": {"send": True}, "push": {"deep_discount": False}, "email": {"send_alerts": False}}
        t = [datetime(2026, 10, 16, 12, 30) + timedelta(hours=k) for k in range(6)]
        state = {}

        def run(when, db_ok, world_ok=True):
            seen = service.observe(4150.0 if world_ok else 4150.0, not world_ok, 270_000.0, markets, db_ok,
                                   "" if db_ok else quota, None if db_ok else held_since)
            return service.update(state, seen, when)

        self.assertEqual(run(t[0], False), [], "one run is not enough")
        changes = run(t[1], False)
        self.assertEqual([(n, c) for n, c, _ in changes], [("database", "down")])
        self.assertEqual(changes[0][2]["since"], held_since.isoformat(), "dated by the oldest held write")
        self.assertEqual(run(t[2], False), [], "announced once")
        self.assertEqual(run(t[3], True), [])
        back = run(t[4], True)
        self.assertEqual([(n, c) for n, c, _ in back], [("database", "back")])

        down_text = build_message("database", "down", changes[0][2], t[1], config=config)
        self.assertIn("The database is out of reach since 21 Mehr, 21:00 (its free monthly limit).", down_text)
        self.assertIn("Working: UPDATE, DIRECTION, NIGHT, ANALYZE.", down_text)
        self.assertIn('Paused: the GOLD FUNDS and THE ROOM blocks in NIGHT and ANALYZE (they show "Unknown tonight").', down_text)
        self.assertIn("Expected back: 10 Aban.", down_text)
        for parked in ("BUY signals", "the discount push", "the room's report"):
            self.assertNotIn(parked, down_text, "a part the owner parked, or a message another replaced, is never named")
        switched_on = dict(config, push={"deep_discount": True}, email={"send_alerts": True})
        self.assertIn("the discount push, BUY signals.", build_message("database", "down", changes[0][2], t[1], config=switched_on))
        self.assertNotIn("BUY signals", build_message("database", "down", changes[0][2], t[1], mirror_built=True, config=switched_on),
                         "with the record mirror the confirmation runs, so BUY signals are not paused")
        back_text = build_message("database", "back", back[0][2], datetime(2026, 11, 1, 2, 30),
                                  kept={"reading": 290, "observation": 3000, "news": 6100}, left={})
        self.assertIn("The database is back, after 18 days.", back_text)   # 21 Mehr 21:00 to 10 Aban 06:00
        self.assertIn("Kept meanwhile, now written: 290 readings, 6,100 news items.", back_text)
        waiting = build_message("database", "back", back[0][2], datetime(2026, 11, 1, 2, 30),
                                kept={"reading": 290, "news": 6100}, left={"news": 40})
        self.assertIn("40 more are still being written", waiting)
        self.assertEqual(len(down_text) < 4096 and len(back_text) < 4096, True)

        world = {"since": t[1].isoformat(), "was_since": None, "reason": "fallback"}
        self.assertIn("World gold has not updated since 17:00; its last price is used.",
                      build_message("world gold", "down", world, t[2]))
        few = {"since": t[1].isoformat(), "was_since": None, "count": 2, "total": 11}
        self.assertIn("The where-to-buy list is paused: only 2 of 11 platforms answered since 17:00 (it needs three).",
                      build_message("platforms", "down", few, t[2]))
        self.assertEqual(status_line({}, t[0]), "Service: all working.")
        self.assertEqual(status_line({"database": {"ok": False, "since": held_since.isoformat()}}, t[1]),
                         "Service: the database out of reach since 21 Mehr, 21:00.")

    def test_54_the_watch_runs_first_and_status_reads_it(self):
        """The watch sees the run before anything that can end it -- a missing dollar raised in
        calculate_fair_price and ended runs before anything was stored -- sends each change once, and
        leaves the line Telegram's Status reads from the run's annotations."""
        import io
        from contextlib import redirect_stdout
        import main
        import alerts.telegram_service as ts
        from persistence import mirror, spool

        body = inspect.getsource(main.main)
        watch = body.index("_service_watch(state")
        self.assertLess(watch, body.index("validate_market_prices("), "before validation can end the run")
        self.assertLess(body.index("if usd is None:"), body.index("calculate_fair_price(world, usd)"),
                        "a missing dollar ends the run cleanly")
        self.assertIn("::notice title=service::", inspect.getsource(main._service_watch))
        worker = (REPO / "src" / "worker" / "telegram-trigger.js").read_text(encoding="utf-8")
        self.assertIn('a.title === "service"', worker)
        self.assertIn("await getServiceLine(env)", worker)

        self._spool_file()
        spool.hold("reading", {"snapshot": {"timestamp": datetime(2026, 10, 13, 17, 30)}, "platform_prices": []})
        sent, saved = [], []
        real = (mirror.reachable, mirror.unreachable_reason, mirror.built_at, ts.send_service, main.save_state)
        try:
            mirror.reachable = lambda: False
            mirror.unreachable_reason = lambda: "exceeded the data transfer quota"
            mirror.built_at = lambda: None
            ts.send_service = sent.append
            main.save_state = saved.append
            state = {}
            markets = dict({f"P{k}": {"status": "OK"} for k in range(9)}, WallGold={"status": "OK"})
            out = io.StringIO()
            with redirect_stdout(out):
                for hour in (12, 13, 14):
                    main._service_watch(state, datetime(2026, 10, 16, hour, 30), 4150.0, False, 270_000.0, markets)
            self.assertEqual(len(sent), 1, "one push for the outage")
            self.assertIn("out of reach since 21 Mehr, 21:00", sent[0])
            self.assertEqual(state["service"]["database"]["kept"], {"reading": 1})
            self.assertEqual(len(saved), 3, "the state is saved by the watch itself")

            # the spool began after the outage did (10-15): its oldest reading must not date it
            self._spool_file()
            spool.hold("reading", {"snapshot": {"timestamp": datetime(2026, 10, 15, 8, 34)}, "platform_prices": []})
            later_spool, sent[:] = {}, []
            with redirect_stdout(io.StringIO()):
                for hour in (12, 13):
                    main._service_watch(later_spool, datetime(2026, 10, 16, hour, 30), 4150.0, False, 270_000.0, markets)
            self.assertIn("out of reach since 21 Mehr, 21:00", sent[0], "dated from the record, not the spool")
            # once a run has seen Neon answer, a later outage is dated by its own runs
            mirror.reachable = lambda: True
            seen_ok = {}
            with redirect_stdout(io.StringIO()):
                main._service_watch(seen_ok, datetime(2026, 10, 20, 8, 30), 4150.0, False, 270_000.0, markets)
                mirror.reachable = lambda: False
                sent[:] = []
                for hour in (9, 10):
                    main._service_watch(seen_ok, datetime(2026, 10, 20, hour, 30), 4150.0, False, 270_000.0, markets)
            self.assertIn("out of reach since 23 Mehr", sent[0], "the spool's own reading of 10-15 dates it")
            self.assertIn("::notice title=service::Service: the database out of reach since 21 Mehr, 21:00.",
                          out.getvalue())
        finally:
            mirror.reachable, mirror.unreachable_reason, mirror.built_at, ts.send_service, main.save_state = real

    def test_55_an_old_news_item_is_not_stored_again(self):
        """The ingestion's dedup looked back 24 hours while the feeds keep items for weeks, so 330 of 2,294 rows
        from 09-22 were re-inserts (SP_C_HANDOFF.md 33.3, N1). It now asks which of the keys it fetched are
        stored, whatever their age (SP_D_HANDOFF.md section 45)."""
        import inspect as _inspect
        from collector.news import ingest
        from database import repository as repo
        from database.models import NewsEvent
        s = _test_get_session()
        try:
            s.query(NewsEvent).filter(NewsEvent.dedup_key.like("kpi55-%")).delete(synchronize_session=False)
            old = NOW - timedelta(days=30)
            s.add(NewsEvent(timestamp=old, source="goldbroker.com", dedup_key="kpi55-old", raw_headline="a month old",
                            event_type="UNKNOWN", relevance="UNKNOWN", classification_method="KEYWORD",
                            processed_at=old, created_at=old))
            s.commit()
        finally:
            s.close()
        real = repo.get_session
        try:
            repo.get_session = _test_get_session          # the repository's own binding, as test_38 does
            self.assertEqual(repo.get_stored_dedup_keys({"kpi55-old", "kpi55-new", None}), {"kpi55-old"})
            self.assertEqual(repo.get_stored_dedup_keys(set()), set())
        finally:
            repo.get_session = real
        body = _inspect.getsource(ingest.run_news_ingestion)
        self.assertIn("get_stored_dedup_keys(fetched_keys)", body)
        self.assertNotIn("hours=", body, "no time window")
        s = _test_get_session()
        try:
            s.query(NewsEvent).filter(NewsEvent.dedup_key.like("kpi55-%")).delete(synchronize_session=False)
            s.commit()
        finally:
            s.close()

    def test_56_one_money_reading_in_every_message(self):
        """Direction's money, the net as a share of buying and selling, and the money as times the usual week
        disagreed on 16% of days, and on 2026-10-03 itself: normal against unusual (SP_D_HANDOFF.md 46.1).
        gold_demand keeps the one reading; Direction, the evening and the room's report word it through
        alerts/gold_funds (section 47)."""
        import inspect as _inspect
        import json as _json
        import main
        from analysis import gold_demand as g
        from alerts import gold_funds, telegram_direction, telegram_paper
        from analysis.direction import DirectionPanel
        seed = _json.load(open(os.path.join(main.SEED_DIR, "gold_fund_daily.json"), encoding="utf-8"))["days"]
        days = [d for d in sorted(seed) if d <= "2026-10-03"]       # the week rd_money_week.py read
        dm = g.assess(days, [seed[d][:4] for d in days])
        net = [seed[d][0] - seed[d][2] for d in days]
        self.assertAlmostEqual(dm["money"]["value"], sum(net[-7:]) / (7 * sum(net[-257:-7]) / 250), places=9,
                               msg="the 7 days' net against 7 times the mean daily net of the 250 days before")
        self.assertEqual((dm["as_of"], dm["money"]["state"]), ("2026-10-03", "HIGH"))   # rd_money_week.py: rank 92%
        self.assertIn("usual_phrase", _inspect.getsource(telegram_direction._demand))
        self.assertIn("gold_funds import block", _inspect.getsource(telegram_paper.demand_block))
        self.assertIn("gold_funds import block", _inspect.getsource(main._evening_fallback))
        panel = DirectionPanel()
        panel.demand, panel.computed_at = dm, "2026-10-04T05:00:00"
        direction = telegram_direction._demand(panel)
        evening = "\n".join(gold_funds.block(dm))
        said = f"{dm['net_rial'] / 1e10:,.0f}B toman in, {dm['money']['value']:.1f} times the usual week"
        for text in (direction, evening):
            self.assertIn(said, text)
        self.assertIn("more than in 9 of 10 weeks", direction)
        self.assertIn("above the normal range", evening)

    def test_57_the_phone_reads_the_seeds_funds_and_its_live_rows_stay_research(self):
        """The phone's funds are the seed's, گنج included (SP_D_HANDOFF.md section 48), so production's history
        and the phone's days stay one series. Its live read of the session is asked only from 12:00 to 18:15
        Tehran, Saturday to Wednesday, and is stored as "tsetmc_live", which no production reader asks for."""
        import json as _json
        import re as _re
        import sys as _sys
        from datetime import datetime as _dt
        _sys.path.insert(0, str(REPO / "iran_node"))
        import node
        flows = _json.loads((REPO / "src" / "seed" / "gold_fund_flows.json").read_text(encoding="utf-8"))
        daily = _json.loads((REPO / "src" / "seed" / "gold_fund_daily.json").read_text(encoding="utf-8"))
        codes = {c for c, _s in node.GOLD_FUNDS}
        self.assertEqual(codes, set(flows["funds"]), "the phone's funds are the buyer-power seed's")
        self.assertEqual(codes, set(daily["funds"]), "and the demand seed's")
        self.assertNotIn("51200575796028449", codes | set(flows["funds"]) | set(daily["funds"]),
                         "no saffron anywhere (owner, 2026-10-18: 'take it out completely'; section 49)")
        self.assertIn("58514988269776425", codes, "گنج")
        asked = []
        real = node.requests.get

        class _R:
            def __init__(self, data):
                self.data = data

            def json(self):
                return self.data

            def raise_for_status(self):
                return None

        def fake(url, **k):
            asked.append(url)
            code = url.split("/")[-1] if "ClosingPrice" in url or "Fund" in url else url.split("/")[-3]
            if "ClientType" in url:
                return _R({"clientType": {key: 1.0 for key in node.LIVE_FLOW_KEYS}})
            if "GetETFByInsCode" in url:
                return _R({"etf": {"insCode": code, "deven": 20261018, "hEven": 130102, "pRedTran": 696212.0,
                                   "pSubTran": 699377.0, "iClose": 0}})
            traded = 0.0 if code == node.GOLD_FUNDS[0][0] else 5e6
            return _R({"closingPriceInfo": {"dEven": 20261018, "hEven": 130500, "pDrCotVal": 712000.0,
                                            "qTotTran5J": traded, "qTotCap": traded * 712000, "zTotTran": 900,
                                            "priceYesterday": 712879.0, "noise": "dropped"}})
        node.requests.get = fake
        try:
            self.assertEqual(node.read_tsetmc_live(tehran=_dt(2026, 10, 22, 13, 0)), [], "Thursday")
            self.assertEqual(node.read_tsetmc_live(tehran=_dt(2026, 10, 18, 11, 59)), [], "before the session")
            self.assertEqual(node.read_tsetmc_live(tehran=_dt(2026, 10, 18, 18, 16)), [], "after it")
            self.assertEqual(asked, [], "nothing is asked outside the session")
            rows = node.read_tsetmc_live(tehran=_dt(2026, 10, 18, 13, 5))
            asked.clear()
            quarter = node.read_tsetmc_live(tehran=_dt(2026, 10, 18, 13, 20))
            self.assertFalse(any("GetETFByInsCode" in u for u in asked), "no NAV at the :15 and :45 reads")
            self.assertNotIn("nav_pRedTran", quarter[0]["payload"])

            # a session lost to TSETMC says why in one ERROR row (11-03 left no trace; SP_D_HANDOFF.md section 95)
            class _Refused(Exception):
                response = type("Response", (), {"status_code": 429})()

            def refusing(url, **k):
                code = url.split("/")[-1] if "ClosingPrice" in url else url.split("/")[-3]
                if code == node.GOLD_FUNDS[1][0]:
                    raise node.requests.exceptions.ReadTimeout("slow")
                if code != node.GOLD_FUNDS[2][0]:
                    raise _Refused("429 Too Many Requests")
                return fake(url, **k)
            node.requests.get = refusing
            lost = node.read_tsetmc_live(tehran=_dt(2026, 11, 3, 13, 0))
        finally:
            node.requests.get = real
        self.assertEqual(len(rows), len(node.GOLD_FUNDS) - 1, "a fund with no trade yet gives no row")
        self.assertNotIn("ERROR", {r["status"] for r in rows}, "a fund with no trade yet is not a failure")
        self.assertEqual([r["status"] for r in lost], ["OK", "ERROR"])
        n = len(node.GOLD_FUNDS)
        self.assertEqual(lost[1]["instrument"], "LIVE")
        self.assertEqual(lost[1]["detail"], f"{n - 1} of {n} funds not read: ReadTimeout x1, _Refused 429 x{n - 2};"
                                            " NAV not read: _Refused 429 x1", "the fund read still has its row")
        self.assertEqual({r["source"] for r in rows}, {"tsetmc_live"})
        self.assertEqual(set(rows[0]["payload"]), set(node.LIVE_FLOW_KEYS) | set(node.LIVE_PRICE_KEYS)
                         | {f"nav_{k}" for k in node.LIVE_NAV_KEYS}, "the NAV at the :00 and :30 reads")
        self.assertEqual((rows[0]["payload"]["nav_pRedTran"], rows[0]["payload"]["nav_pSubTran"]), (696212.0, 699377.0))
        self.assertEqual(rows[0]["detail"], "20261018-130500")
        # production asks the node's table by exact source, and never for the live rows
        callers = []
        for path in (REPO / "src").rglob("*.py"):
            callers += _re.findall(r'get_node_rows\(\w+, "(\w+)"', path.read_text(encoding="utf-8"))
        self.assertTrue(callers)
        self.assertNotIn("tsetmc_live", callers)

    def test_58_the_old_signal_alert_is_parked_not_removed(self):
        """Owner, 2026-10-18: "can we just park it, i mean switch it off, and wait things to be cleared up? im
        cautious so we dont miss anything we built before" (SP_D_HANDOFF.md section 50). The switch is the one
        that gates the BUY/SELL alert; the decision is still made and recorded, and a signal not sent is
        logged."""
        import inspect as _inspect
        import json as _json
        import main
        cfg = _json.loads((REPO / "config" / "config.json").read_text(encoding="utf-8"))
        self.assertIs(cfg["email"]["send_alerts"], False)
        self.assertIn("signal_alerts_parked_2026_10_18", cfg["email"])
        body = _inspect.getsource(main.main)
        gate = body.index('should_send_alert = bool(signal and signal["signal"] in ("BUY", "SELL") and '
                          'email_cfg.get("send_alerts", False))')
        self.assertLess(body.index('state["alert_history"].append'), gate, "the signal is recorded before the gate")
        self.assertIn("parked, not sent", body[gate:gate + 600])
        self.assertIn("_send_buy_signal(markets", body[gate:], "the alert's code is kept, behind the switch")

    def test_59_only_scheduled_runs_save_state_and_they_run_one_at_a_time(self):
        """The external audit's A3, A4, A7 (SP_D_HANDOFF.md section 52): a user's run restored the state and saved
        it back after a scheduled run had saved a newer one, and its reading became the next scheduled run's
        previous premium. State and the mirror are restored by every run and saved by scheduled runs alone,
        also after a failed step, under the restore steps' own paths and keys; scheduled runs queue."""
        import re as _re
        text = (REPO / ".github" / "workflows" / "gold-monitor.yml").read_text(encoding="utf-8").replace("\r\n", "\n")
        blocks = {b.split("\n", 1)[0].strip(): b for b in text.split("\n      - name: ")[1:]}

        def field(block, name):
            m = _re.search(rf"^ +{name}: (.+)$", block, _re.M)
            return m.group(1).strip() if m else None

        def paths(block):
            m = _re.search(r"path: \|\n((?: {12}\S+\n)+)", block + "\n")
            return m.group(1).split() if m else [field(block, "path")]
        scheduled = "(github.event_name == 'schedule' || github.event.inputs.mode == 'analyze')"
        for restore, save in (("Restore State", "Save State"), ("Restore the record mirror", "Save the record mirror")):
            r, w = blocks[restore], blocks[save]
            self.assertEqual(field(r, "uses"), "actions/cache/restore@v4", restore)
            self.assertEqual(field(w, "uses"), "actions/cache/save@v4", save)
            self.assertEqual(paths(w), paths(r), "one list of paths, one cache")
            self.assertEqual(field(w, "key"), field(r, "key"))
            self.assertTrue(field(w, "if").startswith(f"always() && {scheduled}"), field(w, "if"))
        self.assertEqual(field(blocks["Save State"], "if"), f"always() && {scheduled}", "state is always saved")
        self.assertEqual(field(blocks["Save the record mirror"], "if"),
                         f"always() && {scheduled} && hashFiles('record_mirror.sqlite') != ''",
                         "the mirror only once it exists (section 54)")
        names = list(blocks)
        self.assertGreater(names.index("Save State"), names.index("Execute"))
        concurrency = text.split("\nconcurrency:\n", 1)[1].split("\n\n", 1)[0]
        self.assertIn(f"{scheduled} && 'gold-monitor-scheduled'", concurrency)
        self.assertIn("github.run_id", concurrency, "a user's run is never held up")
        self.assertIn("cancel-in-progress: false", concurrency)

    def test_60_the_phone_sets_a_refused_row_aside_and_stops_asking_for_closed_days(self):
        """The external audit's A9 (SP_D_HANDOFF.md section 52): a row Neon refused for its content stopped the
        queue behind it for good; Thursdays, Fridays and holidays were asked for every hour for a week. A refused
        row (SQLSTATE 22 or 23) is set aside and the rest go on; anything else still stops the queue; no closed
        day is asked on Thursday or Friday, and a day still without a record 3 days on is not asked again."""
        import io
        import json as _json
        from contextlib import redirect_stdout
        import sys as _sys
        import tempfile
        from datetime import datetime as _dt
        _sys.path.insert(0, str(REPO / "iran_node"))
        import node

        class _R:
            def __init__(self, status, body):
                self.status_code, self.body = status, body
                self.text = _json.dumps(body)

            def json(self):
                return self.body
        tmp = tempfile.mkdtemp()
        saved = {k: getattr(node, k) for k in ("SPOOL", "REJECTED", "LOG", "STATE_FILE", "LOCK", "ENV_FILE", "settings",
                                                 "read_daric", "read_wallgold", "read_goldika", "read_tsetmc", "read_tsetmc_live",
                                                 "read_tgju_live", "read_etfbaz")}
        real_post, real_session = node.requests.post, node.requests.Session
        try:
            for k, name in (("SPOOL", "spool"), ("REJECTED", "rejected"), ("LOG", "log"), ("STATE_FILE", "state"),
                            ("LOCK", "lock")):
                setattr(node, k, os.path.join(tmp, name))
            node.ENV_FILE = os.path.join(tmp, "env")
            open(node.ENV_FILE, "w").write("NEON_URL=postgresql://u:p@h/db\nNODE=t\n")
            rows = [{"source": "daric", "instrument": f"R{k}", "bid": None, "ask": None, "value": float(k),
                     "status": "OK", "detail": None, "payload": None} for k in range(4)]
            node.read_daric = lambda: rows[0]
            node.read_wallgold, node.read_goldika = (lambda: dict(rows[0], instrument="W")), (lambda: dict(rows[0], instrument="G"))
            # the comparison pages went on 2026-10-30 (SP_D_HANDOFF.md 73.9): the other rows come as live reads
            node.read_tsetmc = lambda remember=True, any_minute=False: []
            node.read_tsetmc_live = lambda any_minute=False: rows[1:]
            node.read_tgju_live, node.read_etfbaz = (lambda: []), (lambda: [])      # the production fallbacks (130.11): read, not under test here
            answers = {"R1": _R(400, {"code": "22P02", "message": "invalid input"})}
            node.requests.post = lambda url, **k: answers.get(_json.loads(k["data"])["params"][2], _R(200, {}))

            class _Session:     # the run sends over one connection (130.17): the same answers, through a session
                def __enter__(self):
                    return self

                def __exit__(self, *a):
                    return False

                post = staticmethod(node.requests.post)
            node.requests.Session = _Session
            with redirect_stdout(io.StringIO()):
                self.assertEqual(node.main([]), 0)
            self.assertEqual(node.load_spool(), [], "the other rows went")
            refused = [_json.loads(l) for l in open(node.REJECTED, encoding="utf-8")]
            self.assertEqual([r["instrument"] for r in refused], ["R1"])
            answers["R0"] = _R(402, {"message": "Your project has exceeded the data transfer quota"})
            with redirect_stdout(io.StringIO()):
                self.assertEqual(node.main([]), 2)
            self.assertEqual(len(node.load_spool()), 6, "the quota stops the queue: everything waits")
        finally:
            node.requests.post = real_post
            node.requests.Session = real_session
            for k, v in saved.items():
                setattr(node, k, v)
        asked = []
        real_get = node.requests.get
        node.STATE_FILE = os.path.join(tmp, "state2")

        class _Clock:
            @staticmethod
            def now(tz=None):
                return _dt(2026, 10, 24, 6, 0, tzinfo=tz)       # Saturday 09:30 Tehran, minute < 15 after shift
        real_dt = node.datetime
        try:
            node.requests.get = lambda url, **k: asked.append(url) or _R(200, {"clientType": None})
            node.datetime = _Clock
            node.read_tsetmc(remember=True, any_minute=True)
            days = {u.rsplit("/", 1)[-1] for u in asked}
            self.assertNotIn("20261022", days, "Thursday")
            self.assertNotIn("20261023", days, "Friday")
            done = _json.load(open(node.STATE_FILE))["tsetmc_done"]
            self.assertTrue(all(k[:8] <= "20261021" for k in done), "only days 3 or more days old are given up")
            self.assertTrue(any(k.startswith("20261021:") for k in done))
        finally:
            node.requests.get, node.datetime = real_get, real_dt
            node.STATE_FILE = saved["STATE_FILE"]

    def test_61_the_audits_small_defects_stay_fixed(self):
        """The external audit's A15 (SP_D_HANDOFF.md section 53): PAPER's apply dropped the room's fund units and
        its share ignored them; the deep threshold counted a premium as a discount of the same size; one rule
        had two numbers (14 and 15 funds); Yahoo's yesterday's close passed as the spot price; and the fixed
        Tehran offset is checked against the tz database wherever one is present."""
        import inspect as _inspect
        from datetime import datetime as _dt, timedelta as _td
        from analysis import bubble_position as bp, gold_demand, paper, room
        from collector import kitco
        import timeutil
        book = paper.Book(cash=1e9, grams=10, units=5.0)
        for action in ("BUY", "SELL", "HOLD"):
            after = paper.apply(book, paper.Decision(action, 1 if action != "HOLD" else 0, 2e8, "t"))
            self.assertEqual(after.units, 5.0, action)
        self.assertAlmostEqual(book.share(2e8, fund_price=4e8), 2e9 / (1e9 + 2e9 + 2e9))
        t0 = _dt(2026, 9, 1)
        discounts = [(t0 + _td(hours=k), "scheduled", -(1 + k % 50) / 10) for k in range(200)]
        premiums = [(t0 + _td(hours=300 + k), "scheduled", +(1 + k % 50) / 10) for k in range(40)]
        self.assertEqual(bp.deep_discount_threshold(discounts + premiums), bp.deep_discount_threshold(discounts),
                         "a premium is not a discount of the same size")
        self.assertIs(room.FLOW_MIN_FUNDS, gold_demand.MIN_FUNDS, "one count of funds for a day")
        self.assertNotIn("previousClose", _inspect.getsource(kitco._try_yahoo_finance).split('"""')[-1])
        try:
            from zoneinfo import ZoneInfo
            tehran = ZoneInfo("Asia/Tehran")
        except Exception:
            tehran = None                  # no tz database here: the fixed offset is all there is
        if tehran is not None:
            for day in (_dt(2026, 3, 22, 12), _dt(2026, 6, 21, 12), _dt(2026, 10, 18, 12), _dt(2027, 1, 1, 12)):
                self.assertEqual(day.replace(tzinfo=tehran).utcoffset(), timeutil.TEHRAN_UTC_OFFSET, day)

    def test_62_the_funds_reach_every_message_and_say_why_when_not(self):
        """SP_D_HANDOFF.md section 54. tablokhani timed out from GitHub's runner on 7 of 16 runs of 2026-10-21 and
        the evening's funds block went out empty on three nights of four, saying nothing. Now: a longer read and a
        retry; one read a run, kept; the day's last complete reading kept in state for a run whose own read
        fails; the reason printed when there is none; Direction shows the same stand-in. And UPDATE keeps the
        three cheapest as its basis without the database, and the box's targets add up from its shown edges."""
        import inspect as _inspect
        from datetime import datetime as _dt
        import main
        from alerts import telegram_direction, telegram_paper
        from analysis import bubble_position as bp, gold_demand
        from collector import tablokhani as tk
        self.assertGreaterEqual(tk.TIMEOUT[1], 30)
        self.assertGreaterEqual(tk.TRIES, 2)
        calls, real = [], tk.requests.get

        def down(url, **k):
            calls.append(url)
            raise tk.requests.exceptions.ReadTimeout("slow")
        tk._last = None
        tk.requests.get = down
        try:
            first = tk.collect()
            n = len(calls)
            again = tk.collect()
        finally:
            tk.requests.get, tk._last = real, None
        self.assertEqual(n, 2 * tk.TRIES, "both endpoints, each tried TRIES times")
        self.assertIs(again, first, "a run does not wait for a failed read twice")
        flows = {f: (1e12, 4000.0, 0.9e12, 2000.0) for f in tk.GOLD_FUNDS}
        now = _dt(2026, 10, 21, 17, 30)                                     # 21:00 Tehran
        state = {}
        saved = tk.collect
        try:
            tk.collect = lambda: {"flows": flows, "errors": []}
            main._keep_funds_reading(state, _dt(2026, 10, 21, 16, 30))      # 20:00 Tehran, complete
            tk.collect = lambda: {"flows": {}, "errors": ["smart-money-averages: ReadTimeout"]}
            demand, source = main._funds_stand_in(now, state)
            self.assertTrue(demand and source == "tablokhani's reading of 20:00", source)
            stale = {main.FUNDS_KEPT: dict(state[main.FUNDS_KEPT], at="2026-10-20T16:30:00")}
            demand, source = main._funds_stand_in(now, stale)
            self.assertEqual(demand, {})
            self.assertIn("smart-money-averages: ReadTimeout", source, "the reason, printed")
        finally:
            tk.collect = saved
        self.assertIn("gold funds {('yes, ' + source) if funds else ('no: ' + source)}",
                      _inspect.getsource(main._evening_fallback))
        self.assertIn("_funds_stand_in(now, load_state())", _inspect.getsource(main._send_direction_report))
        self.assertIn('dm.get("label")', _inspect.getsource(telegram_direction._demand))
        self.assertIn("_keep_funds_reading(state, now)", _inspect.getsource(main.main))
        self.assertIsNotNone(gold_demand.MIN_FUNDS)
        # UPDATE's basis without the database: the index, ranks absent
        M = 1e7
        prices = {"A": 25.70, "B": 25.80, "WallGold": 25.80, "D": 25.82, "E": 26.12}
        markets = {k: {"status": "OK", "price": v * M} for k, v in prices.items()}
        val = bp.resolve_relative_valuation(None, markets=markets, fair_price=26.36 * M)
        self.assertEqual((val.basis_count, val.status), (1, "INSUFFICIENT_DATA"))
        self.assertAlmostEqual(val.gap, (25.80 / 26.36 - 1) * 100, places=2)
        self.assertIsNone(val.bigger_than)
        # the box: its targets from the edges as shown
        found = {"ranges": [(_dt(2026, 10, 1).date(), _dt(2026, 10, 15).date(), 252_655_000.0, 267_390_000.0, True)],
                 "tests": [], "flag": None, "events": []}
        lines = telegram_paper.pattern_lines(found)
        self.assertEqual(lines[1:], ["  Close above 26.74M: opens the road to 28.21M",
                                     "  Close below 25.27M: may lead to 23.80M"])
        self.assertIn("% drop: on days like today", _inspect.getsource(telegram_direction._buy_or_wait))

    def test_63_one_vocabulary_on_every_surface_and_the_chart(self):
        """The owner's answers of 2026-10-22 on the contradictions of 26 Mehr (SP_D_HANDOFF.md 54.6, 55): "50D EMA"
        and "50D MA" named apart; one decimal; "was"; the box on closes with its highest high; the prices labelled
        by basis and the chart's words the messages' words; "parity" for "fair value"; Persian dates everywhere."""
        import inspect as _inspect
        import re as _re
        from datetime import date as _date
        from alerts import chart, helpers, telegram_direction, telegram_paper
        from caluclator import patterns
        # parity: no reader-facing "fair value" left in the Telegram surfaces (comments aside)
        for path in (REPO / "src" / "alerts").glob("telegram*.py"):
            code = "\n".join(l for l in path.read_text(encoding="utf-8").splitlines() if not l.strip().startswith("#"))
            strings = _re.findall(r'f?"[^"\n]*"', code)
            self.assertFalse([x for x in strings if "fair value" in x.lower()], path.name)
        # Persian dates: the shared footer, the chart's axis
        self.assertRegex(helpers.format_timestamp(), r"^\d{1,2} [A-Z][a-z]+ 14\d\d, \d\d:\d\d$")
        self.assertIn("persian_day(ds[t])", _inspect.getsource(chart.render))
        self.assertNotIn('strftime("%m-%d")', _inspect.getsource(chart.render))
        # the averages named apart, on the chart as in the messages
        render = _inspect.getsource(chart.render)
        self.assertIn('label="20D EMA"', render)
        self.assertIn('label="50D EMA"', render)
        trend = _inspect.getsource(telegram_direction._trend)
        self.assertIn("'20D EMA'", trend)
        self.assertIn("'50D EMA'", trend)
        watch = _inspect.getsource(telegram_direction._watch)
        self.assertIn("its 50D MA", watch)
        code = [l for l in (watch + trend).splitlines() if not l.strip().startswith("#")]
        self.assertFalse([l for l in code if "50-day" in l], "no 50-day left in the words")
        self.assertIn("(market, tgju)", _inspect.getsource(telegram_direction._head))
        # the evening in the same words, and the chart's marks named as the caption names them
        reading = {"price": 258_900_000.0, "live": True, "as_of": _date(2026, 10, 17), "phase": "MARKUP",
                   "channel": None, "swing": None, "trend_lines": {"support": 230_000_000.0, "resistance": 278_500_000.0},
                   "ema20": (1.04, 2.2), "ema50": (7.71, 9.2),
                   "patterns": {"ranges": [(_date(2026, 9, 29), _date(2026, 10, 17), 252_700_000.0, 267_400_000.0, True)],
                                "tests": [_date(2026, 10, 13)], "flag": None, "events": [], "box_high": 268_400_000.0}}
        text = _re.sub(r"</?[bi]>", "", telegram_paper.build_evening_message(_date(2026, 10, 18), reading))
        self.assertIn("1.0% above the 20D EMA (was 2.2%), 7.7% above the 50D EMA", text)
        self.assertIn("Touched the 20D EMA on 21 Mehr", text)
        self.assertIn("In a box since 7 Mehr: closes between 25.27M and 26.74M (highest high 26.84M)", text)
        self.assertIn("Support trend line 23.00M, resistance trend line 27.85M", text)
        self.assertEqual((patterns.name("EMA20 TEST"), patterns.name("RANGE BREAKOUT")), ("20D EMA touch", "box breakout"))
        # a box's break is told, without a rate, for two weeks (section 56): 29 Mehr's close above 26.74M
        broke = {"ranges": [(_date(2026, 9, 29), _date(2026, 10, 20), 252_700_000.0, 267_400_000.0, False)],
                 "tests": [], "flag": None, "as_of": _date(2026, 10, 21),
                 "events": [(_date(2026, 10, 21), "RANGE BREAKOUT", 267_400_000.0, 282_100_000.0, 252_700_000.0)]}
        self.assertEqual(telegram_paper.pattern_lines(broke),
                         ["Broke up out of the box (25.27M-26.74M) on 29 Mehr: target 28.21M while above 25.27M"])
        later = dict(broke, as_of=_date(2026, 11, 8))
        self.assertEqual(telegram_paper.pattern_lines(later), [], "told for two weeks")
        levels = _inspect.getsource(telegram_direction._levels)
        self.assertIn('f"Resistance level {', levels)
        self.assertIn('f"Support level {', levels)

    def test_64_no_telegram_surface_uses_a_word_the_vocabulary_forbids(self):
        """The owner, 2026-10-29: "we had agreed upon a wording list ... is there a dict list to be referenced?"
        The list is the vocabulary table in skills/telegram-product.md; its rows marked "test" are enforced here
        over the text the Telegram surfaces and the chart write (docstrings and comments aside). The parked
        legacy alert (alerts/telegram.py, helpers' SP-A blocks) is left to SP-E (SP_D_HANDOFF.md section 64); the
        e-mails were removed on 2026-11-04 (section 92)."""
        import ast
        import re as _re
        root = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
        with open(os.path.join(root, "skills", "telegram-product.md"), encoding="utf-8") as f:
            table = f.read()
        rows = [[c.strip() for c in line.strip().strip("|").split("|")]
                for line in table.split("### Vocabulary", 1)[1].split("\n## ", 1)[0].splitlines()
                if line.startswith("|") and not line.startswith("|---")][1:]
        never = sorted({w.strip() for r in rows if len(r) == 4 and r[3] == "test" for w in r[2].split(",")})
        self.assertIn("parity", never)
        self.assertIn("fair value", never)
        self.assertGreaterEqual(len(never), 12)
        surfaces = ("telegram_update_v1", "telegram_analyze", "telegram_signal", "telegram_service",
                    "telegram_direction", "telegram_paper", "telegram_pulse", "gold_funds", "chart", "telegram_lens",
                    "telegram_nightly")
        found = []
        for module in surfaces:
            path = os.path.join(root, "src", "alerts", f"{module}.py")
            with open(path, encoding="utf-8") as f:
                tree = ast.parse(f.read())
            docstrings = {id(n.value) for n in ast.walk(tree) if isinstance(n, ast.Expr)
                          and isinstance(n.value, ast.Constant)}
            for node in ast.walk(tree):
                if isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in docstrings:
                    for word in never:
                        if _re.search(rf"\b{_re.escape(word)}\b", node.value, _re.IGNORECASE):
                            found.append(f"{module}:{node.lineno} {word!r} in {node.value[:50]!r}")
        self.assertEqual(found, [])

    def test_65_the_two_kinds_of_platform_have_one_definition(self):
        """The owner, 2026-10-29: two kinds of platform, grams and gold products ("Eligold - Hoorgold - Parasteh
        and Mio gold"). One definition (platforms.py). The where-to-buy list and the BUY's second platform filter on the
        grams (SP_D_HANDOFF.md 65); the discount, since 2026-11-08, on the index (test_76)."""
        import inspect as _inspect
        import platforms
        import main
        from analysis import analyze_report, bubble_position, confirmation
        from alerts import telegram_signal, telegram_update_v1
        self.assertEqual(platforms.PRODUCT_PLATFORMS, {"Eligold", "HoorGold", "Parasteh", "MioGold"})
        self.assertTrue(platforms.is_gram("Invi"), "Invi is a gram platform (owner, 2026-10-29)")
        root = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "src")
        defined = []
        for folder, _dirs, files in os.walk(root):
            for f in files:
                if f.endswith(".py"):
                    with open(os.path.join(folder, f), encoding="utf-8") as fh:
                        if "PRODUCT_PLATFORMS =" in fh.read():
                            defined.append(f)
        self.assertEqual(defined, ["platforms.py"], "one definition")
        self.assertIn("is_gram(name)", _inspect.getsource(confirmation.second_gap_series))
        self.assertIn("is_index(name)", _inspect.getsource(bubble_position._basis_series))
        self.assertIn("is_index(name)", _inspect.getsource(analyze_report))
        self.assertIn("index_markets(markets)", _inspect.getsource(bubble_position.resolve_relative_valuation))
        self.assertIn("index_markets(markets)", _inspect.getsource(main._evaluate_deep_discount_push))
        self.assertIn("gram_markets(markets)", _inspect.getsource(telegram_update_v1._cheapest_platforms))
        self.assertIn("gram_markets(markets)", _inspect.getsource(telegram_signal))
        # the BUY's second platform is a gram platform even when a gallery quotes lower
        markets = {"MioGold": {"status": "OK", "price": 90.0}, "HoorGold": {"status": "OK", "price": 91.0},
                   "Milli": {"status": "OK", "price": 95.0}, "Goldika": {"status": "OK", "price": 97.0}}
        self.assertEqual(confirmation.second_cheapest(markets, 100.0)[0], "Goldika")

    def test_66_the_outages_writes_are_held_for_review_when_neon_returns(self):
        """The owner, 2026-10-30: "we should only write back the data we will use and is trustworthy, not
        everything that we have collected so far ... clean up, and once confirmed move it to neon." The write-back
        waits for config spool.write_back; the SERVICE notice says the writes are held (SP_D_HANDOFF.md 70)."""
        import io
        import json
        import tempfile
        from contextlib import redirect_stdout
        from datetime import datetime
        import main
        from alerts.telegram_service import build_message
        from persistence import spool
        with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "config", "config.json"),
                  encoding="utf-8") as f:
            # confirmed by the owner on 2026-10-30: readings, observations and daily inputs; news held (73)
            self.assertEqual(json.load(f)["spool"]["write_back"],
                             ["reading", "observation", "candles", "forecast", "message"])
        self.assertEqual(main._write_back_kinds(), {"reading", "observation", "candles", "forecast", "message"})
        folder = tempfile.mkdtemp()
        os.environ["RECORD_SPOOL_FILE"] = os.path.join(folder, "spool.jsonl")
        self.addCleanup(os.environ.pop, "RECORD_SPOOL_FILE", None)
        spool.hold("news", {"dedup_key": "kpi66", "timestamp": datetime(2026, 10, 20)})
        asked = []
        real = main.get_session
        try:
            main.get_session = lambda: asked.append(1)
            with redirect_stdout(io.StringIO()) as out:
                main._flush_spool({"spool": {"write_back": False}})
        finally:
            main.get_session = real
        self.assertEqual(asked, [], "the database is not even opened")
        self.assertEqual(len(spool.held()), 1, "the write stays held")
        self.assertIn("kept for review, not written back", out.getvalue())
        self.assertTrue(main._write_back_on({}), "without the key, as before")
        record = {"since": "2026-11-01T02:30:00", "was_since": "2026-10-13T17:30:00"}
        text = build_message("database", "back", record, datetime(2026, 11, 1, 3, 30),
                             kept={"reading": 300, "news": 400}, left={"reading": 300, "news": 400},
                             held_for_review=True)
        self.assertIn("held for a check before they are written", text)
        self.assertNotIn("still being written", text)
        # only some kinds: news alone held, the database not opened, and the notice says what was kept
        asked.clear()
        try:
            main.get_session = lambda: asked.append(1)
            with redirect_stdout(io.StringIO()) as out:
                main._flush_spool({"spool": {"write_back": ["reading", "observation", "candles"]}})
        finally:
            main.get_session = real
        self.assertEqual((asked, len(spool.held())), ([], 1), "nothing of the kinds written back is held")
        self.assertIn("held writes of other kinds kept", out.getvalue())
        text = build_message("database", "back", record, datetime(2026, 11, 1, 3, 30),
                             kept={"reading": 300, "news": 400}, left={}, held_kinds={"news"})
        self.assertIn("Kept meanwhile: 300 readings, now written.", text)
        self.assertIn("400 news items kept for a check, not written.", text)
        # a flush keeps the entries it is told to keep, after the ones it could not write
        held = spool.held()
        written = spool.flush(None, {}, [], keep=held)
        self.assertEqual((written, spool.held()), ((0, 0, 0), held))

    def test_67_the_records_keys_are_the_ones_the_code_checks_and_a_refused_write_fails_alone(self):
        """The audit's A8 (SP_D_HANDOFF.md section 89): a unique key on each table of the record, the keys
        repository.spool_writers already checks, so the database holds what the code assumes. A write a key
        refuses fails alone and is never held for a write-back: an IntegrityError is a row refused, not the
        database out of reach. NULLS NOT DISTINCT (a resent Daric row) was tested on a Neon branch; SQLite has it not."""
        import inspect
        import io
        import tempfile
        from contextlib import redirect_stdout
        from sqlalchemy import UniqueConstraint
        from sqlalchemy.exc import IntegrityError
        from database import repository as repo
        from database.models import IranNodeReading, PriceObservation
        from persistence import spool
        keys = {name: sorted((k.name, tuple(c.name for c in k.columns)) for k in table.constraints
                             if isinstance(k, UniqueConstraint))
                for name, table in Base.metadata.tables.items()}
        expected = {
            "market_snapshots": ("uq_market_snapshots_reading", ("timestamp", "collection_mode")),
            "platform_prices": ("uq_platform_prices_snapshot_platform", ("snapshot_id", "platform_name")),
            "price_observations": ("uq_price_observations_identity", ("instrument", "source", "timestamp", "quote_side")),
            "news_events": ("uq_news_events_dedup_key", ("dedup_key",)),
            "iran_node_readings": ("uq_iran_node_readings_identity",
                                   ("node", "source", "instrument", "observed_at", "detail")),
        }
        migration = (REPO / "sql" / "neon_migration_a8_unique_keys.sql").read_text(encoding="utf-8")
        schema = (REPO / "sql" / "neon_schema.sql").read_text(encoding="utf-8")
        for table, (name, columns) in expected.items():
            self.assertEqual(keys[table], [(name, columns)], table)
            self.assertIn(f"ALTER TABLE {table} ADD CONSTRAINT {name}", migration)
            for text in (migration, schema):
                self.assertRegex(text, rf"{name}\s+UNIQUE[A-Z ]*\({', '.join(columns)}\)", table)
        writers = inspect.getsource(repo.spool_writers)
        self.assertIn("MarketSnapshot.timestamp, MarketSnapshot.collection_mode", writers)
        self.assertIn("PriceObservation.instrument, PriceObservation.source, PriceObservation.timestamp, "
                      "PriceObservation.quote_side", writers)
        self.assertIn("NewsEvent.dedup_key", writers)

        os.environ["RECORD_SPOOL_FILE"] = os.path.join(tempfile.mkdtemp(), "spool.jsonl")
        self.addCleanup(os.environ.pop, "RECORD_SPOOL_FILE", None)
        when = datetime(2026, 11, 1, 9, 0)
        observation = dict(instrument="USD/IRR", source="kpi67", timestamp=when, price=272_000.0, quote_side="SINGLE",
                           collection_mode="scheduled")
        item = {"dedup_key": "kpi67", "title": "a headline stored once", "source": "kpi67"}
        real_session = repo.get_session
        try:
            repo.get_session = _test_get_session
            with redirect_stdout(io.StringIO()):
                stored = (repo.save_price_observation(**observation), repo.save_news_event(item))
                again = (repo.save_price_observation(**observation), repo.save_news_event(item))
        finally:
            repo.get_session = real_session
        self.assertTrue(all(i > 0 for i in stored), stored)
        self.assertEqual(again, (-1, -1), "refused by the key")
        self.assertEqual(spool.held(), [], "a refused write is not held: it would be refused again at every flush")

        # the write-back: a write past its check is dropped alone, the one beside it stored
        payload = dict(observation, freshness="FRESH", collection_run_id=None)
        entries = [{"kind": "observation", "payload": payload},
                   {"kind": "observation", "payload": dict(payload, timestamp=when + timedelta(hours=1))}]
        s = _test_get_session()
        try:
            with redirect_stdout(io.StringIO()):
                result = spool.flush(s, {"observation": lambda session, p: session.add(PriceObservation(**p))}, entries)
        finally:
            s.close()
        self.assertEqual(result, (1, 1, 0), "written, dropped, left")

        # the phone: one run sends several trading days of a fund, all with the run's time; a resent day is refused
        row = dict(node="s10", source="tsetmc", instrument="CLIENTTYPE_KPI67", observed_at=when, status="OK")
        s = _test_get_session()
        try:
            s.add_all([IranNodeReading(**row, detail="20261028"), IranNodeReading(**row, detail="20261029")])
            s.commit()
            s.add(IranNodeReading(**row, detail="20261029"))
            with self.assertRaises(IntegrityError):
                s.commit()
            s.rollback()
            self.assertEqual(s.query(IranNodeReading).filter(IranNodeReading.instrument == "CLIENTTYPE_KPI67").count(), 2)
        finally:
            s.close()

    def test_68_each_pulled_reply_ends_with_its_commands_tag_and_no_push_carries_one(self):
        """The owner, 2026-11-01: "add a #xxxx [update, analyze, direction and so on] on each msg being delivered to
        tlrgm via user pull, so i can easily search and categorize" (SP_D_HANDOFF.md section 90). The tag is added
        at the send, on its own last line, so every agreed layout above it is unchanged. The worker's
        acknowledgements and every scheduled message carry none."""
        import inspect
        from alerts import telegram, telegram_analyze, telegram_direction, telegram_update_v1
        self.assertEqual(telegram.tagged("BODY", "update"), "BODY\n\n#update")
        sent = []
        modules = (telegram, telegram_analyze, telegram_direction)
        real = [m._send for m in modules] + [telegram_analyze.build_analyze_message,
                                            telegram_direction.build_direction_message]
        try:
            for m in modules:
                m._send = sent.append
            telegram_analyze.build_analyze_message = lambda report: "ANALYZE"
            telegram_direction.build_direction_message = lambda panel: "DIRECTION"
            telegram_analyze.send_analyze(None)
            telegram_direction.send_direction(None)
            telegram.send_data_unavailable(reason="Dollar rate unavailable.", tag="update")
            telegram.send_data_unavailable(reason="World gold price unavailable.")
        finally:
            for m, f in zip(modules, real):
                m._send = f
            telegram_analyze.build_analyze_message, telegram_direction.build_direction_message = real[3:]
        self.assertEqual(sent[:2], ["ANALYZE\n\n#analyze", "DIRECTION\n\n#direction"])
        self.assertTrue(sent[2].endswith("\n\n#update"), "a pulled Update that found no data")
        self.assertNotIn("#", sent[3], "a scheduled run's notice is a push")
        self.assertIn('_send(tagged(body, "update"))', inspect.getsource(telegram_update_v1.send_update_v1))
        self.assertIn('"update")', inspect.getsource(telegram.send_manual_update), "UPDATE's fallback")
        main_src = (SRC / "main.py").read_text(encoding="utf-8")
        self.assertIn('tag=None if is_scheduled else "update"', main_src)
        self.assertIn('_send(tagged(build_unavailable_message(), "analyze"))', main_src)
        worker = (SRC / "worker" / "telegram-trigger.js").read_text(encoding="utf-8")
        self.assertIn("`${statusMsg}\\n\\n#status`", worker)
        self.assertNotIn("#update", worker, "the acknowledgements carry no tag: a search would show each request twice")
        for name in ("telegram_lens", "telegram_nightly", "telegram_paper", "telegram_pulse", "telegram_service", "telegram_signal"):
            self.assertNotIn("tagged(", (SRC / "alerts" / f"{name}.py").read_text(encoding="utf-8"), name)
        self.assertNotIn("tagged(", inspect.getsource(telegram_analyze.send_push), "the deep-discount push")

    def test_69_the_forward_test_runs_beside_production_with_no_secret(self):
        """The forward test's daily line (SP_D_HANDOFF.md section 90): its own workflow, started when the 21:00
        Tehran run finishes, holding no secret and writing to the branch forward-ledger alone. The production
        workflow only declares its environment, which admits main alone."""
        flow = (REPO / ".github" / "workflows" / "forward-test.yml").read_text(encoding="utf-8")
        self.assertNotIn("secrets.", flow, "tgju, CBOE and the IMF are public: no production secret")
        self.assertIn('workflows: ["Gold Premium Monitor"]', flow)
        for hour in ("T02:", "T03:"):
            self.assertIn(f"contains(github.event.workflow_run.run_started_at, '{hour}')", flow,
                          "after the day's first run, 06:00 (02:30 UTC) or 07:00 (03:30 UTC): tgju's day candle is out by "
                          "then, not at 21:05 (section 94); both, so the cron window can move before or after the merge")
        self.assertIn("LEDGER_BRANCH: forward-ledger", flow)
        self.assertEqual(flow.count("git push"), 1)
        self.assertIn('git push -q origin "HEAD:${LEDGER_BRANCH}"', flow)
        self.assertIn("python research/engine_today.py\n", flow, "the engine as the workstation ran it")
        production = (REPO / ".github" / "workflows" / "gold-monitor.yml").read_text(encoding="utf-8")
        self.assertIn("environment: production", production)
        self.assertNotIn("forward", production, "production's workflow does not start it")
        engine = (REPO / "research" / "engine_today.py").read_text(encoding="utf-8")
        self.assertIn('FROZEN = ("Forward test v3, frozen 2026-12-11', engine, "a change to the rule opens a new version")
        self.assertIn('"shadow_ledger_v3.jsonl"', engine, "version 3 writes a ledger of its own; versions 1 and 2 are closed")
        self.assertIn("asof=g4.cpi_asof_carried", engine)
        self.assertIn("cp research/data/shadow_ledger_v3.jsonl research/data/shadow_ledger_v2.jsonl ledger/data/", flow)
        import importlib.util
        from datetime import date as _date
        spec = importlib.util.spec_from_file_location("rd_windows_read", REPO / "research" / "rd_windows_read.py")
        g4 = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(g4)
        import inspect
        self.assertIs(inspect.signature(g4.drivers).parameters["asof"].default, g4.cpi_asof,
                      "the studies keep the strict rule, so every result recorded before section 94 reproduces")
        cpi = {"2026-M07": 676.9, "2026-M08": 700.1}
        self.assertIsNone(g4.cpi_asof(cpi, _date(2026, 11, 1)), "version 1: September not published")
        self.assertEqual(g4.cpi_asof_carried(cpi, _date(2026, 11, 1)), 700.1, "version 2: August carried")
        self.assertEqual(g4.cpi_asof_carried(cpi, _date(2026, 10, 1)), 700.1, "the month two before when published")
        self.assertIsNone(g4.cpi_asof_carried(cpi, _date(2027, 3, 1)), "never more than three months further back")

    def test_70_telegram_is_the_only_channel_and_the_parked_alerts_stay_parked(self):
        """The owner, 2026-11-04: "the main platform is the tlrgm so we dont need the email thing" (SP_D_HANDOFF.md
        section 92). No mail module, import, package or secret is left. config.email's two switches still park the
        BUY/SELL alert and the daily recap on Telegram, as they did (sections 35.6, 50.1)."""
        import json
        self.assertFalse((SRC / "alerts" / "resend_mail.py").exists())
        self.assertFalse((SRC / "alerts" / "gmail.py").exists())
        for path in SRC.rglob("*.py"):
            text = path.read_text(encoding="utf-8")
            for word in ("import resend", "resend_mail", "smtplib", "send_email", "EMAIL_TO", "RESEND_API_KEY"):
                self.assertNotIn(word, text, f"{path.name}: {word}")
        self.assertNotIn("resend==", (REPO / "requirements.txt").read_text(encoding="utf-8"))
        production = (REPO / ".github" / "workflows" / "gold-monitor.yml").read_text(encoding="utf-8")
        self.assertNotIn("RESEND_API_KEY", production)
        self.assertNotIn("EMAIL_TO", production)
        with open(REPO / "config" / "config.json", encoding="utf-8") as f:
            email = json.load(f)["email"]
        self.assertIs(email["send_alerts"], False, "the old BUY/SELL alert stays parked until the owner says")
        self.assertIs(email["send_daily_recap"], False)
        main_src = (SRC / "main.py").read_text(encoding="utf-8")
        self.assertIn('email_cfg.get("send_alerts", False)', main_src)
        self.assertIn('email_cfg.get("send_daily_recap", True)', main_src)

    def test_71_the_platforms_read_are_the_eight_the_owner_kept(self):
        """The owner, 2026-11-08: Taline, Eligold and MioGold are no longer read; HoorGold stays (SP_D_HANDOFF.md section
        104). The stored history still carries the three names, so the two gold-product ones stay classified as such."""
        from collector import iran
        import platforms
        self.assertEqual({c.__name__ for c in iran.COLLECTORS},
                         {"get_milli_price", "get_goldika_price", "get_wallgold_price", "get_ayyareh_price",
                          "get_invi_price", "get_daric_price", "get_parasteh_price", "get_hoorgold_price"})
        self.assertFalse(platforms.is_gram("Eligold"))
        self.assertFalse(platforms.is_gram("MioGold"))

    def test_72_a_silent_phone_raises_a_notice_two_to_three_hours_in(self):
        """KPI Ea-9 (SP_D_HANDOFF.md section 104): on 11-08 the phone stopped at 04:30 and nothing said so for hours. Two
        runs must agree, as for every service; the phone is left unjudged while the database cannot be read. The word
        "collector": a second model read "the phone in Iran" as Iran's telephone service."""
        from analysis import service
        from alerts.telegram_service import build_message, status_line
        last = datetime(2026, 11, 8, 1, 0)                                # 04:30 Tehran
        markets = dict({f"P{k}": {"status": "OK"} for k in range(7)}, WallGold={"status": "OK"})
        state = {}

        def run(when, seen_last=last):
            return service.update(state, service.observe(4150.0, False, 270_000.0, markets, True, "", None,
                                                         phone_last=seen_last, now=when), when)

        self.assertEqual(run(last + timedelta(minutes=50)), [], "within the hour")
        self.assertEqual(run(last + timedelta(minutes=110)), [], "one run is not enough")
        down = run(last + timedelta(minutes=170))
        self.assertEqual([(n, c) for n, c, _ in down], [("phone", "down")])
        self.assertEqual(down[0][2]["since"], last.isoformat(), "dated by its last reading")
        self.assertEqual(run(last + timedelta(minutes=230)), [], "announced once")

        text = build_message("phone", "down", down[0][2], last + timedelta(minutes=170))
        self.assertIn("The data collector in Iran has sent nothing since 04:30.", text)
        self.assertIn("Not arriving: Daric's price and the gold funds' data.", text)
        self.assertEqual(status_line(state, last + timedelta(minutes=230)),
                         "Service: the data collector in Iran silent since 04:30.")

        unjudged = service.observe(4150.0, False, 270_000.0, markets, True, "", None, phone_last=None,
                                   now=last + timedelta(hours=9))
        self.assertNotIn("phone", unjudged, "the database out of reach says nothing about the phone")

        back_at = last + timedelta(hours=9)
        self.assertEqual(run(back_at, back_at), [])
        back = run(back_at + timedelta(hours=1), back_at + timedelta(hours=1))
        self.assertEqual([(n, c) for n, c, _ in back], [("phone", "back")])
        self.assertIn("The data collector in Iran is working again, after 10 hours.",
                      build_message("phone", "back", back[0][2], back_at + timedelta(hours=1)))
        main_src = (SRC / "main.py").read_text(encoding="utf-8")
        self.assertIn("phone_last=_phone_last_seen() if reachable else None", main_src)

    def test_73_a_write_back_asks_every_unresolved_horizon_again(self):
        """The backfill leaves a horizon alone a day after its target; a write-back can bring what it was waiting for, so
        the run that stores held writes asks them all (SP_D_HANDOFF.md section 104)."""
        main_src = (SRC / "main.py").read_text(encoding="utf-8")
        flush = main_src[main_src.index("def _flush_spool"):main_src.index("def _reevaluate_after_write_back")]
        self.assertIn("_reevaluate_after_write_back(config)", flush)
        self.assertIn("retry_all=True", main_src[main_src.index("def _reevaluate_after_write_back"):])

    def test_74_the_price_history_comes_from_the_copy_brought_up_to_date(self):
        """Four reads of the same price history were 60% of what a run took from Neon (SP_D_HANDOFF.md section 104).
        While Neon answers they use the local copy, after it has taken what Neon added, so the answers are Neon's. With no
        copy, with an outage's held readings in it, or when the catch-up fails, they read Neon. In an outage the push and
        the stored context still do not run from the copy, as the owner set (37.12)."""
        import main
        from database.repository import get_recent_platform_prices
        mirror = self._mirror_file(reachable=True)
        now = datetime.utcnow()
        source = _test_get_session()
        self.addCleanup(source.close)

        def reading(at):
            row = MarketSnapshot(timestamp=at, world_gold_usd=4300.0, usd_irr=230_000.0, fair_price=FAIR,
                                 premium_percent=-3.0, collection_mode="scheduled")
            source.add(row)
            source.flush()
            source.add(PlatformPrice(snapshot_id=row.id, platform_name="A", timestamp=at, price_irr=FAIR * 0.97))
            source.commit()

        def on_neon(session):
            bound = session.bind is _TEST_ENGINE
            session.close()
            return bound

        self.assertTrue(on_neon(main._history_session(_test_get_session)), "no copy yet: Neon")
        reading(now - timedelta(hours=3))
        mirror.refresh(source, now)
        reading(now - timedelta(hours=1))             # written after the copy was saved

        since = now - timedelta(days=1)
        copy = main._history_session(_test_get_session)
        try:
            self.assertIsNot(copy.bind, _TEST_ENGINE, "Neon in reach and a copy: the copy")
            self.assertEqual([(t, n, float(p)) for _, t, n, p in get_recent_platform_prices(copy, since)],
                             [(t, n, float(p)) for _, t, n, p in get_recent_platform_prices(source, since)],
                             "brought up to date first: the reading written after it was saved is there")
            self.assertEqual(len(get_recent_platform_prices(copy, since)), 2)
        finally:
            copy.close()

        original = mirror._copy_new
        mirror._copy_new = lambda *a: (_ for _ in ()).throw(RuntimeError("the catch-up failed"))
        try:
            self.assertTrue(on_neon(main._history_session(_test_get_session)), "a failed catch-up: Neon")
        finally:
            mirror._copy_new = original

        mirror._reachable = False
        self.assertTrue(on_neon(main._history_session(_test_get_session)), "the push's fallback in an outage: not the copy")
        outage = main._history_session(main._read_session)
        self.assertIsNot(outage.bind, _TEST_ENGINE, "the outage path of the readers that have one is unchanged")
        outage.close()

        mirror._reachable = True
        mirror.add_held({"timestamp": now, "fair_price": FAIR, "premium_percent": -3.0, "world_gold_usd": 4300.0,
                         "usd_irr": 230_000.0, "signal": None, "confidence": None, "collection_mode": "scheduled"}, [])
        self.assertTrue(on_neon(main._history_session(_test_get_session)), "an outage's held readings: Neon until rebuilt")

        main_src = (SRC / "main.py").read_text(encoding="utf-8")
        for name in ("_recent_platform_history", "_resolve_signal_confirmation", "_build_valuation_context",
                     "_evaluate_deep_discount_push"):
            body = main_src[main_src.index(f"def {name}("):]
            self.assertIn("_history_session(", body[:body.index("\ndef ", 10)], name)

    def test_75_the_phone_stands_by_for_wallgold_and_goldika(self):
        """The owner, 2026-11-08 (SP_D_HANDOFF.md section 105). The phone reads the two platforms; a failed read is a row
        too; both come in rial; WallGold is one number, Goldika two sides with its own time. Production's half is held in
        kpi_signal_confirmation 52-55."""
        import sys as _sys
        _sys.path.insert(0, str(REPO / "iran_node"))
        import node

        class _R:
            def __init__(self, body):
                self.body = body

            def raise_for_status(self):
                pass

            def json(self):
                return self.body
        answers = {node.WALLGOLD: _R({"result": {"price": "25234000"}}),
                   node.GOLDIKA: _R({"data": {"price": {"buy": 255114153, "sell": 252000000,
                                                         "createdAt": "2026-11-08T13:00:05.000000Z"}}})}
        real_get = node.requests.get

        def fake(url, **k):
            return answers[url]
        try:
            node.requests.get = fake
            wall, gold = node.read_wallgold(), node.read_goldika()
            self.assertEqual((wall["status"], wall["ask"], wall["bid"]), ("OK", 252_340_000.0, 252_340_000.0))
            self.assertEqual((wall["source"], wall["instrument"], wall["payload"]), ("wallgold", "WALLGOLD_18K", None))
            self.assertEqual((gold["ask"], gold["bid"], gold["detail"]),
                             (255_114_153.0, 252_000_000.0, "2026-11-08T13:00:05.000000Z"))
            self.assertEqual((gold["source"], gold["instrument"], gold["payload"]), ("goldika", "GOLDIKA_18K", None))

            def down(url, **k):
                raise ConnectionError("no route")
            node.requests.get = down
            for failed in (node.read_wallgold(), node.read_goldika()):
                self.assertEqual((failed["status"], failed["ask"]), ("ERROR", None))
                self.assertIn("no route", failed["detail"])
        finally:
            node.requests.get = real_get
        # the runner's collector asks the same addresses, so the phone's price is the same price
        collector = (SRC / "collector" / "wallgold.py").read_text(encoding="utf-8")
        self.assertIn(node.WALLGOLD, collector)
        self.assertIn(node.GOLDIKA, (SRC / "collector" / "goldika.py").read_text(encoding="utf-8"))

    def test_76_the_discount_rests_on_wallgold_alone(self):
        """The owner, 2026-11-08: "no, just wallgold" (SP_D_HANDOFF.md section 106). One platform, no backup; a reading
        without it has no discount and says so, never the stored minimum or the last reading under the same word; the
        record is rebuilt from WallGold's own rows; the list of where to buy keeps three."""
        import platforms
        from alerts import telegram_update_v1 as u
        self.assertEqual(platforms.INDEX_PLATFORM, "WallGold")
        self.assertEqual(list(platforms.index_markets({"WallGold": {}, "Goldika": {}, "Milli": {}})), ["WallGold"])
        _seed(_hourly(PRODUCTION_SHAPE * 3))
        session = _test_get_session()
        fair, wall = FAIR, FAIR * 0.96
        others = {"Milli": {"price": FAIR * 0.90, "status": "OK"}, "Goldika": {"price": FAIR * 1.01, "status": "OK"},
                  "Invi": {"price": FAIR * 0.93, "status": "OK"}}
        read = bp.resolve_relative_valuation(session, markets=dict(others, WallGold={"price": wall, "status": "OK"}),
                                             fair_price=fair, now=NOW)
        self.assertAlmostEqual(read.gap, -4.0, places=6, msg="WallGold's price alone, however low the others")
        self.assertEqual((read.basis_price, read.basis_count), (wall, 1))
        gone = bp.resolve_relative_valuation(session, markets=others, fair_price=fair, now=NOW)
        self.assertIsNone(gone.gap, "no WallGold, no discount: neither Goldika's nor the last reading's")
        self.assertEqual(gone.status, "UNKNOWN" if gone.status == "UNKNOWN" else "INSUFFICIENT_DATA")
        self.assertIsNone(u._reader_gap(gone, -3.5, others), "never the stored minimum under the word discount")
        self.assertEqual(u._reader_gap(None, -3.5, None), -3.5, "no valuation and no reading: the stored premium, as before")
        self.assertEqual(len(u._cheapest_platforms(dict(others, WallGold={"price": wall, "status": "OK"}), u.CHEAPEST_SHOWN)), 3)
        session.close()
        # the push is evaluated, parked, and logged (104.5)
        with open(REPO / "config" / "config.json", encoding="utf-8") as f:
            self.assertFalse(json.load(f)["push"]["deep_discount"])
        body = (SRC / "main.py").read_text(encoding="utf-8")
        body = body[body.index("def _evaluate_deep_discount_push("):]
        self.assertLess(body.index("PUSH parked"), body.index("send_push("), "parked before anything is sent")

    def test_77_one_platform_alone_cannot_fire_the_push(self):
        """SP_D_HANDOFF.md 111, F3. The discount rests on one platform, so the push needs the other gram platforms to
        be as deep, even switched on; a gallery does not count. Every would-be push is kept, the last 30."""
        import main
        from alerts import telegram_analyze
        from analysis import analyze_report
        sent = []
        saved = (main._history_session, main.load_config, pt.resolve_push_thresholds, telegram_analyze.send_push,
                 analyze_report.resolve_deep_zone)

        def run(state, **platforms):
            markets = {name: {"status": "OK", "price": price} for name, price in platforms.items()}
            main._evaluate_deep_discount_push(markets, 100.0, state)
            return state

        try:
            main._history_session = lambda fallback: type("S", (), {"close": lambda self: None})()
            main.load_config = lambda: {"push": {"deep_discount": True}}
            pt.resolve_push_thresholds = lambda session: pt.PushThresholds(fire_at=3.0, rearm_at=2.0, status="OK")
            telegram_analyze.send_push = lambda *a, **k: sent.append(a)
            analyze_report.resolve_deep_zone = lambda session, current_gap=None: None
            for platforms in ({"WallGold": 90.0},                                        # nothing to check it against
                              {"WallGold": 90.0, "Milli": 99.0, "Goldika": 99.0},        # the index alone is deep
                              {"WallGold": 99.0, "Milli": 90.0},                         # another alone is deep
                              {"WallGold": 90.0, "HoorGold": 90.0, "Parasteh": 90.0}):   # galleries are not the check
                state = run({}, **platforms)
                self.assertEqual((sent, state.get("push_log")), ([], None), platforms)
                self.assertTrue(state["deep_discount_armed"])
            state = run({}, WallGold=90.0, Milli=95.0, Goldika=96.0)
            self.assertEqual((len(sent), len(state["push_log"])), (1, 1))
            self.assertAlmostEqual(state["push_log"][0]["gap"], -10.0)
            self.assertAlmostEqual(state["push_log"][0]["without_index"], -4.5)
            main.load_config = lambda: {"push": {"deep_discount": False}}                 # parked: still logged
            for _ in range(40):
                state["deep_discount_armed"] = True
                run(state, WallGold=90.0, Milli=95.0)
            self.assertEqual((len(sent), len(state["push_log"])), (1, 30))
        finally:
            (main._history_session, main.load_config, pt.resolve_push_thresholds, telegram_analyze.send_push,
             analyze_report.resolve_deep_zone) = saved
    def test_78_the_stored_premium_never_takes_a_gallery_price(self):
        """The owner, 2026-12-11 (SP_D_HANDOFF.md 125.4 #4): the galleries' prices enter no discount, and the stored
        premium was the one place they still did. Both writers: the run, and the re-check of a held reading."""
        import inspect as _inspect
        import io
        from contextlib import redirect_stdout
        import main
        from platforms import PRODUCT_PLATFORMS

        run = _inspect.getsource(main.main)
        self.assertIn("find_lowest_market_price(gram_markets(markets))", run)
        self.assertIn("premium = premium_percent(fair, lowest)", run)
        self.assertEqual(run.count("premium_percent(fair"), 1, "one computation in the run")

        gallery = sorted(PRODUCT_PLATFORMS)[0]
        ts = datetime(2026, 10, 20, 8)

        def held(prices):
            return {"kind": "reading", "payload": {
                "snapshot": {"timestamp": ts, "fair_price": 100.0, "premium_percent": None,
                             "collection_mode": "scheduled"},
                "platform_prices": [{"platform_name": n, "price_irr": p, "change_irr": None} for n, p in prices.items()]}}

        def recheck(entry):
            from database import repository
            from validation import data as v
            real_history, real_defer = repository.get_recent_platform_prices, v.defer_stale_quotes
            repository.get_recent_platform_prices = lambda session, since: []
            v.defer_stale_quotes = lambda valid, history, now, holds: [(valid.pop("Ayyareh") and "Ayyareh", "stale")]
            try:
                with redirect_stdout(io.StringIO()):
                    return main._recheck_held(None, [entry])[0]
            finally:
                repository.get_recent_platform_prices, v.defer_stale_quotes = real_history, real_defer

        kept = recheck(held({gallery: 90.0, "WallGold": 97.0, "Milli": 98.0, "Ayyareh": 80.0}))
        self.assertAlmostEqual(kept[0]["payload"]["snapshot"]["premium_percent"], -3.0, msg="the cheapest gram, not 90")
        self.assertEqual(recheck(held({gallery: 90.0, "HoorGold": 91.0, "Ayyareh": 80.0})), [],
                         "no gram platform left: no premium to store")

    def test_79_with_only_galleries_the_night_and_the_pulse_still_run(self):
        """No gram platform: no premium, so no signal and no stored reading. A run-wide stop would also have cost the
        day's NIGHT and the pulse, which need none. main() itself is run, with the outside world stood in for."""
        import io
        from contextlib import redirect_stdout
        import main

        called, state = [], {"history": [], "last_alert": None, "alert_history": []}

        def note(name, result=None):
            return lambda *a, **k: (called.append(name), result)[1]

        stand_ins = {name: note(name) for name in (
            "_flush_spool", "_service_watch", "_daric_from_node", "_standby_from_node", "_save_price_observations",
            "_collect_tgju_candles", "_collect_room_inputs", "_keep_funds_reading", "_chart_pulse",
            "_direction_precompute", "_paper_run", "_nightly_run", "_evaluate_deep_discount_push", "_refresh_mirror",
            "save_market_snapshot", "save_market_state", "build_analysis_snapshot", "save_state",
            "send_telegram_processing", "send_update_v1")}
        stand_ins.update({
            "load_state": lambda: state, "_nightly_on": lambda *a: True,
            "run_news_ingestion": note("run_news_ingestion", {}),
            "get_world_gold_price": lambda: 4000.0, "get_usd_sell_rate": lambda: 200_000.0,
            "_recent_platform_history": lambda now: [],
            "get_market_prices": lambda: {name: {"price": 250_000_000.0, "status": "OK"}
                                          for name in ("HoorGold", "Parasteh")}})
        real = {name: getattr(main, name) for name in stand_ins}
        scheduled = os.environ.get("SCHEDULED_RUN")
        try:
            for name, value in stand_ins.items():
                setattr(main, name, value)
            for mode in ("true", "false"):
                os.environ["SCHEDULED_RUN"] = mode
                del called[:]
                with redirect_stdout(io.StringIO()):
                    main.main()
                if mode == "true":
                    for name in ("_chart_pulse", "_direction_precompute", "_paper_run", "_nightly_run",
                                 "_refresh_mirror", "save_state"):
                        self.assertIn(name, called)
                for name in ("save_market_snapshot", "save_market_state", "build_analysis_snapshot",
                             "_evaluate_deep_discount_push", "send_update_v1"):
                    self.assertNotIn(name, called, mode)
                self.assertEqual((state["history"], state["alert_history"]), ([], []), "no history entry")
        finally:
            for name, value in real.items():
                setattr(main, name, value)
            if scheduled is None:
                os.environ.pop("SCHEDULED_RUN", None)
            else:
                os.environ["SCHEDULED_RUN"] = scheduled

    def test_80_lowest_highest_and_spread_are_the_gram_platforms(self):
        """The owner, 2026-12-11: the three places the galleries were still mixed in with the gram platforms --
        UPDATE's MARKET rows, the market structure (the engine's leg and the stored platform fields) and the parked
        push's lowest -- take the gram platforms only. The legacy fallback message's structure block with them."""
        import inspect as _inspect
        from types import SimpleNamespace
        import main
        from alerts import telegram, telegram_update_v1
        from caluclator.structure import evaluate_structure

        markets = {name: {"status": "OK", "price": price * 1e6} for name, price in
                   (("HoorGold", 200.0), ("Milli", 250.0), ("WallGold", 252.0), ("Parasteh", 300.0))}
        got = evaluate_structure(markets, 260e6)
        self.assertEqual((got["platform_low"], got["platform_high"], got["platform_average"], got["platform_spread"],
                          got["platforms_below_fair"]), (250e6, 252e6, 251e6, 2e6, 2))

        none = SimpleNamespace(xau_usd=None, usd_irr=None, fair_price=None, platform_average=None, cheap_basis=None,
                               cheap_basis_gap=None)
        block = telegram_update_v1._build_market(
            4000.0, 1.0, 260e6, 251e6, 250e6, 252e6, 2e6, -3.8, SimpleNamespace(run=None, day=None, seven_day=none),
            markets=markets)
        fallback = telegram._format_structure_section(markets, 260e6)
        for text in (block, fallback):
            self.assertIn("Milli", text)
            self.assertIn("WallGold", text)
            self.assertNotIn("HoorGold", text)
            self.assertNotIn("Parasteh", text)

        run = _inspect.getsource(main.main)
        self.assertIn("find_lowest_market_price(gram_markets(markets))", run)
        self.assertIn("get_market_spread(gram_markets(markets))", run)
        push = _inspect.getsource(main._evaluate_deep_discount_push)
        self.assertIn("find_lowest_market_price(gram_markets(markets))", push)
        self.assertIn("for name, info in gram_markets(markets).items():", push)

    def test_81_the_pools_leave_out_a_morning_that_carried_yesterdays_dollar(self):
        """The owner, 2026-12-11 (SP_D_HANDOFF.md 125.2 #5): a reading before 13:00 whose dollar equals yesterday's,
        on a day whose live dollar differs, stays stored and enters no pool. One rule, in analysis/morning_dollar.py."""
        import ast
        from analysis import confirmation, morning_dollar as md

        def at(day, hour, minute=0):                      # a Tehran clock time, stored as UTC
            return datetime(2026, 11, day, hour, minute) - timedelta(hours=3, minutes=30)

        readings = [(at(1, 20), 100.0),
                    (at(2, 6), 100.0), (at(2, 11), 100.0), (at(2, 12), 101.0), (at(2, 14), 101.0),
                    (at(3, 6), 101.0), (at(3, 14), 101.0),                 # the dollar did not move that day
                    (at(4, 10, 59), 101.0), (at(4, 12), 101.0), (at(4, 13), 102.0),
                    (at(5, 9), 103.0), (at(5, 14), 104.0)]                 # moved already in the morning
        self.assertEqual(md.stale_readings(readings),
                         {at(2, 6), at(2, 11), at(4, 10, 59), at(4, 12)})
        self.assertEqual((confirmation.DOLLAR_OPEN_HOUR, confirmation.DOLLAR_SETTLED_HOUR), (11, 13), "one definition")

        series = [(at(2, 6), "scheduled", -3.0), (at(2, 12), "scheduled", -2.0), (at(2, 13), "user", -2.0)]
        end = at(3, 0)
        self.assertEqual(bp.reference_readings(series, end, md.stale_readings(readings)), series[1:2])

        for path in (SRC / "analysis").glob("*.py"):          # every caller of the pool hands it the stale readings
            for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
                if isinstance(node, ast.Call) and getattr(node.func, "id", None) == "reference_readings":
                    self.assertEqual(len(node.args), 3, f"{path.name}:{node.lineno}")

    def test_82_a_stale_morning_moves_no_deep_level(self):
        """End to end on stored rows: when every morning carries yesterday's dollar, the deep-discount level ANALYZE
        prints and the push fires on is drawn from the afternoons alone, and the mornings stay stored."""
        from timeutil import local_date, to_tehran
        _seed(_hourly(PRODUCTION_SHAPE * 3))
        end = ar.to_utc(datetime.combine(ar.local_date(NOW), datetime.min.time()))
        every = pt.resolve_push_thresholds(_test_get_session(), now=NOW).fire_at

        session = _test_get_session()
        rows = session.query(MarketSnapshot).order_by(MarketSnapshot.timestamp).all()
        first_day = local_date(rows[0].timestamp)
        for row in rows:                       # each day's dollar is new; a morning still shows the day before's
            day = (local_date(row.timestamp) - first_day).days
            row.usd_irr = 230_000.0 + 1_000.0 * (day - (1 if to_tehran(row.timestamp).hour < 13 else 0))
        session.commit()
        series = bp.basis_series(session, end - timedelta(days=30), NOW)
        afternoons = [item for item in series if to_tehran(item[0]).hour >= 13]
        stored = session.query(MarketSnapshot).count()
        session.close()

        fire = pt.resolve_push_thresholds(_test_get_session(), now=NOW).fire_at
        self.assertAlmostEqual(fire, bp.deep_discount_threshold(bp.reference_readings(afternoons, end)), places=9)
        self.assertNotAlmostEqual(fire, every, places=6, msg="the mornings moved the level before")
        self.assertEqual(stored, len(rows), "they stay stored")
        zone = ar.resolve_deep_zone(_test_get_session(), current_gap=-3.0, now=NOW).threshold
        self.assertAlmostEqual(zone, fire, places=9, msg="ANALYZE and the push still read one number")


    # -- NOW against our own reading (SP_D_HANDOFF.md 128) ----------------------------------------------------------

    @staticmethod
    def _now_session(days):
        """An in-memory database with one scheduled reading per (UTC time, fair, world, usd Tomans, {platform: price})."""
        from database.models import MarketSnapshot, PlatformPrice
        engine = create_engine("sqlite:///:memory:")
        Base.metadata.create_all(engine)
        session = sessionmaker(bind=engine)()
        for at, fair, world, usd, prices, *mode in days:
            snap = MarketSnapshot(timestamp=at, fair_price=fair, premium_percent=-1.0, world_gold_usd=world, usd_irr=usd,
                                  signal="WAIT", collection_mode=mode[0] if mode else "scheduled")
            session.add(snap)
            session.flush()
            for name, price in prices.items():
                session.add(PlatformPrice(snapshot_id=snap.id, platform_name=name, price_irr=price, timestamp=at))
        session.commit()
        return session

    def test_83_the_18k_line_agrees_with_the_discount_on_which_way_it_moved(self):
        """The defect of SP_D_HANDOFF.md 128.1: NOW's 18K was read against tgju's close and the discount against our own
        reading, and 15 of 71 nights they disagreed. Both now start from the same stored reading, so on one platform
        the 18K change less the fair price's change IS the discount's change, in sign and in size."""
        from datetime import date
        from analysis import lens
        from analysis.direction import live_gold_price
        from caluclator.gold import calculate_fair_price
        from database import repository as repo
        world0, usd0, world1, usd1 = 3724.60, 293200.0, 3713.89, 290900.0
        fair0, fair1 = calculate_fair_price(world0, usd0) * 10, calculate_fair_price(world1, usd1) * 10
        for wall1 in (fair1 * 0.975, fair1 * 0.995):                    # the discount widens, then narrows
            session = self._now_session([(datetime(2026, 12, 10, 17, 31), fair0, world0, usd0, {"WallGold": fair0 * 0.98})])
            reading = repo.last_scheduled_reading(session, date(2026, 12, 10))
            ref = lens.reference_from(reading, date(2026, 12, 10), live_gold_price, "WallGold")
            markets = {"WallGold": {"status": "OK", "price": wall1}}
            m = lens.market_now(live_gold_price(markets), world1, usd1 * 10, {}, "2026-12-11", ref)
            gap_now, gap_then = (wall1 / fair1 - 1) * 100, ref["index_gap"]
            fair_pct = (fair1 / fair0 - 1) * 100
            self.assertEqual(m["ref_source"], "reading")
            self.assertAlmostEqual(m["world_pct"], (world1 / world0 - 1) * 100, places=9)
            self.assertAlmostEqual(m["usd_pct"], (usd1 / usd0 - 1) * 100, places=9)
            self.assertAlmostEqual((1 + m["price_pct"] / 100) / (1 + fair_pct / 100), (1 + gap_now / 100) / (1 + gap_then / 100),
                                   places=9, msg="the 18K line and the discount move together")
            self.assertEqual((m["price_pct"] - fair_pct) > 0, (gap_now - gap_then) > 0)
            session.close()

    def test_84_the_reference_row_is_the_row_the_discount_reads(self):
        """One function reads the last scheduled reading of the day; NOW's reference and the discount's "then" both come
        from it, so they cannot name different rows (an earlier reading, a user's, or another day's)."""
        from datetime import date
        import main
        from analysis import lens
        from analysis.direction import live_gold_price
        from database import repository as repo
        day = lambda h, m=0: datetime(2026, 12, 10, h, m)              # UTC; 21:01 Tehran is 17:31
        session = self._now_session([
            (day(9), 100.0, 3700.0, 290000.0, {"WallGold": 90.0, "Milli": 91.0}),
            (day(17, 31), 200.0, 3724.6, 293200.0, {"WallGold": 190.0, "Milli": 191.0}),
            (day(18, 5), 300.0, 3800.0, 299000.0, {"WallGold": 10.0}, "user"),
            (datetime(2026, 12, 11, 5), 400.0, 3900.0, 300000.0, {"WallGold": 10.0})])         # the next Tehran day
        reading = repo.last_scheduled_reading(session, date(2026, 12, 10))
        self.assertEqual((reading["at"], reading["fair"], reading["world"], reading["usd"]), (day(17, 31), 200.0, 3724.6, 293200.0))
        ref = lens.reference_from(reading, date(2026, 12, 10), live_gold_price, "WallGold")
        self.assertAlmostEqual(ref["index_gap"], repo.index_gap_on(session, date(2026, 12, 10), "WallGold"))
        self.assertAlmostEqual(ref["index_gap"], (190.0 / 200.0 - 1) * 100)
        self.assertEqual(ref["usd"], 2932000.0)                         # rial, as the live figure
        self.assertEqual(ref["price"], live_gold_price({"a": {"status": "OK", "price": 190.0}, "b": {"status": "OK", "price": 191.0}}))
        self.assertIsNone(repo.last_scheduled_reading(session, date(2026, 12, 9)))
        session.close()
        # the day's last reading has no WallGold (deferred as a repeat): the last one that has it, for all four figures
        session = self._now_session([(day(9), 100.0, 3700.0, 290000.0, {"WallGold": 90.0, "Milli": 91.0}),
                                     (day(16, 31), 150.0, 3710.0, 291000.0, {"WallGold": 141.0, "Milli": 142.0}),
                                     (day(17, 31), 200.0, 3724.6, 293200.0, {"Milli": 191.0})])
        reading = repo.last_scheduled_reading(session, date(2026, 12, 10), require="WallGold")
        self.assertEqual((reading["at"], reading["fair"], reading["world"], reading["usd"]), (day(16, 31), 150.0, 3710.0, 291000.0))
        ref = lens.reference_from(reading, date(2026, 12, 10), live_gold_price, "WallGold")
        self.assertAlmostEqual(ref["index_gap"], (141.0 / 150.0 - 1) * 100)
        self.assertAlmostEqual(repo.index_gap_on(session, date(2026, 12, 10), "WallGold"), ref["index_gap"])
        self.assertEqual((ref["price"], ref["world"], ref["usd"]),
                         (live_gold_price({"a": {"status": "OK", "price": 141.0}, "b": {"status": "OK", "price": 142.0}}),
                          3710.0, 2910000.0))
        session.close()
        # no reading of the day has it: the day's last reading, with no discount
        session = self._now_session([(day(9), 100.0, 3700.0, 290000.0, {"Milli": 91.0}),
                                     (day(17, 31), 200.0, 3724.6, 293200.0, {"Milli": 191.0})])
        reading = repo.last_scheduled_reading(session, date(2026, 12, 10), require="WallGold")
        self.assertEqual(reading["at"], day(17, 31))
        self.assertIsNone(repo.index_gap_on(session, date(2026, 12, 10), "WallGold"))
        self.assertIsNone(lens.reference_from(reading, date(2026, 12, 10), live_gold_price, "WallGold")["index_gap"])
        # a reading missing the world gold, the dollar or every price is no reference: never part reading, part tgju
        for broken in (dict(reading, world=None), dict(reading, usd=None), dict(reading, prices={}), None):
            self.assertIsNone(lens.reference_from(broken, date(2026, 12, 10), live_gold_price, "WallGold"))
        session.close()
        body = inspect.getsource(main._nightly_view)
        self.assertIn("_stored_reference(today - timedelta(days=1))", body)
        self.assertIn("require=INDEX_PLATFORM", inspect.getsource(main._stored_reference))
        self.assertIn('then = reference["index_gap"]', body)
        self.assertIn("reference=reference", body)

    def test_85_when_the_reading_cannot_be_read_now_says_it_is_tgjus(self):
        """The fallback is labelled, never silent: the header and the discount's "then" name what they are read against.
        A zero change prints without a sign."""
        from datetime import date
        import main
        from alerts import telegram_nightly as tn
        from alerts.telegram_lens import _signed
        from analysis import lens
        from database import repository as repo
        candles = {"geram18": [{"date": "2026-12-10", "close": 261_000_000.0}], "ons": [{"date": "2026-12-10", "close": 3725.0}],
                   "price_dollar_rl": [{"date": "2026-12-10", "close": 2_932_000.0}]}
        tgju = lens.market_now(258_800_000.0, 3713.89, 2_909_000.0, candles, "2026-12-11")
        self.assertEqual((tgju["ref_source"], tgju["ref_date"]), ("tgju", "2026-12-10"))
        text = "\n".join(tn._now({"market": tgju, "discount": {"now": -1.4, "then": -1.7, "index": "WallGold"}}))
        self.assertRegex(text, r"<b>NOW</b> vs tgju's close of [^\n]+ \(our own reading not available\)\n")
        self.assertIn("(was 1.7% below at the close of ", text)
        session = self._now_session([(datetime(2026, 12, 10, 17, 31), 263327333.73, 3724.6, 293200.0, {"WallGold": 258780000.0})])
        ref = lens.reference_from(repo.last_scheduled_reading(session, date(2026, 12, 10)), date(2026, 12, 10),
                                  __import__("analysis.direction", fromlist=["x"]).live_gold_price, "WallGold")
        mine = lens.market_now(258_800_000.0, 3713.89, 2_909_000.0, candles, "2026-12-11", ref)
        text = "\n".join(tn._now({"market": mine, "discount": {"now": -1.4, "then": ref["index_gap"], "index": "WallGold"}}))
        self.assertIn("<b>NOW</b> vs our reading of 19 Azar, 21:01\n", text)
        self.assertIn("(was 1.7% below at 19 Azar, 21:01)", text)
        self.assertNotIn("tgju's close", text)
        # the stored reference unreadable (no row, or a database that errors): None, and the run goes on
        main._read_session, real = (lambda: session), main._read_session
        try:
            self.assertIsNone(main._stored_reference(date(2026, 12, 9)))
            self.assertEqual(main._stored_reference(date(2026, 12, 10))["index_gap"], ref["index_gap"])
            main._read_session = lambda: None
            self.assertIsNone(main._stored_reference(date(2026, 12, 10)))
        finally:
            main._read_session = real
        session.close()
        for value, printed in ((0.0, "0.0%"), (-0.04, "0.0%"), (0.04, "0.0%"), (-0.9, "\u22120.9%"), (0.4, "+0.4%"), (None, "n/a")):
            self.assertEqual(_signed(value), printed)

    def test_86_the_nightly_three_day_line_reads_version_3s_ledger_and_survives_the_switch(self):
        """NIGHT's 3-day line takes 18K's forecast volatility from the forward test's latest line. Version 3 (RD_DATA_MAP.md
        2.3) writes its own ledger and gives version 2's one closing line with no forecast: the reader takes version 3's
        ledger when it exists and version 2's until then, so it never reads a closing line."""
        import requests
        import main
        now = datetime(2026, 12, 12, 17, 31)
        v2 = json.dumps({"date": "2026-12-10", "calm_daily_vol": 0.014})
        closing = json.dumps({"date": "2026-12-11", "closed": "stopped, superseded by v3"})
        v3 = json.dumps({"date": "2026-12-11", "calm_daily_vol": 0.02})

        class Answer:
            def __init__(self, text):
                self.text = text

            def raise_for_status(self):
                pass

        real = requests.get
        try:
            def serve(files):
                def get(url, timeout=None):
                    for name, body in files.items():
                        if url.endswith(f"shadow_ledger_{name}.jsonl"):
                            return Answer(body)
                    raise requests.ConnectionError("404")
                return get
            requests.get = serve({"v2": v2})                                         # before version 3 starts
            self.assertAlmostEqual(main._calm_sigma(now), 0.014)
            requests.get = serve({"v2": v2 + "\n" + closing, "v3": v3})              # after: v3's, never the closing line
            self.assertAlmostEqual(main._calm_sigma(now), 0.02)
            requests.get = serve({"v2": v2 + "\n" + closing})                        # v3 not served yet: unknown, not a crash
            self.assertIsNone(main._calm_sigma(now))
            requests.get = serve({})                                                 # neither served
            self.assertIsNone(main._calm_sigma(now))
            requests.get = serve({"v3": v3.replace("2026-12-11", "2026-12-01")})     # too old
            self.assertIsNone(main._calm_sigma(now))
        finally:
            requests.get = real
        self.assertEqual([u.rsplit("_", 1)[1] for u in main.FORWARD_LEDGERS], ["v3.jsonl", "v2.jsonl"])

    def test_89_the_outcome_backfill_is_paused_by_config_and_only_by_config(self):
        """The owner, 2026-12-11 (SP_D_HANDOFF.md 125.4 #6, 126.4): the outcome backfill, the run's longest stage, is paused
        until the decision layer is decided. One switch, analysis_wing.outcome_backfill, read by both callers; absent, it
        runs as before; the first evaluation of each new snapshot and what is stored are untouched. The builder end to end is
        kpi_pre_sp_c13 test_27 and test_28."""
        import main
        from analysis import outcome_evaluator as oe
        from analysis import snapshot_builder as sb
        cfg = json.loads((REPO / "config" / "config.json").read_text(encoding="utf-8"))
        wing = cfg["analysis_wing"]
        self.assertIs(wing["outcome_backfill"], False)
        for word in ("STOPS", "STILL RUNS", "2027-01-15", "125.4 #6", "true brings it back"):
            self.assertIn(word, wing["outcome_backfill_parked_2026_12_11"], word)
        self.assertEqual((wing["interpretation"], wing["candles"], wing["forecasts"]), (False, False, False))
        for config, on in ((None, True), ({}, True), ({"analysis_wing": {}}, True),
                           ({"analysis_wing": {"outcome_backfill": True}}, True), ({"analysis_wing": {"outcome_backfill": False}}, False),
                           (cfg, False)):
            self.assertIs(oe.outcome_backfill_on(config), on, config if config is None or len(str(config)) < 80 else "config.json")
        calls = []
        real = oe.backfill_outcome_evaluations
        oe.backfill_outcome_evaluations = lambda **kwargs: calls.append(kwargs) or 0
        try:
            main._reevaluate_after_write_back(cfg)
            self.assertEqual(calls, [], "parked: a write-back asks nothing again")
            main._reevaluate_after_write_back({})
            self.assertEqual([c.get("retry_all") for c in calls], [True], "absent: as before")
        finally:
            oe.backfill_outcome_evaluations = real
        src = inspect.getsource(sb.build_analysis_snapshot)
        self.assertLess(src.index("run_outcome_evaluation_for_snapshot(snapshot_id"), src.index("outcome_backfill_on(config)"),
                        "the first evaluation of each new snapshot is not behind the switch")

    def test_87_a_wallgold_outage_is_announced_on_its_own_and_the_notices_name_only_what_is_on(self):
        """SP_D_HANDOFF.md 128.9. The discount rests on WallGold's price alone (106), so its outage is a service of its own,
        under the same two-run rule, with a notice when it returns; the where-to-buy list's three platforms keep their own
        rule and name. A database outage names what it stops from the config: a part the owner parked, or a message
        another replaced, is not named; NIGHT and ANALYZE are."""
        import main
        from analysis import service
        from alerts.telegram_service import build_message, status_line
        self.assertEqual((service.WHERE_TO_BUY_MIN, service.CONFIRM_RUNS), (3, 2))
        self.assertFalse(hasattr(service, "MIN_PLATFORMS"))
        t = [datetime(2026, 12, 12, 8, 0) + timedelta(hours=k) for k in range(8)]
        state = {}

        def run(when, wall):
            markets = {f"P{k}": {"status": "OK"} for k in range(7)}
            if wall is not None:
                markets["WallGold"] = {"status": wall}
            return service.update(state, service.observe(4150.0, False, 270_000.0, markets, True, "", None), when)

        self.assertEqual(run(t[0], "OK"), [])
        self.assertEqual(run(t[1], "ERROR: timeout"), [], "one run is not enough")
        down = run(t[2], "ERROR: timeout")
        self.assertEqual([(n, c) for n, c, _ in down], [("wallgold", "down")], "seven others answer: no platforms notice")
        self.assertEqual(down[0][2]["since"], t[1].isoformat(), "dated from the first run that saw it")
        self.assertEqual(run(t[3], "ERROR: timeout"), [], "announced once")
        text = build_message("wallgold", "down", down[0][2], t[2])
        self.assertIn("WallGold's price is unavailable since 12:30; the discount is not computed.", text)
        self.assertEqual(status_line(state, t[3]), "Service: WallGold's price unavailable since 12:30.")
        self.assertEqual(run(t[4], "OK"), [], "one run is not enough")
        back = run(t[5], "OK")
        self.assertEqual([(n, c) for n, c, _ in back], [("wallgold", "back")])
        self.assertIn("WallGold's price is updating again, after 4 hours.", build_message("wallgold", "back", back[0][2], t[5]))
        gone = service.observe(4150.0, False, 270_000.0, {f"P{k}": {"status": "OK"} for k in range(7)}, True, "")
        self.assertFalse(gone["wallgold"]["ok"], "no WallGold row at all is an outage too")
        few = service.observe(4150.0, False, 270_000.0, {"WallGold": {"status": "OK"}, "A": {"status": "OK"}}, True, "")
        self.assertEqual((few["wallgold"]["ok"], few["platforms"]["ok"]), (True, False), "the two rules are independent")
        everything = (REPO / "src" / "analysis" / "service.py").read_text(encoding="utf-8") + \
            (REPO / "src" / "alerts" / "telegram_service.py").read_text(encoding="utf-8")
        self.assertNotIn("the discount needs three", everything)
        self.assertNotIn("discount is the mean of the three cheapest", everything)

        with open(REPO / "config" / "config.json", encoding="utf-8") as f:
            config = json.load(f)
        record = {"since": t[0].isoformat(), "was_since": None, "reason": ""}
        today = build_message("database", "down", record, t[2], config=config)
        self.assertTrue(config["nightly"]["send"] and not config["push"]["deep_discount"] and not config["email"]["send_alerts"])
        self.assertIn("Working: UPDATE, DIRECTION, NIGHT, ANALYZE.", today)
        for parked in ("BUY signals", "the discount push", "the room's report", "the 21:00 chart"):
            self.assertNotIn(parked, today, parked)
        back_text = build_message("database", "back", {"since": t[2].isoformat(), "was_since": t[0].isoformat()}, t[2], config=config)
        self.assertIn("The GOLD FUNDS and THE ROOM blocks in NIGHT and ANALYZE work again.", back_text)
        self.assertNotIn("the push", back_text)
        old_world = dict(config, nightly={"send": False})
        self.assertIn("Working: UPDATE, DIRECTION, the 21:00 chart.", build_message("database", "down", record, t[2], config=old_world))
        self.assertIn("Paused: ANALYZE, the room's report.", build_message("database", "down", record, t[2], config=old_world))
        self.assertIn("config=load_config()", inspect.getsource(main._service_watch), "the notices read the switches as they are")

    def test_88_what_the_notice_says_a_database_outage_leaves_is_what_it_leaves(self):
        """The notice promises NIGHT and ANALYZE keep working and only the funds' week and the room read unknown. Run the
        message's own view with no database session at all and see it."""
        import main
        from alerts import telegram_nightly as tn
        from alerts.telegram_service import build_message
        from analysis import lens
        now = datetime(2026, 12, 12, 17, 31)
        market = {"ref_date": "2026-12-11", "price": 258_800_000.0, "world": 3713.89, "usd": 2_909_000.0, "tether": 2_990_000.0,
                  "price_pct": -0.9, "world_pct": -0.3, "usd_pct": -0.8, "tether_pct": 0.0, "tether_record": False,
                  "gap_now": -1.4, "gap_then": -1.7}
        real = (lens.build_view, main._read_session, main._calm_sigma)
        try:
            lens.build_view = lambda *a, **k: {"at": now, "market": market, "odds": [], "news": None, "headlines": 0,
                                               "odds_state": {}}
            main._read_session = lambda: None
            main._calm_sigma = lambda n: 0.014
            markets = {"WallGold": {"status": "OK", "price": 256_860_000.0}, "Milli": {"status": "OK", "price": 256_640_000.0}}
            view = main._nightly_view(markets, 3713.89, 290_900.0, now)
            text = tn.build_nightly_message(view)
        finally:
            lens.build_view, main._read_session, main._calm_sigma = real
        self.assertIsNone(view["funds"])
        self.assertIsNone(view["room"])
        self.assertIsNotNone(view["three_day"], "the 3-day line does not need the database")
        self.assertIn("<b>NOW</b>", text)
        self.assertNotIn("NEXT 3 DAYS", text, "the block left the message (2027-01-02, war)")
        self.assertIn("<b>GOLD FUNDS</b>", text)
        for header in ("<b>GOLD FUNDS</b>", "<b>THE ROOM</b>"):
            block = text[text.index(header):]
            block = block[:block.index("\n\n")] if "\n\n" in block else block
            self.assertIn("Unknown tonight", block, f"{header} shows what the notice says it shows")
        self.assertNotIn("&", "".join(build_message("database", "down", {"since": now.isoformat()}, now, config={"nightly": {"send": True}}).split()),
                         "no bare HTML character in the notice")

    # ------------------------------------------------------------------
    # The claims register (kpi/claims_register.json, SP_D_HANDOFF.md 125.4 #3, 128.15)
    # ------------------------------------------------------------------

    @staticmethod
    def _claims():
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        import freeze_claim
        return freeze_claim, freeze_claim.load()

    def test_90_the_claims_register_is_whole_and_a_changed_line_is_corrected_or_open(self):
        fc, register = self._claims()
        self.assertEqual(fc.problems_shape(register), [])
        self.assertEqual(fc.problems_retired(register), [])
        ids = {c["id"] for c in register["claims"] + register.get("retired", [])}
        # RD_DATA_MAP 9.8's ten printed claims: the register cannot shrink without this test saying so
        self.assertTrue({"three_day_chances", "funds_week_rates", "since_2018", "pattern_record", "ema_touch_caption",
                         "wait_for_a_dip", "line_held_ten_days", "watch_after_breaks", "ema_cross_words",
                         "deep_discount_rank"} <= ids)
        for c in fc.open_claims(register):
            self.assertTrue(c["open_ref"])                         # held for the owner, and the section says so

    def test_91_a_renderer_changed_after_its_verdict_fails_until_it_is_refrozen(self):
        fc, register = self._claims()
        self.assertEqual(fc.problems_frozen(register), [])

    def test_92_the_constants_behind_a_verdict_keep_the_values_it_was_given_on(self):
        fc, register = self._claims()
        self.assertEqual(fc.problems_constants(register), [])

    def test_93_the_words_a_verdict_covers_are_still_printed_by_their_renderer(self):
        fc, register = self._claims()
        self.assertEqual(fc.problems_printed(register), [])

    def test_94_the_register_checks_fail_when_they_should(self):
        import copy
        import tempfile
        fc, register = self._claims()
        # a function is hashed by its text: a changed line moves it, line endings and trailing blanks do not
        body = "def f(x):\n    return x + 1\n\n\ndef g():\n    return 'a'\n"
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "m.py")
            def hashed(text, newline="\n"):
                with open(path, "w", encoding="utf-8", newline=newline) as f:
                    f.write(text)
                return fc.function_hash(path, "f")
            base = hashed(body)
            self.assertEqual(hashed(body, "\r\n"), base)
            self.assertEqual(hashed(body.replace("x + 1\n", "x + 1   \n")), base)
            self.assertEqual(hashed(body.replace("'a'", "'b'")), base)              # another function: not this one
            self.assertNotEqual(hashed(body.replace("x + 1", "x + 2")), base)
            with self.assertRaises(LookupError):
                fc.function_hash(path, "missing")

        register = copy.deepcopy(register)             # the controls start from current hashes: a claim that
        for c in register["claims"]:                   # already awaits R&D would hide the fault planted on it
            for r in c["renderers"]:
                r["sha256"] = fc.function_hash(r["file"], r["function"])

        def added(check, mutated):
            """What the check says about the mutated register and did not say about the real one: the controls
            stand on their own, whatever state the real register is in."""
            before = check(register)
            return [p for p in check(mutated) if p not in before]

        def broken(edit):
            r = copy.deepcopy(register)
            edit(r["claims"][0], r)
            return r
        claim = register["claims"][0]
        # a renderer that moved after the verdict names the claim, the file and the verdict's date
        out = added(fc.problems_frozen, broken(lambda c, r: c["renderers"][0].update(sha256="0" * 64)))
        self.assertEqual(len(out), 1)
        self.assertIn(claim["id"], out[0])
        self.assertIn(claim["renderers"][0]["file"], out[0])
        self.assertIn(claim["verdict_date"], out[0])
        # a constant that moved
        out = added(fc.problems_constants, broken(lambda c, r: c["constants"][0].update(value=-1)))
        self.assertEqual(len(out), 1)
        self.assertIn(claim["constants"][0]["name"], out[0])
        # words that are no longer printed
        out = added(fc.problems_printed, broken(lambda c, r: c["renderers"][0]["contains"].append("words nobody prints")))
        self.assertEqual(len(out), 1)
        self.assertIn("words nobody prints", out[0])
        # the shape: a changed line neither corrected nor open, an open line that points nowhere, an unknown
        # verdict, a missing field
        changed = next(c for c in register["claims"] if c["verdict"] == "changed" and c["status"] == "closed")
        def idx(r):
            return r["claims"].index(next(c for c in r["claims"] if c["id"] == changed["id"]))
        r = copy.deepcopy(register)
        r["claims"][idx(r)].pop("corrected_in")
        self.assertEqual(len(added(fc.problems_shape, r)), 1)
        r = copy.deepcopy(register)
        r["claims"][idx(r)].update(status="open", open_ref="999.9")
        self.assertEqual(len(added(fc.problems_shape, r)), 1)
        r = copy.deepcopy(register)
        r["claims"][0]["verdict"] = "probably"
        self.assertEqual(len(added(fc.problems_shape, r)), 1)
        r = copy.deepcopy(register)
        del r["claims"][0]["verdict_date"]
        self.assertEqual(len(added(fc.problems_shape, r)), 1)
        # a retired claim whose words come back, or that names no decision
        r = copy.deepcopy(register)
        live = r["claims"][0]
        r["retired"] = [dict(live, id="back", retired_on="2026-12-12", retired_in="129.8")]
        self.assertTrue(any("still prints" in p for p in added(fc.problems_retired, r)))
        r["retired"] = [dict(register["retired"][0], retired_in="999.9")]
        self.assertEqual(len(added(fc.problems_retired, r)), 1)
        # an open line is listed, a closed one is not
        self.assertEqual({c["id"] for c in fc.open_claims(register)},
                         {c["id"] for c in register["claims"] if c["status"] == "open"})

    # -- the message sheet the owner approved on 2026-12-12 (SP_D_HANDOFF.md 129.8) -----------

    def test_95_the_touch_caption_claims_nothing_about_what_follows(self):
        """#6: no edge against uptrend days (128.5); the line says what happened and stops."""
        from alerts.telegram_paper import pattern_lines
        from timeutil import persian_day
        day = datetime(2026, 11, 13).date()
        lines = pattern_lines({"ranges": [(day, day, 252_700_000.0, 267_400_000.0, True)], "tests": [day], "events": []})
        self.assertEqual(lines[0], f"Touched the 20D EMA on {persian_day(day)} and bounced")
        self.assertNotIn("stronger than usual", "\n".join(lines))

    def test_96_update_says_the_dollar_is_yesterdays_only_while_it_is(self):
        """#7: under the discount line, before 13:00, while the reading's dollar is the one the day before ended on --
        the same test the pools use (analysis/morning_dollar.py), not a second rule."""
        import main
        from alerts import telegram_update_v1 as update
        from analysis import morning_dollar as md

        def at(day, hour, minute=0):                      # a Tehran clock time, stored as UTC
            return datetime(2026, 11, day, hour, minute) - timedelta(hours=3, minutes=30)

        session = _test_get_session()
        session.query(PlatformPrice).delete()
        session.query(MarketSnapshot).delete()
        session.commit()
        self.assertFalse(md.not_yet_updated(session, at(2, 10), 100.0), "no earlier day: nothing to compare with")
        for when, usd in ((at(1, 12), 99.0), (at(1, 20), 100.0), (at(2, 6), 100.0)):
            session.add(MarketSnapshot(timestamp=when, usd_irr=usd, premium_percent=-3.0, fair_price=1e8))
        session.commit()
        self.assertTrue(md.not_yet_updated(session, at(2, 10), 100.0), "a stale morning reading")
        self.assertTrue(md.not_yet_updated(session, at(2, 12, 59), 100.0))
        self.assertFalse(md.not_yet_updated(session, at(2, 13), 100.0), "13:00: an unmoved rate is the day's rate")
        self.assertFalse(md.not_yet_updated(session, at(2, 18), 100.0))
        self.assertFalse(md.not_yet_updated(session, at(2, 10), 101.0), "the dollar has moved")
        self.assertFalse(md.not_yet_updated(session, at(2, 10), None))
        for hour, usd in ((10, 100.0), (12, 100.0), (13, 100.0)):    # what the pools call stale, UPDATE calls old
            stale = at(2, hour) in md.stale_readings([(at(1, 20), 100.0), (at(2, hour), usd), (at(2, 15), 101.0)])
            self.assertEqual(md.not_yet_updated(session, at(2, hour), usd), stale, hour)
        real = main._read_session
        try:
            main._read_session = _test_get_session
            self.assertTrue(main._dollar_is_yesterdays(at(2, 10), 100.0))
            main._read_session = lambda: None
            self.assertFalse(main._dollar_is_yesterdays(at(2, 10), 100.0), "unread: no line")
        finally:
            main._read_session = real
        session.close()

        def block(premium, old):
            return update._build_the_number(
                premium, 1e8, 1.05e8, 1e8, {"WallGold": {"status": "OK", "price": 100_000_000}}, None, None, None,
                None, valuation=None, dollar_old=old).split("\n")
        note = ("<i>Dollar not yet updated today: this discount may be off by about half a point until 13:00.</i>")
        shown = block(-3.0, True)
        self.assertEqual(shown.index(note), next(i for i, line in enumerate(shown) if "below world price" in line) + 1)
        self.assertNotIn(note, block(-3.0, False))
        self.assertIn(note.replace("this discount", "this premium"), block(1.0, True), "a premium is named as one")
        self.assertNotIn(note, block(1.0, True))
        self.assertIn("dollar_old=_dollar_is_yesterdays(now, usd)", inspect.getsource(main.main))
        self.assertIn("dollar_old=dollar_old", inspect.getsource(update.send_update_v1))

    def test_97_a_move_is_large_from_the_80th_percentile_and_unusual_from_the_95th(self):
        """#8: at the 50th and 80th half of all moves were called large (128.11). The words are unchanged."""
        self.assertEqual((bp.LARGE_MOVE_PERCENTILE, bp.UNUSUAL_MOVE_PERCENTILE), (80, 95))
        values = [0.0]
        for k in range(1, 101):                            # a hundred moves of 0.01 .. 1.00 pp
            values.append(values[-1] + (k if k % 2 else -k) / 100)
        session = _test_get_session()
        session.query(PlatformPrice).delete()
        session.query(MarketSnapshot).delete()
        for index, premium in enumerate(values):
            session.add(MarketSnapshot(timestamp=NOW - timedelta(hours=len(values) - index), premium_percent=premium,
                                       fair_price=1e8))
        session.commit()
        labels = {size: bp.resolve_change_magnitude(session, change_pp=size, now=NOW).label
                  for size in (0.70, 0.90, 0.99)}
        session.close()
        self.assertEqual(labels, {0.70: "a normal move", 0.90: "a large move", 0.99: "unusually large"})

    def test_98_watch_names_the_lines_and_no_rate_for_a_break(self):
        """#9: no cell of the past breaks clears chance (128.8); the rest of WATCH is unchanged."""
        from types import SimpleNamespace
        from alerts.telegram_direction import _watch
        p = SimpleNamespace(price=200_000_000.0, position={
            "average": {"SMA50": 180_000_000.0}, "usd": {"sma50": 900_000.0, "close": 1_000_000.0}})
        self.assertEqual(_watch(p).split("\n"), [
            "<b>WATCH</b> (where the uptrend would end)",
            "18K: a close under 18.00M, its 50D MA (10.0% below today)",
            "Dollar: a close under 90,000 toman, its 50D MA (10.0% below today)",
            "Today: both far away, no warning."])

    def test_99_the_ema_line_gives_the_distance_and_the_date_and_no_call(self):
        """#10: the cross's edge reversed out of sample, so no "bullish" or "bearish" (128.8)."""
        from types import SimpleNamespace
        from alerts.telegram_direction import _trend
        from timeutil import persian_day
        for gap, side in ((1.2, "above"), (-1.2, "below")):
            p = SimpleNamespace(price=2e8, rally={"in_rally": False, "record_high": 2.5e8},
                                position={"dist": {"EMA20": 1.0, "EMA50": 2.0},
                                          "ema": {"since_date": "2026-11-24", "gap_pct": gap, "above": gap > 0}})
            line = _trend(p).split("\n")[-1]
            self.assertRegex(line, rf"^20D EMA 1\.2% {side} the 50D EMA since [^.]+$")
            self.assertNotRegex(line, "bullish|bearish")

    def test_100_the_three_day_rates_and_their_close_line_left_the_message_together(self):
        """#11 (128.13) wrote "The rates are for the 21:00 close." for the 3-day block; the block left NIGHT on 2027-01-02 (the owner, war)
        and the line went with it: the funds' chances name their own base ("Next trade week vs ... now")."""
        from alerts import telegram_nightly as night
        from analysis import paper
        from analysis import nightly as nightly_module
        three = nightly_module.three_day_line(2e8, 0.02, None)
        for hour in (0, 10, 20, 21, 22):
            text = night.build_nightly_message({"three_day": three, "pull": True, "at": datetime(2026, 11, 10, hour, 5), "market": None,
                                                "funds": None, "odds": [], "news": None, "headlines": 0})
            self.assertNotIn("The rates are for the 21:00 close.", text, hour)
            self.assertNotIn("NEXT 3 DAYS", text, hour)
        self.assertEqual(night.REPORT_AT, paper.REPORT_HOUR, "one hour for the recorded report")

    def test_101_the_buyers_zone_says_near_or_a_little_below_usual(self):
        """#12: a 15-25% shortfall read "near usual" in one week of eight (129.6)."""
        from alerts import telegram_nightly as night
        self.assertEqual(night.NOW_WORDS["BUYERS"], "near or a little below usual")
        self.assertEqual(night.LAST_WORDS["BUYERS"], "near or a little below usual")

    def test_102_the_pulse_names_its_figure_tgjus_close(self):
        """#14: one label stood for two figures (128.8). The pulse prints tgju's daily close and says so; NIGHT and
        /Direction print the platforms' price at tgju's level and keep "(market, tgju)"."""
        from types import SimpleNamespace
        from alerts import telegram_direction, telegram_nightly, telegram_pulse
        day, now = datetime(2026, 10, 21).date(), datetime(2026, 10, 22, 3, 0)
        for kind in telegram_pulse.KINDS:
            text = telegram_pulse.build_pulse_message((day, kind, 260e6, 280e6, 250e6), 270_500_000.0, now)
            self.assertIn("27.05M", text)
            self.assertIn("(tgju's close)", text, kind)
            self.assertNotIn("(market, tgju)", text, kind)
        night = telegram_nightly._now({"market": {
            "ref_date": "2026-10-21", "price": 270_500_000.0, "world": 4073.0, "usd": 2_608_000.0, "tether": None,
            "price_pct": -1.5, "world_pct": -1.7, "usd_pct": -1.2}, "discount": None})
        self.assertIn("18K 27.05M (market, tgju): −1.5%", night)
        head_line = telegram_direction._head(SimpleNamespace(price=270_500_000.0, position={}, rally={}))
        self.assertIn("18K <b>27.05M</b> (market, tgju)", head_line)
        for surface in (telegram_nightly._now, telegram_direction._head):
            self.assertNotIn("tgju's close)", inspect.getsource(surface))

    # -- NIGHT's chart, the owner's calls of 2026-12-12 (SP_D_HANDOFF.md 129.14, 129.17) ------

    def _night_chart_run(self, view=None, fail=False):
        """One 21:05 run's picture, from a stored panel and daily candles: what was handed to the renderer, what
        was written on the picture, and what /Direction answers from the same store."""
        import io as _io
        from contextlib import redirect_stdout
        from types import SimpleNamespace
        from matplotlib.axes import Axes
        import kpi_direction as kd
        import main
        import persistence.candle_cache as cc
        from alerts import chart, telegram, telegram_direction, telegram_nightly
        from analysis import direction
        from database.models import DirectionSnapshot, PaperActivity
        from database.repository import save_direction_snapshot

        when = datetime(2030, 1, 1, 9, 30)                    # later than any panel another test stored
        gold = kd._series([v * 1e6 for v in kd._cycles(1200)])
        rows = [SimpleNamespace(trade_date=d, open=c, high=h, low=lo, close=c, source_quality="COMPLETE")
                for d, h, lo, c in zip(*gold)]
        session = _test_get_session()
        session.query(DirectionSnapshot).delete()
        panel = direction.build_panel(gold, kd._usd(1200), now=when)
        save_direction_snapshot(session, panel, when.date(), "13:00")
        session.query(PaperActivity).filter(PaperActivity.account_id == 999999).delete()
        session.add(PaperActivity(account_id=999999, at=when, local_date=gold[0][-3], kind="TRADE", action="BUY",
                                  grams=5, price=gold[3][-3], cash=0, holding=5, value=0))
        session.commit()
        session.close()

        got = {"render": [], "texts": [], "photos": [], "panel": None, "order": [], "kept": []}
        real_render, real_text = chart.render, Axes.text

        def render(*args, **kwargs):
            got["render"].append(kwargs)
            return real_render(*args, **kwargs)

        def text(axes, x, y, s, *args, **kwargs):
            got["texts"].append(s)
            return real_text(axes, x, y, s, *args, **kwargs)

        def the_view(*args, **kwargs):
            if fail:
                raise RuntimeError("no view")
            return view

        saved = (main.get_session, main._nightly_view, main._record_nightly, main._keep_night, cc.candles,
                 telegram._send_photo, telegram_direction.send_direction, telegram_nightly.build_nightly_message,
                 telegram_nightly.send_nightly, direction.build_panel)
        try:
            main.get_session = _test_get_session
            cc.candles = lambda *a, **k: rows
            telegram_direction.send_direction = lambda p: got.__setitem__("panel", p)
            main._send_direction_report()
            direction.build_panel = lambda *a, **k: self.fail("the chart built a second panel")
            chart.render, Axes.text = render, text
            telegram._send_photo = lambda png, caption: got["order"].append("photo") or got["photos"].append(png) or 7
            main._nightly_view = the_view
            main._record_nightly = lambda *a: None
            main._keep_night = lambda now, body, sent, picture: got["kept"].append(picture)
            telegram_nightly.build_nightly_message = lambda v: "the message"
            telegram_nightly.send_nightly = lambda body: got["order"].append("text") or 8
            with redirect_stdout(_io.StringIO()):
                main._nightly_run({}, None, None, datetime(2026, 11, 10, 17, 35), {}, {"nightly": {"send": True}},
                                  lambda price: main._night_chart(when.date(), 999999, "room", price))
        finally:
            (main.get_session, main._nightly_view, main._record_nightly, main._keep_night, cc.candles,
             telegram._send_photo, telegram_direction.send_direction, telegram_nightly.build_nightly_message,
             telegram_nightly.send_nightly, direction.build_panel) = saved
            chart.render, Axes.text = real_render, real_text
            session = _test_get_session()
            session.query(DirectionSnapshot).delete()
            session.query(PaperActivity).filter(PaperActivity.account_id == 999999).delete()
            session.commit()
            session.close()
        got["trade_price"] = float(gold[3][-3])
        return got

    def test_103_the_charts_worded_levels_are_the_ones_direction_prints(self):
        """One stored panel, two surfaces: the chart's two worded lines carry /Direction's own lines at its own
        prices, the bare lines are the panel's others, and there are no Fibonacci levels."""
        from alerts.telegram_direction import build_direction_message
        got = self._night_chart_run({"odds_state": {}, "market": None, "three_day": None, "funds": None, "room": None})
        said = build_direction_message(got["panel"]).split("\n")
        levels = got["panel"].levels
        drawn = got["render"][0]
        printed = [line for line in said if line.startswith(("Resistance level ", "Support level "))]
        self.assertEqual(len(printed), 2, "the fixture has a level on each side")
        self.assertEqual([words for _p, _k, words in drawn["levels"]], printed)
        self.assertEqual([(p, k) for p, k, _w in drawn["levels"]],
                         [(levels["resistances"][0]["price"], "resistance"), (levels["supports"][0]["price"], "support")])
        self.assertEqual(drawn["supports"], [x["price"] for x in levels["supports"][1:]])
        self.assertEqual(drawn["resistances"], [x["price"] for x in levels["resistances"][1:]])
        self.assertEqual(drawn["fib"], [])
        for line in printed:
            self.assertIn(line, got["texts"], "written on the picture")

    def test_104_the_charts_live_mark_is_nows_18k_figure_or_nothing(self):
        """The mark is the value NOW prints, named as NOW names it, not a venue's sell price. Without the figure
        there is no mark, and the picture still goes, once, before the words. B and S stay at the trade prices."""
        from alerts import telegram_nightly
        price = 215_870_000.0
        market = {"ref_date": "2026-11-09", "price": price, "world": 4073.0, "usd": 2_608_000.0, "tether": None,
                  "price_pct": -1.5, "world_pct": -1.7, "usd_pct": -1.2}
        view = {"odds_state": {}, "market": market, "three_day": None, "funds": None, "room": None}
        got = self._night_chart_run(view)
        drawn = got["render"][0]
        self.assertIs(drawn["live"], market["price"], "the same value, not a second reading of it")
        self.assertIn("18K 21.59M (market, tgju)", "\n".join(telegram_nightly._now({"market": market, "discount": None})))
        self.assertIn(" now 21.59 (market, tgju)", got["texts"])
        self.assertEqual([(a, round(p)) for _d, a, p in drawn["trades"]], [("BUY", round(got["trade_price"]))],
                         "B and S stay at the trades' own prices")
        self.assertEqual(drawn["trades_label"], "B / S: the room's trades")
        self.assertEqual(got["order"], ["photo", "text"])
        self.assertEqual(got["kept"], [{"png": got["photos"][0], "accepted": True}])
        for missing in (dict(view=dict(view, market=None)), dict(view=dict(view, market=dict(market, price=None))),
                        dict(fail=True)):
            got = self._night_chart_run(**missing)
            self.assertIsNone(got["render"][0]["live"], missing)
            self.assertEqual(len(got["photos"]), 1, "the picture still goes")
            self.assertFalse([t for t in got["texts"] if "(market, tgju)" in t or t.startswith(" now")])

    def test_105_the_llm_shadow_holds_the_two_ai_keys_alone_and_sends_nothing(self):
        """The shadow comparison of the headline judges (SP_D_HANDOFF.md 130.5): its own workflow beside production,
        holding GROQ_API_KEY and OPENROUTER_API_KEY only, no environment (so production's secrets cannot be read,
        section 92), writing to the branch llm-shadow alone; the script opens no database and sends no message."""
        flow = (REPO / ".github" / "workflows" / "llm-shadow.yml").read_text(encoding="utf-8")
        steps = "\n".join(line for line in flow.splitlines() if not line.lstrip().startswith("#"))
        for word in ("environment:", "DATABASE_URL", "TELEGRAM_", "toJSON(secrets", "secrets: inherit"):
            self.assertNotIn(word, steps, word)
        self.assertEqual(sorted(re.findall(r"secrets\.(\w+)", flow)), ["GROQ_API_KEY", "OPENROUTER_API_KEY"])
        self.assertIn('workflows: ["Gold Premium Monitor"]', steps)
        self.assertIn("contains(github.event.workflow_run.run_started_at, 'T17:')", steps, "after the 21:00 Tehran run")
        self.assertIn("LEDGER_BRANCH: llm-shadow", steps)
        self.assertEqual(flow.count("git push"), 1)
        self.assertIn('git push -q origin "HEAD:${LEDGER_BRANCH}"', steps)
        production = (REPO / ".github" / "workflows" / "gold-monitor.yml").read_text(encoding="utf-8")
        self.assertNotIn("shadow.py", production, "production's workflow does not run it")
        script = (REPO / "research" / "llm_shadow.py").read_text(encoding="utf-8")
        self.assertNotRegex(script, r"(?m)^ *(?:from|import) +(?:database|alerts|persistence)\b", "no database, no message")

    def test_106_the_shadow_and_production_judge_by_the_same_functions(self):
        """The headline judges' vote (SP_D_HANDOFF.md 130.6, the owner, 2026-12-16): production's lens and the shadow
        that records the four judges ask them, vote and sum up through news_lens alone. The shadow restates none of it,
        and the same answers give the same picks through both."""
        import importlib.util
        import json as _json
        from intelligence import news_lens
        spec = importlib.util.spec_from_file_location("llm_shadow_read", REPO / "research" / "llm_shadow.py")
        shadow = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(shadow)
        self.assertIs(shadow.news_lens, news_lens)
        source = (REPO / "research" / "llm_shadow.py").read_text(encoding="utf-8")
        for restated in ("def vote", "def settle", "def collect", "def ask_free", "def agree", "VOTE_MIN", "FREE_TOKENS",
                         "FREE_REASONING", "FREE_DEADLINE =", "LINE_ORDER", "def ask_decider", "def decider_picks", "DECIDER_TOP"):
            self.assertNotIn(restated, source, restated)
        for used in ("news_lens.collect(", "news_lens.settle("):
            self.assertIn(used, source, used)
        production = inspect.getsource(news_lens.read)
        self.assertIn("collect(heads, key, free_key, post, sleep)", production)
        self.assertIn("settle(heads, judged, key, post)", production)
        self.assertIn("vote(heads, judged, merged)", inspect.getsource(news_lens._voted))

        heads = [f"story {n} without digits" for n in "abcdefg"]
        replies = {"qwen/qwen3.8-27b": ([1, 2, 4], [3], [5]), "openai/gpt-oss-120b": ([1, 2], [3], [5, 6]),
                   "perplexity/pplx-decider-v1.3:free": ([1, 2, 4], [3], []), "nvidia/nemotron-3.5-super-vl:free": ([1, 4], [3], [])}
        words = "zero one two three four five six seven".split()

        class Answer:
            status_code, headers = 200, {}

            def __init__(self, content):
                self.text, self.content = content, content

            def json(self):
                return {"choices": [{"message": {"content": self.content}, "finish_reason": "stop"}]}

            def raise_for_status(self):
                pass

        def post(url, headers=None, json=None, timeout=None):
            if "messages" not in json:                            # the decider, on the Decisions endpoint: labels, no text
                strike, deal, _ = replies[json["model"]]
                labelled = {f"h{i}": {"type": "choice", "choice": "neither", "probabilities": {"strike": 0.1, "deal": 0.1, "neither": 0.8}}
                            for i in range(1, len(heads) + 1)}
                for side, ids in (("strike", strike), ("deal", deal)):
                    for rank, i in enumerate(ids):
                        labelled[f"h{i}"] = {"type": "choice", "choice": side,
                                             "probabilities": {"strike": 0.1, "deal": 0.1, "neither": 0.1, side: 0.9 - 0.1 * rank}}

                class Labels(Answer):
                    def json(self):
                        return {"answers": labelled}
                return Labels("")
            if json["messages"][0]["content"] == news_lens.SUM_UP:
                return Answer(_json.dumps({"read": "The picked lines point toward a strike and toward a deal."}))
            strike, deal, gold = replies[json["model"]]
            pick = lambda ids: [{"id": i, "en": f"line {words[i]}"} for i in ids]
            return Answer(_json.dumps({"strike": pick(strike), "deal": pick(deal), "gold": pick(gold)}))

        through_production = news_lens.read(heads, key="g", post=post, free_key="o", sleep=lambda s: None)
        _, pairs = shadow.judge(heads, "g", "o", post=post, sleep=lambda s: None)
        through_shadow = pairs["vote"]
        keys = ("strike", "deal", "gold", "read", "models", "rule", "votes")
        self.assertEqual({k: _json.loads(_json.dumps(through_production[k])) for k in keys},
                         {k: _json.loads(_json.dumps(through_shadow[k])) for k in keys})
        self.assertEqual(through_production["rule"], "vote")
        self.assertEqual(news_lens.FREE_MODELS, ("nvidia/nemotron-3.5-super-vl:free",))
        self.assertEqual(news_lens.LINE_ORDER, ("openai/gpt-oss-120b", "qwen/qwen3.8-27b") + news_lens.FREE_MODELS)
        self.assertEqual(news_lens.VOTERS, news_lens.LINE_ORDER + (news_lens.DECIDER,), "it votes, last, and writes no line")
        self.assertEqual(through_production["models"], ["qwen/qwen3.8-27b", "openai/gpt-oss-120b", "nvidia/nemotron-3.5-super-vl:free",
                                                        "perplexity/pplx-decider-v1.3:free"])

    def test_107_production_passes_the_two_ai_keys_and_only_those_to_the_lens(self):
        """The lens's four judges (SP_D_HANDOFF.md 130.6): the run that builds NIGHT holds OPENROUTER_API_KEY beside
        GROQ_API_KEY, both repository secrets, in the step that runs main and in no other. The state lists are not
        changed by it (test_52, test_59); no production secret is passed to any other workflow (test_69, test_105)."""
        text = (REPO / ".github" / "workflows" / "gold-monitor.yml").read_text(encoding="utf-8").replace("\r\n", "\n")
        self.assertEqual(text.count("OPENROUTER_API_KEY"), 2, "its name and its secret, once")
        self.assertEqual(text.count("OPENROUTER_API_KEY: ${{ secrets.OPENROUTER_API_KEY }}"), 1)
        step = text.split("OPENROUTER_API_KEY: ${{ secrets.OPENROUTER_API_KEY }}", 1)[1].split("\n      - name:", 1)[0]
        self.assertIn("python src/main.py", step, "in the env of the step that runs main")
        self.assertIn("GROQ_API_KEY: ${{ secrets.GROQ_API_KEY }}", text)
        self.assertEqual(sorted(set(re.findall(r"secrets\.([A-Z_]+)", text))),
                         ["DATABASE_URL", "GROQ_API_KEY", "OPENROUTER_API_KEY", "RELAY_TOKEN", "RELAY_URL", "TELEGRAM_BOT_TOKEN",
                          "TELEGRAM_CHAT_ID"])


    def test_108_the_ceasefire_odds_are_read_in_one_place_and_the_lens_keeps_the_state_of_the_read(self):
        """130.21: NIGHT said "No market priced the ceasefire tonight" on 21 nights while the markets were open: the reader's
        wording was a year old. The reader says four things (ok / none / unread / unparsed) and the lens keeps which; an
        unread question is printed by the collector, the same night, and Israel's market is named only to be left out."""
        poly = _read(SRC / "collector" / "polymarket.py")
        for word in ('"none"', '"unread"', '"unparsed"', "UNPARSED", "ISRAEL", "public-search"):
            self.assertIn(word, poly)
        self.assertIn("effective", poly, "the wording of the day")
        lens_src = _read(SRC / "analysis" / "lens.py")
        self.assertIn("read_odds", lens_src)
        self.assertIn('"odds_read"', lens_src)
        for path in ("alerts/telegram_lens.py", "alerts/telegram_nightly.py"):
            self.assertNotIn("collector.polymarket", _read(SRC / path), f"{path} reads the odds itself")


    def test_109_the_tether_change_is_read_against_the_reading_the_header_names(self):
        """130.21: the header says "our reading of <yesterday>, 21:01"; the Tether change was tgju's tick against tgju's daily
        close (+0.5, +0.9, +0.9% where the night before's message gave +1.18, +0.50, +1.73%). Under that header it is tonight's
        Tether against the one last night's message read, one source at both ends; state.json carries it from night to night
        (the pull reads it and never writes it)."""
        import contextlib
        import io
        from alerts import telegram_nightly
        from analysis import lens as _lens
        day, ref_at = "2026-12-21", datetime(2026, 12, 21, 17, 31)
        reference = {"day": day, "at": ref_at, "price": 249_500_000.0, "world": 3_575.0, "usd": 2_890_000.0, "fair": 255_000_000.0,
                     "index_gap": -2.0}
        candles = {"geram18": [{"date": day, "close": 249_000_000.0}], "ons": [{"date": day, "close": 3_580.0}],
                   "price_dollar_rl": [{"date": day, "close": 2_890_000.0}],
                   "crypto-tether-irr": [{"date": day, "close": 2_935_300.0}], "tether_history": []}
        with contextlib.redirect_stdout(io.StringIO()):
            view = _lens.build_view({"wallgold": {"status": "OK", "price": 250_000_000.0}}, 3_590.0, 2_895_000.0,
                                    datetime(2026, 12, 22, 17, 30), fetch_candles=lambda: candles, fetch_odds=lambda now: [],
                                    news=lambda: (None, 0), fetch_tether=lambda: 2_950_000.0, reference=reference,
                                    previous_tether={"day": day, "price": 2_915_600.0, "src": "tgju"})
        text = "\n".join(telegram_nightly._now(dict(view, discount=None)))
        self.assertIn("vs our reading of", text)
        self.assertIn("Tether 295,000: +1.2%", text, "against last night's, not +0.5% against tgju's close")
        main_src = _read(SRC / "main.py")
        self.assertIn('previous_tether=[kept.get("tether"), kept.get("tether_prev")]', main_src)
        self.assertIn('(state.get("lens") or {}).get("tether_prev")', main_src)
        self.assertEqual(main_src.count('state["lens"]["tether"] = view["tether_state"]'), 1, "only the night's own run keeps it")


    def test_110_the_four_judges_share_one_scope_and_the_shadow_says_which_prompt_it_ran(self):
        """130.21: Syria-Israel talks stood under "Toward a deal" (12-30) and a strike in Lebanon under strike (12-27). Groq's
        two and Nemotron read SYSTEM, the decider reads its criteria: both are built from the same three sentences, the shadow's
        extended prompt is SYSTEM with one phrase replaced, and every recorded night says which prompt judged it."""
        sys.path.insert(0, str(REPO / "research"))
        import llm_shadow
        from intelligence import news_lens
        for scope in (news_lens.SCOPE_STRIKE, news_lens.SCOPE_DEAL, news_lens.SCOPE_NEITHER):
            self.assertIn(scope, news_lens.SYSTEM + json.dumps(news_lens.DECIDER_CRITERIA))
            self.assertIn(scope, llm_shadow.EXTENDED_SYSTEM)
        self.assertIn(news_lens.SCOPE_STRIKE, news_lens.DECIDER_CRITERIA["strike"])
        self.assertIn(news_lens.SCOPE_DEAL, news_lens.DECIDER_CRITERIA["deal"])
        self.assertIn(news_lens.SCOPE_NEITHER, news_lens.DECIDER_CRITERIA["neither"])
        self.assertIn('"prompt_version": news_lens.PROMPT_VERSION', _read(REPO / "research" / "llm_shadow.py"))
        out = news_lens.settle(["a headline of one kind", "another of a second"], {}, None)
        self.assertIsNone(out, "nobody answered: nothing, and no version to state")

    def test_111_the_phone_and_the_funds_view_agree_on_a_session_the_phone_did_not_read(self):
        """The phone (iran_node/node) writes a day absent from TSETMC's lists as MISSING, not as a count of 0; production reads
        its ':p' rows only and never calls an unread day closed; a session is named as not read only while the phone still asks
        for it; and the block names every session of the week that is missing (12-29 named Tuesday's and not Monday's)."""
        from datetime import date, timezone
        sys.path.insert(0, str(REPO / "iran_node"))
        import node
        from analysis import nightly
        self.assertEqual(node.NO_SESSION_AFTER_DAYS, nightly.MISSING_DAYS)
        self.assertEqual(node.SESSION_ANSWERED, nightly.SESSION_ANSWERED)
        source = _read(REPO / "iran_node" / "node.py")
        self.assertIn('"status": "MISSING"', source)
        repo = _read(REPO / "src" / "database" / "repository.py")
        self.assertIn('parts[2] == "p"', repo, "a 0 without the phone's ':p' is not a count of the day")
        # the row the phone writes is the row production reads, whichever way the day went
        from database.connection import init_db, get_session
        from database.models import IranNodeReading
        from database.repository import get_session_evidence
        init_db()
        session = get_session()
        try:
            session.query(IranNodeReading).delete()
            session.commit()
            day = date(2026, 12, 29)
            at = datetime(2026, 12, 29, 16, 0)
            fund_codes = [code for code, _ in node.SESSION_FUNDS]
            cases = (("absent", {c: [{"dEven": 20261228, "zTotTran": 900.0}] for c in fund_codes}, "unknown"),
                     ("zeros", {c: [{"dEven": 20261229, "zTotTran": 0.0}] for c in fund_codes}, "closed"),
                     ("traded", {c: [{"dEven": 20261229, "zTotTran": 1500.0}] for c in fund_codes}, "traded"))
            real_get = node.requests.get
            try:
                for name, lists, expected in cases:
                    session.query(IranNodeReading).delete()
                    session.commit()

                    class Reply:
                        status_code = 200

                        def __init__(self, url):
                            self.code = url.split("/GetClosingPriceDailyList/")[1].split("/")[0]

                        def json(self):
                            return {"closingPriceDaily": lists[self.code]}
                    node.requests.get = lambda url, **kw: Reply(url)
                    rows = node.read_session(remember=False, any_minute=True, now=at.replace(tzinfo=timezone.utc))
                    for row in rows:
                        session.add(IranNodeReading(node="s10", observed_at=at, payload=row["payload"],
                                                    **{k: row[k] for k in ("source", "instrument", "value", "status", "detail")}))
                    session.commit()
                    state = nightly.session_state(*get_session_evidence(session, day, datetime(2026, 12, 28, 20, 30)))
                    self.assertEqual(state, expected, name)
            finally:
                node.requests.get = real_get
        finally:
            session.close()
        # every missing session of the week is named; a day the phone no longer asks for is not
        flows = {date(2026, 12, 19): [9e11, 900, 9e11, 800], date(2026, 12, 20): [9e11, 900, 9e11, 800]}
        older = {date(2026, 12, d): [9e11, 900, 9e11, 800] for d in (5, 6, 7, 8, 9, 12, 13, 14, 15, 16)}
        view = nightly.funds_view({**older, **flows}, date(2026, 12, 22), "traded")
        self.assertEqual(view["missing"], [date(2026, 12, 21), date(2026, 12, 22)])
        from alerts import telegram_nightly
        text = "\n".join(telegram_nightly._funds_block({"funds": view, "funds_line": None}))
        self.assertIn("Monday's not read yet)", text)
        self.assertIn(telegram_nightly.PENDING.format("Tuesday"), text)
        unknown = nightly.funds_view({**older, **flows}, date(2026, 12, 22), None)
        self.assertIn("Monday's and Tuesday's not read yet)", "\n".join(telegram_nightly._funds_block({"funds": unknown, "funds_line": None})))
        far = nightly.funds_view({**older, **flows}, date(2026, 12, 23))
        self.assertEqual(far["missing"], [date(2026, 12, 21), date(2026, 12, 22), date(2026, 12, 23)])
        late = nightly.funds_view({**older, **flows}, date(2026, 12, 25))
        self.assertEqual(late["missing"], [date(2026, 12, 23)], "Friday: Tuesday's is past the phone's asking, Wednesday's is not")
        self.assertEqual(nightly.funds_view({**older, **flows}, date(2026, 12, 26))["missing"], [date(2026, 12, 26)],
                         "a new week names its own Saturday, not last week's Wednesday")


if __name__ == "__main__":
    print("=" * 55)
    print("CROSS-CUTTING COHERENCE")
    print("=" * 55)
    for key, entry in ACCEPTED.items():
        print(f"  accepted divergence: {key}")
        print(f"      {entry['what']}")
        print(f"      recorded in {entry['doc'][0]} ({entry['doc'][1]})")
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import freeze_claim
    for claim in freeze_claim.open_claims(freeze_claim.load()):
        print(f"  open claim, held for the owner: {claim['id']} ({claim['verdict']}, {claim['surface']})")
        print(f"      {claim['printed']}")
        print(f"      recorded in SP_D_HANDOFF.md ({claim['open_ref']}); RD_DATA_MAP {claim['map_ref']}")
    print()
    suite = unittest.TestLoader().loadTestsFromTestCase(KPICoherence)
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    total = result.testsRun
    passed = total - len(result.failures) - len(result.errors)
    print()
    print("=" * 55)
    print(f"COHERENCE KPI RESULT: {passed}/{total} PASS")
    print("=" * 55)
    sys.exit(0 if result.wasSuccessful() else 1)
