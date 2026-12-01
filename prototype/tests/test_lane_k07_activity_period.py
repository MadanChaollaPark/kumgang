"""Household history applies date bounds to each activity's own date."""

from contextlib import closing
from urllib.parse import urlencode

from test_web import WebFixture, db, svc


class HouseholdActivityHTTP(WebFixture):
    in_process = True

    def create_activity(self):
        with closing(db.connect(self.db_path)) as conn, conn:
            household = svc.create_household(conn, "가상 기간 조회 축원")
            other = svc.create_household(conn, "가상 별도 축원")
            first_member = svc.get_household(conn, household)["head_member_id"]
            other_member = svc.get_household(conn, other)["head_member_id"]
            event = svc.save_event(conn, year=2027, category="일반행사", name="가상 기간 조회 행사", amount=30000)
            prior = svc.create_registration(conn, event, household, member_ids=(first_member,),
                                            applicant="가상 이전 접수", created_on="2027-04-30")
            current_event = svc.save_event(conn, year=2027, category="일반행사", name="가상 새 행사", amount=30000)
            current = svc.create_registration(conn, current_event, household, member_ids=(first_member,),
                                              applicant="가상 기간 안 접수", created_on="2027-05-01")
            svc.create_registration(conn, current_event, other, member_ids=(other_member,),
                                    applicant="가상 다른 축원 접수", created_on="2027-05-01")
            svc.add_payment(conn, prior, 10000, paid_on="2027-04-30", memo="가상 이전 입금")
            svc.add_payment(conn, prior, 10000, paid_on="2027-05-02", memo="가상 마지막 날 후기 입금")
            svc.add_payment(conn, current, 10000, paid_on="2027-05-03", memo="가상 이후 입금")
            account = svc.account_for_payment(conn, "일반행사")
            ledger = svc.add_ledger(conn, tx_date="2027-05-01", direction="수입", account_id=account,
                                    amount=2000, household_id=household, memo="가상 시작일 시주")
            svc.add_ledger(conn, tx_date="2027-05-01", direction="수입", account_id=account,
                           amount=3000, household_id=other, memo="가상 다른 축원 장부")
        return f"/chukwon/{household}/history", prior, ledger

    def test_history_scope_preserves_late_payments_and_keeps_other_households_out(self):
        path, prior, _ = self.create_activity()
        all_time = self.get(path, "조회 기간")
        for marker in ("가상 이전 접수", "가상 이전 입금", "가상 이후 입금"):
            self.assertIn(marker, all_time)
        scoped = self.get(path + "?date=2027-05-01&end=2027-05-02", "접수일")
        participation = scoped.partition("<h2>회비 납부내역</h2>")[0]
        self.assertNotIn("가상 이전 접수", participation)
        self.assertIn("누적 입금액", participation)
        for marker in ("가상 기간 안 접수", "가상 마지막 날 후기 입금", "가상 시작일 시주"):
            self.assertIn(marker, scoped)
        for marker in ("가상 이전 입금", "가상 이후 입금", "가상 다른 축원 접수", "가상 다른 축원 장부"):
            self.assertNotIn(marker, scoped)
        self.assertIn(f'href="/intake/{prior}"', scoped)
        self.assertIn(f'href="{path}"', scoped)
        self.assertIn('name="date" value="2027-05-01"', scoped)
        self.assertIn('name="end" value="2027-05-02"', scoped)

    def test_open_dates_validate_and_ledger_returns_to_selected_range(self):
        path, _, ledger_id = self.create_activity()
        from_start = self.get(path + "?date=2027-05-01", "가상 이후 입금")
        self.assertNotIn("가상 이전 입금", from_start)
        through_end = self.get(path + "?end=2027-04-30", "가상 이전 입금")
        self.assertNotIn("가상 이후 입금", through_end)
        for suffix in ("?date=2027-05-35", "?date=2027-05-02&end=2027-05-01"):
            status, _, body = self.request(path + suffix)
            self.assertEqual(status, 422)
            self.assertIn('role="alert"', body)
            self.assertIn("조회 기간", body)
            self.assertNotIn("가상 이전 입금", body)
        self.get(path + "?date=2027-06-01", "접수 내역이 없습니다.")
        scoped = path + "?date=2027-05-01&end=2027-05-02"
        query = urlencode({"return_to": scoped})
        self.assertIn(f'href="/ledger/{ledger_id}/edit?{query}"', self.get(scoped, "가상 시작일 시주"))
        editor = self.get(f"/ledger/{ledger_id}/edit?{query}", "돌아가기")
        self.assertIn(f'href="{scoped.replace("&", "&amp;")}"', editor)
        viewer = self.as_user("viewer")
        self.assertEqual(self.request(scoped, headers=viewer)[0], 200)
        self.assertEqual(self.request(scoped, anonymous=True)[0], 303)
