"""가상 대량 자료에서 실제 로컬 HTTP 핸들러를 계측한다."""

import argparse
from contextlib import closing
from datetime import datetime
from math import ceil
import json
import os
from pathlib import Path
import random
import secrets
from statistics import median
import sys
from time import perf_counter
from types import SimpleNamespace
from unittest.mock import patch
from urllib.parse import urlencode

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tests"))
from test_web import BufferedHTTPConnection, auth, db, seed, svc, web
from kumgang import transfer


STAMP = datetime(2026, 11, 22, 12, tzinfo=db.KST)
DAY = STAMP.date().isoformat()
THRESHOLDS_MS = {"search": 300, "intake": 300, "monthly_report": 1000, "members_xlsx": 5000}


def seed_benchmark(path, target, random_seed):
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    os.close(descriptor)
    rng = random.Random(random_seed)
    password = secrets.token_urlsafe(16)
    with closing(db.connect(path)) as conn:
        db.init(conn)
        seed.seed(conn, today=STAMP.date())
        with db.atomic(conn):
            auth.create_user(conn, "bench", "가상 계측 관리자", auth.ADMIN, password)
            seed_event = svc.save_event(conn, year=2026, category="일반행사", name="가상 정기기도", amount=60_000)
            intake_event = svc.save_event(conn, year=2026, category="일반행사", name="가상 접수 계측", amount=40_000)
            accounts = dict(conn.execute("SELECT name, id FROM account WHERE level = '목'"))
            remaining = target - conn.execute("SELECT COUNT(*) FROM member").fetchone()[0]
            households = []
            while remaining:
                serial = len(households) + 1
                family_size = min(remaining, 2 + serial % 2)
                prefix = rng.choice(seed.SURNAMES) + rng.choice(seed.HEAD_NAMES)
                name = f"{prefix} 가상{serial:05d}"
                mobile = f"010-0000-{serial % 10000:04d}"
                road = f"가상시 계측로 {serial:05d}번지"
                household = svc.create_household(conn, name, created_on=DAY, mobile=mobile,
                                                 zipcode=f"{serial % 100000:05d}", road_addr=road)
                record = svc.get_household(conn, household)
                head = record["head_member_id"]
                households.append((household, record["chukwon_no"], head, name, mobile, road))
                for order in range(2, family_size + 1):
                    svc.save_member(conn, household, name=prefix + f"가상가족{order}-{serial:05d}",
                                    relation="배우자" if order == 2 else "자녀", birth_y=rng.randint(1970, 2015),
                                    birth_m=rng.randint(1, 12), birth_d=rng.randint(1, 28))
                if serial % 3 == 0:
                    svc.save_spirit(conn, household, name=f"{prefix} 가상영가{serial:05d}", bokwi_member_id=head,
                                    relation_to_bokwi="부친", death_date="2012-11-01")
                activity_day = f"2026-11-{1 + serial % 8:02d}"
                if serial % 2 == 0:
                    svc.create_registration(conn, seed_event, household, member_ids=[head], created_on=activity_day,
                                            initial_amount=30_000)
                svc.add_ledger(conn, tx_date=activity_day, direction="수입", amount=rng.randint(1, 40) * 1000,
                               account_id=accounts["시주금"], household_id=household, payer_name=name, memo="가상 시주")
                if serial % 5 == 0:
                    svc.add_ledger(conn, tx_date=activity_day, direction="지출", amount=rng.randint(1, 20) * 1000,
                                   account_id=accounts["사무용품비"], household_id=household, memo="가상 지출")
                remaining -= family_size
        measured_tables = ("household", "member", "spirit", "registration", "payment", "ledger")
        counts = {name: conn.execute(f"SELECT COUNT(*) FROM {name}").fetchone()[0] for name in measured_tables}
        token = auth.sign_in(conn, "bench", password)
        if not token:
            raise RuntimeError("계측 계정 로그인 실패")
    return households, counts, intake_event, token


def request(app, token, path, fields=None):
    headers = {"Cookie": f"{auth.COOKIE_NAME}={token}"}
    with closing(BufferedHTTPConnection(app)) as client:
        started = perf_counter()
        if fields is None:
            client.request("GET", path, headers=headers)
        else:
            client.request("POST", path, urlencode(fields, doseq=True).encode(),
                           {**headers, "Content-Type": "application/x-www-form-urlencoded"})
        response = client.getresponse()
        body = response.read()
        elapsed = (perf_counter() - started) * 1_000
    return elapsed, response.status, dict(response.getheaders()), body


