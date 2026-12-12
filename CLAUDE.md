# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project purpose

Gold Premium Monitor is a decision-support analytical intelligence system for the Iranian 18K physical-gold market. It combines Iranian gold-platform prices, XAU/USD, USD/IRR, fair-price calculation, premium/discount ("Bubble") behavior, momentum, market structure, deterministic regime detection, historical/news context, and a forecast pipeline. **It is not an autonomous trading bot and does not execute trades.**

## Required reading order (do this before implementing anything)

This repo's documentation is itself a strict authority hierarchy. A new session must reconstruct state from the repo, not from conversation memory:

```
.project_state.json      (machine-readable state: branch, tags, production, open items)
→ PROJECT_MEMORY.md       (the system as it runs — highest authority)
→ SP_D_HANDOFF.md         (the current sprint: its sub-sprint table, then the latest sections)
→ PROJECT_OPERATIONS.md   (runtime/scheduler/Cloudflare/cron-job.org control plane, health check, node)
→ LESSONS_LEARNED.md      (the defect patterns met in production)
→ skills/                 (operating rules; load only what's task-relevant)
→ relevant source / tests / KPI / sql
```

When docs conflict, `PROJECT_MEMORY.md` wins, then executable evidence (tests/KPI/production DB state) outranks any prose. Do not create new top-level status/architecture docs — update the existing authority file instead (see `DOCUMENTATION_INDEX.md` for exact ownership per file). Superseded documents are in `archive/`, unchanged, so a handoff's citation still resolves; nothing there describes the current system (consolidated 2026-10-16, `SP_D_HANDOFF.md` §37.9: `Prompt_Guide.md`, `PROJECT_ORCHESTRATION.md`, `MASTER_PLAN_STATUS.md`, the C.14 and UPDATE v1 files, and the old `PROJECT_MEMORY.md` as `archive/PROJECT_MEMORY_HISTORY.md`).

`skills/` load order for a fresh session: `core-engineering.md` → `repository-onboarding.md` → `sprint-execution.md` → then only the specialist skill for the current task (`market-analyst.md`, `telegram-product.md`, `data-and-neon.md`, `llm-news-intelligence.md`, `validation-and-release.md`, `branch-management.md`).

## Commands

Run everything from the repo root (test/KPI files use relative `sys.path.insert(0, "src")` or path relative to `__file__`).

Run the app locally (manual `/Update`-style run):
```
python src/main.py
```

Run a single test or KPI file (run directly — not via pytest):
```
python tests/test_momentum.py
python kpi/kpi_pre_sp_c14c.py
```

Run the entire KPI suite (32 files) — this is the regression check before calling any phase complete:
```
python kpi/run_all.py
```

It runs each suite in an isolated subprocess against an in-memory database and forces UTF-8 for child output. That last part matters on Windows: the KPI scripts print status emoji which raise `UnicodeEncodeError` under the console codepage *after* assertions pass, making a passing suite report as failed. Prefer the runner over invoking files individually.

Run the unit tests (22 files in `tests/`, one folder since 2026-10-16; `src/tests/` was merged into it):
```
python tests/run_all.py
```

Compile check (also run in CI):
```
python -m compileall src
```

Install deps:
```
pip install -r requirements.txt
```

CI workflows (`.github/workflows/`):
- `kpi-suite.yml` — full KPI suite + unit tests + `compileall`, on `main`, SP-C and SP-D pushes, PRs, and manual dispatch. Never given `DATABASE_URL`, so it cannot reach production Neon. Safe to run freely.
- `gold-monitor.yml` — the live app (`src/main.py`). Every run of it is production. Since 2026-11-04 its secrets (`DATABASE_URL`, `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID`) live only in the `production` environment, which admits `main` alone: a run from any other branch is refused before it starts, and no other workflow can read them (KPI E0-5, `PROJECT_OPERATIONS.md` §19). `GROQ_API_KEY` is still a repository secret: any branch can read it, and it opens no production data.
- `forward-test.yml` — the forward test's daily line (`research/engine_today.py`), version 3 since 2026-12-12 (E-1b's calm forecast and E-5's R3 on the panel of true dates, `RD_DATA_MAP.md` 2.3; version 2's ledger closed with one line), started when the 06:00 Tehran run finishes; no secret; it commits only to the branch `forward-ledger`, which is never edited by hand (`PROJECT_OPERATIONS.md` §18).

