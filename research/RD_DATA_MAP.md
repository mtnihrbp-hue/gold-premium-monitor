# RD data map (Track D, from 2026-12-11)

What data exists for intraday and daily prediction of 18K, how far back, at what resolution, from where it can be
fetched, how it was checked against an independent series, and where it fails. Data lives in `research/data/`
(git-ignored); the scripts that fetch and check it are `research/rd_dm_*.py`.

Sections: 1 tgju's daily dates; 2 the research that joined them to other series; 3-7 the blocks D1-D5; 8 the summary
table.

"From here" is this workstation in Iran: Iranian sites direct, foreign ones through Psiphon. "The phone" is the owner's
phone in Iran, the Iran-side node (`iran_node/node.py`), which writes to Neon as `iran_node`. Nothing here ran from the
phone; what it could add is stated as a proposal.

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
| `build_cases.py` | **not printed today** (the main session, 2026-12-11): NIGHT takes only the lens's event block (`telegram_lens._event`); "WHAT FOLLOWED BEFORE" was dropped by the owner on 11-04 (SP-D 97). `seed/cases.json` still holds "13 cases since 1394: base 71 in 100 higher after 40 days, typical move 7.9%". Each case runs from "the last close before the news", a hand-dated event, on the panel's labels: before 2025-08 that close is the news day's own session, so **each case starts one session late** (after the news day's move). Lowest priority | SP-D 86, 97 |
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
- The forward line (`engine_today.py`): listed above. `seed/cases.json` (`build_cases.py`) is in the source but not
  printed since 11-04 (SP-D 97): lowest priority.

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
    test, so it is a lead to register: **registered as L1, RD_ORDERFLOW.md 6.10**, judged on 2026-12-12 to 2027-12-11
    only.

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

### 2.3 Forward test v3, the specification (draft, 2026-12-11; nothing built)

**Status.** **Final, frozen 2026-12-11** (the owner's decisions through the main session). Engineering builds from
this section. `engine_today.py`, `forward-test.yml` and `forward-ledger`
are untouched until it is approved.

**Selection on aligned data** (2.2 and `research/data/rd_dm/e12_{old,prod}.txt`). Every registered rule was re-run
unchanged on the aligned panel.

| Rule | Registered pass mark | Aligned result | Verdict |
|---|---|---|---|
| E-1, the calm model (X vs H) | 5% below H in 2 of 3 | -11.1% / +24.9% / +18.0% | passes |
| E-1b, the same at 0.75 complete | 5% below H in 2 of 3 | -4.7% / +28.0% / +20.7% | passes (was 3 of 3) |
| E-5, R3 (fall risk) | Brier skill +5% in 2 of 3 | +5.4% / +4.7% / +13.3% | **passes** (failed before) |
| E-5, R10 | the same | -5.2% / +2.0% / +14.4% | fails |
| E-8, the position rule | above holding in 2 of 3 | -6.2% / 0.0% / -2.0% | **fails** (0 of 3) |
| E-12, ranges G1, E1, Q1, C1 and chance of a rise B0, G1, E1, Q1, D1, at 3 and 6 days | E-12's rule, +2% in 2 of 3 | none kept, as before | fails |

- E-12 old reproduces E1, Q1 and C1 exactly. G1 moves by a few tenths because `arch`'s simulation forecast is unseeded
  (`rd_forecast_e12.py` line 118); its verdict does not change.

**What v3 is.**
1. **E-1b's calm forecast**: X, with its fallbacks as in v2, the log of 18K's realised volatility over the 20 trading
   days from t+2.
2. **E-5's R3**: the chance of a 10% fall within 40 trading days. M0 is the training base rate.
3. **Position: hold gold.** No position rule passed on aligned data.
4. **E-8's line, as a record only.** Its state (in, back, entry) is logged beside the forecasts, judged by no mark and
   acting on nothing. It costs nothing: it uses R3, X and the fixed-income column already computed.

R10 is dropped. It failed and only it used world gold. No other part of v3 changes.

**Inputs, corrected.**
- **18K and the dollar:** production's fetch (`collector.tgju.fetch_daily_candles`, as `rd_dm_prod_series.py`). It
  replaces `fetch_tgju_more.py`, the other endpoint (291 revised 18K closes, 2.1 of `tgju_revisions.json`).
- **Coins, Tether and world gold:** from `tgju_more` as now.
- **True dates, fillers out:** `rd_dm_tgju_dates.corrected` on every series. Rows up to 2025-08-06 (Tether 08-08) are
  re-dated by `rule_final`, and filler rows before 2023-10-21 are dropped. It is a fixed function of the fetch. Rows
  since 2025-08-09 are unchanged, so live days need no correction.
- **The panel:** `build_panel`'s own rules on that series, as `rd_dm_panel_corrected.py prod`. On the old inputs it
  equals `panel.json` on all 3,542 rows.
- **World gold "of the same session":** no change is proposed.
  - Neither R3 (18K 20d, the real dollar against 5 years, the calm forecast) nor E-1b's inputs (rv5, rv20, rv60, the
    dollar's and Tether's rv20, GVZ and its 20-day change, VIX, the coin's 20-day move, efficiency) use world gold.
  - `ons_prev` was R10's input; R10 is out.
  - On true dates `ons_prev` is about 16.5 hours old at 18K's close (13:30 UTC). Under the shifted labels it was about
    40 hours.
  - tgju's same-day `ons` closes at 21:00 UTC, about 7.5 hours after 18K's close. Using it would leak the future.
  - The true same-session value, XAU at 13:30 UTC, exists only in HistData's minute files. HistData publishes them
    monthly; it has no live feed the runner can read.
- **GVZ and VIX:** `gvz_prev` and `vix_prev` stay the previous US close, as in v2.
- **The fixed-income column (`fi`)** is empty after 2026-10-13: the seed stops there. It feeds only E-8's record line
  (the return of the half in fixed income), not R3 or E-1b. Accepted by the main session (2026-12-11): E-8's record
  logs its state only, with no return.

**Pass marks.** Each can fail without a single trade. Each is judged once, at a date fixed now, on the days from
v3's first line whose outcome has closed by then. The probabilities come from `rd_v3_power.py`
(`research/data/rd_dm/v3_power.txt`).
- Method: a forward test started at each month's start from 2018-01, on the aligned out-of-sample forecasts, judged L
  months later. Windows: 103 at 3 months, 100 at 6, 94 at 12, 88 at 18, 82 at 24, 70 at 36.
- The marks:
  - **V3-R3**: R3's Brier skill against M0 of +5% or more, E-5's own bar. R3's outcome closes 41 trading days after
    its day.
  - **V3-E1**: X's squared error on the log realised volatility 5% or more below H's (the HAR on 18K alone), E-1's own
    measure. Its outcome closes 21 trading days after its day.
  - The +2% bar for R3 and X against persistence (P) are reported, not judged.

| Mark | 6 months | 12 | 18 | 24 | First month at 80% |
|---|---|---|---|---|---|
| V3-R3, +5% | 53% | 64% | 67% | 72% | **none within 36** (30m 63%, 36m 54%) |
| R3 at +2% (reported) | 62% | 76% | 76% | 82% | 24 |
| V3-E1, X 5% below H | 75% | 86% | 89% | 89% | **10** (83-89% for the 12 months after) |
| X 5% below P (reported) | 84% | 93% | 95% | 96% | 5 |
| Band coverage, realised vol in X's 80% interval, 75-85% | 12% | 28% | 27% | 26% | none (36m 44%) |
| Band coverage, the 20-day move in an 80% band, 75-85% | 18% | 13% | 7% | 4% | none (36m 0%) |

**Band coverage is not usable as a mark.**
- E-1b has no band of its own. Both bands above were built for this test from its past errors.
- On the realised-volatility interval, overall coverage is 77.8%. A window lands within 75-85% only 12-44% of the
  time, because 20-day outcomes overlap, so a year holds about 12 independent ones.
- The normal band on the 20-day move covers 66.9% overall, because the tails are fatter than normal. It would fail
  for a real reason, and choosing a better band now would be selection without a test.
- Coverage is reported in v3's ledger, but it is not a pass mark. E-1's own error measure takes its place.

**The size of each mark** (the main session, 2026-12-11; `rd_v3_size.py` → `research/data/rd_dm/v3_size.txt`).
How often a forecast with no skill passes, on the same forward windows.
- The no-skill forecasts keep the forecast's distribution and persistence but lose its timing. Each is shifted
  circularly against the outcomes, by 82 or 81 shifts every 25 days:
  - R3: (a) R3 shifted; (b) M0 + (R3 - M0) shifted.
  - E-1: (a) X shifted; (b) H + (X - H) shifted, which is X's departure from H with no information in it.
  - M0 alone and H alone score exactly 0 and never pass.
- The size is the share of (shift, window) pairs that pass. Windows start monthly and overlap, so it is an average
  over overlapping windows, not a count of independent trials.
- "+ luck" adds a test inside the window: at most 5% of the window's own circular shifts of the forecast (all more
  than the outcome's lag from zero) may score as well, as in L1's and E-12's rules. A window too short for 19 such
  shifts cannot pass.

| Mark | 6 months | 12 | 18 | 24 | 30 | 36 |
|---|---|---|---|---|---|---|
| R3 +5%, power | 53% | 64% | 67% | 72% | 63% | 54% |
| R3 +5%, size (a) / (b) | 38 / 29% | 24 / 18% | 20 / 12% | 17 / 10% | 14 / 8% | 11 / 7% |
| R3 +2%, power | 62% | 76% | 76% | 82% | 82% | 81% |
| R3 +2%, size (a) / (b) | 43 / 34% | 33 / 23% | 28 / 18% | 25 / 15% | 22 / 13% | 18 / 12% |
| R3 +2% + luck, power | 6% | 49% | 41% | **49%** | 39% | 43% |
| R3 +2% + luck, size (a) / (b) | 2 / 2% | 13 / 10% | 9 / 7% | **8 / 6%** | 7 / 5% | 7 / 5% |
| E-1 +5%, power | 75% | 86% | **89%** | 89% | 89% | 90% |
| E-1 +5%, size (a) / (b) | 19 / 16% | 8 / 7% | **3 / 4%** | 2 / 2% | 1 / 1% | 0 / 1% |
| E-1 +5% + luck, power | 40% | 51% | 61% | 70% | 88% | 89% |

- **V3-E1 holds.** At +5% its size is 8% at 12 months and 4% at 18, with power 86% and 89%. Adding luck only costs
  power.
- **V3-R3 at +5% is not a mark.** A no-skill R3 passes 24% of the time at 12 months, 20% at 18 and 17% at 24. At +2%
  it passes 25-33%. The base rate M0 is badly placed in many windows (a window with no 10% fall rewards any forecast
  below M0), and R3's 40-day outcomes cluster: the real skill's 10th-90th percentile at 12 months runs from -3.6% to
  +27.5%.
- **The smallest stricter marks for R3**, under the worse of the two no-skill forecasts:
  - size at most 10%:
    - bar only: +15% at 12 months (power 31%), +12% at 18 (32%), +9% at 24 (29%), +6% at 36 (47%);
    - bar + luck: +6% at 12 (38%), +2% at 18 (41%), **+2% at 24 (size 8%, power 49%)**.
  - size at most 5%:
    - bar only: +13% at 24 (24%), +10% at 36 (27%);
    - bar + luck: +10% at 24 (26%), +7% at 36 (33%).
- No R3 mark has size at most 10% and power of 50% or more within 36 months. If R3 is as good as its past, it is a
  coin flip at best whether a fair mark confirms it.

**The marks, frozen 2026-12-11** (the owner's decision, option (a), through the main session). They are judged once,
counted from v3's first ledger line, on the days whose outcome has closed by then:
- **V3-E1:** X's squared error on the log realised volatility 5% or more below H's, judged at **18 months**. Its
  size is 4% (both no-skill forecasts at most 4%) and its power 89%.
- **V3-R3:** R3's Brier skill against M0 of **+2% or more AND luck at most 5%** within the window (its own circular
  shifts of R3 against the outcomes, all more than 41 trading days from zero), judged at **24 months**. Its size is
  6-8% and its power 49%.
- **Reported, not judged:**
  - E-5's +5% bar alone;
  - X against P;
  - the coverage of both bands.
- **Not chosen:** +10% with luck (size at most 5%, power 26%).

**The evaluator, frozen at commit b70baf1 (2026-12-12), before any outcome** (`research/rd_v3_evaluate.py`; its tests
`research/rd_v3_evaluate_test.py`). Any later change to it is a change of the test and must be named as one.
- **Change of 2026-12-12, named:** first frozen at 9f9ab59, with every line counted and late lines included. Re-frozen
  at b70baf1, where the verdict counts only lines on time. The main session decided this under the owner's overnight
  authority, as a choice within the frozen marks: "the stricter of the two, chosen before any v3 line exists".
- **Late, defined:** a line is on time when the first commit on `forward-ledger` whose ledger file holds its date was
  made by the end of the Tehran day after that date (date + 1, 24:00 Tehran = date + 1, 20:30 UTC). Otherwise, or
  with no commit record, it is late.
  - The commit time is the committer time, read with `git log` on `forward-ledger`. It is the public record
    (PROJECT_OPERATIONS 18).
  - The line's own `late` field is reported, not used.
  - v2's lines land at about 02:34 UTC the next day (06:04 Tehran), about 18 hours inside the deadline; none of its
    33 is late.
- **Ledger:** Engineering's v3 lines (`engine_today.py`, sp-de-eng-fwd f7996f5): X, H and P from
  `calm_daily_vol`, `calm_har_daily_vol` and `calm_persist_daily_vol` (logs), with R3, M0, `bands` and `e8`. A repeated day
  keeps its first line. v2's closing line is skipped.
- **Outcomes,** from tgju's 18K closes on true dates (`rd_dm_tgju_dates.corrected`; Engineering's `research/tgju_dates.py`
  was checked identical: function bodies and constants), on 18K's trading rows:
  - E-1: the log realised volatility of rows t+2 to t+21 (`rd_engine_calm.build`), closed 21 rows on;
  - R3: a 10% fall from row t+1's close within rows t+2 to t+41 (`rd_fall_risk.target`), closed 41 rows on.
