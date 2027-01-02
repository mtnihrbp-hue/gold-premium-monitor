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

## 5. Results (`rd_pr_three_hour.py`, run 2026-12-10; output `research/data/rd_pr/three_hour.txt`)

### 5.0 Deviations, disclosed
- **A dry run with 5 day shifts was seen before the full run.** It was a check of the code, and it found the
  lookback search defect fixed in the script. Its skills are the full run's; only the luck figures changed.
- **The luck controls use every whole-day shift the days allow,** not 500: 101 shifts over the 102 days with windows
  for C2a, and 89 over the 90 test days for C3.
- **The readings were irregular until mid-September** (102 August origins and 51 in September have no reading 3 hours
  later). The warm-up therefore gave 14 windows. The walk starts testing once 100 windows have closed, about 09-23, so
  P1 is tested on 144 of its 285 windows.
- **Tether cannot enter:** it is stored daily only (34 days, etfbaz).

### 5.1 C1. How many 3-hour windows
| Period | Windows (hourly origins 09-18) | Independent (09, 12, 15, 18) | Of them Fridays | Ties |
|---|---|---|---|---|
| warm-up, 08-04 to 08-31 | 14 | 5 | 0 | 0 |
| P1, 09-01 to 10-15 | 285 | 111 | 14 | 0 |
| P2, 10-16 to 11-15 | 309 | 123 | 20 | 1 |
| P3, 11-16 to 12-10 | 250 | 100 | 12 | 0 |
| **all** | **858** | **339, on 92 days** | | |

18K rose in **40.4%** of the windows (ties: 1 in 858), over four months in which it rose 42% (18,261,000 to 26,007,500 tomans, the gram median). Its rises were
fewer and larger than its falls.

### 5.2 C2a. The direction: describes only, on every input
Brier skill against the training base rate. Luck is from the whole-day shifts. "Days" is the number of test days at
which a +2% pooled skill would sit 2 standard errors (day-block bootstrap) above zero.

| Input | P1 | P2 | P3 | Pooled | Luck | Days for 2 SE | Verdict |
|---|---|---|---|---|---|---|---|
| a1 18K's last 3h | -2.2% | +0.1% | +0.1% | -0.4% | 53% | 16 | describes only |
| a2 the dollar's last 3h | +1.2% | -1.6% | -0.3% | -0.5% | 68% | 32 | describes only |
| a3 world gold's last 3h | -5.5% | +0.1% | +0.2% | -1.1% | 95% | 32 | describes only |
| a4 catch-up, fair minus 18K | +3.0% | -2.1% | +0.6% | -0.0% | 21% | 41 | describes only |
| a5 the discount's 30-day rank | -0.2% | -0.3% | +0.5% | +0.0% | 27% | 7 | describes only |
| a6 all five | -2.5% | -4.1% | +0.8% | -2.0% | 68% | 90 | describes only |

- **Against the hour-of-day base** every input is worse still pooled (-0.2% to -2.6%).
- **The history is long enough to say this.** Pooled, the test holds 71 days. A +2% edge would show at 2 standard
  errors within 7 to 41 days for each single input. Only the five together (90 days) need longer.
- **The answer is not "collect more" but "no input here carries the direction".** A message giving a chance of 18K
  rising in the next 3 hours could today say only the base rate: about 40%, with nothing that moves it.

### 5.3 C2b. The 3-hour range: close to 80%, but not held in P3
| Band | P1 | P2 | P3 | Top third of σ | Median width | Verdict |
|---|---|---|---|---|---|---|
| σ band, ±1.28 · σ1 · √3 (σ1 from 5 days of hourly moves) | 82% (232) | 82% (309) | **74%** (250) | 81% | 1.33% = 344,870 tomans | does not hold |
| empirical, 10th-90th percentile of the past 20 days | 80% (232) | 81% (309) | **72%** (250) | 71% | 1.20% = 302,403 tomans | does not hold |

- **Cross-check, not a verdict:** the same σ band from the phone's 15-minute WallGold, at every hour, 11-08 to 12-10,
  held **82%** (2,369 overlapping windows).
- **The σ band missed the rule by one point in P3.** That is the dollar's run of late November and December, when
  recent volatility understated the next moves.
- **A range line is the nearest of the three to feasible.** It would need either a band that widens faster (σ from
  fewer days, or a heavier tail than the normal), registered and tested on fresh weeks, or the phone's 15-minute
  series, which covers every hour and held 82%. Neither is shown to hold yet.

### 5.4 C2c. What moves 18K over 3 hours (descriptive)
Each leg's share of the variance of 18K's 3-hour move, on the independent windows:

| | n | sd of the move | Dollar | World gold | Discount |
|---|---|---|---|---|---|
| all | 339 | 0.58% | 43% | 21% | 36% |
| P1 | 111 | 0.53% | 66% | -4% | 38% |
| P2 | 123 | 0.58% | 27% | 19% | 54% |
| P3 | 100 | 0.65% | 41% | 41% | 18% |
| origin 09:00 | 81 | 0.80% | 29% | 12% | 59% |
| origin 12:00 | 85 | 0.53% | 87% | 20% | -7% |
| origin 15:00 | 87 | 0.43% | 9% | 62% | 28% |
| origin 18:00 | 86 | 0.46% | 46% | 7% | 47% |

The residual is 0% in every row: fair value is exactly world gold times the dollar.

**The day has a shape:**
- The morning's move is the largest, and mostly the platforms' own repricing: the discount.
- From noon it is the dollar's, as bonbast's rate updates.
- From 15:00 it is world gold's, as London and New York trade.
- A 3-hour message would need to say which leg it rests on, and the dollar's leg is the one with no live source
  before 11:00.

### 5.5 C3. The stored news: describes only, on all six tests
- **Size of the next 3 hours' move:**
  - against the number of HIGH or RELEVANT items in the 3 hours before, ρ lies between -0.006 and +0.028;
  - the sign flips between periods;
  - luck is 70-91%.
- **Direction:**
  - after a RISING label, 18K rose in 42% of windows (n 623), against 37% without one (n 235);
  - the dollar rose in 41% after a label, against 43% without;
  - the Brier skill is between -1.3% and +0.4% in every period;
  - luck is 35-37%.
- **Why, measured on the labels themselves:**
  1. Every label is a keyword hit, and each event type carries one fixed direction and impact.
     - MILITARY_ESCALATION is always RISING/RISING/HIGH (2,275 items).
     - SANCTIONS is always RISING/-/HIGH.
     - INFLATION is always RISING/RISING/MEDIUM.
     - Every other type is UNKNOWN.
     - The "direction" is the event type renamed: it reads no content.
  2. Denials get the claim's label: 22 HIGH items deny an event ("no drone was launched from Iran") and all 22 read
     RISING.
  3. One event comes many times:
     - 14% of RELEVANT items have a near-copy (half their words shared) in the 12 hours before, and this is a lower
       bound;
     - an outlet relaying another ("Tasnim: ...") counts as a new item.
  4. The flow is constant: in 623 of 858 windows a RISING label stood in the 3 hours before, so its presence tells
     almost nothing.

