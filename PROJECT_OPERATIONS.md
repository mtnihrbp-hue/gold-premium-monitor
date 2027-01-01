# Gold Premium Monitor — Operational Control Plane

This document records the runtime control plane around the application. It is distinct from `PROJECT_MEMORY.md` (the system and its state), the sprint handoffs (`SP_D_HANDOFF.md`, `SP_C_HANDOFF.md`) and `RESEARCH_ADOPTION.md` (research adoption/defer decisions). Sections 9-13 describe the C.14 runtime, parked since 2026-10-16 with the Analysis Wing's unread parts (`config.analysis_wing`); its contracts are in `archive/`.

## 1. Two frontend wings

### Live Wing

```text
Telegram /Update
   ↓
Cloudflare interconnection
   ↓
GitHub execution path
   ↓
collect → validate → calculate
   ↓
current deterministic state
   ↓
Telegram response
```

The Live Wing is user-triggered and current. It does not require cron scheduling.

### Analysis Wing

```text
cron-job.org
   ↓
external protected trigger
   ↓
GitHub Actions
   ↓
Analysis execution
   ↓
canonical observations
   ↓
analysis_snapshots
   ↓
outcome_evaluations
   ↓
evidence / interpretation / features
   ↓
read model / consumer
   ↓
historical dataset
   ↓
C.14A candles
   ↓
C.14B forecast
   ↓
C.14C forecast resolution / human review / closed-loop audit
```

The Analysis Wing is scheduled and independent of the number of Telegram users.

Human forecast review is collected inside the Analysis Wing Telegram experience. It is not a third frontend wing.

## 2. External scheduler policy

The intended scheduler is `cron-job.org`, not GitHub's internal `schedule` event.

```text
https://console.cron-job.org/jobs/8179679
Job ID: 8179679
```

The external scheduler exists so schedule control is outside GitHub Actions and can be inspected/manually operated independently.

GitHub Actions should retain a manual trigger for testing. The production Analysis Wing schedule should stop depending on GitHub's internal schedule only after the external trigger is verified end-to-end.

Current legacy internal GitHub schedule:

```text
30 14 * * * UTC
```

This is not the final production scheduling policy.

## 3. Intended Analysis cadence

```text
Timezone: Asia/Tehran
Start: 08:00
End: 21:00 exclusive
Interval: 30 minutes
```

Expected windows:

```text
08:00
08:30
09:00
...
20:30
```

The application scheduler remains authoritative for whether an analysis window is valid.

## 4. Analysis guardrails

```text
scheduled run
→ deterministic source_run_id
→ idempotent execution
→ duplicate trigger protection
→ analysis snapshot
```

Manual `/Update` remains independent from scheduled Analysis runs.

### World-gold / XAUUSD calendar guardrail

The historical discussion included the remembered wording:

```text
skip world-gold call on Saturday and Monday
```

This remains UNVERIFIED and must not be encoded as a production rule until the actual source calendar is confirmed.

Safe generic rule:

```text
source unavailable / market closed
    ↓
do not fabricate XAUUSD
    ↓
persist data-quality state
    ↓
allow independent valid sources to continue
```

## 5. Cloudflare role

Cloudflare is an interconnection/control layer, not an analytical engine.

```text
Telegram request
    ↓
Cloudflare Worker / secure gateway
    ↓
validated command or trigger
    ↓
GitHub execution endpoint
```

Potential scheduled path:

```text
cron-job.org
    ↓
Cloudflare Worker
    ↓
GitHub Actions
    ↓
Analysis Wing
```

Cloudflare must not calculate gold price, premium, regime, features, or forecast.

**The webhook's secret** (SP-D 52.3): with `TELEGRAM_WEBHOOK_SECRET` set in the worker, a request without
Telegram's `X-Telegram-Bot-Api-Secret-Token` is refused; the webhook is registered with the same
`secret_token`. A KV namespace bound as `DEBOUNCE` holds each command to one dispatch a minute. The GitHub
tokens (worker, cron-job.org) are fine-grained: this repository, Actions read and write, with an expiry.

**Status** (`src/worker/telegram-trigger.js`) reports the latest run, and since 2026-10-16 also the
service line the last scheduled run left as an annotation of its job: the database, world gold, the
dollar, the platforms (SP-D 37.15) and the phone in Iran (SP-D 104). The worker is deployed by pasting the file into Cloudflare's
dashboard, so a change to it is live only once it is pasted.

Current status:

```text
Cloudflare architecture = documented
Cloudflare live control = NOT YET CONNECTED IN THIS CHAT
```

## 6. Telegram analytical surface

C.13 established these analytical commands:

```text
/Analysis
/Technical
/History
/News
/Health
```

The broader two-wing user workflow is:

