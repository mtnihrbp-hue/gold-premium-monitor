# RD_ORDERFLOW: order flow, volume profile, the box's POC, AMD; and the 3-day line's chance

R&D only, on branch `rd-orderflow` (cut from `sp-de` at 432090c). Nothing here touches production. Read-only on Neon.
Asked by the main session on 2026-12-10 for the owner: can a delta volume profile of the gold funds, AMD and session
liquidity, the order-flow package (footprint, cumulative delta, Time and Sales, a liquidity heat map) or a POC line
beside the chart's box improve what the nightly message tells a reader? Track B was added the same day at the owner's
request: can the 3-day line's flat 60% be replaced by a chance that varies and is right?

**Registration.** Sections 1 to 4 (Track A) were committed before any outcome was computed. Section 5 (Track B) was
committed after them, also before any outcome. Results go in section 6 and below, after the runs. A rule changed after
registration is named there with its reason.

## 0. The data (phase 0, 2026-12-10, probed from this workstation in Iran)

| Idea | Free data | From | Reach | Resolution |
|---|---|---|---|---|
| The funds' trades (Time and Sales) | `Trade/GetTradeHistory/{ins}/{day}/{true,false}` | TSETMC, direct | every fund, 2017 on (Tala 2017-08-06: 50 trades) | each trade: second, price, volume. **No aggressor side** (`iSensVarP` empty) |
| The funds' book (heat map) | `BestLimits/{ins}/{day}` | TSETMC, direct | 2017 on | the top 5 levels only, every change, to the second (Ayyar 2026-12-09: 60,041 changes, 11.6 MB) |
| Who traded, inside the day | none in history | | | TSETMC keeps the individual / institutional split **daily only** (2017 on) |
| The same, recorded live | the phone's `tsetmc_live` rows | Neon | 36 sessions, 2026-10-18 to 12-09 (29 whole) | every 15 min, 12:00-18:15; cumulative individuals' and institutions' buy and sell volume and counts, price, volume, value; the NAV every 30 min from 11-07. 15,025 rows, 5.5 MB |
| 18K's volume | **none** | | | no platform and no tgju series carries volume |
| 18K's time at price | tgju's daily OHLC | tgju | 2013-07 on (high differs from low on 92% of days since 2018) | daily |
| World gold, volume | COMEX GC=F hourly | Yahoo, via Psiphon | 2024-07-21 on (730 days) | hourly bars with volume |
| World gold, sessions | XAU/USD one-minute candles | Dukascopy, via Psiphon | 2016 confirmed, fetched from 2014-07 | one minute, tick volume |

- A delta must be inferred. **Tick rule:** from the trades alone. **Quote rule:** each trade against the book at its
  second, ambiguous inside one second.
- The summarized trade form (consecutive fills of one order at one price and second merged) is a quarter of the full
  form's size: Ayyar 3 MB a day in 2026, 0.5-0.8 MB in 2022-24, under 0.1 MB before 2021.
- TSETMC's HTTP 500/502s are transient (they pass a second later). The latest session is not archived for a day or more.
- TSETMC's snapshot history (`GetClosingPriceHistory`), behind the October minute bars, returns one row for recent days
  (11-18, 12-09) and still serves older days. Minute bars from now on are built from trades.
- The book is five levels deep. **A liquidity heat map of the funds is five levels deep**, and none exists for 18K.

**Fetched for this study** (research/data/rd_of, git-ignored):
- `rd_of_fetch_trades.py`: every session of Ayyar (from 2018-06) and Tala (from 2017-06) to the latest archived day,
  summarized trades, signed by the tick rule and condensed per session: the day's OHLC, volume, value, buy, sell and
  unsigned volume; one-minute bars (close, volume, buy, sell); volume at price in 0.1% steps by side; the value of
  trades of 1B toman and more by side. Ayyar and Tala carry about three quarters of individuals' money in the funds.
- `rd_of_fetch_world.py`: Dukascopy XAU/USD condensed to 15-minute bars, 2014-07 on; Yahoo's GC=F hourly bars.
- A quote-rule sample (section 3, Q0): the full trades and the book on 40 sessions of each fund.

## 1. The decision to serve, and the bars

Does any measure tell us something about 18K's next 3 trading days, or the next fund week, beyond the record's base
rates?
- **3 days:** 60% closed higher; 90% closed above the floor of -1.11 x the calm daily volatility x root 3 (102.1, 111.2).
- **A closed fund week, by its ticket-size zone:** sellers lead, 46% closed lower and 25% reached the low edge, against
  38% and 21% for every week (100.3). On a week's third session the separation is gone (111.1).

A measure that does not beat these **describes only**, and is called that.

## 2. Common rules

**18K.** tgju's geram18 daily close, high and low (research/data/tgju_more.json, to 2026-10-29), rows as tgju carries
them (Thursdays included, 111.2). **The calm volatility** sigma_t: E-1b's daily forecast (calm_forecasts_b.json, X = ln
sigma), known at t, to 2026-10-29. Outcomes that need sigma end there.