## 6. What reading the news "like a human" would take (specification; nothing built)

1. **Sources where the Tehran dollar is set, not only where it is reported:**
   - Persian wires and outlets: IRNA, ISNA, Tasnim, Fars, Eghtesadonline, Donya-e-Eqtesad's currency desk.
   - The public web view of the main currency-dealer and market-news Telegram channels (t.me/s/..., free, no
     sign-up).
   - CBI's own releases.
   - For world gold, the economic calendar: US CPI, FOMC, payrolls.
   - Each source's time zone and publication stamp stored apart from the ingestion time.
2. **Events, not headlines:**
   - headlines clustered into one event across sources and languages, within hours;
   - each event keeps its first-seen time, its source count and its follow-ups.
   - A relay ("Tasnim: ...") joins the event; it is not a new one.
3. **A reading with stance, in a fixed schema:**
   - *the record:* actor; event type; claim, denial or confirmation; official or unnamed source; new or follow-up;
     whom it concerns (Iran directly, the region, the world);
   - *the reading:* the expected effect on the Tehran dollar and on world gold, with a confidence;
   - *the reader:* an LLM, read over the cluster's text. It is the free Groq tier the project already uses for
     review.
   - It never computes a price or a level (LLM ≠ MARKET CALCULATION) and has no signal authority.
4. **Timing:**
   - polled every 15 minutes, with the first-seen time stored (today the median lag is 0.7 h and 5% arrive 9 h or
     more late);
   - each event placed against the dollar's and 18K's moves before and after it, because often the price moves first
     and the headline explains it afterwards.
   - The phone's 15-minute readings give the price side at that resolution.
5. **Scored before any message uses it:**
   - every reading is written to a ledger before its outcome, as the forward test does;
   - **a human check first:** 200 readings marked agree or disagree by the owner or the advisor;
   - **then E-12's rule** on the next 3 hours and the next day of the dollar and 18K: +2% Brier skill in 2 of 3
     periods, luck by whole-day shifts.
   - At today's spread of outcomes that takes about **3 months** of ledger: three periods of about a month, each with
     its standard error near 1 point.

## 7. Verdicts

