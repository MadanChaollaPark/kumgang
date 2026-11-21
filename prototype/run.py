"""연화 사찰 사무실 로컬 서버 실행."""

import argparse
from contextlib import closing
from pathlib import Path
import sqlite3

from kumgang import db, seed, web


DEFAULT_DB = Path(__file__).resolve().parent / "data" / "kumgang.db"


def prepare_database(path, reset=False):
    path.parent.mkdir(parents=True, exist_ok=True)
    if reset and path.exists():
        with closing(db.connect(path)) as conn:
            schema = conn.execute("""
                SELECT 1 FROM sqlite_schema WHERE type = 'table' AND name = 'app_meta'
            """).fetchone()
            if not schema:
                raise ValueError("시제품이 생성한 자료 파일에만 --reset을 사용할 수 있습니다.")
            marker = conn.execute("SELECT 1 FROM app_meta WHERE key = 'demo_seed'").fetchone()
            if not marker:
                raise ValueError("시제품 초기 자료를 확인할 수 없습니다.")
        path.unlink()
    with closing(db.connect(path)) as conn:
        db.init(conn)
        seed.seed(conn)


def main():
    parser = argparse.ArgumentParser(description="연화 사찰 사무실 시제품")
    parser.add_argument("--port", type=int, default=8765, help="로컬 포트 (기본값 8765)")
    parser.add_argument("--db", type=Path, default=DEFAULT_DB, help="자료 파일 경로")
    parser.add_argument("--reset", action="store_true", help="시제품 자료를 초기 예시로 되돌립니다.")
    args = parser.parse_args()
    if not 0 <= args.port <= 65535:
        parser.error("포트는 0~65535여야 합니다.")
    path = args.db.expanduser().resolve()
    try:
        with web.make_server(path, args.port) as server:
            prepare_database(path, args.reset)
            print(f"연화 사찰 사무실 http://127.0.0.1:{server.server_port}", flush=True)
            try:
                server.serve_forever()
            except KeyboardInterrupt:
                pass
    except (OSError, sqlite3.Error, ValueError) as exc:
        parser.exit(1, f"서버를 시작하지 못했습니다. {exc}\n")


if __name__ == "__main__":
    main()