**The outcomes:**
- **3 days:** c = the close 3 tgju rows after t. *Higher:* c > c_t. *Above the floor:* ln(c / c_t) > -1.11 sigma_t root 3.
- **The fund week:** Saturday to Wednesday with 3 or more sessions (15 of the 19 funds); the zone by the power rank
  against the 52 weeks before (26 at least): sellers lead under 40, buyers lead 40 to 80, crowded 80 and over (89ae9f5;
  rd_fund_week_classes.py; the seed, then Neon's `tsetmc` rows). *Closed:* from the close of the week's last session.
  *Partial:* from the close of its third session, the zone from its first three. Over the next 7 calendar days:
  *closed lower* (the last close on or before day + 7 is below c_0); *reached the low edge* (a close on or before day + 7
  at or below c_0 exp(-1.11 sigma root 3)). As rd_fund_line_third_session.py.

**Walk-forward.** Each test year 2018 to 2026 is fitted on the days (or weeks) whose outcome closed before 1 January of
that year. A test year with fewer than 100 training days (30 weeks) is skipped and named.

**The periods:** P1 2018-2020, P2 2021-2023, P3 2024-2026, as E-12 registered them (rd_forecast_e12.py). The brief
quoted 2017-19 / 2020-23 / 2024-26; E-12's own split is the one used, so the results compare with it.

**The models:**
- **M0:** the training days' base rate.
- **MX:** a logistic regression (L2, C = 1) on one measure: a ranked measure enters as rank / 100 - 0.5, a signal as
  -1 / 0 / +1.
- **For the week, nested:** MZ is the zone's training rate in each of its three cells (Laplace, +1 / +2); MZX is a
  logistic regression on the two zone dummies and the measure.

**The score:** the Brier score; skill = 1 - Brier(model) / Brier(reference), by period.

**The pass mark (E-12's rule, 100.4):** skill of +2% or more in 2 of the 3 periods.
- Daily: MX against M0.
- Weekly: MZX against MZ, which is "beyond the zone". MZ against M0 is reported too: the zone's own out-of-sample record.
- A pass in one period only is "describes only".
- A period with fewer than 150 test days (30 test weeks) is reported as thin.

**Robustness, reported, not deciding.** The partial rank correlation of the measure with the continuous move, after 18K's
own last 1, 5 and 20 days (and the fund's own day or week return for a fund measure), with luck from 1,000 circular
shifts (LESSONS_LEARNED 23).

## 3. Track A, registered

### H1. The POC of the box

- **The box:** `caluclator/patterns.ranges` on tgju closes, unchanged (8+ closes within 6%, entered after a move of 8%).
  **Its break:** `range_breaks` (the close after the range's last day, 0.5% beyond an edge); the flag counts as an up-break.
  18K 2014-01 to 2026-10.
- **Time at price (primary):** each box day's weight of 1 spread evenly over its tgju low..high in log price (a day with
  high = low, or none, as a point at its close), clipped to the box's closes' low..high, in 0.25% bins. **The POC:** the
  bin with the most weight (a tie goes to the bin nearer the box's middle), at its centre. **Variant (reported):** closes
  only, the same bins.
- **Depth:** f = the POC's distance from the broken edge over the box's height (0 at the broken edge, 1 at the far edge).
- **Within the 20 tgju rows after the break:**
  - *Return:* an up-break's low (a down-break's high) reaches the level.
  - *Hold:* of the returns, in the 5 rows from the first touch, no close more than 1% through the level.
- **Control (deciding):** the same rates for each break at another break's depth f (same direction), applied to its own
  box. Depths are permuted across breaks 2,000 times; luck = the share of permutations at or above the POC's rate. This
  keeps the distance the price must travel (LESSONS_LEARNED 20) and breaks the POC's link to its own box.
- **Control (reported):** 200 uniform levels inside the same box.
- **The halves:** breaks before 2021 and from 2021.
- **Pass, "separates":** for return or hold, the POC's rate is 10 points or more above the permuted control, luck 2.5% or
  less (two primary rules), and 5 points or more above it in each half.

### H2. The funds' delta and their volume POC

Ayyar and Tala, from the tick-signed trades.
- **Delta share:** (buy value - sell value) / (buy + sell value) over both funds, value = volume x the fund's day VWAP,
  unsigned volume left out. *Daily:* the day's, ranked in the trailing 250 sessions (100 at least). *Weekly:* the week's
  sessions (closed: all of them; partial: the first three), ranked in the 52 weeks before (26 at least).
- **POC gap:** each fund's close against the POC of its last 20 sessions' volume at price (`ladder`, 0.1% steps),
  ln(close / POC). The two funds' gaps are value-weighted, then ranked as above.
- **Tested:**
  - daily, each measure: 3 days higher and above the floor, against M0;
  - weekly, each measure, closed and partial weeks apart: closed lower and reached the low edge, MZX against MZ.
- **Rules:** 2 measures x (2 daily + 2 closed + 2 partial) = 12.

**Q0, the tick rule checked against the quote rule.** On 40 sessions of each fund, every 50th session from 2019, the full
trades and the book are fetched.
- **The quote rule:** a trade at or above the best ask is a buy, at or below the best bid a sell, inside them the tick
  rule; the book as it stood at its last change before the trade's second. Sensitivity: the same second included.
- **Reported:** the share of volume both rules sign alike; the correlation of their daily delta shares; the summarized
  form's tick-rule delta against the full form's.
- If the daily delta shares correlate under 0.7, the tick-rule delta is a weak stand-in, and H2 and H4 say so.

**Proxy (reported only if it tracks).** The close location value x volume over all 19 funds' daily bars, 2017 on. If its
weekly delta share correlates 0.8 or more with the tick-rule delta where both exist, H2's weekly test is repeated on it,
reported, not deciding.

### H3. AMD and session liquidity on world gold

Dukascopy XAU/USD, 15-minute bars, 2014-07 to the latest day. Sessions in fixed UTC, not adjusted for summer time:
- Asia 00:00-07:00;
- London 07:00-13:00;
- New York 13:00-20:00.

**The sweep:**
- *Up:* London's high above Asia's high, and London's last price back below Asia's high.
- *Down:* London's low under Asia's low, and its last price back above it.
- A day that swept both is left out.

**AMD reads a sweep up as New York down, and a sweep down as New York up.** New York's move is its last price against
London's last price.

**H3a, New York's direction:**
- the hit rate of the predicted direction, against the share of every day (same half) moving that way;
- luck from 2,000 circular shifts of the signal over days;
- halves: 2014-07 to 2019 and 2020 on.
- **Pass:** 5 points or more above the baseline, luck 5% or less, and 3 points or more in each half.
- Also reported: how often the sweep happens against the same days with their 15-minute moves shuffled (20 shuffles).

**H3b, 18K's next Iranian day.** The signal of UTC day D (known at 16:30 Tehran) against:
- 18K's next tgju row, up;
- 3 days higher;
- 3 days above the floor;

each from D's tgju close. Scored by the Brier rule (MX of the signal against M0).

**Rules:** 1 + 3 = 4.

### H4. Footprint, Time and Sales, heat map

On the funds (18K has no tape and no book).
- **H4a, absorption at the extreme (footprint):**
  - +1 when the bins within 0.2% of the day's low carry 5% or more of the day's volume, their delta share is -0.3 or
    lower (sellers hit them), and the fund closes in the top half of its range: selling absorbed.
  - -1 for the mirror at the high.
  - The sign of Ayyar's and Tala's sum is the day's signal.
- **H4b, delta divergence:**
  - -1 when the fund closed up on the day with a negative delta share; +1 for the mirror.
  - The sign of the two funds' sum is the signal.
- **H4c, big prints (Time and Sales):** the tick-signed net value of trades of 1B toman and more, as a share of the
  value both funds traded. Ranked like the delta: daily and weekly (closed and partial).
- **Tested:**
  - H4a and H4b: 3 days higher and above the floor, against M0.
  - H4c: as H2 (daily against M0; weekly MZX against MZ).
- **H4d, the heat map, is not tested.**
  - TSETMC keeps five levels.
  - The top of the book's information, its imbalance, was measured on all 696 sessions in October and describes only
    (+0.07, luck 10%; section 24).
  - Its walls deeper than five levels do not exist in any free history.
  - Recorded as "not testable with free data". Collectable forward by the phone at about 12 MB a session for Ayyar,
    and none of it is 18K's.
- **Rules:** H4a 2, H4b 2, H4c 6 = 10.

### Re-tests of October's results, out of sample

Each on data the October runs did not see.

**R24, the funds' close against their 20-day volume POC (section 24).**
- **October:** Ayyar +0.16 (luck 8%), Tala +0.29 (luck 0%) at 20 days; Tala +0.19 at 5 days. From minute bars,
  2023-10 to 2026-10-04.
- **Re-run:** rd_fund_intraday.py's `value_area` (0.25% bins, 70%) on minute bars rebuilt from the trades. The same
  partial correlation (after 18K's last 1, 5 and 20 days and the fund's day), luck from 1,000 circular shifts.
- **The unseen span:** 2018-01 to 2023-09 and 2026-10-05 to the data's end.
- **Verdict per fund at 20 days:**
  - *replicates:* the October sign, luck 5% or less;
  - *weakens:* the October sign, luck over 5%;
  - *fails:* the other sign.
- 5 days reported.
- **Checked first:** the rebuilt gap against October's on the overlap (correlation reported).

**R11, the value area's edges as support and resistance (section 11).**
- **October:** the value area low held as support and as resistance 6 to 18 points more often than a level with no
  history. 2019-06 to 2026-10, all funds' value over 18K's daily range, 120 days, 1% bins.
- **Re-run:** rd_volume_profile.py's rules unchanged, on 2017-12 to 2019-05, the span it did not use.
- **Replicates:** the edge is +5 points or more, for support and for resistance (2 rules).

**R25, AMD and sweeps in the funds' sessions (section 25).**
- **October:** AMD on 1.3% / 2.3% of days against 9.9% / 9.6% shuffled; continuation 42% / 42% against 53% / 55%;
  sweeps of yesterday's high or low at the shuffled rate, 12.6%.
- **Re-run:** rd_amd.py's rules unchanged (sessions with 90 or more minutes) on minute bars rebuilt from trades,
  2018-01 to 2023-09 and 2026-10-05 on.
- **Replicates:**
  - AMD at half the shuffled rate or less;
  - continuation 5 points or more under shuffled;
  - sweeps within 2 points of shuffled.
- 3 claims x 2 funds = 6 rules.

## 4. The count of rules

- **Track A, deciding:**
  - H1 2, H2 12, H3 4, H4 10, R24 2, R11 2, R25 6: **38**;
  - reported, not deciding: H1's variant and uniform control, robustness correlations, the proxy, 5-day R24.
- **October's three sections, already tried:** about 167.
  - §11: 4 levels x 2 sides x 2 spans = 16.
  - §24: 11 measures x 6 targets x 2 funds = 132; the book 3; the platforms' next hour 1; big tickets 1.
  - §25: 5 day types x 2 funds + 2 sweeps x 2 funds = 14.
- **The record's own count before them:** 115 at section 78, then E-11 and E-12's models.
- **What chance alone would do:** with 38 rules, about two pass marks would be met by chance if none held. A pass is a
  candidate for the forward test, not a result for a message.

## 5. Track B: the 3-day line's chance (registered after Track A, before any outcome)

**The question (the owner, through the main session).**
- The nightly 3-day line printed "58% to close higher" by the funds' zone. A month of it saw 38% (113.5).
- From 12-10 it prints the record's flat 60%, with a note that the chances are past rates.
- Can a chance that really varies, and is right, be found?

**What the record already says:**
- Five families of model did not beat the base rate for a rise at 3 and 6 days (E-12, 100.4).
- Volatility can be forecast: the floor held 90.3% out of sample (111.2).
- The ranking of a 10% fall within 40 days can be forecast: R3's AUC is 0.71-0.76 from 2020, its probabilities
  uncalibrated (E-5, 77.3).

The rules of section 2 apply: outcomes, walk-forward by year 2018-2026, E-12's periods, M0, Brier skill.

### B1. The chance of a higher close, from new inputs

**The horizons:**
- 3 tgju rows: *higher*.
- The next fund week: from a closed week's last close, 7 days, *higher* (the last close on or before day + 7 above c_0).

**The inputs, each known at t:**
- *New to the record's direction models* (E-12's D1 used 14 others):
  - b1, the dollar's acceleration: E-4's anchor 3 (the dollar's last 250 days against its 750-day pace,
    rd_engine_drift.py);
  - b2, the latest closed fund week's zone, as two dummies. For the weekly horizon it is the week's own zone;
  - b3, any Track A daily measure that passes section 2's rule, in its daily form.
- *Already inside D1, re-tested alone, and named so:*
  - b4, Tether's premium over the dollar, ln(Tether / dollar), tgju;
  - b5, the depth of the discount: tgju's 18K against the world price, the panel's `gap`, from 2013. WallGold's discount
    since 08-04 is too short for a walk-forward test, so this is the longer series that exists.
- b6: all of b1, b2, b4, b5 and any b3 together.

**The model:** a logistic regression (L2, C = 1) on each input alone, and on b6. Inputs are standardised on the training
days; a missing input is 0.

**The test:** E-12's rule, a Brier skill of +2% or more against M0 in 2 of 3 periods, at each horizon apart.
- A figure for the 3-day line needs the 3-day pass.
- A figure for the funds' line needs the weekly pass.

**Reliability:** the stated chance in deciles over every test day, 2018-2026. For each decile: the mean stated, the
share seen, the days.

**Rules:** 5 or 6 models x 2 horizons, at most 12.

### B2. R3 calibrated: the chance of a 10% fall within 40 days

**R3:** E-5's walk-forward probability (rd_fall_risk.py, research/data/fall_risk.json, 2018-01 to 2026-10-29).

**The target:** E-5's own: 18K's lowest close in the 40 tgju rows after t + 1 is 10% or more below t + 1's close. It is
recomputed from tgju closes and checked against E-5's base rates (15%, 16%, 13%).

**Calibration:** fitted each test year on the earlier years' (R3, outcome) pairs, whose outcome closed before the year
(purged by 41 rows):
- Platt: a logistic regression of the outcome on logit(R3);
- isotonic: a monotone fit, clipped to 0.5%-99.5%.

The test years are 2019-2026: 2018 has no earlier out-of-sample pairs. So P1 is 2019-2020.

**Scored by period:** raw, Platt and isotonic R3, each with:
- the Brier skill against M0;
- the AUC;
- the reliability in bands 0-5%, 5-10%, 10-20%, 20-30%, 30-50% and 50% and up: the mean stated, the share seen and
  the days.

**Independent cases behind each band:**
- the separate fall episodes (a run of consecutive days with a fall ahead counts once);
- days / 40.

**The test:**
- E-5's: a Brier skill of +5% or more in 2 of 3 periods.
- **For a reader's line:** in P2 and P3 together, every band with 100 days or more within 5 points of what was seen.

**The forward record:** R3's daily line has been on `forward-ledger` since 11-03. Its first outcomes resolve 40 trading
days later, about 2027-01, so none has resolved. Stated as such.

**Rules:** 2 (Platt, isotonic); raw R3 is reported.

### B3. A conditional table with enough cases

**The cells:**
- the calm forecast's tercile (sigma_t);
- whether the dollar rose over its last 5 tgju rows;
- each alone, and the 6 cells crossed.

**Descriptive** (2018 to 2026-10, terciles cut on the whole span), for each cell:
- 3-day higher;
- above the floor;
- the days, and a Wilson 95% interval on an effective n of days / 3, since 3-day windows overlap.

Only cells with 150 days or more are shown.

**Walk-forward:** the terciles' cut points and the 6 cells' rates fitted each year on earlier years, scored by
section 2's rule.

**Rules:** 2 (higher, above the floor).

### The deliverable

A figure replaces the flat 60% only if three things hold:
1. It passes B1's 3-day rule, or B3's walk-forward.
2. Every decile (cell) with 100 days or more is within 5 points of what was seen, 2018-2026.
3. Its stated chances span 10 points or more, so it actually varies.

If none does, say so plainly, and name the most useful honest figure a reader can check in 3 days (the floor, the size
of the move, the fall risk) with its record.

**The count, Track B:** at most 16 deciding rules (B1 12, B2 2, B3 2). With Track A's 38, that is 54 in this study.

## 6. Results (after the runs; in progress)

**Deviations, named:**
- **The periods.** The brief quoted 2017-19 / 2020-23 / 2024-26 for E-12's rule. E-12 registered P1 2018-2020,
  P2 2021-2023, P3 2024-2026 (rd_forecast_e12.py), and those are used. The main session agreed.
- **H3's data source, changed before any H3 result was recorded.**
  - Dukascopy rate-limited Psiphon's exit (HTTP 429), then timed out on every request, after 700 days (2014-07 to
    2016-09).
  - H3 therefore takes its whole span from one feed: HistData.com's free XAU/USD one-minute bid bars
    (`rd_of_fetch_histdata.py`). HistData's times are EST without daylight saving, moved to UTC. It carries no volume;
    H3 needs prices only.
  - Dukascopy's 700 days are kept only to check the overlap.
  - **Disclosed:** a code dry run on those 700 Dukascopy days, made to catch errors, printed H3a's figures for 2014-07
    to 2016-09. The source changed because the feed failed, not because of those figures. The registered rules are
    unchanged.
  - **A clock defect, found by the registered cross-check and fixed before the verdict.**
    - The first HistData fetch took its times as fixed EST, as its documentation says. In fact they follow New York's
      daylight saving.
    - Against Dukascopy (UTC), every summer bar was an hour off: a $1.07 median gap in the 15-minute closes, $0.03 after
      the hour. Winter bars matched to $0.03.
    - The H3 run on that data (all describes only) was seen. Its file is kept as `h3_wrongclock.txt`.
    - The fetch was redone with New York's rule (`ny_to_utc`), and H3 re-run with the rules unchanged.

**The shared parts reproduce the record:**
- 2,341 days from 2018: 59.7% higher in 3 days, 90.0% above the floor;
- the zones' closed weeks: 135 / 125 / 60, at 46% / 28% / 42% closed lower and 25% / 14% / 23% to the low edge;
- every week (320): 38% / 21%.

### 6.1 H1, the box's POC: describes only (`rd_of_h1_box_poc.py`)

82 breaks, 2014-04 to 2026-09 (59 up, 23 down). The POC sits at a median 0.43 of the box from the broken edge.

| Within 20 rows of the break | POC | Another break's POC depth (permuted) | Luck | Uniform in the box |
|---|---|---|---|---|
| returned to the level | 50% | 44% | 1.3% | 43% |
| held there 5 rows (of the returns) | 54% (41) | 50% | 30% | 65% |

- **Halves:** return +8 / +5 points, hold +4 / +6.
- **Against the bar:** the return edge is +6 points against the +10 registered. Its luck is small, but it is under the
  bar. The POC does not hold the price better than other levels: uniform levels in the box held 65%.
- **The closes-only variant:** +3 / -1 points.
- **A POC line beside the box** would show where the price spent its time. It would not show where it will stop.

### 6.2 R11, section 11's value-area edges: not testable out of sample (`rd_of_r11_value_area.py`)

- **The unseen span** (2017-12 to 2019-05, 388 days) holds no day with 18K within 2% of the value-area low: 18K rose
  without pause. So no out-of-sample test exists.
- **The same code on October's first span** reproduces it: value-area low +5 / +5 pp against October's +6 / +7. The
  funds' file was refreshed on 10-18.
- **October's "modest edge" rests on in-sample data only.**

### 6.3 Track B (`rd_of_b_three_day.py`, first run; b3 waits on Track A)

**B1, 3 days higher, Brier skill against M0 by period:**

| Input | P1 | P2 | P3 | Verdict |
|---|---|---|---|---|
| b1 the dollar's acceleration | -10.8% | -0.2% | +0.1% | describes only |
| b2 the closed week's zone | -1.2% | +0.3% | -0.6% | describes only |
| b4 Tether's premium (in D1) | - | +0.1% | +0.0% | describes only |
| b5 the discount depth, gap (in D1) | -6.8% | +0.4% | -0.1% | describes only |
| b6 all together | -19.5% | -0.9% | -0.8% | describes only |

- **The deciles do not order.** The dollar's acceleration's lowest decile stated 33% and saw 63%. b6's stated 19% and
  saw 57%.

**B1, the next fund week higher (339 closed weeks, base 62%):**
- **The week's zone passes the rule:** P1 +7.9% (43 weeks), P2 +3.4% (95), but P3 -2.1% (136, the latest and largest).
  It separated in 2019-2023 and not since.
- The other inputs describe only.

**B2, R3** (the risk of a 10% fall within 40 days; test years 2019-2026; base rates 15% / 16% / 13%, as E-5):

| | P1 | P2 | P3 | E-5's test |
|---|---|---|---|---|
| raw R3 | +13.3%, AUC 0.76 | -5.3%, 0.66 | +10.7%, 0.76 | passes (2 of 3) |
| Platt | +5.1%, 0.24 | +0.4%, 0.50 | -2.6%, 0.46 | fails |
| isotonic | +16.4%, 0.71 | +3.8%, 0.55 | -19.2%, 0.63 | fails |

- **Separate fall episodes behind the periods:** 5, 15, 10.
- **Calibrating on the earlier years fails.** Platt inverts the ranking, because in 2018-2019 R3's relation ran the other
  way. Isotonic overstates the top band.
- **Raw R3 understates every band** in 2021-2026. Stated / seen, with days and separate episodes:

| Band | Stated / seen | Days | Separate episodes |
|---|---|---|---|
| 0-5% | 3% / 9% | 897 | 13 |
| 5-10% | 7% / 16% | 425 | 11 |
| 10-20% | 13% / 16% | 189 | 8 |
| 20-30% | 25% / 36% | 61 | 3 |
| 30-50% | 36% / 48% | 29 | 2 |

- **The reader's bar is not met by any form.** "Chance of a 10% fall within 40 days: X%" cannot be printed as a
  calibrated figure.
- **The ranking is real.** Its size rests on a handful of separate falls.
- **The forward record** (forward-ledger since 11-03) has no resolved outcome before about 2027-01.

**B3, the calm tercile x the dollar's last 5 rows** (2,272 days from 2018; 95% intervals on days / 3):
- **Every cell's interval contains 60% and 90%.**
  - Higher: 52.3% (volatile, dollar not up; 302 days) to 63.9% (middle, dollar up; 465).
  - Above the floor: 86.4% to 92.5%.
- **The walk-forward table:**
  - higher: -1.5% / +0.1% / -0.1%;
  - above the floor: -0.8% / -0.9% / -0.5%.
  - Describes only.

### 6.4 H3, AMD and session liquidity on world gold: describes only (`rd_of_h3_sessions.py`)

**The clock first** (the two feeds on their 578 common days, 2014-07 to 2016-09, after the fix of 6.0):
- the median gap of their 15-minute closes is $0.03 on summer days (EDT, 397) and $0.03 on winter days (EST, 181);
- the sessions' highs, lows and last prices are $0.03-0.05 apart;
- the same sweep signal on 99% of days, summer and winter;
- New York's move correlates +1.000.

**How often London sweeps Asia's range:** 35.9% of days, against 35.1% in the same days with their 15-minute moves
shuffled. At chance, as section 25 found for the funds' sessions.

**H3a, New York's direction after a sweep** (3,127 days, 2014-07 to 2026-11-13; 639 sweeps of Asia's high, 624 of its
low, 205 of both left out):