| Question | Verdict | What it would take |
|---|---|---|
| C1, the data | 858 windows, 339 independent, on 92 days since 08-04; hourly regular since mid-September; the phone's 15-minute series since 11-08; Tether daily only | none |
| C2a, the 3-hour direction | **describes only:** no input beats the base rate (about 40% higher), and the history is long enough to say so | a new input (for example Tether intraday, the platforms' order sides), not more weeks of the same |
| C2b, a 3-hour 80% range | **does not hold as registered:** 82%, 82%, then 74% in P3 (the σ band) | a re-registered band (faster σ, heavier tails, or the 15-minute series) tested on fresh weeks, at least one period of today's length (about a month, 100 independent windows); the nearest to feasible |
| C2c, which leg | the dollar 43%, world gold 21%, the discount 36%; by hour: discount in the morning, dollar at noon, world gold from 15:00 | descriptive |
| C3, the stored news | **describes only** on all six tests; the labels are the event type renamed, denials read as claims, copies counted | the specification of section 6, then about 3 months of a ledger before any message line |

**For a /prediction message today:**
- a direction chance cannot be given beyond the base rate;
- a range can be given only as "about 80%", which held 74% in the latest month;
- the news cannot enter.

## 8. Track E, the next 3 hours of 18K: registration (frozen 2026-12-11; nothing run)

**Status.** **Frozen 2026-12-11.** It is approved with four amendments by the main session for the owner: T3 is out;
how a fail is read; the tgju ticks as a cross-check; the export fixed in advance. Nothing has been run on a candidate
input. The power figures come from `rd_te_power.py`
and `rd_te_band_se.py` (`research/data/rd_te/`). They plant synthetic signals into the real outcomes, so they use no
input.

**The stop rule** (the owner, 2026-12-11). Track E's end date is **2027-01-15**. If no input passes E-12's rule by
then (8.6), the work on direction stops, and the effort goes to the size of the move and the fall risk.

### 8.1 Targets and outcomes

**T1, production's readings.**
- 18K as Track C defines it (section 1): the median of the gram platforms read at both ends.
- Origins every hour, 09:00-18:59 Tehran. A window ends at the first reading 170-190 minutes later.
- From 2026-08-04. On hand: 858 windows on 102 days, up 40.4%.

**T2, the phone's 15-minute WallGold.**
- Origins every 15 minutes, at all hours. A window ends 165-195 minutes later.
- From 2026-11-08. On hand: 2,628 windows on 33 days, up 48.5%.

**T3, the funds' 3-hour move: not adopted** (the main session, 2026-12-11). A pass on it would show a lead into the
funds, not into 18K, and 6.11 found that the funds' information stays inside the funds. The count stays at 18.

**The tgju ticks**, saved by the phone from 2026-12-11 (18K, the dollar, Tether, world gold): not a target before the
look, because that would change the count. They serve as a cross-check of T1's window endpoints, and as the data for
any forward confirmation after the look.

**The outcome.**
- Direction: the end is higher than the origin. A tie counts as not higher, and the tie share is reported.
- The band: the 10th and 90th percentiles of the 3-hour change.

**The base M0.**
- Direction: the training share of rises. It is also reported against the hour-of-day share.
- The band: the empirical 10/90 band of the windows that ended in the trailing 20 days (T1) or 7 days (T2).

### 8.2 The inputs, and what is known at the origin

Every input is read at or before the origin's minute. An input known only after the origin is excluded: tgju's daily
candle, the day's CBOE closes, and any news not yet stored by the origin.

| Input | Definition | Its lag at the origin |
|---|---|---|
| c1 world gold | XAU's log change over the 60 minutes before the origin | T1: the same reading's world gold (Kitco), lag 0. T2: the last reading at or before the origin, lag up to about 60 min. HistData's minute file is a cross-check where it exists, ending 2026-11-13 for now. XAU is closed from Friday night to Sunday night UTC, so the input is missing then. |
| c3 Tether | Tether's log change over the 60 minutes before, the median of Wallex, Ramzinex and Tabdeal minute closes | 1 minute, at all hours |
| c4 catch-up | fair value's log change over the 180 minutes before, minus 18K's, where fair = XAU × Tether | as c1 and c3 |
| c5 the gap | g = ln(18K / (XAU × Tether)), ranked among the trailing 30 days' origins. It is the slow lead of 2.1, a 22-day lag at the daily scale. | as c1 and c3 |
| c6 the funds, same hour | the funds' log change over the 60 minutes before the origin, minus 18K's over the same 60 minutes. A same-hour input, not a lead: the funds' trades up to the origin minute. | 0-1 minute. Origins 12:00-17:59 on session days only; missing otherwise. |
| cB the dollar | bonbast's change over the 3 hours before, only when live by production's rule (8.3) | the last reading at or before the origin |
| c7 together | c1, c3, c4, c5 and c6 in one logistic (cB enters only where live) | the longest of its parts |

**The bands.**
- B1: M0's band scaled by Tether's realised volatility over the 3 hours before, relative to its trailing 20-day median.
- B2: the same with world gold.

**The model.** As Track C (section 1):
- a logistic regression, L2, C = 1, on each input's rank among the training windows;
- refitted every week, walk-forward;
- a missing input gives that window M0's forecast. The window still counts, so every input is scored on the same
  windows.

### 8.3 Morning readings and yesterday's dollar (CLAUDE.md, the valuation leg)

- **Measured** (RD_DATA_MAP 3d): 196 of 506 stored readings before 11:00 (39%) and 28 of 235 from 11:00 to 13:00
  carry the previous day's dollar on a day when it later moved.
- **cB** follows production's rule (`analysis/confirmation.py`):
  - before 11:00 Tehran it is not live;
  - from 11:00 to 13:00 it is live only if the dollar has moved since the last reading before 11:00;
  - from 13:00 it is live.
  - When cB is not live, the forecast is M0.
- **Fair value in c4 and c5** uses Tether, which trades at all hours, not the stored dollar. A morning fair is
  therefore not yesterday's.
  - As a sensitivity line, the same is reported with bonbast's dollar where it is live.
- **The target, 18K,** is read from the platforms. Production's deferral of stale quotes applies to it already.
- **Every result is also reported by origin block**: before 11:00, 11:00-13:00, from 13:00. A pass that rests on the
  morning block alone is named as such.

### 8.4 Samples and power, per source

**Sample at the look** (8.5): T1 about 125 days from 08-04 to 01-14, T2 about 68 days from 11-08 to 01-14.

The power of E-12's rule, as the share of 100 simulations that pass:

| True skill | T1 on hand | T1 at the look (about 30 more days) | T2 on hand | T2 at the look (about 30-60 more days) |
|---|---|---|---|---|
| +2% | 32% | 41% | 43% | 39-43% |
| +5% | 87% | 76% | 88% | 87-99% |
| +10% | 100% | 96% | 98% | 100% |

- **Under 50% at a true +2% skill, on every source.** A +2% edge is more likely missed than found.
- **The bands.** M0's coverage has a standard error of 3.5-4.7 points per period on T1 and 3.2-6.5 on T2.
  - A true 80% band lands outside 75-85% with chance 12-44% per period.
  - So coverage cannot be the mark. The bands are judged by the pinball score at 10% and 90% against M0, with
    coverage reported.
- **What would raise the power:**
  1. The tgju ticks, saved from 2026-12-11. They are for a forward confirmation after the look, not this test.
  2. A longer T2. Each month adds about 2,800 windows (about 30 independent a day).

### 8.5 Split, the look and the test count

**The periods**, walk-forward. Each week is fitted on the windows that ended before it.
- **T1:** trains on 08-04 to 08-31. P1 09-01 to 10-15, P2 10-16 to 11-15, P3 11-16 to 2027-01-14.
- **T2:** trains on 11-08 to 11-16. P1 11-17 to 12-05, P2 12-06 to 12-25, P3 12-26 to 2027-01-14.

**One look, on 2027-01-15, on the data to 01-14.**
- Nothing is run before it.
- The data on hand was seen only in Track C, which used a1-a6 on T1: momentum, the dollar, world gold, catch-up with
  the dollar, the gap's rank, and all together. Of these, c1, c5 and cB repeat in a new form, and their T1 result
  is not new evidence. T2's P3 and T1's December are unseen.

**Data needed for the look:**
- **The export from Neon**, run by the main session on 2027-01-15, columns only, fixed now. Times are stored in UTC;
  2027-01-15 00:00 Tehran is 2027-01-14 20:30 UTC. The cache already holds everything to 2026-12-10 21:49 UTC, and the
  overlap is removed by id.
  ```sql
  SELECT id, timestamp, fair_price, premium_percent, world_gold_usd, usd_irr, collection_mode
    FROM market_snapshots
   WHERE timestamp >= '2026-12-10 00:00' AND timestamp < '2027-01-14 20:30' ORDER BY timestamp;
  SELECT p.snapshot_id, p.platform_name, p.price_irr
    FROM platform_prices p JOIN market_snapshots s ON s.id = p.snapshot_id
   WHERE s.timestamp >= '2026-12-10 00:00' AND s.timestamp < '2027-01-14 20:30';
  SELECT source, instrument, observed_at, bid, ask, value, status
    FROM iran_node_readings
   WHERE status = 'OK' AND source = 'wallgold' AND instrument = 'WALLGOLD_18K'
     AND observed_at >= '2026-12-10 00:00' AND observed_at < '2027-01-14 20:30' ORDER BY observed_at;
  SELECT source, instrument, observed_at, detail, payload
    FROM iran_node_readings
   WHERE source = 'tgju_ticks' AND instrument IN ('geram18', 'price_dollar_rl', 'crypto-tether-irr', 'ons')
     AND observed_at >= '2026-12-10 00:00' AND observed_at < '2027-01-15 20:30' ORDER BY observed_at;
  ```
  - The fourth query returns the tgju ticks, one row per symbol per day, saved from 23:30 Tehran (the main session,
    2026-12-11). 23:30 Tehran is 20:00 UTC, so 01-14's save falls inside the usual bound with 30 minutes to spare.
    The end is set one day later so that a save stamped after midnight still counts; rows for days after 01-14 are
    ignored. The ticks are a cross-check only.
- Exchange Tether minutes, fetched here directly.
- The funds' tape through `rd_of`, for c6.
- HistData's December, as a cross-check only.

**The tests:**

| Group | Tests |
|---|---|
| Direction, T1: c1, c3, c4, c5, c6, cB, c7 | 7 |
| Direction, T2: the same | 7 |
| Bands, B1 and B2 on T1 and T2 | 4 |

**18 tests.** The size of each test is measured, not assumed (8.6).

### 8.6 Pass marks

**Per test, E-12's rule.**
- Direction: Brier skill of +2% or more against M0 in 2 of 3 periods, and luck below 5% over the pooled test, from
  500 circular shifts of the input by whole days. Shifting by whole days keeps the hour-of-day pattern.
- Bands: the pinball score at 10% and 90% 2% or more below M0's in 2 of 3 periods, with the same luck test.

**The measured size** (`rd_te_size.py` → `research/data/rd_te/size.txt`). It uses `rd_te_power.py`'s harness
unchanged, on the windows on hand, with no candidate input.
- **A no-skill input** (AR noise with the target's persistence, 200 simulations) passes E-12's rule:
  - on T1, 0.0% of the time (0 of 200; the 95% upper bound is 1.5%);
  - on T2, 1.0% (2 of 200).
  - The skill bar alone fails almost always, because a logistic fitted on noise scores below M0. The median pooled
    skill is -0.4% on both targets.
- **The hour of day as the input** knows nothing but the time of day. It does not pass:
  - T1: skill +1.6 / +0.4 / +1.3%, luck 13%;
  - T2: skill -3.1 / -0.5 / -0.3%, luck 47%.
  - The shift by whole days keeps the hour, so the luck test does not reward seasonality.
- **Over the 7 direction inputs per target**, assuming independent inputs (correlated inputs give less), the chance
  of at least one false pass is 0% on T1, 7% on T2, and 7% on either.
- **For the bands**, the size is measured with the same method before the look, once the band harness exists. If it
  exceeds 10%, the band mark becomes the smallest bar with a measured size of 10% or less, fixed before the look.

**For the stop rule.** An input passes if it passes E-12's rule on T1 or on T2.
- The measured chance of a false pass is about 7% over the 14 direction tests.
- The power at a true +2% is 32-43%; at +5%, 76-99% (8.4).
- A replication on both targets would cut the size to about 0% but the power at +2% to about 14-18%. With the size
  measured this low, replication is not needed, and it is not proposed.

**How a fail is read** (fixed now, given the power). "No input with a Brier skill of +5% or more was found (power
76-99%). A true edge near +2% would have been missed about 6 times in 10 (power 32-43%)." A fail stops the work. It
does not prove that no edge exists.

**What a pass buys.** Only a forward confirmation, under its own registration, with one look at a date fixed in
advance. It does not buy a message line.

**If nothing passes.** The direction work stops on 2027-01-15. The effort moves to the size of the 3-hour move (the
bands, which are scored in any case) and to the fall risk (R3, forward test v3).

## 9. NIGHT's NEXT 3 DAYS block: registration (frozen 2027-01-01, before any run)

**The question** (main session, 2027-01-01). After "60% to close higher" was dropped (RD_DATA_MAP 9.9), the owner judged the
floor alone of no value to the reader. Is there a block, at most two lines, that changes each night for a real reason and
carries no direction call the evidence does not support?

**Common ground.**
- 18K is production's tgju fetch on true dates (`tgju_prod_corrected.json`).
- The outcome is the close on or before the due date, 3 nights later with Friday out (`nightly.trading_nights_after`).
- σ is the calm model's daily volatility (`calm_forecasts_b.json`, X, keyed by the base row's tgju label).
- z = ln(P_due / P_0) / (σ √3).
- Bases run from 2018. **Train:** 2018-2023. **Test:** 2024-01-01 to 2026-10-29, the last calm σ. The record's 49 nights
  (from 2026-11-10) are reported, never used to choose.
