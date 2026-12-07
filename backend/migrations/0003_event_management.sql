ALTER TABLE events ADD COLUMN category TEXT NOT NULL DEFAULT 'other'
    CHECK (category IN ('wedding','corporate','conference','exhibition','social','other'));
ALTER TABLE events ADD COLUMN end_date TEXT CHECK (end_date IS NULL OR end_date >= event_date);
ALTER TABLE events ADD COLUMN description TEXT NOT NULL DEFAULT '';
ALTER TABLE events ADD COLUMN status TEXT NOT NULL DEFAULT 'upcoming'
    CHECK (status IN ('upcoming','active','completed','archived'));
UPDATE events SET end_date = event_date, status = 'active';

ALTER TABLE itinerary_items ADD COLUMN ends_at TEXT CHECK (ends_at IS NULL OR ends_at > starts_at);
ALTER TABLE itinerary_items ADD COLUMN location TEXT NOT NULL DEFAULT '';
ALTER TABLE itinerary_items ADD COLUMN notes TEXT NOT NULL DEFAULT '';
ALTER TABLE itinerary_items ADD COLUMN removed_at TEXT;
CREATE INDEX itinerary_visible_by_time ON itinerary_items(event_id, removed_at, starts_at);

ALTER TABLE enrollment_codes ADD COLUMN target_username TEXT COLLATE NOCASE;

CREATE TABLE selected_events (
    auth_session TEXT PRIMARY KEY NOT NULL REFERENCES auth_sessions(token_hash) ON DELETE CASCADE,
    event_id INTEGER NOT NULL REFERENCES events(id)
);

DELETE FROM scoped_conversations;
