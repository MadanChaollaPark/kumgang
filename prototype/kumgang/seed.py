"""개인정보 없이 업무 흐름을 재현하는 초기 자료."""

from datetime import date, timedelta
import random

from . import db
from . import services as svc

ACCOUNT_TREE = {
    "수입": {
        "보시금": {"시주금": ("시주금",), "불전": ("불전금",)},
        "행사수입": {"행사 동참금": ("기도", "인등", "연등", "영가", "불사")},
    },
    "지출": {
        "운영비": {
            "일반운영비": ("공과금", "사무용품비", "경조사비"),
            "공양비": ("식재료비", "공양 준비비"),
        },
        "시설비": {"유지보수비": ("시설 수선비",)},
    },
}

EVENTS = (
    ("정기 관음기도", 50_000, 0, ""),
    ("대웅전 인등", 100_000, 108, "대웅전"),
    ("연꽃마당 연등", 60_000, 100, "연꽃마당"),
    ("추모 영가등", 40_000, 36, "지장전"),
    ("마당 보수 불사", 200_000, 0, ""),
)

SURNAMES = "김 박 이 최 정 한 오 배 강 윤 문 신 서 조 권 임 장 송 노 남 고 하 안 유 진".split()
HEAD_NAMES = """
하늘 서연 소담 은호 채운 다희 현솔 윤서 새봄 지후 온유 은결 보라 새별
수빈 다인 미소 은재 도담 지율 선우 여울 가온 초아 한결
""".split()
FAMILY_NAMES = "은솔 하람 봄이 지우 유나 담희 보겸 해나 지안 여름 다은 서온".split()


def seed_accounts(conn):
    leaves = {}
    for direction, roots in ACCOUNT_TREE.items():
        for root, middle_accounts in roots.items():
            root_id = conn.execute("""
                INSERT INTO account (level, name, direction) VALUES ('관', ?, ?)
            """, (root, direction)).lastrowid
            for middle, leaf_accounts in middle_accounts.items():
                middle_id = conn.execute("""
                    INSERT INTO account (parent_id, level, name, direction) VALUES (?, '항', ?, ?)
                """, (root_id, middle, direction)).lastrowid
                for leaf in leaf_accounts:
                    leaves[leaf] = conn.execute("""
                        INSERT INTO account (parent_id, level, name, direction) VALUES (?, '목', ?, ?)
                    """, (middle_id, leaf, direction)).lastrowid
    db.set_default_receipt_accounts(conn)
    db.set_default_payment_accounts(conn)
    leaves[db.RECURRING_PAYMENT_ACCOUNT] = db.ensure_recurring_payment_account(conn)
    return leaves


def seed_households(conn, rng, today):
    households = []
    for index, (surname, given_name) in enumerate(zip(SURNAMES, HEAD_NAMES), 1):
        address_unknown = index % 11 == 0
        household_id = svc.create_household(
            conn, surname + given_name, created_on=today - timedelta(days=25 - index),
            kind="비신도" if index % 7 == 0 else "신도",
            mobile=f"010-0000-{index:04d}", phone=f"02-000-{index:04d}" if index % 2 == 0 else "",
            zipcode="" if address_unknown else f"{index:05d}",
            road_addr="" if address_unknown else f"가상시 연꽃로 {index * 4 + 8}",
            addr_detail="" if address_unknown else f"샘물동 {index}호",
            addr_unknown=address_unknown, sms_ok=index % 4 == 0,
        )
        head_id = svc.get_household(conn, household_id)["head_member_id"]
        month, day = (today.month, today.day) if index <= 2 else (rng.randint(1, 12), rng.randint(1, 28))
        svc.save_member(conn, household_id, head_id, birth_y=rng.randint(1952, 1988),
                        birth_m=month, birth_d=min(day, 28) if month == 2 else day)
        svc.save_member(
            conn, household_id, name=SURNAMES[index % len(SURNAMES)] + FAMILY_NAMES[index % len(FAMILY_NAMES)],
            relation="배우자", calendar="음" if index % 3 == 0 else "양",
            birth_y=rng.randint(1955, 1989), birth_m=rng.randint(1, 12), birth_d=rng.randint(1, 28),
        )
        if index <= 15:
            svc.save_member(
                conn, household_id, name=surname + FAMILY_NAMES[(index + 4) % len(FAMILY_NAMES)],
                relation="자녀", birth_y=rng.randint(1998, 2014),
                birth_m=rng.randint(1, 12), birth_d=rng.randint(1, 28),
            )
            svc.save_spirit(
                conn, household_id, name=surname + ("해송" if index % 2 else "달솔"),
                gender="남" if index % 2 else "여", bongwan="가상 연화",
                relation_to_bokwi="부친" if index % 2 else "모친", bokwi_member_id=head_id,
                death_date=date(2010 + index % 8, month, min(day, 28)), jesa_month=month,
                jesa_day=min(day, 28),
            )
        households.append((household_id, head_id))
    return households