- Overlap: rates carry a block bootstrap (blocks of 10 bases, seed 1) and the count of separate episodes where relevant.

**N1. The current range, measured (no choice made).** Edges −1.11 and +1.89 in z (`nightly.Q_LOW`, `Q_HIGH`). Reported:
- the share below the floor, above the high and inside;
- by year, and walk-forward (each year's 10% and 90% z-quantiles learned on the earlier years);
- on the 49 nights, with the stored `floor` and `high`.

**N2. A range scaled to the market's recent speed.**
- rv5 is the root mean square of the last 5 daily log returns of 18K, the last being the base day's own (close_t over
  close_{t−1}; at 21:00 production uses tonight's NOW figure over yesterday's close).
- rv = max(rv5, 0.2 σ), so flat filler-like weeks do not collapse the range.
- σ_w = σ^(1−w) · rv^w, with w in {0, 0.25, 0.5, 0.75, 1}. The edges are the train 10% and 90% quantiles of
  ln(P_due / P_0) / (σ_w √3).
- The speed is rv / σ, put into fifths by the train's quintile thresholds.
- **The choice, fixed now:** on train alone, the w whose largest gap between a fifth's coverage and 80% is smallest. A tie
  goes to the smaller w.
- **Pass marks, on test**, all three:
  1. inside 77-83% overall;
  2. inside 75-85% in the calmest fifth and in the fastest fifth;
  3. the fastest fifth closer to 80% than N1's range with its train-learned edges (w = 0).
- If w = 0 is chosen, N2 is N1 and "faster than usual" carries no range change.

**N3. The dollar, same three days (described only, no test).** 18K higher when the dollar rose over the same 3 nights,
against when it did not. It is not known at 21:00 and may only be printed as what to watch.

**N4. Inputs known at 21:00 that may move the chance of a higher close.** Two are new. The third named in the brief, the
distance of 18K from world price in the dollar of the day, is the panel's `gap`: it failed as b5 in Track B (6.3,
-6.8% / +0.4% / -0.1%) and inside D1 (E-12), so it is not re-tested.
- **N4a, the dollar's last 3 days:** ln(usd_t / usd_{t−3 rows}), tgju's dollar on true dates. Registered direction: a
  rise makes a higher 18K close more likely (positive coefficient).
- **N4b, world gold's move that 18K has not yet followed:** ln(world18_t / world18_{t−3}) − ln(g18_t / g18_{t−3}), where
  world18 is the panel's (the previous day's ounce x the dollar, 750/1000 per gram). Registered direction: positive (18K
  catches up).
- **Model:** a logistic regression on the one standardised input, fit on train. M0 is the train's base rate.
- **Pass marks**, all three:
  1. the train coefficient has the registered sign;
  2. the Brier skill against M0 on test is +2% or more;
  3. the block bootstrap's 5th percentile of the test skill is above 0.
- **Rules counted:** N2 one choice and one verdict; N4 two verdicts. N1 and N3 are descriptive.

### 9.1 Results (`rd_dm_next3.py`, run 2027-01-01; output `data/rd_dm/next3.txt`, sha256 af340919…1367f)

**Samples:** train 1,378 bases (2018-2023), test 808 (2024-01-01 to 2026-10-29).

**N1, the current range (−1.11 / +1.89), measured.**
- Inside the range: 83.3% of 2,186 bases (below the floor 8.5%, above the high 8.1%). Train 84.4%, test 81.6%.
- By year 77-89%. Walk-forward, with each year's own 10% and 90% quantiles learned on the earlier years: 78.8%.
- The record: 39 of 49 inside, with the stored floor and high.

**N2, the speed-scaled range: FAILS.**
- Chosen on train: w = 0.25, edges −0.9731 / +1.5411.
- Test: inside 74.3% overall (mark 77-83). Calmest fifth 73.0% and fastest 73.5% (mark 75-85).
- Its fastest fifth was closer to 80% than w = 0's (64.8%), the one mark it met. So "the range widens with the market" is not shown.

