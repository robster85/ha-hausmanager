"""Konstanten der Integration Hausmanager."""

DOMAIN = "hausmanager"

STORAGE_KEY = "hausmanager.data"
STORAGE_VERSION = 1

# Erledigte Termine so lange im Speicher behalten (für Wochenpunkte und Rückblick)
KEEP_DONE_DAYS = 35

# Sekunden, die nach einer Änderung an Personen oder Bedarfs-Aufgaben gewartet
# wird, bevor die Entitäten neu aufgebaut werden (fasst mehrere Änderungen zusammen)
RELOAD_DELAY = 2

# Die Karte zeigt als Vorschau morgen und übermorgen; vorziehen lässt sich bis eine Woche voraus
PREVIEW_DAYS = 2
PULL_MAX_DAYS = 7

# Dispatcher-Signal bei jeder Änderung, für die Dashboard-Karte
SIGNAL_BOARD = "hausmanager_board"

# Die Dashboard-Karte liefert die Integration selbst aus
CARD_DIR = "frontend"
CARD_URL_BASE = "/hausmanager_static"
CARD_FILE = "hausmanager-card.js"
EINKAUF_CARD_FILE = "hausmanager-einkauf-card.js"

EVENT_TASK_COMPLETED = "hausmanager_task_completed"
EVENT_TASK_UNDONE = "hausmanager_task_undone"
EVENT_TASK_RELEASED = "hausmanager_task_released"
EVENT_TASK_RESOLVED = "hausmanager_task_resolved"

FAMILY_LIST = "family"
FAMILY_LIST_NAME = "Familie"

# Einstellung unter „Konfigurieren“: neue Termine automatisch zuteilen
CONF_AUTO_ASSIGN = "auto_assign"
# Alterstabelle für den Anteil von Kindern (Text wie „6:20, 8:25“)
CONF_AGE_SHARES = "age_shares"
# Haushalt aussetzen, solange eine Entität einen Zustand hat (z. B. ein Modus „Urlaub“)
CONF_HOUSEHOLD_ENTITY = "household_entity"
CONF_HOUSEHOLD_STATE = "household_state"
# Benutzer (IDs), die ohne Adminrechte Aufgaben auf der Karte pflegen dürfen, z. B. ein Familien-Tablet
CONF_MAINTAIN_USERS = "maintain_users"

# So viele Tage merkt sich die Integration, an denen der Haushalt ausgesetzt war
AWAY_DAYS_KEEP = 60

SERVICE_COMPLETE = "complete"
SERVICE_UNDO = "undo"
SERVICE_POSTPONE = "postpone"
SERVICE_SKIP = "skip"
SERVICE_SET_DURATION = "set_duration"
SERVICE_ASSIGN = "assign"
SERVICE_TRIGGER = "trigger"
SERVICE_PULL = "pull"
SERVICE_RELEASE = "release"
SERVICE_SET_PREFERENCE = "set_preference"
SERVICE_GENERATE = "generate"
SERVICE_SET_PERSON = "set_person"
SERVICE_REMOVE_PERSON = "remove_person"
SERVICE_SET_TASK = "set_task"
SERVICE_REMOVE_TASK = "remove_task"
SERVICE_IMPORT_DATA = "import_data"
SERVICE_EXPORT_DATA = "export_data"
SERVICE_AUTO_ASSIGN = "auto_assign"
SERVICE_NEW_SEASON = "new_season"
SERVICE_SUSPEND = "suspend"
SERVICE_RESUME = "resume"
SERVICE_RESOLVE = "resolve"
SERVICE_CLAIM = "claim"

ATTR_OCCURRENCE_ID = "occurrence_id"
ATTR_TASK_ID = "task_id"
ATTR_PERSON = "person"
ATTR_PERSON_ID = "person_id"
ATTR_DAYS = "days"
ATTR_MINUTES = "minutes"
ATTR_DAY = "day"
ATTR_PREFERENCE = "preference"
ATTR_PERSONS = "persons"
ATTR_MANUAL = "manual"
ATTR_TASKS = "tasks"
ATTR_UNTIL = "until"
