-- Gold Premium Monitor — canonical Neon schema (PRE-SP-C.6)
--
-- This file is the repository-side canonical target schema.
-- For an existing Neon database, use the incremental migration files
-- (for example sql/neon_migration_c4.sql, sql/neon_migration_c5.sql,
-- and the current C.6 migration) rather than this complete schema.
-- Do not use this complete schema as a destructive replacement migration.

-- ============================================================
-- 1. MARKET SNAPSHOTS (SP-A)
-- ============================================================

CREATE TABLE IF NOT EXISTS market_snapshots (
    id SERIAL PRIMARY KEY,
    timestamp TIMESTAMP NOT NULL,
    fair_price NUMERIC(20, 2) NOT NULL,
    premium_percent NUMERIC(10, 4) NOT NULL,
    world_gold_usd NUMERIC(10, 2),
    usd_irr NUMERIC(20, 2),
    signal VARCHAR(10),
    confidence NUMERIC(5, 4),
    created_at TIMESTAMP NOT NULL DEFAULT NOW(),
    collection_mode VARCHAR(20) NOT NULL DEFAULT 'unknown',
    -- the record's keys: sql/neon_migration_a8_unique_keys.sql (the audit's A8)
    CONSTRAINT uq_market_snapshots_reading UNIQUE NULLS NOT DISTINCT (timestamp, collection_mode)
);

-- ============================================================
-- 2. PLATFORM PRICES (SP-A)
-- ============================================================

CREATE TABLE IF NOT EXISTS platform_prices (
    id SERIAL PRIMARY KEY,
    snapshot_id INTEGER REFERENCES market_snapshots(id) NOT NULL,
    platform_name VARCHAR(50) NOT NULL,
    price_irr NUMERIC(20, 2) NOT NULL,
    change_irr NUMERIC(20, 2),
    timestamp TIMESTAMP NOT NULL,
    CONSTRAINT uq_platform_prices_snapshot_platform UNIQUE NULLS NOT DISTINCT (snapshot_id, platform_name)
);

-- ============================================================
-- 3. MARKET STATES (SP-A)
-- ============================================================

CREATE TABLE IF NOT EXISTS market_states (
    id SERIAL PRIMARY KEY,
    snapshot_id INTEGER REFERENCES market_snapshots(id),
    valuation_state VARCHAR(20) NOT NULL,
    momentum_state VARCHAR(20) NOT NULL,
    premium_direction VARCHAR(30) NOT NULL,
    structure_state VARCHAR(20) NOT NULL,
    platform_average NUMERIC(20, 2),
    platform_high NUMERIC(20, 2),
    platform_low NUMERIC(20, 2),
    platform_spread NUMERIC(20, 2),
    platforms_below_fair INTEGER,
    platforms_above_fair INTEGER,
    conflict_state VARCHAR(30) NOT NULL,
    candidate_decision VARCHAR(10) NOT NULL,
    final_decision VARCHAR(10) NOT NULL,
    reason TEXT,
    timestamp TIMESTAMP NOT NULL,
    created_at TIMESTAMP NOT NULL DEFAULT NOW(),
    valuation_context_json JSONB
);

-- ============================================================
-- 4. SYSTEM EVENTS
-- ============================================================

CREATE TABLE IF NOT EXISTS system_events (
    id SERIAL PRIMARY KEY,
    timestamp TIMESTAMP NOT NULL,
    event_type VARCHAR(50) NOT NULL,
    source VARCHAR(100),
    description TEXT,
    metadata_json TEXT
);

-- ============================================================
-- 5. MARKET HYPOTHESES / FUTURE EVALUATION FOUNDATION
-- ============================================================

CREATE TABLE IF NOT EXISTS market_hypotheses (
    id SERIAL PRIMARY KEY,
    created_at TIMESTAMP NOT NULL DEFAULT NOW(),
    hypothesis_type VARCHAR(50) NOT NULL,
    description TEXT NOT NULL,
    expected_outcome VARCHAR(100),
    horizon_hours INTEGER,
    basis_json TEXT,
    predicted_at TIMESTAMP,
    resolved_at TIMESTAMP,
    actual_outcome VARCHAR(100),
    result VARCHAR(20),
    failure_reason TEXT,
    model_version VARCHAR(20),
    source VARCHAR(50)
);

