# RD data map (Track D, from 2026-12-11)

What data exists for intraday and daily prediction of 18K, how far back, at what resolution, from where it can be
fetched, how it was checked against an independent series, and where it fails. Data lives in `research/data/`
(git-ignored); the scripts that fetch and check it are `research/rd_dm_*.py`.

Sections: 1 tgju's daily dates; 2 the research that joined them to other series; 3-7 the blocks D1-D5 (to come).

## 1. tgju's daily series: dated a day early until 2025-08

**The finding** (`rd_dm_tgju_dates.py`; RD_ORDERFLOW.md 6.6):
- tgju's Iranian daily series (18K `geram18`, the dollar `price_dollar_rl`, the coins `sekee` and `sekeb`, the
  `mesghal`, the half and quarter coins) carry each session under the previous day's label, from the first row
  through the row labelled 2025-08-06. Correct from 2025-08-09.
- Tether (`crypto-tether-irr`) is shifted through 2025-08-08; that row repeats 08-09's close and is dropped.
- World gold (`ons`) is dated correctly.
- **Filler rows:** before 2023-10-21, Thursday-labelled rows with high = low = close carry no session: 181 in 18K,
  200 in the dollar.
- **Checked against** TSETMC's fund closes, exchange Tether (Wallex, Ramzinex, Tabdeal) and HistData's world gold:
  each matches tgju only after the shift.
- **Residual uncertainty:** 24% of the shifted rows sit before a gap in tgju's labels (mostly Wednesday rows), so the
  true day may be a Thursday or a Saturday.
- **Two labelling eras:** to 2023-10, labels run Saturday to Thursday (or Wednesday) with no Friday; from 2023-10-27 to
  2025-08-01 they run Friday to Wednesday.

**Research's one 18K series** (the main session, 2026-12-11; RD_ORDERFLOW.md 6.9): production's own fetch
(`collector.tgju.fetch_daily_candles`), on true dates, fillers dropped (`rd_dm_prod_series.py` →
`research/data/rd_dm/tgju_prod_corrected.json`; `RD_TGJU_DATES=prod`). The dollar is taken the same way.

**tgju's revisions** (`research/data/rd_dm/tgju_revisions.json`): the research fetch `tgju_more.json` (another
endpoint, 2026-10-30) differs from production's fetch on 291 18K closes and 297 dollar closes (18K: median 0.29%, 12
over 2%; mostly 2013-2019). Against TSETMC's fund closes, the one independent check, 265 of the 291 fall on days with
no fund session and the rest split; not decided, production's fetch kept as the base.

**Production is not affected for current readings:** its own tgju candles since 2026-08 are aligned (0.92 against its
readings on the same day).

## 2. The research that joined tgju's dailies before 2025-08 to another series

Listed, not re-run (the main session's item 5). Built by `rd_dm_tgju_users.py` (each script's inputs, and every line of
SP_D_HANDOFF.md that names it; `research/data/rd_dm/tgju_users.txt`), then read by hand.

**What the shift does to a join.** Before 2025-08, a tgju row labelled D holds session D+1. Joined by date to a
correctly dated series X:
- **X on day D is paired with 18K of D+1.** A lead-lag at one day is moved by a whole day: "X leads 18K" and "18K leads
  X" can swap, and a same-day relation can appear as a one-day lead.
- **build_panel's `gap` and `world18`** (18K against world gold x the dollar) take `ons_prev`, world gold's close of
  the day before the label: one session stale against the 18K and dollar they divide.
- **Outcomes of 20 days and more** move by one session in 20: small, but not zero where the effect is small.
- **The filler rows** add a zero-move session on about one Thursday in four before 2023-10.

**Most exposed: one-day lead-lag claims** (the shift is the size of the effect measured):

