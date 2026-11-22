"""연화 사찰 사무실 로컬 서버 실행."""

import argparse
from contextlib import closing
from getpass import getpass
import os
from pathlib import Path
import secrets
import sqlite3

from kumgang import auth, db, maintenance, seed, web


DEFAULT_DB = Path(__file__).resolve().parent / "data" / "kumgang.db"


def prepare_database(path, reset=False):
    path.parent.mkdir(parents=True, exist_ok=True)
    if reset and path.exists():
        with closing(db.connect(path)) as conn:
            db.check_schema_version(conn)
            schema = conn.execute("""
                SELECT 1 FROM sqlite_schema WHERE type = 'table' AND name = 'app_meta'
            """).fetchone()
            if not schema:
                raise ValueError("시제품이 생성한 자료 파일에만 --reset을 사용할 수 있습니다.")
            marker = conn.execute("SELECT 1 FROM app_meta WHERE key = 'demo_seed'").fetchone()
            if not marker:
                raise ValueError("시제품 초기 자료를 확인할 수 없습니다.")
        path.unlink()
    try:
        descriptor = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    except FileExistsError:
        pass
    else:
        os.close(descriptor)
    with closing(db.connect(path)) as conn:
        db.init(conn)
        with db.atomic(conn):
            needs_admin = conn.execute("SELECT 1 FROM app_user LIMIT 1").fetchone() is None
            configured = os.environ.get("KUMGANG_ADMIN_PASSWORD")
            if needs_admin:
                password = configured if configured is not None else secrets.token_urlsafe(12)
                auth.create_user(conn, "admin", "최초 관리자", auth.ADMIN, password)
            seed.seed(conn)
        if needs_admin and configured is None:
            print(f"최초 관리자 비밀번호: {password}", flush=True)


def main():
    parser = argparse.ArgumentParser(description="연화 사찰 사무실 시제품")
    parser.add_argument("--port", type=int, default=8765, help="로컬 포트 (기본값 8765)")
    parser.add_argument("--db", type=Path, default=DEFAULT_DB, help="자료 파일 경로")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--reset", action="store_true", help="시제품 자료를 초기 예시로 되돌립니다.")
    mode.add_argument("--add-user", metavar="NAME", help="로컬 계정을 추가하고 종료합니다.")
    mode.add_argument("--backup", type=Path, metavar="PATH", help="검사한 백업 파일을 만들고 종료합니다.")
    mode.add_argument("--restore", type=Path, metavar="PATH", help="백업을 검사하고 자료 파일에 복원합니다.")
    parser.add_argument("--role", choices=auth.ROLES, help="추가할 계정 역할 (기본값 종무원)")
    args = parser.parse_args()
    if not 0 <= args.port <= 65535:
        parser.error("포트는 0~65535여야 합니다.")
    if args.role and not args.add_user:
        parser.error("--role에는 --add-user가 필요합니다.")
    path = args.db.expanduser().resolve()
    try:
        if args.backup:
            maintenance.backup_database(path, args.backup.expanduser().resolve())
            print("백업을 저장했습니다.")
            return
        if args.restore:
            maintenance.restore_database(path, args.restore.expanduser().resolve())
            print("백업을 복원했습니다.")
            return
        if args.add_user:
            password = os.environ.get("KUMGANG_NEW_PASSWORD")
            if password is None:
                password = getpass("새 계정 비밀번호: ")
            prepare_database(path)
            with closing(db.connect(path)) as conn:
                auth.create_user(conn, args.add_user, args.add_user, args.role or auth.CLERK, password)
            print("계정을 추가했습니다.")
            return
        with web.make_server(path, args.port) as server:
            prepare_database(path, args.reset)
            print(f"연화 사찰 사무실 http://127.0.0.1:{server.server_port}", flush=True)
            try:
                server.serve_forever()
            except KeyboardInterrupt:
                pass
    except (EOFError, OSError, sqlite3.Error, ValueError) as exc:
        parser.exit(1, f"실행하지 못했습니다. {exc}\n")


if __name__ == "__main__":
    main()