-- ============================================================
-- 6. NEWS EVENTS (SP-B.2)
-- ============================================================

CREATE TABLE IF NOT EXISTS news_events (
    id SERIAL PRIMARY KEY,
    timestamp TIMESTAMP NOT NULL,
    source VARCHAR(200) NOT NULL,
    url TEXT,  -- VARCHAR(500) until 2026-09-30, see neon_migration_news_url.sql
    dedup_key VARCHAR(32),
    raw_headline VARCHAR(500) NOT NULL,
    raw_summary TEXT,
    event_type VARCHAR(50) NOT NULL,
    topic VARCHAR(100),
    relevance VARCHAR(20) NOT NULL,
    expected_usd_direction VARCHAR(20),
    expected_gold_direction VARCHAR(20),
    expected_duration VARCHAR(20),
    impact VARCHAR(20),
    confidence VARCHAR(20),
    uncertainty_notes TEXT,
    classification_method VARCHAR(20) NOT NULL,
    processed_at TIMESTAMP NOT NULL,
    created_at TIMESTAMP NOT NULL DEFAULT NOW(),
    CONSTRAINT uq_news_events_dedup_key UNIQUE (dedup_key)
);

CREATE INDEX IF NOT EXISTS idx_news_events_dedup_key
    ON news_events(dedup_key);

-- ============================================================
-- 7. CANONICAL PRICE OBSERVATIONS (PRE-SP-C.1)
-- ============================================================

CREATE TABLE IF NOT EXISTS price_observations (
    id SERIAL PRIMARY KEY,
    instrument VARCHAR(50) NOT NULL,
    source VARCHAR(100) NOT NULL,
    timestamp TIMESTAMP NOT NULL,
    price NUMERIC(30, 8) NOT NULL,
    quote_side VARCHAR(10) DEFAULT 'SINGLE',
    freshness VARCHAR(30),
    collection_run_id VARCHAR(100),
    created_at TIMESTAMP NOT NULL DEFAULT NOW(),
    collection_mode VARCHAR(20) NOT NULL DEFAULT 'unknown',
    CONSTRAINT uq_price_observations_identity UNIQUE NULLS NOT DISTINCT (instrument, source, timestamp, quote_side)
);

CREATE INDEX IF NOT EXISTS idx_price_observations_instrument_timestamp
    ON price_observations(instrument, timestamp);

CREATE INDEX IF NOT EXISTS idx_price_observations_source_timestamp
    ON price_observations(source, timestamp);

CREATE INDEX IF NOT EXISTS idx_price_observations_collection_run
    ON price_observations(collection_run_id);

-- ============================================================
-- 8. ANALYSIS SNAPSHOTS (PRE-SP-C.2 + PRE-SP-C.4)
-- ============================================================

CREATE TABLE IF NOT EXISTS analysis_snapshots (
    id SERIAL PRIMARY KEY,
    snapshot_type VARCHAR(30) NOT NULL DEFAULT 'analysis',
    analysis_timestamp TIMESTAMP NOT NULL,
    source_run_id VARCHAR(100) NOT NULL,
    analysis_window VARCHAR(50),
    market_snapshot_id INTEGER REFERENCES market_snapshots(id),
    market_state_id INTEGER REFERENCES market_states(id),
    xau_usd NUMERIC(30, 8),
    usd_irr NUMERIC(30, 8),
    rep_gold_price NUMERIC(30, 8),
    premium_percent NUMERIC(20, 8),
    valuation_state VARCHAR(20),
    momentum_state VARCHAR(20),
    structure_state VARCHAR(30),

    regime_state VARCHAR(20) NOT NULL DEFAULT 'UNKNOWN',
    technical_state_json TEXT,
    previous_regime VARCHAR(20),
    regime_candidate_state VARCHAR(20),
    regime_confirmation_count INTEGER NOT NULL DEFAULT 0,

    data_quality_json TEXT,
    evidence_package_json JSONB,
    created_at TIMESTAMP NOT NULL DEFAULT NOW(),

    CONSTRAINT uq_analysis_snapshots_source_run_id
        UNIQUE (source_run_id)
);

