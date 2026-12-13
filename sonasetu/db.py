"""SQLite schema, connections and write transactions.

The jeweller writes entries, settlements and payments. The karigar answers each one once (ack).
Nothing is edited or deleted: a mistake is cancelled with a reason (void) and written again.
"""
import os
import sqlite3
from contextlib import contextmanager
from pathlib import Path

LANGS = ("hi", "en", "kn")
PARTY_TYPES = ("karigar", "workshop")
WORK_TYPES = ("plain", "studded", "antique", "repair", "polish")
BASES = ("issued", "finished")
LABOUR_BASES = ("per_gram", "per_piece", "fixed")
KINDS = ("issue", "receipt", "scrap")
TOUCH_METHODS = ("declared", "touchstone", "karat_meter", "xrf", "hallmark", "refiner")
PAY_MODES = ("upi", "cash", "gold")  # gold: fine gold handed over to clear gold left owed by a settlement
CONFIRMABLE = ("entry", "settlement", "payment")  # what the karigar confirms or disputes
APPEND_ONLY = CONFIRMABLE + ("ack", "void", "job", "due_change", "photo")
SCHEMA_VERSION = 6  # raise when the schema changes, and add the step to MIGRATIONS
OLDEST_MIGRATABLE = 3


def _payment_table(name: str) -> str:
    return f"""CREATE TABLE IF NOT EXISTS {name} (
  id INTEGER PRIMARY KEY,
  settlement_id INTEGER NOT NULL REFERENCES settlement(id),
  mode TEXT NOT NULL CHECK (mode IN {_in(PAY_MODES)}),
  amount INTEGER NOT NULL CHECK (amount > 0),   -- paise; for mode 'gold', milligrams of fine gold
  ref TEXT,
  created_at TEXT NOT NULL
);"""