Required environment variables (see `.github/workflows/gold-monitor.yml` and `src/database/connection.py`, `src/alerts/*`): `DATABASE_URL`, `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID` (email was removed on 2026-11-04: Telegram is the only channel, `SP_D_HANDOFF.md` §92). `SCHEDULED_RUN=true` switches `src/main.py` from the lightweight UPDATE path into the full scheduled Analysis path.

## Architecture

### Two frontend wings (must stay architecturally separate)

**Live Wing** — user-triggered, current-state only, lightweight:
```
Telegram /Update → collect → validate → minimum calculation → current deterministic state → Telegram
```
Must NOT execute the full scheduled Analysis pipeline just to answer a user request.

**Analysis Wing** — scheduled (external `cron-job.org`, not GitHub's native `schedule`), builds the long-term historical/analytical record:
```
scheduled window → canonical observations → technical structure → regime
→ analysis_snapshots → outcome_evaluations → evidence package → interpretation
→ feature intelligence → analytical read model → downstream consumers
→ C.14A candles → C.14B forecast → C.14C forecast resolution/human review/audit
```

Partly parked since 2026-10-16 (owner: to be rethought, not retired; `SP_D_HANDOFF.md` §37.2): `config.analysis_wing` turns off the evidence package, interpretation, features and read model, the C.14A candles and the C.14B forecasts, which nothing a reader sees reads. The snapshot's core and each new snapshot's first outcome evaluation still run; the hourly outcome backfill is paused by `config.analysis_wing.outcome_backfill` until the decision layer is decided (owner, 2026-12-11; `SP_D_HANDOFF.md` 125.4 #6, 129.7). Their contracts are in `archive/`; read them before bringing a part back.

### Layered data-flow contract

```
FACTS (raw observations) → EVIDENCE (validated package) → INTERPRETATION (structured explanation)
→ FEATURES (deterministic model-ready artifacts) → READ MODEL (normalized downstream contract)
→ DECISION (current deterministic BUY/WAIT/SELL authority) → FUTURE PREDICTION (model output only)
```

Ownership: Collectors collect. Calculators calculate. Intelligence interprets. Feature builders derive. Read models organize. Presentation formats. Persistence stores. `UNKNOWN` / `INSUFFICIENT_DATA` are valid, preferred outputs over fabricated values.

### Time

Everything stored is UTC; everything displayed or grouped by day is Iran local time.
`src/timeutil.py` holds the single fixed UTC+3:30 offset (Iran abolished DST in 2022,
and the tz database is not reliably present on every runner). Grouping by the stored
UTC date cuts each Iranian day at 03:30 local — use `local_date`.

**`datetime.now()` must not appear anywhere in `src/`**, and `kpi_coherence.test_19`
enforces that. It returns the runner's local time while every stored timestamp is
UTC, so a filter written against it is correct only while the runner happens to be
UTC. CI runners are, which is exactly why 74 such calls survived across 14 modules
until SP-C.16. Use `datetime.utcnow()`.

### Shared tolerances

`src/tolerances.py` holds `UNCHANGED_DEADBAND_PP` and `COMPARABLE_BAND_FRACTION`, one
definition each, for the same reason `timeutil` holds one definition of time. They
existed as six constants under four names across four modules until SP-C.16. Import
them; do not restate them. `kpi_coherence.test_20` fails on a local redefinition.

### Valuation basis

The discount shown to a reader rests on WallGold's price alone (`platforms.INDEX_PLATFORM`; owner, 2026-11-08, "no, just
wallgold", `SP_D_HANDOFF.md` section 106). There is no backup: a reading without WallGold has no discount and says so
(`kpi_coherence.test_76`). Until then it was the mean of the three cheapest gram platforms. Since 2026-10-29 the gold-product platforms
(HoorGold and Parasteh; Eligold and MioGold until they were dropped on 2026-11-08), which are
jewellery galleries' prices and often frozen, are shown apart and enter no discount, its record, the push or the BUY confirmation. One
definition, `src/platforms.py`; `kpi_coherence.test_65` holds every reader to it
(`SP_D_HANDOFF.md` section 65). `market_snapshots.premium_percent` is
computed from the single cheapest gram platform (rows stored before 2026-12-12 used every platform, galleries
included; `kpi_coherence.test_78`, `SP_D_HANDOFF.md` 129) and is what the decision engine,
`outcome_evaluations` and `analysis_snapshots` consume. This split is deliberate and
documented in `SP_C_HANDOFF.md` section 15.1 — do not compare a displayed discount
against a stored one without accounting for it, and do not "fix" one to match the
other without the phase and approval that change requires.

### The deep-discount level

`Deep discount` appears in UPDATE, in ANALYZE and in the push, and it is one number.
It is resolved by `analysis/bubble_position.deep_discount_threshold()` at
`DEEP_DISCOUNT_PERCENTILE` over the pool returned by `reference_readings()` — settled
days, user rows excluded, and since 2026-12-12 the morning readings that still carried yesterday's dollar
(`analysis/morning_dollar.py`; they stay stored, `kpi_coherence.test_81`-`82`, `SP_D_HANDOFF.md` 129). `analyze_report.DEEP_ZONE_PERCENTILE` and
`push_trigger.FIRE_PERCENTILE` are aliases of that constant, not independent copies.

Until 2026-09-21 each surface chose its own rank and the same words carried 3.29% and
3.70% on the same day. Do not reintroduce a local rank, a local percentile formula, or
a second pool for this quantity — `kpi_sp_c4.test_23c` and `kpi_sp_c6.test_24d` read
the source to stop it. The rule: **the number a reader is shown is the number the
system acts on.** See `SP_C_HANDOFF.md` section 24.

`Bigger than X%` is a different question — it ranks the current reading and gates
nothing — so it keeps the scheduled-preference pool of `resolve_relative_valuation`, less the same stale
mornings.
That difference is deliberate and documented; it is not drift to be tidied up.

Thresholds that get compared against readings (`fire_at`, `rearm_at`, the deep-zone
threshold) are never rounded: gaps land on values like `8.999999999999996`, and
rounding to `9.0` excludes the readings the threshold was drawn from. Round at render.

### Cross-cutting coherence

`kpi/kpi_coherence.py` is the only KPI that checks modules **against each other**.
Every other file checks one module or one surface against the market, which is how 25
passing files coexisted with `Deep discount` meaning 3.29% in one message and 3.70% in
another. When you fix a defect that spans two modules, the assertion belongs there.

It also carries `ACCEPTED`, the register of divergences that are real and deliberately
unfixed — each naming what diverges, why, and the document that records it. **An entry
whose divergence has been fixed fails the suite**, which forces the register to be
retired rather than left asserting a state that no longer exists. Do not add an entry
to silence a failure; add one only with the approval that the underlying change needs.

Five entries are currently registered. Two closed in SP-C.15 and two were added in
SP-C.16; closing one fails the suite until its entry is retired — that is the
mechanism working, not a bug. See `SP_C_HANDOFF.md` §25, §26 and §27.

**The claims register** (`kpi/claims_register.json`, since 2026-12-12; `SP_D_HANDOFF.md` 125.4 #3, 128.16, 129.15)
lists each figure a message prints as a claim about the market: its renderer, its constants, the evidence (a committed
script, its output's sha256) and the verdict. `kpi_coherence.test_90`-`94` fail when a frozen renderer or constant
changes after its verdict. The fix is never to re-freeze alone: R&D re-verifies the claim against the change, and only
then `python kpi/freeze_claim.py <id> --note "..."` records the new freeze with the verdict it rests on. A claim whose
words are removed is retired, kept on record, and checked never to print again.

### The valuation leg

`market_states.valuation_state` is the first input to the conflict matrix. It is a
**rank with a direction gate**, produced only by
`caluclator/valuation.classify_valuation`:

```
CHEAP       rank < CHEAP_PERCENTILE       AND  premium <= buy_premium_percent
EXPENSIVE   rank >= EXPENSIVE_PERCENTILE  AND  premium >= sell_premium_percent
FAIR        anything else
UNKNOWN     no rank — the matrix then abstains
```

The direction gate is load-bearing. A percentile-EXPENSIVE reading means "less
discounted than usual", **not** "above fair value", and the matrix turns
`EXPENSIVE + WEAKENING` into `SELL` — on rank alone this engine would sell a market
trading 1.6% *below* fair value. Until 2026-11-24 the sell gate never opened: the
highest premium stored was +0.75% (2026-09-29 10:00, after the stale-quote
correction of §45), against a +3.0% gate. It opened twice in the dollar's run of
November (11-24 at +5.56%, 11-25 at +3.43%), partly on a dollar that arrived late;
both SELLs were parked (`SP_D_HANDOFF.md` 113.4). The gate is not a dead bound to tidy
away. All four positive readings on record sit between 10:00 and 12:01 (09-24, 09-28
twice, 09-29) and are most likely a stale morning USD/IRR input rather than a real
premium (`SP_C_HANDOFF.md` §34.3). Morning readings, before about 11:00 Tehran, can carry the
previous day's dollar.

There is deliberately **no fixed-threshold fallback**: below `MIN_OBSERVATIONS` the
answer is `UNKNOWN`. A fallback that always answers is how this leg spent months
reading `CHEAP` on 364 of 364 rows. `build_signal_state` receives the state rather than
computing it, because ranking needs a session and a calculator must not open one.

It ranks the **stored** `premium_percent` against a window of stored `premium_percent`,
on the settled non-user pool. See `SP_C_HANDOFF.md` §26 and `LESSONS_LEARNED.md` §14.

### Degenerate classifiers

This codebase has produced five classifiers that emitted a single value for months
without error: `valuation_state=CHEAP`, `regime_state=PANIC`, `final_decision=WAIT`,
news `relevance=UNKNOWN`, and `structure_state=DISCOUNT_DOMINANT` (measured in SP-C.17
and deliberately left alone — a rare-event detector). A sixth constant of the same
shape, found 2026-09-27 and still open: evidence `news_context.high_impact_count` is 0 on
every analysis snapshot because it reads `relevance` for values only `impact` holds
(`SP_C_HANDOFF.md` §33.3). Before
trusting or reporting any categorical output, run
`SELECT <column>, COUNT(*) ... GROUP BY 1` against production. One row means the column
is a constant and any metric computed over it is meaningless.

Then run the same query on the **quantity the classifier consumes**, because the two
cases need opposite fixes and look identical from the output side:

- the input varies but the output does not → the bound is stale, replace it with a
  rank (this was `valuation_state`, fixed in SP-C.15)
- the input does not vary → the *measure* is wrong, and a rank will look like a fix
  while achieving nothing, because a percentile of a point mass is the point mass
  (this is `structure_state`, registered in SP-C.16)
- the input varies, the output does not, and no bound is involved → the code reads the
  wrong field; the fix is the field, not a rank (this is `high_impact_count`)

See `LESSONS_LEARNED.md` sections 1-3, 13, 15 and 16.

### Decisions in force

The owner's decisions in force are listed in `SP_D_HANDOFF.md` 125.1 (to move into `PROJECT_MEMORY.md`). Check every
change against them **before it is built**. Stop and take it to the owner first, with the decision, the conflict and the
evidence, when any of these holds:
- the change contradicts a decision in force;
- the work finds two decisions in force that contradict each other;
- a decision in force contradicts a measured result.

This holds even when the fix looks obvious, for example a wrong date in locked wording. It holds for every session and
every assistant; the assistants report such a conflict to the main session, which takes it to the owner (owner,
2026-12-11: "anytime something is contradicting, then it comes to me to double check"; `SP_D_HANDOFF.md` 125-126). Ten
such contradictions had built up silently before the rule.

### Non-negotiable invariants

These are enforced throughout the codebase and its KPIs — do not collapse them when implementing or reviewing:

```
CHEAP ≠ BUY
VALUATION ≠ MOMENTUM
CANDIDATE DECISION ≠ FINAL DECISION
NEWS ≠ MARKET DATA
LLM ≠ MARKET CALCULATION
EVIDENCE PACKAGE ≠ DECISION
READ MODEL ≠ DECISION AUTHORITY
PREDICTION ≠ FACTS / EVIDENCE / INTERPRETATION / FEATURES
```

`final_decision` (from the SP-A pipeline: Valuation → Premium Direction → Momentum → Market Structure → Conflict Matrix → Candidate Decision → Confirmation → SP-A Hysteresis → Final Decision) is the sole external BUY/SELL alert authority — legacy/candidate signals must never independently trigger an alert. Since 2026-10-18 that alert is **parked** by the owner (`config.email.send_alerts` false, `SP_D_HANDOFF.md` 50.1): the decision is still computed and stored and a would-be signal is logged, nothing is sent, until the owner decides with the advisor. Do not switch it back on without the owner.

### Signal confirmation

Added 2026-09-29, after the first live BUY rested on one stale platform quote
(`SP_C_HANDOFF.md` §37, §38). `analysis/confirmation.resolve_signal_confirmation` is
checked between the candidate and hysteresis; the conflict matrix itself is unchanged.
A BUY needs the **second-cheapest platform** to be heavily discounted on its own settled
30-day record, judged by `classify_valuation` over `reference_readings`, the same
classifier and pool as the valuation leg (`kpi_coherence.test_28`). Any signal needs the
**dollar rate to be today's** (not live before 11:00 Tehran; between 11:00 and 13:00 only
if it has moved since the open; live from 13:00) and **world gold to be live**. A held
candidate stays recorded as the candidate, `final_decision` becomes WAIT, and the stored
reason says why.

It **fails closed**: a check that cannot run holds the signal. That is deliberate. (The
push failed open until 2026-12-10; parked since 2026-11-08, it now fails closed too,
because the index is one platform: `SP_D_HANDOFF.md` 116.1.) A BUY is a recommendation and must be able
to show its evidence. Do not make it fail open to "unblock" signals. A BUY that reaches
the reader goes through `alerts/telegram_signal.py`, which reuses UPDATE's helpers and
prints "heavily discounted", never "cheap".

**Stale platform quotes are deferred** (owner's principle, 2026-09-29: "if a platform is
stale, it should be deferred"; 2026-10-02: "rectified once for all, it contaminates our
DB"; §38.7, §39, §44). Iranian CDNs (Sotoon serves Goldika, Taline and Daric) can hand
the non-Iranian runner a copy days or weeks old while Iran gets the live price: from
2026-10-01 Goldika's served the runner a price from 2026-09-13. **The data depends on
where you stand: check a platform from the runner's side (Psiphon), not from Iran.** In
`validation/data.validate_market_prices`, for that reading only:

- **Source time.** Goldika (`createdAt`, UTC) and Milli (`date`, Tehran) publish when
  they set the price; the collectors return it as `quoted_at` and a quote priced more
  than `MAX_QUOTE_AGE_HOURS` (6) ago is discarded at first sight. Use a source's own
  stamp wherever one exists: it is exact, the rules below are inferred.
- **Repeat.** Any platform is deferred when it repeats a price it reported in an
  earlier reading, at least 45 minutes and at most 60 days ago, **and** sits more than
  1.0 pp from its own 14-day usual position against the other platforms' median. The
  window was 3-48 hours until 2026-10-02: a new frozen value passed for three hours,
  and a deferred one, never stored, slipped back in once its stored copy aged out.
- **Jump.** A quote more than 3 pp from its usual position is held until it is seen to
  move (holds remembered in `state.json`): a live price that jumped moves and is
  accepted at the next reading, a copy repeats and stays held. It fired once in two
  months of replay; it is a backstop, not an outlier filter.
- **Taline** is also discarded when more than 1.0% from the median. Idle since 2026-11-08: Taline is no longer read (`SP_D_HANDOFF.md` §104).

Staleness is not distance. A fresh price far from the others is information, and
platforms have natural offsets (Goldika about +1.1%, Milli about -0.9%). Do not turn
this into an outlier filter. The history read fails open; the signal confirmation
fails closed. **The push needs the deep discount on the other gram platforms too, without
the index** (`push_trigger.gap_without_index`, `corroborate`; it holds when they cannot be
read): both false pushes on record rested on one stale quote.

LLM/intelligence layers may summarize, interpret, and express uncertainty over already-validated evidence; they must never calculate fair price/premium/indicators, invent levels or stats, or acquire independent BUY/SELL authority.

Fail-safe law used throughout collection/analysis: on missing data, use a safe deterministic fallback with degraded provenance if one exists, otherwise return `INSUFFICIENT_DATA`/`ABSTAIN` — never silently extrapolate.

### Source layout

- `src/collector/` — per-platform Iranian gold price collectors, eight read since 2026-11-08 (HoorGold, Parasteh, Daric, Ayyareh, Invi, Goldika, Milli, WallGold; the modules of Taline, Eligold and MioGold remain, unused, `collector/iran.py`) plus `kitco.py` (XAU/USD), `bonbast.py` (USD/IRR), `news/` (RSS ingestion), `tgju.py` (tgju's daily candles for technical analysis, stored by `main` in `market_daily_candles`, never mixed with platform prices), and `tablokhani.py` / `etfbaz.py` (the PAPER room's daily inputs GitHub's runner reaches: the stock index, Afran's close, Tether, stored as their own sources in `market_daily_candles`; TSETMC's money flow comes through the Iran-side node, `iran_node/node.py`; fipiran still waits). Each platform's `price` means something different -- a buyer's price (Daric, Goldika), a price between the sides (Ayyareh), one price of unknown side (Milli, Invi, WallGold), or a jewellery gallery's reference (Parasteh, HoorGold); see `SP_D_HANDOFF.md` §37.7 before comparing them. Representative Iranian price fallback order is `Milli → Ayyareh → WallGold → UNKNOWN`; source failures must stay isolated from each other. Unit normalization (e.g. Toman→Rial) is a collector-level responsibility, not a market-model adjustment.
- `src/caluclator/` (sic — existing spelling, keep it) — deterministic market math: fair price, premium/bubble, momentum, signal/decision state, trends, structure, conflict resolution, and `chartist.py` (the chart reader: swings, structure, channel, box, patterns, phase).
- `src/validation/` — input validation gates before values enter calculation.
- `src/analysis/` — the Analysis Wing pipeline: scheduler, snapshot builder, regime detection, structure, outcome evaluation, runner; and the SP-D PAPER portfolio (`paper.py`, `quant.py`, `room.py`: the front office's posture from eight members, `SP_D_HANDOFF.md` sections 27 and 33). `src/seed/` holds the room's histories production cannot fetch (TEDPIX and the cost of money, built by `research/build_seeds.py`; the gold funds' money flow, `research/build_flow_seed.py`), which production extends with its own daily readings: tablokhani's, and TSETMC's money flow from the Iran-side node (`iran_node_readings`).
- `src/intelligence/` — evidence package, interpretation, feature intelligence, read model (+ integration/audit), forecast engine/features/readiness, C.14C diagnostics (error classification, regime-conditioned analysis, feature reliability, event interpretation — read-only, no adaptation).
- `src/database/` — SQLAlchemy models/connection/repository against Neon Postgres.
- `src/alerts/` — Telegram delivery, the only channel; `telegram_update_v1.py` is the current UPDATE presentation surface.
- `src/update/` — RUN/DAY baseline resolution for the UPDATE v1 Telegram surface.
- `src/persistence/state.py` — lightweight JSON state (`state.json`) used by the Live Wing between runs (separate from Neon). Beside it, all cached by the workflow: `spool.py` (writes held while Neon is out of reach), `candle_cache.py` (daily candles between runs) and `mirror.py` (the last 61 days of readings, read-only, for the reads a run makes while Neon is out of reach; `SP_D_HANDOFF.md` §37.12).
- `kpi/` — one executable KPI spec per phase (`kpi_pre_sp_cN.py`, `kpi_sp_bN.py`, etc.); these are the authoritative acceptance tests for each phase, not just unit tests.
- `sql/neon_schema.sql` is the canonical **target** schema; `sql/neon_migration_*.sql` are incremental migrations for the **existing** populated Neon database. Never apply the full target schema as a migration against production.

### Database / Neon migration policy

Neon Postgres is the long-term historical store (`market_snapshots`, `platform_prices`, `market_states`, `news_events`, `price_observations`, `analysis_snapshots`, `outcome_evaluations`, `platform_candles`, `market_daily_candles`, `direction_snapshots`, `paper_accounts`, `paper_activity`, `iran_node_readings`, `nightly_forecasts`, `nightly_messages`). The last is written by the owner's phone in Iran as the role `iran_node`, which may only INSERT: make such a role with SQL, never through Neon's API or console, whose roles join `neon_superuser` (`PROJECT_OPERATIONS.md` §16). Any schema-affecting change requires: inspect production → compare migration intent → write incremental migration → verify on a temporary Neon branch → explicit authorization → apply to production → verify → sync docs/`.project_state.json`. Do not introduce a migration merely because a feature exists — demonstrate the persistence requirement first, and explicitly record `NEON MIGRATION REQUIRED = NO` when a phase needs none.

### Phase completion discipline

A phase/task is not "done" on green tests alone. The full loop this repo expects: inspect → define change surface → implement minimally (surgical diffs only, no drive-by refactors) → targeted test → regression (`tests/run_all.py`, prior KPIs + compileall) → KPI → Neon verification when applicable → diff review → update `PROJECT_MEMORY.md`/`SP_D_HANDOFF.md`/`.project_state.json` as relevant → commit. Current branch policy: `main` is production. cron-job.org and the Telegram worker dispatch `ref: main` since 2026-09-28, when SP-C was merged (tag `v1.3safe` marks `main` before the merge; `SP_C_HANDOFF.md` §35). The current sprint, **SP-D**, was branched from `main` on 2026-09-29; its code work began on 2026-10-03. Its work is built on `sp-d-*` branches cut from SP-D (Direction, merged 2026-10-03; PAPER, merged 2026-10-05) and reaches `main` by fast-forward after the owner's review (`sprint-execution.md`: never develop directly on `main`). A defect found in production is fixed through a short-lived branch cut from `main`, reviewed the same way (`hotfix-signal-confirmation`, §38; `hotfix-scipy-pin`, SP-D §28). As of 2026-10-15 `main` and `SP-D` are at SP-De's second batch (the quant fit, the 21:00 chart without the database and the spool that keeps the record while Neon is out of reach, SP-D §35.1-35.6: also the runner pinned to ubuntu-24.04, the daily recap parked, /Direction computed from tgju when Neon is out of reach, Direction v7 with GOLD DEMAND; after the audit of SP-D §36: the spool's re-check, the analysis wing's unread parts parked by config, the machine-clock test tightened, the pattern reader on the 21:00 chart, both price sides stored where published, the unit tests in one folder and CI, the documents consolidated, §37), and the latest safe tag is `v1.19safe`. SP-D runs in sub-sprints, SP-Da to SP-De so far, one branch each (`sp-de`), listed at the top of `SP_D_HANDOFF.md`. Never commit to or merge into `main` without the product owner's review. Do not create a parallel long-lived branch without explicit direction.

**Never change the file list of the `Restore State` cache step in `gold-monitor.yml`, nor of `Save State`, which repeats it.** A cache entry belongs to its exact list of paths: a run with another list cannot see the entries before it and starts from an empty `state.json` and spool. That happened twice (2026-10-15, 10-16; `SP_D_HANDOFF.md` §37.14). A new file gets a cache step of its own; `kpi_coherence.test_52` holds the list. Since 2026-10-18 every run restores and only scheduled runs save, one at a time (`concurrency`; §52.2, `test_59`).

**Neon's free plan caps outbound transfer at 5 GB a month**, and exceeding it suspended production from 2026-10-13 to the month's end (`SP_D_HANDOFF.md` §34). A reader that loads whole rows to use a few columns, or rereads history each run, spends that cap: load only the columns used (`get_analysis_snapshots(columns=...)`), read daily candles through `persistence/candle_cache.py`, and watch the month-to-date figure in the health check (`PROJECT_OPERATIONS.md` §15).

SP-C is closed (owner, 2026-10-03): `SP_C_HANDOFF.md` keeps SP-C and the pre-SP-D hotfixes,
and everything in SP-D is recorded in `SP_D_HANDOFF.md`. Do not add SP-D sections to the
SP-C handoff.

**Before any merge into `main`, tag `main` with a safe tag first** (owner, 2026-10-03, high priority): the pattern of `v1.3safe`, e.g. `v1.4safe`, pushed before the merge, so production always has an instant rollback point. SP-D work accumulates on SP-D; a batch reaches `main` only after the owner has reviewed it, including any new message's layout.
