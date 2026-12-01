"""Historical temple worksheets kept with their original row identities."""

from dataclasses import asdict
import hmac
import json
from pathlib import PureWindowsPath

from . import auth, db
from . import local_lantern, local_memorial
from . import services as svc


ARCHIVE_EXTENSIONS = (".xlsx", ".xls", ".xlt")


def live_workspace(conn):
    return conn.execute("SELECT 1 FROM app_meta WHERE key = 'live_workspace'").fetchone() is not None


def require_live(conn):
    if not live_workspace(conn):
        raise svc.RuleError("시연 자료와 별도로 준비한 사찰 자료 파일을 사용해 주세요.")


def source_display_name(value):
    label = svc.clean(PureWindowsPath(value).name, "파일 이름", required=True, limit=255)
    if PureWindowsPath(label).suffix.lower() not in ARCHIVE_EXTENSIONS:
        raise svc.RuleError("XLSX, XLS 또는 XLT 사찰 대장 사본을 선택해 주세요.")
    return label


def pending_import(conn, source_name, raw, actor):
    if actor["role"] != auth.ADMIN:
        raise svc.RuleError("관리자만 위패 자료를 이관할 수 있습니다.")
    require_live(conn)
    if PureWindowsPath(source_name).suffix.lower() in (".xls", ".xlt"):
        workbook = local_lantern.parse_lantern_workbook(raw)
    else:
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
        if not hmac.compare_digest(review.encode("utf-8"), expected.encode("ascii")):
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


def source_row(conn, digest, row_number):
    saved = conn.execute("""
        SELECT a.source_name, a.worksheet, a.workbook_format, r.payload
        FROM memorial_archive_row r JOIN memorial_archive a ON a.digest = r.digest
        WHERE r.digest = ? AND r.row_number = ?
    """, (digest, row_number)).fetchone()
    if saved is None:
        raise svc.NotFound("위패 대장 행을 찾을 수 없습니다.")
    return dict(saved) | {"row": json.loads(saved["payload"])}


def links_for_row(conn, digest, row_number):
    return conn.execute("""
        SELECT a.*, s.id AS spirit_id, s.name AS spirit_name, s.household_id, h.chukwon_no
        FROM memorial_archive_link a
        LEFT JOIN spirit s ON s.public_code = a.public_code
        LEFT JOIN household h ON h.id = s.household_id
        WHERE a.digest = ? AND a.row_number = ? AND a.removed_at IS NULL
        ORDER BY a.column_name, a.id
    """, (digest, row_number)).fetchall()


def link_preview(conn, digest, row_number, column, code, actor):
    if actor["role"] != auth.ADMIN:
        raise svc.RuleError("관리자만 위패 기록을 연결할 수 있습니다.")
    source = source_row(conn, digest, row_number)
    entry = next((item for item in source["row"]["entries"] if item["column"] == column), None)
    if entry is None:
        raise svc.RuleError("원본 행에 값이 있는 영가 입력 칸을 선택해 주세요.")
    code = svc.clean(code, "영가코드", required=True, limit=18).upper()
    target = conn.execute("""
        SELECT s.id, s.public_code, s.name, s.household_id, h.chukwon_no, s.bokwi_member_id,
               m.name AS sponsor_name
        FROM spirit s JOIN household h ON h.id = s.household_id
        LEFT JOIN member m ON m.id = COALESCE(s.bokwi_member_id, h.head_member_id)
        WHERE s.public_code = ?
    """, (code,)).fetchone()
    if target is None:
        raise svc.RuleError("선택한 영가코드를 찾을 수 없습니다.")
    review = db.signed_review(conn, "memorial_link", [actor["id"], digest, row_number, column, dict(target)])
    return entry, target, review


def confirm_link(conn, digest, row_number, column, code, actor, token):
    with db.atomic(conn):
        _, target, expected = link_preview(conn, digest, row_number, column, code, actor)
        if not hmac.compare_digest(token.encode("utf-8"), expected.encode("ascii")):
            raise svc.RuleError("검토 이후 연결 정보가 달라졌습니다. 다시 확인해 주세요.")
        if conn.execute("""
            SELECT 1 FROM memorial_archive_link
            WHERE digest = ? AND row_number = ? AND column_name = ? AND public_code = ? AND removed_at IS NULL
        """, (digest, row_number, column, target["public_code"])).fetchone():
            return
        link_id = conn.execute("""
            INSERT INTO memorial_archive_link (digest, row_number, column_name, public_code, created_at)
            VALUES (?, ?, ?, ?, ?)
        """, (digest, row_number, column, target["public_code"], db.now().isoformat())).lastrowid
        auth.audit(conn, actor, "memorial_archive.link", "memorial_archive_link", link_id,
                   {"digest": digest, "row": row_number, "column": column, "spirit_id": target["id"]})


def remove_link(conn, digest, row_number, link_id, actor):
    if actor["role"] != auth.ADMIN:
        raise svc.RuleError("관리자만 위패 연결을 해제할 수 있습니다.")
    with db.atomic(conn):
        removed = conn.execute("""
            UPDATE memorial_archive_link SET removed_at = ?
            WHERE id = ? AND digest = ? AND row_number = ? AND removed_at IS NULL
            RETURNING column_name, public_code
        """, (db.now().isoformat(), link_id, digest, row_number)).fetchone()
        if removed is not None:
            auth.audit(conn, actor, "memorial_archive.unlink", "memorial_archive_link", link_id,
                       {"digest": digest, "row": row_number, "column": removed["column_name"],
                        "public_code": removed["public_code"]})
