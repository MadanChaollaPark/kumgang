"""K16 role, scope, payment and mailing behavior at the HTTP entry points."""

from contextlib import closing
import csv
from html import unescape
from io import BytesIO, StringIO
from urllib.parse import urlencode
from zipfile import ZipFile

from test_web import WebFixture, db, svc


ROSTERS = "/events/rosters"


class EventRostersHTTP(WebFixture):
    in_process = True

    def connection(self):
        return closing(db.connect(self.db_path))

    def make_event(self, conn, year=2026, lamp=False):
        return svc.save_event(
            conn, year=year, category="연등행사" if lamp else "일반행사",
            name=f"가상정기법회 {year}", start_on=f"{year}-05-01", end_on=f"{year}-12-31",
            amount=10000, intake_type="등접수" if lamp else "일반접수", lamp_count=5 if lamp else 0,
        )

    def add_household(self, conn, name, street, **fields):
        hid = svc.create_household(conn, name, zipcode="01234", road_addr=street, **fields)
        return hid, svc.get_household(conn, hid)["head_member_id"]

    def register(self, conn, event, household, member, applicant, slot=None):
        return svc.create_registration(
            conn, event, household, member_ids=[member], applicant=applicant, slot_id=slot,
        )

    def view(self, **fields):
        return ROSTERS + "?" + urlencode(fields)

    def read_csv(self, path, headers=None):
        status, response, data = self.request_bytes(path, headers=headers)
        self.assertEqual(status, 200, data[:500])
        self.assertIn("text/csv", response["Content-Type"])
        return list(csv.reader(StringIO(data.decode("utf-8-sig"))))

    def test_roster_links_and_payment_member_year_position_filters(self):
        with self.connection() as conn:
            event = self.make_event(conn, lamp=True)
            older = self.make_event(conn, year=2025)
            slots = svc.lamp_slots(conn, event)
            unpaid, unpaid_member = self.add_household(conn, "가상미납대주", "가상 다로")
            partial, partial_member = self.add_household(conn, "가상일부대주", "가상 가로")
            paid, paid_member = self.add_household(conn, "가상완납대주", "가상 나로")
            self.register(conn, event, unpaid, unpaid_member, "가상미납신청", slots[0]["id"])
            partial_reg = self.register(conn, event, partial, partial_member, "가상일부신청", slots[1]["id"])
            paid_reg = self.register(conn, event, paid, paid_member, "가상완납신청", slots[2]["id"])
            canceled = self.register(conn, event, paid, paid_member, "가상취소신청", slots[3]["id"])
            conn.execute("UPDATE registration SET status = '취소' WHERE id = ?", (canceled,))
            self.register(conn, older, unpaid, unpaid_member, "가상이전신청")
            svc.add_payment(conn, partial_reg, 3000, paid_on="2026-05-05")
            svc.add_payment(conn, paid_reg, 10000, paid_on="2026-05-06")
            partial_no = svc.get_registration(conn, partial_reg)["reg_no"]

        self.assertIn(f"{ROSTERS}?event={event}", self.get("/events?year=2026", "접수·납부 명단"))
        intake = self.get(f"/intake?event={event}&household={partial}", "접수·납부 명단")
        self.assertIn(f"{ROSTERS}?event={event}&household={partial}", unescape(intake))
        for mode, expected in (
            ("unpaid", "가상미납신청"), ("partial", "가상일부신청"), ("paid", "가상완납신청"),
        ):
            html = self.get(self.view(event=event, payment=mode), expected)
            for other in set(("가상미납신청", "가상일부신청", "가상완납신청", "가상취소신청")) - {expected}:
                self.assertNotIn(other, html)
        scoped = self.get(self.view(
            event=event, reg_first=partial_no, reg_last=partial_no,
            member_first=partial_member, member_last=partial_member, slot=2,
        ), "가상일부신청")
        self.assertIn(f'href="/chukwon/{partial}" aria-label="2번 등 위치 축원 보기"', scoped)
        self.assertIn(f'href="/intake/{partial_reg}"', scoped)
        self.assertNotIn("가상완납신청", scoped)
        older_html = self.get(self.view(year=2025), "가상이전신청")
        self.assertNotIn("가상미납신청", older_html)
        self.assertIn("가상취소신청", self.get(self.view(event=event, state="canceled"), "가상취소신청"))
        self.assertEqual(self.request(self.view(event=event, reg_first=2, reg_last=1))[0], 422)

    def test_five_sorts_and_active_payments_share_the_scope_with_print_and_exports(self):
        with self.connection() as conn:
            event = self.make_event(conn)
            one, m1 = self.add_household(conn, "가상첫대주", "가상 나로")
            two, m2 = self.add_household(conn, "가상둘대주", "가상 가로")
            two_reg = self.register(conn, event, two, m2, "가상나신청")
            one_reg = self.register(conn, event, one, m1, "가상가신청")
            svc.add_payment(conn, one_reg, 2000, paid_on="2026-06-01")
            svc.add_payment(conn, two_reg, 4000, paid_on="2026-06-02")
            omitted_payment = svc.add_payment(conn, two_reg, 1000, paid_on="2026-06-01")
            conn.execute("UPDATE ledger SET status = '삭제' WHERE id = (SELECT ledger_id FROM payment WHERE id = ?)",
                         (omitted_payment,))
        for mode, expected in (
            ("reg", "가상나신청"), ("member", "가상가신청"), ("applicant", "가상가신청"),
            ("address", "가상나신청"), ("household", "가상가신청"),
        ):
            with self.subTest(mode=mode):
                rows = self.read_csv(f"{ROSTERS}/export?format=csv&event={event}&sort={mode}", self.as_user("clerk"))
                self.assertEqual(rows[1][rows[0].index("신청자")], expected)
                self.assertNotIn("도로명주소", rows[0])
                descending = self.read_csv(f"{ROSTERS}/export?format=csv&event={event}&sort={mode}&direction=desc")
                self.assertEqual(descending[1:], rows[:0:-1])
        query = f"event={event}&view=payments&paid_first=2026-06-01&paid_last=2026-06-01"
        html = self.get(f"{ROSTERS}/print?{query}", "행사 납부 내역")
        self.assertIn("가상가신청", html)
        self.assertNotIn("가상나신청", html)
        rows = self.read_csv(f"{ROSTERS}/export?format=csv&{query}")
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[1][rows[0].index("납부 금액")], "2000")
        status, _, payload = self.request_bytes(f"{ROSTERS}/export?format=xlsx&{query}")
        self.assertEqual(status, 200)
        with ZipFile(BytesIO(payload)) as workbook:
            xml = workbook.read("xl/worksheets/sheet1.xml").decode()
        self.assertIn("가상가신청", xml)
        self.assertNotIn("가상나신청", xml)

    def test_mailing_deduplicates_households_and_respects_output_roles(self):
        with self.connection() as conn:
            event = self.make_event(conn)
            same, head = self.add_household(conn, "가상우편대주", "가상 우편로", addr_detail="가상 상세")
            second = svc.save_member(conn, same, name="가상가족", relation="자녀")
            unknown, unknown_head = self.add_household(conn, "가상주소불명", "가상 미확인로", addr_unknown=True)
            pending, pending_head = self.add_household(conn, "가상주소검토", "가상 검토로")
            conn.execute("UPDATE household SET flags_review=1 WHERE id=?", (pending,))
            for hid, member in ((same, head), (same, second), (unknown, unknown_head), (pending, pending_head)):
                self.register(conn, event, hid, member, "가상우편신청")
            before = [tuple(row) for row in conn.execute("SELECT * FROM registration ORDER BY id")]
        query = f"event={event}"
        mailing = self.read_csv(f"{ROSTERS}/mailing/export?format=csv&{query}")
        self.assertEqual(len(mailing), 2)
        self.assertEqual(mailing[1][1:], ["가상우편대주", "01234", "가상 우편로", "가상 상세"])
        html = self.get(f"{ROSTERS}/mailing/print?{query}", "행사 우편 명단")
        self.assertEqual(html.count("가상 우편로"), 1)
        self.assertNotIn("가상 미확인로", html)
        self.assertNotIn("가상 검토로", html)
        for role in ("clerk", "viewer"):
            headers = self.as_user(role)
            self.assertEqual(self.request(f"{ROSTERS}/mailing/print?{query}", headers=headers)[0], 403)
            self.assertEqual(self.request_bytes(f"{ROSTERS}/mailing/export?format=csv&{query}", headers=headers)[0], 403)
        viewer = self.as_user("viewer")
        status, _, html = self.request(f"{ROSTERS}?{query}", headers=viewer)
        self.assertEqual(status, 200)
        self.assertNotIn("CSV 내보내기", html)
        self.assertNotIn("회비현황 인쇄", html)
        self.assertEqual(self.request(f"{ROSTERS}/print?{query}", headers=viewer)[0], 403)
        self.assertEqual(self.request_bytes(f"{ROSTERS}/export?format=csv&{query}", headers=viewer)[0], 403)
        with self.connection() as conn:
            self.assertEqual([tuple(row) for row in conn.execute("SELECT * FROM registration ORDER BY id")], before)
