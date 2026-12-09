import pytest

from sonasetu import ledger
from sonasetu.ledger import Refused, fine_mg, summarize


def test_fine_gold_is_gold_weight_times_touch():
    # Worked example published at jwero.ai/glossary/karigar: 50 g of 22K is 45.8 g fine,
    # and six rings back at 48.9 g are 44.79 g fine.
    assert fine_mg(50_000, 0, 9160) == 45_800
    assert fine_mg(48_900, 0, 9160) == 44_792


def test_stones_are_not_gold():
    assert fine_mg(105_000, 2_000, 9100) == 93_730


def test_alloying_makes_a_piece_heavier_but_not_richer():
    # 100 g of 99.9 gold made into 22K weighs about 109.06 g. A ledger comparing gross
    # weights would call that a gain; in fine gold nothing has changed.
    assert fine_mg(100_000, 0, 9990) == fine_mg(109_061, 0, 9160) == 99_900


def test_a_low_touch_is_missing_gold():
    assert fine_mg(50_000, 0, 9160) - fine_mg(50_000, 0, 9100) == 300


def test_rounding_treats_debts_and_credits_alike():
    assert (ledger._div(5, 10), ledger._div(-5, 10)) == (1, -1)
    assert (ledger._div(4, 10), ledger._div(-4, 10)) == (0, 0)


def test_impossible_weighings_are_refused():
    for gross, stone, touch in [(1_000, 1_000, 9160), (1_000, -1, 9160), (1_000, 0, 0), (1_000, 0, 10_001)]:
        with pytest.raises(Refused):
            fine_mg(gross, stone, touch)


def test_wastage_on_the_gold_issued():
    s = summarize(45_800, 44_792, 0, 200, "issued")  # the rings above, at a 2% allowance
    assert (s.allowance, s.out, s.shortfall, s.earned) == (916, 1_008, 92, 0)


def test_wastage_on_the_finished_pieces():
    s = summarize(45_800, 44_792, 0, 200, "finished")
    assert (s.allowance, s.shortfall) == (896, 112)


def test_what_the_karigar_saves_is_his():
    s = summarize(100_000, 97_000, 1_500, 300, "issued")
    assert (s.out, s.earned, s.shortfall) == (1_500, 1_500, 0)


def test_labour():
    assert ledger.labour("per_gram", 45_000, 103_000, 0) == 4_635_000
    assert ledger.labour("per_piece", 120_000, 0, 6) == 720_000
    assert ledger.labour("fixed", 500_000, 1, 1) == 500_000


def test_net_payment():
    short = summarize(99_900, 93_730, 2_748, 300, "issued")
    assert short.shortfall == 425
    assert ledger.net_paise(short, 4_635_000, None) == 4_635_000      # the gold stays owed in gold
    assert ledger.net_paise(short, 4_635_000, 700_000) == 4_337_500   # 0.425 g at Rs 7,000 a gram comes off
    saved = summarize(100_000, 97_000, 1_500, 300, "issued")
    assert ledger.net_paise(saved, 0, 700_000) == 1_050_000


def test_parsing_what_people_type():
    assert ledger.parse_g("24.36") == 24_360
    assert ledger.parse_g(" 260.694 ") == 260_694
    assert ledger.parse_g("0", lo=0) == 0
    assert ledger.parse_pct("91.6", "Touch") == 9_160
    assert ledger.parse_rupees("450", "Labour") == 45_000
    for bad in ("", "abc", "24.3601", "-1", "0", "nan", "inf", "1e9", "24,36"):
        with pytest.raises(Refused):
            ledger.parse_g(bad)


def test_formatting():
    assert (ledger.g(24_360), ledger.g(-425), ledger.g(5)) == ("24.360", "-0.425", "0.005")
    assert ledger.pct(9_160) == "91.60"
    assert (ledger.rupees(4_337_500), ledger.rupees(-50)) == ("43,375.00", "-0.50")
    assert (ledger.rupees(69_930_000), ledger.rupees(123_456_789_000)) == ("6,99,300.00", "1,23,45,67,890.00")


# --- invariants over many random cases -------------------------------------------------------------
import random


def test_summary_invariants_hold_for_random_jobs():
    rng = random.Random(2026)
    for _ in range(10_000):
        issued = rng.randint(0, 10**7)
        finished = rng.randint(0, issued + 50_000)  # more back than given is possible with bad entries
        scrap = rng.randint(0, 50_000)
        s = summarize(issued, finished, scrap, rng.randint(0, 10_000), rng.choice(("issued", "finished")))
        assert s.out == issued - finished - scrap
        assert s.earned >= 0 and s.shortfall >= 0 and (s.earned == 0 or s.shortfall == 0)
        assert s.earned - s.shortfall == s.allowance - s.out


def test_more_touch_never_means_less_gold():
    rng = random.Random(7)
    for _ in range(10_000):
        gross = rng.randint(1, 10**7)
        stone = rng.randint(0, gross - 1)
        touch = rng.randint(1, 9_999)
        assert fine_mg(gross, stone, touch) <= fine_mg(gross, stone, touch + 1) <= gross - stone


def test_weights_and_money_survive_formatting_and_parsing():
    rng = random.Random(11)
    for _ in range(10_000):
        mg, bp, paise = rng.randint(1, 10**8), rng.randint(1, 10_000), rng.randint(0, 10**10)
        assert ledger.parse_g(ledger.g(mg)) == mg
        assert ledger.parse_pct(ledger.pct(bp), "Touch") == bp
        assert ledger.parse_rupees(ledger.rupees(paise).replace(",", ""), "Labour") == paise


def test_rounding_is_symmetric():
    rng = random.Random(3)
    for _ in range(10_000):
        n, d = rng.randint(-10**9, 10**9), rng.randint(1, 10**6)
        assert ledger._div(-n, d) == -ledger._div(n, d)
        assert abs(ledger._div(n, d) * d - n) * 2 <= d


def test_cash_conversion_has_the_sign_of_the_gold_owed():
    rng = random.Random(5)
    for _ in range(5_000):
        s = summarize(rng.randint(0, 10**6), rng.randint(0, 10**6), rng.randint(0, 10**4), rng.randint(0, 3_000), "issued")
        net = ledger.net_paise(s, 0, rng.randint(1, 10**7))
        assert (net > 0 and s.earned) or (net < 0 and s.shortfall) or net == 0