| | AMD's direction came | Any day the same way | Edge | Luck |
|---|---|---|---|---|
| every year | 48.1% of 1,263 | 50.0% | -1.9 pts | 91% |
| 2014-07 to 2019 | 48.8% of 555 | 50.0% | -1.2 pts | |
| 2020 on | 47.6% of 708 | 50.0% | -2.4 pts | |
| **2017 on, unseen before the run** (reported) | 47.9% of 1,011 | 50.0% | -2.1 pts | 91% |

- **By year** (hit rate, any day 50%): 57, 44, 51, 48, 48, 50, 39, 54, 48, 41, 53, 55, 39 from 2014 to 2026.
- **AMD's reading is, if anything, backwards:** after a sweep of Asia's high, New York rose 52.6% of the time
  (any day 50.3%).
- **Verdict: describes only.**

**H3b, 18K after the sweep** (2,059 tgju rows with a session reading, 872 with a sweep; skill against M0):

| | P1 | P2 | P3 | After a sweep of the low / of the high / every row |
|---|---|---|---|---|
| next row up | +0.1% | -0.2% | +0.4% | 50% / 55% / 51% |
| 3 days higher | -0.4% | -0.1% | +0.1% | 55% / 59% / 57% |
| 3 days above the floor | +0.0% | +0.1% | -0.2% | 88% / 91% / 89% |

