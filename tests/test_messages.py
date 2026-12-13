"""Every message a karigar can get: built without gaps, with the ledger's exact digits, short enough for WhatsApp."""
import itertools

import pytest

from sonasetu import db, messages
from sonasetu.ledger import g, rupees

LONG = "W" * 60  # the longest name and title the forms accept
NOTE = "N" * 200


def assert_clean(text: str, *digits: str):
    assert "None" not in text and "{" not in text and "}" not in text, text
    assert len(text) <= 1024, (len(text), text)
    for d in digits:
        assert d in text, (d, text)


def entry_row(**over):
    row = dict(kind="issue", job_id=99999, title=LONG, jeweller=LONG, gross_mg=99_999_999, stone_mg=9_999_999,
               touch_bp=9_160, touch_method="hallmark", fine_mg=82_428_571, pieces=999, note=NOTE, wastage_bp=3_000,
               basis="finished", labour_basis="per_piece", labour_paise=99_999_999, due_date="2026-12-31")
    return {**row, **over}


@pytest.mark.parametrize("lang,kind,stones,pieces", list(itertools.product(db.LANGS, ("issue", "receipt", "scrap"), (0, 1), (0, 4))))
def test_entry_messages(lang, kind, stones, pieces):
    row = entry_row(kind=kind, stone_mg=stones * 9_999_999, pieces=pieces)
    assert_clean(messages.entry(lang, row), g(row["gross_mg"]), g(row["fine_mg"]))


@pytest.mark.parametrize("lang,owed,bhav,net", list(itertools.product(db.LANGS, ("earned", "shortfall", None), (None, 750_000), (-1, 0, 1))))
def test_settlement_messages(lang, owed, bhav, net):
    row = dict(job_id=99999, title=LONG, jeweller=LONG, issued_mg=99_999_999, finished_mg=90_000_000, scrap_mg=5_000_000,
               allowance_mg=2_999_999, earned_mg=1_000 if owed == "earned" else 0,
               shortfall_mg=2_000 if owed == "shortfall" else 0, labour_paise=99_999_999, bhav_paise_per_g=bhav,
               net_paise=net * 123_456_789)
    assert_clean(messages.settlement(lang, row), g(row["issued_mg"]), rupees(row["labour_paise"]))


@pytest.mark.parametrize("lang,net,mode,ref", list(itertools.product(db.LANGS, (-5_00, 5_00), ("upi", "cash"), (None, "R" * 40))))
def test_payment_messages(lang, net, mode, ref):
    row = dict(jeweller=LONG, net_paise=net, mode=mode, ref=ref, job_id=99999, amount=5_00, shortfall_mg=0, earned_mg=0)
    assert_clean(messages.payment(lang, row), "5.00")


@pytest.mark.parametrize("lang,karigar_owes", list(itertools.product(db.LANGS, (True, False))))
def test_gold_payment_messages(lang, karigar_owes):
    row = dict(jeweller=LONG, net_paise=0, mode="gold", ref=None, job_id=99999, amount=425,
               shortfall_mg=425 if karigar_owes else 0, earned_mg=0 if karigar_owes else 425)
    text = messages.payment(lang, row)
    assert_clean(text, "0.425")
    from_you, to_you = ("received from you", "आपसे", "ನಿಮ್ಮಿಂದ"), ("given to you", "आपको", "ನಿಮಗೆ ಕೊಡಲಾಗಿದೆ")
    assert any(w in text for w in (from_you if karigar_owes else to_you))


@pytest.mark.parametrize("lang,days", list(itertools.product(db.LANGS, (1, 0, -1, -400))))
def test_reminders(lang, days):
    job = dict(id=99999, title=LONG, due_date="2026-12-31", jeweller=LONG)
    assert_clean(messages.reminder(lang, job, days, 64_675), "64.675", "31-12-2026")


@pytest.mark.parametrize("lang,status", list(itertools.product(db.LANGS, ("open", "settlement_sent", "settlement_disputed", "to_pay", "payment_sent", "payment_disputed", "done"))))
def test_order_status(lang, status):
    assert_clean(messages.order_status(lang, dict(job_id=7, title=LONG, jeweller=LONG, status=status,
                                                  due_date="2026-12-31", out_mg=1_234)), "31-12-2026")


@pytest.mark.parametrize("lang", db.LANGS)
def test_fixed_sentences_and_replies(lang):
    for key in ("not_open", "nothing_pending", "tap_hint", "help", "no_voice", "not_heard", "no_account", "waiting"):
        assert_clean(messages.text(lang, key))
    assert_clean(messages.ask_reason(lang, LONG))
    assert_clean(messages.reason_saved(lang, LONG))
    assert_clean(messages.recorded(lang, "dispute", LONG))
    assert_clean(messages.voided(lang, NOTE))
    assert_clean(messages.balance(lang, LONG, -1_234, -99_999), "1.234", "999.99")
    assert_clean(messages.order_not_found(lang, 1234567), "1234567")
    assert all(len(title) <= 20 for title in messages.buttons(lang).values())  # WhatsApp's limit for a button


def test_escalation_to_the_jeweller():
    assert_clean(messages.escalation(LONG, dict(id=9, title=LONG, due_date="2026-12-31"), 64_675), "64.675")
