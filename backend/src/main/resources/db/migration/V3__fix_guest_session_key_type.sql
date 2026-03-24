-- chat_sessions.guest_session_key 컬럼 타입을 VARCHAR → UUID로 변경
-- ddl-auto: update는 컬럼 타입을 자동으로 바꾸지 않으므로 Flyway로 명시적 처리
ALTER TABLE chat_sessions
    ALTER COLUMN guest_session_key TYPE UUID USING guest_session_key::UUID;
