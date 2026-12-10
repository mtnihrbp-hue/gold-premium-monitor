# RD_PREDICTION: can a mid-day message tell what 18K does in the next 3 hours? (Track C, feasibility)

**The owner's question (2026-12-10):** could a reader pull a message, mid-day, that gives a robust chance of what 18K
does in the next 3 hours, from all the live data and the news? And the news wing, as it reads the news today, is
"BS": what would it take to read the news "semi like a human"?

**What this is:** a feasibility study, registered here before any outcome was computed, like Tracks A and B
(`RD_ORDERFLOW.md`). Not a build. Nothing in production is touched; Neon was read once, read-only, and cached
(`rd_pr_neon.py`: about 12 MB of rows).

## 0. The data, measured before registration (C1, part 1)

Counted from the cache on 2026-12-10, before any window's outcome was looked at.

| Series | Rows | Span | Cadence |
|---|---|---|---|
| Production's non-user readings (`market_snapshots`, scheduled and pre-SP-C.1 "unknown") | 1,662 | 2026-08-04 to 12-10, 128 days | hourly, 06:00-21:00 Tehran, median 16 a day; 90% of gaps 60 min |
| Their platform prices (`platform_prices`) | 16,895 | same | with each reading |
| The dollar (bonbast, `usd_irr` on each reading) | with each reading | same | changes in 0-18% of readings before 11:00, 73-84% from 12:00 to 21:00 |
| World gold (kitco, `world_gold_usd` on each reading) | with each reading | same | hourly |
| World gold, HistData 15-minute bars (on disk) | | 2014 to 2026-11-13 | 15 min, a cross-check of kitco only |
| The Iran-side phone (`iran_node_readings`): WallGold, Goldika | 2,716 / 2,739 | 2026-11-08 to 12-10 | 15 min around the clock |
| The phone: Daric | 5,315 | 2026-10-06 to 12-10 | 15 min around the clock |
| Tether (`market_daily_candles`, etfbaz) | 34 | daily only | **not hourly: cannot enter a 3-hour test** |
| News (`news_events`) | 26,144 | 2026-06-19 to 12-10; 181 in August, 4,080 in September, 12,827 in November | ingested a median 0.7 h after publication (95% within 8.9 h) |

**The news as stored:** every item is labelled by keyword (`classification_method` KEYWORD on 26,144 of 26,144).
- 17,533 are `UNKNOWN`/`UNKNOWN`; 2,623 are `impact` HIGH, 380 MEDIUM.
- `expected_usd_direction` is RISING on 2,930, FALLING on 73.
- 17,729 headlines are Persian. Sources: donya-e-eqtesad 7,810, tejaratnews 6,547, Google News queries 5,033,
  Tasnim 3,251, Tehran Times 1,899, investing.com 744, others.
- An example of what the owner means, from 12-10: "Tasnim: no drone was launched from Iran toward Israel" carries the
  same RISING/RISING label as the claim it denies.

**Prices move all day; the dollar does not.** WallGold's price changed in 86-100% of the phone's 15-minute steps at
every hour of the day and night. Bonbast's dollar barely moves before 11:00 (the stale morning dollar of CLAUDE.md's
valuation note).

## 1. Definitions

- **18K (the NOW line's base):** the median of the gram platforms read in a reading (`src/platforms.py`: the product
  platforms HoorGold, Parasteh, Eligold, MioGold are left out), as `analysis/direction.live_gold_price` takes the median
  of the platforms read. tgju's level offset is a constant factor and changes no direction or log change. For a window,
  the median is taken over **the platforms read at both ends**, so that a platform joining or dropping out is not a move.
- **The legs:** fair value is world gold times the dollar (a constant factor), so over a window
  `Δln 18K = Δln world gold + Δln dollar + Δ discount`, with the discount `g = ln(18K / fair)`. The residual is reported.
- **A window:** an origin reading at a Tehran hour 09:00-18:59, and the first reading 170-190 minutes later. The
  window ends by 21:00, within the scheduled readings. Origins every hour, so windows overlap; the **independent count**
  is the non-overlapping set (origins at 09, 12, 15 and 18, one window per slot and day). Every error is by day-block
  bootstrap, and every luck control shifts by whole days, because windows within a day are not independent.