def _relationship_table(name: str) -> str:
    return f"""CREATE TABLE IF NOT EXISTS {name} (       -- one jeweller's account with one karigar
  id INTEGER PRIMARY KEY,
  jeweller_id INTEGER NOT NULL REFERENCES jeweller(id),
  karigar_id INTEGER NOT NULL REFERENCES karigar(id),
  name TEXT NOT NULL,
  lang TEXT NOT NULL CHECK (lang IN {_in(LANGS)}),
  upi_vpa TEXT,
  party_type TEXT NOT NULL CHECK (party_type IN {_in(PARTY_TYPES)}),
  cap_fine_mg INTEGER CHECK (cap_fine_mg > 0),  -- most fine gold he may hold; NULL = no limit
  gstin TEXT,                                   -- for job-work challans
  address TEXT,
  state_code TEXT,
  UNIQUE (jeweller_id, karigar_id)
);"""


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
  address TEXT,
  session_epoch INTEGER NOT NULL DEFAULT 0      -- raised on logout, which ends every open session
);
CREATE TABLE IF NOT EXISTS karigar (            -- a phone number; each jeweller keeps his own details for it
  id INTEGER PRIMARY KEY,
  phone TEXT NOT NULL UNIQUE,
  opted_out_at TEXT                             -- he sent STOP: nothing is sent to him except replies
);
{_relationship_table("relationship")}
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
  due_date TEXT NOT NULL,                       -- as first agreed; see due_change and job_now
  occasion_date TEXT,
  created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS due_change (         -- a new due date, agreed later
  id INTEGER PRIMARY KEY,
  job_id INTEGER NOT NULL REFERENCES job(id),
  due_date TEXT NOT NULL,
  reason TEXT NOT NULL,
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
CREATE TABLE IF NOT EXISTS photo (              -- the jeweller's photo of the scale, taken when the lot was weighed
  entry_id INTEGER PRIMARY KEY REFERENCES entry(id),
  file TEXT NOT NULL,                           -- under MEDIA_DIR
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
{_payment_table("payment")}
CREATE TABLE IF NOT EXISTS ack (                -- the karigar's one answer
  id INTEGER PRIMARY KEY,
  subject TEXT NOT NULL CHECK (subject IN {_in(CONFIRMABLE)}),
  subject_id INTEGER NOT NULL,
  action TEXT NOT NULL CHECK (action IN ('confirm', 'dispute')),
  note TEXT,
  via TEXT NOT NULL CHECK (via IN ('whatsapp', 'sim')),  -- sim: answered on the demo phone, never a real karigar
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
  phone TEXT NOT NULL,                          -- the other end: a karigar, or a jeweller for alerts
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
  attempts INTEGER NOT NULL DEFAULT 0,          -- tries at handling (incoming) or sending (outgoing)
  error TEXT,
  created_at TEXT NOT NULL,
  lang TEXT                                     -- the language the body is written in, for reading it aloud
);
CREATE INDEX IF NOT EXISTS message_karigar ON message (karigar_id, id);
CREATE INDEX IF NOT EXISTS message_phone ON message (phone, direction, id);
CREATE INDEX IF NOT EXISTS message_status ON message (status);
CREATE VIEW IF NOT EXISTS job_now AS            -- a job with its latest agreed due date
  SELECT j.id, j.relationship_id, j.title, j.work_type, j.target_touch_bp, j.wastage_bp, j.basis, j.labour_basis,
         j.labour_paise,
         COALESCE((SELECT d.due_date FROM due_change d WHERE d.job_id = j.id ORDER BY d.id DESC LIMIT 1), j.due_date)
           AS due_date,
         j.occasion_date, j.created_at
  FROM job j;
"""
for _t in CONFIRMABLE:
    SCHEMA += f"""
CREATE VIEW IF NOT EXISTS {_t}_all AS
  SELECT x.*, a.action AS ack, a.note AS ack_note, a.via AS ack_via, a.at AS ack_at,
         v.reason AS void_reason, v.at AS void_at
  FROM {_t} x
  LEFT JOIN ack a ON a.subject = '{_t}' AND a.subject_id = x.id
  LEFT JOIN void v ON v.subject = '{_t}' AND v.subject_id = x.id;
CREATE VIEW IF NOT EXISTS {_t}_live AS SELECT * FROM {_t}_all WHERE void_at IS NULL;
"""
for _t in APPEND_ONLY:
    for _op in ("UPDATE", "DELETE"):
        SCHEMA += (f"CREATE TRIGGER IF NOT EXISTS {_t}_no_{_op.lower()} BEFORE {_op} ON {_t} "
                   f"BEGIN SELECT RAISE(ABORT, '{_t} rows are never changed or deleted'); END;\n")


# Each step takes a database from the version before it to its own version. Steps run in one transaction each,
# after a backup copy is taken, and SCHEMA then adds any views and triggers a step dropped.
MIGRATIONS = {
    4: f"""
DROP VIEW IF EXISTS payment_live;
DROP VIEW IF EXISTS payment_all;
{_payment_table("payment_v4")}
INSERT INTO payment_v4 (id, settlement_id, mode, amount, ref, created_at)
  SELECT p.id, p.settlement_id, p.mode, ABS(s.net_paise), p.ref, p.created_at
  FROM payment p JOIN settlement s ON s.id = p.settlement_id;
DROP TABLE payment;
ALTER TABLE payment_v4 RENAME TO payment;
""",
    # Kannada joins the languages a karigar can be written to in. SQLite cannot change a CHECK, so the table is copied.
    5: f"""
{_relationship_table("relationship_v5")}
INSERT INTO relationship_v5 (id, jeweller_id, karigar_id, name, lang, upi_vpa, party_type, cap_fine_mg, gstin, address,
                             state_code)
  SELECT id, jeweller_id, karigar_id, name, lang, upi_vpa, party_type, cap_fine_mg, gstin, address, state_code
  FROM relationship;
DROP TABLE relationship;
ALTER TABLE relationship_v5 RENAME TO relationship;
""",
    # Each message keeps its language: guessing it from the alphabet goes wrong when a name is in another script.
    6: "ALTER TABLE message ADD COLUMN lang TEXT;",
}


class StaleDatabase(RuntimeError):
    pass


def path() -> Path:
    return Path(os.environ.get("SONASETU_DB", "sonasetu.db"))


def connect() -> sqlite3.Connection:
    # shortcut: one SQLite file and one server process; move to Postgres before running a second instance.
    # isolation_level=None: transactions are opened and closed explicitly, with write() below.
    db_path = path()
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(db_path, isolation_level=None, check_same_thread=False, timeout=15)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


@contextmanager
def write(conn: sqlite3.Connection):
    """One write transaction. Everything inside commits together, or nothing does.

    BEGIN IMMEDIATE takes the write lock up front, so checks inside (such as the gold limit) cannot race.
    Open it inside the request's own code, never in a FastAPI dependency: a dependency runs on a different
    worker thread from the route, and holding the lock across that hand-off starves the thread pool.
    """
    conn.execute("BEGIN IMMEDIATE")
    try:
        yield conn
    except BaseException:
        conn.execute("ROLLBACK")
        raise
    conn.execute("COMMIT")


def init() -> None:
    """Create the schema, or bring an older database up to date, backing it up first."""
    conn = connect()
    try:
        version = conn.execute("PRAGMA user_version").fetchone()[0]
        has_tables = conn.execute("SELECT 1 FROM sqlite_master WHERE name = 'jeweller'").fetchone()
        if has_tables and not OLDEST_MIGRATABLE <= version <= SCHEMA_VERSION:
            raise StaleDatabase(f"This database is schema {version}; this version of SonaSetu reads {OLDEST_MIGRATABLE} "
                                f"to {SCHEMA_VERSION}. Keep the file, and run the matching version of SonaSetu.")
        if has_tables and version < SCHEMA_VERSION:
            backups = path().parent / "backups"
            backups.mkdir(parents=True, exist_ok=True)
            dest = sqlite3.connect(backups / f"before-schema-{SCHEMA_VERSION}-{os.getpid()}.db")
            try:
                conn.backup(dest)
            finally:
                dest.close()
            conn.execute("PRAGMA foreign_keys = OFF")  # SQLite's way to rebuild a table that other tables point at
            for step in range(version + 1, SCHEMA_VERSION + 1):
                try:
                    conn.executescript(f"BEGIN IMMEDIATE;\n{MIGRATIONS[step]}\nPRAGMA user_version = {step};\nCOMMIT;")
                except BaseException:
                    if conn.in_transaction:
                        conn.execute("ROLLBACK")
                    raise
            conn.execute("PRAGMA foreign_keys = ON")
            if broken := conn.execute("PRAGMA foreign_key_check").fetchall():
                raise StaleDatabase(f"The upgrade left {len(broken)} broken links. Restore the copy in {backups}.")
        # WAL does not work on network file shares such as Azure App Service's /home; set SQLITE_JOURNAL=DELETE there.
        journal = os.environ.get("SQLITE_JOURNAL", "WAL").upper()
        if journal not in ("WAL", "DELETE"):
            raise ValueError("SQLITE_JOURNAL must be WAL or DELETE")
        conn.execute(f"PRAGMA journal_mode = {journal}")
        conn.executescript(SCHEMA)
        conn.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
    finally:
        conn.close()
