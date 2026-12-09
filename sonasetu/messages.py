"""What the karigar reads (and, later, hears). Every number comes from a ledger row and is written in digits.

The Hindi is plain everyday Hindi, not checked with anyone in the trade yet.
"""
from datetime import date

from .ledger import g, pct, rupees

_T = {
    "en": dict(
        issue="{jeweller} gave you gold for order #{job}, {title}.",
        receipt="{jeweller} received finished work for order #{job}, {title}.",
        scrap="{jeweller} received scrap or unused gold for order #{job}, {title}.",
        weight="Weight {gross} g · touch {touch} ({method}) · fine gold {fine} g",
        stones="Stones {stone} g",
        pieces="{pieces} pieces",
        terms="Terms: wastage {wastage}% of {basis} fine gold · labour {labour} · due {due}",
        ask="Is this correct?",
        basis=dict(issued="issued", finished="finished"),
        labour=dict(per_gram="₹{rate} per gram", per_piece="₹{rate} per piece", fixed="₹{rate} for the job"),
        method=dict(declared="declared, not tested", touchstone="touchstone", karat_meter="karat meter",
                    xrf="XRF machine", hallmark="hallmarking centre", refiner="refiner's report"),
        settle_head="Account for order #{job}, {title}:",
        settle_gold="Fine gold given {issued} g · back as finished work {finished} g · back as scrap {scrap} g",
        settle_loss="Agreed wastage {allowance} g · actual loss {loss} g",
        earned="You lost {mg} g less than the agreed wastage. {jeweller} owes you this gold.",
        shortfall="The loss is {mg} g more than the agreed wastage. You owe this gold.",
        even="The loss matches the agreed wastage. No gold is owed.",
        labour_line="Labour ₹{labour}",
        bhav="The gold owed is turned into cash at ₹{bhav} per gram.",
        carry="The gold owed stays in your account as gold.",
        pay_you="{jeweller} pays you ₹{net}.",
        you_pay="You pay {jeweller} ₹{net}.",
        no_cash="No cash is due.",
        settle_ask="Do you accept this account?",
        paid_you="{jeweller} says ₹{amount} was paid to you by {mode}{ref} for order #{job}. Did you receive it?",
        you_paid="{jeweller} says ₹{amount} was received from you by {mode}{ref} for order #{job}. Is this correct?",
        mode=dict(upi="UPI", cash="cash"),
        ref=" (reference {ref})",
        confirm="Correct",
        dispute="Wrong",
        voided="Cancelled by the jeweller: {reason}",
        hold="{jeweller}: you hold {gold} g fine gold",
        owed_gold="{jeweller} owes you {gold} g fine gold",
        due_you="₹{due} is due to you",
        you_owe="you owe ₹{due}",
    ),
    "hi": dict(
        issue="{jeweller} ने ऑर्डर #{job}, {title} के लिए आपको सोना दिया।",
        receipt="{jeweller} को ऑर्डर #{job}, {title} का तैयार माल मिला।",
        scrap="{jeweller} को ऑर्डर #{job}, {title} का स्क्रैप या बचा हुआ सोना मिला।",
        weight="वज़न {gross} ग्राम · टंच {touch} ({method}) · शुद्ध सोना {fine} ग्राम",
        stones="पत्थर {stone} ग्राम",
        pieces="{pieces} नग",
        terms="शर्तें: वेस्टेज {wastage}% ({basis} शुद्ध सोने पर) · मजदूरी {labour} · देने की तारीख {due}",
        ask="क्या यह सही है?",
        basis=dict(issued="दिए गए", finished="तैयार माल के"),
        labour=dict(per_gram="₹{rate} प्रति ग्राम", per_piece="₹{rate} प्रति नग", fixed="पूरे काम के ₹{rate}"),
        method=dict(declared="बताया गया, जाँचा नहीं", touchstone="कसौटी", karat_meter="कैरेट मीटर",
                    xrf="XRF मशीन", hallmark="हॉलमार्क सेंटर", refiner="रिफाइनरी रिपोर्ट"),
        settle_head="ऑर्डर #{job}, {title} का हिसाब:",
        settle_gold="दिया गया शुद्ध सोना {issued} ग्राम · तैयार माल में वापस {finished} ग्राम · स्क्रैप में वापस {scrap} ग्राम",
        settle_loss="तय वेस्टेज {allowance} ग्राम · असल कमी {loss} ग्राम",
        earned="कमी तय वेस्टेज से {mg} ग्राम कम रही। यह सोना {jeweller} पर आपका बकाया है।",
        shortfall="कमी तय वेस्टेज से {mg} ग्राम ज़्यादा है। यह सोना आप पर बकाया है।",
        even="कमी तय वेस्टेज के बराबर है। कोई सोना बकाया नहीं।",
        labour_line="मजदूरी ₹{labour}",
        bhav="बकाया सोना ₹{bhav} प्रति ग्राम के भाव से नकद में बदला गया।",
        carry="बकाया सोना आपके खाते में सोने के रूप में ही रहेगा।",
        pay_you="{jeweller} आपको ₹{net} देंगे।",
        you_pay="आप {jeweller} को ₹{net} देंगे।",
        no_cash="कोई नकद लेन-देन नहीं।",
        settle_ask="क्या यह हिसाब मंज़ूर है?",
        paid_you="{jeweller} के अनुसार ऑर्डर #{job} के ₹{amount} आपको {mode} से दे दिए गए हैं{ref}। क्या आपको मिल गए?",
        you_paid="{jeweller} के अनुसार ऑर्डर #{job} के ₹{amount} आपसे {mode} से मिल गए हैं{ref}। क्या यह सही है?",
        mode=dict(upi="UPI", cash="नकद"),
        ref=" (रेफ़रेंस {ref})",
        confirm="सही है",
        dispute="गलत है",
        voided="रद्द किया गया: {reason}",
        hold="{jeweller}: आपके पास {gold} ग्राम शुद्ध सोना है",
        owed_gold="{jeweller} पर आपका {gold} ग्राम शुद्ध सोना बकाया है",
        due_you="आपको ₹{due} मिलने हैं",
        you_owe="आपको ₹{due} देने हैं",
    ),
}