| Script | The claim and its number | Joined to | Section |
|---|---|---|---|
| `rd_fair_lag_daily.py` | "daily, 12 years: no lag at all": today's fair-vs-18K gap against tomorrow's move, +0.01 (2014-2023), +0.04 (2024-2026) | world gold (`ons`) | SP-D 10 |
| `rd_smart_money.py` (SP-D 15's version, 0721fd2, on `tgju_history.json`) | "the funds follow 18K by a day": 18K yesterday against the funds today +0.42, the funds today against 18K tomorrow -0.01. With tgju a day early, "18K yesterday" is the funds' own session: **most likely the shift**, as D1a found for Ayyar's price and NAV. Buyer power IC +0.05 / +0.06 | the funds' seed (TSETMC) | SP-D 15; the rewrite for 48.4 (big tickets, describes only) |
| `rd_tether_lead.py` | Tether's weekend move against Saturday's dollar / 18K, r = +0.53 / +0.53 (2020-11 to 2023-06), +0.61 / +0.46 after | tgju's Tether (shifted 2 days longer; 2020-11 to 2021 matches no exchange) | SP-D 42.4 |
| `rd_cbi_horizons.py` | after an intervention the dollar rose more than its control (+2.88% / +5.53% / +9.92% at 5 / 10 / 20 days, B) | CBI headlines (correct dates) | SP-D 41.3, 42.8 |
| `rd_news_events.py` | keywords find no events; the dollar's median 3-day move +0.53% on all days | Telegram posts (correct dates) | SP-D 35.9 |

**The panel's `gap`, `world18` or `ons_prev`** (world gold one session stale until 2025-08):

| Script | Its number | Section |
|---|---|---|
| `build_panel.py` | the research table itself, `panel.json` | SP-D 72.1 |
| `rd_forecast_1.py` | 18K beat fixed income 65% / 54% / 68% at 20 days; the Brier table | SP-D 72.3 |
| `rd_engine_drift.py` (E-4) | the drift anchors' Brier skill | SP-D 74.11 |
| `rd_fall_risk.py` (E-5) | R3: Brier +3.1% / +1.6% / +10.7%, AUC 0.59 / 0.71 / 0.76; R10 | SP-D 77.3 |
| `rd_range_e11.py` (E-11) | the quantile models against the calm band (inputs: the ounce's move, the platforms' gap) | SP-D 99.2 |
| `rd_forecast_e12.py` (E-12) | G1 GJR-GARCH +2.3% / +0.9% / +2.1% at 3 days (DM +2.19), +3.2% / +1.9% / +5.9% at 6 | SP-D 100.4 |
| `rd_windows.py`, `rd_windows_read.py` | the windows' table and G4's driver ranks | SP-D 75.4, 76.4 |
| `rd_news_e9.py` | 39% against 21%, 37% against 11%, 34% against 9% (labels against a 10% fall) | SP-D 82.2 |
| `coverage.py` | GDELT coverage jumps against the next 20 days; the 64% band | SP-D 3, 13, 14 |
| `build_cases.py` | **printed by production** (`seed/cases.json` → `analysis/cases.py`, the lens): "13 cases since 1394: base 71 in 100 higher after 40 days, typical move 7.9%". Each case runs from "the last close before the news", a hand-dated event, on the panel's labels: before 2025-08 that close is the news day's own session, so **each case starts one session late** (after the news day's move) | SP-D 86 |
| `engine_today.py` | **the forward line** (`forward-test.yml`): E-1b, R3, R10 and E-8's rule fitted on the panel it rebuilds from tgju | SP-D 79, 82, 83 |

**Inherited through `calm_forecasts_b.json` (E-1, built on the panel with CBOE's GVZ) or `fall_risk.json` (E-5):**
`rd_engine_calm.py` (E-1, SP-D 74.5, 76.1), `rd_engine_policy.py` (E-2, 74.6), `rd_fall_policy.py` (E-6, 77.4),
`rd_fall_policy_e8.py` (E-8: +11.4% over holding in P3 at WallGold's fee, 77.8), `rd_fall_risk_news.py` (E-7, 0 of 3,
77.8), `rd_calm_look.py` (73.3). The 3-day line's floor (111.2) is one of them and is rechecked (6.6, 6.9).

**tgju joined to world gold directly** (`tgju_history.json` or the live fetch with `ons`):

| Script | Its number | Section |
|---|---|---|
| `rd_quant.py`, `rd_quant_drivers.py` | the growth-optimal share's drift estimates, with world gold and the gap as drivers | SP-D 12 |
| `rd_driver_regimes.py` | sizing by the drivers trails holding, x0.72 / x0.80 | SP-D 11 |
| `rd_analyst_model.py` | drop 8%+ within 20 days: AUC 0.64 / 0.66; with the funds 0.79 (2019-2023) | SP-D 11 |
| `rd_models.py` | new 52-week high +26.0%, AUC 0.78; higher in 20 days fails | SP-D 3 |
| `rd_rebuy.py` | fair gap against gold over fixed income, -0.27 (2021-2026, 20 days); the dollar's last 20 days +0.35 (2016-2020) | SP-D 17, 32 |
| `rd_news_gdelt.py` | 18K +2.50% after Iran military coverage jumps against +4.60% on all days (20 days) | SP-D 14 |
| `rd_when_scenarios.py` | WHEN: "wait for a 2% dip" costs +0.74% / +2.20% | SP-D 40.1 |
| `render_room_drafts.py` | the room's drafts, 901.4M against holding's 823.3M (from 1403/07, partly before 2025-08) | SP-D 27 |
| `rd_events.py` | not cited | - |
| `rd_downtrend_2026.py` | the 2026 drop (2026 only: after 2025-08, not affected) | SP-D 11 |

**tgju joined to the funds, fipiran, the seeds or the news:**

| Script | Its number | Section |
|---|---|---|
| `rd_fund_week_classes.py`, `rd_fund_line_third_session.py` | the funds' line | SP-D 98.2, 100.3, 111.1: **rechecked** (6.6, 6.9) |
| `rd_flow_spikes.py` | "money top 2%" LEANS UP: +8.27% / +7.24% against +4.57% / +5.46% (20 days) | SP-D 47.1 |
| `rd_money_week.py` | the usual week's range, -2.8 to +5.0 times | SP-D 46.1 |
| `rd_falls.py` | 73 falls of 5%+ in 20 days; any day 12% / 23%; parking | SP-D 41.4 |
| `rd_fund_premium.py` | Ayyar's premium to NAV: after a deep discount 18K +0.4% against +3.5% (20 days, 2019-2022) | SP-D 42.5 |
| `rd_flows_daily.py` | after heavy redemptions 18K +1.7% against +5.1% (20 days) | SP-D 81 |
| `rd_sideways.py`, `rd_sideways_box.py` | inside sideways 18K +1.70% against fixed income +1.61%; the box +6.18% against +1.85% | SP-D 16, 44.1, 44.2 |
| `rd_volume_profile.py` | the value area low as support, +6 / +7 pp (2019-2023) | SP-D 11; R11 (RD_ORDERFLOW 6.2) |
| `rd_benchmarks.py`, `rd_allocation_frontier.py`, `rd_mix_table.py` | the harness of 66: monthly, against the fixed-income seed (one session in a month) | SP-D 66.2, 71.2, 109.6 |
| `rd_news_read.py` | the labels from 2025-10: after 2025-08, **not affected** | SP-D 77.5 |

**tgju alone (the filler rows only):** `rd_chart_accuracy.py` (15), `rd_ema_cross.py` (5), `rd_gap_and_stall.py`,
`rd_r2b.py`, `rd_stance.py`, `rd_leg_maturity.py` (4.1), `rd_swing_daily.py`, `rd_swing_targets.py` (10),
`rd_paper_v0.py` (9), `rd_trade_more.py` (13), `rd_trendline_touches.py` (48.3), `rd_legs.py`,
`rd_paper_policies.py`, `ta_walkforward.py`, `anchors_now.py`. `rd_patterns.py` (37.4) is rechecked (6.8): the filler
rows changed the flag's printed record.

**In production** (`src/`, read only):
- `analysis/direction.py`: world gold only over the current rally (after 2025-08); its past rallies are 18K alone, so
  only the filler rows enter its "longer than" and "larger than" ranks.
- `caluclator/patterns.RECORD`: 6.8.
- `seed/cases.json` (`build_cases.py`) and the forward line (`engine_today.py`): listed above.

### 2.1 The lead-lag four, re-run on research's one series (2026-12-11)

Run by `rd_dm_rerun.py`: each script's own code (SP-D 15's smart money from its commit, 0721fd2), with its tgju input
swapped: **old** = tgju's labels (production's fetch), **corrected** = production's fetch on true dates, fillers
dropped. Both cut at the same day; outputs `research/data/rd_dm/leadlag/`. The old runs reproduce the printed figures
where the data has not changed since.

**SP-D 15, "the funds follow 18K by a day" (`rd_smart_money.py` at 0721fd2): the lead was the shift.**

| Correlation | Old | Corrected |
|---|---|---|
| 18K and the funds, the same day | +0.36 | **+0.65** |
| 18K yesterday, the funds today | **+0.42** | **+0.08** |
| the funds today, 18K tomorrow | -0.01 | +0.00 |

- 1,663 fund days matched on old, 1,467 corrected (Saturday sessions have no 18K row before 2023-10; below).
- The funds move with 18K on the same day. Neither leads the other by a day.
- **The flow measures, after 18K's own moves** (luck from circular shifts):
  - buyer power: 5 days +0.05 → +0.05 (luck 22% → 24%); 20 days +0.07 → +0.10 (27% → 7%);
  - five-day inflow: 5 days +0.09 → +0.12 (11% → **4%**); 20 days +0.00 → +0.03.
  - Still small. The five-day inflow at 5 days now passes a 5% luck bar it failed before. It was not a registered
    test, so it is a lead to register.

**SP-D 10, "daily, no lag at all" (`rd_fair_lag_daily.py`).**
- Today's fair-vs-18K gap against tomorrow's 18K move: **+0.01 → +0.05** (2014-2023), **+0.04 → +0.08** (2024-2026).
- After fair ran ahead of 18K by 3% or more, 18K's next day: 2014-2023 +0.62% → +0.54% (57 days); 2024-2026 +0.48% →
  **+1.44%, higher 68%** (22 days).
- Still small at the daily close. A one-day lag of 18K behind fair value is no longer ruled out in 2024-2026; too few
  days to claim. Track E's intraday lead-lag is where it can be measured.

**SP-D 42.4, Tether over the weekend (`rd_tether_lead.py`): A SIGNAL TO WATCH → NOT SHOWN.**
- Old: 187 weekends from 2020-11; r with Saturday's dollar +0.53 (to 2023-06) and +0.61 (after); the dollar the same
  way 66% / 78% after 1% weekends.
- Corrected: **144 weekends, all from 2022-03**; r +0.38 with the dollar, +0.45 with 18K; 76% the same way on 45
  weekends of 1%+. The first half has no weekends (below), so the registered verdict needs both halves and fails.
- **Saturday's dollar after Tether up 1%+:** +3.74% (old, to 2023-06), +1.75% (corrected, 15 weekends).
- tgju's Tether is itself suspect: in 2020-11 to 2021 it matches no exchange. The question is best re-asked on exchange
  Tether's hourly bars (D2), which carry their own time.

**SP-D 41.3 / 42.8, the central bank's interventions (`rd_cbi_horizons.py`): unchanged, not shown at any horizon.**
- Definition B, 44 episodes on today's channel history (the printed table had 19; the channels were extended to
  2023-07 after 82.3): the dollar +2.08% → +1.93% at 5 days, +3.85% → +3.81% at 10, +7.02% → +6.78% at 20, against a
  control of about +1.05% / +1.89% / +3.67%. 18K: +1.95% → +1.78% at 5 days.