```text
/Update
→ live market state

/Analyze
→ evidence / interpretation / market structure / technical context

/Forecast
→ probabilistic directional forecast when enabled
```

`/Forecast` remains gated until forecast-readiness criteria are satisfied.

## 7. Forecast review and human feedback

The user should not fill a questionnaire.

After a forecast matures, a later `/Forecast` request may surface a compact review of the previous forecast.

Conceptual lifecycle:

```text
GENERATED
→ PENDING
→ ELIGIBLE_FOR_REVIEW
→ OBJECTIVELY_EVALUATED
→ USER_REVIEWED (optional)
```

The system first computes objective outcome quality from actual observations.

Human review is separate meta-data measuring perceived usefulness/timing/direction quality.

Human feedback must not directly update model weights or replace objective labels.

## 8. Fail-safe data policy

Global rule:

```text
MISSING
 ↓
safe deterministic fallback?
 ├─ YES → fallback + degraded provenance
 └─ NO  → INSUFFICIENT_DATA / ABSTAIN
```

Never silently extrapolate absent market facts.

This applies to prices, candles, features, outcomes, and forecast inputs.

## 9. C.14 operational scope

C.14 is split:

```text
PRE-SP-C.14A
Candle & Market-Structure Data Infrastructure

PRE-SP-C.14B
Forecast Features, Baselines, Evaluation & Forecast Engine

PRE-SP-C.14C
Forecast Resolution, Human Review & Closed-Loop Audit
```

C.14A is now VERIFIED COMPLETE.

C.14B must not begin until the C.14A gate is closed and documented.

## 10. C.14A verified state

C.14A establishes persistent deterministic 30-minute candles from canonical point observations.

Verified:

```text
KPI: 26/26 PASS
compileall: PASS locally
live smoke: PASS
Neon schema: APPLIED_AND_VERIFIED_IN_PRODUCTION
```

The latest live smoke created:

```text
Analysis snapshot 5
9 platform candles saved
Telegram delivery PASS
```

The live smoke discarded two unavailable sources:

```text
Invi — timeout
Daric — timeout
```

Nine valid Iranian gold sources remained, so the run completed normally.

The GitHub Actions compileall stage was cancelled after the source compilation output had completed; this is recorded as `CANCELLED`, not a source compile failure.

## 11. Candle semantics

Initial canonical timeframe:

```text
30m
```

For derived candles from point observations:

```text
OPEN  = first valid observation
HIGH  = maximum valid observation
LOW   = minimum valid observation
CLOSE = last valid observation
```

No interpolation, no forward-fill, no future observations.

For sources with explicit BUY/SELL quotes, preserve separate sides.

Goldika exposes explicit buy/sell quotes.

Ayyareh exposes `goldPrice` plus platform margin/wage fields. The existing collector contract is authoritative for how side estimates are derived; raw values and derived side values remain separate.

C.14A backfills existing `price_observations` where coverage exists, then continues forward. Historical reconstruction uses explicit historical bounds; normal runtime candle construction remains bounded to the recent observation window.

Unless a platform explicitly supplies official OHLC, the provenance identifies candles as derived from point observations.

## 12. Forecast readiness gate

Forecast target:

```text
UP
NEUTRAL
DOWN
```

C.5 mapping:

```text
UP → UP
FLAT → NEUTRAL
DOWN → DOWN
INSUFFICIENT_DATA → INSUFFICIENT_DATA
```

Also allow:

```text
ABSTAIN
```

Minimum production-readiness evidence:

```text
sustained analysis snapshots
+
sustained outcome evaluations
+
walk-forward evaluation
+
leakage audit
+
baseline comparison
+
probability calibration
+
abstention / insufficient-data behavior
+
no direct BUY/SELL authority
```

Current forecast status:

```text
NOT READY FOR DEPLOYMENT
```

## 13. C.13 completion state

```text
PRE-SP-C.13
KPI: 26/26 PASS
compileall: PASS
live smoke: PASS
analysis snapshot creation: PASS
Telegram delivery: PASS
Neon C.13 reconciliation: COMPLETE
```

## 14. Operational truth rule

For a new conversation:

```text
cron-job.org current configuration
↓
Cloudflare connection / Worker state
↓
GitHub Actions workflow trigger state
↓
SP-B source code
↓
Neon production row counts/schema
↓
Telegram command behavior
```

Document every resulting operational state change.


---

## Branch ref control plane

Three things decide which version of the system runs, and they are configured in
three different places. They must be changed together.

