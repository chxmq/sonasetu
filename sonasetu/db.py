"""SQLite schema and connections.

The jeweller writes entries, settlements and payments. The karigar answers each one once (ack).
Nothing is edited or deleted: a mistake is cancelled with a reason (void) and written again.
"""
import os
import sqlite3
from pathlib import Path

LANGS = ("hi", "en")
PARTY_TYPES = ("karigar", "workshop")
WORK_TYPES = ("plain", "studded", "antique", "repair", "polish")
BASES = ("issued", "finished")
LABOUR_BASES = ("per_gram", "per_piece", "fixed")
KINDS = ("issue", "receipt", "scrap")
TOUCH_METHODS = ("declared", "touchstone", "karat_meter", "xrf", "hallmark", "refiner")
PAY_MODES = ("upi", "cash")
CONFIRMABLE = ("entry", "settlement", "payment")  # what the karigar confirms or disputes
APPEND_ONLY = CONFIRMABLE + ("ack", "void", "job")
SCHEMA_VERSION = 2  # raise when the schema changes; an older database then refuses to start


def _in(values: tuple) -> str:
    return "(" + ", ".join(f"'{v}'" for v in values) + ")"


SCHEMA = f"""
CREATE TABLE IF NOT EXISTS jeweller (
  id INTEGER PRIMARY KEY,
  name TEXT NOT NULL,
  phone TEXT NOT NULL UNIQUE,
  pass_hash TEXT NOT NULL,
  upi_vpa TEXT,
  gstin TEXT,
  address TEXT
);
CREATE TABLE IF NOT EXISTS karigar (            -- one per phone, shared by every jeweller he works for
  id INTEGER PRIMARY KEY,
  name TEXT NOT NULL,
  phone TEXT NOT NULL UNIQUE,
  lang TEXT NOT NULL CHECK (lang IN {_in(LANGS)}),
  upi_vpa TEXT
);
CREATE TABLE IF NOT EXISTS relationship (       -- one jeweller's account with one karigar
  id INTEGER PRIMARY KEY,
  jeweller_id INTEGER NOT NULL REFERENCES jeweller(id),
  karigar_id INTEGER NOT NULL REFERENCES karigar(id),
  party_type TEXT NOT NULL CHECK (party_type IN {_in(PARTY_TYPES)}),
  cap_fine_mg INTEGER CHECK (cap_fine_mg > 0),  -- most fine gold he may hold; NULL = no limit
  gstin TEXT,                                   -- this jeweller's record of him, for job-work challans
  address TEXT,
  state_code TEXT,
  UNIQUE (jeweller_id, karigar_id)
);
CREATE TABLE IF NOT EXISTS job (                -- an order and its agreed terms
  id INTEGER PRIMARY KEY,
  relationship_id INTEGER NOT NULL REFERENCES relationship(id),
  title TEXT NOT NULL,
  work_type TEXT NOT NULL CHECK (work_type IN {_in(WORK_TYPES)}),
  target_touch_bp INTEGER NOT NULL CHECK (target_touch_bp BETWEEN 1 AND 10000),
  wastage_bp INTEGER NOT NULL CHECK (wastage_bp BETWEEN 0 AND 10000),
  basis TEXT NOT NULL CHECK (basis IN {_in(BASES)}),
  labour_basis TEXT NOT NULL CHECK (labour_basis IN {_in(LABOUR_BASES)}),
  labour_paise INTEGER NOT NULL CHECK (labour_paise >= 0),
  due_date TEXT NOT NULL,
  occasion_date TEXT,
  created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS entry (              -- one weighing: gold out, or work or scrap back
  id INTEGER PRIMARY KEY,
  job_id INTEGER NOT NULL REFERENCES job(id),
  kind TEXT NOT NULL CHECK (kind IN {_in(KINDS)}),
  gross_mg INTEGER NOT NULL CHECK (gross_mg > 0),
  stone_mg INTEGER NOT NULL CHECK (stone_mg >= 0 AND stone_mg < gross_mg),
  touch_bp INTEGER NOT NULL CHECK (touch_bp BETWEEN 1 AND 10000),
  touch_method TEXT NOT NULL CHECK (touch_method IN {_in(TOUCH_METHODS)}),
  fine_mg INTEGER NOT NULL,                     -- worked out once, when written
  pieces INTEGER NOT NULL CHECK (pieces >= 0),
  note TEXT,
  created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS settlement (         -- the job's account, frozen when the jeweller sends it
  id INTEGER PRIMARY KEY,
  job_id INTEGER NOT NULL REFERENCES job(id),
  issued_mg INTEGER NOT NULL,
  finished_mg INTEGER NOT NULL,
  scrap_mg INTEGER NOT NULL,
  allowance_mg INTEGER NOT NULL,
  earned_mg INTEGER NOT NULL,
  shortfall_mg INTEGER NOT NULL,
  labour_paise INTEGER NOT NULL,
  bhav_paise_per_g INTEGER CHECK (bhav_paise_per_g > 0),  -- NULL: gold owed stays owed in gold
  net_paise INTEGER NOT NULL,                   -- + jeweller pays karigar, - karigar pays jeweller
  created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS payment (
  id INTEGER PRIMARY KEY,
  settlement_id INTEGER NOT NULL REFERENCES settlement(id),
  mode TEXT NOT NULL CHECK (mode IN {_in(PAY_MODES)}),
  ref TEXT,
  created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS ack (                -- the karigar's one answer
  id INTEGER PRIMARY KEY,
  subject TEXT NOT NULL CHECK (subject IN {_in(CONFIRMABLE)}),
  subject_id INTEGER NOT NULL,
  action TEXT NOT NULL CHECK (action IN ('confirm', 'dispute')),
  note TEXT,
  at TEXT NOT NULL,
  UNIQUE (subject, subject_id)
);
CREATE TABLE IF NOT EXISTS void (               -- the jeweller cancelling something he wrote
  subject TEXT NOT NULL CHECK (subject IN {_in(CONFIRMABLE)}),
  subject_id INTEGER NOT NULL,
  reason TEXT NOT NULL,
  at TEXT NOT NULL,
  PRIMARY KEY (subject, subject_id)
);
CREATE TABLE IF NOT EXISTS message (            -- WhatsApp and simulator traffic; a log, not the ledger
  id INTEGER PRIMARY KEY,
  phone TEXT NOT NULL,                          -- the other end: a karigar, or a jeweller for escalations
  karigar_id INTEGER REFERENCES karigar(id),
  jeweller_id INTEGER REFERENCES jeweller(id),  -- the jeweller it concerns; NULL = all of the karigar's jewellers
  channel TEXT NOT NULL CHECK (channel IN ('whatsapp', 'sim')),
  direction TEXT NOT NULL CHECK (direction IN ('in', 'out')),
  kind TEXT NOT NULL,                           -- ledger, reply, reminder, escalation, ask_reason, reason, ...
  body TEXT,
  buttons TEXT,                                 -- JSON [[id, title], ...]
  subject TEXT,
  subject_id INTEGER,
  media TEXT,                                   -- file name of a voice note, under MEDIA_DIR
  intent TEXT,                                  -- what the assistant understood: intent:order:backend
  wamid TEXT UNIQUE,                            -- WhatsApp's message id; repeats are ignored
  dedupe_key TEXT UNIQUE,                       -- one reminder per job per day
  status TEXT NOT NULL,
  error TEXT,
  created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS message_karigar ON message (karigar_id, id);
CREATE INDEX IF NOT EXISTS message_pending ON message (status) WHERE status = 'pending';
"""
for _t in CONFIRMABLE:
    SCHEMA += f"""
CREATE VIEW IF NOT EXISTS {_t}_all AS
  SELECT x.*, a.action AS ack, a.note AS ack_note, a.at AS ack_at, v.reason AS void_reason, v.at AS void_at
  FROM {_t} x
  LEFT JOIN ack a ON a.subject = '{_t}' AND a.subject_id = x.id
  LEFT JOIN void v ON v.subject = '{_t}' AND v.subject_id = x.id;
CREATE VIEW IF NOT EXISTS {_t}_live AS SELECT * FROM {_t}_all WHERE void_at IS NULL;
"""
for _t in APPEND_ONLY:
    for _op in ("UPDATE", "DELETE"):
        SCHEMA += (f"CREATE TRIGGER IF NOT EXISTS {_t}_no_{_op.lower()} BEFORE {_op} ON {_t} "
                   f"BEGIN SELECT RAISE(ABORT, '{_t} rows are never changed or deleted'); END;\n")