- Definition A (9 episodes, from 2025-10) is after 2025-08 and unchanged.

**SP-D 35.9, keyword events (`rd_news_events.py`): unchanged, describes only.** The dollar's median 3-day move after
an intervention keyword, +1.03% → +1.53% (32 days, against +0.36% → +0.40% on all days); every other type within
0.05 points of the base rate.

**A property of the corrected series, found here: no Saturday before 2023-10.**
- Before 2023-10, tgju's labels run Saturday to Wednesday (Thursday mostly filler) with no Friday label. On true dates,
  a Saturday label holds Sunday and a Wednesday label holds Thursday. **Saturday's session has no row:** 0-11 a year,
  2013-2023.
- From 2023-10, tgju labelled Fridays, which hold Saturday, and the corrected week is Saturday to Thursday.
- So before 2023-10 a Saturday move is inside Sunday's change. A study that needs Saturday (the weekend, fund sessions
  on Saturday) has no 18K pair for it then.
- It is the 24% residual uncertainty of section 1 in another form: if the Wednesday rows were Saturday's, the week
  would be Saturday to Wednesday. The rule chosen in 6.6 (+1 day) scored better against the funds in 2021-2023.

### 2.2 E-1, E-5 and E-8, the forward test's candidate, re-run on aligned dates (2026-12-11)

