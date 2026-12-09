"""Running a SonaSetu server: shop accounts and backups.

    uv run python -m sonasetu.admin add-shop "Shop name" 9876543210
    uv run python -m sonasetu.admin set-password 9876543210
    uv run python -m sonasetu.admin backup /path/to/copy.db
    uv run python -m sonasetu.admin export-karigar 9876543210 > ravi.json
    uv run python -m sonasetu.admin forget-karigar 9876543210

Passwords are typed at a prompt, never on the command line. The server also makes a backup every day,
in a 'backups' folder next to the database, and keeps the last 14.

export-karigar prints everything held about one karigar, for a request to see his data. forget-karigar deletes
his voice notes and message texts and stops all messages to him. His gold and money records stay: the jeweller
has to keep job-work records for GST, and they were confirmed by both sides.
"""
import getpass
import json
import sqlite3
import sys
from pathlib import Path

from . import channel, db, service
from .ledger import Refused


def _password() -> str:
    first = getpass.getpass("New password (10 characters or more): ")
    if first != getpass.getpass("Again: "):
        raise Refused("The two passwords do not match")
    return first


def _karigar(conn, phone: str):
    row = conn.execute("SELECT * FROM karigar WHERE phone = ?", (service.phone_id(phone),)).fetchone()
    if not row:
        raise Refused("No karigar with that phone number")
    return row


def main(args: list[str]) -> None:
    db.init()
    conn = db.connect()
    try:
        match args:
            case ["add-shop", name, phone]:
                password = _password()
                with db.write(conn):
                    jeweller_id = service.add_jeweller(conn, name, phone, "x" * 10)
                    service.set_password(conn, jeweller_id, password)
                print(f"Shop {jeweller_id} added. Log in with {phone}.")
            case ["set-password", phone]:
                row = conn.execute("SELECT id FROM jeweller WHERE phone = ?", (service.phone_id(phone),)).fetchone()
                if not row:
                    raise Refused("No shop with that phone number")
                password = _password()
                with db.write(conn):
                    service.set_password(conn, row["id"], password)
                print("Password changed. Every open session for this shop has been logged out.")
            case ["export-karigar", phone]:
                karigar = _karigar(conn, phone)
                json.dump(dict(
                    phone=karigar["phone"], stopped_messages=karigar["opted_out_at"],
                    shops=[dict(r) for r in conn.execute(
                        """SELECT jw.name AS shop, r.name, r.lang, r.upi_vpa, r.gstin, r.address, r.state_code
                           FROM relationship r JOIN jeweller jw ON jw.id = r.jeweller_id WHERE r.karigar_id = ?""",
                        (karigar["id"],))],
                    records=[{k: v for k, v in item.items() if k != "open"} for item in service.feed(conn, karigar["id"])],
                    messages=[dict(m) for m in conn.execute(
                        """SELECT created_at, direction, kind, body, media, status FROM message
                           WHERE phone = ? OR karigar_id = ? ORDER BY id""", (karigar["phone"], karigar["id"]))],
                ), sys.stdout, ensure_ascii=False, indent=2)
                print()
            case ["forget-karigar", phone]:
                karigar = _karigar(conn, phone)
                notes = conn.execute("SELECT media FROM message WHERE (phone = ? OR karigar_id = ?) AND media IS NOT NULL",
                                     (karigar["phone"], karigar["id"])).fetchall()
                for note in notes:
                    if not note["media"].startswith("wa:"):
                        (channel.media_dir() / Path(note["media"]).name).unlink(missing_ok=True)
                with db.write(conn):
                    changed = conn.execute("""UPDATE message SET body = '(removed on request)', media = NULL, intent = NULL
                                              WHERE (phone = ? OR karigar_id = ?) AND kind != 'escalation'""",
                                           (karigar["phone"], karigar["id"])).rowcount
                    conn.execute("UPDATE karigar SET opted_out_at = COALESCE(opted_out_at, ?) WHERE id = ?",
                                 (service.now(), karigar["id"]))
                print(f"Removed {changed} messages and {len(notes)} voice notes, and stopped messages to him. "
                      "His gold and money records are kept.")
            case ["backup", target]:
                dest = sqlite3.connect(target)
                try:
                    conn.backup(dest)
                finally:
                    dest.close()
                print(f"Backed up to {target}")
            case _:
                print(__doc__)
                sys.exit(2)
    except Refused as e:
        sys.exit(str(e))
    finally:
        conn.close()


if __name__ == "__main__":
    main(sys.argv[1:])
