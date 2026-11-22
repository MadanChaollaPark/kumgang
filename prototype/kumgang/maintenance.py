"""시제품 SQLite 백업과 복원."""

from contextlib import closing
import os
from pathlib import Path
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
    integrity = [row[0] for row in conn.execute("PRAGMA integrity_check")]
    if integrity != ["ok"] or conn.execute("PRAGMA foreign_key_check").fetchone():
        raise ValueError("백업의 무결성 검사에 실패했습니다.")
    if version >= 4 and auth.verify_audit_chain(conn) is not None:
        raise ValueError("백업의 감사 기록 연결 검사에 실패했습니다.")
    return version


def backup_database(database, target):
    if target.exists():
        raise ValueError("백업 경로에 이미 파일이 있습니다.")
    target.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=target.parent) as temporary:
        snapshot = Path(temporary) / "snapshot.db"
        with open_readonly(database) as source, closing(db.connect(snapshot)) as copy:
            prototype_version(source)
            source.backup(copy)
            validate_snapshot(copy)
        snapshot.chmod(0o600)
        os.link(snapshot, target)


def restore_database(database, backup):
    if database == backup:
        raise ValueError("백업과 복원 경로를 다르게 지정해 주세요.")
    if any(database.with_name(database.name + suffix).exists() for suffix in ("-wal", "-shm", "-journal")):
        raise ValueError("서버를 종료하고 자료 파일의 쓰기 작업이 끝난 뒤 복원해 주세요.")
    database.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=database.parent) as temporary:
        snapshot = Path(temporary) / "snapshot.db"
        with open_readonly(backup) as source, closing(db.connect(snapshot)) as copy:
            prototype_version(source)
            source.backup(copy)
            version = validate_snapshot(copy)
            if database.exists():
                with open_readonly(database) as existing:
                    if prototype_version(existing) > version:
                        raise ValueError("더 최신 스키마의 자료 파일에 이전 백업을 복원할 수 없습니다.")
            db.init(copy)
            with db.atomic(copy):
                copy.execute("DELETE FROM session")
                copy.execute("DELETE FROM login_attempt")
                auth.audit(copy, None, "database.restore", "database", None, {"source_schema_version": version})
            validate_snapshot(copy)
        snapshot.chmod(0o600)
        os.replace(snapshot, database)