CREATE INDEX IF NOT EXISTS idx_analysis_snapshots_timestamp
    ON analysis_snapshots(analysis_timestamp);

CREATE INDEX IF NOT EXISTS idx_analysis_snapshots_type_timestamp
    ON analysis_snapshots(snapshot_type, analysis_timestamp);

CREATE INDEX IF NOT EXISTS idx_analysis_snapshots_market_snapshot
    ON analysis_snapshots(market_snapshot_id);

CREATE INDEX IF NOT EXISTS idx_analysis_snapshots_market_state
    ON analysis_snapshots(market_state_id);

CREATE INDEX IF NOT EXISTS idx_analysis_snapshots_evidence
    ON analysis_snapshots USING GIN (evidence_package_json);

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1
        FROM pg_constraint
        WHERE conname = 'chk_analysis_snapshot_type'
          AND conrelid = 'analysis_snapshots'::regclass
    ) THEN
        ALTER TABLE analysis_snapshots
            ADD CONSTRAINT chk_analysis_snapshot_type
            CHECK (snapshot_type IN ('analysis', 'live'));
    END IF;
END $$;

-- ============================================================
-- 8.5. OUTCOME EVALUATIONS (PRE-SP-C.5)
-- ============================================================

CREATE TABLE IF NOT EXISTS outcome_evaluations (
    id SERIAL PRIMARY KEY,
    analysis_snapshot_id INTEGER NOT NULL REFERENCES analysis_snapshots(id),
    horizon_hours INTEGER NOT NULL,

    reference_time TIMESTAMP NOT NULL,
    target_time TIMESTAMP NOT NULL,
    actual_observation_time TIMESTAMP,

    outcome_status VARCHAR(20) NOT NULL DEFAULT 'PENDING',

    reference_rep_gold_price NUMERIC(20, 4),
    reference_xau_usd NUMERIC(20, 4),
    reference_usd_irr NUMERIC(20, 4),
    reference_premium_percent NUMERIC(10, 4),

    actual_rep_gold_price NUMERIC(20, 4),
    actual_xau_usd NUMERIC(20, 4),
    actual_usd_irr NUMERIC(20, 4),
    actual_premium_percent NUMERIC(10, 4),

    rep_gold_movement_percent NUMERIC(10, 4),
    rep_gold_direction VARCHAR(10),
    xau_usd_movement_percent NUMERIC(10, 4),
    xau_usd_direction VARCHAR(10),
    usd_irr_movement_percent NUMERIC(10, 4),
    usd_irr_direction VARCHAR(10),
    premium_movement_percent NUMERIC(10, 4),
    premium_direction VARCHAR(10),

    created_at TIMESTAMP NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMP,

    CONSTRAINT uq_outcome_eval_snapshot_horizon
        UNIQUE (analysis_snapshot_id, horizon_hours)
);

CREATE INDEX IF NOT EXISTS idx_outcome_eval_target_time
    ON outcome_evaluations(target_time);

CREATE INDEX IF NOT EXISTS idx_outcome_eval_status
    ON outcome_evaluations(outcome_status);

-- ============================================================
-- 8.7. ANALYSIS SNAPSHOTS INTELLIGENCE EXTENSION (PRE-SP-C.7)
-- ============================================================

ALTER TABLE analysis_snapshots
    ADD COLUMN IF NOT EXISTS intelligence_result_json JSONB;

CREATE INDEX IF NOT EXISTS idx_analysis_snapshots_intelligence
    ON analysis_snapshots USING GIN (intelligence_result_json);

-- ============================================================
-- 8.8. ANALYSIS SNAPSHOTS FEATURE EXTENSION (PRE-SP-C.8)
-- ============================================================

ALTER TABLE analysis_snapshots
    ADD COLUMN IF NOT EXISTS features_json JSONB;

