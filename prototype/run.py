"""연화 사찰 사무실 로컬 서버 실행."""

import argparse
from contextlib import closing
from getpass import getpass
import json
import os
from pathlib import Path
import secrets
import sqlite3
from tempfile import mkstemp
import webbrowser

from kumgang import auth, db, maintenance, memorial_archive, seed, transfer, web


DEFAULT_DB = Path(__file__).resolve().parent / "data" / "kumgang.db"


def prepare_database(path, reset=False, *, new_user=None, actor_name=None, live=False):
    path.parent.mkdir(parents=True, exist_ok=True)
    configured = os.environ.get("KUMGANG_ADMIN_PASSWORD")
    workspace_mode = existing_workspace_mode(path)
    if live and path.exists() and workspace_mode != "live":
        raise ValueError("새 --db 경로 또는 기존 사찰 자료 파일을 선택해 주세요.")
    if reset and (live or workspace_mode == "live"):
        raise ValueError("사찰 자료는 초기화할 수 없습니다. 백업 및 복원 기능을 사용해 주세요.")
    if reset:
        if configured is not None:
            auth.validate_password(configured)
        if path.exists():
            db.private_database_files(path)
            with maintenance.open_readonly(path.resolve()) as conn:
                maintenance.prototype_version(conn)
            if any(path.with_name(path.name + suffix).exists() for suffix in db.DB_SIDECARS):
                raise ValueError("서버를 종료하고 자료 파일의 쓰기 작업이 끝난 뒤 초기화해 주세요.")
        descriptor, name = mkstemp(prefix=".reset-", suffix=".db", dir=path.parent)
        os.close(descriptor)
        candidate = Path(name)
        try:
            password = initialize_database(candidate, configured)
            os.replace(candidate, path)
        finally:
            candidate.unlink(missing_ok=True)
    else:
        password = initialize_database(path, configured, new_user=new_user, actor_name=actor_name, live=live)
    if password is not None and configured is None:
        print(f"최초 관리자 비밀번호: {password}", flush=True)


def existing_workspace_mode(path):
    if not path.is_file():
        return None
    with maintenance.open_readonly(path.resolve()) as conn:
        db.check_schema_version(conn)
        if not conn.execute("SELECT 1 FROM sqlite_schema WHERE name = 'app_meta'").fetchone():
            return None
        keys = {row[0] for row in conn.execute(
            "SELECT key FROM app_meta WHERE key IN ('live_workspace', 'demo_seed')")}
        if "live_workspace" in keys:
            return "live"
        return "demo" if "demo_seed" in keys else None


def initialize_database(path, configured, *, new_user=None, actor_name=None, live=False):
    secret = None
    try:
        descriptor = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    except FileExistsError:
        if live and existing_workspace_mode(path) != "live":
            raise ValueError("새 --db 경로 또는 기존 사찰 자료 파일을 선택해 주세요.")
        db.private_database_files(path)
        if new_user:
            # Authenticate before db.init so a refused account change leaves the file untouched.
            secret = preauthorize_account_change(path, actor_name)
    else:
        os.close(descriptor)
    with closing(db.connect(path)) as conn:
        db.init(conn)
        with db.atomic(conn):
            needs_admin = conn.execute("SELECT 1 FROM app_user LIMIT 1").fetchone() is None
            actor = None
            if new_user and not needs_admin:
                if not actor_name:
                    raise ValueError("기존 자료에서 계정을 추가하려면 --actor 관리자아이디가 필요합니다.")
                actor = maintenance.authenticated_admin(
                    conn, actor_name, secret if secret is not None else actor_password())
            if needs_admin:
                password = configured if configured is not None else secrets.token_urlsafe(12)
                auth.create_user(conn, "admin", "최초 관리자", auth.ADMIN, password)
            if new_user:
                username, role = new_user
                new_password = os.environ.get("KUMGANG_NEW_PASSWORD")
                if new_password is None:
                    new_password = getpass("새 계정 비밀번호: ")
                auth.create_user(conn, username, username, role, new_password, actor=actor)
            if live:
                conn.execute("INSERT OR IGNORE INTO app_meta (key, value) VALUES ('live_workspace', '1')")
            if conn.execute("SELECT 1 FROM app_meta WHERE key = 'live_workspace'").fetchone():
                if not conn.execute("SELECT 1 FROM account LIMIT 1").fetchone():
                    seed.seed_accounts(conn)
            else:
                seed.seed(conn)
        return password if needs_admin else None


