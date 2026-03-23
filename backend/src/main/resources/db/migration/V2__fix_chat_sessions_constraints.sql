-- Allow guest sessions (user_id can be NULL)
ALTER TABLE chat_sessions ALTER COLUMN user_id DROP NOT NULL;

-- Fix status CHECK constraint to include ENDED (was ACTIVE/CLOSED only)
ALTER TABLE chat_sessions DROP CONSTRAINT IF EXISTS chat_sessions_status_check;
ALTER TABLE chat_sessions ADD CONSTRAINT chat_sessions_status_check
    CHECK (status::text = ANY (ARRAY['ACTIVE'::character varying, 'ENDED'::character varying, 'CLOSED'::character varying]::text[]));
