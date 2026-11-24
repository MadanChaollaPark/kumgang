"""시제품 SQLite 백업과 복원."""

from contextlib import closing
import hashlib
import os
from pathlib import Path
from shutil import copyfile
from tempfile import TemporaryDirectory

from . import auth, db


def open_readonly(path):
    if not path.is_file():
        raise ValueError("자료 파일을 찾을 수 없습니다.")
    return closing(db.connect(path.as_uri() + "?mode=ro", uri=True))


def prototype_version(conn):
    version = db.check_schema_version(conn)
    meta = conn.execute("SELECT 1 FROM sqlite_schema WHERE type = 'table' AND name = 'app_meta'").fetchone()
    if not meta or not conn.execute("SELECT 1 FROM app_meta WHERE key = 'demo_seed'").fetchone():
        raise ValueError("연화 사찰 사무실에서 만든 자료 파일을 선택해 주세요.")
    return version


def validate_snapshot(conn):
    version = prototype_version(conn)
    filename = conn.execute("PRAGMA database_list").fetchone()["file"]
    with closing(db.connect(":memory:")) as reference:
        db.init(reference)
        required = {table: db.column_names(reference, table) for table in db.REQUIRED_TABLES}
    import_tables = {"import_match", "import_member_match"}
    original_tables = required.keys() - (import_tables if version < 5 else set())
    original_columns = {}
    if version >= 5:
        original_columns = {table: names - ({"applied_hash"} if version == 5 and table in import_tables else set())
                            for table, names in required.items()}
    validate_structure(conn, original_tables, original_columns)
    validate_integrity(conn)
    with TemporaryDirectory(dir=Path(filename).parent if filename else Path.cwd()) as temporary:
        with closing(db.connect(Path(temporary) / "validation.db")) as migrated:
            conn.backup(migrated)
            migrate_snapshot(migrated)
            validate_structure(migrated, required.keys(), required)
            validate_integrity(migrated)
    return version


def migrate_snapshot(conn):
    try:
        db.init(conn)
    except Exception as exc:
        raise ValueError(f"백업 구조를 확인할 수 없습니다. {exc}") from exc


def validate_structure(conn, required_tables, required_columns):
    tables = {row[0] for row in conn.execute("SELECT name FROM sqlite_schema WHERE type = 'table'")}
    missing = required_tables - tables
    if missing:
        raise ValueError(f"백업에 필요한 테이블이 없습니다. {', '.join(sorted(missing))}")
    columns = [f"{table}.{column}" for table, names in sorted(required_columns.items())
               for column in sorted(names - db.column_names(conn, table))]
    if columns:
        raise ValueError(f"백업에 필요한 열이 없습니다. {', '.join(columns)}")


def validate_integrity(conn):
    integrity = [row[0] for row in conn.execute("PRAGMA integrity_check")]
    if integrity != ["ok"] or conn.execute("PRAGMA foreign_key_check").fetchone():
        raise ValueError("백업의 무결성 검사에 실패했습니다.")
    if auth.verify_audit_chain(conn) is not None:
        raise ValueError("백업의 감사 기록 연결 검사에 실패했습니다.")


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
    exists = conn.execute("SELECT 1 FROM sqlite_schema WHERE type = 'table' AND name = 'app_user'").fetchone()
    actor = (conn.execute("SELECT * FROM app_user WHERE username = ? AND active = 1 AND role = ?",
                          (username, auth.ADMIN)).fetchone() if exists else None)
    if not actor or not auth.verify_password(password, actor["pw_hash"]):
        raise ValueError("사용 중인 관리자 계정과 비밀번호를 확인해 주세요.")
    return actor


def restore_database(database, backup, actor, password):
    exists = database.exists()
    if (exists and not database.is_file()) or not backup.is_file():
        raise ValueError("현재 자료 파일과 백업 파일을 확인해 주세요.")
    if exists and database.samefile(backup):
        raise ValueError("백업과 복원 경로를 다르게 지정해 주세요.")
    db.private_database_files(backup)
    if any(backup.with_name(backup.name + suffix).exists() for suffix in db.DB_SIDECARS):
        raise ValueError("쓰기 보조 파일이 없는 독립 백업 파일을 선택해 주세요.")
    if any(database.with_name(database.name + suffix).exists() for suffix in db.DB_SIDECARS):
        raise ValueError("서버를 종료하고 자료 파일의 쓰기 작업이 끝난 뒤 복원해 주세요.")
    with TemporaryDirectory(dir=database.parent) as temporary:
        snapshot = Path(temporary) / "snapshot.db"
        with open_readonly(backup) as source, closing(db.connect(snapshot)) as copy:
            source.execute("BEGIN")
            prototype_version(source)
            with backup.open("rb") as handle:
                digest = hashlib.file_digest(handle, "sha256").hexdigest()
            source.backup(copy)
            version = validate_snapshot(copy)
            migrate_snapshot(copy)
            snapshot.chmod(0o600)
            if exists:
                restore_over_current(database, snapshot, copy, version, digest, actor, password)
            else:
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
    validate_integrity(conn)


def restore_over_current(database, snapshot, copy, version, digest, username, password):
    db.private_database_files(database)
    if any(database.with_name(database.name + suffix).exists() for suffix in db.DB_SIDECARS):
        raise ValueError("서버를 종료하고 자료 파일의 쓰기 작업이 끝난 뒤 복원해 주세요.")
    with closing(db.connect(database.as_uri() + "?mode=rw", uri=True)) as existing, db.atomic(existing):
        actor = authenticated_admin(existing, username, password)
        with open_readonly(database) as read_view:
            destination_version = validate_snapshot(read_view)
        if version < 4 and destination_version > version:
            raise ValueError("더 최신 스키마의 자료 파일에 이전 백업을 복원할 수 없습니다.")
        hashes = [row[0] for row in existing.execute("SELECT hash FROM audit_log ORDER BY id")]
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
            "pre_restore_audit_count": len(hashes),
            "audit_rows_missing_from_backup": sum(value not in backup_hashes for value in hashes),
        }
        record_restore(copy, audit_actor, detail)
        pre_restore = snapshot.with_name("pre-restore.db")
        copyfile(database, pre_restore)
        pre_restore.chmod(0o600)
        suffix = db.now().strftime("%Y%m%d%H%M%S")
        target = database.with_name(f"{database.name}.pre-restore-{suffix}")
        os.link(pre_restore, target)
        os.replace(snapshot, database)
