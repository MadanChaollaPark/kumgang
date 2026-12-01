"""시제품 SQLite 백업과 복원."""

from contextlib import closing, ExitStack
import hashlib
import os
from pathlib import Path
from shutil import copyfile
import sqlite3
from tempfile import TemporaryDirectory

from . import auth, db

DESTINATION_ADMIN_ERROR = (
    "현재 자료 파일에서 관리자를 확인할 수 없습니다. "
    "자료 파일을 다른 이름으로 옮긴 뒤 --restore로 복구해 주세요."
)


def open_readonly(path):
    if not path.is_file():
        raise ValueError("자료 파일을 찾을 수 없습니다.")
    return closing(db.connect(path.as_uri() + "?mode=ro", uri=True))


def prototype_version(conn):
    version = db.check_schema_version(conn)
    meta = conn.execute("SELECT 1 FROM sqlite_schema WHERE type = 'table' AND name = 'app_meta'").fetchone()
    if not meta or not conn.execute("""
        SELECT 1 FROM app_meta WHERE key IN ('demo_seed', 'live_workspace')
    """).fetchone():
        raise ValueError("연화 사찰 사무실에서 만든 자료 파일을 선택해 주세요.")
    return version


def required_columns():
    with closing(db.connect(":memory:")) as reference:
        db.init(reference)
        return {table: db.column_names(reference, table) for table in db.REQUIRED_TABLES}


def snapshot_structure(version, required):
    """Return the tables and columns a file of `version` must already have."""
    import_tables = {"import_match", "import_member_match"}
    added_tables = set()
    added = {}

    def add(columns):
        for table, names in columns.items():
            added.setdefault(table, set()).update(names)

    if version < 25:
        add(db.MEMORIAL_PREPARATION_COLUMNS)
    if version < 24:
        added_tables.add("accounting_report_preset")
    if version < 22:
        added_tables.add("memorial_print_preset")
    if version < 21:
        added_tables.add("annual_budget")
    if version < 19:
        add({"spirit": set(db.JESA_COLUMNS)})
    if version < 18:
        added_tables.add("bank_evidence")
    if version < 17:
        add({table: set(columns) for table, columns in db.PROFILE_COLUMNS.items()})
    if version < 16:
        added_tables.add("birthday_greeting_preset")
    if version < 15:
        add({"modum": {"filter_json"}})
    if version < 14:
        added_tables.add("memorial_archive_link")
    if version < 13:
        add({"spirit": {"public_code"}})
    if version < 12:
        added_tables.add("sms_archive_context")
    if version < 11:
        add({"account": {"payment_code"}})
    if version < 10:
        added_tables |= db.SCHEMA10_TABLES
    if version < 9:
        add({"member": {"reading_identity"}})
    if version < 8:
        added_tables |= db.SCHEMA8_TABLES
        add({table: {name for name, _ in columns} for table, columns in db.SCHEMA8_COLUMNS.items()})
    if version < 7:
        added_tables |= db.SCHEMA7_TABLES
        add({table: {name for name, _ in columns} for table, columns in db.SCHEMA7_COLUMNS.items()})
    if version < 6:
        add(dict.fromkeys(import_tables, {"applied_hash"}))
    if version < 5:
        added_tables |= import_tables
        add({"household": {"flags_review"}, "ledger": {"payer_defaulted"}})
    original_tables = required.keys() - added_tables
    original_columns = {table: required[table] - added.get(table, set()) for table in original_tables}
    return original_tables, original_columns


def validate_snapshot(conn):
    version = prototype_version(conn)
    if version < 4:
        raise ValueError("더 최신 스키마의 백업이 필요합니다. 스키마 4 이상 백업을 선택해 주세요.")
    filename = conn.execute("PRAGMA database_list").fetchone()["file"]
    required = required_columns()
    tables, columns = snapshot_structure(version, required)
    # Check schema 4 columns after migration, which converts legacy field definitions.
    validate_structure(conn, tables, columns if version >= 5 else {}, "백업")
    validate_integrity(conn, "백업 파일의")
    with TemporaryDirectory(dir=Path(filename).parent if filename else Path.cwd()) as temporary:
        with closing(db.connect(Path(temporary) / "validation.db")) as migrated:
            conn.backup(migrated)
            migrate_snapshot(migrated)
            validate_structure(migrated, required.keys(), required, "백업")
            validate_integrity(migrated, "백업 파일의")
    return version


def migrate_snapshot(conn):
    try:
        db.init(conn)
    except Exception as exc:
        raise ValueError(f"백업 구조를 확인할 수 없습니다. {exc}") from exc


