"""The demo data: real-looking history, written in date order, without leaving the server's clock behind."""
from sonasetu import seed, service


def test_demo_history_is_in_date_order_and_the_clock_is_restored(conn):
    real = service.now
    seed.main()
    assert service.now is real  # the server runs the seed itself when SEED_DEMO is set
    stamps = [r[0] for r in conn.execute("SELECT created_at FROM entry ORDER BY id")]
    assert stamps == sorted(stamps)  # so challan numbers follow the dates
    jobs = {j["title"]: j for j in service.dashboard(conn, 1, service.today())}
    assert jobs["Mangalsutra chains"]["days_out"] == 11 and jobs["Mangalsutra chains"]["overdue"]
    assert jobs["Jhumka earrings"]["silent"]
    assert not jobs["Bridal necklace set"]["overdue"]
