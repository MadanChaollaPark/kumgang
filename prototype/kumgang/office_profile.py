"""Office identity used on the workspace and current operational printouts."""

from . import db
from . import services as svc


LABELS = {
    "office_name": ("사찰명", 80),
    "office_address": ("사찰 주소", 300),
    "office_phone": ("사찰 전화", 40),
}


def recorded(conn):
    return dict(conn.execute("SELECT key, value FROM app_meta WHERE key IN (?, ?, ?)", tuple(LABELS)))


def read(conn):
    saved = recorded(conn)
    if "office_name" not in saved:
        live = conn.execute("SELECT 1 FROM app_meta WHERE key = 'live_workspace'").fetchone()
        saved["office_name"] = "사찰" if live else "연화사"
    return dict.fromkeys(LABELS, "") | saved


def save(conn, fields):
    with db.atomic(conn):
        previous = read(conn)
        updated = {
            key: svc.clean(fields.get(key, previous[key]), label,
                           required=key == "office_name", limit=limit)
            for key, (label, limit) in LABELS.items()
        }
        conn.executemany("""
            INSERT INTO app_meta VALUES (?, ?)
            ON CONFLICT (key) DO UPDATE SET value = excluded.value
        """, updated.items())
        return previous, updated
