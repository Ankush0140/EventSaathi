CREATE TABLE events (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    venue TEXT NOT NULL,
    city TEXT NOT NULL,
    duration TEXT NOT NULL,
    event_date TEXT NOT NULL,
    time_zone TEXT NOT NULL DEFAULT 'Asia/Kolkata'
);

CREATE TABLE users (
    id INTEGER PRIMARY KEY,
    username TEXT NOT NULL COLLATE NOCASE UNIQUE,
    display_name TEXT NOT NULL,
    password_hash TEXT NOT NULL,
    disabled_at TEXT
);

CREATE TABLE teams (
    event_id INTEGER NOT NULL REFERENCES events(id),
    id TEXT NOT NULL,
    name TEXT NOT NULL,
    lead TEXT NOT NULL DEFAULT '',
    role TEXT NOT NULL DEFAULT '',
    hindi_name TEXT NOT NULL DEFAULT '',
    PRIMARY KEY (event_id, id),
    UNIQUE (event_id, name COLLATE NOCASE)
);

CREATE TABLE event_memberships (
    event_id INTEGER NOT NULL REFERENCES events(id),
    user_id INTEGER NOT NULL REFERENCES users(id),
    role TEXT NOT NULL CHECK (role IN ('manager', 'member')),
    team_id TEXT,
    CHECK (role = 'manager' OR team_id IS NOT NULL),
    PRIMARY KEY (event_id, user_id),
    UNIQUE (event_id, team_id, user_id),
    FOREIGN KEY (event_id, team_id) REFERENCES teams(event_id, id)
);
CREATE INDEX event_memberships_by_user ON event_memberships(user_id, event_id);

CREATE TABLE team_aliases (
    event_id INTEGER NOT NULL,
    team_id TEXT NOT NULL,
    alias TEXT NOT NULL,
    alias_key TEXT NOT NULL,
    PRIMARY KEY (event_id, alias_key),
    FOREIGN KEY (event_id, team_id) REFERENCES teams(event_id, id)
);
CREATE INDEX team_aliases_by_team ON team_aliases(event_id, team_id);

CREATE TABLE itinerary_items (
    event_id INTEGER NOT NULL,
    position INTEGER NOT NULL CHECK (position >= 1),
    title TEXT NOT NULL,
    starts_at TEXT NOT NULL,
    team_id TEXT NOT NULL,
    PRIMARY KEY (event_id, position),
    FOREIGN KEY (event_id, team_id) REFERENCES teams(event_id, id)
);
CREATE INDEX itinerary_items_by_team ON itinerary_items(event_id, team_id);

CREATE TABLE auth_sessions (
    token_hash TEXT NOT NULL PRIMARY KEY
        CHECK (length(token_hash) = 64 AND token_hash NOT GLOB '*[^0-9a-f]*'),
    user_id INTEGER NOT NULL REFERENCES users(id),
    created_at TEXT NOT NULL,
    expires_at TEXT NOT NULL,
    revoked_at TEXT
);
CREATE INDEX auth_sessions_by_user ON auth_sessions(user_id, expires_at);

CREATE TABLE tasks (
    id INTEGER PRIMARY KEY,
    event_id INTEGER NOT NULL REFERENCES events(id),
    title TEXT NOT NULL,
    assigned_team_id TEXT NOT NULL,
    assignee_user_id INTEGER,
    version INTEGER NOT NULL DEFAULT 1 CHECK (typeof(version) = 'integer' AND version >= 1),
    due_at TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('open', 'completed')),
    created_at TEXT NOT NULL,
    completed_at TEXT,
    deleted_at TEXT,
    UNIQUE (event_id, id),
    FOREIGN KEY (event_id, assigned_team_id) REFERENCES teams(event_id, id),
    FOREIGN KEY (event_id, assigned_team_id, assignee_user_id)
        REFERENCES event_memberships(event_id, team_id, user_id)
);
CREATE INDEX tasks_event_status_due ON tasks(event_id, deleted_at, status DESC, due_at, id);
CREATE INDEX tasks_event_team_assignee ON tasks(event_id, assigned_team_id, assignee_user_id);

CREATE TABLE activity (
    id INTEGER PRIMARY KEY,
    event_id INTEGER NOT NULL,
    actor_user_id INTEGER,
    task_id INTEGER NOT NULL,
    sequence INTEGER NOT NULL CHECK (typeof(sequence) = 'integer' AND sequence >= 1),
    action TEXT NOT NULL CHECK (action IN ('created', 'edited', 'completed', 'deleted')),
    occurred_at TEXT NOT NULL,
    UNIQUE (event_id, sequence),
    FOREIGN KEY (event_id, task_id) REFERENCES tasks(event_id, id),
    FOREIGN KEY (event_id, actor_user_id) REFERENCES event_memberships(event_id, user_id)
);
CREATE INDEX activity_event_task ON activity(event_id, task_id);
CREATE INDEX activity_event_actor ON activity(event_id, actor_user_id);
CREATE INDEX activity_event_recent ON activity(event_id, occurred_at DESC, id DESC);