| trigger | where configured | carries | current |
|---|---|---|---|
| Telegram `/Update`, `/Analyze` | Cloudflare worker, hard-coded at `src/worker/telegram-trigger.js:135` (twice) | `{"ref": "..."}`, plus `inputs.mode` for `/Analyze` | `main` (since 2026-09-28) |
| hourly Analyze | cron-job.org job 8179679 request body | `{"ref": "...", "inputs": {"mode": "analyze"}}` | `main` (since 2026-09-28) |
| legacy daily schedule | `gold-monitor.yml` `on.schedule` | **default branch only** | **removed 2026-09-20**, see below |

`workflow_dispatch` runs the workflow file **and the application code** from `ref`.
A mismatch does not fail — it silently answers with a different version of the system.
That is exactly what happened between 2026-09-15 and 2026-09-20: cron-job.org pointed
at `SP-C` and the worker at `main`, so scheduled runs produced the current message
format while `/Update` produced the previous one, from the same bot.

The repository copy of the worker is `src/worker/telegram-trigger.js`. It is not
executed from here. Edit it there first and paste into Cloudflare, so the two do not
drift — they had drifted a full generation before 2026-09-20.

### Wings across one workflow file

The worker sends no inputs. `gold-monitor.yml` declares `mode` with a default of
`update`, so a user command runs with `SCHEDULED_RUN=false` on the Live Wing. Only
cron-job.org sends `inputs.mode = "analyze"`, which sets `SCHEDULED_RUN=true` and runs
the Analysis Wing. This is the mechanism that keeps the two wings separate.

### Legacy GitHub native schedule — REMOVED 2026-09-20

`on.schedule: cron "30 14 * * *"` was removed from `main` in `c1799fe` and mirrored
on `SP-C` so the merge cannot reintroduce it. A comment stands in its place in the
workflow file explaining why.

GitHub only runs `schedule` events on the **default branch**, so it fired `main`'s
workflow with `main`'s code against production Neon once a day, regardless of where
development was happening. `main` carries none of this sprint's fixes, so the
2026-09-19 run was cancelled by the job timeout after the unbounded collector
subprocess stalled — writing partial data before it died. It also collided with the
cron-job.org run at the same minute.

`workflow_dispatch` is the only trigger now. The Telegram worker and cron-job.org
both use it and were unaffected.

The `SCHEDULED_RUN` and `run-name` expressions still test
`github.event_name == 'schedule'`. That arm is now unreachable and is kept as a
defensive condition rather than deleted, so re-adding a schedule would still route to
the Analyze wing rather than silently running UPDATE.

### Cache scope

`state.json` is persisted through `actions/cache@v4`. GitHub scopes caches per
branch, with the default branch readable as a fallback. While `/Update` ran on `main`
and the schedule on `SP-C`, the two kept **separate** `last_alert` histories, which is
the state the hysteresis cooldown reads. Pointing both at the same ref unifies them.

Since the repoint of 2026-09-28 both triggers use `main`. `main` had no state cache
left, because caches unused for 7 days are evicted, so its first runs started from a
fresh `state.json`. The expected visible effect is one extra daily recap on the first
scheduled run on `main`, at 15:00 Tehran on 2026-09-28. SP-C's caches remain, but `main` cannot read another branch's caches,
by GitHub's design.

The state's cache entry carries the files a run keeps between runs (`gold-monitor.yml`, Restore
State):
- `state.json`;
- `candle_cache.json`, the daily candles (SP-D 34.1);
- `record_spool.jsonl`, writes held while Neon is out of reach (35.4).

**That list never changes.** An entry belongs to its exact list of paths, so a run with another list
cannot see the entries before it and starts from an empty state and spool. Adding a file did this on
2026-10-15 and again on 10-16 (SP-D 37.14). `kpi_coherence.test_52` holds the list. A new file gets a
cache step of its own: `record_mirror.sqlite`, the last 61 days of readings, is cached under
`gold-monitor-mirror-` (37.12).

Since 2026-10-18 every run restores the latest entry, and only scheduled runs save a new one, also after
a failed step (`Save State`, `Save the record mirror`, the latter only once the mirror file exists; SP-D
52.2, 54.5). `state.json` also keeps the day's last complete tablokhani reading (`funds_reading`), for a run
whose own read times out (54.1). Scheduled runs queue one at a time
(`concurrency`); /Update, /Direction and /Analyze never wait and never save.

Each scheduled run saves a new entry and restores the latest, so a busy branch never ages out. After a change to
the workflow, read the first run's "Cache restored from key" line and its size, not only its result.
Deleting the entries in the repository's Actions caches starts them fresh: the mirror then refills in
full from Neon, and the spool is lost.

### Job timeouts and log access (2026-09-27)

`gold-monitor.yml` kills a run at 20 minutes. A normal scheduled Execute step takes
268-440 s. Three runs have hit the limit since the last code change (2026-09-24
13:51Z, 2026-09-25 08:30Z and 15:30Z). All three stopped before the first database
write, so there were no partial rows to clean up. Diagnosed on 2026-09-27: when
gold-api.com fails, the Kitco fallback reads an event stream that never ends, and the
run hangs until it is killed. The fix is queued (`SP_C_HANDOFF.md` section 33.2).

