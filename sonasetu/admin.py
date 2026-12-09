"""Running a SonaSetu server: shop accounts and backups.

    uv run python -m sonasetu.admin add-shop "Shop name" 9876543210
    uv run python -m sonasetu.admin set-password 9876543210
    uv run python -m sonasetu.admin backup /path/to/copy.db

Passwords are typed at a prompt, never on the command line. The server also makes a backup every day,
in a 'backups' folder next to the database, and keeps the last 14.
"""
import getpass
import sqlite3
import sys

from . import db, service
from .ledger import Refused


def _password() -> str:
    first = getpass.getpass("New password (10 characters or more): ")
    if first != getpass.getpass("Again: "):
        raise Refused("The two passwords do not match")
    return first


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