def preauthorize_account_change(path, actor_name):
    """Check the acting administrator on a read-only connection. Returns the password or None."""
    try:
        with maintenance.open_readonly(path.resolve()) as conn:
            db.check_schema_version(conn)
            has_users = conn.execute(
                "SELECT 1 FROM sqlite_schema WHERE type = 'table' AND name = 'app_user'").fetchone()
            if not has_users or conn.execute("SELECT 1 FROM app_user LIMIT 1").fetchone() is None:
                return None
            if not actor_name:
                raise ValueError("기존 자료에서 계정을 추가하려면 --actor 관리자아이디가 필요합니다.")
            secret = actor_password()
            maintenance.authenticated_admin(conn, actor_name, secret)
            return secret
    except sqlite3.Error as exc:
        raise ValueError("자료 파일에서 관리자를 확인할 수 없습니다.") from exc


def actor_password():
    configured = os.environ.get("KUMGANG_ACTOR_PASSWORD")
    return configured if configured is not None else getpass("작업 관리자 비밀번호: ")


def save_exit_backup(database, directory):
    directory.mkdir(parents=True, exist_ok=True)
    stamp = db.now().strftime("%Y%m%d-%H%M%S")
    target = directory / f"kumgang-{stamp}-{secrets.token_hex(4)}.db"
    maintenance.backup_database(database, target)
    return target


def run_import(database, filename, *, username, password, choices, commit=False, token="", memorial=False):
    if not database.is_file():
        raise ValueError("먼저 사무실 자료 파일을 초기화해 주세요.")
    db.private_database_files(database)
    with filename.open("rb") as upload:
        source = upload.read(transfer.MAX_FILE + 1)
    connection = closing(db.connect(database)) if commit else maintenance.open_readonly(database)
    with connection as conn:
        if maintenance.prototype_version(conn) != db.SCHEMA_VERSION:
            raise ValueError("먼저 --check로 자료 파일을 현행 버전으로 바꿔 주세요.")
        if commit:
            with db.atomic(conn):
                actor = maintenance.authenticated_admin(conn, username, password)
                if memorial:
                    return memorial_archive.save_import(conn, filename.name, source, actor, token)
                return transfer.commit_import(conn, filename.name, source, choices, actor, token)
        actor = maintenance.authenticated_admin(conn, username, password)
        if memorial:
            _, summary, review_token = memorial_archive.pending_import(conn, filename.name, source, actor)
            return summary | {"review_token": review_token}
        review = transfer.dry_run(conn, filename.name, source, choices)
        return {
            "sha256": review.digest, "counts": review.counts, "rows": review.results,
            "choices": {str(group.number): [[row["id"], row["chukwon_no"]] for row in group.candidates]
                        for group in review.groups if group.candidates},
            "family_choices": {f"family_{number}": candidate for group in review.groups
                               for number, candidate in group.family_candidates.items()},
            "review_token": transfer.review_token(conn, review, choices, actor) if review.ready else None,
        }