When a run is cancelled:

1. `gh run view <id> --json jobs` shows which step died (`gh` lives in
   `C:\Program Files\GitHub CLI`, not on the Bash PATH).
2. Check the window for partial rows in `price_observations`, `market_snapshots`,
   `market_states` and `analysis_snapshots`.
3. The job log (`gh run view <id> --log`) is **not reachable from the workstation**
   directly. Log storage times out at the TLS handshake, so fetch it through the
   Psiphon local proxy. Its ports change on every restart, so find them rather than
   looking for a saved value:

   ```powershell
   Get-NetTCPConnection -State Listen | Where-Object { $_.LocalAddress -eq '127.0.0.1' } |
     ForEach-Object { '{0} {1}' -f $_.LocalPort, (Get-Process -Id $_.OwningProcess).ProcessName } |
     Select-String psiphon
   ```

   `psiphon-tunnel-core` listens on a pair. On 2026-09-27 the higher one was the HTTP
   proxy (52692) and the lower one answered with EOF. Then run
   `HTTPS_PROXY=http://127.0.0.1:<port> gh run view <id> -R mtnihrbp-hue/gold-premium-monitor --log`
   (`-R` is needed when not inside the repo). The last `World Gold` or platform line
   printed names the call that was still running.

## 15. The routine health check (2026-10-05)

Run it at the start of a working session, and after any merge. Report every time in
Tehran time. Read-only throughout: no query below writes.

