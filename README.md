# SonaSetu

A ledger for gold given to karigars (goldsmiths) for job work. The jeweller writes each line; the karigar
confirms or disputes it on WhatsApp. Built for Tech4Bharat 2026 (Jeweltech, problem 2.2: "Gold given to
karigars for job-work is tracked on trust, and disputes follow").

## Run it

```sh
uv sync
uv run python -m sonasetu.seed          # a made-up demo shop: three karigars, four jobs
uv run uvicorn sonasetu.app:app --reload
uv run pytest
```

Open http://localhost:8000 and log in with phone `5550000001` and the password in `sonasetu/seed.py`
(or `DEMO_PASSWORD`). The **Karigar's phone** page shows what each karigar receives and lets you answer as
him: tap a button, type a question, or upload a voice note. WhatsApp, voice and the AI parts switch on when
their keys are set; see `.env.example` and `docs/setup.md`.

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
  kept owed in gold. A UPI link and QR for the payment, which the other side then confirms.
- **Job-work paperwork for the CA:** a printable delivery challan (in triplicate) for each lot given, and a CSV
  of everything sent and received back for a date range.

**For the karigar (WhatsApp, Hindi or English):**
- Every line, settlement and payment arrives with **सही है / गलत है** buttons. Nothing counts as agreed until
  he taps. Tapping "Wrong" asks him what is wrong; his next message or voice note is attached to that line as
  his side of it.
- He can ask, by text or voice note, "how much gold do I have?", "what is waiting for me?", "where is order 12?".
  On WhatsApp he sees his account with every jeweller he works for.
- Reminders before and after the due date. If he goes silent after the due date, the jeweller is told.

## How it is put together

| File | What it holds |
|---|---|
| `sonasetu/ledger.py` | The arithmetic. Integers only: milligrams, hundredths of a percent, paise. |
| `sonasetu/db.py` | SQLite schema. Ledger tables refuse UPDATE and DELETE; mistakes are cancelled with a reason and written again. |
| `sonasetu/service.py` | Every operation, with the ownership checks. Each write also queues its message to the karigar, in the same transaction. |
| `sonasetu/messages.py` | What the karigar reads, per language. Numbers always come from the ledger row. |
| `sonasetu/channel.py` | Incoming messages (WhatsApp and the simulator share this code), sending, and the deadline check. |
| `sonasetu/assistant.py` | What a question is asking: Lyzr, then Claude, then keyword rules. Replies are built from the ledger. |
| `sonasetu/whatsapp.py`, `voice.py`, `net.py` | Meta's WhatsApp Cloud API, Sarvam speech to text, and one small HTTPS helper. |
| `sonasetu/gst.py` | GSTIN checks, challan details, and the CSV for the CA. |
| `sonasetu/app.py` | FastAPI routes and pages. |

**Where AI is used, and where it is not.** A language model only decides what a karigar's message is asking
(an intent and, if he names one, an order number). Speech to text only turns his voice note into that question.
Neither ever produces a weight, touch, rupee amount or date: those come from the ledger, and every reply is a
fixed sentence filled from it. Who the karigar is comes from his phone number on the server, never from the
model. Confirming is always a button tap, handled by plain code.

## Tests

`uv run pytest` runs about 270 tests with no network access: random checks of the arithmetic, every message
in both languages against WhatsApp's limits, every action in every job state, a race on the gold limit,
WhatsApp webhooks shaped like Meta's, fake Sarvam/Lyzr/Claude replies (including failures and attempts to talk
the model into another karigar's figures), and a sweep that every page needs a login.

## Assumptions still to check with jewellers and karigars

- A karigar who loses less than the agreed wastage is credited the difference.
- Per-gram labour is on the finished weight without stones.
- Wastage counted on "gold given" includes any gold later returned unused.
- The Hindi wording has not yet been checked by someone in the trade.

## What this does not claim

It does not test or certify purity, verify weights, file GST returns, or handle money. Touch and weight are what
the jeweller enters. UPI payments go from bank to bank; the app only records that both sides say it happened.
The challan and CSV are prepared from the ledger for a CA to check.
