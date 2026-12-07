ALTER TABLE tasks ADD COLUMN priority TEXT NOT NULL DEFAULT 'normal'
    CHECK (priority IN ('low', 'normal', 'high', 'urgent'));
ALTER TABLE tasks ADD COLUMN in_progress INTEGER NOT NULL DEFAULT 0
    CHECK (in_progress IN (0, 1) AND (in_progress = 0 OR status = 'open'));
ALTER TABLE activity ADD COLUMN detail TEXT;

DROP TABLE selected_events;
CREATE TABLE selected_events (
    auth_session TEXT NOT NULL REFERENCES auth_sessions(token_hash) ON DELETE CASCADE,
    workspace_id TEXT NOT NULL,
    event_id INTEGER NOT NULL REFERENCES events(id),
    PRIMARY KEY (auth_session, workspace_id)
);
ALTER TABLE scoped_conversations ADD COLUMN workspace_id TEXT NOT NULL DEFAULT 'legacy-workspace';
ALTER TABLE scoped_receipts ADD COLUMN workspace_id TEXT NOT NULL DEFAULT 'legacy-workspace';
DELETE FROM scoped_conversations;
DELETE FROM scoped_receipts;
CREATE INDEX conversations_by_workspace ON scoped_conversations(auth_session, workspace_id);
CREATE INDEX receipts_by_workspace ON scoped_receipts(auth_session, workspace_id);

CREATE TABLE issues (
    id INTEGER PRIMARY KEY,
    event_id INTEGER NOT NULL REFERENCES events(id),
    reporter_user_id INTEGER NOT NULL,
    team_id TEXT,
    title TEXT NOT NULL,
    description TEXT NOT NULL,
    priority TEXT NOT NULL CHECK (priority IN ('low','normal','high','urgent')),
    status TEXT NOT NULL DEFAULT 'open' CHECK (status IN ('open','resolved')),
    created_at TEXT NOT NULL,
    resolved_at TEXT,
    resolved_by INTEGER,
    UNIQUE (event_id,id),
    FOREIGN KEY (event_id,reporter_user_id) REFERENCES event_memberships(event_id,user_id),
    FOREIGN KEY (event_id,resolved_by) REFERENCES event_memberships(event_id,user_id),
    FOREIGN KEY (event_id,team_id) REFERENCES teams(event_id,id)
);
CREATE INDEX issues_by_event ON issues(event_id,created_at DESC,id DESC);

CREATE TABLE notifications (
    id INTEGER PRIMARY KEY,
    event_id INTEGER NOT NULL,
    user_id INTEGER NOT NULL,
    dedupe_key TEXT NOT NULL,
    message TEXT NOT NULL,
    created_at TEXT NOT NULL,
    read_at TEXT,
    FOREIGN KEY (event_id,user_id) REFERENCES event_memberships(event_id,user_id),
    UNIQUE (event_id,user_id,dedupe_key)
);
CREATE INDEX notifications_by_user ON notifications(event_id,user_id,created_at DESC,id DESC);
