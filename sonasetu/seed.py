"""Made-up demo data: one shop, three karigars (Hindi, English, Kannada), four orders at different stages, with twelve
days of history.

    uv run python -m sonasetu.seed

Names, numbers, rates and weights are all invented. The phone numbers start with 555 and belong to nobody.
"""
import os
from datetime import datetime, time, timedelta, timezone

from . import db, service

PHONE = "5550000001"
PASSWORD = os.environ.get("DEMO_PASSWORD") or ("" if os.environ.get("SONASETU_ENV") == "prod" else "sonasetu-demo")


def main() -> None:
    db.init()
    conn = db.connect()
    if conn.execute("SELECT 1 FROM jeweller").fetchone():
        print("There is data already. Delete sonasetu.db to start again.")
        return
    if not PASSWORD:
        raise SystemExit("Set DEMO_PASSWORD: the demo shop is not created with the default password in production.")
    today = service.today()
    real_now = service.now

    def on(days_ago: int, hour: int = 11) -> None:
        """Write what follows as if it happened that many days ago, so the demo has real history to show."""
        stamp = datetime.combine(today - timedelta(days=days_ago), time(hour), service.IST).astimezone(timezone.utc)
        service.now = (lambda: stamp.isoformat(timespec="seconds")) if days_ago else real_now

    try:
        conn.execute("BEGIN")
        on(12, 10)
        shop = service.add_jeweller(conn, "Demo Jewellers", PHONE, PASSWORD, "demojewellers@upi")
        ravi = service.add_karigar(conn, shop, "Ravi (demo)", "5550000002", "hi", "karigar", 180_000, "ravi.demo@upi")
        workshop = service.add_karigar(conn, shop, "Subhash Workshop (demo)", "5550000003", "en", "workshop", None, "subhash.demo@upi")
        mohan = service.add_karigar(conn, shop, "Mohan (demo)", "5550000004", "kn", "karigar", 100_000, "mohan.demo@upi")
        # Challan details. No real PAN has Z as its fourth letter, so this GSTIN cannot belong to anyone.
        service.update_profile(conn, shop, "demojewellers@upi", "29ZZZZZ9999Z1Z4", "Demo Jewellers, Demo Market, Bengaluru")
        for rel, cap, where in ((ravi, 180_000, "Ravi (demo), home workshop, Bengaluru"),
                                (workshop, None, "Subhash Workshop (demo), Bengaluru"),
                                (mohan, 100_000, "Mohan (demo), home workshop, Bengaluru")):
            service.update_karigar(conn, shop, rel, cap, None, where, "29")

        def karigar_of(rel):
            return conn.execute("SELECT karigar_id FROM relationship WHERE id = ?", (rel,)).fetchone()[0]

        def line(rel, job, kind, gross, touch, method, stone=0, pieces=0, answer="confirm"):
            entry = service.add_entry(conn, shop, job, kind, gross, stone, touch, method, pieces)
            if answer:
                service.ack(conn, karigar_of(rel), "entry", entry, answer, via="sim")

        # Written in the order it happened, so challan numbers follow the dates.
        # Mangalsutra chains: past its due date, nothing back, and the second lot never answered.
        on(11)
        chains = service.create_job(conn, shop, ravi, "Mangalsutra chains", "plain", 9160, 300, "issued", "per_gram",
                                    45_000, today - timedelta(days=3))
        line(ravi, chains, "issue", 45_000, 9950, "declared")
        # Bangles: all back and confirmed, but they tested 91.00 instead of 91.60. Ready to settle.
        on(9, 12)
        bangles = service.create_job(conn, shop, workshop, "Bangles, 6 pieces", "plain", 9160, 250, "finished",
                                     "per_piece", 120_000, today + timedelta(days=1))
        line(workshop, bangles, "issue", 80_000, 9990, "declared")
        on(8, 15)
        line(ravi, chains, "issue", 20_000, 9950, "declared", answer=None)
        # Jhumka earrings: overdue, and the karigar has never answered anything, so he shows as gone quiet.
        on(7, 13)
        earrings = service.create_job(conn, shop, mohan, "Jhumka earrings", "antique", 9160, 400, "issued", "per_gram",
                                      60_000, today - timedelta(days=2), today + timedelta(days=3))
        line(mohan, earrings, "issue", 30_000, 9990, "declared", answer=None)
        # Bridal necklace: 24K given in two lots for 22K work, part of it back today and awaiting his answer.
        on(5)
        necklace = service.create_job(conn, shop, ravi, "Bridal necklace set", "plain", 9160, 300, "issued", "per_gram",
                                      45_000, today + timedelta(days=4), today + timedelta(days=7))
        line(ravi, necklace, "issue", 60_000, 9990, "declared")
        on(3, 16)
        line(ravi, necklace, "issue", 40_000, 9990, "declared")
        on(1, 17)
        line(workshop, bangles, "receipt", 84_300, 9100, "xrf", pieces=6)
        line(workshop, bangles, "scrap", 1_250, 9160, "declared")
        on(0)
        line(ravi, necklace, "receipt", 58_400, 9160, "karat_meter", pieces=4, answer=None)

        # The demo phone numbers belong to nobody: never send these.
        conn.execute("UPDATE message SET status = 'not_sent', error = 'Demo data' WHERE status = 'pending'")
        conn.execute("COMMIT")
    finally:
        service.now = real_now  # the server may run the seed itself: never leave its clock behind
    print(f"Demo shop ready. Log in with phone {PHONE} and the password in DEMO_PASSWORD "
          f"(default: see PASSWORD in sonasetu/seed.py).")


if __name__ == "__main__":
    main()