- **Judgement:** once per mark, at the first line's date plus 18 months (V3-E1) or 24 months (V3-R3), on the lines
  whose outcome closed by the last 18K row before that date.
  - V3-E1: MSE_X ≤ 0.95 × MSE_H.
  - V3-R3: Brier skill against M0 ≥ +2% and luck ≤ 5% (`rd_v3_size.score`'s shifts, 41 < k < n − 41, at least 19;
    a tie within 1e-12 counts against the forecast).
  - The verdict counts only lines on time. The result with the late lines is printed beside it, labelled, and
    judges nothing.
  - Before the date it prints "too early, N of M lines" and no score.
- **Reported, not judged:** E-5's +5% bar alone, X against P, both bands' coverage, and E-8's states.
- **Tests at b70baf1, all as expected:**
  - The deadline of 2027-01-02 is 2027-01-03 20:30 UTC.
  - Synthetic ledgers on a synthetic 18K series. Lines are committed the next day at 02:34 UTC, and one in 50 two
    days late:
    - PASS: V3-E1 +96.7%, V3-R3 skill +86.2% with luck 0.2%. Both PASS. 20 late lines, including the edges:
      - a commit at the deadline exactly is on time;
      - one a second after it is late;
      - a line with no commit record is late.
    - FAIL: X −789% against H; R3 skill +0.2%. Both FAIL.
    - LUCK, a constant R3 against a misplaced M0: skill +5.1% but luck 100%. V3-R3 FAIL, V3-E1 PASS.
    - LATE, where only the late lines (four in five) carry good forecasts: the verdict is FAIL/FAIL. Beside it, with
      the late lines, X +76.8% and R3 +68.7%, which would pass.
    - PASS as of 2027-06-01: "too early" for both.
  - v2's 33 real lines and their commit times, as of 2026-12-12:
    - V3-E1 "too early, 12 of 33 lines (… 12 of them on time)", judged 2028-05-03;
    - V3-R3 "too early, 0 of 33 lines", judged 2028-11-03;
    - 0 late, matching a count made separately from the commit subjects.

**v2.** Nothing argues against stopping it when v3 starts.
- v2's last line (2026-12-10) is in state "gold", so no position is left open.
- Its live inputs since 2025-08 are on true dates. Its training history and R3 are the old panel's, which failed E-5.
- v3 keeps E-8's line on aligned data, so the record continues.
- Proposed: v2 writes one closing line ("stopped, superseded by v3") on the day v3 starts. Its 33 lines and v1's
  stay as they are.

### 2.4 The room, the quant fit and Direction's waiting facts, re-run on aligned dates (2026-12-11)

**How.**
- Each script is re-run unchanged by `rd_dm_rerun.py`, with `RD_OVERLAY` per run, and only tgju's input is swapped:
  - **old** is `tgju_history.json` as it is;
  - **aligned** is production's fetch on true dates with the fillers out. World gold is unchanged.
  - Both are cut at 2026-10-01, the file's end.
- Outputs are in `research/data/rd_dm/recheck/`.
- The room's brake reads `quant_D.npy`, which is indexed by tgju row:
  - old uses the main repo's file;
  - aligned rebuilds it with `rd_trade_more.py`'s own code.
  - A control run that rebuilt it on old reproduces every old figure, so the refit's randomness moves nothing.
- Production's live paths were also run on their own code (`git archive main src`). `analysis.room.member_leans` and
  `replay`, and `analysis.direction.build_panel`, were given production's stored candles (`tgju_prod_raw.json`, tgju's
  labels with the fillers) and then the corrected ones.

**(1) The PAPER room.**

| Claim (where) | Old (reproduces) | Aligned | Verdict |
|---|---|---|---|
| The room against holding per two years, lag 1, Afran windows from 2020, Daric (SP-D 53.2; `room.py` docstring, lines 38-42) | +4.7 to +7.2%, ahead 89-100%, worst -1.9% | **+1.7 to +5.0%, ahead 67-78%, worst -1.5%** | rule holds (beats holding), the size does not |
| the same, lag 0 / lag 2 | +4.1 to +7.2% / +4.7 to +7.5% | +1.8 to +5.0% / +1.5 to +4.5% | the same |
| Index windows from 2018, Daric, lag 1 | +4.4 to +6.8%, 85-96%, worst -9.4% | +1.8 to +5.3%, 67-78%, worst -12.5% | the same |
| Afran, Goldika (2.37%), lag 1 | +3.0 to +5.0%, 83-100% | +0.4 to +4.0%, 56-72% | the same |
| Index, Goldika, lag 1 | +1.8 to +4.6%, 70-85%, worst -14.7% | +0.6 to +3.2%, 56-70%, worst -18.7% | the same |
| 53.2's verdict: "at lag 2 the room still beats holding in all four sets" | holds | **holds** (every median above 0) | holds |
| The drafted account from 1403/07/14 (`render_room_drafts.py`, SP-D 27) | the room 901.4M against holding 823.3M | **the room 810.1M against holding 824.8M (-1.8%)** | **reverses** |

- **The drafted account's gap comes from one trade pair.** On the old dates the room sold 13 g on 2025-03-28 and
  bought 16 g back on 04-12, a gain of 3 g. On aligned dates that pair never happens.
- **The 2026 trades are the same pair of round trips on both bases, a day apart at most:**
  - old: 03-25 / 05-25 / 07-14 / 08-06;
  - aligned: 03-24 / 05-25 / 07-13 / 08-08.
- **The live room is not affected.** Production's own `member_leans` and `replay` were run on the raw and the
  corrected candles, 2025-08-09 to 2026-10-03 (342 days), without the money-flow member, whose seed only an Iranian
  address extends:
  - Leans differ on fair gap 7 days, real dollar 4, world gold 60d 6, and no other member. The cause is the 250- and
    500-day windows reaching back into the shifted span.
  - The committee's view (60% or more out) differs on 1 day.
  - **Postures and trade days are identical on all 342 days**, from either start.
- The room's figures are not printed by any production message. They appear only in docstrings (`room.py` lines 38-42)
  and in SP-D 53.2 ("the advisor's line reads 'typically 5% to 7%'").

**The quant fit.**

| Claim (where) | Old (reproduces) | Aligned | Verdict |
|---|---|---|---|
| Brake alone (model D), Daric, 2016-2023 / 2024-2026 (`paper.py` docstring: +13.1% / -0.7%) | +13.1% / -0.7% | +12.3% / -0.4% | holds |
| Swing + brake, Daric (`paper.py`: x29.13 against x26.19, +11.2%; -7.0%) | x29.13, +11.2% / -7.0% | x28.75, +10.7% / -6.9% | holds |
| Model D at kelly 1.0 (`quant.py` docstring: "beat holding by 13-18%, trailed by 0.7%"), `rd_quant.py` / `rd_quant_drivers.py` | +18.0% / -0.7% | +14.8% / -0.4%; +15.5% / -0.4% | holds |
| The drivers' regimes trail holding (`rd_quant_drivers.py`) | -29.1% (2016-23) | -41.1% | holds |

**(2) Direction's waiting facts.**
- **Printed live** (`direction.py` CONVERT, `telegram_direction._buy_or_wait`). Production computes them each run from
  its stored candles, 18K alone. Only the filler rows and the year grouping can move them.

| As of | Production's candles | Corrected |
|---|---|---|
| 2026-10-16 | a 3% drop came 27 in 100; buying now 5.67% better; waiting cost more in **12 of 13** years | 26 in 100; 5.86%; **12 of 13** |
| 2026-11-15 | 34 in 100; 1.37%; 12 of 13 | 34 in 100; 1.48%; 12 of 13 |
| 2026-12-10 | 34 in 100; 1.35%; 12 of 13 | 35 in 100; 1.46%; 12 of 13 |

  **Holds.** Every printed figure moves by 0.3 points or less.
- **`rd_when_scenarios.py`** (SP-D 40.1), with carry, independent windows:

| Rule | Old (reproduces) | Aligned | Verdict |
|---|---|---|---|
| wait for a 2% dip, 2014-2019 / 2020-2026 | +0.74% / +2.20% | +1.81% / +2.46% | COSTS, holds |
| wait for a 3% dip | +0.82% / +2.01% | +1.52% / +2.75% | COSTS, holds |
| wait for a 5% dip | +1.18% / +1.97% | +1.68% / +2.53% | COSTS, holds |
| skip a falling knife | COSTS | MIXED | changes; not printed |
| the engine's shape (deep and widening) | COSTS | MIXED (2014-2019 -0.46%) | changes; not printed |

  Aligned, the windows fall from 68 + 95 to 67 + 87. The worst 2014-2019 window rises to +45.3% (2018's jump, which
  the old windows missed).

**(3) `rd_flow_spikes.py`** ("money top 2% leans up"): not printed by any production surface. A search of `main:src`
finds no such line. SP-D 53.3 already found it "describes only" on the clean record from 2021-10-18. Not re-run.

### 2.5 R3's calibration on aligned data (2026-12-12; `rd_r3_calibration.py`)

Asked by the main session (2026-12-11), because a revamp may print R3 as a probability.

**The rule, fixed before the run** (commit 7d87925, run after it):
- Reliability bins and calibration in the large.
- The calibration slope and intercept, with 90% intervals by a moving-block bootstrap (40-day blocks, 2,000
  resamples).
- CALIBRATED when the slope's interval contains 1 and the large-scale gap's contains 0.
- Only the out-of-sample, whole-span verdict bears on printing.