CREATE INDEX IF NOT EXISTS idx_analysis_snapshots_features
    ON analysis_snapshots USING GIN (features_json);

-- ============================================================
-- 8.9. ANALYSIS SNAPSHOTS READ MODEL EXTENSION (PRE-SP-C.9)
-- ============================================================

ALTER TABLE analysis_snapshots
    ADD COLUMN IF NOT EXISTS analysis_read_model_json JSONB;

CREATE INDEX IF NOT EXISTS idx_analysis_snapshots_read_model
    ON analysis_snapshots USING GIN (analysis_read_model_json);

-- ============================================================
-- 10. PLATFORM CANDLES (PRE-SP-C.14A)
-- ============================================================

CREATE TABLE IF NOT EXISTS platform_candles (
    id SERIAL PRIMARY KEY,
    platform VARCHAR(50) NOT NULL,
    instrument VARCHAR(50) NOT NULL,
    timeframe VARCHAR(10) NOT NULL,
    bucket_start TIMESTAMP NOT NULL,
    bucket_end TIMESTAMP NOT NULL,
    open NUMERIC(30, 8) NOT NULL,
    high NUMERIC(30, 8) NOT NULL,
    low NUMERIC(30, 8) NOT NULL,
    close NUMERIC(30, 8) NOT NULL,
    candle_type VARCHAR(50) NOT NULL DEFAULT 'DERIVED_FROM_POINT_OBSERVATIONS',
    quote_side VARCHAR(10) NOT NULL DEFAULT 'SINGLE',
    source_quality VARCHAR(20) NOT NULL DEFAULT 'COMPLETE',
    observation_count INTEGER NOT NULL DEFAULT 0,
    collection_run_id VARCHAR(100),
    created_at TIMESTAMP NOT NULL DEFAULT NOW()
);

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
        WHERE conname = 'uq_platform_candles_identity'
          AND conrelid = 'platform_candles'::regclass
    ) THEN
        ALTER TABLE platform_candles
            ADD CONSTRAINT uq_platform_candles_identity
            UNIQUE (platform, instrument, timeframe, bucket_start, quote_side);
    END IF;
END $$;

CREATE INDEX IF NOT EXISTS idx_platform_candles_lookup
    ON platform_candles(platform, instrument, timeframe, quote_side, bucket_start);

CREATE INDEX IF NOT EXISTS idx_platform_candles_bucket
    ON platform_candles(bucket_start, bucket_end);

CREATE INDEX IF NOT EXISTS idx_platform_candles_quality
    ON platform_candles(source_quality);

-- ============================================================
-- 11. MARKET DAILY CANDLES (SP-D TA track, 2026-09-30)
-- ============================================================
-- Daily candles as an external source published them (tgju: 18K gold from
-- 2013-07-22, the dollar from 2011-11-26). Never mixed with platform prices.
-- Completed Tehran days only; first-seen values are never overwritten; a candle
-- whose low and high do not bound it is kept as published, flagged INCONSISTENT.
-- Migration: sql/neon_migration_daily_candles.sql (SP_C_HANDOFF.md section 41.6).

CREATE TABLE IF NOT EXISTS market_daily_candles (
    id SERIAL PRIMARY KEY,
    source VARCHAR(20) NOT NULL,
    instrument VARCHAR(50) NOT NULL,
    trade_date DATE NOT NULL,
    trade_date_jalali VARCHAR(10),
    open NUMERIC(20, 2) NOT NULL,
    high NUMERIC(20, 2) NOT NULL,
    low NUMERIC(20, 2) NOT NULL,
    close NUMERIC(20, 2) NOT NULL,
    unit VARCHAR(10) NOT NULL DEFAULT 'IRR',
    source_quality VARCHAR(20) NOT NULL DEFAULT 'COMPLETE',
    collected_at TIMESTAMP NOT NULL,
    CONSTRAINT uq_market_daily_candles_identity UNIQUE (source, instrument, trade_date)
);