- **Verdict: describes only.** The scored periods begin in 2018: none of their figures was seen before the run.

**What it means for a reader:** London's sweep of the Asian range, and AMD's reading of it, tell nothing about New
York's direction, and nothing about 18K's next day or 3 days. World gold's sessions belong in no line of the message.

### 6.5 The trade record: defects found, and the analysis on hold (2026-12-10)

**The owner:** "we want accuracy. the whole system stands on accuracy ... accuracy accuracy accuracy."
- The analysis waits.
- Every session of Ayyar and Tala is fetched in full, the trade list and the book, raw (gzip), and verified against
  TSETMC's own daily figures (`rd_of_fetch_raw.py`, `rd_of_verify_raw.py`).

**What the checks found:**
1. **TSETMC sometimes serves another instrument's list under a fund's address.**
   - On the 159-session sample, 10 trade lists held trades from 09:00-12:30, outside the funds' 12:00-18:00 session,
     with volumes far from the fund's.
   - The same foreign list came back for different requests: Tala 2025-01-26 and Ayyar 2026-10-24 both held
     34,434,978 units in 10,714 trades.
   - A repeat request returned the right list, matching TSETMC's daily volume and trade count exactly.
2. **Rows duplicated, occasionally a few missing.**
   - 2020-05-27: every row twice.
   - 2026-05-25: 18 of 112,436 trades missing.
   - De-duplicated by trade number, the volume matches exactly.
3. **The summarized form (`/true`) is not a complete record.** Its volume is 40-70% short of TSETMC's daily volume on
   nearly every session.
   - Everything computed from it is withdrawn: Q0's "summarized tick" column and the H2 / H4 / R24 / R25 dry runs.
   - Q0's comparison of the tick and quote rules is redone on verified files.

**The rule now:** a file is kept only if it passes.
- **Trades:** cancelled trades out, de-duplicated by trade number, exactly TSETMC's daily volume and trade count.
- **Book:** 90% or more of the verified trades' volume at its best bid or ask then standing. Verified sample days:
  96.3-99.9%.
- Failing files are kept as `.badN` evidence and fetched again.

**Not affected:**
- **H1, R11, H3 and Track B** used tgju, the seed, the calm forecasts and world gold, not the trade files.
- **Production's closed-day flow rows** (source `tsetmc`, the nightly funds block) carry the answer's own `insCode`.
  The main session checked them: 953 of 953 match the fund requested.
- **The phone's `tsetmc_live` rows** (15,025) carry no `insCode` and cannot be checked that way. Before they are
  analysed, each day's last live volume is to be checked against that day's closed figures.

*H2, H4, R24, R25 and Q0 run later, on the verified record (research/data/rd_of/RESUME.md).*

### 6.6 Before any H2 or H4 result: three changes, named (2026-12-11)

Written and pushed before any H2, H4, R24 or R25 figure on the verified record exists. The registered rules of section 3
are otherwise unchanged.

**1. tgju's Iranian daily rows are dated a day early until 2025-08 (a data finding; `rd_dm_tgju_dates.py`).**
- **What:** in tgju's daily series for 18K, the dollar, the coins, the mesghal and the half and quarter coins, every
  row from the first through the row labelled 2025-08-06 holds the next day's data. Correct from 2025-08-09. Tether is
  shifted through 2025-08-08, a row that repeats 08-09's close and is dropped. tgju's world gold (`ons`) is dated
  correctly.
- **Checked against** independent, correctly dated series: TSETMC's fund closes, exchange Tether (Wallex, Ramzinex,
  Tabdeal) and HistData's world gold. Each matches tgju only after the shift.
