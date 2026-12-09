"""Gold arithmetic. No database, no web, integers only.

Units
  weight  milligrams           24.360 g  -> 24360
  touch   hundredths of a %    91.60     -> 9160   (wastage rates use the same unit)
  money   paise                Rs 450.00 -> 45000
"""
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation


class Refused(ValueError):
    """An input or action the ledger will not accept. The message is shown to the user."""


def _div(n: int, d: int) -> int:
    """n / d to the nearest whole, halves away from zero, so a debt and a credit of the same size round alike."""
    q = (2 * abs(n) + d) // (2 * d)
    return q if n >= 0 else -q


def fine_mg(gross_mg: int, stone_mg: int, touch_bp: int) -> int:
    """Pure gold in a weighed item: (gross - stones) x touch."""
    if not 0 <= stone_mg < gross_mg:
        raise Refused("Stone weight must be less than the gross weight")
    if not 0 < touch_bp <= 10000:
        raise Refused("Touch must be between 0.01 and 100")
    return _div((gross_mg - stone_mg) * touch_bp, 10000)


@dataclass(frozen=True)
class Summary:
    """One job, in milligrams of fine gold."""
    issued: int      # given to the karigar
    finished: int    # back as finished pieces
    scrap: int       # back as scrap, filings or unused gold
    allowance: int   # agreed wastage
    out: int         # issued - finished - scrap: still with the karigar, or lost once the work is all back
    earned: int      # he lost less than the allowance: the jeweller owes him this
    shortfall: int   # he lost more than the allowance: he owes this


def summarize(issued: int, finished: int, scrap: int, wastage_bp: int, basis: str) -> Summary:
    allowance = _div((issued if basis == "issued" else finished) * wastage_bp, 10000)
    out = issued - finished - scrap
    # Assumed: a saving against the allowance is credited to the karigar. To confirm in interviews.
    return Summary(issued, finished, scrap, allowance, out, max(allowance - out, 0), max(out - allowance, 0))


def labour(basis: str, rate_paise: int, net_mg: int, pieces: int) -> int:
    """Labour in paise. Per-gram labour is on the finished gold weight without stones (assumed, to confirm)."""
    if basis == "per_gram":
        return _div(rate_paise * net_mg, 1000)
    if basis == "per_piece":
        return rate_paise * pieces
    return rate_paise


def net_paise(s: Summary, labour_paise: int, bhav_paise_per_g: int | None) -> int:
    """What the jeweller pays the karigar; negative means the karigar pays.

    With a bhav (rate per gram) the gold owed either way is turned into cash. Without one it stays owed in gold.
    """
    if bhav_paise_per_g is None:
        return labour_paise
    return labour_paise + _div((s.earned - s.shortfall) * bhav_paise_per_g, 1000)


def _parse(text: str, places: int, what: str, lo: int, hi: int) -> int:
    try:
        d = Decimal((text or "").strip())
    except InvalidOperation:
        raise Refused(f"{what}: enter a number") from None
    if not d.is_finite():
        raise Refused(f"{what}: enter a number")
    scaled = d.scaleb(places)
    if scaled != scaled.to_integral_value():
        raise Refused(f"{what}: at most {places} decimal places")
    if not lo <= scaled <= hi:
        raise Refused(f"{what}: must be between {Decimal(lo).scaleb(-places)} and {Decimal(hi).scaleb(-places)}")
    return int(scaled)


def parse_g(text: str, what: str = "Weight", lo: int = 1) -> int:
    return _parse(text, 3, what, lo, 100_000_000)  # up to 100 kg


def parse_pct(text: str, what: str, lo: int = 0) -> int:
    return _parse(text, 2, what, lo, 10_000)


def parse_rupees(text: str, what: str, lo: int = 0) -> int:
    return _parse(text, 2, what, lo, 10**10)


def g(mg: int) -> str:
    return f"{'-' if mg < 0 else ''}{abs(mg) // 1000}.{abs(mg) % 1000:03d}"


def pct(bp: int) -> str:
    return f"{bp // 100}.{bp % 100:02d}"


def rupees(paise: int) -> str:
    """Indian grouping: 6,99,300.00."""
    whole, part = divmod(abs(paise), 100)
    digits = str(whole)
    if len(digits) > 3:
        head = digits[:-3]
        pairs = [head[max(0, i - 2):i] for i in range(len(head), 0, -2)]  # from the right, two digits at a time
        digits = ",".join(reversed(pairs)) + "," + digits[-3:]
    return f"{'-' if paise < 0 else ''}{digits}.{part:02d}"