def main():
    parser = argparse.ArgumentParser(description="연화 사찰 사무실 시제품")
    parser.add_argument("--port", type=int, default=8765, help="로컬 포트 (기본값 8765)")
    parser.add_argument("--db", type=Path, default=DEFAULT_DB, help="자료 파일 경로")
    parser.add_argument("--live", action="store_true", help="새 사찰 자료에 가상 예시를 넣지 않습니다.")
    parser.add_argument("--open-browser", action="store_true", help="준비한 업무 화면을 기본 브라우저에서 엽니다.")
    parser.add_argument("--backup-on-exit", type=Path, metavar="DIR", help="정상 종료 시 백업을 저장할 폴더")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--reset", action="store_true", help="시제품 자료를 초기 예시로 되돌립니다.")
    mode.add_argument("--add-user", metavar="NAME", help="로컬 계정을 추가하고 종료합니다.")
    mode.add_argument("--backup", type=Path, metavar="PATH", help="검사한 백업 파일을 만들고 종료합니다.")
    mode.add_argument("--restore", type=Path, metavar="PATH", help="백업을 검사하고 자료 파일에 복원합니다.")
    mode.add_argument("--import", dest="import_path", type=Path, metavar="PATH", help="신도 CSV/XLSX를 검토합니다.")
    mode.add_argument("--archive-records", "--archive-memorial", dest="archive_memorial", type=Path,
                      metavar="FILE", help="위패·등 접수 대장 사본을 검토합니다.")
    parser.add_argument("--check", action="store_true", help="자료 파일을 준비하고 서버 없이 종료합니다.")
    parser.add_argument("--role", choices=auth.ROLES, help="추가할 계정 역할 (기본값 종무원)")
    parser.add_argument("--actor", help="복원, 가져오기 또는 계정 추가를 수행할 관리자 아이디")
    parser.add_argument("--commit", action="store_true", help="검토한 가져오기를 확정합니다.")
    parser.add_argument("--review-token", default="", help="가져오기 검토에서 받은 확인값")
    parser.add_argument("--choice", action="append", default=[],
                        help="가져오기 검토 선택 (행번호 또는 family_행번호에 new, skip, 기존 식별번호)")
    args = parser.parse_args()
    import_path = args.import_path or args.archive_memorial
    if not 0 <= args.port <= 65535:
        parser.error("포트는 0~65535여야 합니다.")
    if args.role and not args.add_user:
        parser.error("--role에는 --add-user가 필요합니다.")
    if (args.restore or import_path) and not args.actor:
        parser.error("복원 및 가져오기에는 --actor 관리자아이디가 필요합니다.")
    if args.actor and not (args.restore or import_path or args.add_user):
        parser.error("--actor에는 --restore, --import, --archive-memorial 또는 --add-user가 필요합니다.")
    if (args.commit or args.review_token) and not import_path:
        parser.error("확정에는 --import 또는 --archive-memorial이 필요합니다.")
    if args.choice and not args.import_path:
        parser.error("검토 선택에는 --import가 필요합니다.")
    if args.archive_memorial and args.archive_memorial.suffix.lower() not in memorial_archive.ARCHIVE_EXTENSIONS:
        parser.error("--archive-records에는 XLSX, XLS 또는 XLT 사본을 선택해 주세요.")
    if bool(args.review_token) != args.commit:
        parser.error("--commit과 --review-token을 함께 입력해 주세요.")
    if args.check and any((args.backup, args.restore, args.add_user, import_path)):
        parser.error("--check는 초기화에서 사용할 수 있습니다.")
    maintenance_mode = any((args.check, args.backup, args.restore, args.add_user, import_path))
    if args.backup_on_exit and maintenance_mode:
        parser.error("--backup-on-exit는 서버 실행에서 사용할 수 있습니다.")
    if args.open_browser and maintenance_mode:
        parser.error("--open-browser는 서버 실행에서 사용할 수 있습니다.")
    path = args.db.expanduser().resolve()
    if args.live and path == DEFAULT_DB:
        parser.error("--live에는 시연 자료와 별도의 --db 경로가 필요합니다.")
    if args.live and any((args.backup, args.restore, import_path)):
        parser.error("--live는 초기화 또는 실행에서 사용할 수 있습니다.")
    try:
        if args.backup:
            maintenance.backup_database(path, args.backup.expanduser().resolve())
            print("백업을 저장했습니다.")
            return
        if args.restore:
            maintenance.restore_database(path, args.restore.expanduser().resolve(), args.actor, actor_password())
            print("백업을 복원했습니다.")
            return
        if import_path:
            result = run_import(path, import_path.expanduser().resolve(), username=args.actor,
                                password=actor_password(), choices=transfer.cli_choices(args.choice),
                                commit=args.commit, token=args.review_token, memorial=bool(args.archive_memorial))
            print(json.dumps(result, ensure_ascii=False, indent=2))
            return
        if args.add_user:
            prepare_database(path, new_user=(args.add_user, args.role or auth.CLERK), actor_name=args.actor,
                             live=args.live)
            print("계정을 추가했습니다.")
            return
        if args.check:
            prepare_database(path, args.reset, live=args.live)
            print("자료 파일이 준비되었습니다.")
            return
        with web.make_server(path, args.port) as server:
            prepare_database(path, args.reset, live=args.live)
            local_url = f"http://127.0.0.1:{server.server_port}"
            print(f"연화 사찰 사무실 {local_url}", flush=True)
            if args.open_browser:
                try:
                    webbrowser.open_new_tab(local_url)
                except webbrowser.Error:
                    pass
            try:
                server.serve_forever()
            except KeyboardInterrupt:
                pass
        if args.backup_on_exit:
            saved = save_exit_backup(path, args.backup_on_exit.expanduser().resolve())
            print(f"종료 백업 저장: {saved}", flush=True)
    except (EOFError, OSError, sqlite3.Error, ValueError) as exc:
        parser.exit(1, f"실행하지 못했습니다. {exc}\n")


if __name__ == "__main__":
    main()