**Research only.** The forward test, `engine_today.py` and the branch `forward-ledger` are untouched; whether a
corrected version starts is the owner's decision.

**How.** The chain E-1 (`rd_engine_calm.py`, `CALM_COMPLETE=1`) → E-1b (the same, 0.75) → E-5 (`rd_fall_risk.py`) →
E-8 (`rd_fall_policy_e8.py`), each script unchanged, run by `rd_dm_rerun.py` with `RD_OVERLAY`, so every file the
chain writes (`calm_forecasts*.json`, `fall_risk.json`) stays in `research/data/rd_dm/e8_{old,prod}/`.
- **Old:** `panel.json` as built on 10-30 (tgju's labels). **Reproduces 74.5, 77.3 and 77.8 exactly.**
- **Aligned:** the panel rebuilt by `build_panel`'s own rules on production's fetch, true dates, fillers dropped
  (`panel_prod.json`), cut at 2026-10-29 like the old one. Every other column (fixed income, CBOE, flows, news)
  unchanged. A panel rebuilt from the old inputs equals `panel.json` on all 3,542 rows.

**E-1 and E-1b, the calm model: both still pass.**

| | Old: H vs P, X vs H | Aligned: H vs P, X vs H |
|---|---|---|
| E-1 P1 / P2 / P3 | -2.0% / +24.9% / +20.2%; -12.5% / +16.2% / +9.7% | **+17.6%** / +19.0% / +21.1%; -11.1% / +24.9% / **+18.0%** |
| E-1b P1 / P2 / P3 | -14.7% / +26.5% / +18.1%; +8.1% / +30.3% / +11.5% | -4.5% / +24.3% / +19.7%; **-4.7%** / +28.0% / **+20.7%** |

- E-1b's X over H passes in 2 of 3 periods (was 3 of 3); P1 turns negative, P3 is stronger.

**E-5, the risk of a 10% fall within 40 days: R3 now passes its registered test.**

| | Old | Aligned |
|---|---|---|
| R3, Brier skill P1 / P2 / P3 | +3.1% / +1.6% / +10.7% | **+5.4% / +4.7% / +13.3%** |
| R3, AUC | 0.59 / 0.71 / 0.76 | 0.61 / 0.72 / 0.73 |
| R10, Brier skill | -7.5% / -38.9% / +16.1% | -5.2% / +2.0% / +14.4% |
| Passed (E-5's rule: +5% in 2 of 3) | none | **R3** (P1 clears it by 0.4 points; P3 by 8.3) |
| Base rates | 15% / 16% / 13% (505 / 1,124 / 770 days) | 15% / 19% / 13% (501 / 977 / 771) |
| Latest, 2026-10-29 | R3 25%, R10 68% | R3 28%, R10 74% |

**E-8, the faster way back (R3 >= 0.30, half into fixed income): its P3 edge does not survive.**

| Fee | Old P1 / P2 / P3 against holding | Aligned P1 / P2 / P3 |
|---|---|---|
| WallGold 0.50% (the test) | 0.0% / 0.0% / **+11.4%** (6 entries, worst drop -21.7% against -24.9%) | **-6.2%** / 0.0% / **-2.0%** (P3 5 entries, worst drop -21.0% against -24.9%) |
| Daric 0.15% | 0.0% / 0.0% / +13.3% | -5.9% / 0.0% / -0.5% |
| Ayyareh 2% | 0.0% / 0.0% / +3.6% | -7.5% / 0.0% / -8.4% |
| Eb-5's test | 1 of 3: no | 0 of 3: no |

- On aligned dates the rule still cuts P3's worst drop (-21.0% against -24.9%) but ends 2.0% behind holding. It also
  enters once in 2018 (P1, -6.2%).
- E-8 never passed its own test (1 of 3 before). The +11.4% in P3 that the forward test's candidate rested on was a
  product of the date offset.
- **B2 (Track B)** still scored the old R3 (`fall_risk.json` from the old panel, re-dated). E-5's aligned run above
  replaces it.