- **The corrected copy** (`research/data/rd_dm/tgju_more_corrected.json`, tgju's label kept as `date_tgju`):
  - +1 day through the last shifted label;
  - before 2023-10-21, Thursday-labelled rows with high = low = close are fillers and are dropped;
  - 18K: 3,542 rows become 3,361 (181 dropped, 2,996 re-dated).
- **Residual uncertainty:** 24% of the shifted rows sit before a gap in the labels, mostly Wednesday rows, so their
  true day may be a Thursday or a Saturday close.
- **Production is not affected:** its own tgju candles since 2026-08 are aligned (0.92 against its readings on the
  same day).
- **From here on, every outcome is on the corrected dates** (`RD_TGJU_DATES=corrected`; `rd_of_common.g18()` loads the
  corrected copy).
- **What it moved in results already recorded:**
  - **The 3-day line stands:** higher 59.6% → 60.1%, above the floor 90.0% → 89.5%, the out-of-sample floor held
    90.3% → 90.7% (`rd_dm_recheck_three_day.py`).
  - **Track B (6.3) re-run on a re-dated panel** (`rd_dm_panel_corrected.py`): **the week's zone no longer passes**,
    -19.7% / +1.2% / -0.8% (was +7.9% / +3.4% / -2.1%). The 3-day inputs still describe only. Raw R3 still passes,
    +14.1% / -7.3% / +10.7%. B3: every day 59.9% / 89.5%.
  - **The funds' line (`SP_D_HANDOFF.md` 100.3, 111.1):** its rates moved by up to 7.2 points (buyers lead, closed
    lower: 28.0% → 35.2%; `rd_dm_recheck_funds.py`). The owner decides on that change through the main session.
  - **H3 (6.4) and H1 (6.1)** used tgju's labels for 18K's outcomes. H3 is re-run on the corrected dates next (6.7);
    H1 after it.

**2. The quote rule replaces the tick rule (a method change).**
- **Registered:** H2 and H4 signed trades by the tick rule on TSETMC's summarized trade list, and Q0 checked that rule
  against the quote rule on 80 sessions.
- **Changed because** the summarized list is not a complete record (6.5: 40-70% of the daily volume missing), and at
  the owner's demand for accuracy. Every session is now fetched in full with its book and verified.
- **The rule now:** a trade at or above the best ask is a buy, at or below the best bid a sell, inside them the tick
  rule. The book is the one standing at the end of the last second before the trade's second. The share of volume whose
  book changed within the trade's own second is measured and reported.
- **Q0 becomes a report on the full record:** the share of volume both rules sign alike, and the correlation of their
  daily delta shares, by session. Its 0.7 bar still decides whether the tick rule could have stood in.
- **Disclosed:** dry runs of H2, H4, R24 and R25 on the summarized list printed figures before this change. They were
  withdrawn (6.5). The change follows from the list's incompleteness, not from those figures.

**3. A reporting addition: each order-flow measure also scored against M0.**
- **Why:** on corrected dates the week's zone alone no longer passes (item 1). "Beyond the zone" (MZX against MZ) then
  compares a measure with a reference that does not beat the base rate itself.
- **Added:** for every weekly test of H2 and H4c (closed and partial), MX, a logistic regression on the measure alone
  (section 2's MX), scored against M0 by period, beside MZX against MZ and MZ against M0. The daily tests and H4a / H4b
  are already scored against M0 and are unchanged.
- **Deciding:** the registered verdict stays MZX against MZ for the weekly tests, by E-12's rule. MX against M0 is
  reported with the same rule applied and named as the addition. Neither rule is chosen after the results.
- **Rule count unchanged** (section 4); the additions are reported, not counted.

**The verified record (`research/data/rd_of/DOWNLOADS_DONE`, 2026-12-11 01:04, after 3 rounds):**

| Fund, kind | Expected | Saved and checked | Missing | Failing | On disk |
|---|---|---|---|---|---|
| Ayyar trades | 2,001 (2018-06-09 to 2026-12-09) | 1,983 | 16 | 2 | 297 MB |
| Ayyar book | 2,001 | 1,978 (17 on the thin-day branch) | 20 | 3 | 441 MB |
| Tala trades | 2,229 (2017-06-10 to 2026-12-09) | 2,214 | 13 | 2 | 115 MB |
| Tala book | 2,229 | 2,210 (9 on the thin-day branch) | 17 | 2 | 308 MB |

- **Empty answers in both funds:** 7 sessions from 2020-03-24 to 2020-05-26 (HTTP 200, no rows), probably the COVID
  closures, to be checked against TSETMC's daily list; the books of 2020-06-13 to 06-15.
- **Failing:** small mismatches with TSETMC's daily volume (for example Ayyar 2025-01-11, 50.92M against 51.09M) and
  HTTP 500s that persisted over 3 rounds.
- **The analysis uses a session only when both its trades and its book passed** (`verified.json`), about 99% of the
  expected sessions. `rd_of_condense_raw.py` is restricted to those before it runs.

### 6.7 H3 and H1 on corrected tgju dates (2026-12-11): both still describe only

Run with `RD_TGJU_DATES=corrected`, the rules unchanged. Outputs: `research/data/rd_dm/h3_corrected.txt`,
`h1_corrected.txt` (the first runs stay in `research/data/rd_of/`).

**H3 (6.4).**
- H3a reads world gold only, so it is unchanged, line for line.
- **H3b joins more rows:** 2,328 tgju rows with a session reading (was 2,059), 949 with a sweep (was 872). tgju's
  re-dated rows now fall on world gold's trading days.

| H3b, skill against M0 | P1 | P2 | P3 | Verdict |
|---|---|---|---|---|
| next row up | +0.0% (589) | -0.1% (530) | +0.1% (535) | describes only |
| 3 days higher | +0.0% (589) | -0.1% (530) | +0.2% (533) | describes only |
| 3 days above the floor | +0.0% (589) | +0.0% (466) | -0.3% (533) | describes only |

- After a sweep of the low / of the high / every row: next row 52% / 55% / 55%; 3 days higher 56% / 61% / 58%; above
  the floor 87% / 91% / 89%.

**H1 (6.1).**
- H1 uses 18K alone, so re-dating cannot move it. The change comes from the 181 filler rows dropped (high = low = close
  on Thursday labels before 2023-10-21), which entered the boxes and the time at price.
- 85 boxes broken (was 83); the primary measure 84 breaks (was 82).
- **The primary return edge shrinks:** POC 46% against permuted 44%, **+3 points, luck 19.8%** (was +6, luck 1.3%);
  halves +2 / +3. Hold: -1 point, luck 56.8% (was +4, 30.3%).
- The closes-only variant: return +3, luck 13.0%; hold +4, luck 30.0%.
- **Verdict unchanged:** describes only. The weak return edge first recorded rested partly on the filler rows.

### 6.8 The pulse's pattern record on the cleaned series (2026-12-11; `rd_dm_pattern_record.py`)

Production prints `caluclator/patterns.RECORD` (SP-D 37.4): the flag's "14 of 19 past flags got there within 2 months;
from any day 45 in 100" in the pulse and the 21:00 report, and `shown` (rate above control) / `rated` (+15 points)
decide what is marked and captioned.

**The input.** 37.4 built its series with production's own collector (`collector.tgju.fetch_daily_candles("geram18")`
from the start, INVALID out, first copy of a date, days before 2026-10-16). Fetched again the same way:
- **production's fetch equals `tgju_history.json` on all 3,518 common labels**, and differs from `tgju_more.json` on
  the same 291 closes (median 0.29%). 37.4 was already on the fetch that matches production.
- **OLD** = that series, cut before 2026-10-16: **every printed count is reproduced exactly** (two controls differ by
  one point in rounding: falling wedge 40 against 39, rising wedge 7 against 8).
- **CLEANED** = the same fetch, the 181 filler rows out and the true dates (`rd_dm_tgju_dates.corrected`), the same cut.
  Rules unchanged.

| Pattern (printed in production) | Printed | OLD | CLEANED | Lift old → cleaned | Gate change |
|---|---|---|---|---|---|
| **flag** | 14 / 19, 45 | 14 / 19, 45 | **15 / 20, 48** | +28.2 → +26.9 | none: still rated |
| range breakout | 30 / 39, 70 | 30 / 39, 70 | 29 / 39, 71 | +7.3 → +3.3 | none |
| range breakdown | 12 / 22, 44 | 12 / 22, 44 | 13 / 24, 44 | +10.9 → +9.8 | none |
| double bottom | 19 / 24, 69 | 19 / 24, 69 | 19 / 24, 69 | +10.3 → +9.7 | none |
| double top | 3 / 12, 33 | 3 / 12, 33 | 2 / 11, 33 | -8.1 → -15.3 | none |
| falling wedge | 4 / 17, 39 | 4 / 17, 40 | 4 / 16, 39 | -16.3 → -14.0 | none |
| **rising wedge** | 2 / 41, 8 | 2 / 41, 7 | **3 / 37, 7** | -2.6 → **+0.6** | **`shown` flips to marked** |

- The flag by era: 6 / 7 against 35 → 6 / 8 against 35 (2014-2020); 8 / 12 against 51 → 9 / 12 against 57 (2021-2026).
- **The flag's printed line would read "15 of 20 ... from any day 48 in 100".** Its lift stays far over the +15 bar.
- **The rising wedge crosses zero** on one more reach in 37 (+0.6 points): on the cleaned record it would be marked on
  the chart, against the owner's note of 2026-10-17 that the wedges did worse. One case either way; the owner decides.
