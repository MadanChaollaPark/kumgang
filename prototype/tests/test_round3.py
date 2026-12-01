"""회귀 수정과 브라우저 시나리오에 쓰는 HTML을 검증한다."""

from base64 import urlsafe_b64encode
from collections import Counter, defaultdict
from contextlib import closing, redirect_stderr
from html.parser import HTMLParser
from io import StringIO
import re
from urllib.parse import urlencode

from test_web import BufferedHTTPConnection, BufferedRequest, WebFixture, db, svc, web


def donor_review(html):
    return re.search(r'name="donor_review" value="([0-9a-f]{64})"', html)[1]


class FormHTML(HTMLParser):
    def __init__(self, html):
        super().__init__()
        self.controls = []
        self.ids = Counter()
        self.labels = defaultdict(list)
        self.elements = defaultdict(list)
        self.label_id = None
        self.label_text = []
        self.element_text = []
        self.element = None
        self.feed(html)

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if "id" in attrs:
            self.ids[attrs["id"]] += 1
        if tag in ("input", "select", "textarea") and attrs.get("type") not in ("hidden", "submit"):
            self.controls.append(attrs)
        if tag == "label":
            self.label_id = attrs.get("for")
            self.label_text = []
        role = {"a": "link", "button": "button", "h1": "heading", "h2": "heading", "h3": "heading",
                "th": "columnheader", "td": "cell", "option": "option"}.get(tag)
        role = attrs.get("role", role)
        if role:
            self.element = (tag, role)
            self.element_text = [attrs["aria-label"]] if role == "group" and "aria-label" in attrs else []

    def handle_data(self, data):
        if self.label_id is not None:
            self.label_text.append(data)
        if self.element is not None and self.element[1] != "group":
            self.element_text.append(data)

    def handle_endtag(self, tag):
        if tag == "label" and self.label_id is not None:
            self.labels[self.label_id].append(" ".join("".join(self.label_text).split()))
            self.label_id = None
        if self.element and self.element[0] == tag:
            self.elements[self.element[1]].append(" ".join("".join(self.element_text).split()))
            self.element = None