def dmy(iso_date: str) -> str:
    return date.fromisoformat(iso_date).strftime("%d-%m-%Y")


def entry(lang: str, e) -> str:
    """e: an entry row with its job's title and terms and the jeweller's name."""
    t = _T[lang]
    weight = t["weight"].format(gross=g(e["gross_mg"]), touch=pct(e["touch_bp"]),
                                method=t["method"][e["touch_method"]], fine=g(e["fine_mg"]))
    if e["pieces"]:
        weight = t["pieces"].format(pieces=e["pieces"]) + " · " + weight
    lines = [t[e["kind"]].format(jeweller=e["jeweller"], job=e["job_id"], title=e["title"]), weight]
    if e["stone_mg"]:
        lines.append(t["stones"].format(stone=g(e["stone_mg"])))
    if e["kind"] == "issue":
        lines.append(t["terms"].format(
            wastage=pct(e["wastage_bp"]), basis=t["basis"][e["basis"]],
            labour=t["labour"][e["labour_basis"]].format(rate=rupees(e["labour_paise"])), due=dmy(e["due_date"])))
    if e["note"]:
        lines.append(e["note"])
    return "\n".join(lines + [t["ask"]])


def settlement(lang: str, s) -> str:
    """s: a settlement row with its job's title and the jeweller's name."""
    t = _T[lang]
    loss = s["issued_mg"] - s["finished_mg"] - s["scrap_mg"]
    owed = s["earned_mg"] or s["shortfall_mg"]
    lines = [
        t["settle_head"].format(job=s["job_id"], title=s["title"]),
        t["settle_gold"].format(issued=g(s["issued_mg"]), finished=g(s["finished_mg"]), scrap=g(s["scrap_mg"])),
        t["settle_loss"].format(allowance=g(s["allowance_mg"]), loss=g(loss)),
        t["earned" if s["earned_mg"] else "shortfall" if s["shortfall_mg"] else "even"].format(
            mg=g(owed), jeweller=s["jeweller"]),
    ]
    if owed:
        lines.append(t["bhav"].format(bhav=rupees(s["bhav_paise_per_g"])) if s["bhav_paise_per_g"] else t["carry"])
    lines.append(t["labour_line"].format(labour=rupees(s["labour_paise"])))
    net = s["net_paise"]
    lines.append(t["pay_you" if net > 0 else "you_pay" if net < 0 else "no_cash"].format(
        jeweller=s["jeweller"], net=rupees(abs(net))))
    return "\n".join(lines + [t["settle_ask"]])


def payment(lang: str, p) -> str:
    """p: a payment row with its settlement's net_paise and job_id and the jeweller's name."""
    t = _T[lang]
    return t["paid_you" if p["net_paise"] > 0 else "you_paid"].format(
        jeweller=p["jeweller"], amount=rupees(abs(p["net_paise"])), mode=t["mode"][p["mode"]],
        ref=t["ref"].format(ref=p["ref"]) if p["ref"] else "", job=p["job_id"])


def balance(lang: str, jeweller: str, gold_mg: int, due_paise: int) -> str:
    t = _T[lang]
    text = t["hold" if gold_mg >= 0 else "owed_gold"].format(jeweller=jeweller, gold=g(abs(gold_mg)))
    if due_paise:
        text += " · " + t["due_you" if due_paise > 0 else "you_owe"].format(due=rupees(abs(due_paise)))
    return text


def reply(lang: str, action: str, note: str | None) -> str:
    return _T[lang][action] + (f": {note}" if note else "")


def voided(lang: str, reason: str) -> str:
    return _T[lang]["voided"].format(reason=reason)


def buttons(lang: str) -> dict:
    return {"confirm": _T[lang]["confirm"], "dispute": _T[lang]["dispute"]}