**Described after the run, no choice made.** Production's edges by speed fifth: calm to fast 93.8 / 88.8 / 84.7 / 79.0 / 75.7%
on train, and 87.9 / 83.5 / 81.3 / 84.8 / 71.0% on test.
- In the fastest fifth (rv/σ ≥ 1.635198, train's cut) the range held 75.7% on train and 71.0% on test. The floor showed the same pattern in 9.9.
- The record: 9 of 11 fast nights inside, 30 of 38 others.

**N3, the dollar over the same three days (described).**
- 18K higher: 80.8% when the dollar rose, 29.1% when it did not (train). On test: 80.6% and 27.3%.

**N4: both FAIL.**
- N4a, the dollar's last 3 days: coefficient −0.077 against the registered +. Test skill +0.30%, bootstrap 5th percentile −0.03%.
- N4b, world's move not yet followed: coefficient +0.002. Test skill +0.00%, 5th percentile −0.01%.
- The stated chances barely move, 56-60%.
- The distance from the world price was not re-tested (b5, failed before).
- No input known at 21:00 moves the chance of a higher close.

## 10. Untried ways to guess 18K: review and registration (2027-01-02, Step 1; frozen before any run)

**The question** (the owner, through the main session): with all the data held, is there a method not yet applied that
could guess 18K? No candidate below has been run. Only coverage was counted and the harness's power measured
(`rd_gp_power.py`, no candidate input; `data/rd_gp/power.txt`).

### 10.1 What was tried

"True dates": whether the verdict was re-run on the corrected dates (RD_DATA_MAP 1-2).

| Study | Horizon | Sample | Verdict | True dates |
|---|---|---|---|---|
| 72.3, 12 daily inputs one by one (dollar, Tether, world gold, gap, coin bubble, stock index, rate) | 20, 60 days, against fixed income | 2018-2026 | fails | not re-run |
| E-1 / E-1b, the calm volatility | 20 days, size | 2015-2026 | **passes** | stands |
| E-2, E-3, leaving gold on calm (108 variants) | policy | 2018-2026 | fails | not re-run |
| E-4, slow anchors | 60, 120 days, against fixed income | 2015-2026 | the dollar's acceleration passes at 60 days, small; at 3 days it fails (B1) | not re-run at 60 days |
| E-5, R3, the risk of a 10% fall | 40 days | 2018-2026 | **passes** on ranking; its probability is miscalibrated | stands (it failed on the old dates) |
| E-6, E-8, leaving gold on R3 | policy | 2018-2026 | fails | E-8 fails, 0 of 3; E-6 not re-run |
| E-7, GDELT added to R3 | 40 days | 2018-2026 | fails | not re-run |
| E-9, labelled news | 40 days | 328 of 600 days labelled when last recorded | not run | - |
| E-10, the funds in session and NAV | - | waits for 60 sessions; its part (d) became the funds' week | not run | - |
| E-11, quantile models on 14 inputs | 3, 7 days, range | 2018-2026 | fails against B0 | not re-run |
| E-12, GARCH, error correction, boosted trees, combination, logistic | 3, 6 days, range and direction | 2018-2026 | fails against B0 and the base rate | stands |
| Fair-value lag, daily | 1 day | 2014-2026 | not shown (+0.05 / +0.08) | stands; after 3%+ gaps too few days |
| Fair-value lag, hourly (SP-D 10) | 1 day | 62 days of 2026 | +0.3-0.4% after a 1% move, under the 0.5% fee | not affected |
| Tether over the weekend | 1 day | 144 weekends | not shown | the old signal fell |
| The funds' flow, a day ahead | 1, 5, 20 days | 2018-2026 | no lead; the five-day inflow (L1) is judged to 2027-12 | the old lead was the date shift |
| The funds' premium over NAV (42.5) | 20 days | 2019-2022 | describes only | not re-run |
| The central bank; keyword events | 3-20 days | 44 episodes; 2023-2026 | not shown | stands |
| Chart patterns | to 2 months | 20 flags since 2014 | the flag reached its target 15 of 20 against 48 in 100: kept, a target and not a daily call | stands |
| Order flow H1-H4, the value area (R11) | 1-3 days, a week | 1,978 and 2,210 sessions | fails; R11 not testable | stands |
| R24, close against 20-day volume POC | 20 days | unseen span | Ayyar replicates (+0.21), Tala weakens | stands |
| R25, patterns inside the funds' session | the session | unseen span | replicates, and says nothing of 18K | stands |
| Track B, dollar acceleration, zone, Tether's premium, gap, all | 3 days, a week | 2018-2026 | fails | stands |
| Track C, momentum, dollar, world gold, catch-up, gap, news | 3 hours | 858 windows | fails; its range held 74% in the last period | not affected |
| Section 9, the dollar's 3 days, world's unfollowed move, a 5-day speed range | 3 days | 2018-2026 | fails; B0's range holds 8 in 10 | stands |

**What stands is about size, not direction:** the calm volatility, B0's range, R3's ranking.

**Calendar effects, ready-made time-series models and post counts as a signal of size were never tested.** GDELT's world
coverage was, against 20-day moves and R3; the Iranian channels' counts were not.

### 10.2 The candidates, and why each is in or out

1. **The evening and weekend fair value (exchange Tether x world gold): out.** It cannot be asked honestly on data to
   2026-08-03.
   - tgju's 18K stops in the afternoon (11:00-17:00 on the one day whose ticks were read, 2026-12-10). We hold no evening
     18K price before 2026-08-04.
   - tgju's next open does not help: since 2024 it is the previous close (median gap 0.01-0.03%).
   - So a lead could not be told from an old price. WallGold quotes all evening, and a reader at 21:00 pays that price.
   - Track E asks this same question on prices a reader could trade (c3, c4, on T1 and T2), on 2027-01-15.
2. **The same after gaps of 3%+: out.** 79 days in all, already looked at, and the same trap.
3. **A range from intraday volatility: in (S1).**
4. **Calendar effects: in (S3),** without the weekday and without Nowruz itself. tgju has no Saturday row before 2023-10
   and about a quarter of the re-dated rows are uncertain by a session, so a weekday test would test the dating. Nowruz
   comes once a year: nine cases.
5. **Chronos, TimesFM: out, held in reserve.** They read only 18K's own past, which E-12's GARCH and trees already read.
   Their training data may hold gold and currency series of our test years, so only the days after each model's training
   cutoff would be clean. They need a download. Nothing here says they would beat B0.
6. **The count of news posts: in (S2),** as a signal of size.
7. Considered and left out: FOMC days (eight a year, and world gold is about a fifth of 18K's short moves, C2c); the melted-gold
   price (18K is quoted from it, the same day); the gap between Tether exchanges (inside Tether's volatility).

### 10.3 Common rules

- **18K:** production's fetch on true dates (`e8_prod/panel.json`). Every input and every outcome ends by **2026-08-03**.
  Track E's windows are not touched.
- **Horizon:** 3 rows ahead, as E-12. Walk-forward by year 2018-2026. P1 2018-2020, P2 2021-2023, P3 2024 to 2026-08-03.
- **The cut:** inputs stop at 17:00 Tehran on the base day, so nothing in them is newer than 18K's own last price.
- **Pass mark:** +2% in 2 of 3 periods, and luck under 5% from 500 circular shifts of the input (at least 60 rows).
- **One configuration each, one run each.**

### 10.4 S1, a range from intraday volatility

- **What it knows that tonight's price does not:** how violently Tether, world gold and the funds traded inside the day. The
  calm model reads daily closes.
- **Sources,** each giving one realised variance a day, over the 24 hours to the cut:
  - world gold: squared 15-minute log moves (`rd_of/xau_15m_hd.json`), 60 or more in the window;
  - Tether: squared hourly log moves, per exchange, the median of Wallex, Ramzinex and Tabdeal; 18 or more hours that
    traded; from 2021-04;
  - the funds: the mean squared 5-minute log move inside the session, up to the cut, mean of Ayyar and Tala (`quote_*.json`).
- **The input:** v = the mean over the sources present of ½ ln(RV1 / RV60) + ½ ln(RV5 / RV60). RV1, RV5 and RV60 are the means
  of the last 1, 5 and 60 valid days; 30 valid days are needed; RV1 is floored at 0.05 RV60. No source: B0's own width.
- **The model:** B0 with σ multiplied by exp(b v). v is standardised on the training days and clipped at ±3. b is one of 0, 0.1,
  ..., 0.8, chosen with the 10/50/90 percentiles on the training days by pinball loss.
- **Scored by** the pinball loss against B0. **It must also** keep 75-85% inside in each period.
- **Reported, not deciding:** the width against B0's; coverage by fifths of v; the same with every input a day older.
- **The likeliest way it fools us:** a late close. Volatility after 18K's last price would "widen" a range whose move has already
  happened. The cut is there for that; if the day-older version loses more than half of the gain, a pass is named as such.

### 10.5 S2, the count of news posts as a signal of size

- **What it knows:** how busy the news is, before its meaning is read.
- **The input:** for each of khabarfouri, betasahm1, bourse24ir and bidarbourse, text posts in the 24 hours to the cut. v = the
  mean over channels of ln((count + 1) / (median of the 28 days before + 1)), for channels whose median is 10 or more. Al
  Jazeera is not used: it waits for the news wing. All channels silent: missing, B0's own width.
- **Model, score, pass mark and coverage:** as S1.
- **The likeliest way it fools us:** the channels go quiet when the internet is cut, which is when prices move most, and posts
  deleted since are missing. Silent days are counted and reported.

### 10.6 S3, the calendar and the direction

- **What it knows:** the date. No stale price can enter.
- **The marks** (0 or 1, on the base day):
  - Muharram or Safar: fewer weddings, registered **lower**;
  - Esfand, the month before Nowruz: registered **higher**;
  - day 26 or later of a Jalali month, when salaries are paid: registered **higher**.
- **The model:** one logistic on the three marks (L2, C = 1). M0 is the training days' base rate.
- **Scored by** the Brier skill against M0. **It must also** show the three signs as registered over the whole record.
- **Dates:** the lunar month is arithmetic, within a day or two of Iran's sighted one.
- **The likeliest way it fools us:** nine years are nine Muharrams and nine Esfands. One or two violent years can make a season.
  The result is given year by year.

### 10.7 Size and power, measured before the run

| Test | No effect | Chance of passing if the effect is real |
|---|---|---|
| S1, S2 (range) | 0 of 100 pass | a true gain of 2%: 40%; 3.5%: 100% (30 of 30); 5%: 100% |
| S3 (calendar) | 0 of 60 pass | the three marks moving the chance of a rise by 10 points: 15%; 15 points: 80%; 20 points: 100% |

- **What a fail would have missed:** for S1 and S2, a loss 2% lower or less, more often than not. For S3, seasons worth about
  10 points or less.
- The planted S3 effects are independent from day to day; a real season is not, so its power is somewhat overstated.

### 10.8 Could a reader use it at 21:00 on WallGold, after the 0.5% fee?

- **S1, S2:** a range is not a trade, so no fee applies. NOW's price stood a median 0.04% from tgju's close on the record's nights
  (RD_DATA_MAP 9.9), so the band can be put around tonight's price.
- **S3:** the marks are known years ahead. Reported beside the verdict: the mean 3-day move on the marked days against the rest.
  A difference under 0.5% is named true but not tradable.

### 10.9 The count

- Registered verdict rules so far: 115 (section 78 of the handoff), E-9 4, E-11 2, E-12 5, Track A 38, Track B 16, Track C 12,
  section 9 3: **195**. With S1-S3, **198**. The six of E-9 (not run) and R11 (not testable) are inside it.
- Beside them: about 167 of October's three sections and 72.3's 24 cells. Track E's 18 and L1 wait.
- **How a pass is read:** as a candidate for the nightly record. It goes into no message before new nights confirm it.

### 10.10 Disclosed for Track E

Section 9 (N3, N4a, N4b) and RD_DATA_MAP 9.9 set the dollar, and N4b world gold, against 18K on daily closes up to 2026-10-29 and
2026-11-09. That reaches past 2026-08-03 into T1's first two periods, at a 3-day scale. No 3-hour window was read, and N4b, the
nearest to c4, was nil. Track E's registration is unchanged; its report must name this.

### 10.11 Choices made while writing the script, before any result (2027-01-02)

The registration left these open. They were fixed after looking at the inputs' coverage only (`rd_gp_tests.py inputs`,
`data/rd_gp/inputs.txt`); the code was then tried on scrambled outcomes (18K's moves permuted), never on the real ones.

- **17:00 is Tehran's own clock:** UTC+4:30 in summer until 2022, UTC+3:30 otherwise.
- **S1, a move** joins two consecutive traded bars at most 2 hours apart (world gold) or 3 hours (Tether), so weekends and holes
  give none. Bars are stamped at their end. Tether's hours are those with volume.
- **S1, the last valid day** may be up to 4 days old (a weekend); older, the source is absent that day. RV60 includes the last day.
- **S1, the funds** need 6 five-minute moves in the session; a fund without them is left out of that day's mean.
- **S1's "a day older":** every input as it stood at 17:00 the day before.
- **S2, a single silent channel counts as it is** (a count of 0). Only when every channel in use is silent is the day missing. The
  28 days before are calendar days. Posts held twice are counted once, by their number.
- **Training** starts at the first calm forecast, 2015. An absent input gives B0's own width (S1 before mid-2016, S2 before 2017).
- **Luck:** 500 different circular shifts, seed 1. A tie counts against the test.
- **S3's signs** are read from one fit on every base from 2015 to 2026-08-03.
- **Calm, normal, fast** (quiet, normal, busy for S2): the lowest fifth, middle three and highest fifth of the test's own input on
  the scored days.
- **Reported as the main session asked** (2027-01-02), deciding nothing: the widths on those days; S1's sources by period; S2's
  silent days and 18K's move on them; S3's marks alone, year by year.

### 10.12 Results (run once, 2027-01-02, script at 844339f; outputs `data/rd_gp/s1.txt`, `s2.txt`, `s3.txt`)

sha256: s1 eddea3f9…63e772, s2 36a2577a…7b7f29, s3 0ffb111e…7a9675. 2,896 bases, 2,169 scored (737 / 694 / 738).

| Test | P1 / P2 / P3 | Luck | The third mark | Verdict |
|---|---|---|---|---|
| S1, intraday volatility | +0.00 / +0.00 / +0.00% | 58% | inside 76.5 / 81.8 / 78.7%: kept | **FAILS** |
| S2, post counts | +0.00 / +0.00 / +0.00% | 63% | inside 76.5 / 81.8 / 78.7%: kept | **FAILS** |
| S3, the calendar | -0.64 / +0.46 / +0.29% | 5.0% | Muharram-Safar's sign is against | **FAILS** |

**S1 and S2 are exactly nil for a reason:** in each of the nine years the training days chose b = 0, no scaling. The band is B0's
on every day, so its widths, coverage and day-older version are B0's too. No pass rests on a change of sources.
- **Median width by S1's days:** calm 6.68%, normal 6.85%, fast 7.47% of the price, the same for both bands. 18K's median
  absolute move: 1.60 / 1.73 / 1.94%. B0 already widens with the market, by less than the market does: inside 82.9% on calm
  days, 77.4% on fast.
- **By S2's days:** quiet 7.02%, normal 7.04%, busy 6.72%. Quiet days were the ones B0 held least (73.9%), the reverse of what was
  registered.
- **S1's sources, days of each period:** P1 gold 735, Tether 0, funds 734 of 737; P2 694, 599, 692 of 694; P3 736, 738, 722 of 738.
- **S2's silent days** (one channel or more): P1 16, P2 3, P3 21, of which 7 missing outright. 18K after them: P1 75% higher (64% on
  the other days); P2 3 of 3; P3 48% (60%), with a median absolute move of 0.01%. That last figure is not calm: see below.

**S3's marks alone,** 2015 to 2026-08-03, against the 1,788 unmarked days (56.5% higher, +0.48% in 3 days):

| Mark | Days | Higher | Mean 3-day move | Against unmarked |
|---|---|---|---|---|
| Muharram-Safar | 449 | 58.6% | +0.47% | -0.02 points |
| Esfand | 252 | 59.5% | +0.61% | +0.13 points |
| the month's end | 519 | 63.8% | +0.91% | +0.42 points |

- **The month's end** was higher more often than the rest of its year in 9 of 12 years, not in 2016, 2020 and 2026. It was one of
  three marks, its luck alone was not tested, and +0.42 points is under the 0.5% fee. A lead, and not tradable by itself.
- Year by year: `s3.txt`.

**What the fails would have missed:** S1 and S2, a true gain of 2% more often than not; S3, a season of 10 points or less.

**A defect in the 18K record, found here** (`rd_gp_frozen.py`, `data/rd_gp/frozen.txt`, sha256 a4bc2ce8…185a35). tgju's 18K stood still
in 2026 for 12 rows (01-10 to 01-22), 13 (02-28 to 03-14, already in SP_D_HANDOFF's war table) and 8 (03-26 to 04-04). The closes
after them: +3.1%, -15.9%, +2.3%.
- Every study with P3 counts those rows as calm days.
- It barely moves the next3 range: inside 83.3% → 83.2% (all), 81.6% → 81.1% (2024-2026). The claim stands.
- Its effect on the calm volatility and R3: measured in 10.13.

**The count is now 198.** Nothing passed, so nothing goes to the nightly record.

### 10.13 The standstills of 2026 in NIGHT's range and in R3 (measured 2027-01-02)

`rd_fz_frozen_effect.py`, its choices written before any result (64e20ba). It runs main's own code (fa01250) on the inputs of
forward-ledger (a90d6b6), and gives the latest line back exactly: 2026-12-31, sigma 1.462579%, R3 14.5823%. Outputs
`data/rd_fz/`: range.txt sha256 d803914c…0d0d44, r3.txt 703f17fe…fd2227, still.txt b241d6e6…5fab17.
- **Left out:** 33 rows go, the still days and the first move after each stretch. **Joined:** 30 rows go, that move is kept.
- **R3 was run twice.** The first run did not cut the panel at the registered 2026-10-29 (P3 +16.6% on 807 days as it is, +8.7%
  left out; kept as `r3_run1_uncut.txt`, fca43bb7…49f04c). The cut was added and the registered +13.3% on 771 days came back.

| | As it is | Left out | Joined |
|---|---|---|---|
| Calm sigma, 2026-12-31 | 1.463% | 1.383% | 1.480% |
| The range's edges | -2.8% / +4.9% | -2.6% / +4.6% | -2.8% / +5.0% |
| R3's latest reading (the calm series remade) | 13.7% | 12.9% | 13.6% |
| R3, P3's Brier skill | +13.3% (771 days) | **+4.3%** (738) | +11.6% (741) |

- **R3's pass rests on the March 2026 war.** P1 (+5.4%) and P2 (+4.7%) do not change, so R3 passes +5% in 2 of 3 only through P3.
  Left out, P3 is under the bar and R3 passes 1 of 3. Joined, it still passes. On the days "left out" keeps, R3 as it is scores
  +11.0%.
- **Left out is not the truer figure.** It removes a real fall of 15.9%, which reached the record late. It shows how much hangs on
  one event.
- **A new standstill would go unseen.** The forward line is written with a new date each day, and production checks only that date
  (`main._calm_sigma`). The flat-candle filter needs open = high = low = close, and these candles jitter by 0.01%. With 1 to 13
  still rows added to today's panel the low edge stays between -2.5% and -3.2%. In January 2026 sigma rose, from 2.0% to 3.9%.
  Runs of 4 or more still closes since 2018 are these three only (`rd_gp_frozen.py`).

### 10.14 The calm model's own test without the standstills (measured 2027-01-02)

`rd_fz_calm_test.py`, committed before its one run (2b74155); `data/rd_fz/calm_test.txt`, sha256 34b126ed…2b0a93. As it is, it gives
back all twelve figures of RD_DATA_MAP.md 2.2. P1 and P2 are the same in every version: H against P +17.6 / +19.0% (E-1) and -4.5 /
+24.3% (E-1b), X against H -11.1 / +24.9% and -4.7 / +28.0%. So X passes its 2 of 3 only through P3.

| P3, squared error lower by | E-1: H vs P | E-1: X vs H | E-1b: H vs P | E-1b: X vs H |
|---|---|---|---|---|
| As it is | +21.1% pass | +18.0% pass | +19.7% pass | +20.7% pass |
| Left out | +21.4% pass | **-6.1% FAIL** | +18.2% pass | **+3.5% FAIL** |
| Joined | +14.9% pass | **-3.5% FAIL** | +14.8% pass | +9.2% pass |
| Left out, untouched days only | +22.7% pass | +11.0% pass | +16.3% pass | +20.5% pass |

(Pass or fail is the whole test's, 2 of 3 periods.)
- **Left out removes the 33 rows only** (chosen before the run). Days whose windows reached them stay scored, the windows closing
  over the gap. Of E-1b's 791 scored days in P3, 149 are touched: 79 by the 20 days ahead, and 45 / 79 / 128 by the 5, 20 and
  60-day inputs (one day can be in several). Of E-1's 591: 107.
- **The fail comes from the touched days that stay.** On the 642 untouched days X beats H by 18 to 21% in every version. So X's
  advantage is shown in ordinary months, and is not shown around the two shocks of early 2026.
- **H, the same model on 18K's own volatility alone, passes in every version.** Only the extra inputs' gain is in doubt.
- **NIGHT does not lean on X beating H.** Its edges need sigma's level to be right. From 2018, 2,240 days, 3 rows on, as it is:

| Sigma from | Inside both edges | Above the low edge (printed 90%) |
|---|---|---|
| X, production's | 81.0% | 90.0% |
| H | 80.2% | 90.1% |
| P, the last 20 days | 81.7% | 90.8% |

  (81.0% is not 9.1's 83.3%: that one counts 3 trading nights, on the earlier calm file.)
- R3 takes X as an input, and V3-E1 judges X against H on new days. Neither is changed here.

## 11. S, a switch between X and H: registration (2027-01-02, written before any run)

The owner's idea: X, the calm model with its extra inputs, in ordinary times; H, 18K's own volatility, in a shock. Measurement only: X
stays in production whatever comes out. One configuration, one run (`rd_sw_switch.py`).

**Not blind.** The period figures of X against H are known (10.14): -4.7% in P1, +28.0% in P2, +20.7% in P3. So is the fact that
X lost on P3's touched days, which is where the idea comes from. The speed cut was drawn from 2018-2023, on another target. P1 and
P2 were not looked at by shock, so they weigh more: see mark 3.

**11.1 The switch.** Known at the day's close, arithmetic only.
- **Speed** = max(rv5, 0.2 σ) / σ. rv5 is the root mean square of 18K's last 5 daily log moves, σ = exp(X), X made walk-forward. **Fast
  day:** speed of 1.635198 or more (section 9, N2, unchanged).
- **How long:** a day is in shock when any of its last 20 rows, itself included, was a fast day. So a shock ends 20 rows after the
  last fast day.
- **Why 20, by argument:** the idea is that the extra inputs mislead while the shock is inside them. Four of the seven (the
  dollar's and Tether's volatility, GVZ's change, the coin premium's move) look back 20 rows, so the shock has left those four after
  20, and the forecast itself is for 20 rows. Two are levels (GVZ, VIX) and have no window. One looks back 60 (the efficiency ratio);
  60 would keep the switch on for most of a year after two shocks. No other length is tried.
- **A weakness seen before the run:** the cut is the top fifth of 2018-2023's days, not a rare event. With a 20-row tail the switch may
  be on for much of the time. Its share of days is reported. It is not tuned.
- **S** = H on a shock day, X on every other.

**11.2 The comparison.** E-1b's target, periods and panel (to 2026-10-29), the days that have P, H and X. Two versions: as it is, and
left out (10.13's 33 rows). **S passes when, in both versions:**
1. its squared error is 5% or more below X's in 2 of 3 periods;
2. it is not above H's in any period;
3. added: it is not above X's in P1 or in P2, so the seen period cannot carry a pass over a loss in the others;
4. added: luck is under 5%. The switch's own on/off series is shifted in a circle over the scored days, 500 times (seed 1, shifts
   of more than 60 days), and the share of shifts whose pooled gain over X is as large is the luck. It asks whether the switch picks the
   right days, not whether H is good on any days.

**11.3 Reported, deciding nothing.**
- **Episodes:** an episode is an unbroken run of shock days in the panel. For each: its dates, its scored days, and X's squared error less
  H's, summed (positive: the switch helped). The share of the gain that the best one and the best two hold.
- **Before and after:** over each period, the sum of X's squared error less H's on (a) the 21 rows before an episode's first day,
  whose outcome reaches into it and which no switch can see, (b) the shock days, (c) the rest. And for 10.14's touched days, left
  out, by their own classes: touched ahead only, by the inputs only, by both.
- **The reader's range:** edges -1.11 / +1.89 x sigma x the root of 3, 3 rows on, sigma from S and from X: the share inside, the share above
  the low edge and the median width, on all days and on shock days, from 2018.

**11.4 A news-based switch (no run).** Answered in the results, from the episodes' dates and the channels' depth.

**The count is 199 with this rule.**

### 11.5 Results (run once, 2027-01-02, registration and script at 744bd1e; `data/rd_sw/switch.txt`, sha256 7e38d571…9b7441b)

The code was tried on shuffled outcomes after the commit and before the run. **S FAILS, in both versions.**

| S's squared error against | P1 | P2 | P3 as it is | P3 left out |
|---|---|---|---|---|
| X (mark: +5% in 2 of 3) | +3.8% | -23.9% | -20.0% | -2.3% |
| H (mark: never worse) | -0.7% | +10.8% | +4.8% | +1.3% |

- P1 and P2 are the same in both versions. Luck 52% and 40% (mark: under 5%): the switch picks the days no better than chance.
- **The idea runs the wrong way.** X beats H by more on shock days than on the others: +31.6% against +23.6% in P2, +23.4% against
  +15.1% in P3 as it is. Left out, P3 shows no difference (+3.6% and +3.5%). In P1 X is worse on both (-4.9%, -3.8%).
- **The switch is not a rare-event switch.** It is on for 65% of the scored days (70 / 59 / 69%). The cut is a fifth of ordinary days
  and the 20-row tail joins them. A rarer shock was not tested, and testing one now would be a second try on the same days.

**Episodes:** 32 from 2018, as it is. The switch helped in 10 and hurt in 22. Net: X's error is lower by 48.4 (gains 31.2, losses 79.7).
Two episodes hold 86% of the gains: 2026-04-29 to 09-19 (17.5) and 2017-12-31 to 2018-10-31 (9.3). Left out: 31 episodes, 11 helped, and
the same two hold 66%.

**What no switch can see:**
- **10.14's touched days, left out** (116 days, X's error higher than H's by 16.8 in all): touched only by the days ahead +2.7 (16%, 21
  days), only by the inputs +8.8 (52%, 66 days), by both +5.3 (32%, 29 days). So about a sixth of that loss falls purely before the
  shock. The switch was on for 60 of the 116.
- **In general X does not lose before a shock:** on the 437 days whose outcome reached into a new episode X's error was lower than H's
  by 36.0.

**The reader's range,** 3 rows on, from 2018, as it is:

| | Inside, X → S | Above the low edge | Median width |
|---|---|---|---|
| All 2,240 days | 81.0% → 81.4% | 90.0% → 90.2% | 7.52% → 8.06% |
| The 1,447 shock days | 80.1% → 80.7% | 89.4% → 89.6% | 7.48% → 8.30% |

A wider range for almost the same hits.

**A news-based switch** could not be tested fairly on the past: a language model already knows how 2018 to 2026 went, our general-news
channel starts in 2018-06 and fell silent in both shutdowns of 2026, and what gain there was sits in two episodes. It could only be
judged forward, on a rule frozen first, and at about four episodes a year (by this switch's loose count; true shocks are rarer) that takes
years.
