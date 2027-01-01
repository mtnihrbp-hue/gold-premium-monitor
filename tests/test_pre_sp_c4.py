"""Tests for PRE-SP-C.4: Analysis Snapshot Integration."""

import sys
sys.path.insert(0, "src")

import os
import unittest
from datetime import datetime, timedelta

os.environ["DATABASE_URL"] = "sqlite:///:memory:"

from database.connection import init_db, Base, get_session
from database.repository import (
    save_market_snapshot,
    save_market_state,
    save_analysis_snapshot,
    save_price_observation,
    get_latest_analysis_snapshot,
    get_analysis_snapshots,
)
from database.models import AnalysisSnapshot, MarketState
from analysis.snapshot_builder import build_analysis_snapshot
from analysis.regime import RegimeClassifier


class TestPreSPC4(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        init_db()

    def setUp(self):
        self.session = get_session()
        self._seed_market_data()

    def tearDown(self):
        for table in reversed(Base.metadata.sorted_tables):
            self.session.execute(table.delete())
        self.session.commit()
        self.session.close()

    def _seed_market_data(self):
        now = datetime.utcnow()
        sid = save_market_snapshot(
            timestamp=now,
            fair_price=1900000.0,
            premium_percent=-1.2,
            world_gold_usd=2400.50,
            usd_irr=50000.0,
            signal="WAIT",
            confidence=0.75,
            platform_prices=[],
        )
        ms = MarketState(
            snapshot_id=sid,
            valuation_state="CHEAP",
            momentum_state="IMPROVING",
            premium_direction="DISCOUNT WIDENING",
            structure_state="DISCOUNT_DOMINANT",
            platform_average=1900000.0,
            platform_high=1905000.0,
            platform_low=1895000.0,
            platform_spread=10000.0,
            platforms_below_fair=3,
            platforms_above_fair=0,
            conflict_state="NONE",
            candidate_decision="BUY",
            final_decision="WAIT",
            reason="Test state",
            timestamp=now,
        )
        self.session.add(ms)
        self.session.commit()

        for i, price in enumerate([190, 192, 191, 193, 195, 194, 196]):
            ts = now - timedelta(hours=7 - i)
            save_price_observation("REP_IRAN_GOLD", "milli", ts, float(price) * 1000000, "FRESH")

        save_price_observation("USD/IRR", "bonbast", now, 50000.0, "FRESH")
        save_price_observation("USD/IRR", "bonbast", now - timedelta(hours=1), 49800.0, "FRESH")
        return sid, ms.id

    def test_snapshot_includes_regime_state(self):
        now = datetime.utcnow()
        oid = build_analysis_snapshot(analysis_timestamp=now)
        self.assertGreater(oid, 0)
        latest = get_latest_analysis_snapshot()
        self.assertIn(latest.regime_state, ["NORMAL", "FEAR", "PANIC", "RELIEF", "UNKNOWN"])

    def test_snapshot_includes_technical_json(self):
        now = datetime.utcnow()
        build_analysis_snapshot(analysis_timestamp=now)
        latest = get_latest_analysis_snapshot()
        self.assertIsNotNone(latest.technical_state_json)
        self.assertIn("representative_price", latest.technical_state_json)
        self.assertIn("support_levels", latest.technical_state_json)
        self.assertIn("resistance_levels", latest.technical_state_json)

    def test_representative_price_in_snapshot(self):
        now = datetime.utcnow()
        build_analysis_snapshot(analysis_timestamp=now)
        latest = get_latest_analysis_snapshot()
        tech = latest.technical_state_json
        self.assertIsNotNone(tech["representative_price"])
        self.assertEqual(tech["representative_price"]["source"], "milli")
        self.assertEqual(tech["representative_price"]["status"], "AVAILABLE")

    def test_support_resistance_persisted(self):
        now = datetime.utcnow()
        build_analysis_snapshot(analysis_timestamp=now)
        latest = get_latest_analysis_snapshot()
        tech = latest.technical_state_json
        self.assertIsNotNone(tech["support_levels"])
        self.assertIsNotNone(tech["resistance_levels"])

    def test_regime_persisted(self):
        now = datetime.utcnow()
        build_analysis_snapshot(analysis_timestamp=now)
        latest = get_latest_analysis_snapshot()
        self.assertIsNotNone(latest.regime_state)
        self.assertIn(latest.regime_state, ["NORMAL", "FEAR", "PANIC", "RELIEF", "UNKNOWN"])

    def test_regime_evidence_persisted(self):
        now = datetime.utcnow()
        build_analysis_snapshot(analysis_timestamp=now)
        latest = get_latest_analysis_snapshot()
        dq = latest.data_quality_json or {}
        self.assertIn("regime", dq)

    def test_hysteresis_survives_recreation(self):
        now = datetime.utcnow()
        oid1 = build_analysis_snapshot(analysis_timestamp=now)
        self.assertGreater(oid1, 0)
        snap1 = get_latest_analysis_snapshot()
        classifier = RegimeClassifier()
        classifier.restore_state(
            previous_state=snap1.regime_state,
            candidate_state=snap1.regime_candidate_state,
            confirmation_count=snap1.regime_confirmation_count or 0,
        )
        self.assertEqual(classifier._previous_state, snap1.regime_state)
        self.assertEqual(classifier._candidate_state, snap1.regime_candidate_state)
        self.assertEqual(classifier._confirmation_count, snap1.regime_confirmation_count or 0)

    def test_second_run_reconstructs_regime(self):
        now = datetime.utcnow()
        build_analysis_snapshot(analysis_timestamp=now)
        snap1 = get_latest_analysis_snapshot()
        first_regime = snap1.regime_state
        later = now + timedelta(minutes=30)
        oid2 = build_analysis_snapshot(analysis_timestamp=later)
        self.assertGreater(oid2, 0)
        snap2 = get_latest_analysis_snapshot()
        self.assertEqual(snap2.previous_regime, first_regime)

    def test_confirmation_count_survives(self):
        now = datetime.utcnow()
        build_analysis_snapshot(analysis_timestamp=now)
        snap1 = get_latest_analysis_snapshot()
        later = now + timedelta(minutes=30)
        build_analysis_snapshot(analysis_timestamp=later)
        snap2 = get_latest_analysis_snapshot()
        self.assertIsNotNone(snap2.regime_confirmation_count)

    def test_regime_transition_deterministic(self):
        now = datetime.utcnow()
        build_analysis_snapshot(analysis_timestamp=now)
        oid_dup = build_analysis_snapshot(analysis_timestamp=now)
        self.assertEqual(oid_dup, -1)

    def test_unknown_technical_explicit(self):
        for table in reversed(Base.metadata.sorted_tables):
            if table.name == "price_observations":
                self.session.execute(table.delete())
        self.session.commit()
        now = datetime.utcnow()
        build_analysis_snapshot(analysis_timestamp=now)
        latest = get_latest_analysis_snapshot()
        tech = latest.technical_state_json
        self.assertEqual(tech["structure_status"], "INSUFFICIENT_DATA")

    def test_c2_snapshot_behavior_intact(self):
        now = datetime.utcnow()
        oid = build_analysis_snapshot(analysis_timestamp=now)
        self.assertGreater(oid, 0)
        latest = get_latest_analysis_snapshot()
        self.assertEqual(latest.snapshot_type, "analysis")
        self.assertIsNotNone(latest.source_run_id)
        self.assertIsNotNone(latest.analysis_timestamp)

    @staticmethod
    def _invi_page(body):
        """A canned Invi page: these tests checked the collector against the live site, which made them fail whenever it was
        unreachable (2027-01-02). What they check -- the contract, the registration, the isolation -- needs no network."""
        class Page:
            text = body

            @staticmethod
            def raise_for_status():
                return None
        return lambda *args, **kwargs: Page

    def test_invi_collector_contract(self):
        from unittest import mock
        from collector import invi
        from collector.invi import get_invi_price
        page = ('<html><script id="__NEXT_DATA__" type="application/json">'
                '{"props": {"pageProps": {"success": {"result": {"summary": {"current_price": "251900"}}}}}}'
                '</script></html>')
        with mock.patch.object(invi.requests, "get", self._invi_page(page)):
            result = get_invi_price()
        self.assertEqual(result["price"], 251900000.0, "the source's unit is 1/1000 of the monitor's")
        with mock.patch.object(invi.requests, "get", self._invi_page('<html>"current_price":"251900"</html>')):
            result = get_invi_price()
        self.assertEqual(result["price"], 251900000.0, "the regex fallback reads the same price")
        with mock.patch.object(invi.requests, "get", self._invi_page("<html>no price</html>")):
            with self.assertRaises(ValueError):
                get_invi_price()
        self.assertIn("platform", result)
        self.assertIn("price", result)
        self.assertIn("status", result)
        self.assertEqual(result["platform"], "Invi")
        self.assertEqual(result["status"], "OK")
        self.assertIsInstance(result["price"], (int, float))

    def test_invi_in_platform_collection(self):
        from collector.iran import COLLECTORS
        from collector.invi import get_invi_price
        self.assertIn(get_invi_price, COLLECTORS)

    def test_invi_failure_isolated(self):
        from unittest import mock
        from collector import iran

        def get_invi_price():
            raise ConnectionError("Invi unreachable")

        def get_milli_price():
            return {"platform": "Milli", "price": 2.5e8}
        with mock.patch.object(iran, "COLLECTORS", [get_milli_price, get_invi_price]):
            try:
                markets = iran.get_market_prices()
            except Exception as e:
                self.fail(f"get_market_prices crashed: {e}")
        self.assertIsInstance(markets, dict)
        self.assertEqual(markets["Milli"], {"price": 2.5e8, "status": "OK"}, "one platform failing costs only that platform")
        self.assertIsNone(markets["Invi"]["price"])
        self.assertTrue(markets["Invi"]["status"].startswith("ERROR"))

    def test_invi_does_not_alter_fallback(self):
        from analysis.representative_price import FALLBACK_CHAIN
        self.assertEqual(FALLBACK_CHAIN, ["milli", "ayyareh", "wallgold"])

    def test_c3_primitives_pure(self):
        from analysis.representative_price import get_representative_price
        from analysis.structure import build_structure_state
        from analysis.regime import RegimeClassifier
        r1 = get_representative_price()
        r2 = get_representative_price()
        self.assertEqual(r1.source, r2.source)
        self.assertEqual(r1.price, r2.price)
        s1 = build_structure_state(min_history=5, neighborhood_size=1)
        s2 = build_structure_state(min_history=5, neighborhood_size=1)
        self.assertEqual(s1.status, s2.status)

    def test_regime_no_decision(self):
        now = datetime.utcnow()
        build_analysis_snapshot(analysis_timestamp=now)
        latest = get_latest_analysis_snapshot()
        self.assertNotIn(latest.regime_state, ["BUY", "SELL", "WAIT"])

    def test_candidate_final_separation(self):
        now = datetime.utcnow()
        build_analysis_snapshot(analysis_timestamp=now)
        latest = get_latest_analysis_snapshot()
        self.assertIsNotNone(latest.market_state_id)


if __name__ == "__main__":
    unittest.main()