**Data:** the aligned rerun's inputs (`e8_prod`, tgju to 2026-10-29). The walk-forward was rebuilt and matches
`e8_prod/fall_risk.json` exactly (largest difference 0).

**Out of sample** (the walk-forward as stored), 2018-01 to 2026-09, 2,249 days (about 56 independent 40-day windows):

| Forecast bin | Days | Windows | Mean forecast | Observed |
|---|---|---|---|---|
| 0-5% | 1,219 | 30 | 2.4% | **11.0%** |
| 5-10% | 506 | 12 | 7.2% | 14.0% |
| 10-20% | 379 | 9 | 13.9% | 21.9% |
| 20-30% | 90 | 2 | 24.6% | 50.0% |
| 30-50% | 46 | 1 | 36.7% | 52.2% |
| 50-100% | 9 | 0 | 55.5% | 55.6% |

- In the large: −8.8 points (90% −14.1 to −4.1). Mean forecast 7.2% against 16.1% observed.
- Slope 0.21 (90% −0.00 to 0.71); intercept −0.99 (90% −1.82 to +0.22).
- **The verdict by the fixed rule: OVER-CONFIDENT and BIASED LOW.**
- By period:

| Period | Days (windows) | Mean forecast / observed | In the large, 90% | Slope, 90% | Reading |
|---|---|---|---|---|---|
| P1 2018-19 | 501 (12) | 2.8% / 15.4% | −12.6 (−25.8 to −3.0) | 0.09 (−0.12 to 0.27) | over-confident, biased low |
| P2 2020-23 | 977 (24) | 6.1% / 18.9% | −12.9 (−22.0 to −5.9) | 1.05 (0.41 to 1.64) | biased low |
| P3 2024-26 | 771 (19) | 11.6% / 13.0% | −1.3 (−10.0 to +4.9) | 1.13 (0.33 to 2.37) | calibrated (no evidence against) |

**In sample** (one fit on every labelled day from 2015-03), 2018 on:
- mean 16.0% against 16.1% observed;
- in the large −0.1 (−5.2 to +4.3); slope 0.95 (0.67 to 1.38);
- **calibrated**. By period: P1 biased high (+11.2), P2 and P3 calibrated.

**Why the walk-forward reads low:**
- Its first training window, 2015-03 to 2017, holds **no** 10% fall at all: 0 of 677 days.
- The model starts from a fall rate near zero and learns the level only as falls enter its training. M0, the
  walk-forward base rate, is low the same way: 3.1% in P1, 10.2% in P2, 11.5% in P3, against 15.4%, 18.9% and 13.0%.
- R3's Brier skill against M0 (2.2) is measured against an equally low reference. It does not show that R3's levels
  are right.
- Once enough falls were in the training (P3), the levels agree. The intervals are wide on 19 windows: "no evidence
  against" there is not a proof of calibration.

**What it means for printing R3.**
- By the rule fixed before the run, R3's out-of-sample probabilities are **not** calibrated. Over 2018-2026 they ran
  well below the observed rate. In the bin where they spent most days (0-5%, 54% of days), falls came 11% of the
  time.
- A forecast trained on today's full history behaves like P3 and like the in-sample fit, both calibrated. But that is
  a reading of the cause, not the test.
- **Printing R3 as "N% chance of a 10% fall" is not supported by the pre-registered check.**
- Printing it as a rank (higher or lower than usual), or not at all until the forward test has its own record, is.
  The choice is the owner's.
- v3's frozen marks judge Brier skill and luck, not calibration (2.3). This does not change them.

## 3. D1: 18K intraday

### 3a. The funds' tape (TSETMC): Ayyar and Tala, every trade and the order book

- **Source:** TSETMC, each session's trades (to the second) and its order-book changes, fetched for the order-flow
  study (`rd_of_fetch_raw.py`; `research/data/rd_of/raw/{ins}/`). From here, direct.
- **How far back:** Tala from 2017-06-10, Ayyar from 2018-06-09, both to 2026-12-09.
- **Verified:** each session's trades are summed and must equal TSETMC's own day total, volume and trade count. Each
  book is checked against that session's trades: most of the volume must trade at the book's best bid or ask.

| | Expected sessions | Trades verified | Books verified | Both | Missing / failing (trades) |
|---|---|---|---|---|---|
| Ayyar | 2,001 | 1,983 | 1,978 | 1,978 | 16 / 2 (each listed in `research/data/rd_of/DOWNLOADS_DONE`) |
| Tala | 2,229 | 2,214 | 2,210 | 2,210 | 13 / 2 |

- 17 Ayyar books and 9 Tala books pass only on the thin-day branch: under 90% of the volume at the touch, and 40% or
  more with the book's prices inside the day's range. Mostly 2019.
- **Against 18K** (`rd_dm_fund_track.py`, `research/data/rd_dm/fund_track.txt`): the fund's daily close against
  tgju's 18K, on true dates (production's fetch).

| | 1-day moves, corr (same sign) | Per year from 2018 | The fund today vs 18K tomorrow | NAV vs 18K, 1 day |
|---|---|---|---|---|
| Ayyar | +0.67 (75%), 1,617 days | +0.60 to +0.80 | +0.05 (50%) | +0.72 |
| Tala | +0.70 (75%), 1,788 days | +0.58 to +0.80 (2017: +0.31) | +0.05 (50%) | +0.75 |

  - On tgju's labels the same correlations were +0.31 and +0.32.
  - **Hourly**, against production's readings of 18K (2026-08-04 on, 66 sessions): +0.60 at 1 hour (306 pairs), +0.67
    and +0.65 at 3 hours.
- **Gaps:**
  - the fund is a proxy, not 18K itself: its price strays from NAV (premium index medians 0.97-1.01; 1.09-1.14 in
    2020, up to 1.55);
  - the session is short and has moved: Tala's first and last trades, in TSETMC's clock, 09:03-13:03 (2017-08-07),
    13:00-15:29 (2019-06-03), 12:00-14:59 (2024-06-09), 12:00-17:59 (2025-06-08, 2026-12-09);
  - the trades and books listed above as missing or failing.

### 3b. tgju intraday (today's ticks only)

- **Source:** tgju's `today-table-data` (`rd_dm_tgju_ticks.py`), every tick of the current day for 18K, the dollar,
  Tether, the coin, the mesghal and world gold. From here, direct.
- **How far back: today only.** A date parameter is ignored. There is no intraday history at tgju; each day must be
  saved on that day.
- **Resolution:** every price change, to the second, in Tehran time. On 2026-12-10: 18K 3,517 ticks (11:00-17:00),
  the dollar 11,890, the coin 9,920, the mesghal 11,054, Tether 7,862 (to 21:50), world gold 527.
- **Verified:** for 2026-12-10, the ticks' open, high, low and last equal tgju's daily candle exactly, for 18K
  (263,433,000 / 263,643,000 / 262,473,000 / 263,392,000 rials) and for the dollar.
- **Gap:** one day held (2026-12-10). **Proposal:** a daily run after 23:00 Tehran. This needs the owner, since it is a
  scheduled job: a task on this workstation, or a step on the phone node (Iranian site, direct from either). Not
  installed.

### 3c. The phone's 15-minute reads and production's readings (Neon, cached in `research/data/rd_pr/`)

**The phone node** (`iran_node_readings`, `node.json`; read once, cached):

| Source | Span | Days | Step | What |
|---|---|---|---|---|
| daric | 2026-10-06 to 12-10 | 63 | 15 min | bid and ask |
| goldika | 2026-11-08 to 12-10 | 33 | 15 min | bid and ask |
| wallgold | 2026-11-08 to 12-10 | 33 | 15 min | one price |
| hoorgold, miogold, taline | 2026-10-07 to 10-30 | 24 | 15 min | dropped from the node on 10-30 |
| tsetmc_live | 2026-10-18 to 12-09 | 36 | 15 min | 20 instruments' buyer and seller classes (CLIENTTYPE), live |
| tsetmc | 2026-10-07 to 12-09 | 46 | daily | the closed day's rows |

**Production's readings** (`observations.json`, GitHub's runner, 2026-08-18 to 12-10):
- the gram platforms at about 15 a day (goldika and daric about 25);
- bonbast's dollar, 1,688 readings;
- Kitco's XAU/USD, from 2026-09-20.

- **Verified:**
  - Method: each node reading against production's reading of the same platform within 10 minutes. Production
    stores one side, so the nearer of bid and ask is taken.
  - daric: 1,540 pairs, median gap 0.000%, 90th percentile 0.022%.
  - goldika: 1,002 pairs, median 0.000%, 90th 0.049%.
  - wallgold: 506 pairs, median 0.004%, 90th 0.043%.
- **Gaps:**
  - 33 to 63 days. That is too short for a walk-forward on its own, but it is the only intraday record of the
    platforms.
  - TSETMC's live class data covers 36 days.

### 3d. The morning readings and yesterday's dollar (SP-D 125.2 #5; 2026-12-11)

`rd_morning_dollar.py` → `research/data/rd_dm/morning_dollar.txt`.
- **Data:** production's readings in the `rd_pr` cache: all 1,839 snapshots to 2026-12-10, 177 of them user rows. No
  Neon read.
- **The pools are rebuilt as production builds them** (`analysis/bubble_position.py`, main):
  - the deep-discount threshold: the 85th percentile of WallGold's discount sizes over the 30 settled days, user
    rows out;
  - the valuation rank: the stored `premium_percent` over the same pool, `classify_valuation` with 40/80 and
    -1.5/+3.0.

**Definitions, fixed before the run.**
- **Yesterday's dollar:** the last reading before the day's first.
- **The day's live dollar** (production's rule, `analysis/confirmation.py`): the first reading from 11:00 Tehran that
  differs from yesterday's, if it comes before 13:00; otherwise the first reading from 13:00.
- **A stale reading:** one before 13:00 whose dollar equals yesterday's, on a day whose live dollar differs from it.
- **Re-priced:** fair value scaled by live / stale, with the gap and the premium recomputed from it.

| Block | Readings | Stale | Moved already | Unchanged (the dollar did not move that day) |
|---|---|---|---|---|
| before 11:00 | 506 | **196 (39%)** | 265 (52%) | 44 (9%), and 1 day with no live reading |
| 11:00-13:00 | 235 | 28 (12%) | 188 (80%) | 19 (8%) |

**The stale readings.**
- 224 readings on 58 days, 213 of them non-user.
- The live dollar against the stale one: median +0.07%, 10th-90th percentile -0.37% to +0.81%, largest +2.31%.
- By month: 08 17, 09 22, 10 49, 11 94, 12 42 (to 12-10). They grow with the readings before 11:00.
- In the last 30 days they are 107 of the 480 pooled readings.

**The deep-discount threshold** (122 days, 2026-08-10 to 12-10):

| Stale readings | Days differing | Median | Mean absolute | Largest |
|---|---|---|---|---|
| re-priced | 81 | +0.000 pp | 0.021 pp | -0.137 pp |
| dropped | 114 | +0.001 pp | 0.041 pp | -0.268 pp |

- Most days the effect is a few hundredths of a point. It grew in December as stale readings filled the window.
- The threshold as stored / re-priced / dropped:
  - 12-08: 3.65 / 3.54 / 3.38%;
  - 12-09: 3.76 / 3.69 / 3.49%;
  - 12-10: 3.72 / 3.58 / 3.49%.
- **In December the stale readings raise the printed deep-discount level:** by up to 0.14 point against their own
  re-pricing, and by up to 0.27 point against leaving them out. On earlier days the sign varies (10-01: 2.65 / 2.69 /
  2.68%).

**The valuation rank** (1,631 non-user readings with a full pool):
- The pool's re-pricing moves a reading's rank on 46% of readings, by a median of 1 point (largest 3).
- The valuation state changes on **25 of 1,631 (1.5%)**:
  - 3 by the pool alone;
  - 22 by a stale reading's own re-pricing.
  - Transitions: FAIR→CHEAP 15, CHEAP→FAIR 10.