def structural_damage(conn, required_tables, required_columns, label):
    reasons = []
    tables = {row[0] for row in conn.execute("SELECT name FROM sqlite_schema WHERE type = 'table'")}
    missing = required_tables - tables
    if missing:
        reasons.append(f"{label}에 필요한 테이블이 없습니다. {', '.join(sorted(missing))}")
    columns = [f"{table}.{column}" for table, names in sorted(required_columns.items())
               if table in tables
               for column in sorted(names - db.column_names(conn, table))]
    if columns:
        reasons.append(f"{label}에 필요한 열이 없습니다. {', '.join(columns)}")
    return reasons


def validate_structure(conn, required_tables, required_columns, label):
    reasons = structural_damage(conn, required_tables, required_columns, label)
    if reasons:
        raise ValueError(" ".join(reasons))


def integrity_damage(conn, label):
    reasons = []
    try:
        integrity = [row[0] for row in conn.execute("PRAGMA integrity_check")]
        valid = integrity == ["ok"] and not conn.execute("PRAGMA foreign_key_check").fetchone()
    except sqlite3.Error:
        valid = False
    if not valid:
        reasons.append(f"{label} 무결성 검사에 실패했습니다.")
    try:
        valid = auth.verify_audit_chain(conn) is None
    except (sqlite3.Error, KeyError):
        valid = False
    if not valid:
        reasons.append(f"{label} 감사 기록 연결 검사에 실패했습니다.")
    return reasons


def validate_integrity(conn, label):
    reasons = integrity_damage(conn, label)
    if reasons:
        raise ValueError(" ".join(reasons))


def backup_database(database, target):
    if target.exists():
        raise ValueError("백업 경로에 이미 파일이 있습니다.")
    if not database.is_file():
        raise ValueError("자료 파일을 찾을 수 없습니다.")
    db.private_database_files(database)
    target.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=target.parent) as temporary:
        snapshot = Path(temporary) / "snapshot.db"
        with open_readonly(database) as source, closing(db.connect(snapshot)) as copy:
            prototype_version(source)
            source.backup(copy)
            validate_snapshot(copy)
        snapshot.chmod(0o600)
        os.link(snapshot, target)


def authenticated_admin(conn, username, password):
    actor = conn.execute("""
        SELECT id, username, role, display_name, created_at, pw_hash
        FROM app_user WHERE username = ? AND active = 1 AND role = ?
    """, (username, auth.ADMIN)).fetchone()
    if not actor or not isinstance(actor["pw_hash"], str) or not auth.verify_password(password, actor["pw_hash"]):
        raise ValueError("사용 중인 관리자 계정과 비밀번호를 확인해 주세요.")
    return actor


def restore_database(database, backup, actor, password):
    exists = database.exists()
    if exists and not database.is_file():
        raise ValueError("현재 자료 파일의 경로를 확인해 주세요.")
    if not backup.is_file():
        raise ValueError("백업 파일의 경로를 확인해 주세요.")
    if exists and database.samefile(backup):
        raise ValueError("백업과 복원 경로를 다르게 지정해 주세요.")
    db.private_database_files(backup)
    if any(backup.with_name(backup.name + suffix).exists() for suffix in db.DB_SIDECARS):
        raise ValueError("쓰기 보조 파일이 없는 독립 백업 파일을 선택해 주세요.")
    if any(database.with_name(database.name + suffix).exists() for suffix in db.DB_SIDECARS):
        raise ValueError("서버를 종료하고 자료 파일의 쓰기 작업이 끝난 뒤 복원해 주세요.")
    with TemporaryDirectory(dir=database.parent) as temporary:
        snapshot = Path(temporary) / "snapshot.db"
        # WAL mode in the backup header can create sidecars even on read-only open.
        # Validate and migrate a private byte copy, leaving the supplied backup untouched.
        try:
            copyfile(backup, snapshot)
            snapshot.chmod(0o600)
            with snapshot.open("rb") as handle:
                digest = hashlib.file_digest(handle, "sha256").hexdigest()
            with closing(db.connect(snapshot)) as copy:
                copy.execute("PRAGMA journal_mode = DELETE")
                version = validate_snapshot(copy)
                migrate_snapshot(copy)
        except (ValueError, OSError, sqlite3.Error) as exc:
            raise ValueError(f"백업 파일의 복원 검사에 실패했습니다. {exc}") from exc
        if exists:
            restore_over_current(database, snapshot, version, digest, actor, password)
        else:
            with closing(db.connect(snapshot)) as copy:
                recovery_actor = authenticated_admin(copy, actor, password)
                record_restore(copy, recovery_actor, {
                    "recovery": "missing_destination", "backup_sha256": digest,
                    "actor_username": actor, "source_schema_version": version,
                })
            os.link(snapshot, database)


