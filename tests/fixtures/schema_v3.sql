-- A version 3 database, for the migration test. Made with the code at commit before schema 4.
BEGIN TRANSACTION;
CREATE TABLE ack (                -- the karigar's one answer
  id INTEGER PRIMARY KEY,
  subject TEXT NOT NULL CHECK (subject IN ('entry', 'settlement', 'payment')),
  subject_id INTEGER NOT NULL,
  action TEXT NOT NULL CHECK (action IN ('confirm', 'dispute')),
  note TEXT,
  via TEXT NOT NULL CHECK (via IN ('whatsapp', 'sim')),  -- sim: answered on the demo phone, never a real karigar
  at TEXT NOT NULL,
  UNIQUE (subject, subject_id)
);
INSERT INTO "ack" VALUES(1,'entry',1,'confirm',NULL,'sim','2026-12-09T10:54:25+00:00');
INSERT INTO "ack" VALUES(2,'entry',2,'confirm',NULL,'sim','2026-12-09T10:54:25+00:00');
INSERT INTO "ack" VALUES(3,'entry',3,'confirm',NULL,'sim','2026-12-09T10:54:25+00:00');
INSERT INTO "ack" VALUES(4,'settlement',1,'confirm',NULL,'sim','2026-12-09T10:54:25+00:00');
CREATE TABLE due_change (         -- a new due date, agreed later
  id INTEGER PRIMARY KEY,
  job_id INTEGER NOT NULL REFERENCES job(id),
  due_date TEXT NOT NULL,
  reason TEXT NOT NULL,
  created_at TEXT NOT NULL
);
CREATE TABLE entry (              -- one weighing: gold out, or work or scrap back
  id INTEGER PRIMARY KEY,
  job_id INTEGER NOT NULL REFERENCES job(id),
  kind TEXT NOT NULL CHECK (kind IN ('issue', 'receipt', 'scrap')),
  gross_mg INTEGER NOT NULL CHECK (gross_mg > 0),
  stone_mg INTEGER NOT NULL CHECK (stone_mg >= 0 AND stone_mg < gross_mg),
  touch_bp INTEGER NOT NULL CHECK (touch_bp BETWEEN 1 AND 10000),
  touch_method TEXT NOT NULL CHECK (touch_method IN ('declared', 'touchstone', 'karat_meter', 'xrf', 'hallmark', 'refiner')),
  fine_mg INTEGER NOT NULL,                     -- worked out once, when written
  pieces INTEGER NOT NULL CHECK (pieces >= 0),
  note TEXT,
  created_at TEXT NOT NULL
);
INSERT INTO "entry" VALUES(1,1,'issue',100000,0,9990,'declared',99900,0,NULL,'2026-12-09T10:54:25+00:00');
INSERT INTO "entry" VALUES(2,1,'receipt',105000,2000,9100,'declared',93730,4,NULL,'2026-12-09T10:54:25+00:00');
INSERT INTO "entry" VALUES(3,1,'scrap',3000,0,9160,'declared',2748,0,NULL,'2026-12-09T10:54:25+00:00');
CREATE TABLE jeweller (
  id INTEGER PRIMARY KEY,
  name TEXT NOT NULL,
  phone TEXT NOT NULL UNIQUE,
  pass_hash TEXT NOT NULL,
  upi_vpa TEXT,
  gstin TEXT,
  address TEXT,
  session_epoch INTEGER NOT NULL DEFAULT 0      -- raised on logout, which ends every open session
);
INSERT INTO "jeweller" VALUES(1,'Fixture Shop','915550000001','24e0c731848352e33c899993be393384:fbd666ffb3a93f86e1fcd913a9b14792896f145d8e1c46eb78ea634bf49a6f6ccda81a23488585fab1f8d660f8e74ebeb803a35f5ab4a8e3b54b9fbf4cf55943','shop@upi',NULL,NULL,0);
CREATE TABLE job (                -- an order and its agreed terms
  id INTEGER PRIMARY KEY,
  relationship_id INTEGER NOT NULL REFERENCES relationship(id),
  title TEXT NOT NULL,
  work_type TEXT NOT NULL CHECK (work_type IN ('plain', 'studded', 'antique', 'repair', 'polish')),
  target_touch_bp INTEGER NOT NULL CHECK (target_touch_bp BETWEEN 1 AND 10000),
  wastage_bp INTEGER NOT NULL CHECK (wastage_bp BETWEEN 0 AND 10000),
  basis TEXT NOT NULL CHECK (basis IN ('issued', 'finished')),
  labour_basis TEXT NOT NULL CHECK (labour_basis IN ('per_gram', 'per_piece', 'fixed')),
  labour_paise INTEGER NOT NULL CHECK (labour_paise >= 0),
  due_date TEXT NOT NULL,                       -- as first agreed; see due_change and job_now
  occasion_date TEXT,
  created_at TEXT NOT NULL
);
INSERT INTO "job" VALUES(1,1,'Necklace','plain',9160,300,'issued','per_gram',45000,'2026-12-20',NULL,'2026-12-09T10:54:25+00:00');
CREATE TABLE karigar (            -- a phone number; each jeweller keeps his own details for it
  id INTEGER PRIMARY KEY,
  phone TEXT NOT NULL UNIQUE,
  opted_out_at TEXT                             -- he sent STOP: nothing is sent to him except replies
);
INSERT INTO "karigar" VALUES(1,'915550000002',NULL);
CREATE TABLE message (            -- WhatsApp and simulator traffic; a log, not the ledger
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
  created_at TEXT NOT NULL
);
INSERT INTO "message" VALUES(1,'915550000002',1,1,'whatsapp','out','ledger','Fixture Shop ने ऑर्डर #1, Necklace के लिए आपको सोना दिया।
वज़न 100.000 ग्राम · टंच 99.90 (बताया गया, जाँचा नहीं) · शुद्ध सोना 99.900 ग्राम
शर्तें: वेस्टेज 3.00% (दिए गए शुद्ध सोने पर) · मजदूरी ₹450.00 प्रति ग्राम · देने की तारीख 20-12-2026
क्या यह सही है?','[["ack:entry:1:confirm", "\u0938\u0939\u0940 \u0939\u0948"], ["ack:entry:1:dispute", "\u0917\u0932\u0924 \u0939\u0948"]]','entry',1,NULL,NULL,NULL,NULL,'pending',0,NULL,'2026-12-09T10:54:25+00:00');
INSERT INTO "message" VALUES(2,'915550000002',1,1,'whatsapp','out','ledger','Fixture Shop को ऑर्डर #1, Necklace का तैयार माल मिला।
4 नग · वज़न 105.000 ग्राम · टंच 91.00 (बताया गया, जाँचा नहीं) · शुद्ध सोना 93.730 ग्राम
पत्थर 2.000 ग्राम
क्या यह सही है?','[["ack:entry:2:confirm", "\u0938\u0939\u0940 \u0939\u0948"], ["ack:entry:2:dispute", "\u0917\u0932\u0924 \u0939\u0948"]]','entry',2,NULL,NULL,NULL,NULL,'pending',0,NULL,'2026-12-09T10:54:25+00:00');
INSERT INTO "message" VALUES(3,'915550000002',1,1,'whatsapp','out','ledger','Fixture Shop को ऑर्डर #1, Necklace का स्क्रैप या बचा हुआ सोना मिला।
वज़न 3.000 ग्राम · टंच 91.60 (बताया गया, जाँचा नहीं) · शुद्ध सोना 2.748 ग्राम
क्या यह सही है?','[["ack:entry:3:confirm", "\u0938\u0939\u0940 \u0939\u0948"], ["ack:entry:3:dispute", "\u0917\u0932\u0924 \u0939\u0948"]]','entry',3,NULL,NULL,NULL,NULL,'pending',0,NULL,'2026-12-09T10:54:25+00:00');
INSERT INTO "message" VALUES(4,'915550000002',1,1,'whatsapp','out','ledger','ऑर्डर #1, Necklace का हिसाब:
दिया गया शुद्ध सोना 99.900 ग्राम · तैयार माल में वापस 93.730 ग्राम · स्क्रैप में वापस 2.748 ग्राम
तय वेस्टेज 2.997 ग्राम · असल कमी 3.422 ग्राम
कमी तय वेस्टेज से 0.425 ग्राम ज़्यादा है। यह सोना आप पर बकाया है।
बकाया सोना ₹7,000.00 प्रति ग्राम के भाव से नकद में बदला गया।
मजदूरी ₹46,350.00
Fixture Shop आपको ₹43,375.00 देंगे।
क्या यह हिसाब मंज़ूर है?','[["ack:settlement:1:confirm", "\u0938\u0939\u0940 \u0939\u0948"], ["ack:settlement:1:dispute", "\u0917\u0932\u0924 \u0939\u0948"]]','settlement',1,NULL,NULL,NULL,NULL,'pending',0,NULL,'2026-12-09T10:54:25+00:00');
INSERT INTO "message" VALUES(5,'915550000002',1,1,'whatsapp','out','ledger','Fixture Shop के अनुसार ऑर्डर #1 के ₹43,375.00 आपको UPI से दे दिए गए हैं (रेफ़रेंस UTR123)। क्या आपको मिल गए?','[["ack:payment:1:confirm", "\u0938\u0939\u0940 \u0939\u0948"], ["ack:payment:1:dispute", "\u0917\u0932\u0924 \u0939\u0948"]]','payment',1,NULL,NULL,NULL,NULL,'pending',0,NULL,'2026-12-09T10:54:25+00:00');
CREATE TABLE payment (
  id INTEGER PRIMARY KEY,
  settlement_id INTEGER NOT NULL REFERENCES settlement(id),
  mode TEXT NOT NULL CHECK (mode IN ('upi', 'cash')),
  ref TEXT,
  created_at TEXT NOT NULL
);
INSERT INTO "payment" VALUES(1,1,'upi','UTR123','2026-12-09T10:54:25+00:00');
CREATE TABLE relationship (       -- one jeweller's account with one karigar
  id INTEGER PRIMARY KEY,
  jeweller_id INTEGER NOT NULL REFERENCES jeweller(id),
  karigar_id INTEGER NOT NULL REFERENCES karigar(id),
  name TEXT NOT NULL,
  lang TEXT NOT NULL CHECK (lang IN ('hi', 'en')),
  upi_vpa TEXT,
  party_type TEXT NOT NULL CHECK (party_type IN ('karigar', 'workshop')),
  cap_fine_mg INTEGER CHECK (cap_fine_mg > 0),  -- most fine gold he may hold; NULL = no limit
  gstin TEXT,                                   -- for job-work challans
  address TEXT,
  state_code TEXT,
  UNIQUE (jeweller_id, karigar_id)
);
INSERT INTO "relationship" VALUES(1,1,1,'Ravi','hi','ravi@upi','karigar',150000,NULL,NULL,NULL);
CREATE TABLE settlement (         -- the job's account, frozen when the jeweller sends it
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
INSERT INTO "settlement" VALUES(1,1,99900,93730,2748,2997,0,425,4635000,700000,4337500,'2026-12-09T10:54:25+00:00');
CREATE TABLE void (               -- the jeweller cancelling something he wrote
  subject TEXT NOT NULL CHECK (subject IN ('entry', 'settlement', 'payment')),
  subject_id INTEGER NOT NULL,
  reason TEXT NOT NULL,
  at TEXT NOT NULL,
  PRIMARY KEY (subject, subject_id)
);
CREATE INDEX message_karigar ON message (karigar_id, id);
CREATE INDEX message_phone ON message (phone, direction, id);
CREATE INDEX message_status ON message (status);
CREATE VIEW job_now AS            -- a job with its latest agreed due date
  SELECT j.id, j.relationship_id, j.title, j.work_type, j.target_touch_bp, j.wastage_bp, j.basis, j.labour_basis,
         j.labour_paise,
         COALESCE((SELECT d.due_date FROM due_change d WHERE d.job_id = j.id ORDER BY d.id DESC LIMIT 1), j.due_date)
           AS due_date,
         j.occasion_date, j.created_at
  FROM job j;
CREATE VIEW entry_all AS
  SELECT x.*, a.action AS ack, a.note AS ack_note, a.via AS ack_via, a.at AS ack_at,
         v.reason AS void_reason, v.at AS void_at
  FROM entry x
  LEFT JOIN ack a ON a.subject = 'entry' AND a.subject_id = x.id
  LEFT JOIN void v ON v.subject = 'entry' AND v.subject_id = x.id;
CREATE VIEW entry_live AS SELECT * FROM entry_all WHERE void_at IS NULL;
CREATE VIEW settlement_all AS
  SELECT x.*, a.action AS ack, a.note AS ack_note, a.via AS ack_via, a.at AS ack_at,
         v.reason AS void_reason, v.at AS void_at
  FROM settlement x
  LEFT JOIN ack a ON a.subject = 'settlement' AND a.subject_id = x.id
  LEFT JOIN void v ON v.subject = 'settlement' AND v.subject_id = x.id;
CREATE VIEW settlement_live AS SELECT * FROM settlement_all WHERE void_at IS NULL;
CREATE VIEW payment_all AS
  SELECT x.*, a.action AS ack, a.note AS ack_note, a.via AS ack_via, a.at AS ack_at,
         v.reason AS void_reason, v.at AS void_at
  FROM payment x
  LEFT JOIN ack a ON a.subject = 'payment' AND a.subject_id = x.id
  LEFT JOIN void v ON v.subject = 'payment' AND v.subject_id = x.id;
CREATE VIEW payment_live AS SELECT * FROM payment_all WHERE void_at IS NULL;
CREATE TRIGGER entry_no_update BEFORE UPDATE ON entry BEGIN SELECT RAISE(ABORT, 'entry rows are never changed or deleted'); END;
CREATE TRIGGER entry_no_delete BEFORE DELETE ON entry BEGIN SELECT RAISE(ABORT, 'entry rows are never changed or deleted'); END;
CREATE TRIGGER settlement_no_update BEFORE UPDATE ON settlement BEGIN SELECT RAISE(ABORT, 'settlement rows are never changed or deleted'); END;
CREATE TRIGGER settlement_no_delete BEFORE DELETE ON settlement BEGIN SELECT RAISE(ABORT, 'settlement rows are never changed or deleted'); END;
CREATE TRIGGER payment_no_update BEFORE UPDATE ON payment BEGIN SELECT RAISE(ABORT, 'payment rows are never changed or deleted'); END;
CREATE TRIGGER payment_no_delete BEFORE DELETE ON payment BEGIN SELECT RAISE(ABORT, 'payment rows are never changed or deleted'); END;
CREATE TRIGGER ack_no_update BEFORE UPDATE ON ack BEGIN SELECT RAISE(ABORT, 'ack rows are never changed or deleted'); END;
CREATE TRIGGER ack_no_delete BEFORE DELETE ON ack BEGIN SELECT RAISE(ABORT, 'ack rows are never changed or deleted'); END;
CREATE TRIGGER void_no_update BEFORE UPDATE ON void BEGIN SELECT RAISE(ABORT, 'void rows are never changed or deleted'); END;
CREATE TRIGGER void_no_delete BEFORE DELETE ON void BEGIN SELECT RAISE(ABORT, 'void rows are never changed or deleted'); END;
CREATE TRIGGER job_no_update BEFORE UPDATE ON job BEGIN SELECT RAISE(ABORT, 'job rows are never changed or deleted'); END;
CREATE TRIGGER job_no_delete BEFORE DELETE ON job BEGIN SELECT RAISE(ABORT, 'job rows are never changed or deleted'); END;
CREATE TRIGGER due_change_no_update BEFORE UPDATE ON due_change BEGIN SELECT RAISE(ABORT, 'due_change rows are never changed or deleted'); END;
CREATE TRIGGER due_change_no_delete BEFORE DELETE ON due_change BEGIN SELECT RAISE(ABORT, 'due_change rows are never changed or deleted'); END;
COMMIT;