class StaleDatabase(RuntimeError):
    pass


def connect() -> sqlite3.Connection:
    # shortcut: one SQLite file, enough for one small server; move to Postgres when the app needs a second instance.
    # isolation_level=None: transactions are opened and closed by the caller (see app.get_conn).
    path = Path(os.environ.get("SONASETU_DB", "sonasetu.db"))
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path, isolation_level=None, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init() -> None:
    # shortcut: no migrations. After a schema change, delete the database file and seed again.
    conn = connect()
    try:
        version = conn.execute("PRAGMA user_version").fetchone()[0]
        has_tables = conn.execute("SELECT 1 FROM sqlite_master WHERE name = 'jeweller'").fetchone()
        if has_tables and version != SCHEMA_VERSION:
            raise StaleDatabase(f"The database is from an older version of SonaSetu (schema {version}, need "
                                f"{SCHEMA_VERSION}). Delete it and run: uv run python -m sonasetu.seed")
        # WAL does not work on network file shares such as Azure App Service's /home; set SQLITE_JOURNAL=DELETE there.
        journal = os.environ.get("SQLITE_JOURNAL", "WAL").upper()
        if journal not in ("WAL", "DELETE"):
            raise ValueError("SQLITE_JOURNAL must be WAL or DELETE")
        conn.execute(f"PRAGMA journal_mode = {journal}")
        conn.executescript(SCHEMA)
        conn.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
    finally:
        conn.close()