1. **Runs.** `gh run list -R mtnihrbp-hue/gold-premium-monitor --limit 60` since the last
   check: one ANALYZE per hour 07:00, then 10:00-21:00 (from the owner's cron change of 2026-12-22; 06:00-21:00 before) Tehran, each `success`, normally 5-10 minutes;
   the owner's UPDATE / DIRECTION / REPORT dispatches in between. A missing hour is
   cron-job.org; a failure or a 20-minute kill follows "When a run is cancelled" above.
   Every run's branch is `main`: that verifies cron-job.org (ANALYZE) and the worker
   (UPDATE / DIRECTION) without their consoles.
2. **Freshness** (Neon, production): rows and latest time in the last 24 hours for
   `market_snapshots`, `analysis_snapshots`, `market_states`, `outcome_evaluations`,
   `price_observations`, `platform_prices`, `news_events` (none new while RSS is parked, `config.news.enabled` false), `direction_snapshots`,
   `market_daily_candles`. Expected: one market snapshot, one market state and one
   analysis snapshot per scheduled run (plus one snapshot and state per UPDATE), about 3
   outcomes per run, two Direction panels a day (06:00 and 13:00 slots).
3. **Platforms.** `platform_prices` per `platform_name`, last 24 and 72 hours. Eight
   platforms since 2026-11-08; fewer readings than runs means a failure or a discard. Then the **stored**
   prices side by side, reading by reading: a platform that holds one price for three
   hours or more while the others move is a frozen copy that passed every rule (Taline,
   2026-10-06 09:01-14:01, `SP_D_HANDOFF.md` section 29).
4. **Why a platform is missing.** The run log through the Psiphon HTTP proxy (above):
   `Discarded <platform>: <reason>` per run. Reasons on record: Daric `403` (its side,
   refusing GitHub's runner), `stale, priced ... ago` (the source's own time), `stale copy
   suspected, -x% from the other platforms' median` (Taline's 1% band), the repeat and
   jump rules. A price that repeats over readings while the others move is a frozen copy
   from the runner's side (CLAUDE.md, stale platform quotes).
5. **Decisions.** `market_states` of the last 24 hours: valuation, momentum, premium
   direction, structure, candidate and final decision, reason. Every BUY or SELL
   candidate: did the confirmation hold it, and was the hold right? Then the degenerate
   check: `SELECT final_decision, COUNT(*) FROM market_states GROUP BY 1` and the same for
   any categorical column reported; `structure_state` is a registered constant.
6. **Daily candles.** `market_daily_candles` per `instrument`: 18K and the dollar to
   yesterday's Tehran day, world gold to its last weekday. While Neon is out, the run log's
   `PULSE: candles to <day>` (06:00) and `EVENING sent ...: N tgju candles to <day>` (21:00) say
   the same. tgju sits behind caches that can serve a stale list (`SP_D_HANDOFF.md` section 58.2).
   Probe tgju from the runner: the workstation's line may be behind the operator's captive portal,
   and Psiphon sends Iranian sites direct.
7. **PAPER** (once merged): one REPORT row a day at 21:00, at most two TRADE rows a day
   per account, an EVAL row per run for each evaluated account.
8. **The Iran node** (from 2026-10-07): `iran_node_readings` per `node` and `status`, last
   24 hours. The phone reads every 15 minutes, so about 96 rows a day; a gap is the phone
   (asleep, off Wi-Fi, Termux stopped). In the run log, `Daric: from the Iran node (...)`
   when the runner was refused and the node supplied the quote.
9. **Neon's month-to-date transfer** (from 2026-10-15). The free plan's 5 GB of outbound transfer a
   month suspended production on 2026-10-13 until the period ended (`SP_D_HANDOFF.md` section 34):
   ```bash
   NODE_USE_ENV_PROXY=1 npx neonctl projects get wispy-glade-92753836 --output json
   ```
   `data_transfer_bytes` since `consumption_period_start`, projected to the month's end. Act -- cut
   reads, or slow the cadence -- at a projected 4 GB, before the cap rather than at it.
   After an outage, the first scheduled runs that reach Neon print `SPOOL: N held writes stored,
   D rejected, L still held` (`SP_D_HANDOFF.md` section 35.4): L reaches 0 within one or two runs,
   and D is 0. While Neon is down, every run prints `DB unreachable: the reading is held for later`.
10. **The forward test** (from 2026-11-01, section 18): one commit a closed day on `forward-ledger`, after
   06:00 Tehran. `git fetch origin forward-ledger && git log origin/forward-ledger --oneline -5`; the last line
   of `data/shadow_ledger_v3.jsonl` (version 2's, `shadow_ledger_v2.jsonl`, until 2026-12-11) names the day,
   X, R3 and "hold gold".
11. **Verdict** in one line, the open defects named, then the record in the sprint's
   handoff.

**Reaching production from the workstation** (2026-10-07). The claude.ai Neon connector
does not survive a new session. The standing route is Neon's CLI, signed in once in the
owner's browser:

```bash
# Node needs the proxy in its environment: HTTPS_PROXY=http://127.0.0.1:<port>, Psiphon's local HTTP port.
# It moves: 58374 when pinned on 2026-10-15, random again from 10-16, 18080 on 2026-10-28. Find it as in
# "When a run is cancelled" above. gh needs the same variable.
NODE_USE_ENV_PROXY=1 npx neonctl auth                     # Neon's sign-in refuses Iranian addresses
NODE_USE_ENV_PROXY=1 npx neonctl connection-string production --project-id wispy-glade-92753836 --pooled
```

The connection string lives in `~/.gpm_neon_url`, outside the repository and never
printed; checks open it read-only (`psycopg2`, `set_session(readonly=True)`). The Postgres
endpoint itself answers the workstation directly; only the CLI's sign-in and API need the
proxy.

## 16. The Iran-side node (2026-10-06)

The owner's phone in Iran (Samsung S10, Termux, the home connection, no VPN) reads what
GitHub's runner is refused -- Daric first -- and inserts each reading into
`iran_node_readings` through Neon's HTTPS endpoint as the role `iran_node`, which may only
INSERT (`SP_D_HANDOFF.md` sections 30-31).

```text
code        iran_node/node.py (Python + requests), iran_node/setup.sh (one-time setup)
on phone    ~/gold-premium-monitor (git clone -b sp-d-iran-node), ~/.iran_node.env (NEON_URL, NODE)
schedule    cronie, every 15 minutes; Termux:Boot restarts it after a reboot
reads       Daric; WallGold and Goldika as a stand-by (SP_D_HANDOFF.md 105.2); TSETMC's closed days of the 19 gold
            funds (each hour's first quarter, source tsetmc); from 2026-10-18 TSETMC's live flow of the same
            funds, 12:00-18:15 Saturday-Wednesday, about 520 rows a trading day (source tsetmc_live, research
            only; SP_D_HANDOFF.md 48.2); from 18:30 Saturday-Wednesday, once a day, whether the bourse traded
            (three funds' trade counts, source tsetmc_session; SP_D_HANDOFF.md 130.17); a day absent from
            TSETMC's lists is a row MISSING, asked again each hour (130.21)
sending     one connection a run, timeout (20, 45) s, up to 3 attempts a row, 240 s a run; a row Neon already holds
            (uq_iran_node_readings_identity) counts as delivered ("already there" in the log)
ticks       from 2026-12-11, its own cron line every 10 minutes (node.py --ticks, SP_D_HANDOFF.md 121): from
            23:30 Tehran, once a day, tgju's ticks of geram18, price_dollar_rl, crypto-tether-irr and ons, one row
            a symbol (source tgju_ticks, research only), a copy in ~/tgju_ticks/; the next day each is compared
            with tgju's daily candle in the log (Tether and ons trade on after the save and can differ)
local       ~/iran_node.log; ~/iran_node_spool.jsonl holds what could not be sent; ~/iran_node_rejected.jsonl
            the rows Neon refused for their content (SQLSTATE 22, 23), set aside; ~/.iran_node.lock, one run
            at a time (SP-D 52.4)
update      cd ~/gold-premium-monitor && git pull (and sh iran_node/setup.sh after a dead battery: wake lock, schedule, one reading)
production  main._daric_from_node: the newest OK reading of the last 30 minutes, when
            Daric's own collector fails; validated like any platform. main._standby_from_node does the
            same for WallGold and Goldika, and for a copy older than validation accepts
```

The role is made by SQL, never through Neon's API or console: a role made there joins
`neon_superuser`, which reads and writes every table. Keep the phone on its charger and
Wi-Fi, Termux's battery setting on Unrestricted, and do not tap Exit on Termux's
notification (it stops the schedule).

## 17. When Neon returns (written 2026-10-17 for 2026-11-01)

Neon's free plan resets its monthly transfer on the first of the month (UTC), so the scheduled run of
06:00 Tehran on 2026-11-01 (10 Aban) is the first that can reach it. In order:

1. **Before 06:00:** read `data_transfer_bytes` (section 15, step 9) as the month's zero.
2. **The 06:00 run** (its log; `SP_D_HANDOFF.md` 35.4, 37.1, 37.13):
   - `SPOOL: N held writes stored, D rejected, L still held`, with D at 0;
   - the re-check's `SPOOL re-check ... deferred` lines;
   - the spool holds about 11,000 writes by then (8,774 on 10-28, about 600 a day), news included, and a
     run writes for at most 240 seconds, so L reaches 0 over several runs (`SP_D_HANDOFF.md` 68);
   - no migration is needed first: the write-back skips what is already stored (68). A8's unique keys
     follow in the first week, verified on a Neon branch.
   - **Since 2026-10-30 the write-back is held** (`config.spool.write_back` false, `SP_D_HANDOFF.md` 70): the
     log reads `SPOOL: N held writes kept for review, not written back`, and SERVICE's notice says the writes
     are held for a check. The cleaned set is written once the owner confirms; then the switch goes back on.
3. **The SERVICE notice:** the second run that reaches Neon sends "The database is back, after 18 days",
   with what was kept (37.15). Status's line turns to "Service: all working."
4. **The record mirror's first fill:** `MIRROR: N rows copied` (37.12). From then on the cache step
   `gold-monitor-mirror-` saves a file of about 0.9 MB.
5. **The phone:** its own spool (`~/iran_node_spool.jsonl`) flushes on its next 15-minute read. Then
   `iran_node_readings` holds the outage's TSETMC and Daric rows, which section 15 step 8 checks.
6. **Freshness and decisions** (section 15, steps 2 to 7):
   - one market snapshot per held reading, at its own time;
   - the valuation leg ranked again (not UNKNOWN);
   - PAPER's 21:00 report back, with its money-flow line;
   - `/Analyze` answering from the record.
7. **The transfer after the 07:00 run:** the difference from step 1 is one run plus the write-back.
   Project the month against the 5 GB.
8. **The same week:**
   - remove the one-off recovery step in `gold-monitor.yml` (37.14): removed on `sp-de` 2026-11-02, after its
     add-once step had printed "nothing to recover" on every run (`SP_D_HANDOFF.md` 91);
   - re-run on the full record the engine replay (`research/rd_engine_replay.py`, 39.3), the deep zone,
     and the platforms' Fridays against Tether (42.4);
   - delete `probe-news-labels` once the labels are complete and backed up.

## 18. The forward test's daily line (2026-11-01)

Version 3 since 2026-12-12 (owner's go-ahead, `SP_D_HANDOFF.md` 126.2, 128.12, 129.7; frozen in `RD_DATA_MAP.md` 2.3):
E-1b's calm forecast X against the baselines H and P, E-5's R3 against M0, the position "hold gold", E-8's state as a
record only; built on the panel of true dates (`research/tgju_dates.py`, `research/forward_inputs.py`). Its marks:
V3-E1 at 18 months, X's error 5% below H's; V3-R3 at 24 months, Brier skill at least +2% against M0 and luck at most
5%. Ties count against the forecast; the primary verdict uses only the lines committed by the end of the Tehran day
after their date. The calm history before the first line is made once, `calm_forecasts_v3.json`.

Versions 1 and 2, the E-8 candidate frozen on 2026-10-30, were scored on each closed Tehran day before its outcome
existed (`SP_D_HANDOFF.md` sections 79, 82, 83, 89.3, 90 and 94). Version 2 from 2026-11-04 carries the real dollar's
CPI forward up to three months while the IMF has not published the month two before; version 1 left the input
out (91.2). It never sends a message and never touches Neon.

```text
workflow    .github/workflows/forward-test.yml (on main)
code        research/engine_today.py and the research modules it imports, from main
data        branch forward-ledger: data/shadow_ledger_v3.jsonl (version 2's, data/shadow_ledger_v2.jsonl, closed with
            one line on version 3's first day; version 1's, data/shadow_ledger.jsonl, closed at 2026-11-03) and
            the engine's inputs; one commit per new line
started     when a Gold Premium Monitor run started at 02:xx UTC finishes (the 06:00 Tehran ANALYZE), and by
            GitHub's schedule at 04:30 UTC (08:00 Tehran) as a fallback; a second start commits nothing. It
            scores yesterday's closed candle: tgju's day candle is not out at 21:05 (section 94)
secrets     none: tgju, CBOE and the IMF are public; GITHUB_TOKEN writes to forward-ledger alone
verdict     version 3: V3-E1 at 18 months and V3-R3 at 24 months from its first line (2026-12-12's); version 2's
            verdict, set for 2027-06-21, is superseded by version 3
```

- **A missed morning** is caught up by the next run, up to 15 closed days, each from the data up to its day,
  marked `"late"`.
- **A failed run** (tgju, CBOE or the IMF out of reach) commits nothing; the next run catches up. CBOE or the
  IMF failing keeps the last copy on the branch, as the workstation did.
- **Frozen copies:** `calm_forecasts_b.json`, `flows_daily.json` and `news_days.jsonl` stay as of 2026-10-30.
  The funds' flows are read from inside Iran, so R10's turnover input drops out for new days, as it did on the
  workstation. R3, the rule's trigger, needs none of them beyond the calm forecasts.
- **Never edit the ledger's lines by hand.** A change to the rule opens a new version with its own ledger file
  and evaluation date, as version 2 did.

## 19. The production boundary (2026-11-01; KPI E0-5)

`gold-monitor.yml`'s job declares `environment: production`, and the environment admits the branch `main`
alone. While the secrets are repository secrets, every branch can still read them; the boundary holds once they
live in the environment only. The owner's steps, once (GitHub never shows a secret's value, so they cannot be
moved by script):

1. GitHub, the repository, **Settings → Environments → production**: confirm "Deployment branches and tags"
   lists `main` only.
2. In the same page, **Add environment secret** for each of `DATABASE_URL`, `TELEGRAM_BOT_TOKEN` and
   `TELEGRAM_CHAT_ID`, with the same values as today. (`RESEND_API_KEY` and `EMAIL_TO` served the email, removed
   on 2026-11-04, `SP_D_HANDOFF.md` 92: no longer needed anywhere.)
3. Wait for the next hourly run and confirm it is green (section 15, step 1).
4. **Settings → Secrets and variables → Actions:** delete the repository's `DATABASE_URL`,
   `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID`, and the unused `RESEND_API_KEY`, `EMAIL_TO`, `GOLD_API_KEY` and
   `TRIGGER_TOKEN`. `GROQ_API_KEY` stays a repository secret: the probes use it, and it opens no production
   data.
5. The check (E0-5): a probe run from another branch that prints whether `DATABASE_URL` is set prints no.

**Done 2026-11-04** (`SP_D_HANDOFF.md` 92-93):
- the three secrets are in the environment, the repository's copies deleted;
- the check from `probe-boundary` found none of them on another branch;
- the environment's job was refused: "Branch "probe-boundary" is not allowed to deploy to production due to
  environment protection rules."

A secret production needs is added to the environment, never to the repository.

## 20. The agents, and what survives if this computer is lost (2026-12-10)

**The organisation (owner, 2026-12-10).** The main session is in charge of the whole project and is the owner's only interface. It works in `C:/Users/homayoun.s/Documents/Projects/gold-premium-monitor`, branch `sp-de`. Two assistant sessions work under it. Each has its own worktree and branch, reports only to the main session, and never merges or touches production:

| Assistant | Worktree | Branch (pushed) | Scope |
|---|---|---|---|
| R&D | `C:/Users/homayoun.s/Documents/Projects/gpm-rd-orderflow` | `rd-orderflow` | research only, read-only on Neon; notes in `research/RD_ORDERFLOW.md` and `research/RD_PREDICTION.md` |
| Engineering (Sonnet 5.5) | `C:/Users/homayoun.s/Documents/Projects/gpm-eng` | `sp-de-eng` | the backlog of `SP_D_HANDOFF.md` 111.6, one commit an item, full tests, reviewed by the main session |

- The main session reviews every item and brings the owner what needs approval.
- Merges to `main` are the main session's, after the owner's review, with a safe tag first.
- **STOP and CONTINUE** (owner's standing protocol): "stop" raises `research/data/rd_of/STOP` in the R&D worktree, waits until no research process is left, then gives a time it is safe to disconnect. "continue" deletes it and restarts from `research/RD_ORDERFLOW.md`'s "How to resume".
- **A usage-limit stop** pauses the sessions, not the downloads: those run as detached python processes. The main session sets a one-shot wake-up after the reset.

**If this computer is lost.**
- **Production does not need it.** GitHub Actions on `main`, cron-job.org, the Cloudflare worker, the owner's phone (`iran_node`) and Neon all run without it.
- **On GitHub** (`mtnihrbp-hue/gold-premium-monitor`, public):
  - all code, documents and research notes: `main`, `SP-D`, `sp-de`, `sp-de-eng`, `rd-orderflow`, `forward-ledger`, the probe branches;
  - the safe tags `vN.NNsafe`.
- **Not on GitHub, re-creatable:**
  - `research/data/` (git-ignored: tgju's histories, the TSETMC trades and books, HistData's world gold). The research scripts fetch it again; `research/RD_ORDERFLOW.md` says how.
  - The chat transcripts backed up to D: are on this computer.
- **Secrets, never in the repository:**
  - `DATABASE_URL`, `TELEGRAM_BOT_TOKEN` and `TELEGRAM_CHAT_ID` are in the `production` environment, and `GROQ_API_KEY` is a repository secret;
  - the workstation's Neon URL lives in `~/.gpm_neon_url` and is re-issued from Neon's console by the owner;
  - the phone's `iran_node` password is on the phone.
- **A new workstation:**
  1. Clone, then `pip install -r requirements.txt`.
  2. Put the Neon URL in `~/.gpm_neon_url`.
  3. `gh auth login`.
  4. `neonctl auth`, through Psiphon (section 15).
  5. `git worktree add ../gpm-eng sp-de-eng` and `git worktree add ../gpm-rd-orderflow rd-orderflow`.
  6. Read `CLAUDE.md`'s reading order.

## 21. The headline judges' shadow line (2026-12-13)

`llm-shadow.yml` runs `research/llm_shadow.py` after the 21:00 Tehran run (owner, 2026-12-13: "builiding them to run
alongside the production ... after one week we will have enough data to decide"; `SP_D_HANDOFF.md` 130.5-130.6).

```text
what        the day's headlines, read the way production reads them (news_lens.day_headlines), judged by four
            models on one listing: Groq's Qwen 3.8 and gpt-oss-120b (production's pair, production's logic), and
            OpenRouter's free Nemotron 3.5 Super and pplx-decider v1.3 (labels only, on /api/v1/decisions; since
            2026-12-25, SP_D_HANDOFF.md 130.17; before it Muse, then Nemotron 3 Ultra, and GLM-5.3 outside the vote)
started     when a Gold Premium Monitor run started at 17:xx UTC (21:00 Tehran) finishes; by hand for a test
writes      one line a Tehran night to data/llm_shadow.jsonl on the branch llm-shadow (a manual run writes to
            llm_shadow_manual.jsonl); sends nothing, writes no database
secrets     GROQ_API_KEY and OPENROUTER_API_KEY, repository secrets; no environment, so production's keys stay
            readable by the production run alone (section 19)
quota       OpenRouter's free 50 a day is shared with NIGHT and the probes; a refused decider is asked up to four
            times a call, so at most 12 requests a night (SP_D_HANDOFF.md 130.19)
judged      after about a week, on criteria fixed before the first night (SP_D_HANDOFF.md 130.6); any switch of
            production's judges goes to the owner, with Groq kept as the fallback
```

The free models allow 50 requests a day on OpenRouter, shared with the review of message lines (130.5); a night uses
about three.


## 22. The phone as fallback; the cron window (2026-12-22)

- **The window:** one ANALYZE run at 07:00 Tehran (03:30 UTC), then hourly 10:00-21:00 (06:30-17:30 UTC): 13 runs.
  `forward-test.yml` starts after a run at T02: or T03:, so it works under both windows (`SP_D_HANDOFF.md`
  130.11-130.12).
- **The phone's fallbacks:** from 20:00 to 21:59 Tehran its 15-minute run also saves `tgju_live` (tgju's latest
  Tether tick) and `etfbaz` (the landing's items). Production uses them only when its own read fails, within 60
  minutes and 10% of the last known value, and logs the source (`analysis/phone_fallback.py`).
- **Nobitex, the last resort for NIGHT's Tether (2026-12-25, 130.17):** when neither tgju nor the phone's copy of it has a
  tick, Nobitex now (at most 30 minutes old) against Nobitex at the reference reading (within 20 minutes); one end
  missing means no Tether line.
