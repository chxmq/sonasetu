# SonaSetu

A ledger for gold given to karigars (goldsmiths) for job work. The jeweller writes each line; the karigar
confirms or disputes it on WhatsApp. Built for Tech4Bharat 2026 (Jeweltech, problem 2.2: "Gold given to
karigars for job-work is tracked on trust, and disputes follow").

**Live demo:** https://sonasetu-85377543368.asia-south1.run.app. Log in with phone `5550000001` and password
`sonasetu-demo`. The **Karigar's phone** screen is the karigar's side: tap his buttons, ask a question, or send a
voice note. The demo shop is made up, and it starts fresh whenever the server has been idle.

## Run it

```sh
uv sync
uv run python -m sonasetu.seed          # a made-up demo shop: three karigars, four orders, twelve days of history
pnpm --dir web install && pnpm --dir web build
uv run uvicorn sonasetu.app:app --reload
uv run pytest
```

Open http://localhost:8000 and log in with phone `5550000001` and the password in `sonasetu/seed.py`
(or `DEMO_PASSWORD`). The **Karigar's phone** screen shows what each karigar receives. For the demo karigars
(made-up 555 numbers, which no real phone can have, and which are never messaged) you can answer as him: tap a
button, type a question, or record a voice note. Real karigars can only answer on WhatsApp. WhatsApp, voice and
the AI parts switch on when their keys are set; see `.env.example` and `docs/setup.md`. Real shop accounts are
added with `python -m sonasetu.admin add-shop`.

To work on the screens, run the server on port 8777 (`uv run uvicorn sonasetu.app:app --port 8777`) and
`pnpm --dir web dev`; Vite serves the app with live reload and passes `/api` to the server.

## What it does

**For the jeweller (web, phone-sized):**
- **Gold out and back, in lots.** Each line records gross weight, stones, touch, and how the touch was found
  (declared, touchstone, karat meter, XRF, hallmarking centre, refiner). A job can have many lots out and many
  part-returns, plus scrap.
- **Reconciliation in fine gold.** Fine gold = (gross − stones) × touch. 24K given for 22K work comes back
  heavier and still balances; a piece that tests below the agreed touch shows up as missing gold.
- **Wastage as agreed per job**, on the gold given or on the finished pieces. The allowance and the actual loss
  are shown separately: the difference is what the karigar has saved, or owes.
- **A gold limit per karigar.** A lot that would take him over it is refused, even if two people give gold at
  the same moment.
- **Dashboard warnings:** past the due date with gold still out, nothing heard from the karigar since the due
  date, lines he has not answered, disputes, a due date after the customer's occasion, and gold out for close
  to a year (the GST job-work limit).
- **Settlement:** labour per gram, per piece or fixed; gold owed either turned into cash at an agreed rate or
  kept owed in gold. Paid in one go or in parts, in cash or UPI, and gold kept owed is cleared by handing over
  gold; the other side confirms each payment. A UPI link and QR for whatever cash is still owed.
- **Job-work records for the CA:** a printable delivery challan (in triplicate) for each lot given, and a CSV
  of everything sent and received back for a date range.

**For the karigar (WhatsApp, in Hindi, Kannada or English):**
- Every line, settlement and payment arrives with **सही है / गलत है** (**ಸರಿ ಇದೆ / ತಪ್ಪಿದೆ**) buttons. Nothing counts as agreed until
  he taps. Tapping "Wrong" asks him what is wrong; his next message or voice note is attached to that line as
  his side of it.
- A lot can carry the jeweller's photo of the scale, taken in the app. It arrives above the weights and stays
  with the line as proof of what the scale showed.
- Every message to him is followed by the same message as a voice note, read by Sarvam in his language, for a
  karigar who finds reading hard. He hears exactly the figures he can see.
- He can ask, by text or voice note, "how much gold do I have?", "what is waiting for me?", "where is order 12?".
  On WhatsApp he sees his account with every jeweller he works for.
- Reminders before and after the due date. If he goes silent after the due date, the jeweller is told.
- His first message says how to stop them: STOP stops everything except replies, START turns them back on.

**Running it:**
- WhatsApp only allows free-form messages within 24 hours of the person's last message. Anything outside that
  window is held and delivered the moment he writes; an approved template (`docs/setup.md`) asks him, at most
  once a day, to open the chat.
- Nothing is lost on a crash or restart: incoming messages are stored before WhatsApp is told "ok", and a
  background sweep every minute retries anything not yet handled or not yet sent (temporary failures only).
- A database backup every day (14 kept). A newer version of SonaSetu upgrades an older database on start,
  after taking a copy. Voice notes are deleted after 90 days, and messages from unknown numbers after 30.
- On request, `python -m sonasetu.admin export-karigar` prints everything held about a karigar, and
  `forget-karigar` erases his messages and voice notes (his confirmed gold and money records stay, as GST
  record-keeping requires).
- Security headers, a strict content security policy, a 6 MB request limit, login lockout per phone and
  address, constant-time login, and logout that ends the shop's sessions on every device.

## How it is put together

| File | What it holds |
|---|---|
| `sonasetu/ledger.py` | The arithmetic. Integers only: milligrams, hundredths of a percent, paise. |
| `sonasetu/db.py` | SQLite schema. Ledger tables refuse UPDATE and DELETE; mistakes are cancelled with a reason and written again. |
| `sonasetu/service.py` | Every operation, with the ownership checks. Each write also queues its message to the karigar, in the same transaction. |
| `sonasetu/messages.py` | What the karigar reads, per language. Numbers always come from the ledger row. |
| `sonasetu/channel.py` | Incoming messages (WhatsApp and the simulator share this code), sending, and the deadline check. |
| `sonasetu/assistant.py` | What a question is asking: Lyzr, then Claude, then keyword rules. Replies are built from the ledger. |
| `sonasetu/whatsapp.py`, `voice.py`, `net.py` | Meta's WhatsApp Cloud API, Sarvam speech to text and text to speech, and one small HTTPS helper. |
| `sonasetu/gst.py` | GSTIN checks, challan details, and the CSV for the CA. |
| `sonasetu/app.py` | The JSON API, the WhatsApp webhook, and serving the built app. Amounts arrive as typed text and are parsed exactly on the server. |
| `web/` | The jeweller's app: React, TypeScript, Tailwind, React Router, TanStack Query, built with Vite. It only displays and previews; every figure that counts is worked out on the server. |

**Where AI is used, and where it is not.** A language model only decides what a karigar's message is asking
(an intent and, if he names one, an order number). Speech to text only turns his voice note into that question,
and text to speech only reads out a message already built from the ledger.
Neither ever produces a weight, touch, rupee amount or date: those come from the ledger, and every reply is a
fixed sentence filled from it. Who the karigar is comes from his phone number on the server, never from the
model. Confirming is always a button tap, handled by plain code.

## Tests

`uv run pytest` runs about 400 tests with no network access: random checks of the arithmetic, every message
in all three languages against WhatsApp's limits, every action in every job state, a race on the gold limit,
WhatsApp webhooks shaped like Meta's, fake Sarvam/Lyzr/Claude replies (including failures and attempts to talk
the model into another karigar's figures), a sweep that every API route needs a login, 60 simultaneous requests
against a real server, and the production behaviour (retries, the 24-hour window, locking, backups and limits)
in `tests/test_production.py`.

## Assumptions still to check with jewellers and karigars

- A karigar who loses less than the agreed wastage is credited the difference.
- Per-gram labour is on the finished weight without stones.
- Wastage counted on "gold given" includes any gold later returned unused.
- The Hindi and Kannada wording has not yet been checked by someone in the trade, nor how the voice reads out
  weights such as 24.360.

## What this does not claim

It does not test or certify purity, verify weights, file GST returns, or handle money. It runs as one
server process on SQLite; a second instance would need Postgres first. Touch and weight are what
the jeweller enters. UPI payments go from bank to bank; the app only records that both sides say it happened.
The challan and CSV are prepared from the ledger for a CA to check.
