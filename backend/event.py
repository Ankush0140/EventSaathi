from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo

IST = ZoneInfo("Asia/Kolkata")
LEGACY_EVENT_ID = 1

TEAMS = [
    {"id": "production", "name": "Production", "lead": "Meera Joshi", "role": "Stage & venue", "hindi": "प्रोडक्शन",
     "aliases": ["production", "production team", "प्रोडक्शन", "प्रोडक्शन टीम", "प्रोडकशन", "प्रोडकशन टीम", "प्रोडक्शन दल", "उत्पादन टीम"]},
    {"id": "technical", "name": "Technical", "lead": "Arjun Rao", "role": "Sound, lights & AV", "hindi": "टेक्निकल",
     "aliases": ["technical", "technical team", "tech team", "av team", "sound team", "टेक्निकल", "टेक्निकल टीम", "टेक टीम", "तकनीकी टीम", "साउंड टीम"]},
    {"id": "hospitality", "name": "Hospitality", "lead": "Nisha Khan", "role": "Guests & registration", "hindi": "हॉस्पिटैलिटी",
     "aliases": ["hospitality", "hospitality team", "guest team", "हॉस्पिटैलिटी", "हॉस्पिटैलिटी टीम", "हॉस्पिटेलिटी टीम", "अतिथि टीम"]},
    {"id": "logistics", "name": "Logistics", "lead": "Kabir Shah", "role": "Vendors & transport", "hindi": "लॉजिस्टिक्स",
     "aliases": ["logistics", "logistics team", "vendor team", "लॉजिस्टिक्स", "लॉजिस्टिक्स टीम", "लॉजिस्टिक टीम", "लॉजिस्टिक्स दल"]},
    {"id": "catering", "name": "Catering", "lead": "Riya Kulkarni", "role": "Food & refreshments", "hindi": "कैटरिंग",
     "aliases": ["catering", "catering team", "food team", "कैटरिंग", "कैटरिंग टीम", "खानपान टीम"]},
]

TEAMS_BY_ID = {team["id"]: team for team in TEAMS}

EVENT = {
    "name": "Udaan Creative Summit",
    "venue": "Lotus Convention Hall",
    "city": "Pune",
    "duration": "1-day event",
}

ITINERARY = [
    {"time": "09:00", "title": "Doors open & registration", "team": "hospitality"},
    {"time": "10:00", "title": "Opening keynote", "team": "production"},
    {"time": "12:30", "title": "Networking lunch", "team": "catering"},
    {"time": "14:00", "title": "Creator workshops", "team": "technical"},
    {"time": "17:30", "title": "Closing showcase", "team": "production"},
]

SAMPLE_TASKS = [
    ("Sound check on main stage", "technical", 16, 30, "open"),
    ("Arrange speaker welcome kits", "hospitality", 15, 0, "open"),
    ("Confirm vendor loading slots", "logistics", 18, 0, "open"),
    ("Set up the registration desk", "hospitality", 9, 0, "completed"),
    ("Lay out the lunch service", "catering", 12, 0, "completed"),
    ("Print backstage passes", "production", 14, 0, "completed"),
]


def demo_time(day, hour, minute=0):
    return datetime.combine(day, time(hour, minute), IST)


def seed(db, now):
    if db.execute("SELECT 1 FROM metadata WHERE key = 'seed_date'").fetchone():
        return

    day = now.astimezone(IST).date()
    db.execute("INSERT INTO metadata VALUES ('seed_date', ?)", (day.isoformat(),))
    for index, (title, team, hour, minute, status) in enumerate(SAMPLE_TASKS, start=1):
        created_at = (now - timedelta(minutes=40 - index * 5)).isoformat()
        completed_at = (now - timedelta(minutes=16 - index)).isoformat() if status == "completed" else None
        db.execute(
            "INSERT INTO tasks (title, team, due_at, status, created_at, completed_at) VALUES (?, ?, ?, ?, ?, ?)",
            (title, team, demo_time(day, hour, minute).isoformat(), status, created_at, completed_at),
        )
        db.execute("INSERT INTO activity (task_id, action, occurred_at) VALUES (?, ?, ?)",
                   (index, "created", created_at))
        if completed_at:
            db.execute("INSERT INTO activity (task_id, action, occurred_at) VALUES (?, ?, ?)",
                       (index, "completed", completed_at))
