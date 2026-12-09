# SonaSetu

A ledger for gold given to karigars for job work. The jeweller writes each line; the karigar confirms or disputes it. Built for Tech4Bharat 2026 (Jeweltech, problem 2.2).

## Run it

```sh
uv sync
uv run python -m sonasetu.seed          # made-up demo shop, two karigars, three jobs
uv run uvicorn sonasetu.app:app --reload
uv run pytest
```

Open http://localhost:8000 and log in with the phone number and password in `sonasetu/seed.py`.

## What works today

- **Gold out and back, in lots.** Each line records gross weight, stones, touch, and how the touch was found. A job can have many lots out and many part-returns.
- **Reconciliation in fine gold.** Fine gold = (gross − stones) × touch. 24K given for 22K work comes back heavier and still balances. A piece that tests below the agreed touch shows up as missing gold.
- **Wastage as agreed per job**, counted on the gold given or on the finished pieces. The allowance and the actual loss are shown separately; the difference is what the karigar has saved or owes.
- **Scrap and unused gold** on their own lines.
- **Two-party record.** The karigar answers every line, settlement and payment once. Nothing is edited or deleted: a wrong line is cancelled with a reason he can see, and written again.
- **Gold limit per karigar.** A lot that would take him above the limit is refused.
- **Dashboard flags:** past the due date with gold still out, lines he has not answered, disputes, a due date after the customer's occasion, and gold out for close to a year (the GST job-work limit).
- **Settlement:** labour per gram, per piece or fixed; gold owed either turned into cash at an agreed rate or kept owed in gold. A UPI link and QR for the payment, which the other side then confirms.
- **Karigar's phone (stand-in):** a page showing what he would get on WhatsApp, in Hindi or English, where you answer as him.

## Not built yet

WhatsApp, voice, the assistant that answers "how much gold do I hold", deadline reminders to the karigar, the GST job-work challan and ITC-04 export, scale photos, and deployment.

## How it is put together

| File | What it holds |
|---|---|
| `sonasetu/ledger.py` | The arithmetic. Integers only: milligrams, hundredths of a percent, paise. |
| `sonasetu/db.py` | SQLite schema. Ledger tables refuse UPDATE and DELETE. |
| `sonasetu/service.py` | Every operation, with the ownership checks. The web app and the karigar's channel both call these. |
| `sonasetu/messages.py` | What the karigar reads, per language. Numbers always come from the ledger row. |
| `sonasetu/app.py` | FastAPI routes and pages. |

## Assumptions to check with jewellers and karigars

- A karigar who loses less than the agreed wastage is credited the difference.
- Per-gram labour is on the finished weight without stones.
- Wastage counted on "gold given" includes any gold later returned unused.
- The Hindi wording has not been checked by anyone in the trade.

## What this does not claim

It does not test or certify purity, verify weights, file GST returns, or handle money. Touch and weight are what the jeweller enters. UPI payments go from bank to bank; the app only records that both sides say it happened.
