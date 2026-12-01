"""ThreadingHTTPServer와 임시 파일에서 브라우저의 HTTP 흐름을 확인한다."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import date
from http.client import HTTPConnection
from io import BytesIO
from pathlib import Path
import secrets
import sys
from tempfile import TemporaryDirectory
from threading import Barrier, Thread
from types import SimpleNamespace
from urllib.parse import urlencode
import unittest

PROTOTYPE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROTOTYPE))

from kumgang import auth, db, seed, services as svc, web


class QuietHandler(web.Handler):
    def log_message(self, *_):
        pass


class BufferedRequest:
    """Give the production HTTP handler a readable request and capture its response."""

    def __init__(self, request):
        self.request = request
        self.response = bytearray()

    def makefile(self, *_):
        return BytesIO(self.request)

    def sendall(self, data):
        self.response.extend(data)


class BufferedHTTPConnection(HTTPConnection):
    """Use HTTP request and response parsing without socket syscalls."""

    def __init__(self, server, handler_class=QuietHandler):
        super().__init__("localhost", server.server_port)
        self.server = server
        self.handler_class = handler_class
        self.request_buffer = bytearray()

    def connect(self):
        self.sock = self

    def sendall(self, data):
        self.request_buffer.extend(data)

    def makefile(self, *_):
        exchange = BufferedRequest(self.request_buffer)
        self.handler_class(exchange, ("127.0.0.1", 0), self.server)
        return BytesIO(exchange.response)

    def close(self):
        self.sock = None


class WebFixture(unittest.TestCase):
    reported_buffered_transport = False
    in_process = False

    def setUp(self):
        directory = self.enterContext(TemporaryDirectory(prefix="http-test-", dir=PROTOTYPE / "data"))
        self.db_path = Path(directory) / "http.db"
        self.passwords = {name: secrets.token_urlsafe(16) for name in ("admin", "clerk", "viewer")}
        self.user_ids = {}
        with closing(db.connect(self.db_path)) as conn:
            db.init(conn)
            seed.seed(conn, today=date(2026, 11, 20))
            for (name, password), role in zip(self.passwords.items(), auth.ROLES):
                self.user_ids[name] = auth.create_user(conn, name, f"가상 {role}", role, password)
        self.buffered = self.in_process
        if not self.buffered:
            try:
                self.server = web.make_server(self.db_path, 0, QuietHandler)
            except PermissionError:
                self.buffered = True
        if self.buffered:
            self.server = SimpleNamespace(server_port=8765, db_path=self.db_path)
            if not self.in_process and not type(self).reported_buffered_transport:
                print("HTTP transport: in-process byte streams (TCP denied by environment)", flush=True)
                type(self).reported_buffered_transport = True
        else:
            self.addCleanup(self.server.server_close)
            thread = Thread(target=self.server.serve_forever, kwargs={"poll_interval": 0.02})
            thread.start()
            self.addCleanup(thread.join, 3)
            self.addCleanup(self.server.shutdown)
        self.cookies = {}
        self.cookies["admin"] = self.login_as("admin")

    @classmethod
    def setUpClass(cls):
        (PROTOTYPE / "data").mkdir(exist_ok=True)

    def login_as(self, name):
        status, headers, body = self.request("/login", {"username": name, "password": self.passwords[name]},
                                             anonymous=True)
        self.assertEqual(status, 303, body)
        return headers["Set-Cookie"].split(";", 1)[0]

    def as_user(self, name):
        if name not in self.cookies:
            self.cookies[name] = self.login_as(name)
        return {"Cookie": self.cookies[name]}

    def request(self, path, fields=None, headers=None, *, anonymous=False):
        body = None if fields is None else urlencode(fields, doseq=True).encode()
        status, response, content = self.request_bytes(path, body, headers, anonymous=anonymous)
        return status, response, content.decode()

    def request_bytes(self, path, body=None, headers=None, *, anonymous=False):
        headers = dict(headers or {})
        if not anonymous:
            headers.setdefault("Cookie", self.cookies["admin"])
        if self.buffered:
            client = BufferedHTTPConnection(self.server)
        else:
            client = HTTPConnection("127.0.0.1", self.server.server_port, timeout=3)
        with closing(client):
            if body is None:
                client.request("GET", path, headers=headers)
            else:
                client.request("POST", path, body, {"Content-Type": "application/x-www-form-urlencoded", **headers})
            result = client.getresponse()
            return result.status, dict(result.getheaders()), result.read()

    def upload(self, filename, data, headers=None, *, path="/admin/import"):
        boundary = secrets.token_hex(24)
        body = (f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="{filename}"\r\n'
                f'Content-Type: application/octet-stream\r\n\r\n').encode() + data + f'\r\n--{boundary}--\r\n'.encode()
        status, response, content = self.request_bytes(
            path, body, {"Content-Type": f"multipart/form-data; boundary={boundary}", **(headers or {})})
        return status, response, content.decode()

    def get(self, path, label):
        status, _, body = self.request(path)
        self.assertEqual(status, 200, f"{path}\n{body}")
        self.assertIn(label, body)
        return body

    def submit(self, path, fields, notice):
        status, headers, body = self.request(path, fields)
        self.assertEqual(status, 303, f"{path}\n{body}")
        location = headers["Location"]
        self.assertIn(f"notice={notice}", location)
        return location

    def household(self, head_name):
        location = self.submit("/chukwon/new", {
            "head_name": head_name, "kind": "신도", "mobile": "010-0000-5555",
            "road_addr": "가상시 연꽃로 600", "zipcode": "00600",
        }, "household-saved")
        path = location.split("?")[0]
        return path, int(path.rsplit("/", 1)[1]), location

    def intake_data(self):
        with closing(db.connect(self.db_path)) as conn:
            event = svc.events(conn, 2026, "인등행사")[0]
            slot = next(row for row in svc.lamp_slots(conn, event["id"]) if not row["registration_id"])
            household = svc.get_household(conn, 1)
        return event, slot, household

class WebTests(WebFixture):
    def test_priority_pages_return_200_and_titles(self):
        for path, title in (
            ("/", "업무 현황"), ("/chukwon", "축원검색"), ("/chukwon/new", "축원입력"),
            ("/chukwon/1", "축원문"), ("/chukwon/1/member/new", "가족입력"),
            ("/chukwon/1/spirit/new", "영가입력"), ("/chukwon/1/history", "동참/시주 조회"),
            ("/events", "행사설정"), ("/events/new", "행사등록"), ("/events/1", "행사수정"),
            ("/intake", "행사접수"), ("/intake/1", "행사접수 상세"), ("/intake/1/pay", "회비입력"),
            ("/ledger", "사찰 수입·지출"), ("/ledger/new", "수입지출 입력"),
            ("/ledger/close", "일일 결산"), ("/ledger/report", "수입지출현황"),
        ):
            with self.subTest(path=path):
                self.get(path, title)

    def test_assets_and_local_security_headers(self):
        for path, expected in (("/static/app.js", "text/javascript"), ("/static/app.css", "text/css")):
            status, headers, body = self.request(path)
            self.assertEqual(status, 200)
            self.assertIn(expected, headers["Content-Type"])
            self.assertIn("form-action 'self'", headers["Content-Security-Policy"])
            self.assertGreater(len(body), 100)

    def test_create_household_redirects_and_escapes_html(self):
        path, _, location = self.household("<script>")
        rendered = self.get(location, "&lt;script&gt;")
        self.assertNotIn("<script>", rendered)
        self.assertIn("축원을 저장했습니다.", rendered)
        self.assertIn("가상시 연꽃로 600", self.get(path, "축원문"))

    def test_household_edit_add_family_spirit_and_search(self):
        path, household_id, _ = self.household("최새봄")
        self.submit(path, {"kind": "비신도", "road_addr": "가상시 참샘길 9"}, "household-saved")
        with closing(db.connect(self.db_path)) as conn:
            head = svc.get_household(conn, household_id)["head_member_id"]
        location = self.submit(f"{path}/member/new", {
            "name": "최연솔", "relation": "자녀", "calendar": "양",
            "birth_y": "2011", "birth_m": "6", "birth_d": "4",
        }, "member-saved")
        self.assertTrue(location.endswith("#family"))
        location = self.submit(f"{path}/spirit/new", {
            "name": "최별송", "gender": "여", "bokwi_member_id": head,
            "relation_to_bokwi": "모친", "jesa_month": "5", "jesa_day": "14",
        }, "spirit-saved")
        self.assertTrue(location.endswith("#spirits"))
        detail = self.get(path, "최별송")
        self.assertIn("최연솔", detail)
        self.assertIn("가상시 참샘길 9", detail)
        for parameters in ({"q": "연솔", "partial": 1}, {"q": "별송", "field": "영가명", "partial": 1}):
            self.get("/chukwon?" + urlencode(parameters), "최새봄")

    def test_household_invalid_input_keeps_form_values(self):
        status, _, body = self.request("/chukwon/new", {
            "head_name": "강해나", "kind": "신도", "zipcode": "잘못",
        })
        self.assertEqual(status, 422)
        self.assertIn("다섯 자리 숫자", body)
        self.assertIn('value="강해나"', body)
        self.assertNotIn("강해나", self.get("/chukwon", "축원검색"))

    def test_save_event_and_filter_list(self):
        location = self.submit("/events/new", {
            "year": 2026, "category": "연등행사", "name": "맑은샘 연등",
            "intake_type": "등접수", "fee_type": "동참금", "amount": 30_000,
            "lamp_count": 4, "location_prefix": "샘물전",
        }, "event-saved")
        self.get(location, "맑은샘 연등")
        with closing(db.connect(self.db_path)) as conn:
            event = next(row for row in svc.events(conn, 2026, "연등행사") if row["name"] == "맑은샘 연등")
            self.assertEqual([row["location_label"] for row in svc.lamp_slots(conn, event["id"])],
                             [f"샘물전 A열 0{number}" for number in range(1, 5)])

    def test_intake_partial_payment_and_later_payment(self):
        event, slot, household = self.intake_data()
        picker = self.get(f'/intake?event={event["id"]}&household=1', "빈번호보기")
        self.assertIn("배정됨", picker)
        self.assertIn('name="person"', picker)
        location = self.submit("/intake", {
            "event": event["id"], "household": 1, "slot_id": slot["id"],
            "person": f'가족:{household["head_member_id"]}', "pledged": 100_000, "initial_amount": 30_000,
            "worker": "가상 종무원",
        }, "registered")
        body = self.get(location, "70,000원")
        self.assertIn(slot["location_label"], body)
        self.assertIn("미수", body)
        path = location.split("?")[0]
        location = self.submit(f"{path}/pay", {
            "amount": 70_000, "paid_on": db.today().isoformat(), "method": "통장1", "worker": "가상 종무원",
        }, "paid")
        self.get(location, "완납")
        history = self.get("/chukwon/1/history", "회비 납부내역")
        self.assertIn("70,000원", history)

    def test_two_requests_cannot_take_same_lamp_slot(self):
        event, slot, household = self.intake_data()
        start = Barrier(2, timeout=3)

        def register():
            start.wait()
            return self.request("/intake", {
                "event": event["id"], "household": 1, "slot_id": slot["id"],
                "person": f'가족:{household["head_member_id"]}',
            })

        with ThreadPoolExecutor(max_workers=2) as pool:
            first, second = [pool.submit(register) for _ in range(2)]
            results = [first.result(), second.result()]
        self.assertEqual(sorted(status for status, _, _ in results), [303, 422])
        self.assertIn("이미 배정된 등 위치", next(body for status, _, body in results if status == 422))

    def test_daily_ledger_close_totals_and_closed_edit_http(self):
        day = "2026-10-14"
        with closing(db.connect(self.db_path)) as conn:
            account = {row["name"]: row["id"] for row in svc.accounts(conn) if row["level"] == "목"}
        for direction, name, amount in (("수입", "시주금", 100_000), ("지출", "공과금", 25_000)):
            self.submit("/ledger/new", {
                "tx_date": day, "direction": direction, "account_id": account[name], "amount": amount,
                "method": "현금", "worker": "가상 종무원", "memo": "결산 자료",
            }, "ledger-saved")
        self.get(f"/ledger?date={day}", "75,000원")
        location = self.submit("/ledger/close", {"date": day, "worker": "가상 회계원"}, "closed")
        self.get(location, "결산 완료")
        with closing(db.connect(self.db_path)) as conn:
            ledger_id = svc.ledger_rows(conn, day, day)[0]["id"]
        status, _, body = self.request(f"/ledger/{ledger_id}/edit")
        self.assertEqual(status, 422)
        self.assertIn(svc.CLOSED_ERROR, body)

    def test_ledger_edit_delete_and_report_restore(self):
        with closing(db.connect(self.db_path)) as conn:
            row = next(row for row in svc.ledger_rows(conn, status="미결산")
                       if row["linked_registration_id"] is None)
        path = f'/ledger/{row["id"]}'
        day = row["tx_date"]
        report = "/ledger/report?" + urlencode({"period": "기간", "date": day, "end": day, "status": "삭제"})
        location = self.submit(f"{path}/edit", {
            **{key: row[key] if row[key] is not None else "" for key in (
                "tx_date", "direction", "account_id", "amount", "method", "worker", "household_id", "payer_name"
            )},
            "memo": "시연용 수정 내역",
        }, "ledger-saved")
        self.get(location, "시연용 수정 내역")
        location = self.submit(f"{path}/delete", {"return_to": report}, "ledger-deleted")
        self.get(location, "시연용 수정 내역")
        location = self.submit(f"{path}/restore", {"return_to": report}, "ledger-restored")
        self.assertNotIn("시연용 수정 내역", self.get(location, "복원했습니다"))
        self.get(f"/ledger?date={day}", "시연용 수정 내역")

    def test_browser_cross_origin_write_is_rejected(self):
        status, _, _ = self.request("/chukwon/new", {"head_name": "김새연", "kind": "신도"},
                                    headers={"Origin": "https://example.invalid"})
        self.assertEqual(status, 403)

    def test_get_cannot_mutate_and_unknown_record_returns_404(self):
        status, _, _ = self.request("/chukwon/1/delete")
        self.assertEqual(status, 405)
        self.get("/chukwon/1", "김하늘")
        status, _, _ = self.request("/chukwon/999999")
        self.assertEqual(status, 404)


if __name__ == "__main__":
    unittest.main()