## 4. D2: exchange Tether (Wallex, Ramzinex, Tabdeal)

- **Source:** each exchange's public chart API (UDF), in toman, no account (`rd_dm_tether.py`,
  `research/data/rd_dm/tether_{exchange}_{60,1}.json`). From here, direct. **Nobitex is blocked** from here. **Proposal:**
  the phone could fetch Nobitex's public chart API (untested; Nobitex is the largest exchange).
- **Bar times:** Wallex marks the hour at :00, Tabdeal and Ramzinex at :30. Ramzinex stamps a few seconds past the
  minute, so the check floors every bar to the minute (`rd_dm_tether_check.py`, `research/data/rd_dm/tether_check.txt`).

**Coverage** (to 2026-12-10 for all):

| | Hourly from | One-minute from | Bars with no volume (1m) | Longest gap (1m) |
|---|---|---|---|---|
| Wallex | 2018-12 (sparse before 2020: 14 and 476 bars) | 2023-01 | 8% / 2% / 3% / **20%** (2023-26) | 10.8 h from 2026-10-24 |
| Ramzinex | 2024-02 | 2024-02 | 0% | 17.7 h from 2026-11-28 |
| Tabdeal | 2021-04 | 2023-01 | **53%** in 2023, then 0% | 28.5 h from 2025-06-18 |

**Verified:**

The exchanges against each other:

| Pair | Median gap, one-minute closes | Hourly moves, corr |
|---|---|---|
| Wallex / Tabdeal | 0.12-0.25% | +0.61 to +0.86 |
| Wallex / Ramzinex | 0.15-0.23% | +0.50 to +0.55 |
| Tabdeal / Ramzinex | 0.16-0.20% | +0.51 to +0.63 |

Against tgju's daily Tether, on true dates (section 1):
- **Wallex:** closest at 23:00 Tehran of tgju's day, median gap 0.19% on 575 days.
- **Ramzinex:** closest at the same hour, 0.21% on 972 days.
- **Tabdeal:** flat across the hours; best 0.28%.
- **By year:** the gap falls from 0.4-0.6% (2020-21) to 0.12-0.2% (2024-26).

Against tgju's daily dollar (the exchange at 17:00 Tehran), daily moves:

| | 2020-22 | 2023 | 2024 | 2025-26 |
|---|---|---|---|---|
| Correlation | -0.16 to +0.59 | +0.70 / +0.72 | +0.37 to +0.47 | +0.74 to +0.82 |
| Tether over the dollar, median | about +1.5% (2020-22) | +1.0% | +0.5% | about 0% |

Against bonbast's dollar as production read it (1,688 readings, 2026-08 to 12):
- Tether / bonbast median 0.998-0.999 (10th-90th percentile 0.990-1.013).
- Moves between readings within 6 hours: correlation +0.47 / +0.49 / +0.51, same sign 59-66%.

**Gaps:**
- before 2023 hourly only (Wallex, Tabdeal);
- Wallex's no-volume minutes in 2026 (20%) and Tabdeal's in 2023 (53%) are carried prices, not trades;
- the free market's dollar itself has no intraday history from here: bonbast's readings (production, from 2026-08) and
  tgju's ticks (one day) only.

**Closed hours (the main session's note of 2026-12-13, SP_D_HANDOFF 130.3-130.4, 698b4d3 on sp-de).**
- The central bank closes Iran's Tether-toman market at night, per news reports (not the bank's own text):
  - from 8 Mehr 1405 (2026-09-30): 21:00 to 09:00 Tehran;
  - since 8 Azar 1405 (2026-11-29): 23:30 to 11:30 Tehran.
- Nobitex's book has refused the phone every night since then. Production's rows: last OK 23:22, first 403 at 23:37.
- So any Tether figure stamped in those hours comes from a closed market, tgju's `crypto-tether-irr` ticks included.
  Mark those hours in any Tether series or comparison, including the 13:00-rule work.
- Bearing on this section, not yet re-measured:
  - tgju's daily Tether was found closest to the exchanges at 23:00 Tehran. From 2026-09-30 to 11-28 that hour fell
    inside the closed window.
  - The longest one-minute gaps above (Wallex 10.8 h from 2026-10-24, Ramzinex 17.7 h from 2026-11-28) fall in the
    same period and may be closures, not outages.
  - Every comparison above runs to 2026-12-10. Its 2026-09-30 to 12-10 part includes closed hours.
- **Production is not affected** (the main session, 2026-12-13): its daily Tether row (etfbaz) is stored at the first
  run from 21:00 Tehran (`main._collect_room_inputs`), and NIGHT prints Tether at the same time. Under 21:00-09:00 that
  is the moment of closure, and under 23:30-11:30 it is open trading. Either way it is the day's last traded price.
  The three points above stay research items, for after the Telegram fill.

## 5. D3: world gold and the dollar

### 5a. XAU/USD and the dollar index, one minute (HistData.com)

- **Source:** HistData.com's free one-minute bars, through Psiphon (`rd_dm_fetch_histdata_m1.py`, zips kept whole in
  `research/data/rd_dm/histdata/{xauusd,udxusd}/`). Bid prices, no volume; times are New York's, converted to UTC
  (EST/EDT, as checked against Dukascopy for H3).