def seed(conn, today=None):
    today = today or db.today()
    rng = random.Random(42)
    with db.atomic(conn):
        if conn.execute("SELECT 1 FROM app_meta WHERE key = 'demo_seed'").fetchone():
            return False
        account_ids = seed_accounts(conn)
        households = seed_households(conn, rng, today)
        for year in (2025, 2026):
            for category, (name, amount, count, prefix) in zip(svc.CATEGORIES, EVENTS):
                event_id = svc.save_event(
                    conn, year=year, category=category, name=name, amount=amount,
                    intake_type="등접수" if count else "일반접수", lamp_count=count,
                    location_prefix=prefix, memo="가상 사찰의 시연 행사",
                )
                if year == 2025:
                    continue
                slots = svc.lamp_slots(conn, event_id)
                for index, (household_id, head_id) in enumerate(rng.sample(households[:15], 4)):
                    use_spirit = category == "영가행사"
                    spirit_ids = (svc.spirits(conn, household_id)[0]["id"],) if use_spirit else ()
                    member_ids = () if use_spirit else (head_id,)
                    svc.create_registration(
                        conn, event_id, household_id, member_ids=member_ids, spirit_ids=spirit_ids,
                        slot_id=slots[index * 2]["id"] if count else None,
                        initial_amount=(0, amount // 3, amount, amount)[index],
                        created_on=today - timedelta(days=index),
                        worker="가상 종무원", method="통장1" if index % 2 else "현금",
                    )
        for offset in range(10):
            day = today - timedelta(days=offset)
            household_id, _ = households[offset]
            svc.add_ledger(
                conn, tx_date=day, direction="수입", account_id=account_ids["시주금"],
                amount=10_000 * rng.randint(2, 12), memo="법당 시주", household_id=household_id,
                payer_name=svc.get_household(conn, household_id)["head_name"], worker="가상 종무원", method="현금",
            )
            svc.add_ledger(
                conn, tx_date=day, direction="지출",
                account_id=account_ids["식재료비" if offset % 2 else "공과금"],
                amount=5_000 * rng.randint(4, 12), memo="공양 준비" if offset % 2 else "법당 관리",
                worker="가상 종무원", method="통장1",
            )
        for offset in (3, 5, 7, 9):
            svc.close_day(conn, today - timedelta(days=offset), "가상 종무원")
        for index, name in enumerate(("공양 봉사", "법회 안내", "연꽃 모임")):
            modum_id = conn.execute("INSERT INTO modum (name) VALUES (?)", (name,)).lastrowid
            conn.executemany("""
                INSERT INTO household_modum (household_id, modum_id) VALUES (?, ?)
            """, [(household_id, modum_id) for household_id, _ in households[index::3]])
        conn.executemany("""
            INSERT INTO schedule (date, start_time, category, title, content) VALUES (?, ?, ?, ?, ?)
        """, [
            (today.isoformat(), "05:30", "예불", "새벽 예불", "대웅전"),
            (today.isoformat(), "10:00", "기타", "공양 준비", "공양간"),
            ((today + timedelta(days=1)).isoformat(), "09:00", "봉사", "연꽃마당 정리", "마당"),
            ((today + timedelta(days=3)).isoformat(), "14:00", "행사", "기도 접수 점검", "종무실"),
            ((today + timedelta(days=6)).isoformat(), "13:00", "봉사", "봉사 모임", "교육실"),
        ])
        conn.execute("INSERT INTO app_meta (key, value) VALUES ('demo_seed', '1')")
    return True