- The unprinted patterns (triangles, head and shoulders, triple tops and bottoms) move by one case at most.

**The two tgju fetches, an open accuracy question.** `tgju_more.json`, on which `tgju_more_corrected.json` and every
corrected-date result so far (6.6, 6.7) rest, differs from production's fetch on 291 18K closes (2013-2025).
- Against the mesghal and the coin, tgju_more is closer on 225 and 200 of 291, but both come from tgju_more's own
  fetch, so that is not independent.
- Against TSETMC's fund closes, independent: 265 of the 291 fall on days with no fund session; on the rest the vote
  splits (Tala 15 / 11, Ayyar 15 / 9 for tgju_more) with similar gaps. Not decided.
- 27 of the 291 equal tgju_more's close on a neighbouring label.

### 6.9 One 18K series for all research: production's fetch (2026-12-11; a change of base series, named)

**The decision** (the main session, 2026-12-11, on 6.8's open question): research's 18K is production's own tgju
fetch, on true dates with the fillers dropped. It is the series production reads, so research and production measure
the same thing (CLAUDE.md's "one definition"). The dollar is read by production through the same collector and is
taken the same way.
- **Built by `rd_dm_prod_series.py`:** production's fetch of `geram18` and `price_dollar_rl` (37.4's construction),
  corrected by `rd_dm_tgju_dates.corrected`. 18K: 3,578 rows → 3,397 (181 fillers out), to 2026-12-10. Dollar: 4,026 →
  3,826 (200 out).
- **`RD_TGJU_DATES=prod`** loads it (`rd_of_common`; `prod18` keeps tgju_more's dollar, to attribute a move);
  `RD_TGJU_UNTIL` cuts the span. Every result from here on is on `prod`.
- **tgju's revisions kept** (`research/data/rd_dm/tgju_revisions.json`, to RD_DATA_MAP): the labels where
  `tgju_more.json`'s close differs from production's, 18K 291, the dollar 297.

**Re-run on it, each on the original study's span, three bases side by side:** tgju's labels as printed / tgju_more
corrected (6.6) / production corrected.

**The funds' line** (`SP_D_HANDOFF.md` 100.3, 111.1; `rd_dm_recheck_funds.py`), closed lower and the low edge, in %:

| Week, zone | n | Closed lower | Low edge |
|---|---|---|---|
| whole week, sellers lead | 135 / 135 / 135 | 45.9 / 47.4 / **48.1** | 25.2 / 23.7 / **23.0** |
| whole week, buyers lead | 125 / 125 / 125 | 28.0 / 35.2 / **35.2** | 14.4 / 18.4 / **18.4** |
| whole week, crowded | 60 / 62 / 62 | 41.7 / 38.7 / **38.7** | 23.3 / 21.0 / **19.4** |
| whole week, every week | 320 / 322 / 322 | 38.1 / 41.0 / **41.3** | 20.6 / 21.1 / **20.5** |
| third session, sellers lead | 131 | 35.9 / 36.6 / **38.2** | 15.3 / 21.4 / **20.6** |
| third session, buyers lead | 109 | 36.7 / 30.3 / **30.3** | 18.3 / 15.6 / **16.5** |
| third session, crowded | 61 | 37.7 / 39.3 / **39.3** | 18.0 / 26.2 / **26.2** |
| third session, every week | 301 | 36.5 / 34.9 / **35.5** | 16.9 / 20.3 / **20.3** |

- The base series moves these by 1.6 points at most; the large moves are the dates (6.6). The high edge: whole week
  11.9 / 15.6 / 15.6 (sellers), 30.4 / 29.6 / 29.6 (buyers), 13.3 / 17.7 / 19.4 (crowded).

**The 3-day line** (`SP_D_HANDOFF.md` 111.2; `rd_dm_recheck_three_day.py`). Its printed figures were already on
production's fetch (`tgju_history.json`), so its production column is 6.6's:

| Span | n | Higher | Above the floor |
|---|---|---|---|
| 2018-2020 | 787 / 744 / 744 | 63.3 / 65.1 / 64.5% | 88.9 / 88.6 / 88.4% |
| 2021-2023 | 746 / 653 / 653 | 54.0 / 54.2 / 53.9% | 89.9 / 88.5 / 88.7% |
| 2024-2026 | 784 / 785 / 785 | 61.1 / 61.1 / 61.1% | 91.1 / 91.0 / 91.1% |
| all from 2018 | 2,317 / 2,182 / 2,182 | 59.6 / 60.4 / **60.1%** | 90.0 / 89.4 / **89.5%** |
| out of sample, the floor held | 2,046 / 1,915 / 1,915 | | 90.3 / 90.6 / **90.7%** |

- **The printed 60% and 90% stand.**

**Track B** (`rd_of_b_three_day.py`, 2013-07-23 to 2026-10-29; `trackb_prod.txt`, `trackb_prod18.txt`):
- **No verdict changes.** Every B1 input describes only, daily and weekly; **the week's zone stays failed**:
  -19.7 / +1.7 / -0.8 on production (tgju_more corrected -19.7 / +1.2 / -0.8; as printed +7.9 / +3.4 / -2.1, PASS).
- **B1's dollar acceleration, P1** is the one input sensitive to the base: -10.8% as printed, -0.6% on tgju_more
  corrected, -11.3% on production (-12.4% with production's 18K and tgju_more's dollar). Describes only on all.
- **B2, raw R3 identical on both corrected bases:** +14.1 / -7.3 / +10.7, PASS; Platt and isotonic still fail.
- **B3, every day:** 59.6% / 89.6% on production (59.9% / 89.5% on tgju_more corrected; 59.6% / 90.3% as printed).
  The walk-forward table describes only.

**H1 and H3 on production's series** (not asked; run for one base throughout; `h1_prod.txt`, `h3_prod.txt`):
- **H1:** describes only. The primary return edge falls again: POC 44% against permuted 43%, **+1 point, luck 49.5%**
  (+6 / 1.3% as first recorded, +3 / 19.8% on tgju_more corrected). Hold -1, luck 55.2%. The closes-only variant:
  return +1 (luck 50.2%), hold +6 (luck 19.2%, halves +15 / +1). H1's first edge does not survive the clean series.
- **H3b:** describes only; every skill within ±0.2% (next row -0.1 / -0.1 / +0.1; 3 days higher +0.1 / -0.1 / +0.2;
  above the floor -0.0 / -0.1 / -0.1). H3a reads world gold only and is unchanged.

### 6.10 Pre-registered before any test: the five-day inflow lead, L1 (2026-12-11)

*At the main session's request (2026-12-11): written down before anything tests it. It counts only on data it has not
seen.*

**Where it came from.** The rerun of SP-D 15's smart money on aligned dates (RD_DATA_MAP 2.1).
- The five-day inflow against 18K's next 5 days, after 18K's own moves: +0.12, luck 4%. It was 11% on tgju's labels.
- It was not a registered test, so the figure is an observation, not a result.

**What has been measured before registering** (`rd_dm_inflow5_power.py`, `research/data/rd_dm/inflow5_power.txt`).
This is the whole record it has seen, 2019-01-01 to 2026-10-17, 1,208 fund sessions:

| Span | After 18K's own moves | Luck |
|---|---|---|
| 2019-2026 | +0.118 | 1.8% (4% in the first run: the shift draws differ) |
| 2019-2022 | +0.216 | 2.6% (370 sessions) |
| 2023-2026 | **+0.063** | **37.2%** (838 sessions) |

- **The lead sits in 2019-2022. In 2023-2026 it is not distinguishable from luck.**
- Past windows of the judged length, starting every 20 sessions, on the same rule:

| Window | Partial above 0 | Passing the mark below |
|---|---|---|
| 125 sessions (~25 weeks) | 73% | 27% |
| 250 sessions (~50 weeks) | 81% | **31%** |
| 500 sessions (~100 weeks) | 100% | 11% |

- **So the test is weak.** Even if the past repeats, one year passes about one time in three. A fail will not disprove
  the lead, and a pass is modest evidence. That is stated now, not after.

**L1, the rule** (SP-D 15's definitions, `rd_smart_money.py` at 0721fd2, unchanged; copied in
`rd_dm_inflow5_power.py`):
- **Signal:** inflow5. For the 19 gold funds of the record (`research/data/tsetmc_gold_funds.json`, the same 19
  only; a fund added later is left out), it is individuals' net buying value (buy_I - sell_I) as a share of the value
  traded, summed over the funds and value-weighted over the last 5 fund sessions.
- **Source:** production's own record, the seed extended by the Iran-side node's closed-day TSETMC rows.
- **Outcome:** 18K's change from the close one 18K trading day after the signal to 5 days after that. 18K is
  research's one series: production's fetch, true dates.
- **Test:** the rank correlation of the signal with the outcome after 18K's own last 1, 5 and 20 days (ranks,
  residualised).
- **Luck:** the share of 500 circular shifts (generator seed 11, at least 60 sessions from each end) whose absolute
  partial reaches it.
- **Pass mark:** partial above 0 **and** luck at most 5%. Reported beside it: the sign alone and the partial's value.

**The data it is judged on:**
- Signals from the first fund session after this registration, **2026-12-12**, to the last session whose 5-day outcome
  has closed by **2027-12-11**: 52 weeks, about 245 sessions.
- One look, at that date. No interim look is counted. An interim figure, if one is asked for, is reported as describing
  only.
- **Sessions between 2026-10-18 and 2026-12-11** are in production but were never in this test. They are left out
  anyway, so that nothing judged existed when the rule was written.

**What it would mean:**
- **Pass:** the funds' retail money leads 18K over a week, after 18K's own moves. A candidate input for Track E.
- **Fail:** not shown, with the power above stated. Its 2023-2026 figure already points that way.

### 6.11 Q0, H2, H4, R24 and R25 on the verified record (2026-12-11)

**How it was run:**
- **The record:** every session whose trades and book both passed verification (`rd_of_condense_raw.py` →
  `quote_{ins}.json`). Ayyar has 1,978 sessions (2018-06-09 to 2026-12-09), Tala 2,210 (2017-06-10 to 2026-12-09).
- **Signing:** the quote rule (6.6). The tick rule's first reference is the previous session's close only when that
  session is the one just before.
- **18K:** research's one series (`RD_TGJU_DATES=prod`, 6.9).
- **Code:** each script as registered in 466052d, with 6.6's two changes. Outputs:
  `research/data/rd_of/{q0_full,h2_h4_prod,r25_prod}.txt`.

**Q0, the tick rule against the quote rule** (`rd_of_q0_full.py`). Registered bar: a correlation of the daily delta
shares of 0.7.

| | Volume signed alike | Delta share corr | Same sign | Inside the spread | Verdict |
|---|---|---|---|---|---|
| Ayyar | 89.3% | **+0.699** | 81.2% | 1.5% | a weak stand-in (under 0.7, by 0.001) |
| Tala | 86.7% | **+0.705** | 83.7% | 0.6% | could have stood in (by 0.005) |

- **By year** the correlation swings: Ayyar from +0.19 (2026) to +0.86 (2024); Tala from +0.41 (2020) to +0.90
  (2024). The tick rule is not a reliable stand-in in any given year, and the quote rule (6.6) is used throughout.
- **The quote rule's own footing:**
  - The book changed within the trade's own second for 95-100% of the volume, so the order of the trade and the book
    change inside that second is not known.
  - Signed with the end-of-second book instead, 68-80% of the volume keeps its sign. Part of that is mechanical: a
    trade that takes the best level moves the book after it.
  - The registered choice, the book before the trade's second, stands. This is a limit of TSETMC's one-second clock,
    and it is stated.

**H2 and H4, the deciding rules (22).** Verdicts by E-12's rule: +2% Brier skill in 2 of 3 periods.

| Test | Result |
|---|---|
| H2 delta share, daily (higher; above the floor) | +0.3 / +1.0 / -1.4%; +0.4 / -0.9 / -0.2% → describes only |
| H2 POC gap, daily | -0.6 / -0.0 / -0.0%; -1.4 / -0.1 / +0.0% → describes only |
| H4c big prints, daily | -0.0 / -1.3 / -0.3%; -0.0 / -3.8 / +0.6% → describes only |
| H4a absorption, daily | -2.0 / +0.5 / +0.2%; +0.2 / +0.4 / -0.0% → describes only |
| H4b divergence, daily | +0.2 / -0.6 / -0.4%; -0.8 / -0.2 / -0.1% → describes only |
| Weekly, closed and partial (MZX against MZ), 3 measures x 2 targets x 2 kinds | none above +2% in any period → describes only |

- **The weekly tests have no P1.** The measures' trailing rank needs 26 weeks and the walk needs 30 training weeks, so
  2018-2020 is not scored (n 0, "thin"). P2 and P3 alone would need both periods at +2% to pass; none reaches +2% in
  either. The verdict cannot change.
- **The reporting addition (6.6, item 3):** each weekly measure alone against M0. None passes; the best is +1.3%
  (big prints, partial, lower, P3).
- **Robustness, reported:**
  - daily partial rank correlations with the 3-day move: -0.002 to +0.038, luck 13-95%;
  - weekly: -0.088 to +0.038, luck 15-91%.
- **The proxy:** the 19 funds' close-location delta against the quote-rule delta, +0.18 (335 weeks): it does not track
  and is not used.
- **Track B's b3:** no daily measure passed, so b3 stays empty.

**R24, the close against the 20-day volume POC** (October against the unseen span, 2018-01 to 2023-09 and
2026-10-05 on). Checked first: the rebuilt gap matches October's on the overlap at +0.98 (Ayyar) and +0.99 (Tala).

| | October (20 days) | October's span rebuilt | **Unseen, 20 days** | Unseen, 5 days (reported) | Verdict |
|---|---|---|---|---|---|
| Ayyar | +0.16 (luck 8%) | +0.14 (16.5%) | **+0.21 (luck 1.2%, n 962)** | +0.08 (14.2%) | **replicates** |
| Tala | +0.29 (luck 0%) | +0.27 (0.5%) | **+0.08 (luck 29.3%, n 1,063)** | +0.03 (49.1%) | **weakens** |

- The two funds disagree. Ayyar's holds out of sample. Tala's, the stronger in October, mostly does not.

**R25, AMD and sweeps in the funds' sessions** (unseen span; real against shuffled):

| | AMD | Continuation | Sweep of yesterday's high or low (each side) |
|---|---|---|---|
| Ayyar (866 sessions) | 0.5% / 8.5% → **replicates** | 33.9% / 43.3% (-9.4) → **replicates** | 11.5% / 14.7% (-3.2) → **does not** |
| Tala (1,299 sessions) | 0.9% / 7.6% → **replicates** | 36.3% / 44.4% (-8.1) → **replicates** | 11.9% / 14.8% (-2.9) → **does not** |

- October's span rebuilt from trades reproduces October's figures: AMD 1.3% / 2.3%, continuation 42.0% / 41.1%.
- The sweep claim fails the other way. On unseen days, sweeps are about 3 points *rarer* than chance, not at the chance
  rate.
- What R25 describes: the funds' sessions rarely reverse after breaking the first hour's range, and break it less
  often than shuffled minutes would. It is a property of the sessions, not a forecast of 18K.

**The count (section 4): 5 of the 38 deciding rules pass or replicate.**

| Group | Passing |
|---|---|
| H1 2, H2 12, H3 4, H4 10 | 0 |
| R11 2 | not testable (6.2) |
| R24 2 | 1 (Ayyar) |
| R25 6 | 4 (AMD and continuation, both funds) |

- None of the five is a forecast of 18K that beats the base rate.
- R24 Ayyar is a partial correlation with luck 1.2%. At the 5% luck bar R24 uses, chance alone would pass about 2 of
  38 rules.

**Verdicts, in brief:**
1. The tick rule is about at its 0.7 bar (+0.699 / +0.705) and unstable by year. The quote rule is used.
2. **H2** (the funds' delta and volume POC) describes only, daily and weekly. No measure beats M0 or the zone.
3. **H4** (absorption, divergence, big prints) describes only.
4. **Track B's b3** is empty: no daily measure passed.
5. **R24** replicates on Ayyar (+0.21, luck 1.2%) and weakens on Tala (+0.08, luck 29%).
6. **R25:** AMD rarity and low continuation replicate on both funds. Sweeps at the chance rate does not: they are
   rarer.
7. **Order flow on the two funds' full tape does not forecast 18K's next 3 days or next week.** Whatever it holds is
   in the funds' own sessions.

## 7. How to resume (kept current; the tracked copy of research/data/rd_of/RESUME.md)

*Updated 2026-12-11: the raw download complete (DOWNLOADS_DONE), tgju's dates corrected, 6.6 registered, Track D's map written. If the laptop is lost, this section and the scripts are what
survive: the data is git-ignored and is rebuilt from the sources below.*

**Where:** branch `rd-orderflow` (cut from `sp-de` at 432090c, pushed to origin), worktree `gpm-rd-orderflow`. Only
`research/` is written: scripts `research/rd_of_*.py`, this note, `research/RD_PREDICTION.md`. Data in `research/data/`,
never tracked.

**Rules that hold throughout:** nothing in production (no `src/main.py`, no workflow dispatch, no Telegram); Neon is
never read or written directly since 2026-12-11 (owner): a query goes, with its purpose, to the main session, which
runs it read-only; the rd_pr cache already held stays in use, and no secret is ever printed; free sources; TSETMC at
about 2 requests a second; atomic saves; the STOP flag `research/data/rd_of/STOP` stops every fetcher after its current
file.

**Evidence (SP_D_HANDOFF 128.16, 2026-12-12):** commit a verdict's script before reporting the verdict. An inline run
is not evidence. The script writes its output to a file under `research/data/`, so the claims register can record the
commit and the sha of the data the verdict read.

**Network (workstation in Iran):** TSETMC and tgju direct; foreign sites through Psiphon's HTTP proxy (port from
`Get-NetTCPConnection -State Listen` on the psiphon process); GitHub and Neon with `HTTPS_PROXY` unset.

### 7.1 Rebuilding the data on a new machine
1. **Inputs copied from the main repo's `research/data/`** (backed up daily to the D: drive). If lost,
   rebuild them there: `tgju_more.json`, `tgju_history.json` (`fetch_tgju_more.py`, `fetch_tgju_history.py`);
   `tsetmc_gold_funds.json` (`fetch_tsetmc_gold_funds.py`); `tsetmc_intraday/` (`fetch_tsetmc_intraday.py`,
   `fetch_tsetmc_book.py`); `panel.json` (`build_panel.py`); `calm_forecasts_b.json` (`rd_engine_calm.py`);
   `fall_risk.json` (`rd_fall_risk.py`); `hourly.json` (an export of production's hourly readings,
   `rd_swing_hourly.py`'s header). The funds' seed is tracked: `src/seed/gold_fund_daily.json`.
2. **World gold:** `python research/rd_of_fetch_histdata.py` (HistData XAU/USD M1, 2014 on, New York's clock with its
   daylight saving converted to UTC) writes `research/data/rd_of/xau_15m_hd.json`.
3. **The funds' raw trades and books:** `python research/rd_of_finish_raw.py` (detached; it runs the seven parts of
   `rd_of_fetch_raw.py`, verifies with `rd_of_verify_raw.py --quarantine`, up to 3 rounds, then writes
   `DOWNLOADS_DONE`). About 24 GB downloaded, 1.2 GB on disk gzipped, roughly a day at the polite rate. A file is kept
   only if it passes: trades de-duplicated on trade number equal TSETMC's daily volume and count exactly; the book
   holds 90%+ of that volume at its best bid or ask (40%+ on thin days with its median best quotes inside the day's
   range ±10%). Failing files are kept as `.badN` and fetched again.
4. **The summarized trades** (`rd_of_fetch_trades.py`) are not needed: incomplete (6.5).
5. **Track D's blocks** (`RD_DATA_MAP.md`, each section names its script; all under `research/data/rd_dm/`):
   - production's 18K and dollar: `rd_dm_prod_series.py`;
   - exchange Tether: `rd_dm_tether.py`, checked by `rd_dm_tether_check.py`;
   - HistData M1: `rd_dm_fetch_histdata_m1.py <port> xauusd 2017`, then `udxusd`, checked by `rd_dm_histdata_check.py`;
   - FRED, FOMC and ALFRED: `rd_dm_macro_fetch.py <port>`;
   - tgju's ticks: `rd_dm_tgju_ticks.py`, on the day itself only;
   - Telegram: `rd_dm_telegram_fill.py <port>`. **It was running when this was written** (started 2026-12-11, about
     20 hours). It resumes from `research/data/rd_dm/telegram/<channel>/state.json`: rerun the same command.

### 7.2 State of each study
| Study | State | Script |
|---|---|---|
| H1 | done: describes only (6.1); on production's corrected series the return edge +1, luck 49.5% (6.7, 6.9) | `rd_of_h1_box_poc.py` |
| R11 | done: not testable (6.2) | `rd_of_r11_value_area.py` |
| Track B: B1, B2, B3 | done, first run (6.3); b3 empty: no daily measure passed (6.11) | `rd_of_b_three_day.py` |
| H3 | done: describes only (6.4); the same on both corrected bases (6.7, 6.9) | `rd_of_h3_sessions.py` |
| tgju's dates | found and corrected (6.6); 3-day line and Track B rechecked | `rd_dm_tgju_dates.py`, `rd_dm_recheck_*.py` |
| Q0 | done (6.11): +0.699 / +0.705 against the 0.7 bar; the quote rule used | `rd_of_q0_full.py` |
| H2, H4, R24 | done (6.11): H2 and H4 describe only; R24 replicates on Ayyar, weakens on Tala | `rd_of_h2_h4.py` |
| R25 | done (6.11): AMD and continuation replicate on both funds; sweeps do not | `rd_of_r25_amd.py` |
| L1, the five-day inflow lead | registered (6.10): one look on 2027-12-11, signals from 2026-12-12 only | `rd_dm_inflow5_power.py` (the rule) |
| Track D (the data map) | sections 1-8 written (`RD_DATA_MAP.md`); the Telegram fill running | `rd_dm_*.py` |
| Forward test v3 | frozen 2026-12-11 (`RD_DATA_MAP.md` 2.3); engineering builds it | `rd_v3_power.py` ("by when"), `rd_dm_rerun.py` |
| Track E (intraday direction) | registration frozen 2026-12-11 (`RD_PREDICTION.md` 8); one look 2027-01-15, export fixed in 8.5 | `rd_te_power.py`, `rd_te_band_se.py` |
| Track C (3-hour /prediction) | done (`RD_PREDICTION.md` sections 5-7): direction and news describe only, the range not held in P3 | `rd_pr_neon.py` (Neon cache, `research/data/rd_pr/`), `rd_pr_three_hour.py` |

### 7.3 The next steps, in order
1. Done 2026-12-11: the verified record condensed with the quote rule, then Q0, H2, H4, R24 and R25 (6.11). Track D's
   map written (`RD_DATA_MAP.md`). L1 registered (6.10): one look on 2027-12-11.
2. Running: the Telegram fill (`rd_dm_telegram_fill.py 52860`, resumable). When it ends, complete RD_DATA_MAP 6.
3. Waiting on the owner: the daily save of tgju's ticks (RD_DATA_MAP 3b). Not installed.
4. Done 2026-12-11: forward test v3 frozen (RD_DATA_MAP 2.3, the marks sized: `rd_v3_size.py`); the room, the quant
   fit and the waiting facts on aligned dates (2.4: the room's size shrinks, its drafted account reverses, taken to the
   owner; the live room unaffected); the morning readings (3d).
5. Frozen 2026-12-11: Track E's registration (RD_PREDICTION.md 8). Nothing runs before the look on 2027-01-15; the
   main session exports the Neon increment that day with 8.5's SQL.
6. The message inventory, RD_DATA_MAP 9: done 2026-12-12, every surface (9.1-9.7, summary 9.8).
   R3's calibration: done 2026-12-12, RD_DATA_MAP 2.5 (out of sample: over-confident, biased low).
   Forward test v3's evaluator: done 2026-12-12, re-frozen at b70baf1 (on-time lines only; first 9f9ab59), RD_DATA_MAP 2.3.
   Next: the Telegram fill runs under the STOP protocol; when it ends, complete RD_DATA_MAP 6. No new analysis until the owner's morning decisions (main session, 2026-12-12).
   Queued research items, after the fill (RD_DATA_MAP 4, Tether's closed hours): tgju's 23:00 match from 2026-09-30;
   the long one-minute gaps that may be closures; the comparisons after 09-30. Production needs no change.
   Queued (owner's decision, SP-D 129.14), after the fill ends and RD_DATA_MAP 6 is complete: draft the news wing's
   rebuild design, design only (no code, no Neon), to the owner through the main session. It covers: what a news signal
   must do to earn a place (claim, test registered before the run, pass mark); the sources (the Telegram channels'
   history, the 12 parked RSS sources, the ~15 feeds of hamid/iranian-news-agencies-crawler listed in SP-D 129.12, the
   package not adopted), which the runner reaches and which only the phone, and how far back each goes; the defects to
   design out (relevance as a constant, high_impact_count on the wrong field, NEWS != MARKET DATA, LLM != MARKET
   CALCULATION); what NIGHT's EVENT line would carry and how it is judged. Until the fill ends, nothing new.
   The Telegram fill was restarted 2026-12-11 on Psiphon's port 52860 (`python research/rd_dm_telegram_fill.py 52860`);
   after a proxy drop, wait and resume the same way, never loop.
7. Neon: never read directly; queries go through the main session (2026-12-11). The `rd_pr` cache stays in use.