-- ============================================================
-- 12. DIRECTION SNAPSHOTS (SP-D Direction, 2026-10-03)
-- ============================================================
-- The DIRECTION panel, computed by the first scheduled run from 06:00 and from 13:00
-- Tehran, with the forecasts it showed and their outcomes against tgju candles.
-- A panel is never rewritten; only outcomes and resolved_at are filled in later.
-- Migration: sql/neon_migration_direction.sql (SP_D_HANDOFF.md section 4).

CREATE TABLE IF NOT EXISTS direction_snapshots (
    id SERIAL PRIMARY KEY,
    local_date DATE NOT NULL,
    slot VARCHAR(8) NOT NULL,
    computed_at TIMESTAMP NOT NULL,
    candle_date DATE,
    price NUMERIC(20, 2),
    price_source VARCHAR(8),
    status VARCHAR(24) NOT NULL,
    model_version VARCHAR(24) NOT NULL,
    stance VARCHAR(24),
    panel JSONB NOT NULL,
    forecasts JSONB NOT NULL,
    outcomes JSONB,
    resolved_at TIMESTAMP,
    CONSTRAINT uq_direction_snapshots_slot UNIQUE (local_date, slot)
);

-- ============================================================
-- 13. PAPER PORTFOLIO (SP-D, 2026-10-04)
-- ============================================================
-- Hypothetical accounts trading whole grams of 18K under the owner's contract: one
-- trade and one 21:00 report per account per Tehran day (partial unique indexes).
-- Money in rial. Migration: sql/neon_migration_paper.sql (SP_D_HANDOFF.md section 9).

CREATE TABLE IF NOT EXISTS paper_accounts (
    id SERIAL PRIMARY KEY,
    name VARCHAR(32) NOT NULL UNIQUE,
    policy VARCHAR(40) NOT NULL,
    venue VARCHAR(20) NOT NULL,
    start_cash NUMERIC(20, 2) NOT NULL,
    started_at TIMESTAMP NOT NULL,
    pushes BOOLEAN NOT NULL DEFAULT FALSE,
    status VARCHAR(16) NOT NULL DEFAULT 'ACTIVE'
);

CREATE TABLE IF NOT EXISTS paper_activity (
    id SERIAL PRIMARY KEY,
    account_id INTEGER NOT NULL REFERENCES paper_accounts(id),
    at TIMESTAMP NOT NULL,
    local_date DATE NOT NULL,
    kind VARCHAR(12) NOT NULL,
    action VARCHAR(12),
    grams INTEGER,
    price NUMERIC(20, 2),
    cash NUMERIC(20, 2) NOT NULL,
    holding INTEGER NOT NULL,
    value NUMERIC(20, 2),
    reason TEXT,
    inputs JSONB,
    trade_no SMALLINT,
    CONSTRAINT ck_paper_trade_no CHECK (kind <> 'TRADE' OR trade_no IN (1, 2))
);

-- At most two trades a day (owner, 2026-10-04): sql/neon_migration_paper_two_trades.sql.
CREATE UNIQUE INDEX IF NOT EXISTS uq_paper_trade_slot
    ON paper_activity (account_id, local_date, trade_no) WHERE kind = 'TRADE';
CREATE UNIQUE INDEX IF NOT EXISTS uq_paper_one_report_a_day
    ON paper_activity (account_id, local_date) WHERE kind = 'REPORT';
CREATE INDEX IF NOT EXISTS ix_paper_activity_account_at
    ON paper_activity (account_id, at);

-- ============================================================
-- 14. IRAN-SIDE NODE READINGS (SP-D, 2026-10-07)
-- ============================================================
-- What the owner's phone in Iran reads where GitHub's runner is refused (Daric first),
-- inserted by the INSERT-only role iran_node, created by SQL and never through Neon's
-- API (an API role joins neon_superuser). Prices in rial. Migration:
-- sql/neon_migration_iran_node.sql (SP_D_HANDOFF.md section 30).

