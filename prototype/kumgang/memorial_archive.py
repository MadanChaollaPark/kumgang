"""Historical temple worksheets kept with their original row identities."""

from dataclasses import asdict
import hmac
import json

from . import auth, db
from . import local_memorial
from . import services as svc


def require_live(conn):
    if not conn.execute("SELECT 1 FROM app_meta WHERE key = 'live_workspace'").fetchone():
        raise svc.RuleError("시연 자료와 별도로 준비한 사찰 자료 파일을 사용해 주세요.")


def pending_import(conn, source_name, raw, actor):
    if actor["role"] != auth.ADMIN:
        raise svc.RuleError("관리자만 위패 자료를 이관할 수 있습니다.")
    require_live(conn)
    workbook = local_memorial.parse_memorial_workbook(raw)
    saved = conn.execute("SELECT 1 FROM memorial_archive WHERE digest = ?", (workbook.sha256,)).fetchone()
    summary = {
        "sha256": workbook.sha256,
        "format": workbook.format,
        "rows": len(workbook.rows),
        "review_rows": sum(bool(row.issues) for row in workbook.rows),
        "memorial_values": sum(len(row.entries) for row in workbook.rows),
        "already_saved": bool(saved),
    }
    review = db.signed_review(conn, "memorial_archive", [actor["id"], source_name, summary])
    return workbook, summary, review


def save_import(conn, source_name, raw, actor, review):
    with db.atomic(conn):
        workbook, summary, expected = pending_import(conn, source_name, raw, actor)
        if summary["already_saved"]:
            return summary
        if not hmac.compare_digest(review, expected):
            raise svc.RuleError("파일 검토 이후 자료가 변경되었습니다. 다시 검토해 주세요.")
        conn.execute("""
            INSERT INTO memorial_archive
                (digest, source_name, workbook_format, worksheet, saved_at, row_count)
            VALUES (?, ?, ?, ?, ?, ?)
        """, (workbook.sha256, source_name, workbook.format, workbook.sheet,
              db.now().isoformat(), summary["rows"]))
        conn.executemany("""
            INSERT INTO memorial_archive_row (digest, row_number, payload) VALUES (?, ?, ?)
        """, ((workbook.sha256, row.row_number, json.dumps(asdict(row), ensure_ascii=False))
              for row in workbook.rows))
        auth.audit(conn, actor, "memorial_archive.import", "memorial_archive", workbook.sha256,
                   {key: summary[key] for key in ("format", "rows", "review_rows", "memorial_values")})
    return summary | {"saved": True}


def workbooks(conn):
    return conn.execute(
        "SELECT * FROM memorial_archive ORDER BY saved_at DESC, digest"
    ).fetchall()


def workbook_rows(conn, digest):
    workbook = conn.execute("SELECT * FROM memorial_archive WHERE digest = ?", (digest,)).fetchone()
    if workbook is None:
        raise svc.RuleError("위패 자료를 찾을 수 없습니다.")
    rows = conn.execute("""
        SELECT payload FROM memorial_archive_row WHERE digest = ? ORDER BY row_number
    """, (digest,))
    return workbook, [json.loads(row["payload"]) for row in rows]
