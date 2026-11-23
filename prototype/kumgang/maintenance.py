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
    tables = {row[0] for row in conn.execute("SELECT name FROM sqlite_schema WHERE type = 'table'")}
    missing = db.REQUIRED_TABLES - tables
    if missing:
        raise ValueError(f"백업에 필요한 테이블이 없습니다. {', '.join(sorted(missing))}")
    integrity = [row[0] for row in conn.execute("PRAGMA integrity_check")]
    if integrity != ["ok"] or conn.execute("PRAGMA foreign_key_check").fetchone():
        raise ValueError("백업의 무결성 검사에 실패했습니다.")
    if auth.verify_audit_chain(conn) is not None:
        raise ValueError("백업의 감사 기록 연결 검사에 실패했습니다.")
    return version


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
    if not database.is_file() or not backup.is_file():
        raise ValueError("현재 자료 파일과 백업 파일을 확인해 주세요.")
    if database.samefile(backup):
        raise ValueError("백업과 복원 경로를 다르게 지정해 주세요.")
    db.private_database_files(backup)
    if any(backup.with_name(backup.name + suffix).exists() for suffix in db.DB_SIDECARS):
        raise ValueError("쓰기 보조 파일이 없는 독립 백업 파일을 선택해 주세요.")
    with TemporaryDirectory(dir=database.parent) as temporary:
        snapshot = Path(temporary) / "snapshot.db"
        with open_readonly(backup) as source, closing(db.connect(snapshot)) as copy:
            source.execute("BEGIN")
            prototype_version(source)
            with backup.open("rb") as handle:
                digest = hashlib.file_digest(handle, "sha256").hexdigest()
            source.backup(copy)
            version = validate_snapshot(copy)
            db.init(copy)
            snapshot.chmod(0o600)
            restore_over_current(database, snapshot, copy, version, digest, actor, password)


def restore_over_current(database, snapshot, copy, version, digest, username, password):
    db.private_database_files(database)
    if any(database.with_name(database.name + suffix).exists() for suffix in db.DB_SIDECARS):
        raise ValueError("서버를 종료하고 자료 파일의 쓰기 작업이 끝난 뒤 복원해 주세요.")
    with closing(db.connect(database)) as existing, db.atomic(existing):
        actor = authenticated_admin(existing, username, password)
        if validate_snapshot(existing) > version:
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
        with db.atomic(copy):
            copy.execute("DELETE FROM session")
            copy.execute("DELETE FROM login_attempt")
            auth.audit(copy, audit_actor, "maintenance.restore", "database", None, detail)
        validate_snapshot(copy)
        pre_restore = snapshot.with_name("pre-restore.db")
        copyfile(database, pre_restore)
        pre_restore.chmod(0o600)
        suffix = db.now().strftime("%Y%m%d%H%M%S")
        target = database.with_name(f"{database.name}.pre-restore-{suffix}")
        os.link(pre_restore, target)
        os.replace(snapshot, database)