CREATE TABLE IF NOT EXISTS iran_node_readings (
    id BIGSERIAL PRIMARY KEY,
    node VARCHAR(20) NOT NULL,
    source VARCHAR(20) NOT NULL,
    instrument VARCHAR(40) NOT NULL,
    observed_at TIMESTAMP NOT NULL,
    bid NUMERIC(20, 2),
    ask NUMERIC(20, 2),
    value NUMERIC(20, 4),
    status VARCHAR(10) NOT NULL,
    detail TEXT,
    payload JSONB,
    received_at TIMESTAMP NOT NULL DEFAULT (now() AT TIME ZONE 'utc'),
    -- detail is the trading day: one run sends several days of a fund, stamped with the run's time
    CONSTRAINT uq_iran_node_readings_identity UNIQUE NULLS NOT DISTINCT (node, source, instrument, observed_at, detail)
);

CREATE INDEX IF NOT EXISTS ix_iran_node_readings_lookup
    ON iran_node_readings (source, instrument, observed_at DESC);

-- ============================================================
-- 15. THE NIGHTLY MESSAGE'S FORECASTS (SP-D, 2026-11-10)
-- ============================================================
-- What the 21:00 message committed to, written before its outcome and judged on the same
-- message's NOW line. forecast is never rewritten; only outcome and resolved_at are filled
-- in. Migration: sql/neon_migration_nightly_forecasts.sql (SP_D_HANDOFF.md section 109).

CREATE TABLE IF NOT EXISTS nightly_forecasts (
    id SERIAL PRIMARY KEY,
    local_date DATE NOT NULL,
    forecaster VARCHAR(32) NOT NULL,
    version VARCHAR(24) NOT NULL,
    recorded_at TIMESTAMP NOT NULL,
    base_price NUMERIC(20, 2) NOT NULL,
    due_date DATE NOT NULL,
    forecast JSONB NOT NULL,
    outcome JSONB,
    resolved_at TIMESTAMP,
    CONSTRAINT uq_nightly_forecasts_day UNIQUE (local_date, forecaster)
);

-- ============================================================
-- 16. THE NIGHTLY MESSAGES, AS SENT (SP-D, 2026-12-10)
-- ============================================================
-- The 21:00 NIGHT message and its chart, one row per Tehran day, written by the run that sent
-- them; a pull writes nothing. Migration: sql/neon_migration_nightly_messages.sql (SP_D_HANDOFF.md 117).

CREATE TABLE IF NOT EXISTS nightly_messages (
    id SERIAL PRIMARY KEY,
    local_date DATE NOT NULL,
    sent_at TIMESTAMP NOT NULL,
    accepted BOOLEAN NOT NULL,
    telegram_message_id BIGINT,
    text TEXT NOT NULL,
    chart_png BYTEA,
    chart_accepted BOOLEAN,
    CONSTRAINT uq_nightly_messages_day UNIQUE (local_date)
);

-- ============================================================
-- 9. VERIFICATION
-- ============================================================

SELECT
    table_name
FROM information_schema.tables
WHERE table_schema = 'public'
  AND table_name IN (
      'market_snapshots',
      'platform_prices',
      'market_states',
      'system_events',
      'market_hypotheses',
      'news_events',
      'price_observations',
      'analysis_snapshots',
      'outcome_evaluations',
      'platform_candles',
      'market_daily_candles',
      'direction_snapshots',
      'paper_accounts',
      'paper_activity',
      'iran_node_readings',
      'nightly_forecasts',
      'nightly_messages'
  )
ORDER BY table_name;

-- SP-C.1: collection provenance and decision context.
-- collection_mode distinguishes scheduled runs from user-triggered updates, so the
-- canonical series is not polluted by irregular user activity. Rows written before
-- the SP-C.1 migration carry 'unknown' because the distinction was never recorded.
-- valuation_context_json records the relative valuation behind each decision so the
-- scorecard can attribute an outcome to what the system actually knew.

CREATE INDEX IF NOT EXISTS idx_market_snapshots_mode_time
    ON market_snapshots(collection_mode, timestamp);

CREATE INDEX IF NOT EXISTS idx_price_observations_mode_time
    ON price_observations(collection_mode, timestamp);

CREATE INDEX IF NOT EXISTS idx_market_states_valuation_context
    ON market_states USING GIN (valuation_context_json);