- **Periods:** the first four weeks (08-04 to 08-31) only train. Tested walk-forward, each week fitted on the windows that
  ended before it: **P1** 09-01 to 10-15, **P2** 10-16 to 11-15, **P3** 11-16 to 12-10.
- **The rule (E-12's):** Brier skill against the base rate of +2% or more in 2 of 3 periods, and luck below 5% over the
  pooled test, from 500 circular shifts of the input by whole days. Base M0: the training share. Also reported
  against the hour-of-day base (each origin hour's training share, Laplace +1/+2).
- **The model:** logistic regression, L2, C = 1, on the input's rank among the training windows (rank/100 - 0.5), as in
  Track B.

## 2. C2, registered

### C2a. The 3-hour direction of 18K
**Outcome:** 18K at the window's end is higher than at its origin (a tie counts as not higher; the tie share is
reported).

**Inputs**, each known at the origin:
- a1, momentum: 18K's change over the 3 hours before the origin.
- a2, the dollar's change over the 3 hours before.
- a3, world gold's change over the 3 hours before.
- a4, catch-up: fair value's log change over the 3 hours before minus 18K's. Fair moved and 18K has not followed
  (`rd_swing_hourly.py` measured part of a fair move made over the next readings).
- a5, the discount g's rank among the readings of the trailing 30 days.
- a6, a1 to a5 together in one logistic.

**Verdicts:**
- **separates:** passes the rule.
- **describes only:** fails the rule.
- **not testable:** fewer than 100 independent windows in a period.

### C2b. A 3-hour range
**The band:** σ1, the standard deviation of 18K's one-hour log changes (consecutive readings 50-70 minutes apart,
same pair rule) over the 5 calendar days before the origin; an 80% band of ±1.2816 · σ1 · √3.

**The second band, empirical:** the 10th and 90th percentiles of the 3-hour changes of the windows that ended in the
20 days before the origin.

**Pass:** coverage between 75% and 85% in each of the three periods. Reported with:
- coverage in the top third of σ1;
- the band's median width, in percent and in tomans.

**Descriptive cross-check, not a verdict:** the same σ-band built from the phone's 15-minute WallGold series
(σ15 · √12), on WallGold's own 3-hour moves, 11-08 to 12-10, at every hour.

### C2c. Which leg moves 18K over 3 hours
On the independent windows, each leg's share of the variance of `Δln 18K`: `cov(leg, total) / var(total)`, for the
dollar, world gold and the discount, by period. The shares sum to 1 apart from the residual. Descriptive: no verdict.

### How long to collect, where a test is short
From the day-block bootstrap standard error of the pooled Brier skill, the number of trading days at which a +2% skill
would sit two standard errors above zero, converted to weeks of collecting at today's cadence.

## 3. C3, the news, registered

**What each window gets:** the stored items whose `created_at` (when the system had them) falls in the 3 hours before
the origin:
- N_high: impact HIGH;
- N_rel: relevance RELEVANT;
- N_up: `expected_usd_direction` RISING.

**The questions, two outcomes each (18K and the dollar):**
- **Size:** is the move's size, `|Δln|` over the next 3 hours, larger after more headlines? Spearman correlation of
  N_high, and of N_rel, with the size.
  - *Pass:* luck below 5% against 500 circular shifts of the news by whole days (which keeps the hour-of-day
    pattern), and the same sign in all three periods.
- **Direction:** do the RISING labels precede a rise?
  - *Measure:* the indicator N_up > 0 in a logistic, by the rule of section 1.

**Six tests:**
- size of 18K and of the dollar, on N_high and on N_rel (four);
- direction of 18K and of the dollar, on N_up (two).

The news volume grew tenfold from August to November, so each period is also reported with its item count.

**Then the specification**, without a test: what reading the news "like a human" would take, and how it would be
scored before any message used it.

## 4. The count of rules

| Group | Tests |
|---|---|
| C2a | 6 |
| C2b | 2 bands × 3 periods |
| C3 | 6 |

**Twelve verdict tests in all.** At 5% luck, about one of them passes by chance; a single pass is read with that in
mind.

## 5. Results

*(after the runs)*