def summary(times):
    p95 = sorted(times)[ceil(len(times) * 0.95) - 1]
    return {"samples": len(times), "median_ms": round(median(times), 2), "p95_ms": round(p95, 2),
            "max_ms": round(max(times), 2)}


def verify(condition, action):
    if not condition:
        raise RuntimeError(f"계측 응답 검증 실패 ({action})")


def benchmark(path, target, random_seed):
    seed_started = perf_counter()
    households, counts, event, token = seed_benchmark(path, target, random_seed)
    seed_seconds = round(perf_counter() - seed_started, 2)
    app = SimpleNamespace(db_path=path, server_port=8765)
    results = {}
    rng = random.Random(random_seed)
    search_times = []
    for index, choice in enumerate(rng.choices(households, k=100)):
        _, number, _, name, mobile, road = choice
        field, value = (("성명", name), ("축원번호", number), ("전화", mobile), ("주소", road))[index % 4]
        path_query = "/chukwon?" + urlencode({"q": value, "field": field})
        elapsed, status, _, body = request(app, token, path_query)
        verify(status == 200 and name.encode() in body, f"축원 조회 {index + 1}")
        search_times.append(elapsed)
    results["search"] = summary(search_times)

    intake_times = []
    chosen = rng.sample(households, 50)
    for household, _, member, _, _, _ in chosen:
        elapsed, status, headers, _ = request(app, token, "/intake", {
            "event": event, "household": household, "member_ids": [member],
            "initial_amount": 10_000, "method": "현금", "worker": "가상 계측",
        })
        verify(status == 303 and headers["Location"].endswith("notice=registered"), f"행사 접수 {household}")
        intake_times.append(elapsed)
    results["intake"] = summary(intake_times)
    with closing(db.connect(path)) as conn:
        saved = conn.execute("""
            SELECT COUNT(*), SUM(l.amount) FROM registration r
            JOIN payment p ON p.registration_id = r.id JOIN ledger l ON l.id = p.ledger_id
            WHERE r.event_id = ?
        """, (event,)).fetchone()
        verify(tuple(saved) == (50, 500_000), "접수·수납 원장 연결")
        totals = svc.totals(svc.ledger_rows(conn, "2026-11-01", "2026-11-30"))
    elapsed, status, _, body = request(app, token, f"/ledger/report?period=%EC%9B%94&date={DAY}")
    verify(status == 200 and all(web.money(totals[key]).encode() in body
                                for key in ("income", "expense", "net")), "월간 합계")
    results["monthly_report"] = summary([elapsed])

    elapsed, status, headers, body = request(app, token, "/export/members.xlsx")
    verify(status == 200 and headers["Content-Type"] == transfer.XLSX_TYPE, "Excel 파일")
    worksheet = transfer.read_xlsx(body)
    verify(len(worksheet) == counts["member"] + 1 and worksheet[0] == list(transfer.MEMBER_HEADERS), "Excel 자료 건수")
    results["members_xlsx"] = summary([elapsed])
    return {"seed": random_seed, "seed_seconds": seed_seconds, "linked_counts_before_intake": counts,
            "results": results, "thresholds_ms": THRESHOLDS_MS,
            "within_thresholds": all(row["p95_ms"] <= THRESHOLDS_MS[key] for key, row in results.items())}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--members", type=int, required=True, help="가상 가족 수 (200~50,000)")
    parser.add_argument("--seed", type=int, required=True, help="재현용 난수 시드")
    parser.add_argument("--db", type=Path, required=True, help="새 계측 자료 파일")
    args = parser.parse_args()
    if not 200 <= args.members <= transfer.MAX_ROWS:
        parser.error("가족 수는 200~50,000이어야 합니다.")
    try:
        with patch.object(db, "now", return_value=STAMP):
            result = benchmark(args.db, args.members, args.seed)
    except (OSError, RuntimeError, ValueError) as exc:
        parser.exit(1, f"계측을 마치지 못했습니다. {exc}\n")
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return int(not result["within_thresholds"])


if __name__ == "__main__":
    raise SystemExit(main())
