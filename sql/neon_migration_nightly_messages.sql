-- SP-D incremental Neon migration: nightly_messages (SP_D_HANDOFF.md sections 116.3 and 117).
-- Adds one new table. No existing table, column or row is touched.
--
-- Why. The owner, 2026-12-10: "is it possible to record the night msgs in the db, both the content
-- and the chart, so we could track it here as well, and review the flaws ??", approved the same day
-- ("yes, approve the new table"). The 21:00 run writes the NIGHT message exactly as it sent it, and the
-- chart's PNG beside it, so any night can be read again and its flaws reviewed against the record.
--
-- One row per Tehran day: the 21:00 message only. A pull (/Analyze) writes nothing, by design
-- (SP_D_HANDOFF.md 104.5). accepted is whether Telegram accepted the first part; a day whose send was
-- refused keeps its row with accepted false, so a refusal is on the record too.
-- Size, measured 2026-12-10: a chart of 108,318 bytes, a text of 1-3 KB; about 3.3 MB a month.
--
-- Rollback is at the bottom of this file.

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

COMMENT ON TABLE nightly_messages IS
    'The 21:00 NIGHT message as sent, with its chart. local_date is the Tehran day, sent_at UTC; '
    'accepted is Telegram''s answer to the first part. SP_D_HANDOFF.md 116.3, 117.';

-- --------------------------------------------------------------------------
-- Verification
-- --------------------------------------------------------------------------
-- SELECT column_name, data_type, is_nullable FROM information_schema.columns
--  WHERE table_name = 'nightly_messages' ORDER BY ordinal_position;     -- 8 columns
-- SELECT conname FROM pg_constraint
--  WHERE conrelid = 'nightly_messages'::regclass;                       -- pkey, day
-- SELECT COUNT(*) FROM nightly_messages;                                -- 0 until the first night

-- --------------------------------------------------------------------------
-- Rollback (discards every kept message)
-- --------------------------------------------------------------------------
-- DROP TABLE IF EXISTS nightly_messages;