class RoundThreeHTTP(WebFixture):
    in_process = True

    def connection(self):
        return closing(db.connect(self.db_path))

    def add_donation(self, household_id, *, payer_name="", tx_date="2026-11-20"):
        with self.connection() as conn:
            account = conn.execute("SELECT id FROM account WHERE level = '목' AND name = '시주금'").fetchone()[0]
            return svc.add_ledger(conn, tx_date=tx_date, direction="수입", account_id=account,
                                  amount=50_000, household_id=household_id, payer_name=payer_name)

    def test_form_controls_have_exact_label_association(self):
        event, _, _ = self.intake_data()
        day = "2026-11-20"
        with self.connection() as conn:
            registration = next(row for row in svc.registrations(conn, event_id=event["id"])
                                if row["outstanding"] > 0)
            donation = svc.eligible_donations(conn, 1, 2026)[0]
            people = {f'choice-person-가족:{row["id"]}': row["name"] for row in svc.members(conn, 1)}
            people.update({f'choice-person-영가:{row["id"]}': row["name"] for row in svc.spirits(conn, 1)})
            slots = {
                f'slot-{row["id"]}': (
                    f'{row["slot_no"]}번 {row["location_label"].removeprefix(event["location_prefix"] + " ")}'
                    + (" 배정됨" if row["registration_id"] else "")
                ) for row in svc.lamp_slots(conn, event["id"])
            }
        fixtures = {
            "/chukwon/new": dict(head_name="대주 성명", kind="신도 구분", area_code="지역번호", phone="전화번호",
                                 mobile="휴대전화", zipcode="우편번호", road_addr="도로명주소", addr_detail="상세주소",
                                 workplace="직장", workplace_address="직장주소", memo="비고", road_lookup_query="저장 주소 검색",
                                 **{"choice-addr_unknown-1": "주소불명", "choice-sms_ok-1": "문자 수신 동의"}),
            "/chukwon/1/member/new": dict(name="성명", dharma_name="법명(불명)", relation="관계", calendar="음양", birth_y="생년",
                                          birth_m="생월", birth_d="생일", birth_hour="생시", mobile="휴대전화",
                                          ord="순서", family_note="가족 비고"),
            "/chukwon/1/spirit/new": dict(name="영가명", bongwan="본관", gender="성별", relation_to_bokwi="복위와의 관계",
                                          bokwi_member_id="복위", death_date="사망일", jesa_calendar="제사 달력",
                                          jesa_month="제사 월", jesa_day="제사 일", ord="순서",
                                          **{"choice-jesa_leap_month-1": "제사 윤달"}),
            "/intake": dict(q="성명", event="행사"),
            f'/intake?household=1&event={event["id"]}': dict(
                q="성명", event="행사", applicant="신청자", created_on="접수일", pledged="동참금 (원)",
                initial_amount="입금액 (원)", paid_on="입금일", method="입금 구분", worker="작업자",
                memo="입금 내역", **people, **slots,
                **{"choice-free_only-1": "빈번호보기"}),
            f'/intake/{registration["id"]}/pay': dict(
                amount="금액 (원)", paid_on="입금일", method="구분", worker="작업자", memo="내역"),
            "/ledger/new": dict(tx_date="날짜", direction="수입/지출", amount="금액 (원)", method="구분",
                                household_id="축원", payer_name="입금자명", worker="작업자", memo="내역",
                                **{"account-root": "계정명(관)", "account-middle": "계정명(항)",
                                   "account-leaf": "계정명(목)"}),
            f"/ledger/close?date={day}": dict(date="날짜", worker="작업자"),
            "/receipts/new?household=1&year=2026": dict(
                household="축원", year="기부 연도", donor_name="기부자 성명", donor_addr="기부자 주소",
                donor_birth="기부자 식별번호 (뒷자리 가림)",
                selection_mode="기부내용 표시 방식",
                **{f'choice-ledger_ids-{donation["id"]}': f'{day} 시주금 선택'}),
            "/print": dict(
                scope="대상", kind="양식", modum="모듬", event="행사", numbers="축원번호",
                q="검색어", field="검색 기준", member_kind="신도 구분", address_status="주소 조건",
                number_first="시작 축원번호", number_last="끝 축원번호", sort="정렬 기준",
                direction="정렬 순서", prayer_text="축원 문구",
                lamp_layout="등표 형태", lamp_faces="등표 인쇄 면", lamp_paper="등표 용지",
                **{"choice-partial-1": "검색어 포함으로 찾기", "choice-flags_review-1": "검토 필요"}),
        }
        for path, expected in fixtures.items():
            with self.subTest(path=path):
                status, _, body = self.request(path)
                self.assertEqual(status, 200)
                parsed = FormHTML(body)
                self.assertTrue(all(count == 1 for count in parsed.ids.values()), parsed.ids)
                actual = {}
                for control in parsed.controls:
                    ident = control.get("id")
                    self.assertTrue(ident, control)
                    self.assertEqual(len(parsed.labels[ident]), 1, control)
                    actual[ident.removeprefix("field-")] = parsed.labels[ident][0]
                self.assertEqual(actual, expected)

    def test_walkthrough_labels_exist_in_rendered_pages(self):
        from kumgang import transfer
        from walkthroughs.run_walkthroughs import IMPORT_MOBILE, IMPORT_NAME, REQUIRED_LABELS

        event, _, _ = self.intake_data()
        with self.connection() as conn:
            unpaid = next(row for row in svc.registrations(conn, event_id=event["id"]) if row["outstanding"] > 0)
            for _ in range(2):
                svc.create_household(conn, IMPORT_NAME, mobile=IMPORT_MOBILE)
        fixture = {"event": event["id"], "registration": unpaid["id"], "day": "2026-11-20"}
        payload = transfer.write_csv((("대주", "휴대전화"), (IMPORT_NAME, IMPORT_MOBILE)))
        status, _, ambiguous = self.upload("fictional.csv", payload)
        self.assertEqual(status, 200)
        choices = {"extension": ".csv", "payload": urlsafe_b64encode(payload).decode(), "choice_2": "new"}
        status, _, review = self.request("/admin/import", {"stage": "review", **choices})
        self.assertEqual(status, 200)
        token = re.search(r'name="review_token" value="([0-9a-f]{64})"', review)[1]
        status, _, result = self.request("/admin/import", {"stage": "commit", "review_token": token, **choices})
        self.assertEqual(status, 200)
        receipt_form_path = "/receipts/new?household=1&year=2026"
        receipt_form = self.get(receipt_form_path, "기부내용선택")
        with self.connection() as conn:
            donation, = svc.eligible_donations(conn, 1, 2026)
            receipt_id = svc.issue_receipt(conn, 1, 2026, [donation["id"]])
            receipt_no = svc.get_receipt(conn, receipt_id)["receipt_no"]
        receipt_path = f"/receipts/{receipt_id}/print"
        receipt_preview = self.get(receipt_path, "취소 사유")
        voided_path = self.submit(f"/receipts/{receipt_id}/void", {"reason": "가상 재발급"}, "receipt-voided")
        with self.connection() as conn:
            reissued_id = svc.issue_receipt(conn, 1, 2026, [donation["id"]])
            reissued_no = svc.get_receipt(conn, reissued_id)["receipt_no"]
        fixture.update(receipt_id=receipt_id, receipt_no=receipt_no, reissued_id=reissued_id, reissued_no=reissued_no)
        rendered = {f"/admin/import#{stage}": FormHTML(html) for stage, html in
                    (("ambiguous", ambiguous), ("review", review), ("result", result))}
        rendered[receipt_form_path] = FormHTML(receipt_form)
        rendered[receipt_path] = FormHTML(receipt_preview)
        self.assertEqual(voided_path, receipt_path + "?notice=receipt-voided")
        for path, label, role in REQUIRED_LABELS:
            path, label = path.format(**fixture), label.format(**fixture)
            with self.subTest(path=path, label=label):
                if path not in rendered:
                    if path == "/ledger/new#denied":
                        status, _, body = self.request("/ledger/new", {}, headers=self.as_user("viewer"))
                        self.assertEqual(status, 403)
                    elif path.endswith("#viewer"):
                        status, _, body = self.request(path.removesuffix("#viewer"), headers=self.as_user("viewer"))
                        self.assertEqual(status, 200)
                    else:
                        status, _, body = self.request(path, anonymous=path == "/login")
                        self.assertEqual(status, 200)
                    rendered[path] = FormHTML(body)
                page = rendered[path]
                if role:
                    self.assertIn(label, page.elements[role])
                    continue
                controls = [control for control in page.controls if page.labels[control.get("id")] == [label]]
                self.assertEqual(len(controls), 1)

    def test_new_household_checkboxes_default_unchecked(self):
        form = FormHTML(self.get("/chukwon/new", "신규 축원"))
        flags = {control["name"]: control for control in form.controls if control.get("type") == "checkbox"}
        self.assertEqual(flags.keys(), {"addr_unknown", "sms_ok"})
        self.assertTrue(all("checked" not in control for control in flags.values()))

    def test_household_saved_without_consent_is_not_sms_eligible(self):
        form = FormHTML(self.get("/chukwon/new", "신규 축원"))
        fields = {control["name"]: control["value"] for control in form.controls
                  if "value" in control and (control.get("type") != "checkbox" or "checked" in control)}
        fields.update(head_name="가상동의없음", kind="신도", mobile="010-0000-4321",
                      road_addr="가상시 연꽃로 900", zipcode="00900")
        path = self.submit("/chukwon/new", fields, "household-saved").split("?")[0]
        household_id = int(path.rsplit("/", 1)[1])
        with self.connection() as conn:
            record = svc.get_household(conn, household_id)
            self.assertEqual((record["addr_unknown"], record["sms_ok"]), (0, 0))
        self.assertNotIn(fields["head_name"], self.get("/sms", "문자 작성"))
        self.assertEqual(self.request("/sms", {"household_ids": household_id, "body": "가상 안내"})[0], 422)
        with self.connection() as conn:
            self.assertEqual(svc.sms_outbox(conn), [])
        self.get(f"/print/labels?household={household_id}", fields["road_addr"])
        self.add_donation(household_id)
        receipt = FormHTML(self.get(f"/receipts/new?household={household_id}&year=2026", "기부자 주소"))
        donor_addr = next(control for control in receipt.controls if control.get("name") == "donor_addr")
        self.assertEqual(donor_addr["value"], fields["road_addr"])

    def test_explicit_consent_and_edit_toggle(self):
        fields = {"kind": "신도", "mobile": "010-0000-4321", "road_addr": "가상시 연꽃로 900"}
        path = self.submit("/chukwon/new", {**fields, "head_name": "가상수신동의", "sms_ok": "1"},
                           "household-saved").split("?")[0]
        household_id = int(path.rsplit("/", 1)[1])
        with self.connection() as conn:
            self.assertEqual(svc.get_household(conn, household_id)["sms_ok"], 1)
        self.get("/sms", "가상수신동의")
        self.submit(path, fields, "household-saved")
        with self.connection() as conn:
            self.assertEqual(svc.get_household(conn, household_id)["sms_ok"], 0)
        self.assertNotIn("가상수신동의", self.get("/sms", "문자 작성"))

    def test_receipt_excludes_event_fee_and_refuses_direct_post(self):
        with self.connection() as conn:
            event = svc.events(conn, 2026, "일반행사")[0]
            head = svc.get_household(conn, 1)["head_member_id"]
        receipt_url = "/receipts/new"
        donor = {"household": 1, "year": 2026}
        intake = self.submit("/intake", {
            "household": 1, "event": event["id"], "member_ids": [head],
            "initial_amount": 30_000, "memo": "가상 기도 회비",
        }, "registered")
        registration_id = int(intake.split("?")[0].rsplit("/", 1)[1])
        with self.connection() as conn:
            ledger_id = svc.payments(conn, registration_id)[0]["ledger_id"]
            contribution_year = svc.get_ledger(conn, ledger_id)["tx_date"][:4]
        self.add_donation(1, tx_date=f"{contribution_year}-01-01")
        donor["year"] = contribution_year
        body = self.get(f"{receipt_url}?household=1&year={contribution_year}", "시주금 선택")
        self.assertNotIn("가상 기도 회비", body)
        self.assertNotIn("기도 선택", body)
        status, _, body = self.request(receipt_url, {**donor, "ledger_ids": [ledger_id]})
        self.assertEqual(status, 422)
        self.assertIn("유효한 수입", body)
        with self.connection() as conn:
            self.assertEqual(svc.receipts(conn, 1), [])

    def test_receipt_mismatched_payer_requires_explicit_review_and_allows_reissue(self):
        first = self.add_donation(1, payer_name="가상입금자솔")
        second = self.add_donation(1, payer_name="가상입금자별")
        path = "/receipts/new"
        fields = {"household": 1, "year": 2026, "ledger_ids": [first, second], "donor_name": "김하늘"}
        status, _, body = self.request(path, fields)
        self.assertEqual(status, 422)
        for ledger_id, payer in ((first, "가상입금자솔"), (second, "가상입금자별")):
            self.assertIn(f"거래 {ledger_id}번, {payer}", body)
        parsed = FormHTML(body)
        confirmation = next(control for control in parsed.controls if control.get("name") == "donor_confirmed")
        self.assertEqual(parsed.labels[confirmation["id"]], ["납부자와 기부자가 다름을 확인했습니다"])
        self.assertNotIn("checked", confirmation)
        self.assertEqual(self.request(path, {**fields, "donor_confirmed": "true"})[0], 422)
        with self.connection() as conn:
            self.assertEqual(svc.receipts(conn, 1), [])
        fields["donor_confirmed"] = "1"
        fields["donor_review"] = donor_review(body)
        issued = self.submit(path, fields, "receipt-issued")
        self.get(issued, "100,000원")
        self.submit(issued.split("?")[0].removesuffix("/print") + "/void", {"reason": "가상 정정"}, "receipt-voided")
        reissued = self.submit(path, fields, "receipt-issued")
        self.assertNotEqual(issued, reissued)
        self.get(reissued, "100,000원")

    def test_receipt_account_migration_marks_only_expected_accounts(self):
        with self.connection() as conn:
            conn.execute("ALTER TABLE account DROP COLUMN receipt_eligible")
            db.init(conn)
            eligible = conn.execute("SELECT name FROM account WHERE receipt_eligible").fetchall()
            self.assertEqual({row["name"] for row in eligible}, {"시주금", "불전금", "불사"})
            self.assertTrue(svc.eligible_donations(conn, 1, 2026))
            conn.execute("UPDATE account SET receipt_eligible = 0 WHERE name = '시주금'")
            db.init(conn)
            self.assertFalse(svc.eligible_donations(conn, 1, 2026))

    def test_closed_household_donation_blocks_delete_and_keeps_attribution(self):
        household_path, household_id, _ = self.household("가상결산대주")
        day = "2026-10-15"
        ledger_id = self.add_donation(household_id, tx_date=day)
        self.submit("/ledger/close", {"date": day}, "closed")
        status, headers, body = self.request(f"{household_path}/delete", {})
        self.assertEqual(status, 422)
        self.assertNotIn("Location", headers)
        self.assertIn("수입·지출 또는 납부 기록이 있는 축원은 삭제할 수 없습니다.", body)
        self.assertIn('role="alert"', body)
        with self.connection() as conn:
            entry = svc.get_ledger(conn, ledger_id)
            self.assertEqual((entry["household_id"], entry["status"], entry["closed_on"]),
                             (household_id, "결산", day))
        history = self.get(f"{household_path}/history", "50,000원")
        self.assertIn("가상결산대주", history)
        self.assertIn("시주금", history)
        self.assertIn(">결산</span>", history)

    def test_memorial_outputs_keep_each_sponsor_until_reassigned(self):
        base, household_id, _ = self.household("가상복위대주")
        self.submit(f"{base}/member/new", {"name": "가상연꽃복위", "relation": "배우자", "calendar": "양"}, "member-saved")
        with self.connection() as conn:
            head, sponsor = svc.members(conn, household_id)
        self.submit(f"{base}/spirit/new", {"name": "가상별영가", "bokwi_member_id": sponsor["id"]}, "spirit-saved")
        self.submit(f"{base}/spirit/new", {"name": "가상솔영가"}, "spirit-saved")
        with self.connection() as conn:
            linked = next(row for row in svc.spirits(conn, household_id) if row["name"] == "가상별영가")
        previews = [f"/print/{name}?household={household_id}" for name in ("wipae", "spirit-chukwon")]
        initial = [
            self.get(previews[0], "故 가상별영가 영가</h2><p>복위 가상연꽃복위"),
            self.get(previews[1], "가상별영가</strong> <span>복위 가상연꽃복위"),
        ]
        self.assertIn("故 가상솔영가 영가</h2><p>복위 가상복위대주", initial[0])
        self.assertIn("가상솔영가</strong> <span>복위 가상복위대주", initial[1])
        remove = f'{base}/member/{sponsor["id"]}/delete'
        status, _, body = self.request(remove, {})
        self.assertEqual(status, 422)
        self.assertIn("복위를 먼저 변경해 주세요.", body)
        for preview, expected in zip(previews, initial):
            self.assertEqual(self.request(preview)[2], expected)
        self.submit(f'{base}/spirit/{linked["id"]}', {"name": linked["name"], "bokwi_member_id": head["id"]},
                    "spirit-saved")
        self.submit(remove, {}, "member-deleted")
        for preview in previews:
            self.assertNotIn("가상연꽃복위", self.get(preview, "복위 가상복위대주"))

    def test_request_log_excludes_query_and_body(self):
        name, phone, memo = "가상검색이름", "010-0000-1234", "가상비공개메모"
        query = urlencode({"q": name, "phone": phone})
        stderr = StringIO()
        with redirect_stderr(stderr):
            body = urlencode({"head_name": "가상로그대주", "memo": memo}).encode()
            for method, path, payload, expected in (
                ("GET", f"/chukwon?{query}", None, 200),
                ("POST", "/chukwon/new", body, 303),
            ):
                with closing(BufferedHTTPConnection(self.server, web.Handler)) as client:
                    client.request(method, path, payload, {
                        "Content-Type": "application/x-www-form-urlencoded", **self.as_user("admin")
                    })
                    response = client.getresponse()
                    self.assertEqual(response.status, expected)
                    response.read()
            malformed = BufferedRequest(f"GET /chukwon?{query} HTTP/9\r\n\r\n".encode())
            web.Handler(malformed, ("127.0.0.1", 0), self.server)
        logs = stderr.getvalue()
        self.assertIn("GET /chukwon 200", logs)
        self.assertIn("POST /chukwon/new 303", logs)
        self.assertIn("400", logs)
        for private in (name, phone, memo, query, body.decode()):
            self.assertNotIn(private, logs)
