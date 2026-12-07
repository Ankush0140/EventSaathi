ALTER TABLE event_memberships ADD COLUMN revoked_at TEXT;

CREATE TABLE enrollment_codes (
    code_hash TEXT NOT NULL PRIMARY KEY
        CHECK (length(code_hash) = 64 AND code_hash NOT GLOB '*[^0-9a-f]*'),
    event_id INTEGER NOT NULL,
    team_id TEXT NOT NULL,
    issued_by INTEGER NOT NULL,
    expires_at INTEGER NOT NULL,
    consumed_at INTEGER,
    FOREIGN KEY (event_id, team_id) REFERENCES teams(event_id, id),
    FOREIGN KEY (event_id, issued_by) REFERENCES event_memberships(event_id, user_id)
);
CREATE INDEX enrollment_codes_by_manager ON enrollment_codes(event_id, issued_by);
CREATE INDEX enrollment_codes_by_team ON enrollment_codes(event_id, team_id);
CREATE INDEX enrollment_codes_expiry ON enrollment_codes(expires_at);

CREATE TABLE auth_rate_limits (
    bucket TEXT PRIMARY KEY NOT NULL,
    expires_at INTEGER NOT NULL,
    count INTEGER NOT NULL CHECK (count > 0)
);
CREATE INDEX auth_rate_limits_expiry ON auth_rate_limits(expires_at);

CREATE TABLE scoped_conversations (
    event_id INTEGER NOT NULL,
    user_id INTEGER NOT NULL,
    auth_session TEXT NOT NULL REFERENCES auth_sessions(token_hash) ON DELETE CASCADE,
    conversation_id TEXT NOT NULL,
    context TEXT NOT NULL,
    draft TEXT NOT NULL,
    expires_at INTEGER NOT NULL,
    PRIMARY KEY (event_id, user_id, auth_session, conversation_id),
    FOREIGN KEY (event_id, user_id) REFERENCES event_memberships(event_id, user_id)
);
CREATE INDEX scoped_conversations_expiry ON scoped_conversations(expires_at);
CREATE INDEX scoped_conversations_auth_session ON scoped_conversations(auth_session);

CREATE TABLE scoped_receipts (
    event_id INTEGER NOT NULL,
    user_id INTEGER NOT NULL,
    auth_session TEXT NOT NULL REFERENCES auth_sessions(token_hash) ON DELETE CASCADE,
    conversation_id TEXT NOT NULL,
    request_id TEXT NOT NULL,
    context TEXT NOT NULL,
    request_hash TEXT NOT NULL,
    response TEXT NOT NULL,
    expires_at INTEGER NOT NULL,
    PRIMARY KEY (event_id, user_id, auth_session, conversation_id, request_id),
    FOREIGN KEY (event_id, user_id) REFERENCES event_memberships(event_id, user_id)
);
CREATE INDEX scoped_receipts_expiry ON scoped_receipts(expires_at);
CREATE INDEX scoped_receipts_auth_session ON scoped_receipts(auth_session);