- **How far back:** fetched from 2017-01-02 to 2026-11-13 (HistData has not yet served 2026-12). XAU at 15 minutes is
  also held from 2014 (`xau_15m_hd.json`, H3's).
- **XAU:** 3,448,555 minutes; 0 malformed bars.

**XAU, verified** (`rd_dm_histdata_check.py`, `research/data/rd_dm/histdata_check.txt`):
- **Against Kitco**, production's readings: 880 matched at the reading's minute.
  - Kitco minus HistData: median +0.035%, absolute gap median 0.045%, 90th percentile 0.124%.
  - 85.6% within 0.10% (Kitco quotes a mid, HistData a bid).
- **Against tgju's ons** (daily, dated correctly): the best fit is HistData's close at 21:00 UTC (New York's close).
  - Daily moves correlate +0.992 on 2,316 days.
  - Level gap median 0.028%.
- **Against H3's 15-minute series:** 99.93% of 230,286 common bars identical.

**XAU, gaps** (holes found by counting Tuesday-Thursday days missing more than 60 of 00:00-21:00 UTC):
- **2023-02 to 2023-07:** 69 of 77 such days holed (every one from March to July). The hours from 10:00 UTC are
  33-83% filled in April and July, against 100% in January and August.
- **2019-03:** 9 of 12 days.
- **Other years:** 1-5 such days a year.
- **H3's 15-minute series has the same holes** (99.93% identical). H3's results for Feb-Jul 2023 rest on partial days;
  H3 described only.
- **Christmas and New Year:** one gap of about 28 hours.

**UDX, verified:**
- Daily moves at 17:00 UTC against FRED's broad dollar (DTWEXBGS; a different basket, so moves, not levels):
  +0.70 to +0.92 a year, 2019-2026.
- **UDX 2017 and 2018 are not the dollar index.** Their levels (19,761 on 2017-01-02; 24,677 on 2018-01-01) are the
  Dow Jones's, and they correlate +0.19 and +0.01 with the dollar. **UDX is usable from 2019 only.**
- **UDX's minutes without a trade:** 07:00-16:00 UTC is 95-100% filled. The session's edges are thinner (00:00 UTC
  57-65%, 20:00 UTC 70-87%, 21:00-23:00 UTC 0-30%). These are thin minutes, not lost data.

### 5b. US rates and the broad dollar, daily (FRED)

- **Source:** `fredgraph.csv`, no key, through Psiphon with requests' own User-Agent (a browser one closes the tunnel)
  (`rd_dm_macro_fetch.py fred`, `research/data/rd_dm/fred/`).
- **The series:**
  - DGS10, from 1962;
  - DGS2, from 1976;
  - DFII10, the 10-year real yield, from 2003;
  - T10YIE, breakeven, from 2003;
  - DTWEXBGS, the broad trade-weighted dollar, from 2006.
- **To:** 2026-12-09 (DTWEXBGS to 12-04, it is published weekly).
- **Verified:** DTWEXBGS against UDX as above. The yields are not checked against a second source; FRED republishes
  the Treasury's own.
- **Gap:** daily only. Stooq (intraday yields) needs JavaScript and is not reachable as a file.

## 6. D4: Telegram channels

- **Source:** each channel's public page, `t.me/s/<channel>`, paged with `?before=<id>`, through Psiphon (production
  reads the same page from GitHub's runner: `collector/news/telegram_channels.py`, `intelligence/news_lens.py`). The
  six channels: the four production reads (khabarfouri, betasahm1, bourse24ir, bidarbourse), plus fundbase_ir and
  trade_fundd.
- **Held before this map:** the main repo's copy (`research/data/telegram/`), text posts, back to 2023-07 (bidarbourse),
  2024-04 (betasahm1, bourse24ir), 2025-03 (khabarfouri) and 2025-10 (the two fund channels). **All end 2026-10-15.**

**How far back the page goes** (`rd_dm_telegram_depth.py`, `research/data/rd_dm/telegram_depth.json`):

| Channel | Held on disk | First posts on t.me/s | Posts held |
|---|---|---|---|
| betasahm1 | 2024-04-14 to 2026-10-15 | 2016-10-01 | 62,572 |
| bidarbourse | 2023-07-03 to 2026-10-15 | 2018-09-02 | 21,743 |
| bourse24ir | 2024-04-17 to 2026-10-15 | post 1 2015-09-26, then a gap: the start is found by the fill | 109,146 |
| khabarfouri | 2025-03-12 to 2026-10-15 | 2018-06-15 | 100,369 |
| fundbase_ir | 2025-10-15 to 2026-10-15 | post 1 2015-09-26, then **nothing until post 28,832 (2024-01-20)** | 2,585 |
| trade_fundd | 2025-10-15 to 2026-10-15 | 2023-05-02 | 4,198 |

**First-seen time:**
- A post's time on t.me/s is Telegram's own stamp of publication, to the second, in UTC. For a public channel that is
  when its readers could first see it.
- **Production stores no Telegram post:** `news_events` holds none. The lens reads the channels live and keeps nothing,
  so there is no first-seen time other than the stamp.
- The fill below records `seen`, the time it read each page. For history that is only the fetch time.
- For the RSS sources production does store, first-seen (`created_at`) lags the item's own time by a median of 25-53
  minutes on the Iranian sites:
  - cbi.ir 25;
  - tejaratnews 31;
  - tehrantimes 40;
  - donya-e-eqtesad 42;
  - tasnim 51-53.
- investing.com's lag is 0: its time is the fetch time.
- **Edits:** the page shows a post's last text under its first stamp.

**Acquiring** (`rd_dm_telegram_fill.py`, running since 2026-12-11; `research/data/rd_dm/telegram/<channel>/`):
- **What it reads:** forward from the newest post held to today's, then back from the oldest held to 2017-01-01.
- **How:** one page a second; resumable; it stops at the STOP flag.
- **Done when this was written:**
  - **trade_fundd:** to 2026-12 (918 new posts), back to its first posts (2023-05-09, 5,437 posts).
  - **fundbase_ir:** to 2026-12 (565 new posts), back to post 28,855 (2024-01-20, 2,094). Below that the channel holds
    only post 1.
  - **bidarbourse:** forward done; back to 2021-03 and running.
- **Still to run:** betasahm1, khabarfouri and bourse24ir, about 45,000 pages at about 1.5 seconds each, so roughly 20
  hours. The table above will be completed when it ends.

**Gaps:**
- photo-only, service and deleted posts are absent: the id gaps (588 to 20,146 a channel in the held copy);
- all four production channels fall silent together for 8-16 days from 2026-01-08/10, and the two fund channels for
  35 and 80 days from 2026-02-28. Measured, cause not checked.

## 7. D5: scheduled events

- **FOMC** (`rd_dm_macro_fetch.py fomc`, `research/data/rd_dm/fomc_meetings.json`; raw pages in `fomc_pages/`):
  - Source: federalreserve.gov, through Psiphon. The calendar page covers 2021-2027 and the historical page each year
    2014-2020.
  - 120 entries, 2014-01-29 to 2027-11-17.
  - Scheduled meetings: 8 a year, except 7 in 2020 (the March 15 meeting replaced March 17-18).
  - 4 unscheduled meetings: 2014-03-04, 2019-10-04, 2020-03-02, 2020-03-15.
  - 5 notation votes: 2020-03-19, 03-23, 03-31, 08-27; 2025-08-22.
  - Projections (the star) are marked for the calendar page's years only.
  - **Verified:** every year counted; the cross-month meetings ("Jan/Feb 31-1", "Jul/Aug 31-1", "April/May 30-1")
    dated to their last day. The first parse dropped them, which made 2017, 2018 and 2023 look short. Not checked
    against a second source.
  - The decision is announced on the last day, 14:00 New York (18:00 or 19:00 UTC, 21:30 or 22:30 Tehran), after
    Tehran's session.
- **CPI and payrolls** (`rd_dm_macro_fetch.py releases`, `research/data/rd_dm/releases.json`):
  - Source: ALFRED's release dates (free, no key). BLS's own schedule answers 403 through Psiphon.
  - CPI: 164 dates from 2014.
  - The Employment Situation: 158 dates from 2014, 147 of them Fridays.
  - **Verified:** against production's stored headlines. "Gold Price Falls 3% on Weak U.S. Jobs Report" on 2026-10-02
    matches payrolls on 10-02; "What Wednesday's CPI Means", written on Monday 10-12, matches CPI on 10-14.
  - **Gaps:**
    - February has two CPI dates in 9 of 13 years. One is the annual revision, not yet told apart (BLS's page refused).
    - No CPI in 2025-11 and no payrolls in 2025-10; the later dates (2025-10-24, 2025-11-20, 2025-12-16, 2025-12-18)
      catch up.
    - The release hour is not in the list. CPI and payrolls are published at 08:30 New York, the BLS's practice, not
      checked here.
- **The CBI:**
  - **From 2026-08:** production stores cbi.ir's feed (75 items, first-seen median 25 minutes after publication).
  - **Before:** the interventions are read from the Telegram channels' headlines (`rd_cbi_horizons.py`, Definition B:
    44 episodes on the channel history held). The Telegram fill (section 6) extends that history back to 2016-2018.
  - **Gap:** no official CBI calendar. Its actions are unscheduled, so they are events, not a schedule.

## 8. Summary

| Block | Source | Back to | Resolution | Reachable | Verified against | Main gap |
|---|---|---|---|---|---|---|
| D1a funds' tape | TSETMC | 2017-06 (Tala), 2018-06 (Ayyar) | every trade, the book | here, direct | TSETMC's day totals; 18K daily +0.67/+0.70, hourly +0.60 | a proxy; a short session (12:00-18:00 now) |
| D1b tgju ticks | tgju | today only | every tick | here, direct | tgju's daily candle, exact | no history: needs a daily job |
| D1c node and readings | the phone; production | 2026-10 (node), 2026-08 (readings) | 15 min; ~15 a day | Neon (cached) | each other, median 0.000-0.004% | 33-63 days |
| D2 Tether | Wallex, Ramzinex, Tabdeal | 2018-12 (hourly), 2023-01 (minute) | 1 min | here, direct; Nobitex blocked | each other; tgju's Tether 0.19%; the dollar +0.74-0.82 (2025-26); bonbast 0.999 | no-volume minutes; minutes only from 2023 |
| D3 XAU | HistData | 2017 (minute), 2014 (15 min) | 1 min | Psiphon | Kitco 0.045%; tgju's ons +0.992 | holes in Feb-Jul 2023, Mar 2019 |
| D3 dollar index | HistData UDX | **2019** | 1 min | Psiphon | FRED's dollar +0.70-0.92 | 2017-18 is the Dow, unusable |
| D3 rates | FRED | 1962-2006 | daily | Psiphon | (the Treasury's own) | daily only |
| D4 Telegram | t.me/s | 2016-2018 (2024 fundbase_ir, 2023 trade_fundd) | each post, to the second | Psiphon | (publication stamp) | no first-seen time; fill running |
| D5 FOMC | federalreserve.gov | 2014 | dates | Psiphon | counts per year | none found |
| D5 CPI, payrolls | ALFRED | 2014 (1949) | dates | Psiphon | production's headlines, 2 checks | release hour not in the list |
| D5 CBI | cbi.ir (prod), Telegram | 2026-08; channel history | items | both | (definition B) | no calendar |

## 9. The claims register: every reader line, its source and its research verdict

Asked by the main session, 2026-12-11. The aim is to list every line a reader sees that carries a claim or a number:
the text, the module and constant behind it, the research behind it, and its verdict on aligned data (section 1).
It is the base for the message revamp. Read from origin/main at a338310.

Verdicts:
- **holds:** rechecked on aligned dates and the printed figure stands.
- **changed:** rechecked and moved; production was corrected unless the line says otherwise.
- **no evidence:** no research stands behind the claim. Data lines are marked *data*: they report a reading and
  claim nothing beyond it.

Surfaces, in order: NIGHT and its chart (9.1); then UPDATE, the pulse, Direction, PAPER's trade pushes, SERVICE and
/Analyze's pull (9.2 onward, to come).

### 9.1 NIGHT (21:00 Tehran) and its chart, read on the message of 2026-12-11 (Telegram id 2545)

Modules: `alerts/telegram_nightly.py` formats; `analysis/nightly.py` and `analysis/lens.py` compute; `main._nightly_view`
assembles; the chart is `main._chart_png` → `alerts/chart.render`.

**The NOW block** (`lens.market_now`; the discount from `main._nightly_view`):

| Line (2026-12-11) | Computed as | Research | Verdict (date) |
|---|---|---|---|
| 18K 25.88M (market, tgju): −1.7% | the platforms' median × (1 + `direction.TGJU_OFFSET_PCT` 0.19%) now, against tgju geram18's close of the last tgju day before today | the offset: SP-D 41.4. Below: `rd_night_basis.py` | data, on a **mixed basis** (2026-12-11). The offset's median holds at 21:00: platforms × 1.0019 sit −0.09% from tgju's same-day close (10th/90th −0.53 / +0.34%). On 12-10 they sat −0.84% |
| World gold $3,714: +0.4% | kitco now against tgju's `ons` close of that day | `rd_night_basis.py` | data, mixed basis (2026-12-11) |
| USD/IRR 290,900: −0.0% | bonbast now against tgju's `price_dollar_rl` close | `rd_night_basis.py` | data, mixed basis (2026-12-11) |
| Tether 299,245: +0.0% | tgju `crypto-tether-irr`, last close against the close on the reference day | none | data (2026-12-11) |
| Discount 1.4% below world price (was 1.7% below at the close of 19 Azar) | WallGold (`platforms.INDEX_PLATFORM`) against fair: now, and `repository.index_gap_on` (the reference day's last scheduled reading) | the owner's WallGold basis (SP-D 106) | data, **same-series** at both ends (2026-12-11) |

**The NOW block's basis, measured** (`research/rd_night_basis.py`; `data/rd_dm/night_basis.txt`; 2026-12-11):
- Nights 2026-09-29 to 12-10: 71. 70 have a 21:00 reading on the reference day.
- *Printed* is the line as built above. *Same-series* is tonight's 21:00 reading against the reference day's 21:00
  reading, the same source at both ends.
- Rebuild check: 12-10's discount comes out 2.52 → 1.73% below, as the 12-11 message's "was 1.7%".

| Printed minus same-series, absolute, pp | median | 90th percentile | nights over 0.5 pp |
|---|---|---|---|
| 18K | 0.25 | 0.67 | 12 of 70 (17%) |
| world | 0.17 | 0.62 | 17 of 70 (24%) |
| USD | 0.32 | 1.11 | 20 of 70 (29%) |
| fair (world × USD, implied, not printed) | 0.41 | 1.54 | 29 of 70 (41%) |

- **The block contradicts its own discount line** on 14 of 70 nights: printed (18K% − fair%) has the opposite sign to
  the discount's change. With both moves beyond 0.1 pp: 12 of 62. Beyond 0.3 pp: 8 of 47.
- On the same-series set: 6 of 70. They remain because 18K is the platforms' median while the discount is WallGold's.
- 2026-12-11, from the main session's figures:
  - printed 18K −1.7%, world +0.4%, USD −0.0%;
  - same-series 18K −0.9% (WallGold −0.7%), world −0.3%, USD −0.8%, fair −1.1%;
  - tgju's 19 Azar close 26.34M against the platforms × 1.0019 at 26.12M that night;
  - a contradiction: 15 of 71 with it.
- The 3-day line rejected this comparison (SP-D 106.3); the NOW block still makes it. **Reported to the main session
  under the contradiction rule (2026-12-11). The owner decides; nothing changed.**

**NEXT 3 DAYS** (`nightly.three_day_line`; base = the NOW line's 18K):

| Line | Constant | Research | Verdict (date) |
|---|---|---|---|
| 60% to close higher | `CHANCE_HIGHER` 60 | SP-D 102.1, 111.2; RD_ORDERFLOW 6.6, 6.9 (`rd_dm_recheck_three_day.py`) | **holds:** 59.6% → 60.1% from 2018, 2,182 days (2026-12-11) |
| 90% to close above 25.19M (−2.7%) | `CHANCE_ABOVE_FLOOR` 90; `Q_LOW` −1.11 × the calm sigma × √3 (98.3) | same | **holds:** 89.5% from 2018; out of sample 90.7% (2026-12-11) |
| (the record judges both on the NOW line at both ends) | `nightly.score` | research's rates are on tgju's closes | the basis gap is ±0.4-0.5 pp at 10th/90th, small against the 3-day range (2026-12-11) |

**GOLD FUNDS** (`nightly.funds_view`, `funds_line`; TSETMC's individuals):

| Line | Constant | Research | Verdict (date) |
|---|---|---|---|
| Money: individuals took out 2,221B; a usual week brings 1,461B in | the week's sum; the usual week | none | data |
| Buyers: 42,529 a day, fewer than usual | `USUAL_LOW` / `USUAL_HIGH` 20 / 80 against the same sessions of the past year | none | data |
| Per head: sellers 214M, buyers 140M | each side's ticket | none | data |
| "Big holders among them are selling no more than usual this week" (zone BUYERS) | the buyers' ticket over the sellers', ranked in 52 weeks; `SELLERS_BELOW` 40, `BUYERS_BELOW` 80 (98.2) | Track B: the week's zone as a forecast **fails** on aligned dates, −19.7 / +1.7 / −0.8 (RD_ORDERFLOW 6.6, 6.9) | describes only (2026-12-11). The wording describes the zone and claims no forecast |
| 35% to close lower (typical 41%) | `WEEK_RECORD["BUYERS"]` 35; `TYPICAL_LOWER` 41 | SP-D 100.3, 111.1; RD_ORDERFLOW 6.9 (`rd_dm_recheck_funds.py`) | **changed**, corrected in production: 28.0 → 35.2; typical 38.1 → 41.3 (SP-D 120.1, 124). Describes only |
| 30% to rise to 27.11M (+4.7%) | `WEEK_RECORD["BUYERS"]` 30; the level is the 3-day line's high edge, `Q_HIGH` 1.89 | same | **holds:** high edge 30.4 → 29.6 (2026-12-11). Valid only issued once the week has closed (111.1); 12-11 was |

**NOTE, THE EVENT, THE ROOM, the footer:**

| Line | Source | Research | Verdict (date) |
|---|---|---|---|
| "historical rates (since 2018), not tonight's forecast" | `telegram_nightly._note` | counted weeks from 2018-01-27; flow data from 2017-07-30 | **holds** after SP-D 126's correction (2026-12-11) |
| "We are tracking accuracy from 19 Aban" | `nightly_forecasts` | none | data |
| The ceasefire odds / "No market priced the ceasefire tonight" | Polymarket (`collector.polymarket`) | none | data |
| Headlines toward a strike / a deal; "In short"; "On gold itself" | `intelligence.news_lens`, the AI's picks | stored news describes only (RD_PREDICTION 5.5, C3) | no evidence for any lean. 2026-12-11 carried two empty gold headlines ("Current gold and coin prices") |
| THE ROOM: 130.8M toman, all in gold (5 g) since 4 Azar | `main._nightly_room`: `paper.Account.value` = cash + grams × the venue's sell + Afran units × the fund's price, from the room's last REPORT/EVAL/TRADE row | the room's size claims are not printed (2.4) | data, **wording wrong:** the run log read 5 g at Daric's sell 25,755,557 toman + 2,065,176 cash = 130.84M. `telegram_nightly._room` prints "all in gold" whenever Afran is zero and drops the cash (confirmed by the main session, 2026-12-11) |

**The chart** (`main._paper_chart` → `_chart_png` → `alerts/chart.render`; tgju geram18's stored daily candles, the last 120):

| Element | Source | Research | Verdict (date) |
|---|---|---|---|
| "now 25.76" | `live_sell`: the PAPER venue's sell price (`paper.VENUES` Daric > Goldika > Ayyareh) | none | data, **on another basis than the candles and the text** (2026-12-11). The candles are at tgju's level; the text's 25.88M is the platforms' median × 1.0019. The supports and resistances are also split at this price (`split_levels(..., live)`) |
| EMA20 / EMA50 | talib on the closes | none | data |
| Supports and resistances (swing levels), trendlines, Fibonacci of the last up-leg | `caluclator/technical` | none | drawing, no claim |
| "box since 3 Azar", "box 29 Mehr-7 Aban" | `patterns.read` ranges | the ranges' breakouts and breakdowns are in `RECORD` | **changed**, corrected: breakout 30 / 39 against 70 → 29 / 39 against 71; breakdown 12 / 22, 44 → 13 / 24, 44 (RD_ORDERFLOW 6.8; SP-D 120.1, 124) |
| Pattern marks (`patterns.shown`); the flag's target | `RECORD`, `NOT_MARKED`, `RATED_LIFT` 15 | RD_ORDERFLOW 6.8 | **changed**, corrected: the flag 14 / 19, 45 → 15 / 20, 48. The rising wedge crosses zero (+0.6) and is kept off by `NOT_MARKED` (SP-D 124) |
| "20D EMA touch"; the PAPER caption's "after such bounces the next month was a little stronger than usual" (`telegram_paper.pattern_lines`) | `shown`: the EMA20 test is always marked (SP-D 37.4) | 9.1a (`rd_dm_ema_test.py`) | **holds against all days, no evidence of an edge** (2026-12-11): the stronger month is the uptrend's; against the uptrend days the test is drawn from, it ran weaker (9.1a) |
| B / S markers | the room's PAPER trades | none | data |

**Open from 9.1:**
- The NOW basis (to the owner).
- The room's cash wording.
- The chart's "now" basis.
- The EMA20 test's caption (9.1a): true against all days, no edge against its own uptrend. To the owner.

### 9.1a The 20-day EMA touch on aligned dates (2026-12-11; `rd_dm_ema_test.py`)

**The claim.**
- `patterns.shown` always marks the EMA20 test.
- The PAPER caption says "after such bounces the next month was a little stronger than usual" (SP-D 37.4).
- 37.4's figures, the median close 20 trading days later: 2014-2020 +1.85% against +1.43% on all days (95 tests);
  2021-2026 +4.66% against +3.62% (72).

**The rule, unchanged** (`rd_patterns.ema_tests`): in an uptrend (EMA20 above EMA50, both rising over 5 days), a low
within 1% of the EMA20 and a close above it, at most one in 5 days.

**The series**, as 6.8:
- OLD: 37.4's own;
- CLEANED: fillers out, true dates, the same cut;
- PROD: research's one series, to 2026-12-10.

**Added controls:** the uptrend days the test is drawn from (the same rule without the touch), and luck (the share of
5,000 draws of n uptrend days whose median is at least the tests').

| Series, era | n | Tests' median, 20 days | All days | Uptrend days | Higher: tests / all / uptrend | Luck |
|---|---|---|---|---|---|---|
| OLD 2014-2020 | 95 | +1.85% | +1.74% (37.4: +1.43%) | +2.64% | 68 / 65 / 73% | 90.2% |
| OLD 2021-2026 | 72 | +4.66% | +3.62% | +5.90% | 74 / 69 / 73% | 72.7% |
| CLEANED 2014-2020 | 93 | +1.94% | +1.74% | +2.61% | 70 / 66 / 73% | 88.4% |
| CLEANED 2021-2026 | 66 | +5.61% | +3.84% | +6.53% | 71 / 70 / 73% | 68.2% |
| **PROD 2014-2020** | 93 | **+1.94%** | +1.74% | **+2.61%** | 70 / 66 / 73% | **87.1%** |
| **PROD 2021-2026** | 69 | **+5.49%** | +3.71% | **+6.13%** | 71 / 69 / 72% | **63.4%** |

- **OLD reproduces 37.4 exactly** (`rd_patterns.measure`: +1.43 / +3.62, 95 / 72, +1.85 / +4.66).
- 37.4's +1.43% for 2014-2020 includes 2013's days: `measure` does not apply the 2014 start to its all-days median.
  From 2014 it is +1.74%, so 37.4's lift in that era was +0.11 pp, not +0.42.
- **Against all days the claim holds** on aligned dates: +0.20 pp (2014-2020), +1.78 pp (2021-2026).
- **Against the days it is drawn from, it does not.**
  - The touch fires only in an uptrend, and any uptrend day ran stronger than a touch: +2.61% against +1.94%;
    +6.13% against +5.49%.
  - Luck 87% and 63%: a random draw of uptrend days beats the touches more often than not.
- The "little stronger" month is the uptrend's, not the touch's.
- **Verdict:** holds against all days; **no evidence of an edge** for the touch. The mark describes; the caption's
  sentence implies more than the record supports.
- Reported to the main session (2026-12-11). Any change of the caption is the owner's.
- **Where the caption reaches a reader** (the main session, 2026-12-11): only in `telegram_paper.pattern_lines`.
  - That is printed only by `build_evening_message`, which main.py sends only when Neon is out of reach.
  - NIGHT's chart draws the mark without the claim.
  - To the owner with the main session's recommendation (c): drop the parenthesis; the mark keeps describing.

### 9.2 UPDATE (user-triggered), read from `alerts/telegram_update_v1.py` and `main.py` (2026-12-12)

Modules:
- `alerts/telegram_update_v1.send_update_v1` formats.
- `analysis/bubble_position.resolve_relative_valuation` gives the discount, the rank, the deep level and the move
  label.
- `update/baseline_resolver` gives Run (the last scheduled reading), Today (the first reading today) and 7D (the
  mean of 7 completed days).

The measurement for this section: `research/rd_update_rank.py` → `data/rd_dm/update_rank.txt`.
- Data: rd_pr, 1,827 WallGold readings to 2026-12-10, 176 of them user rows (UPDATE's own answers).
- The stale morning dollar as defined in 3d.

**THE NUMBER:**

| Line | Computed as | Research | Verdict (date) |
|---|---|---|---|
| Discount X% below world price, "on WallGold's price" | WallGold against fair (`signed_gap`), now | 3d; `rd_update_rank.py` 1 | data, **stale before 13:00 on some days, with no caveat printed** (2026-12-12). A stale reading's discount is off by a median +0.04 pp, 10th/90th −0.55 / +0.66, largest −2.24 (223 readings); over 0.25 pp on 47%. In UPDATE's own answers: 11 of 176 were stale (9 of the 39 asked before 11:00), off by up to +0.88 pp |
| Discount increased / decreased N pp — cheaper / more expensive (vs Run); "crossed the world price" | `_gap_movement` against the last scheduled reading, rebuilt on WallGold | none | data |
| the move's size: "a normal move" / "a large move" / "unusually large" | the change's rank among changes over comparable spans (`MOVE_INTERVAL_FACTOR` 2), bands `LARGE_MOVE_PERCENTILE` 50, `UNUSUAL_MOVE_PERCENTILE` 80 | `rd_update_rank.py` 3 | a rank, no outcome claim. **The wording overstates:** half of all hourly moves are called large or unusual by construction (measured 28% large and 22% unusual of 1,223). The dollar catching up after stale readings: 44 changes, 23 labelled large or unusual, the base share (2026-12-12) |
| vs Today: increased / decreased N pp | against the first reading today | none | data. **Today's first reading is the 06:00 run on 70 of 72 days since 09-29**, so on a stale-dollar day "vs Today" includes the dollar catching up (3d) |
| Bigger than X% of the last 30 days | 100 − the percentile of the current WallGold gap among the settled 30 days, scheduled readings (`MIN_SCHEDULED_READINGS` 30, 14 days) | `rd_update_rank.py` 2 | a rank, no outcome claim. The stale readings in the **pool** move it by 1-2 points (largest 4 in UPDATE's answers). A **stale reading's own** rank moves up to 25 points in UPDATE's answers and 74 among all readings once re-priced (2026-12-12) |
| Deep discount: if X% or more (30D) | `deep_discount_threshold`: the 85th percentile of the sizes, `reference_readings` (settled, user out); shown only for a discount | 3d | a level by rank, no outcome claim (the discount's depth as a predictor describes only: RD_ORDERFLOW 6.3, b5). **Changed by the stale readings in December:** 12-10 3.72% as stored, 3.58% re-priced, 3.49% dropped. The owner decided to drop them at read time; engineering builds it (2026-12-11) |
| Platforms: N of M below world price | `format_market_structure` on the gram platforms | none | data |
| Cheapest 3 (names, prices); Market low; World price (+% vs Run) | `CHEAPEST_SHOWN` 3; the gram platforms; fair | none | data. "World price" is world × dollar, stale in the morning like the discount |
| The other N gram platforms: range; Gold products (n): range | `_outside_basis_prices`, `product_markets` | none | data |

**MARKET** (the table: Now, Run, Today, 7D for XAU/USD, USD/IRR, World, WallGold and the discount; Lowest, Highest,
Spread; the footnotes):

| Line | Research | Verdict (date) |
|---|---|---|
| The table's rows and columns | none | data, **same-series at both ends** (stored readings against stored readings; unlike NIGHT's NOW block, 9.1). The USD row and its Run and Today deltas carry the stale morning dollar (3d) |
| "7D = mean of 7 completed days, each weighted equally" | none | definition |
| "A bigger discount is cheaper" | none | definition |
| "⚠ XAU/USD is a cached fallback" | the fail-safe law | data provenance |

**PLATFORMS** (each platform's price, Run Δ in M toman, vs Day in %): data, no claim.

**Footer:** the timestamp. UPDATE carries no BUY/WAIT/SELL (removed by product decision; the module says so).

**Open from 9.2:**
- **The morning dollar on the reader's own reading.**
  - The owner's decision (2026-12-11) drops stale readings from the **pools**.
  - UPDATE's **current** reading, its discount, "Bigger than", "vs Today" and World price, is still shown on
    yesterday's dollar before 11:00 on 9 of the 39 user readings taken before 11:00, and nothing says so.
  - The signal confirmation already knows when the dollar is today's (`analysis/confirmation.py`). Whether UPDATE
    should say so is the owner's call.
- **"a large move" for any move above the median.** A wording question for the owner; the measured shares are above.

### 9.3 The pulse (06:00 push on a flag breakout), read from `alerts/telegram_pulse.py` and `main._chart_pulse` (2026-12-12)

**When it is sent.**
- Once a Tehran day, at the 06:00 run, on yesterday's completed tgju close (`persistence/candle_cache.direct`).
- Only for a **flag**: `PUSHED = ("FLAG",)`, owner 2026-11-08 (SP-D 104.5).
- A box breakout or breakdown is no longer pushed. Its branch of `build_pulse_message` is not reached.
- A break undone by the next close is not pushed (SP-D 60).
- Each event is sent once.

| Line | Computed as | Research | Verdict (date) |
|---|---|---|---|
| GOLDPremium: BREAKOUT · day, time | `TITLES` | none | data |
| 18K closed out of a flag on X: close (market, tgju) | tgju geram18's daily close | none | data. **"(market, tgju)" names tgju's own close here, while NIGHT uses the same words for the platforms' median × 1.0019 (9.1).** Two figures under one label |
| Target T while above S | the flag's pole height over the breakout level; the stop is the range's low (`patterns.read`, SP-D 37.4) | the target and stop are the rule's; RD_ORDERFLOW 6.8 | holds as a rule, no separate claim |
| "15 of 20 past flags got there within 2 months; from any day 48 in 100" | `FLAG_RECORD` (15, 20, 48) | RD_ORDERFLOW 6.8; SP-D 120.1, 124 | **changed, corrected** (was 14 of 19 against 45). Below (2026-12-12) |

**The flag's record, read once more for this line** (production's aligned series, to 2026-12-10):
- **The chance alone.** With any day's 48 in 100, 15 or more of 20 has a binomial chance of 1.3%.
  - By era: 6 of 8 against 35 in 100 is 2.5%; 9 of 12 against 57 in 100 is 17%.
  - Since 2021 the flag alone does not clear chance. The whole record does.
- **Ahead of the control in both eras** (6.8). On 20 cases the lift of +26.9 points is wide: a reader is told a
  rate on 20 flags in 12 years, about 1.7 a year.
- **"Within 2 months"** is the record's 40 tgju rows: a median of 58 calendar days since 2014 (10th/90th 49 / 64);
  since 2024, 50 days (47 / 57). It holds as "within about 7 to 8 weeks".
- **Verdict:** holds as corrected. A past rate beside any day's, as the line says; no forecast is claimed.

**Open from 9.3:**
- The label "(market, tgju)" means two different figures in two messages (9.1, 9.3).
- The 2021-2026 era alone is not distinguishable from chance (17%). The line prints only the whole record. Whether
  to say so is the owner's call.

### 9.4 Direction (/Direction; panels at 06:00 and 13:00), read from `alerts/telegram_direction.py` and `analysis/direction.py` (2026-12-12)

v7, agreed 2026-10-15 (SP-D 35.8-35.11). Measured for this section: `research/rd_dm_direction_lines.py` →
`data/rd_dm/direction_lines.txt`.
- Series as 6.8: OLD (`tgju_history.json`, tgju's labels, cut before 2026-10-16), CLEANED (the same, true dates,
  fillers out), PROD (research's one series, to 2026-12-10).
- OLD reproduces both printed records.

| Line | Computed as | Research | Verdict (date) |
|---|---|---|---|
| 18K X (market, tgju) · uptrend since D / downtrend / no clear trend | `live_gold_price` (platforms × 1.0019) when live, else tgju's close; the trend from the 50/200-day rules | none | data. "(market, tgju)" here is the platforms' figure, as in NIGHT and unlike the pulse (9.3) |
| driven by the dollar / by world gold | the dollar's or world gold's change since the leg began ≥ `DOLLAR_SHARE` × the leg's gain | none | description |
| TREND: This leg +X% since D: dollar +a%, world gold +b% (or "In a correction: −X% from the record") | `rally_legs`; the drivers' changes over the leg | none | data |
| X% above the 20D EMA (was Y%), Z% above the 50D EMA | EMA distances, today and the close before | none | data |
| 20D EMA X% above the 50D EMA: bullish / bearish since D | the EMA 20/50 cross | `rd_ema_cross.py`; SP-D sections 1.1-3, as summarized in SP-D's record table: "its edge reversed out of sample" | **no evidence** for the words "bullish" and "bearish" as a direction; not rerun on aligned dates |
| BUY NOW OR WAIT: waiting for a 3% drop came N in 100; buying now was X% better; waiting cost more in 12 of 13 years | `direction.convert` on the panel's history | 2.4 (`rd_when_scenarios.py`) | **holds** on aligned dates: 12-10 35 in 100, 1.46%, 12 of 13 (printed 34, 1.35%) (2026-12-11) |
| LEVELS: Resistance level P (+x%): broken within 10 days N in 100; Support level P (−x%): held 10 days N in 100 | `LINE_HELD_PCT` interpolated at the line's distance | SP-D 15 (`rd_chart_accuracy.py`, part 3); below | **holds:** every point moves by 2 or less (2026-12-12) |
| WATCH: a close under the 50D MA (18K, the dollar), x% below today | `SMA50`s | none | data |
| WATCH: "After past breaks, 18K's next month was weaker than usual, by 1 to 6 points." | the constant sentence (SP-D 35.11) | below | **changed:** on aligned dates, 1 to 3 points (0.8-2.7 on medians), and **no cell is distinguishable from random days** (luck 11-32%) (2026-12-12) |
| WATCH: Today: a line is broken / close to a line, within 3% / far away, no warning | `NEAR_PCT` 3 | none | data |
| GOLD DEMAND: Money: heavy buying / heavy selling / normal ("more than in 9 of 10 weeks of the past year") | 7-day net money in as a share of the trade, ranked over 250 trading days, top and bottom 10% (SP-D 35.11) | 35.11, describes only | definition; no forecast claimed. "Heavy" is the rank's top or bottom 10% |
| People: N a day bought, r times the usual; Sellers in control / Big buyers / normal | the same ranks on buyers per day and on the ticket ratio | 35.11 | definition, no forecast |
| Computed HH:MM from live prices / tgju's close · tgju since 2014 · gold funds since 2017 | the footer | flow data from 2017-07-30 | holds |

**LEVELS, `LINE_HELD_PCT`, held 10 trading days in 100, distances 1 / 2 / 3 / 5 / 8 / 10%:**

| Series | Support | Resistance |
|---|---|---|
| printed | 60 / 73 / 81 / 90 / 95 / 97 | 39 / 49 / 59 / 74 / 86 / 90 |
| OLD | identical | identical |
| CLEANED | 61 / 73 / 80 / 89 / 95 / 97 | 38 / 48 / 57 / 74 / 86 / 90 |
| PROD | 61 / 72 / 80 / 89 / 95 / 97 | 38 / 48 / 57 / 74 / 86 / 90 |

**WATCH, separate breaks** (the first close under the 50-day simple average after five closes above), 18K's next 20
trading days, the median against all days' median:

| Break, era | 35.11 printed | OLD | PROD | Lower after (PROD) | Luck (PROD) |
|---|---|---|---|---|---|
| 18K, 2014-2023 | 28: +0.1 vs +1.8 | 28: +0.1 vs +1.7 | 25: +0.9 vs +1.8 (−0.8) | 44% | 26% |
| 18K, 2024-2026 | 5: +1.0 vs +6.9 | 5: +1.0 vs +6.8 | 6: +3.8 vs +6.4 (−2.7) | 17% | 28% |
| dollar, 2014-2023 | 35: +0.6 vs +1.8 | 36: +0.6 vs +1.7 | 30: +0.5 vs +1.8 (−1.3) | 37% | 12% |
| dollar, 2024-2026 | 8: +4.4 vs +6.9 | 8: +4.4 vs +6.8 | 8: +4.4 vs +6.4 (−2.0) | 12% | 32% |

- OLD reproduces 35.11 to within one break and 0.1 point. The original ran to 10-15; `tgju_history.json` ends
  10-01.
- On the mean, PROD's gaps are −2.9, −4.0, −1.2 and −0.5.
- **Luck** is the share of 5,000 draws of as many random days of the era whose median is as weak or weaker.
- The direction holds in all four cells: the month after a break was weaker than usual.
- The size changes from "1 to 6" to about 1 to 3 points, and **none of the four clears chance**.
- The 2014-2023 18K gap falls under 1 point on aligned dates: its 28 breaks become 25 once the fillers are out
  and the dates corrected.

**Open from 9.4:**
- **WATCH's sentence** (to the owner): "1 to 6 points" no longer matches. On aligned dates it is about 1 to 3 points,
  and none of the cells is distinguishable from chance.
  - Smallest change: "by about 1 to 3 points".
  - A stricter one: "18K's next month was weaker than usual on average, though not more than chance would give".
- **"bullish / bearish since"** on the EMA cross: the cross's edge reversed out of sample in SP-D's own record. The
  words imply a direction with no evidence. A wording question for the owner.

### 9.5 PAPER: the room's trade push and its 21:00 report, read from `alerts/telegram_paper.py`, `main.py` and `analysis/room.py` (2026-12-12)

**Who sends what.**
- Only the room pushes (`paper.ACCOUNTS`; `account.pushes`): `build_room_trade_message` on a trade, and
  `build_room_report_message` at 21:00.
- The analyst's `build_trade_message` and `build_report_message` are reached only by an account that pushes. None
  does now.
- The evening fallback (`build_evening_message`, sent only when Neon is out of reach) carries `pattern_lines`
  (9.1a).

**The trade push:**

| Line | Computed as | Research | Verdict (date) |
|---|---|---|---|
| Bought / Sold N g at P on venue · day time | the trade at the venue's quote (`paper.VENUES`) | none | data |
| Moved to Afran (fixed income): X ("Afran's last close, an estimate") / Paid from Afran: X | units × the fund's price | none | data, provenance stated |
| Why: the members' reasons (`room.reasons`), or "the stock index turned up: back to gold early" | the committee: 8 members' leans weighted (`room.WEIGHTS`), out at `LEAVE` 0.60, back at `BACK` 0.30, on review days every `REVIEW_EVERY` 10 | 2.4 | **holds as a rule:** on aligned dates the live room's postures are identical on 342 of 342 days. The reasons name the leaning members and claim no outcome |
| Kept in gold: N g; Back to gold: when the stock index turns up, or at the review on D | `SWING` 0.40; the stock-index rule (SP-D 24, 27) | none beyond the rule | a rule statement |
| Total: X (this quarter ±y%) | `paper.Account.value`; the quarter's base | none | data |

**The 21:00 report:**

| Line | Computed as | Research | Verdict (date) |
|---|---|---|---|
| Phase: words, up / down from P on D | `caluclator/chartist` `PHASE_WORDS` and the last known pivot | SP-D 26: read from the chart alone the phase arrives late | description; **no evidence** as a timing signal (SP-D 26). Not rerun |
| Posture: all in gold · N g (venue pays P a gram) / N g in gold, X in Afran | the account | none | data. Unlike NIGHT's room line (9.1), this line states the venue's price |
| Today: bought / sold … / no trade | the day's trades | none | data |
| Total: X · this quarter ±y% | value against the quarter's base | none | data |
| Holding instead: ±z% | buy-and-hold's value against its base | none | data, a like-for-like comparison |
| The room: N of M lean to fixed income, K to gold · next review D | `room.share_for_fixed_income` | 2.4 | description of the members' leans |
| The gold funds' block (`demand_block`) | the same readings and words as Direction's GOLD DEMAND | 35.11 | definition, no forecast (9.4) |

- **Not printed:** the room's replayed gains (`room.py` docstring: +4.7 to +7.2% against holding). They changed on
  aligned dates (2.4: Afran / Daric at lag 1, +1.7 to +5.0%, ahead in 67-78%). The owner kept the docstring
  (SP-D 127). No reader sees the figure.
- **Open from 9.5:** none new.
  - NIGHT's room line omits the cash (9.1); this report states the posture correctly.
  - The phase line's lateness is recorded (SP-D 26) and the line claims no timing.

### 9.6 SERVICE (a push when a service stops or returns; Status's line), read from `alerts/telegram_service.py` and `analysis/service.py` (2026-12-12)

No research claim: every line reports the state of a service. It is checked here against the decisions in force,
because its words describe what else works.

| Line | Source | Against the decisions in force | Verdict (date) |
|---|---|---|---|
| The database is out of reach since T (its free monthly limit) · Expected back: the 1st | `service` "database"; `QUOTA` | none | data |
| Working: UPDATE, DIRECTION, the 21:00 chart | constant | since 2026-11-08 the 21:00 message is NIGHT (`config.nightly.send`), which says "unknown" for its parts that need the database | **out of date:** names the chart, not NIGHT |
| Paused: ANALYZE, the discount push, the room's report[, BUY signals] | constant | **the discount push is parked** (`config.push.deep_discount` false, owner 2026-11-08, SP-D 104.5, 106). **BUY signals are parked** (`config.email.send_alerts` false, owner 2026-10-18, SP-D 50). **The room's report's text was replaced by NIGHT.** /Analyze is now NIGHT's pull and works without the database, its database parts unknown | **contradicts three decisions in force:** a reader is told that parked features are paused by the outage, and so would run otherwise |
| The database is back … ANALYZE, the push and the room's report work again | constant | as above | **contradicts the same decisions** |
| Kept meanwhile: N readings, M news items … | the spool | RSS ingestion parked since SP-D 119.6 (`config.news.enabled` false): the news count stays 0 | data |
| World gold has not updated since T; its last price is used. The world price and the discount may be off | `service` "world gold" | none | data |
| The dollar rate is unavailable since T; the discount is not computed | `service` "dollar" | none. A stale dollar is not an outage: bonbast answers with yesterday's rate (3d), so no notice is sent | data; the stale morning dollar is out of its scope (9.2) |
| The data collector in Iran has sent nothing since T. Not arriving: Daric's price and the gold funds' data | `service` "phone" | none | data |
| Only N of M platforms answered since T; the discount needs three | `MIN_PLATFORMS` 3; the docstring says "UPDATE's discount is the mean of the three cheapest" | **the discount rests on WallGold alone** (owner 2026-11-08, SP-D 106; CLAUDE.md's valuation basis). It needs WallGold, not three | **contradicts a decision in force.** A WallGold outage with others answering sends no notice while the discount is not computed. Measured in rd_pr, scheduled readings since 11-08: WallGold missing in 2 of 528 (11-20 and 11-23, 07:01 Tehran), each once, under `CONFIRM_RUNS` 2. No missed notice so far |

**Open from 9.6:**
- Reported under the contradiction rule (2026-12-12): the parked push, the parked BUY signals, the replaced room report
  and the three-platform rule against the WallGold basis.
- The wording fix is the owner's: what is parked should not be called paused.

### 9.7 /Analyze (a reader's pull), read from `main._send_nightly_pull` and `alerts/telegram_nightly.py` (2026-12-12)

**What it sends.**
- With `config.nightly.send` true (since 2026-11-08), /Analyze sends **NIGHT's message, computed now**
  (`_nightly_view(..., pull=True)`).
- It is never recorded or scored (SP-D 104.5).
- The old ANALYZE (`alerts/telegram_analyze.py`) is reached only with `nightly.send` false. Its
  `build_unavailable_message` is still sent when the pull fails.
- Every line of 9.1 applies, with these differences:

| Line | Computed as | Research | Verdict (date) |
|---|---|---|---|
| GOLDPremium: NIGHT · day, HH:MM | the title, at any hour | none | data. **A pull at 10:00 is titled NIGHT** |
| "Early look. Only the 21:00 report is recorded and scored." (before 21:00) / "These numbers are from now. …" | `EARLY`, `LATER` | SP-D 104.5 | holds as stated |
| NOW vs the close of the last tgju day | as 9.1, at the hour of the pull | `rd_night_basis.py` (9.1); 3d | **mixed basis, as 9.1, and worse in the morning:** before 11:00, on a stale-dollar day (39% of readings before 11:00, 3d), the USD line, the discount and the implied fair carry yesterday's dollar against tgju's close of yesterday. Not measured separately: the pulls are not recorded |
| NEXT 3 DAYS: "3 days from now vs X now: 60% to close higher; 90% to close above F" | `three_day_line` on the live figure of the hour | the record is close to close (102.1, 111.2; RD_ORDERFLOW 6.9) | **no evidence for an intraday base.** The 60% and 90% were measured from a day's close to the close 3 trading days on. From a price at 10:00 the horizon and the base differ. The pull's head says it is not scored; it does not say the rates are for a close |
| GOLD FUNDS, NOTE, THE EVENT, THE ROOM | as 9.1 | as 9.1 | as 9.1 |
| (on failure) "GOLDPremium: ANALYZE … The record is in the database, which is out of reach right now" | `build_unavailable_message`, sent on **any** exception in the pull | none | **wrong cause possible:** sent for any failure (a collector, Telegram, the view), not only the database's |

**Open from 9.7:**
- The 3-day and the funds' rates are close-to-close records, printed on an intraday base at the hour of the pull.
- A pull before 11:00 can carry yesterday's dollar.
- The failure message names the database for any failure.
- All three are wording questions for the owner. None changes a number.
- **Measured, 2026-12-12** (`rd_analyze_hours.py`; base hour 10:00 / 13:00 / 17:00 / 21:00; check the 21:00 reading
  three trade nights later). 64 nights from 09-29:
  - "higher" 34 / 34 / 36 / 42%;
  - "above the floor" 92 / 92 / 90 / 92% on the 39 nights with the forward ledger's sigma;
  - the hour's "higher" verdict differs from 21:00's on 9 / 7 / 6 nights. The day's 21:00 price sat a median 0.24%
    under its 10:00 price.
  - The short record cannot separate the hours.
  - The long record cannot be rebuilt for 18K: tgju's dailies carry no time of day. The funds' tape is a proxy on
    another instrument.
  - The evidence supports "rates are for the 21:00 close".

### 9.8 Where the register stands (2026-12-12)

Every reader surface is listed: NIGHT and its chart (9.1, 9.1a), UPDATE (9.2), the pulse (9.3), Direction (9.4),
PAPER (9.5), SERVICE (9.6), /Analyze (9.7).

**Printed research claims and their verdicts on aligned data:**

| Claim | Surface | Verdict |
|---|---|---|
| 60% higher in 3 days; 90% above the floor | NIGHT, /Analyze | **holds** (60.1%, 89.5%) |
| The funds' week: 48 / 35 / 39 lower, typical 41; 23 / 30 / 19 at the level | NIGHT | **changed, corrected** (SP-D 120.1, 124); describes only |
| "since 2018" | NIGHT | **holds** after SP-D 126 |
| The pattern record; the flag 15 of 20 against 48 | chart, pulse | **changed, corrected**; the flag beats chance overall (1.3%), not since 2021 alone (17%) |
| The 20-day EMA touch, "the next month a little stronger" | the evening fallback's caption; the chart's mark | **holds against all days, no edge** against its own uptrend (9.1a) |
| Waiting for a dip: 3% came N in 100; waiting cost more in 12 of 13 years | Direction | **holds** (2.4) |
| A line this far away held 10 days N in 100 | Direction | **holds** (within 2 points) |
| After a 50-day break, the next month weaker by 1 to 6 points | Direction | **changed:** 1 to 3, none beyond chance |
| EMA 20/50 "bullish / bearish" | Direction | **no evidence** (the edge reversed out of sample) |
| Deep discount at the 85th percentile | UPDATE (and the parked push) | a rank, no outcome claim; moved by the stale morning readings (3d; the owner's drop decision) |

**Data lines with a basis or wording defect** (no research claim, but the number or its words mislead):
- NIGHT's NOW block: mixed basis, contradicting its own discount line on 14 of 70 nights (9.1).
- NIGHT's room line drops the cash (9.1).
- The chart's "now" is Daric's sell price (9.1).
- "(market, tgju)" carries two figures (9.3).
- UPDATE before 11:00 is on yesterday's dollar with no caveat (9.2).
- "a large move" means above the median (9.2).
- SERVICE's paused / working list and its three-platform rule against the decisions in force (9.6).
- /Analyze's close-to-close rates printed on an intraday base, and its failure message (9.7).

All of it was reported to the main session for the owner. Nothing in production was changed.

### 9.9 NIGHT's 3-day line against its record (2027-01-01; `rd_dm_three_day_record.py`)

Owner-approved recheck of "60% to close higher; 90% to close above X" and the funds' week line, on production's 52
`three_day` rows (49 resolved, 2026-11-10 to 12-28) and 23 `funds_week` rows (7 resolved weeks), against production's tgju
fetch on true dates refetched to 2026-12-31. Output `data/rd_dm/three_day_record.txt`, sha256 26fd6acf…1efa84. Research only:
no constant, claim or freeze touched.

- **The figures reproduce.** The rates are 59.6% higher and 90.0% above the floor on tgju's labels (2,317 bases). Production's fetch on true dates gives 60.1% and 89.5%.
- **The measurement matches closely enough.**
  - The history counts 3 tgju rows ahead, which spans 3 to 17 calendar days, because tgju has almost no Friday rows and few Saturday rows.
  - Measured the forecast's way (3 nights, Friday out) the rates are 59.0% and 91.4%. At 4 nights they are 60.2% and 89.4%.
  - On the record's dates, NOW's 21:00 base sits a median -0.04% from tgju's close. "Higher" on the two series agrees on 38 of 41 nights.
  - The record's 4-night rows did worse (5 of 21) than its 3-night rows (13 of 28). History shows no such gap, so this is sampling.
- **The record is unusual, not unprecedented.**
  - 18 of 49 higher. Every third night gives 6/17, 6/16 and 6/16, with P 0.035-0.058 at 60%.
  - Of 2,228 overlapping 49-base stretches since 2018, 3.3% had 18 or fewer higher. Such stretches came in 6 separate episodes: 2018-09, 2021-02, 2023-05, 2024-04, 2025-03 and 2026-04.
  - A block bootstrap (blocks of 10) puts P at 0.023.
- **The 60% is not steady, and it is mostly the dollar.**
  - By year the rate runs 48-64%; 2026 is 55%. 31% of rolling 250-base windows sit under 55%.
  - 18K closes higher 80.2% of the time when the dollar rose over the 3 nights, and 27.9% when it did not. In dollar terms 18K is higher 54.2% of the time.
  - By the trailing 20-base trend, the rate is 54.6% falling, 61.9% flat and 57.4% rising. The record's bases were falling (24) or flat (17), never rising.
  - By the last finished fund week's zone the rate is BUYERS 61.8%, CROWDED 56.0% and SELLERS 55.2%, with roughly 110-240 bases per zone once overlap is removed. The spread is about 2 standard errors: not enough to print.
- **The floor holds on average but is narrow in fast markets.**
  - 42 of 49 held. 31% of past 49-base stretches held 42 or fewer, so this is ordinary.
  - The 7 breaks are 3 episodes: 11-11, 11-17 to 18, and 12-09 to 12.
  - By the last 5 days' realized volatility over the calm sigma, the floor held 93.6%, 92.2%, 93.6%, 87.7% and 80.7% across the quintiles, calm to fast.
  - The record's moves, in units of sigma x root 3, have sd 1.50 against history's 1.38.
- **The funds' week line is consistent but too short to judge.** Taking the first row of each week: 4 of 7 closed lower (printed 46-48%) and 1 of 7 reached the level (printed 23-30%).