def record_restore(conn, actor, detail):
    with db.atomic(conn):
        conn.execute("DELETE FROM session")
        conn.execute("DELETE FROM login_attempt")
        auth.audit(conn, actor, "maintenance.restore", "database", None, detail)
    validate_integrity(conn, "복원 자료 파일의")


def refuse_newer_destination(conn):
    """A readable newer schema is not damage. Restoring would silently downgrade it."""
    try:
        version = conn.execute("PRAGMA user_version").fetchone()[0]
    except sqlite3.Error:
        return
    if version > db.SCHEMA_VERSION:
        raise ValueError(
            "현재 자료 파일은 더 최신 버전에서 만들어졌습니다. "
            "이 버전으로 복원하면 최신 자료가 사라지므로 복원하지 않았습니다."
        )


def destination_damage(conn):
    reasons = []
    try:
        version = prototype_version(conn)
        if version < 4:
            raise ValueError("스키마가 4보다 낮습니다.")
        tables, columns = snapshot_structure(version, required_columns())
        reasons.extend(structural_damage(conn, tables, columns, "현재 자료 파일"))
    except (ValueError, sqlite3.Error) as exc:
        reasons.append(f"현재 자료 파일의 스키마를 확인할 수 없습니다. {exc}")
    reasons.extend(integrity_damage(conn, "현재 자료 파일의"))
    return reasons


def restore_over_current(database, snapshot, version, digest, username, password):
    db.private_database_files(database)
    if any(database.with_name(database.name + suffix).exists() for suffix in db.DB_SIDECARS):
        raise ValueError("서버를 종료하고 자료 파일의 쓰기 작업이 끝난 뒤 복원해 주세요.")
    with ExitStack() as stack:
        try:
            existing = stack.enter_context(closing(db.connect(database.as_uri() + "?mode=rw", uri=True)))
            stack.enter_context(db.atomic(existing))
            actor = authenticated_admin(existing, username, password)
        except sqlite3.Error as exc:
            if exc.sqlite_errorcode & 0xFF in (sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED):
                raise ValueError("현재 자료 파일을 사용하는 작업이 끝난 뒤 복원해 주세요.") from exc
            raise ValueError(DESTINATION_ADMIN_ERROR) from exc
        refuse_newer_destination(existing)
        reasons = destination_damage(existing)
        copy = stack.enter_context(closing(db.connect(snapshot)))
        try:
            hashes = [row[0] for row in existing.execute("SELECT hash FROM audit_log ORDER BY id")]
        except sqlite3.Error:
            reasons.append("현재 자료 파일의 감사 기록 해시를 읽을 수 없습니다.")
            hashes = None
        backup_hashes = {row[0] for row in copy.execute("SELECT hash FROM audit_log")}
        identity = copy.execute("SELECT id, created_at FROM app_user WHERE username = ?", (username,)).fetchone()
        # The restored copy may predate the restoring administrator's account.
        audit_actor = dict(actor)
        if not identity or identity["created_at"] != actor["created_at"]:
            audit_actor["id"] = None
        else:
            audit_actor["id"] = identity["id"]
        detail = {
            "actor_username": username, "actor_previous_id": actor["id"],
            "backup_sha256": digest, "source_schema_version": version,
            "pre_restore_audit_head": hashes[-1] if hashes else "",
            "pre_restore_audit_count": len(hashes) if hashes is not None else None,
            "audit_rows_missing_from_backup": (sum(value not in backup_hashes for value in hashes)
                                               if hashes is not None else None),
            "destination_damaged": reasons,
        }
        record_restore(copy, audit_actor, detail)
        pre_restore = snapshot.with_name("pre-restore.db")
        copyfile(database, pre_restore)
        pre_restore.chmod(0o600)
        suffix = db.now().strftime("%Y%m%d%H%M%S")
        target = database.with_name(f"{database.name}.pre-restore-{suffix}")
        if os.name == "nt":
            from .windows_restore import install_snapshot

            # Windows SQLite opens do not share deletion. The replacement guard protects the
            # destination after those SQLite connections close and verifies its exact bytes.
            stack.close()
            try:
                install_snapshot(database, snapshot, pre_restore, target)
            except OSError as exc:
                if getattr(exc, "winerror", None) in (32, 33):
                    raise ValueError("현재 자료 파일을 사용하는 작업이 끝난 뒤 복원해 주세요.") from exc
                raise
        else:
            os.link(pre_restore, target)
            os.replace(snapshot, database)
