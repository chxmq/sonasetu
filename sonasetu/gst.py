"""Job-work paperwork for the jeweller's CA: a delivery challan for each lot of gold given, and a CSV of what
went out and came back. Prepared from the ledger; SonaSetu does not file anything or decide any tax position.

Under CGST s.143 a registered jeweller may send gold to a job worker without tax on a delivery challan
(Rule 55, in triplicate), and must get it back within a year. ITC-04 reports what was sent and received.
"""
import csv
import io
import re

from .ledger import Refused, g, rupees

STATES = {
    "01": "Jammu and Kashmir", "02": "Himachal Pradesh", "03": "Punjab", "04": "Chandigarh", "05": "Uttarakhand",
    "06": "Haryana", "07": "Delhi", "08": "Rajasthan", "09": "Uttar Pradesh", "10": "Bihar", "11": "Sikkim",
    "12": "Arunachal Pradesh", "13": "Nagaland", "14": "Manipur", "15": "Mizoram", "16": "Tripura", "17": "Meghalaya",
    "18": "Assam", "19": "West Bengal", "20": "Jharkhand", "21": "Odisha", "22": "Chhattisgarh", "23": "Madhya Pradesh",
    "24": "Gujarat", "26": "Dadra and Nagar Haveli and Daman and Diu", "27": "Maharashtra", "29": "Karnataka",
    "30": "Goa", "31": "Lakshadweep", "32": "Kerala", "33": "Tamil Nadu", "34": "Puducherry",
    "35": "Andaman and Nicobar Islands", "36": "Telangana", "37": "Andhra Pradesh", "38": "Ladakh",
}
_GSTIN = re.compile(r"\d{2}[A-Z]{5}\d{4}[A-Z][1-9A-Z]Z[0-9A-Z]")
_CHARS = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"


def gstin(text: str | None) -> str | None:
    """A checked GSTIN, or None if left empty."""
    text = (text or "").strip().upper()
    if not text:
        return None
    if not _GSTIN.fullmatch(text) or text[:2] not in STATES:
        raise Refused("GSTIN: 15 characters, like 29ABCDE1234F1Z5")
    total = 0
    for i, c in enumerate(text[:14]):
        product = _CHARS.index(c) * (2 if i % 2 else 1)
        total += product // 36 + product % 36
    if _CHARS[(36 - total % 36) % 36] != text[14]:
        raise Refused("GSTIN: the last character does not match. Check it for a typing mistake.")
    return text


def state_of(gstin_value: str | None, state_code: str | None) -> str | None:
    return (gstin_value or "")[:2] or state_code or None


def hsn(work_type: str) -> tuple[str, str]:
    """Gold sent for making is unwrought or semi-manufactured gold; pieces sent for repair or polish are jewellery."""
    if work_type in ("repair", "polish"):
        return "7113", "Articles of jewellery of gold, sent for repair or polishing"
    return "7108", "Gold, unwrought or semi-manufactured, sent for making jewellery"


def challan_no(entry_id: int) -> str:
    return f"SS/{entry_id}"


def value_paise(fine_mg: int, rate_paise_per_g: int | None) -> int | None:
    return None if rate_paise_per_g is None else (fine_mg * rate_paise_per_g + 500) // 1000


def ca_csv(rows: list[dict], rate_paise_per_g: int | None) -> str:
    """One line per lot sent (gold out) and per lot received back, in the order they happened."""
    out = io.StringIO()
    w = csv.writer(out)
    w.writerow(["Direction", "Challan no.", "Date", "Job worker", "Job worker GSTIN", "Job worker state",
                "Original challan no(s).", "Description", "HSN", "Unit", "Gross weight", "Stones",
                "Touch", "Fine gold", "Value (Rs)", "Order"])
    for r in rows:
        sent = r["kind"] == "issue"
        code, description = hsn(r["work_type"])
        value = value_paise(r["fine_mg"], rate_paise_per_g) if sent else None
        w.writerow(["Sent to job worker" if sent else ("Received back" if r["kind"] == "receipt" else "Scrap received back"),
                    challan_no(r["id"]) if sent else "", r["date"], r["karigar"], r["k_gstin"] or "",
                    STATES.get(state_of(r["k_gstin"], r["state_code"]) or "", ""),
                    "" if sent else r["issue_challans"], description if sent else f"Returned from: {description}",
                    code, "GMS", g(r["gross_mg"]), g(r["stone_mg"]), f"{r['touch_bp'] / 100:.2f}", g(r["fine_mg"]),
                    rupees(value).replace(",", "") if value is not None else "", f"#{r['job_id']} {r['title']}"])
    return out.getvalue()
