"""한국어 HTML 화면과 로컬 HTTP 진입점."""

from base64 import b64decode, urlsafe_b64encode
from binascii import Error as Base64Error
from calendar import Calendar, SUNDAY
from collections import Counter
from contextlib import closing, nullcontext
from datetime import date
from email import policy
from email.parser import BytesParser
from html import escape
import hmac
from http import HTTPStatus
from http.cookies import CookieError, SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import re
import secrets
import sqlite3
from urllib.parse import parse_qs, urlencode, urlsplit

from . import auth, birthday_lists, calendar_entries, db, domains, transfer
from . import memorial_archive, modum_deletion, office_profile
from . import services as svc
from .domains.message_image import MAX_ENCODED_LENGTH as MAX_MESSAGE_IMAGE


STATIC_ROOT = Path(__file__).with_name("static")
STATIC_FILES = {"/static/app.css": ("app.css", "text/css; charset=utf-8"),
                "/static/app.js": ("app.js", "text/javascript; charset=utf-8")}
NAV = (
    ("/", "업무 현황", 1), ("/chukwon", "축원검색", 2), ("/events", "행사설정", 3),
    ("/intake", "행사접수", 4), ("/ledger", "수입·지출", 5), ("/ledger/report", "수입지출현황", 6),
    ("/receipts", "기부금영수증", 7), ("/print", "전체신도 인쇄", 8),
    ("/birthdays", "생일관리", 9), ("/modum", "모듬관리", 0),
    ("/sms", "문자 보관함", "M"), ("/schedule", "일정관리", "S"),
) + domains.NAV
NOTICE = {
    "office-saved": "사찰 정보를 저장했습니다.",
    "memorial-link-saved": "위패 대장 행에 영가를 연결했습니다.",
    "memorial-link-removed": "위패 대장 행의 연결을 해제했습니다.",
    "household-saved": "축원을 저장했습니다.", "household-deleted": "축원을 삭제했습니다.",
    "member-saved": "가족 정보를 저장했습니다.", "member-deleted": "가족 정보를 삭제했습니다.",
    "head-changed": "대주를 변경했습니다.", "spirit-saved": "영가 정보를 저장했습니다.",
    "spirit-deleted": "영가 정보를 삭제했습니다.", "event-saved": "행사를 저장했습니다.",
    "registered": "행사 접수를 저장했습니다.", "paid": "입금을 기록했습니다.",
    "slot-changed": "등 위치를 변경했습니다.", "ledger-saved": "수입지출 내역을 저장했습니다.",
    "ledger-deleted": "삭제내역으로 이동했습니다.", "ledger-restored": "수입지출 내역을 복원했습니다.",
    "closed": "일일 결산을 완료했습니다.", "receipt-issued": "기부금영수증을 발급했습니다.",
    "receipt-voided": "기부금영수증을 취소했습니다.", "schedule-saved": "일정을 저장했습니다.",
    "schedule-deleted": "일정을 삭제했습니다.",
    "user-saved": "계정을 저장했습니다.",
    "flags-reviewed": "수신 동의와 주소불명 값을 확인했습니다.",
    "modum-saved": "모듬을 저장했습니다.", "modum-filter-saved": "검색 조건을 저장했습니다.",
    **domains.NOTICES,
}
COUNT_NOTICES = {"modum-changed": "{count}세대의 모듬 소속을 변경했습니다.",
                 "modum-households-deleted": "선택한 축원 {count}세대를 삭제했습니다.",
                 "sms-archived": "{count}건을 문자 보관함에 기록했습니다."}
MODUM_ACTIONS = {"add": "선택 축원을 모듬에 추가", "add-matching": "검색 결과 전체를 모듬에 추가",
                 "remove": "선택 축원의 모듬 소속 해제", "clear": "모듬 소속 전체 해제"}
PRINT_KINDS = {"chukwon": "축원문", "spirit-chukwon": "영가축원문", "lamp": "등표",
               "wipae": "위패", "labels": "봉투·라벨", "combined": "가족·영가 축원문",
               "envelope": "봉투", "postcard": "엽서", "letter": "편지",
               "roster": "전체신도 명단", "dues-card": "회비수납카드"}
PRINT_SCOPES = (("all", "전체신도"), ("search", "검색 결과"), ("modum", "모듬"), ("event", "행사"),
                ("selected", "선택한 축원번호"))
SMS_BANNER = "이 시제품은 문자를 실제로 보내지 않습니다. 보관함에만 기록합니다."
BOOLEAN_ATTRIBUTES = {"checked", "selected", "required", "disabled", "autofocus", "readonly", "hidden", "multiple"}
# Only structured, non-identifying values go into business before/after snapshots.
LEDGER_AUDIT_VALUES = {"tx_date", "direction", "account_id", "amount", "household_id", "method",
                       "payer_defaulted", "status", "closed_on", "deleted_at"}
RECEIPT_AUDIT_VALUES = {"receipt_no", "household_id", "issued_on", "year", "total", "voided_at"}
EVENT_AUDIT_VALUES = {"year", "category", "start_on", "end_on", "intake_type", "fee_type", "amount", "lamp_count"}


def h(value):
    return escape(str(value) if value is not None else "", quote=True)


def url(path, **params):
    params = {name: value for name, value in params.items() if value not in (None, "")}
    return f"{path}?{urlencode(params)}" if params else path


def attributes(**options):
    parts = []
    for name, value in options.items():
        name = name.rstrip("_").replace("_", "-")
        if name in BOOLEAN_ATTRIBUTES and not value:
            continue
        if value is True:
            parts.append(f" {name}")
        elif value is not False and value is not None:
            parts.append(f' {name}="{h(value)}"')
    return "".join(parts)


def button(text, **options):
    options.setdefault("type", "submit")
    return f"<button{attributes(**options)}>{h(text)}</button>"


def link(text, href, **options):
    return f"<a{attributes(href=href, **options)}>{h(text)}</a>"


def field(label, render, name, *args, wide=False, ident=None, hint="", **options):
    ident = ident or f"field-{name}"
    note = ""
    if hint:
        note_id = f"{ident}-hint"
        options["aria_describedby"] = note_id
        note = f'<small id="{h(note_id)}" class="hint">{h(hint)}</small>'
    control = render(name, *args, id=ident, **options)
    return (f'<div class="field{" wide" if wide else ""}">'
            f'<label for="{h(ident)}">{h(label)}</label>{control}{note}</div>')


def input_box(name, value="", **options):
    options.setdefault("type", "text")
    return f"<input{attributes(name=name, value=value, **options)}>"


def hidden(name, value):
    return input_box(name, value, type="hidden")


def select_box(name, choices, selected="", **options):
    tags = []
    for item in choices:
        value, label = item if isinstance(item, tuple) else (item, item)
        tags.append(f"<option{attributes(value=value, selected=str(value) == str(selected))}>{h(label)}</option>")
    return select_html(name, "".join(tags), **options)


def select_html(name, tags, **options):
    return f"<select{attributes(name=name, **options)}>{tags}</select>"


def textarea(name, value="", **options):
    return f"<textarea{attributes(name=name, **options)}>{h(value)}</textarea>"


def check(name, label, checked=False, value="1", **options):
    return choice_input(name, label, value, type="checkbox", checked=bool(checked), **options)


def choice_input(name, label, value, **options):
    ident = f"choice-{name}-{value}"
    control = input_box(name, value, **options, id=ident)
    return f'<label class="check" for="{h(ident)}">{control}<span>{h(label)}</span></label>'


def panel(title, body, *, ident=None, action=""):
    return (f'<section{attributes(class_="panel", id=ident)}>'
            f'<div class="panel-head"><h2>{h(title)}</h2>{action}</div>{body}</section>')


def form(path, body, *, method="post", **options):
    return f"<form{attributes(action=path, method=method, **options)}>{body}</form>"


def table(headings, rows, empty="표시할 자료가 없습니다."):
    if not rows:
        return f'<p class="empty">{h(empty)}</p>'
    head = "".join(f'<th scope="col">{h(heading)}</th>' for heading in headings)
    body = "".join("<tr>" + "".join(f"<td>{cell}</td>" for cell in row) + "</tr>" for row in rows)
    return f'<div class="table-wrap"><table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table></div>'


def buttons(*items):
    return f'<div class="actions">{"".join(items)}</div>'


def money(amount):
    return f"{amount:,}원"


def badge(text):
    variants = {"미수": "warning", "완납": "good", "수입": "good", "지출": "expense", "결산": "good"}
    return f'<span class="badge {variants.get(text, "")}">{h(text)}</span>'


def metrics(items):
    return '<dl class="metrics">' + "".join(
        f'<div><dt>{h(label)}</dt><dd>{h(value)}</dd></div>' for label, value in items
    ) + "</dl>"


def ledger_metrics(summary):
    return metrics((("수입", money(summary["income"])), ("지출", money(summary["expense"])),
                    ("순액", money(summary["net"])), ("거래", f'{summary["count"]}건')))


def format_birth(row):
    parts = [str(row[key]) if row[key] is not None else "—" for key in ("birth_y", "birth_m", "birth_d")]
    if all(part == "—" for part in parts):
        return "—"
    return f'{".".join(parts)} ({row["calendar"]})'


def format_jesa(row):
    month, day = row["jesa_month"], row["jesa_day"]
    if month is None and day is None:
        return "—"
    label = svc.JESA_CALENDARS[row["jesa_calendar"]]
    prefix = "윤" if row["jesa_leap_month"] else ""
    parts = [label]
    if month is not None:
        parts.append(f"{prefix}{month}월")
    if day is not None:
        parts.append(f"{day}일")
    return " ".join(parts)


def household_label(row):
    return f'{row["chukwon_no"]} · {row["head_name"] or "대주 미지정"}'


def address(row):
    return "" if row["addr_unknown"] else f'{row["road_addr"]} {row["addr_detail"]}'.strip()


def print_name(row):
    year = row["birth_y"]
    year_label = "" if year is None else f' · {year}년 {"갑을병정무기경신임계"[(year - 4) % 10]}{"자축인묘진사오미신유술해"[(year - 4) % 12]}'
    return f'{row["relation"]} {row["name"]}{year_label}'


def domain_links(kind, *, subject="", **ids):
    """Buttons for lane workflows on frozen core pages (domains.LINKS).

    `subject` (a person's name) makes the accessible name unique per table row, e.g. "가상봄나리 개인 기부금영수증".
    """
    return "".join(link(label, path.format(**ids), class_="button quiet",
                        aria_label=f"{subject} {label}" if subject else None)
                   for label, path in domains.LINKS.get(kind, ()) if domains.path_ready(path.format(**ids)))


def bulk_fields(data, names):
    return {name: data.get(name, "") for name in names.split()}


class Page:
    def __init__(self, conn, path, query, fields=None):
        self.office = office_profile.read(conn)
        self.conn = conn
        self.path = path
        self.query = query
        self.fields = fields
        self.error = ""
        self.user = None
        self.session_token = ""
        self.set_cookie = None
        self.write_record = None
        self.replayed = False
        self.attachment = None

    def content(self, title, body, *, actions="", back=None, status=200, print_view=False):
        today = db.today()
        days = ("월", "화", "수", "목", "금", "토", "일")
        stamp = f"{today.year}년 {today.month}월 {today.day}일 {days[today.weekday()]}요일"
        nav = []
        for path, label, key in NAV:
            if not domains.path_ready(path):
                continue
            active = self.path == path or (path != "/" and self.path.startswith(path + "/")
                                           and self.path != "/ledger/report")
            nav.append(
                f'<a{attributes(href=path, data_shortcut=key, aria_current="page" if active else None)}>'
                f'<span>{h(label)}</span><kbd>Alt {key}</kbd></a>'
            )
        account = ""
        if self.user:
            if self.user["role"] == auth.ADMIN:
                nav.extend((link("계정 관리", "/admin/users"), link("사찰 정보", "/admin/office"),
                            link("감사 기록", "/admin/audit"),
                            link("자료 가져오기", "/admin/import")))
            account = (
                f'<div class="session-controls"><span>{h(self.user["display_name"])} · {h(self.user["role"])}</span>'
                + link("비밀번호 변경", "/account/password")
                + form("/logout", button("로그아웃", class_="quiet")) + "</div>"
            )
        alert = f'<p class="alert error" role="alert" tabindex="-1">{h(self.error)}</p>' if self.error else ""
        notice = self.query.get("notice", "")
        message = NOTICE.get(notice)
        count = self.query.get("count", "")
        if notice in COUNT_NOTICES and re.fullmatch(r"[0-9]{1,9}", count):
            message = COUNT_NOTICES[notice].format(count=count)
        if message and not self.error:
            alert = f'<p class="alert success" role="status">{h(message)}</p>'
        back_link = link("돌아가기", back, class_="button secondary", data_back_link=True) if back else ""
        return status, f"""<!doctype html>
<html lang="ko">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{h(title)} · 연화 사찰 사무실</title>
<link rel="stylesheet" href="/static/app.css">
<script defer src="/static/app.js"></script>
</head>
<body{attributes(class_="print-preview" if print_view else None)}>
<a class="skip" href="#main">본문 바로 가기</a>
<div class="shell">
  <aside class="sidebar">
    <a class="brand" href="/"><span class="brand-mark" aria-hidden="true">蓮</span><span>연화<strong>사찰 사무실</strong></span></a>
    {'<nav aria-label="업무 메뉴">' + "".join(nav) + '</nav>' if self.user else ''}
    {'<div class="key-guide"><kbd>/</kbd> 검색 <kbd>Esc</kbd> 돌아가기</div>' if self.user else ''}
  </aside>
  <div class="workspace">
    <header class="topline"><span>{h(self.office["office_name"])} 종무실</span>{account}<time datetime="{today}">{stamp}</time></header>
    <main id="main" tabindex="-1">
      <div class="page-head"><h1>{h(title)}</h1>{buttons(back_link, actions) if back_link or actions else ""}</div>
      {alert}
      {body}
    </main>
  </div>
</div>
</body>
</html>"""

    def redirect(self, path, notice=None, **params):
        return HTTPStatus.SEE_OTHER, url(path, notice=notice, **params)

    def replay_redirect(self, path, notice=None):
        """Return the saved result of a POST without writing another audit record."""
        self.replayed = True
        return self.redirect(path, notice)

    def attempt(self, action):
        try:
            return action()
        except svc.NotFound:
            raise
        except svc.RuleError as exc:
            self.error = str(exc)
            return None

    def error_status(self):
        return 422 if self.error else 200

    def record_write(self, entity, entity_id, *fields, before=None, after=None, related=None):
        detail = {"fields": sorted(fields)}
        if before is not None:
            detail.update(before=before, after=after)
        if related:
            detail["related"] = related
        self.write_record = entity, entity_id, detail

    def record_update(self, entity, entity_id, previous, current, value_fields=None, *, related=None):
        previous = dict(previous)
        changed = [key for key in current.keys() if key != "id" and (key not in previous or previous[key] != current[key])]
        if value_fields is None:
            self.record_write(entity, entity_id, *changed, related=related)
            return
        values = [key for key in changed if key in value_fields]
        self.record_write(entity, entity_id, *changed,
                          before={key: previous[key] for key in values if key in previous},
                          after={key: current[key] for key in values}, related=related)

    def login(self):
        params = self.fields if self.fields is not None else self.query
        target = auth.local_next(params.get("next", ""))
        if self.fields is not None:
            token = auth.sign_in(self.conn, params.get("username", ""), params.get("password", ""), self.session_token)
            if token:
                self.set_cookie = auth.session_cookie(token)
                return self.redirect(target)
            self.error = auth.LOGIN_ERROR
        changed = '<p class="alert success" role="status">비밀번호를 변경했습니다. 다시 로그인해 주세요.</p>'
        body = changed if self.query.get("changed") == "1" and not self.error else ""
        body += panel("계정", form("/login", hidden("next", target)
            + field("아이디", input_box, "username", required=True, autofocus=True, autocomplete="username", maxlength=60)
            + field("비밀번호", input_box, "password", type="password", required=True,
                    autocomplete="current-password", maxlength=1024)
            + buttons(button("로그인", class_="primary")), class_="form-grid"))
        return self.content("로그인", body, status=401 if self.error else 200)

    def logout(self):
        auth.sign_out(self.conn, self.user, self.session_token)
        self.set_cookie = auth.session_cookie("")
        return self.redirect("/login")

    def account_password(self):
        if self.fields is not None:
            self.attempt(lambda: auth.change_password(
                self.conn, self.user, self.fields.get("current_password", ""), self.fields.get("password", "")))
            if not self.error:
                self.set_cookie = auth.session_cookie("")
                return self.redirect("/login", changed=1)
        controls = (field("현재 비밀번호", input_box, "current_password", type="password",
                          required=True, autofocus=True, autocomplete="current-password", maxlength=1024)
                    + self.new_password_field(required=True)
                    + buttons(button("비밀번호 변경", class_="primary")))
        return self.content("비밀번호 변경", panel("내 계정", form(self.path, controls, class_="form-grid")),
                            back="/", status=self.error_status())

    def new_password_field(self, *, required, label="새 비밀번호"):
        return field(label, input_box, "password", type="password", required=required,
                     autocomplete="new-password", minlength=10, maxlength=1024)

    def admin_users(self):
        fields = self.fields or {}
        if self.fields is not None:
            user_id = self.attempt(lambda: auth.create_user(
                self.conn, fields.get("username", ""), fields.get("display_name", ""),
                fields.get("role", ""), fields.get("password", ""), actor=self.user))
            if user_id is not None:
                return self.redirect(f"/admin/users/{user_id}", "user-saved")
        users = self.conn.execute("SELECT id, username, display_name, role, active FROM app_user ORDER BY username")
        rows = [(link(row["username"], f'/admin/users/{row["id"]}'), h(row["display_name"]), h(row["role"]),
                 h("사용" if row["active"] else "중지")) for row in users]
        controls = (
            field("아이디", input_box, "username", fields.get("username"), required=True, maxlength=60)
            + field("이름", input_box, "display_name", fields.get("display_name"), required=True, maxlength=60)
            + field("역할", select_box, "role", auth.ROLES, fields.get("role", auth.CLERK))
            + self.new_password_field(required=True, label="비밀번호") + buttons(button("계정 추가", class_="primary"))
        )
        body = panel("계정 목록", table(("아이디", "이름", "역할", "사용 여부"), rows))
        body += panel("계정 추가", form(self.path, controls, class_="form-grid"))
        return self.content("계정 관리", body, back="/", status=self.error_status())

    def admin_user(self, user_id):
        user = auth.get_user(self.conn, user_id)
        if self.fields is not None:
            self.attempt(lambda: auth.update_user(
                self.conn, self.user, user_id, self.fields.get("role", ""), self.fields.get("active", ""),
                self.fields.get("password", "")))
            if not self.error:
                return self.redirect(self.path, "user-saved")
        values = {**dict(user), **(self.fields or {})}
        controls = (
            field("역할", select_box, "role", auth.ROLES, values["role"])
            + field("사용 여부", select_box, "active", (("1", "사용"), ("0", "중지")), values["active"])
            + self.new_password_field(required=False)
            + buttons(button("저장", class_="primary"))
        )
        return self.content(f'계정 수정 · {user["username"]}',
                            panel(user["display_name"], form(self.path, controls, class_="form-grid")),
                            back="/admin/users", status=self.error_status())

    def admin_audit(self):
        action = svc.clean(self.query.get("action"), "작업", limit=80)
        day = svc.date_value(self.query.get("date"), "날짜", optional=True)
        records = self.conn.execute("""
            SELECT at, actor_name, actor_role, action, entity, entity_id, detail_json FROM audit_log
            WHERE (? = '' OR action = ?) AND (? IS NULL OR substr(at, 1, 10) = ?)
            ORDER BY id DESC LIMIT 200
        """, (action, action, day, day))
        rows = [(h(row["at"]), h(row["actor_name"] or "—"), h(row["actor_role"] or "—"), h(row["action"]),
                 h(row["entity"]), h(row["entity_id"]), h(row["detail_json"])) for row in records]
        broken = auth.verify_audit_chain(self.conn)
        chain = "감사 기록 연결이 정상입니다." if broken is None else f"감사 기록 {broken}번에서 연결 오류가 발견되었습니다."
        controls = (field("작업", input_box, "action", action, maxlength=80)
                    + field("날짜", input_box, "date", day, type="date")
                    + buttons(button("조회", class_="secondary")))
        body = panel("조회 조건", form(self.path, controls, method="get", class_="filters"))
        body += panel("최근 감사 기록", f'<p role="status">{h(chain)}</p>'
                      + table(("시간", "작업자", "역할", "작업", "대상", "번호", "변경 내역"), rows))
        return self.content("감사 기록", body, back="/")

    def home(self):
        summary = svc.dashboard(self.conn)
        schedule = table(("시간", "일정", "내용"), [
            (h(row["start_time"] or "—"), link(row["title"], f'/schedule/{row["id"]}'), h(row["content"]))
            for row in summary["schedules"]
        ], "오늘 등록된 일정이 없습니다.")
        birthdays = table(("성명", "축원번호"), [
            (h(row["name"]), link(row["chukwon_no"], f'/chukwon/{row["household_id"]}'))
            for row in summary["birthdays"]
        ], "오늘 등록된 양력 생일이 없습니다.")
        summary_html = metrics((("오늘 수입", money(summary["income"])), ("오늘 지출", money(summary["expense"])),
                                ("오늘 순액", money(summary["net"])), ("전체 행사 미수", money(summary["outstanding"]))))
        body = (
            panel("오늘의 집계", summary_html,
                  action=link("일일 결산", "/ledger/close", class_="text-link"))
            + '<div class="split">'
            + panel("오늘 일정", schedule, action=link("전체일정", "/schedule", class_="text-link"))
            + panel("오늘 생일 · 양력", birthdays)
            + "</div>"
        )
        if memorial_archive.live_workspace(self.conn):
            imported = []
            if self.user["role"] in auth.ROLE_POLICY[("memorial_archives", "GET")]:
                count = self.conn.execute("SELECT COALESCE(SUM(row_count), 0) FROM memorial_archive").fetchone()[0]
                if count:
                    imported.append(link(f"위패·등 접수 대장 {count:,}행", "/admin/temple-archive", class_="button"))
            if self.user["role"] in (auth.ADMIN, auth.CLERK):
                count = self.conn.execute("SELECT count(*) FROM bank_evidence WHERE ledger_id IS NULL").fetchone()[0]
                if count:
                    imported.append(link(f"이체 증빙 검토 대기 {count:,}건", "/ledger/bank-evidence", class_="button"))
            if imported:
                body = panel("이관 자료", buttons(*imported)) + body
        return self.content("업무 현황", body,
                            actions=link("축원입력", "/chukwon/new", class_="button primary"))

    def chukwon(self):
        query = self.query.get("q", "")
        criterion = self.query.get("field", "성명")
        kind = self.query.get("kind", "")
        address_status = self.query.get("address_status", "")
        sort = self.query.get("sort", "")
        partial = svc.flag(self.query.get("partial"))
        review_only = svc.flag(self.query.get("flags_review"))
        results = svc.search_households(self.conn, query, criterion, partial, kind, review_only=review_only,
                                       address_status=address_status, sort=sort)
        search = {"q": query, "field": criterion, "kind": kind, "address_status": address_status, "sort": sort,
                  "partial": "1" if partial else "", "flags_review": "1" if review_only else ""}
        page_size = 100
        last_page = max(1, (len(results) + page_size - 1) // page_size)
        requested = svc.number(self.query.get("page", "1"), "페이지", 1, 100_000)
        page = min(requested, last_page)
        offset = (page - 1) * page_size
        controls = (
            field("검색어", input_box, "q", query, autofocus=True, data_search=True, maxlength=200)
            + field("검색 기준", select_box, "field", svc.SEARCH_FIELDS, criterion)
            + field("신도 구분", select_box, "kind", (("", "전체신도"), *svc.HOUSEHOLD_KINDS), kind)
            + field("주소 조건", select_box, "address_status", svc.SEARCH_ADDRESS.items(), address_status)
            + field("세대 정렬", select_box, "sort", svc.SEARCH_ORDER.items(), sort)
            + check("partial", "검색어 포함으로 찾기", partial)
            + check("flags_review", "검토 필요", review_only)
            + buttons(button("검색", class_="primary"))
        )
        filters = form("/chukwon", controls, method="get", class_="filters")
        rows = []
        for row in results[offset:offset + page_size]:
            detail = f'/chukwon/{row["id"]}'
            address = "주소불명" if row["addr_unknown"] else row["road_addr"]
            for person in svc.members(self.conn, row["id"]):
                is_head = person["id"] == row["head_member_id"]
                name = link(person["name"], detail) + (" " + badge("대주") if is_head else "")
                if is_head and row["flags_review"]:
                    name += " " + badge("검토 필요")
                rows.append((link(row["chukwon_no"], detail), h(row["kind"]), name, h(person["relation"]),
                             h(format_birth(person)), h(person["mobile"] or row["mobile"] or row["phone"]),
                             h(address)))
        results_title = f"검색 결과 · {len(results)}세대"
        navigation = []
        if last_page > 1:
            for title, destination, visible in (
                ("첫 페이지", 1, page > 2), ("이전 페이지", page - 1, page > 1),
                ("다음 페이지", page + 1, page < last_page), ("마지막 페이지", last_page, page < last_page - 1),
            ):
                if visible:
                    navigation.append(link(title, url("/chukwon", page=destination, **search), class_="button"))
            navigation.append(f'<span class="hint">{page}/{last_page} 페이지</span>')
        body = panel("검색 조건", filters) + panel(results_title, table(
            ("축원번호", "구분", "성명", "관계", "생년월일", "연락처", "도로명주소"), rows, "찾는 축원이 없습니다."
        ) + (buttons("".join(navigation)) if navigation else ""))
        actions = link("축원입력", "/chukwon/new", class_="button primary")
        if self.user["role"] in auth.ROLE_POLICY[("member_export", "GET")]:
            actions += link("연락처 제외 Excel 내보내기", "/export/members.xlsx?contacts=0", class_="button secondary")
        if results:
            actions += link(
                "검색 결과 인쇄", url("/print", scope="search", show="1", q=query, field=criterion,
                                   member_kind=kind, partial=search["partial"], flags_review=search["flags_review"],
                                   address_status=address_status, search_order=sort),
                class_="button secondary",
            )
        if results and self.user["role"] in (auth.ADMIN, auth.CLERK):
            scope = {"source": "search", "search": "1", "stage": "handoff", **search}
            scope["search_order"] = scope.pop("sort")
            actions += form("/messages", "".join(hidden(key, value) for key, value in scope.items())
                            + button("검색 결과 문자 준비", class_="secondary"))
        return self.content("축원검색", body, actions=actions)

    def household_form(self, values, path, *, new=False, review_fields="", save_label="저장"):
        lookup = ""
        if self.user and self.user["role"] in auth.ROLE_POLICY[("saved_road_address_lookup", "GET")]:
            lookup = ('<details class="wide" data-road-lookup hidden><summary>저장 주소 찾기</summary>'
                      + field("저장 주소 검색", input_box, "road_lookup_query", type="search", maxlength=200,
                              placeholder="도로명 또는 우편번호 5자리", data_road_lookup_query=True)
                      + buttons(button("주소 검색", type="button", class_="secondary", data_road_lookup_submit=True))
                      + '<p role="status" data-road-lookup-status></p><div data-road-lookup-choices></div></details>')
        controls = (
            field("대주 성명", input_box, "head_name", values.get("head_name"), required=True, autofocus=True,
                                       maxlength=60) if new else ""
        )
        controls += (
            field("신도 구분", select_box, "kind", svc.HOUSEHOLD_KINDS, values.get("kind", "신도"),
                                         autofocus=not new)
            + field("지역번호", input_box, "area_code", values.get("area_code"), inputmode="numeric", maxlength=12)
            + field("전화번호", input_box, "phone", values.get("phone"), type="tel", maxlength=40)
            + field("휴대전화", input_box, "mobile", values.get("mobile"), type="tel", maxlength=40)
            + lookup
            + field("우편번호", input_box, "zipcode", values.get("zipcode"), inputmode="numeric",
                                        maxlength=5, pattern="[0-9]{5}")
            + field("도로명주소", input_box, "road_addr", values.get("road_addr"), maxlength=200)
            + field("상세주소", input_box, "addr_detail", values.get("addr_detail"), maxlength=200)
            + field("직장", input_box, "workplace", values.get("workplace"), maxlength=100)
            + field("직장주소", input_box, "workplace_address", values.get("workplace_address"), maxlength=200)
            + field("비고", textarea, "memo", values.get("memo"), maxlength=2000, rows=2, wide=True)
            + '<div class="checks">'
            + check("addr_unknown", "주소불명", svc.flag(values.get("addr_unknown")))
            + check("sms_ok", "문자 수신 동의", svc.flag(values.get("sms_ok")))
            + "</div>"
        )
        controls += '<p class="hint wide">우편번호와 도로명주소는 직접 입력할 수 있습니다.</p>'
        return form(path, review_fields + controls + buttons(button(save_label, class_="primary")), class_="form-grid")

    def saved_road_address_lookup(self):
        matches = self.attempt(lambda: svc.saved_road_addresses(self.conn, self.query.get("q"))) or []
        shown = matches[:svc.SAVED_ROAD_ADDRESS_LIMIT]
        message = self.error or (f"저장 주소 {len(shown)}건" if shown else "해당하는 저장 주소가 없습니다.")
        if len(matches) > len(shown):
            message += " 표시 범위를 좁히려면 도로명을 더 입력하세요."
        choices = "".join(
            button(f'{row["road_addr"]} · {row["zipcode"]}', type="button", class_="quiet",
                   data_road_result_zip=row["zipcode"], data_road_result_address=row["road_addr"])
            for row in shown
        )
        return self.error_status(), (f'<div data-road-lookup-response><p data-road-result-status>{h(message)}</p>'
                                     f'{choices}</div>')

    def household_changes(self):
        fields = bulk_fields(self.fields, "kind phone mobile zipcode road_addr addr_detail addr_unknown sms_ok memo")
        fields.update({key: self.fields[key] for key in svc.HOUSEHOLD_PROFILE_FIELDS if key in self.fields})
        return fields

    def household_continuation(self):
        data = self.query if self.fields is None else self.fields
        if not (data.get("source_household") or data.get("source_member")):
            return None
        household_id = svc.record_id(data.get("source_household"), "기존 축원")
        member_id = svc.record_id(data.get("source_member"), "기준 가족")
        household = svc.get_household(self.conn, household_id)
        member = svc.get_member(self.conn, household_id, member_id)
        nonce = secrets.token_hex(16) if self.fields is None else data.get("continuation_nonce", "")
        if not re.fullmatch(r"[0-9a-f]{32}", nonce):
            raise svc.RuleError("기준 가족에서 새 축원 초안을 다시 열어 주세요.")
        token = db.signed_review(self.conn, "household.continuation", [
            self.user["id"], household["id"], household["chukwon_no"], member["id"],
            member["reading_identity"], member["name"], member["mobile"], nonce,
        ])
        return household, member, nonce, token

    def household_new(self):
        continuation = self.household_continuation()
        values = self.fields or {}
        related = {}
        review_fields = intro = ""
        title, save_label, back = "축원입력", "저장", "/chukwon"
        if continuation:
            source, member, nonce, token = continuation
            related = {"source_household": source["id"], "source_member": member["id"], "continuation_nonce": nonce}
            if self.fields is None:
                values = {"head_name": member["name"], "mobile": member["mobile"]}
            source_path = f'/chukwon/{source["id"]}'
            back = f'{source_path}/member/{member["id"]}'
            intro = panel("기준 가족", metrics([("기존 축원", link(household_label(source), source_path)),
                                               ("가족", link(member["name"], back))]))
            review_fields = (hidden("source_household", source["id"]) + hidden("source_member", member["id"])
                             + hidden("continuation_nonce", nonce) + hidden("continuation_review", token))
            title, save_label = "새 축원 초안", "별도 축원 저장"

        if self.fields is not None:
            fields = self.household_changes()
            fields["kind"] = self.fields.get("kind", "신도")

            def save():
                if continuation:
                    supplied = self.fields.get("continuation_review", "")
                    if not re.fullmatch(r"[0-9a-f]{64}", supplied) or not hmac.compare_digest(supplied, token):
                        raise svc.RuleError("기준 가족 정보가 바뀌었습니다. 다시 확인해 주세요.")
                    if self.conn.execute("""
                        SELECT 1 FROM audit_log WHERE actor_id = ? AND action = 'household_new'
                        AND json_extract(CASE WHEN json_valid(detail_json) THEN detail_json ELSE '{}' END,
                                         '$.related.continuation_nonce') = ? LIMIT 1
                    """, (self.user["id"], nonce)).fetchone():
                        raise svc.RuleError("이 초안에서 새 축원을 이미 저장했습니다.")
                return svc.create_household(self.conn, self.fields.get("head_name"), **fields)

            household_id = self.attempt(save)
            if household_id is not None:
                saved = svc.get_household(self.conn, household_id)
                self.record_update("household", household_id, {}, saved,
                                   related={"member": saved["head_member_id"], **related})
                return self.redirect(f"/chukwon/{household_id}", "household-saved")
        editor = self.household_form(values, "/chukwon/new", new=True, review_fields=review_fields, save_label=save_label)
        return self.content(title, intro + panel("신규 축원", editor), back=back, status=self.error_status())

    def household(self, household_id, *, status=None):
        record = svc.get_household(self.conn, household_id)
        path = f"/chukwon/{household_id}"
        if self.fields is not None:
            fields = self.household_changes()
            self.attempt(lambda: svc.update_household(self.conn, household_id, **fields))
            if not self.error:
                self.record_update("household", household_id, record, svc.get_household(self.conn, household_id))
                return self.redirect(path, "household-saved")
        family = svc.members(self.conn, household_id)
        deceased = svc.spirits(self.conn, household_id)
        family_rows = []
        for row in family:
            edit_path = f'{path}/member/{row["id"]}'
            is_head = row["id"] == record["head_member_id"]
            change = "" if is_head else form(f"{edit_path}/head", button("대주변경", class_="quiet"),
                                            data_confirm="이 가족을 대주로 변경하시겠습니까?")
            family_rows.append((
                h(row["ord"]), h(row["relation"]), h(row["name"]) + (" " + badge("대주") if is_head else ""),
                h(row["dharma_name"] or "—"), h(format_birth(row)), h(row["mobile"] or "—"),
                buttons(link("수정", edit_path, class_="button quiet", aria_label=f'{row["name"]} 가족 수정'), change,
                        domain_links("member", subject=row["name"], household=household_id, member=row["id"])),
            ))
        spirit_rows = [
            (h(row["ord"]), h(row["name"]), h(row["bongwan"] or "—"), h(row["gender"] or "—"),
             h(row["bokwi_name"] or "—"), h(row["relation_to_bokwi"] or "—"),
             h(format_jesa(row)),
             buttons(link("수정", f'{path}/spirit/{row["id"]}', class_="button quiet",
                          aria_label=f'{row["name"]} 영가 수정'),
                     domain_links("spirit", subject=row["name"], household=household_id, spirit=row["id"])))
            for row in deceased
        ]
        overview = (
            '<p class="record-line">'
            f'<strong>{h(household_label(record))}</strong><span>입력일 {h(record["created_on"])}</span></p>'
        )
        if record["flags_review"]:
            overview += '<p class="alert" role="status">이전 버전에서 저장된 수신 동의·주소불명 값을 확인해 주세요</p>'
            if self.user and self.user["role"] in auth.ROLE_POLICY[("confirm_household_flags", "POST")]:
                token = svc.household_flag_token(self.conn, record, self.user["id"])
                overview += form(f"{path}/flags/confirm",
                                 hidden("review_token", token) + buttons(button("확인", class_="secondary")),
                                 data_confirm="현재 저장된 값을 확인합니다. 변경 사항이 있으면 먼저 저장해 주세요.")
        form_values = {**dict(record), **fields} if self.fields is not None else dict(record)
        body = panel("축원 기본 정보", overview + self.household_form(form_values, path))
        body += panel("가족사항", table(("순서", "관계", "이름", "법명(불명)", "생년월일", "휴대전화", "관리"), family_rows),
                      ident="family", action=link("가족입력", f"{path}/member/new", class_="button secondary"))
        body += panel("영가", table(("순서", "영가명", "본관", "성별", "복위", "복위와의 관계", "제사", "관리"),
                                  spirit_rows, "등록된 영가가 없습니다."), ident="spirits",
                      action=link("영가입력", f"{path}/spirit/new", class_="button secondary"))
        body += panel("이 축원 인쇄", buttons(
            link("영가축원문", url("/print/spirit-chukwon", household=household_id), class_="button secondary"),
            link("등표", url("/print/lamp", household=household_id), class_="button secondary"),
            link("엽서", url("/print/postcard", household=household_id), class_="button secondary"),
            link("편지", url("/print/letter", household=household_id), class_="button secondary"),
            link("인쇄 양식과 동참자 선택", url("/print", household=household_id, scope="selected", show="1"),
                 class_="button secondary"),
        ))
        body += form(f"{path}/delete", button("축원삭제", class_="danger"),
                     class_="footer-actions", data_confirm="축원과 가족·영가 자료를 삭제하시겠습니까?")
        actions = (
            link("미리보기(축원문)", url("/print/chukwon", household=household_id), class_="button secondary")
            + link("위패", url("/print/wipae", household=household_id), class_="button secondary")
            + link("기부금영수증 발급", url("/receipts/new", household=household_id), class_="button secondary")
            + link("기부금발급내역", url("/receipts", household=household_id), class_="button secondary")
            + link("동참/시주 조회", f"{path}/history", class_="button secondary")
            + domain_links("household", household=household_id)
            + link("행사접수", url("/intake", household=household_id), class_="button primary")
        )
        return self.content("축원문", body, actions=actions, back="/chukwon", status=status or self.error_status())

    def remove_household(self, household_id):
        self.attempt(lambda: svc.delete_household(self.conn, household_id))
        if self.error:
            self.fields = None
            return self.household(household_id, status=HTTPStatus.UNPROCESSABLE_ENTITY)
        self.record_write("household", household_id, "deleted")
        return self.redirect("/chukwon", "household-deleted")

    def confirm_household_flags(self, household_id):
        previous = svc.get_household(self.conn, household_id)
        supplied = self.fields.get("review_token", "")
        expected = svc.household_flag_token(self.conn, previous, self.user["id"])
        if not re.fullmatch(r"[0-9a-f]{64}", supplied) or not hmac.compare_digest(supplied, expected):
            self.error = "검토한 뒤 정보가 바뀌었습니다. 다시 확인해 주세요."
            self.fields = None
            return self.household(household_id, status=HTTPStatus.CONFLICT)
        svc.confirm_household_flags(self.conn, household_id)
        self.record_update("household", household_id, previous, svc.get_household(self.conn, household_id))
        return self.redirect(f"/chukwon/{household_id}", "flags-reviewed")

    def household_history(self, household_id):
        household = svc.get_household(self.conn, household_id)
        start, end = self.query.get("date", ""), self.query.get("end", "")
        activity = self.attempt(lambda: svc.household_activity(self.conn, household_id, start, end))
        if activity is not None:
            start, end = activity["start"], activity["end"]
        filters = (
            field("시작일", input_box, "date", start, type="date")
            + field("마지막 날", input_box, "end", end, type="date")
            + buttons(button("조회", class_="primary"), link("전체 기간", self.path, class_="button secondary"))
        )
        body = panel("조회 기간", form(self.path, filters, method="get", class_="filters")
                     + '<p class="hint">동참은 접수일, 납부는 입금일, 원장은 거래일로 조회합니다. 빈 날짜는 제한하지 않습니다.</p>')
        if activity is not None:
            payment_rows = [
                (link(f'{row["event_name"]} · {row["reg_no"]}번', f'/intake/{row["registration_id"]}'),
                 h(row["paid_on"]), h(money(row["amount"])), h(row["method"]),
                 badge(row["ledger_status"]), h(row["memo"])) for row in activity["payments"]
            ]
            body += panel("행사 동참", registration_table(activity["participation"], show_created_on=True))
            body += panel("회비 납부내역", table(("행사 · 접수번호", "입금일", "금액", "구분", "원장 상태", "내역"),
                                                payment_rows, "납부내역이 없습니다."))
            return_to = url(self.path, date=start, end=end)
            body += panel("시주 및 원장 내역", ledger_table(activity["ledger"], return_to), ident="history")
        return self.content(f'동참/시주 조회 · {household["head_name"]}', body, back=f"/chukwon/{household_id}",
                            status=self.error_status())

    def member_editor(self, household_id, person_id=None):
        household = svc.get_household(self.conn, household_id)
        base = f"/chukwon/{household_id}"
        path = f"{base}/member/{person_id or 'new'}"
        values = dict(svc.get_member(self.conn, household_id, person_id)) if person_id else {}
        if self.fields is not None:
            previous = values.copy()
            changes = bulk_fields(self.fields, "name relation calendar birth_y birth_m birth_d birth_hour mobile ord")
            changes.update({key: self.fields[key] for key in svc.MEMBER_PROFILE_FIELDS if key in self.fields})
            values.update(changes)
            saved = self.attempt(lambda: svc.save_member(self.conn, household_id, person_id, **changes))
            if saved is not None:
                self.record_update("member", saved, previous, svc.get_member(self.conn, household_id, saved),
                                   related={"household": household_id})
                return self.redirect_to_section(base, "member-saved", "family")
        controls = (
            field("성명", input_box, "name", values.get("name"), autofocus=True, required=True, maxlength=60)
            + field("법명(불명)", input_box, "dharma_name", values.get("dharma_name"), maxlength=60)
            + field("관계", input_box, "relation", values.get("relation"), required=True, maxlength=40,
                                       placeholder="예: 배우자")
            + field("음양", select_box, "calendar", (("양", "양력"), ("음", "음력")), values.get("calendar", "양"))
            + field("생년", input_box, "birth_y", values.get("birth_y"), type="number", min=1, max=9999)
            + field("생월", input_box, "birth_m", values.get("birth_m"), type="number", min=1, max=12)
            + field("생일", input_box, "birth_d", values.get("birth_d"), type="number", min=1, max=31)
            + field("생시", input_box, "birth_hour", values.get("birth_hour"), maxlength=40)
            + field("휴대전화", input_box, "mobile", values.get("mobile"), type="tel", maxlength=40)
            + field("순서", input_box, "ord", values.get("ord"), type="number", min=1, max=99999)
            + field("가족 비고", textarea, "family_note", values.get("family_note"), maxlength=2000, rows=2, wide=True)
            + buttons(button("저장", class_="primary"))
        )
        body = form(path, controls, class_="form-grid")
        if person_id and household["head_member_id"] != person_id:
            body += form(f"{path}/delete", button("삭제", class_="danger"), class_="footer-actions",
                         data_confirm="이 가족을 삭제하시겠습니까?")
        actions = ""
        if person_id and self.user["role"] in auth.ROLE_POLICY[("household_new", "POST")]:
            actions = link("새 축원 초안", url("/chukwon/new", source_household=household_id, source_member=person_id),
                           class_="button secondary")
        return self.content("가족수정" if person_id else "가족입력",
                            panel(household_label(household), body), actions=actions, back=f"{base}#family",
                            status=self.error_status())

    def member_action(self, household_id, person_id, action):
        if action == "head":
            mutation, notice = svc.change_head, "head-changed"
        else:
            mutation, notice = svc.delete_member, "member-deleted"
        self.attempt(lambda: mutation(self.conn, household_id, person_id))
        if self.error:
            self.fields = None
            return self.member_editor(household_id, person_id)
        if action == "head":
            self.record_write("household", household_id, "head_member_id", related={"member": person_id})
        else:
            self.record_write("member", person_id, "deleted", related={"household": household_id})
        return self.redirect_to_section(f"/chukwon/{household_id}", notice, "family")

    def spirit_editor(self, household_id, spirit_id=None):
        household = svc.get_household(self.conn, household_id)
        base = f"/chukwon/{household_id}"
        path = f"{base}/spirit/{spirit_id or 'new'}"
        values = dict(svc.get_spirit(self.conn, household_id, spirit_id)) if spirit_id else {}
        names = "name bongwan gender relation_to_bokwi bokwi_member_id death_date ord jesa_calendar jesa_month jesa_day"
        if self.fields is not None:
            previous = values.copy()
            changes = {name: self.fields[name] for name in names.split() if name in self.fields}
            if "jesa_calendar" in self.fields or "jesa_leap_month" in self.fields:
                changes["jesa_leap_month"] = self.fields.get("jesa_leap_month", "")
            values.update(changes)
            saved = self.attempt(lambda: svc.save_spirit(self.conn, household_id, spirit_id, **changes))
            if saved is not None:
                self.record_update("spirit", saved, previous, svc.get_spirit(self.conn, household_id, saved),
                                   related={"household": household_id})
                return self.redirect_to_section(base, "spirit-saved", "spirits")
        family = [("", "미지정")] + [(row["id"], row["name"]) for row in svc.members(self.conn, household_id)]
        controls = (
            field("영가명", input_box, "name", values.get("name"), autofocus=True, required=True, maxlength=60)
            + field("본관", input_box, "bongwan", values.get("bongwan"), maxlength=40)
            + field("성별", select_box, "gender", (("", "미지정"), "남", "여", "미상"), values.get("gender", ""))
            + field("복위와의 관계", input_box, "relation_to_bokwi", values.get("relation_to_bokwi"), maxlength=60)
            + field("복위", select_box, "bokwi_member_id", family, values.get("bokwi_member_id", ""))
            + field("사망일", input_box, "death_date", values.get("death_date"), type="date")
            + field("제사 달력", select_box, "jesa_calendar", svc.JESA_CALENDARS.items(), values.get("jesa_calendar", ""))
            + field("제사 월", input_box, "jesa_month", values.get("jesa_month"), type="number", min=1, max=12)
            + field("제사 일", input_box, "jesa_day", values.get("jesa_day"), type="number", min=1, max=31)
            + check("jesa_leap_month", "제사 윤달", svc.flag(values.get("jesa_leap_month")))
            + field("순서", input_box, "ord", values.get("ord"), type="number", min=1, max=99999)
            + buttons(button("저장", class_="primary"))
        )
        body = form(path, controls, class_="form-grid")
        if spirit_id:
            code = values["public_code"]
            body = f'<p>영가코드 {h(code)}</p>' + body
            body += buttons(link("이 영가 위패 미리보기", url("/spirits/print", code=code), class_="button"))
            body += form(f"{path}/delete", button("삭제", class_="danger"), class_="footer-actions",
                         data_confirm="이 영가를 삭제하시겠습니까?")
        body = panel(household_label(household), body)
        if spirit_id and self.fields is None and values["jesa_calendar"] and values["jesa_month"] and values["jesa_day"]:
            year = svc.number(self.query.get("occurrence_year", db.today().year), "기준 연도", 1, 9999)
            lookup = field("기준 연도", input_box, "occurrence_year", year, type="number", min=1, max=9999, required=True)
            lookup += buttons(button("확인", class_="secondary"))
            result = ""
            if "occurrence_year" in self.query:
                resolved, message = svc.jesa_occurrence(year, values["jesa_month"], values["jesa_day"],
                                                       values["jesa_calendar"], values["jesa_leap_month"])
                caption = f"양력 {resolved.isoformat()}" if resolved else message
                result = f'<p role="status">{h(caption)}</p>'
            body += panel("연도별 제사일 확인", form(path, lookup, method="get", class_="filters") + result)
        return self.content("영가수정" if spirit_id else "영가입력", body, back=f"{base}#spirits",
                            status=self.error_status())

    def remove_spirit(self, household_id, spirit_id):
        self.attempt(lambda: svc.delete_spirit(self.conn, household_id, spirit_id))
        if self.error:
            self.fields = None
            return self.spirit_editor(household_id, spirit_id)
        self.record_write("spirit", spirit_id, "deleted", related={"household": household_id})
        return self.redirect_to_section(f"/chukwon/{household_id}", "spirit-deleted", "spirits")

    def redirect_to_section(self, path, notice, section):
        return HTTPStatus.SEE_OTHER, url(path, notice=notice) + "#" + section

    def receipts(self):
        household_id = self.query.get("household", "")
        if household_id:
            household_id = svc.record_id(household_id, "축원")
            svc.get_household(self.conn, household_id)
        choices = [("", "전체 축원"), *((row["id"], household_label(row)) for row in svc.search_households(self.conn))]
        filters = field("축원", select_box, "household", choices, household_id, autofocus=True)
        sort = self.query.get("sort", "date")
        filters += field("정렬", select_box, "sort", (("date", "발급일순"), ("no", "발급번호순"),
                                                     ("amount", "금액순")), sort)
        filters += buttons(button("조회", class_="primary"))
        can_print = self.user["role"] in auth.ROLE_POLICY[("receipt_statement", "GET")]
        entries = [
            ((check("ids", f'{row["receipt_no"]} 명세서 선택', value=row["id"]),) if can_print else ())
            + (link(row["receipt_no"], f'/receipts/{row["id"]}/print'), h(row["year"]), h(row["donor_name"]),
               h(money(row["total"])), h(row["issued_on"]), badge("취소" if row["voided_at"] else "발급"))
            for row in svc.receipts(self.conn, household_id or None, sort=sort)
        ]
        body = panel("조회 조건", form("/receipts", filters, method="get", class_="filters"))
        headings = (("선택",) if can_print else ()) + ("일련번호", "기부 연도", "기부자", "금액", "발급일", "상태")
        listing = table(headings, entries, "발급한 기부금영수증이 없습니다.")
        if can_print and entries:
            listing = form("/receipts/statement", listing + buttons(button("기부자별 발급명세서", class_="primary")),
                           method="get", class_="stack-form")
        body += panel("발급내역", listing)
        return self.content("기부금영수증 발급내역", body, actions=link(
            "기부금영수증 발급", url("/receipts/new", household=household_id), class_="button primary"
        ), back=f"/chukwon/{household_id}" if household_id else None)

    def receipt_statement(self):
        from .domains import receipt_selection

        ids = svc.selection_tokens(self.query.get("ids", ()))
        filters = bulk_fields(self.query, "household year donor")
        try:
            rows = svc.donor_statement(self.conn, ids=ids, household_id=filters["household"],
                                       year=filters["year"], donor=filters["donor"], birth=self.query.get("birth"))
        except svc.DonorIdentifierChoice as exc:
            self.error = str(exc)
            links = "".join("<li>" + link(value, url("/receipts/statement", **filters, birth=value)) + "</li>"
                            for value in exc.identifiers)
            return self.content("기부자 식별번호 선택", panel("식별번호", f"<ul>{links}</ul>"),
                                back=url("/receipts", household=filters["household"]), status=422)
        issued, voided = [], []
        total = 0
        for row in rows:
            start, end = row["from_date"], row["to_date"]
            period = f"{start} ~ {end}" if start != end else start or "—"
            cells = (h(row["receipt_no"]), h(row["issued_on"]), h(period), h(money(row["total"])))
            if row["voided_at"]:
                voided.append(cells)
            else:
                issued.append(cells)
                total += row["total"]
        first = rows[0]
        identifier = svc.statement_identifier(first["donor_birth"])
        headings = ("발급번호", "발급일", "기부 기간", "금액")
        body = (
            '<article class="print-paper receipt-sheet"><h2>기부자별 발급명세서</h2>'
            '<p class="hint">연화사 시제품 · 견본</p>'
            '<dl class="print-details">'
            f'<div><dt>기부자 성명</dt><dd>{h(first["donor_name"])}</dd></div>'
            f'<div><dt>기부자 식별번호</dt><dd>{h(identifier or "기부자 식별번호 미기재")}</dd></div>'
            f'<div><dt>기부 연도</dt><dd>{h(first["year"])}</dd></div>'
            f'<div><dt>축원번호</dt><dd>{h(first["chukwon_no"])}</dd></div></dl><h3>발급 내역</h3>'
            + table(headings, issued, "합계에 포함할 발급 내역이 없습니다.")
            + f'<p class="receipt-total" role="group" aria-label="발급 합계">합계 <strong>{h(money(total))}</strong> '
              f'<span>금 {h(svc.korean_amount(total))}원정</span></p>'
        )
        if voided:
            body += '<h3>취소된 발급</h3>' + table(headings, voided)
        body += '<div class="receipt-sign"><p>연화사 <span class="seal">(직인)</span></p></div></article>'
        return self.print_document("기부자별 발급명세서 미리보기", receipt_selection.office_review(self) + body,
                                   url("/receipts", household=first["household_id"]))

    def receipt_new(self):
        from .domains import receipt_selection

        params = self.fields if self.fields is not None else self.query
        household_id = params.get("household", "")
        year = svc.number(params.get("year") or db.today().year, "기부 연도", 1900, 9999)
        household = svc.get_household(self.conn, svc.record_id(household_id, "축원")) if household_id else None
        choices = [("", "축원 선택"), *((row["id"], household_label(row)) for row in svc.search_households(self.conn))]
        filters = (
            field("축원", select_box, "household", choices, household_id, autofocus=True, required=True)
            + field("기부 연도", input_box, "year", year, type="number", min=1900, max=9999, required=True)
            + buttons(button("시주내역 조회", class_="primary"))
        )
        body = panel("발급 대상", form("/receipts/new", filters, method="get", class_="filters"))
        user_id = self.user["id"] if self.user else None
        conflict = False
        legacy_request = self.fields is not None and not any(
            key in params for key in ("selection_mode", "selection_stage")
        )
        if self.fields is not None:
            if household is None:
                raise svc.RuleError("발급할 축원을 골라 주세요.")
            if legacy_request:
                receipt_id = self.attempt(lambda: svc.issue_receipt(
                    self.conn, household["id"], year, params.get("ledger_ids", ()),
                    donor_name=params.get("donor_name"), donor_addr=params.get("donor_addr"),
                    donor_birth=params.get("donor_birth"),
                    donor_confirmed=params.get("donor_confirmed") == "1",
                    donor_review=params.get("donor_review", ""), user_id=user_id,
                ))
                if receipt_id is not None:
                    return receipt_selection.issued(self, receipt_id)
            else:
                response, conflict = receipt_selection.submit(self, household, year, params)
                if response is not None:
                    return response
        if household:
            entries = []
            checked = set(params.get("ledger_ids", ()))
            donations = svc.eligible_donations(self.conn, household["id"], year)
            for row in donations:
                value = str(row["id"])
                entries.append((
                    check("ledger_ids", f'{row["tx_date"]} {row["account_name"]} 선택', value in checked, value),
                    h(row["tx_date"]), h(row["account_name"]), h(svc.receipt_payer_label(row)),
                    h(row["memo"]), h(money(row["amount"]))
                ))
            eligible = table(("선택", "날짜", "구분", "입금자명", "내역", "금액"), entries,
                             "발급할 수 있는 수입 내역이 없습니다.")
            donor_name = params.get("donor_name", household["head_name"])
            donor_addr = params.get("donor_addr", address(household))
            supplied_id = params.get("donor_birth") or svc.MASKED_DONOR_ID
            try:
                donor_id = svc.masked_donor_id(supplied_id)
            except svc.RuleError:
                donor_id = None
            controls = (
                field("기부자 성명", input_box, "donor_name", donor_name,
                                             maxlength=60, required=True)
                + field("기부자 주소", input_box, "donor_addr", donor_addr,
                                              maxlength=400, wide=True)
                + field("기부자 식별번호 (뒷자리 가림)", input_box, "donor_birth",
                        donor_id or svc.MASKED_DONOR_ID, maxlength=14)
            )
            selected = [row for row in donations if str(row["id"]) in checked]
            confirmation = ""
            reviewed_name = donor_name or household["head_name"] or ""
            mismatches = svc.receipt_donor_mismatches(selected, reviewed_name)
            if legacy_request and donor_id and selected and (
                mismatches or params.get("donor_confirmed") == "1" or params.get("donor_review")
            ):
                label = ("납부자와 기부자가 다름을 확인했습니다" if mismatches
                         else "선택한 기부 내역과 기부자 정보를 확인했습니다")
                confirmation = check("donor_confirmed", label)
                confirmation += hidden("donor_review", svc.receipt_review_token(
                    self.conn, household["id"], year, selected, reviewed_name, donor_addr, donor_id, user_id
                ))
            if not legacy_request:
                controls += field(
                    "기부내용 표시 방식", select_box, "selection_mode", receipt_selection.MODES.items(),
                    params.get("selection_mode", receipt_selection.PER_ITEM),
                    hint="발급 가능 전체 합계는 현재 축원과 기부 연도의 발급 가능 내역을 모두 포함합니다.",
                    wide=True,
                )
            body += panel("기부내용선택", form(
                "/receipts/new", hidden("household", household["id"]) + hidden("year", year)
                + f'<div class="form-grid">{controls}</div>' + eligible + confirmation
                + buttons(button("발급" if legacy_request else "기부 내용 검토", class_="primary")),
                class_="stack-form",
            ) if entries else eligible)
        return self.content("기부금영수증 발급", body, back=url("/receipts", household=household_id),
                            status=HTTPStatus.CONFLICT if conflict else self.error_status())

    def receipt_preview(self, receipt_id):
        from .domains import receipt_selection

        receipt = svc.get_receipt(self.conn, receipt_id)
        target = url("/receipts", household=receipt["household_id"])
        items = svc.receipt_items(self.conn, receipt_id)
        mode = receipt_selection.issued_mode(self.conn, receipt_id)
        # Needs confirmation (EV-106, EV-110, 자료실 data1 55번). 법정 양식 및 필수 항목.
        watermark = '<strong class="void-watermark">취소</strong>' if receipt["voided_at"] else ""
        details = [
            ("일련번호", receipt["receipt_no"]), ("기부 연도", receipt["year"]),
            ("기부자 성명", receipt["donor_name"]), ("기부자 주소", receipt["donor_addr"] or "주소불명"),
            ("주민등록번호", receipt["donor_birth"] if re.fullmatch(r"(?:[0-9]{6}|[*]{6})-[*]{7}", receipt["donor_birth"])
             else svc.MASKED_DONOR_ID), ("기부금 단체", "연화사"),
            ("단체 주소", "가상시 연꽃로 1"), ("고유번호", "000-00-00000"),
        ]
        if mode != receipt_selection.PER_ITEM:
            details.append(("표시 방식", receipt_selection.MODES[mode]))
        details_html = "".join(f"<div><dt>{h(label)}</dt><dd>{h(value)}</dd></div>" for label, value in details)
        total = f'금 {svc.korean_amount(receipt["total"])}원정'
        body = (
            f'<article class="print-paper receipt-sheet">{watermark}<h2>기부금영수증</h2>'
            f'<p class="hint">연화사 시제품 · 견본</p><dl class="print-details">{details_html}</dl>'
            '<h3>기부내용</h3>' + receipt_selection.display_table(items, mode)
            + f'<p class="receipt-total">합계 <strong>{h(money(receipt["total"]))}</strong> <span>{h(total)}</span></p>'
            + f'<div class="receipt-sign"><p>발급일 <time>{h(receipt["issued_on"])}</time></p>'
              '<p>연화사 <span class="seal">(직인)</span></p></div>'
        )
        if receipt["voided_at"]:
            body += (f'<p class="receipt-cancel">취소일 {h(receipt["voided_at"][:10])}'
                     f' · 취소 사유 {h(receipt["void_reason"])}</p>')
        body += "</article>"
        if mode != receipt_selection.PER_ITEM:
            body += '<div class="no-print">' + panel(
                "포함된 기부 내역", receipt_selection.display_table(items, receipt_selection.PER_ITEM)
            ) + "</div>"
        voided = bool(receipt["voided_at"])
        if voided:
            # Round 9 contract: a cancelled receipt stays viewable but cannot be printed (K21 guard).
            body = f'<div class="print-stack no-print">{body}</div>'
        if not voided:
            controls = (
                field("취소 사유", input_box, "reason", (self.fields or {}).get("reason"), required=True, maxlength=200)
                + buttons(button("영수증 취소", class_="danger"))
            )
            body += '<div class="no-print receipt-controls">' + panel("발급 취소", form(
                f"/receipts/{receipt_id}/void", controls, class_="filters",
                data_confirm="이 영수증을 취소하시겠습니까?"
            )) + "</div>"
        return self.print_document("기부금영수증 미리보기", body, target, status=self.error_status(),
                                   printable=not voided)

    def receipt_void(self, receipt_id):
        previous = svc.get_receipt(self.conn, receipt_id)
        self.attempt(lambda: svc.void_receipt(self.conn, receipt_id, self.fields.get("reason")))
        if self.error:
            return self.receipt_preview(receipt_id)
        self.record_update("receipt", receipt_id, previous, svc.get_receipt(self.conn, receipt_id), RECEIPT_AUDIT_VALUES)
        return self.redirect(f"/receipts/{receipt_id}/print", "receipt-voided")

    def print_hub(self):
        from .domains import household_print

        show = self.query.get("show") == "1"
        if self.query.get("kind") and not show:
            kind = svc.choice(self.query["kind"], "인쇄 양식", PRINT_KINDS)
            params = household_print.scope_params(self.query)
            if kind in household_print.POSTAL_PAPERS:
                params = household_print.postal_scope(self.query)
                params["paper"] = household_print.postal_paper(self.query, kind)
            elif kind == "lamp":
                params.update(household_print.lantern_options(self.query))
            return self.redirect(f"/print/{kind}", **params)
        groups = [(row["id"], row["name"]) for row in svc.modum_groups(self.conn)]
        events = [(row["id"], f'{row["year"]} · {row["name"]}') for row in svc.events(self.conn)]
        scope = household_print.source_scope(self.query)
        selected_format = self.query.get("kind") or self.query.get("format", "chukwon")
        controls = (
            field("대상", select_box, "scope", PRINT_SCOPES, scope, autofocus=True, data_print_scope=True)
            + field("양식", select_box, "kind", PRINT_KINDS.items(), selected_format, data_print_format=True)
            + field("모듬", select_box, "modum", (("", "모듬 선택"), *groups), self.query.get("modum"),
                                     data_print_target="modum")
            + field("행사", select_box, "event", (("", "행사 선택"), *events), self.query.get("event"),
                                     data_print_target="event")
            + field("축원번호", input_box, "numbers", self.query.get("numbers"), placeholder="예: 000001, 000002",
                                        data_print_target="selected")
        )
        params = household_print.scope_params(self.query)
        controls += "".join(hidden(key, params[key]) for key in ("household", "household_ids", "ids") if key in params)
        if selected_format in household_print.POSTAL_PAPERS and self.query.get("paper"):
            controls += hidden("paper", household_print.postal_paper(self.query, selected_format))
        controls += household_print.filter_controls(self.query)
        lantern_options = household_print.lantern_options(self.query if selected_format == "lamp" else {})
        controls += ('<fieldset class="wide" data-lantern-options><legend>등표 인쇄 설정</legend>'
                     + '<div class="form-grid">' + household_print.lantern_controls(lantern_options)
                     + "</div></fieldset>")
        if params.get("household"):
            household_id = svc.record_id(params["household"], "축원")
            svc.get_household(self.conn, household_id)
            controls += household_print.personal_controls(self.conn, household_id, self.query)
        controls += buttons(button("대상 확인", name="show", value=1, class_="secondary"),
                            button("미리보기", class_="primary"))
        body = panel("인쇄 대상과 양식", form("/print", controls, method="get", class_="form-grid"))
        if show:
            selected = self.attempt(lambda: household_print.select(self.conn, self.query))
            if selected is not None:
                body += household_print.matched_panel(selected)
        return self.content("전체신도 인쇄", body, status=self.error_status())

    def print_document(self, title, body, back, *, status=200, printable=True):
        return self.content(title, body, back=back, status=status, print_view=True, actions=button(
            "인쇄", type="button", class_="primary", data_print_button=True, autofocus=True, disabled=not printable
        ))

    def print_preview(self, kind):
        from .domains import household_print

        selection = household_print.select(self.conn, self.query)
        households, event_id, scope = selection.households, selection.event_id, selection.scope
        options = {}
        if kind == "lamp":
            options = household_print.lantern_options(self.query)
            cards = household_print.lantern_cards(
                self.conn, selection, options, self.office["office_name"],
                sort_households=(bool(self.query.get("sort") or self.query.get("search_order"))
                                 or self.query.get("direction") == "desc"),
            )
        elif kind == "labels":
            cards = household_print.label_cards(households)
        elif kind == "envelope":
            cards = household_print.envelope_cards(households)
        elif kind == "roster":
            cards = household_print.roster_card(self.conn, selection)
        elif kind == "dues-card":
            cards = household_print.dues_cards(self.conn, selection)
        else:
            cards = self.print_household_cards(kind, selection)
        stack = "print-stack lamp-print-stack" if kind == "lamp" else "print-stack"
        body = f'<div class="{stack}">' + "".join(cards) + "</div>" if cards else panel(
            "인쇄 대상", '<p class="empty">선택한 조건에 인쇄할 자료가 없습니다.</p>'
        )
        if kind == "lamp":
            body = household_print.lantern_preview_controls(self.query, options) + body
        if any(key in self.query for key in options) or household_print.expanded_scope(self.query, selection):
            params = household_print.scope_params(self.query)
            params.update(scope=scope, format=kind, show="1", **options)
            back = url("/print", **params)
        elif selection.household_id is not None and len(households) == 1 and scope == "selected":
            back = f"/chukwon/{selection.household_id}"
        else:
            numbers = ", ".join(row["chukwon_no"] for row in households) if scope == "selected" else ""
            back = url("/print", scope=scope, format=kind, modum=self.query.get("modum"),
                       event=event_id, numbers=numbers)
        return self.print_document(f"{PRINT_KINDS[kind]} 미리보기", body, back, printable=bool(cards))

    def memorial_mail(self):
        from .domains import memorial_directory

        return memorial_directory.mailing(self)

    def print_household_cards(self, kind, selection):
        from .domains import household_print

        households, event_id = selection.households, selection.event_id
        prayer = household_print.prayer_line(selection)
        spirit_ids = None
        if kind != "chukwon" and event_id is not None:
            spirit_ids = {person["spirit_id"] for row in svc.active_registrations(self.conn, event_id)
                          for person in svc.participants(self.conn, row["id"]) if person["spirit_id"] is not None}
        cards = []
        for row in households:
            if kind in ("chukwon", "combined"):
                people = [person for person in svc.members(self.conn, row["id"])
                          if not selection.limited or person["id"] in selection.member_ids]
                if kind == "chukwon" and selection.limited and not people:
                    continue
                family_list = "".join(f"<li>{h(print_name(person))}</li>" for person in people)
                memorial_list = ""
                if kind == "combined":
                    spirits = [person for person in svc.spirits(self.conn, row["id"])
                               if (spirit_ids is None or person["id"] in spirit_ids)
                               and (not selection.limited or person["id"] in selection.spirit_ids)]
                    if selection.limited and not people and not spirits:
                        continue
                    if spirits:
                        names = "".join(f'<li>{h(person["name"])} · 복위 {h(person["bokwi_name"] or row["head_name"])}</li>'
                                        for person in spirits)
                        memorial_list = f"<h3>영가</h3><ul>{names}</ul>"
                family = f"<h3>가족</h3><ul>{family_list}</ul>" if family_list else ""
                cards.append(
                    f'<article class="print-paper chukwon-sheet"><h2>{h(PRINT_KINDS[kind])}</h2>'
                    f'<p>축원번호 {h(row["chukwon_no"])}</p><p>주소 {h(address(row) or "주소불명")}</p>'
                    f'<p>대주 {h(row["head_name"])}</p>{prayer}{family}{memorial_list}</article>'
                )
                continue
            spirits = [spirit for spirit in svc.spirits(self.conn, row["id"])
                       if (spirit_ids is None or spirit["id"] in spirit_ids)
                       and (not selection.limited or spirit["id"] in selection.spirit_ids)]
            if kind == "wipae":
                cards.extend(
                    f'<article class="print-paper tablet-card"><h2>故 {h(spirit["name"])} 영가</h2>'
                    f'<p>복위 {h(spirit["bokwi_name"] or row["head_name"])}</p></article>' for spirit in spirits
                )
            elif spirits:
                names = "".join(
                    f'<li><strong>{h(spirit["name"])}</strong> '
                    f'<span>복위 {h(spirit["bokwi_name"] or row["head_name"])}</span></li>'
                    for spirit in spirits
                )
                cards.append(
                    '<article class="print-paper chukwon-sheet"><h2>영가축원문</h2>'
                    f'<p>축원번호 {h(row["chukwon_no"])}</p>'
                    f'{prayer}<h3>영가</h3><ul>{names}</ul></article>'
                )
        return cards

    def birthdays(self):
        from .domains.birthday_greetings import PATH as PRESETS, filter_controls

        scope = self.attempt(lambda: birthday_lists.search_scope(self.query))
        rows = self.attempt(lambda: birthday_lists.find(self.conn, scope)) if scope is not None else []
        dated = birthday_lists.dated_scope(scope or {})
        controls = filter_controls(self.query, include_year=True) + buttons(button("검색", class_="primary"))
        filters = form("/birthdays", controls, method="get", class_="form-grid")
        entries = [
            (check("member_ids", f'{row["name"]} 선택', value=birthday_lists.occurrence_key(row, dated)),
             link(row["chukwon_no"], f'/chukwon/{row["household_id"]}'), h(row["name"]), h(row["relation"]),
             h(row["birthday_date"] if dated else format_birth(row)), h(row["age"] if row["age"] is not None else "—"))
            for row in rows or ()
        ]
        body = panel("생일자 조건설정", filters + '<p class="hint">나이는 생일이 속한 연도의 세는 나이입니다. '
                     '달력 기준에서는 음력 생일을 실제 양력 날짜로 표시합니다.</p>')
        results = table(("선택", "축원번호", "이름", "관계", "생일", "나이"), entries, "해당하는 생일자가 없습니다.")
        carried = "".join(hidden(key, value) for key, value in (scope or {}).items())
        body += panel(f"검색 결과 · {len(entries)}명", form(
            "/birthdays/letter", carried + results + buttons(button("생일 편지 미리보기", class_="primary")),
            method="get", class_="stack-form"
        ) if entries else results)
        if scope is not None and self.user["role"] in (auth.ADMIN, auth.CLERK):
            start = scope.get("start") or scope.get("end") or scope.get("start_on", "")[5:]
            audience = scope if start else {**scope, "whole_year": "1"}
            if entries:
                body += buttons(domain_links("birthday_list", month=int(start[:2]) if start else 1,
                                             filters="&" + urlencode(audience)))
            recurring = {key: value for key, value in scope.items() if key in birthday_lists.LABELS and key != "year"}
            body += buttons(
                link("반복 인사 조건 저장", url(PRESETS, **recurring), class_="button secondary"),
                link("저장된 반복 인사", PRESETS, class_="button quiet"),
            )
        return self.content("생일관리", body, status=self.error_status())

    def birthday_letters(self):
        editing = self.fields is not None
        params = self.fields if editing else self.query
        scope = birthday_lists.search_scope(params)
        dated = birthday_lists.dated_scope(scope)
        selection = params.get("member_ids", ()) or params.get("ids", "")
        ids = (set(svc.selection_tokens(selection)) if dated
               else set(map(str, svc.selected_ids(selection, "생일자"))))
        if not ids:
            self.error = "편지를 인쇄할 생일자를 하나 이상 선택해 주세요."
            if editing:
                self.query = scope
            return self.birthdays()
        rows = [row for row in birthday_lists.find(self.conn, scope)
                if birthday_lists.occurrence_key(row, dated) in ids]
        if len(rows) != len(ids):
            raise svc.NotFound("선택한 생일자 중 찾을 수 없는 자료가 있습니다.")
        back = url("/birthdays", **scope)
        title = "생일 편지 미리보기"
        can_edit = self.user["role"] in auth.ROLE_POLICY[("birthday_letters", "POST")]
        review = ""
        if can_edit:
            recipients = [[birthday_lists.occurrence_key(row, dated), row["reading_identity"], row["household_id"],
                           row["chukwon_no"], row["name"], row["calendar"], row["birthday_date"], row["age"]]
                          for row in rows]
            review = db.signed_review(self.conn, "birthday.letter", [
                self.user["id"], self.session_token, scope, recipients,
            ])
            if editing and not hmac.compare_digest(review.encode("ascii"),
                                                  self.fields.get("letter_review", "").encode("utf-8")):
                self.error = "생일자 정보나 로그인 상태가 바뀌었습니다. 목록에서 다시 편지를 열어 주세요."
                return self.print_document(title, "", back, status=409, printable=False)
        raw_body = self.fields.get("letter_body", "") if editing else ""
        letter_body = self.attempt(lambda: birthday_lists.literal_letter_body(raw_body))
        editor = ""
        if can_edit:
            carried = hidden("letter_review", review) + "".join(hidden(key, value) for key, value in scope.items()) + "".join(
                hidden("member_ids", birthday_lists.occurrence_key(row, dated)) for row in rows
            )
            # HTML consumes one leading line feed when parsing a textarea.
            editor_value = "\n" + (letter_body or "")
            controls = carried + field(
                "편지 본문", textarea, "letter_body", editor_value, rows=5, wide=True,
                maxlength=birthday_lists.LETTER_BODY_LIMIT,
                hint="비워 두면 연령별 기본 문구를 사용합니다.",
            ) + buttons(button("작성한 편지 미리보기", class_="primary"))
            editor = (f'<details class="no-print"{" open" if editing else ""}><summary>축하편지 편집</summary>'
                      + form("/birthdays/letter", controls, class_="form-grid") + '</details>')
        if letter_body is None:
            return self.print_document(title, editor, back, status=self.error_status(), printable=False)
        office_contact = " · ".join(filter(None, (self.office["office_address"], self.office["office_phone"])))
        contact_html = f'<p>{h(office_contact)}</p>' if office_contact else ""
        cards = []
        for row in rows:
            age = row["age"]
            if age is not None and age < 20:
                wish = "좋아하는 일을 찾아가는 하루하루에 기쁨과 든든한 인연이 함께하기를 바랍니다."
            elif age is not None and age >= 65:
                wish = f'늘 건강하시고 평안한 날들이 이어지기를 {self.office["office_name"]}에서 기원합니다.'
            else:
                wish = "새로운 한 해에도 하시는 일마다 평안과 좋은 인연이 함께하기를 기원합니다."
            message = letter_body or f"생일을 맞으신 것을 축하드립니다. {wish}"
            calendar = "음력" if row["calendar"] == "음" else "양력"
            age_text = f" · {age}세" if age is not None else ""
            birthday = (h(row["birthday_date"]) if dated
                        else f'{calendar} {h(row["birth_m"])}월 {h(row["birth_d"])}일')
            cards.append(
                '<article class="print-paper birthday-letter"><h2>생일을 축하합니다</h2>'
                f'<p><strong>{h(row["name"])} 님</strong>{h(age_text)}</p>'
                f'<p>{birthday}</p>'
                f'<p class="birthday-letter-body">{h(message)}</p><p>{h(self.office["office_name"])} 합장</p>'
                f'{contact_html}</article>'
            )
        return self.print_document(title, editor + '<div class="print-stack">' + "".join(cards) + "</div>", back)

    def modum_review(self, criteria, group_id, target):
        group = svc.get_modum(self.conn, self.fields.get("group"))
        action = self.fields.get("action")
        selection = self.fields.get("household_ids", ())
        scope = {"filters": criteria, "source_group": group_id}
        existing, chosen, changed = svc.plan_modum_members(self.conn, group["id"], selection, action, **scope)
        review = db.signed_review(self.conn, "modum.change", [
            self.user["id"], group["id"], group["name"], action, sorted(existing), sorted(chosen),
        ])
        confirmation = self.fields.get("review_token", "")
        if confirmation:
            if not re.fullmatch(r"[0-9a-f]{64}", confirmation) or not hmac.compare_digest(confirmation, review):
                raise svc.RuleError("모듬 소속이나 대상이 바뀌었습니다. 다시 검토해 주세요.")
            count = svc.set_modum_members(self.conn, group["id"], selection, action, **scope)
            adding = action in ("add", "add-matching")
            self.record_write("modum", group["id"], "household_id",
                              related={"added": sorted(changed) if adding else [],
                                       "removed": [] if adding else sorted(changed)})
            return self.redirect("/modum", "modum-changed", count=count, modum=group_id, target=target, **criteria)

        back = url("/modum", modum=group_id, target=target, **criteria)
        controls = hidden("group", group["id"]) + hidden("action", action) + hidden("review_token", review)
        if action in ("add", "remove"):
            controls += "".join(hidden("household_ids", household_id) for household_id in sorted(chosen))
        controls += buttons(button("변경 확정", class_="primary"), link("취소", back, class_="button secondary"))
        summary = metrics([("모듬", h(group["name"])), ("작업", h(MODUM_ACTIONS[action])),
                           ("대상 축원", f"{len(chosen):,}세대"), ("변경될 소속", f"{len(changed):,}세대")])
        return self.content("모듬 소속 변경 확인", panel("변경 검토", summary + form(back, controls)), back=back)

    def modum_delete_households(self):
        title = "지정축원 일괄삭제 검토"
        changed = "축원이나 모듬 소속이 바뀌었습니다. 삭제 대상을 다시 검토해 주세요."
        criteria = svc.modum_filter_values(self.query)
        source_group = self.query.get("modum", "")
        scope = {"modum": source_group, "target": self.query.get("target", ""), **criteria}
        back = url("/modum", **scope)
        stage = svc.choice(self.fields.get("stage"), "삭제 작업", ("review", "confirm"))
        confirming = stage == "confirm"
        try:
            if self.fields.get("scope") != "selected":
                raise svc.RuleError("현재 목록에서 직접 선택한 축원만 삭제할 수 있습니다.")
            plan = modum_deletion.review(self.conn, self.fields.get("household_ids", ()), criteria, source_group)
        except svc.RuleError as exc:
            self.error = changed if confirming else str(exc)
            return self.content(title, "", back=back, status=409 if confirming else 422)

        candidates = plan["candidates"]
        blocked = any(candidate["blocker"] for candidate in candidates)
        if blocked:
            self.error = "아래 이력이 있어 선택한 축원을 일괄삭제할 수 없습니다."
        token = ""
        ids = [candidate["household"]["id"] for candidate in candidates]
        if not blocked:
            token = db.signed_review(self.conn, "modum.household_deletion", [
                self.user["id"], self.session_token, scope, plan,
            ])
        if confirming:
            supplied = self.fields.get("review_token", "")
            if blocked or not re.fullmatch(r"[0-9a-f]{64}", supplied) or not hmac.compare_digest(supplied, token):
                self.error = changed
            else:
                try:
                    deleted = modum_deletion.apply(self.conn, ids)
                except (svc.RuleError, sqlite3.IntegrityError):
                    self.error = "연결된 기록을 보존하기 위해 삭제를 중단했습니다. 선택한 축원은 모두 유지됩니다."
                else:
                    self.record_write("household", None, "deleted", related={"deleted": deleted})
                    return self.redirect("/modum", "modum-households-deleted", count=len(deleted), **scope)

        items = [
            (link(candidate["household"]["chukwon_no"], f'/chukwon/{candidate["household"]["id"]}'),
             h(candidate["household"]["head_name"]), h(len(candidate["members"])), h(len(candidate["spirits"])),
             h(" · ".join(group["name"] for group in candidate["memberships"]) or "—"),
             h(candidate["blocker"] or "삭제 가능"))
            for candidate in candidates
        ]
        body = table(("축원번호", "대주", "가족 행", "영가 행", "모듬", "확인 결과"), items)
        if token and not confirming:
            controls = (hidden("scope", "selected") + hidden("stage", "confirm") + hidden("review_token", token)
                        + "".join(hidden("household_ids", household_id) for household_id in ids)
                        + buttons(button("영구 삭제 확정", class_="danger")))
            body += '<p class="notice">선택한 축원과 그 가족·영가 자료를 영구 삭제합니다.</p>'
            body += form(url(modum_deletion.PATH, **scope), controls,
                         data_confirm=f"선택한 축원 {len(ids)}세대를 영구 삭제하시겠습니까?")
        return self.content(title, panel(f"선택한 축원 · {len(ids)}세대", body),
                            back=back, status=409 if confirming else self.error_status())

    def modum(self):
        criteria = svc.modum_filter_values(self.query)
        group_id = self.query.get("modum", "")
        target = self.query.get("target", "")
        if self.query.get("preset"):
            target = str(svc.record_id(self.query["preset"], "모듬"))
            criteria, group_id = svc.saved_modum_filters(self.conn, target), ""
        path = url("/modum", modum=group_id, target=target, **criteria)
        if self.fields is not None:
            if self.fields.get("action") == "save-filter":
                saved = self.attempt(lambda: svc.save_modum_filters(self.conn, self.fields.get("group"), criteria))
                if saved is not None:
                    self.record_write("modum", saved, "filter_json")
                    return self.redirect("/modum", "modum-filter-saved", preset=saved)
            else:
                response = self.attempt(lambda: self.modum_review(criteria, group_id, target))
                if response is not None:
                    return response

        groups = svc.modum_groups(self.conn)
        choices = [(row["id"], row["name"]) for row in groups]
        is_admin = self.user["role"] == auth.ADMIN
        can_change = self.user["role"] in (auth.ADMIN, auth.CLERK)
        group_rows = [
            (link(row["name"], url("/modum", modum=row["id"], **criteria)),
             f'{row["count"]:,}세대', f'{row["mailing_count"]:,}건',
             link("조건 불러오기", url("/modum", preset=row["id"])) if row["has_filter"] else "—",
             link("이름 바꾸기", f'/modum/settings/{row["id"]}') if is_admin else "")
            for row in groups
        ]
        filters = (
            hidden("target", target)
            + field("대주·가족 성명", input_box, "q", criteria["q"], autofocus=True, data_search=True, maxlength=200)
            + field("모듬", select_box, "modum", (("", "전체신도"), *choices), group_id)
            + field("신도 구분", select_box, "kind", (("", "전체"), *svc.HOUSEHOLD_KINDS), criteria["kind"])
            + field("주소 조건", select_box, "address", (("", "전체"), ("known", "우편 주소 있음"),
                    ("unknown", "우편 주소 없음")), criteria["address"])
            + field("소속 조건", select_box, "membership", (("", "전체"), ("grouped", "모듬 소속 있음"),
                    ("ungrouped", "모듬 소속 없음")), criteria["membership"])
            + buttons(button("검색", class_="primary"))
        )
        rows = svc.modum_search(self.conn, criteria, group_id)
        selected = set(svc.selection_tokens((self.fields or {}).get("household_ids", ())))
        entries = [
            (check("household_ids", f'{row["head_name"]} 선택', str(row["id"]) in selected, row["id"]),
             link(row["chukwon_no"], f'/chukwon/{row["id"]}'), h(row["head_name"]), h(row["kind"]),
             h(address(row) or "주소불명"))
            for row in rows
        ]
        body = panel("모듬별 현황", table(("모듬", "소속 축원", "우편물수", "저장한 검색", ""),
                                       group_rows, "등록된 모듬이 없습니다."))
        body += panel("검색 조건", form("/modum", filters, method="get", class_="filters"))
        if can_change and choices and any(criteria.values()):
            save_filter = (field("검색 조건을 저장할 모듬", select_box, "group", (("", "모듬 선택"), *choices),
                                 target or group_id, required=True, ident="modum-filter-group")
                           + buttons(button("검색 조건 저장", name="action", value="save-filter")))
            body += panel("검색 조건 재사용", form(path, save_filter, class_="filters"))
        results = table(("선택", "축원번호", "대주", "신도 구분", "주소"), entries, "해당하는 축원이 없습니다.")
        if entries:
            change_controls = (
                field("변경할 모듬", select_box, "group", (("", "모듬 선택"), *choices),
                      (self.fields or {}).get("group") or target or group_id, ident="modum-change-group")
                + buttons(
                    button("모듬에 추가", name="action", value="add", class_="primary"),
                    button("모듬에서 빼기", name="action", value="remove"),
                    button("검색 결과 전체 추가", name="action", value="add-matching", data_all_matches=True),
                )
            ) if can_change else ""
            use_controls = buttons(
                button("선택 축원문 인쇄", formaction="/print/chukwon", formmethod="get", data_selection_action=True),
                button("선택 라벨 인쇄", formaction="/print/labels", formmethod="get", data_selection_action=True),
                button("문자 보관함에 담기", formaction="/sms", formmethod="get", data_selection_action=True),
                button("지정축원 일괄삭제", name="stage", value="review", class_="danger",
                       formaction=url(modum_deletion.PATH, modum=group_id, target=target, **criteria),
                       data_selection_action=True) if is_admin else "",
            )
            results = form(
                path, hidden("scope", "selected") + results
                + (f'<div class="filters">{change_controls}</div>' if change_controls else "") + use_controls,
                class_="stack-form",
                data_selection_form=True
            )
        body += panel(f"검색 결과 · {len(entries)}세대", results)
        if group_id.isdigit():
            controls = domain_links("modum_group", modum=group_id)
            if can_change:
                controls += link("모듬 전체 Excel", f"/modum/{group_id}/export.xlsx", class_="button secondary")
                clear = hidden("group", group_id) + button("모듬 소속 전체 해제", name="action", value="clear")
                body += panel("모듬 작업", buttons(controls) + form(path, clear))
            elif controls:
                body += buttons(controls)
        actions = link("새 모듬", "/modum/settings/new", class_="button primary") if is_admin else ""
        return self.content("모듬관리", body, actions=actions, status=self.error_status())

    def modum_settings(self, group_id=None):
        group = dict(svc.get_modum(self.conn, group_id)) if group_id else {}
        name = group.get("name", "")
        if self.fields is not None:
            name = self.fields.get("name", "")
            saved = self.attempt(lambda: svc.save_modum(self.conn, name, group_id, self.fields.get("original_name")))
            if saved is not None:
                self.record_update("modum", saved, group, svc.get_modum(self.conn, saved), ("name",))
                return self.redirect("/modum", "modum-saved", modum=saved)
        action = f"/modum/settings/{group_id or 'new'}"
        controls = (hidden("original_name", group.get("name", ""))
                    + field("모듬명", input_box, "name", name, required=True, maxlength=60, autofocus=True)
                    + buttons(button("저장", class_="primary")))
        return self.content("모듬 이름 바꾸기" if group_id else "새 모듬",
                            panel("모듬 설정", form(action, controls, class_="form-grid")),
                            back="/modum", status=self.error_status())

    def modum_export(self, group_id):
        group = svc.get_modum(self.conn, group_id)
        rows = transfer.household_export_rows(self.conn, contacts=self.user["role"] == auth.ADMIN, modum_id=group["id"])
        return self.transfer_download("modum", "xlsx", rows, entity_id=group["id"])

    def sms(self):
        params = self.fields if self.fields is not None else self.query
        selected_ids = set(svc.selected_ids(params.get("household_ids", ()) or params.get("ids", ""), "축원"))
        modum_id = params.get("modum", "")
        audience = params.get("audience", "modum" if modum_id else "selected")
        if self.fields is not None:
            count = self.attempt(lambda: svc.archive_sms(
                self.conn, params.get("body"),
                selected_ids if svc.choice(audience, "문자 대상", ("selected", "modum")) == "selected" else (),
                svc.record_id(modum_id, "모듬") if audience == "modum" else ""
            ))
            if count is not None:
                records = self.conn.execute("SELECT id FROM sms_outbox ORDER BY id DESC LIMIT ?", (count,))
                self.record_write("sms_outbox", None, "body", "kind", "recipients_json", "status",
                                  related={"outbox": sorted(row["id"] for row in records)})
                return self.redirect("/sms", "sms-archived", count=count)
        groups = [(row["id"], f'{row["name"]} · {row["count"]}세대') for row in svc.modum_groups(self.conn)]
        eligible = [row for row in svc.search_households(self.conn) if svc.sms_eligible(row)]
        controls = (
            field("대상", select_box, "audience", (("selected", "선택 축원"), ("modum", "모듬")),
                                    audience, autofocus=True, data_sms_audience=True)
            + field("모듬", select_box, "modum", (("", "모듬 선택"), *groups), modum_id, data_sms_modum=True)
            + '<fieldset class="wide" data-sms-households><legend>축원 선택</legend>'
            + "".join(check("household_ids", f'{household_label(row)} · {row["mobile"]}',
                            row["id"] in selected_ids, row["id"]) for row in eligible)
            + ('<p class="empty">휴대전화와 문자 수신 동의가 있는 축원이 없습니다.</p>' if not eligible else "")
            + "</fieldset>"
            + field("본문", textarea, "body", params.get("body"), rows=4, maxlength=2000, required=True, wide=True)
            + buttons(button("보관함에 기록", class_="primary"))
        )
        body = f'<p class="alert success">{h(SMS_BANNER)}</p>'
        body += panel("문자 작성", form("/sms", controls, class_="form-grid")
                      + '<p class="hint">문자 수신에 동의한 축원의 대표 휴대전화만 사용합니다.</p>')
        entries = []
        for row, recipients in svc.sms_outbox(self.conn):
            people = ", ".join(f'{person.get("name") or ""} {person.get("number") or ""}'.strip() if isinstance(person, dict)
                               else str(person) for person in recipients)
            entries.append((h(row["created_at"].replace("T", " ")), h(people), h(row["body"]), badge(row["status"])))
        body += panel("보관 기록", table(("기록 시각", "대상", "본문", "상태"), entries, "보관한 문자가 없습니다."))
        return self.content("문자 보관함", body, status=self.error_status())

    def schedule_grid(self, month, selected, today, counts):
        days = []
        calendar = Calendar(firstweekday=SUNDAY)
        for week in calendar.monthdayscalendar(month.year, month.month):
            cells = []
            for number in week:
                if not number:
                    cells.append("")
                    continue
                day = month.replace(day=number)
                iso = day.isoformat()
                label = f"{day.month}월 {number}일"
                if day == today:
                    label += " 오늘"
                day_link = link(
                    number, url("/schedule", month=iso[:7], day=iso),
                    aria_label=label, aria_current="date" if day == today else None,
                )
                lunar = calendar_entries.lunar_day(day)
                cycle = ""
                if lunar:
                    lunar_label = f'{"윤" if lunar.intercalary else ""}{lunar.month}.{lunar.day}'
                    cycle = f'<small>음 {h(lunar_label)} · {h(lunar.day_name)}</small>'
                records = f"<small>{counts[iso]}건</small>" if counts[iso] else ""
                css = "calendar-date selected" if iso == selected else "calendar-date"
                cells.append(f'<div class="{css}">{day_link}{cycle}{records}</div>')
            days.append(cells)
        return table(("일", "월", "화", "수", "목", "금", "토"), days)

    def schedule(self):
        today = db.today()
        month = self.query.get("month") or today.isoformat()[:7]
        first_day = svc.schedule_month(month)
        start, end = svc.period_bounds("월", first_day)
        selected = svc.date_value(self.query.get("day"), "조회", optional=True)
        if selected and not start <= selected <= end:
            raise svc.RuleError("조회 날짜를 표시한 달 안에서 골라 주세요.")
        rows = svc.schedules(self.conn, start, end)
        birthdays = calendar_entries.dated_birthdays(self.conn, start, end)
        month_expiries = calendar_entries.event_expiries(self.conn, start, end)
        scope_start, scope_end = (selected, selected) if selected else (start, end)
        expiry_start = svc.date_value(self.query.get("expiry_start"), "만료 시작일", optional=True)
        expiry_end = svc.date_value(self.query.get("expiry_end"), "만료 종료일", optional=True)
        if expiry_start or expiry_end:
            expiry_start, expiry_end = expiry_start or scope_start, expiry_end or scope_end
            expiries = calendar_entries.event_expiries(self.conn, expiry_start, expiry_end)
        else:
            expiry_start, expiry_end = scope_start, scope_end
            expiries = [row for row in month_expiries if not selected or row["expiry"] == selected]

        month_index = (first_day.year - 1) * 12 + first_day.month - 1
        navigation = []
        for offset, label in (
            (-120, "10년 전"), (-12, "이전 해"), (-1, "이전 달"),
            (1, "다음 달"), (12, "다음 해"), (120, "10년 후"),
        ):
            year, zero_month = divmod(month_index + offset, 12)
            if 0 <= year < 9999:
                target = f"{year + 1:04d}-{zero_month + 1:02d}"
                navigation.append(link(label, url("/schedule", month=target), class_="button"))
        navigation.extend((
            link("오늘", url("/schedule", month=today.isoformat()[:7], day=today.isoformat()), class_="button"),
            link("이번 달", "/schedule", class_="button"),
        ))
        controls = (
            field("조회할 달", input_box, "month", month, type="month", required=True, autofocus=True, min="0001-01", max="9999-12")
            + buttons(button("조회", class_="primary"), *navigation)
        )
        counts = Counter(row["date"] for row in rows)
        counts.update(row["date"] for row in birthdays)
        counts.update(row["expiry"] for row in month_expiries)
        grid = self.schedule_grid(first_day, selected, today, counts)
        if calendar_entries.lunar_day(first_day) is None or calendar_entries.lunar_day(date.fromisoformat(end)) is None:
            grid += '<p class="notice">음력과 일진은 달력 변환에서 지원되는 날짜에 표시됩니다.</p>'
        if selected:
            grid += buttons(link("이 달 전체 보기", url("/schedule", month=month), class_="button"))
        can_write = self.user["role"] in auth.ROLE_POLICY[("schedule_editor", "POST")]
        entries = [
            (h(row["date"]), h(row["start_time"] or "—"), h(row["category"]),
             link(row["title"], f'/schedule/{row["id"]}'), h(row["content"]))
            for row in rows if not selected or row["date"] == selected
        ]
        birthday_rows = [
            (h(row["date"]), h(f'음력 {row["birth_m"]}.{row["birth_d"]}' if row["calendar"] == "음" else "양력"),
             link(row["name"], f'/chukwon/{row["household_id"]}'), h(row["chukwon_no"]))
            for row in birthdays if not selected or row["date"] == selected
        ]
        expiry_rows = [
            (h(row["expiry"]), link(row["event_name"], f'/intake/{row["id"]}'),
             link(row["head_name"], f'/chukwon/{row["household_id"]}'), h(row["reg_no"]),
             link("일정 초안", url("/schedule/new", registration=row["id"]), class_="button") if can_write else "")
            for row in expiries
        ]
        body = panel("조회 조건", form("/schedule", controls, method="get", class_="filters"))
        body += panel(f"{first_day.year}년 {first_day.month}월 달력", grid, ident="calendar")
        period = selected or f"{first_day.year}년 {first_day.month}월"
        body += panel(f"{period} 전체일정", table(("날짜", "시간", "구분", "제목", "메모"), entries,
                                               "등록된 일정이 없습니다."))
        expiry_filter = form("/schedule", hidden("month", month) + hidden("day", selected or "")
                             + field("만료 시작일", input_box, "expiry_start", expiry_start, type="date", required=True)
                             + field("만료 종료일", input_box, "expiry_end", expiry_end, type="date", required=True)
                             + buttons(button("만료 조회", class_="primary")), method="get", class_="filters")
        birthday_action = link(
            "생일 문자 준비", url("/messages", source="birthday", start_on=scope_start, end_on=scope_end),
            class_="button",
        ) if birthday_rows and can_write else ""
        expiry_action = link(
            "행사 기간 만료 문자 준비", url("/messages", source="expiry", start_on=expiry_start, end_on=expiry_end),
            class_="button",
        ) if expiry_rows and can_write else ""
        body += panel("생일", table(("날짜", "음양", "성명", "축원번호"), birthday_rows), action=birthday_action)
        body += panel("행사 기간 만료", expiry_filter + table(("만료일", "행사", "대주", "접수번호", "일정"), expiry_rows),
                      action=expiry_action)
        actions = link("일정추가", url("/schedule/new", month=month, day=selected),
                       class_="button primary") if can_write else ""
        actions += link("일정 인쇄", url("/schedule/print", month=month, day=selected), class_="button secondary")
        return self.content("일정관리", body, actions=actions)

    def schedule_print(self):
        today = db.today().isoformat()
        month = self.query.get("month") or today[:7]
        first_day = svc.schedule_month(month)
        month_start, month_end = svc.period_bounds("월", first_day)
        day = svc.date_value(self.query.get("day"), "인쇄 날짜", optional=True)
        if day and not month_start <= day <= month_end:
            raise svc.RuleError("인쇄 날짜를 표시한 달 안에서 골라 주세요.")
        presets = {"today": "오늘", "week": "주간", "month": "월간", "custom": "기간 지정"}
        preset = svc.choice(self.query.get("preset", ""), "인쇄 기간", ("", *presets))
        week_day = date.fromisoformat(day or (today if month == today[:7] else month_start))
        range_start, range_end = self.query.get("start", ""), self.query.get("end", "")
        if preset == "today":
            bounds = (today, today)
        elif preset == "week":
            bounds = calendar_entries.week_bounds(week_day)
        elif preset == "custom":
            bounds = self.attempt(lambda: svc.period_bounds("기간", range_start, range_end))
            if bounds is not None:
                range_start, range_end = bounds
        elif day and preset != "month":
            bounds = (day, day)
        else:
            bounds = (month_start, month_end)

        ritual_only = self.query.get("ritual") == "1"
        calendar_params = {"month": month, "day": day}
        preset_links = [
            link(f"{presets[key]} 일정표", url(self.path, **calendar_params, preset=key, ritual=1 if ritual_only else None),
                 class_="button", aria_current="page" if preset == key else None)
            for key in ("today", "week", "month")
        ]
        ritual_link = link("전체 일정" if ritual_only else "의식 일정만",
                           url(self.path, **calendar_params, preset=preset, ritual=0 if ritual_only else 1,
                               start=range_start if preset == "custom" else None,
                               end=range_end if preset == "custom" else None), class_="button")
        controls = (
            hidden("month", month) + hidden("day", day) + hidden("ritual", "1" if ritual_only else "0")
            + hidden("preset", "custom")
            + field("인쇄 시작일", input_box, "start", range_start, type="date", required=True)
            + field("인쇄 종료일", input_box, "end", range_end, type="date", required=True)
            + button("기간 지정 미리보기", class_="secondary")
        )
        body = '<div class="no-print">' + buttons(*preset_links, ritual_link)
        body += f'<p class="hint">주간 일정표 기준일 {h(week_day.isoformat())} · 일요일부터 토요일까지</p>'
        body += form(self.path, controls, method="get", class_="filters") + "</div>"
        schedule_label = "의식 일정표" if ritual_only else "일정표"
        prefix = presets.get(preset, "" if ritual_only else "전체")
        label = f"{prefix} {schedule_label}".strip()
        rows = []
        if bounds is not None:
            start, end = bounds
            interval = start if start == end else f"{start} ~ {end}"
            rows = [
                (h(row["date"]), h(row["start_time"]), h(row["category"]), h(row["title"]), h(row["content"]))
                for row in svc.schedules(self.conn, start, end)
                if not ritual_only or row["category"] in ("예불", "법회", "49재") or row["memorial_plan_id"] is not None
            ]
            body += ('<div class="print-stack"><article class="print-paper chukwon-sheet schedule-sheet">'
                     + f'<h2>{h(self.office["office_name"])} {label}</h2><p>{h(interval)}</p>'
                     + table(("날짜", "시간", "구분", "제목", "메모"), rows, "인쇄할 일정이 없습니다.")
                     + "</article></div>")
        return self.print_document(label + " 미리보기", body, url("/schedule", **calendar_params),
                                   status=self.error_status(), printable=bool(rows))

    def schedule_editor(self, schedule_id=None):
        today = db.today()
        if schedule_id is not None:
            values = dict(svc.get_schedule(self.conn, schedule_id))
            month = values["date"][:7]
            path = f"/schedule/{schedule_id}"
        else:
            registration = self.query.get("registration")
            if registration:
                record = svc.get_registration(self.conn, svc.record_id(registration, "접수번호"))
                expiry = svc.date_value(record["term_end"] or record["end_on"], "만료")
                if record["status"] != "접수":
                    raise svc.RuleError("진행 중인 접수의 일정 초안을 열어 주세요.")
                month = expiry[:7]
                values = {
                    "date": expiry,
                    "category": "행사",
                    "title": f'{record["event_name"]} 기간 만료',
                    "content": f'접수 {record["reg_no"]}번 · {record["head_name"] or "대주 미등록"}',
                }
                path = url("/schedule/new", registration=registration)
            else:
                month = self.query.get("month") or today.isoformat()[:7]
                fallback = today if month == today.isoformat()[:7] else svc.schedule_month(month)
                day = svc.date_value(self.query.get("day"), "일정", optional=True) or fallback.isoformat()
                values = {"date": day, "category": "기타"}
                path = url("/schedule/new", month=month, day=day)
        if self.fields is not None:
            previous = values.copy() if schedule_id else {}
            changes = bulk_fields(self.fields, "date start_time category title content")
            values.update(changes)
            saved = self.attempt(lambda: svc.save_schedule(self.conn, schedule_id, **changes))
            if saved is not None:
                result = svc.get_schedule(self.conn, saved)
                self.record_update("schedule", saved, previous, result)
                return self.redirect("/schedule", "schedule-saved", month=result["date"][:7])
        plan = None
        if schedule_id is not None:
            plan = self.conn.execute("""
                SELECT p.spirit_id, s.household_id FROM schedule c
                JOIN memorial_plan p ON p.id = c.memorial_plan_id JOIN spirit s ON s.id = p.spirit_id
                WHERE c.id = ?
            """, (schedule_id,)).fetchone()
        if plan is not None:
            # Round 10 contract: linked 49재 rows keep their plan-owned date, category and title.
            saved = svc.get_schedule(self.conn, schedule_id)
            plan_path = f'/chukwon/{plan["household_id"]}/spirit/{plan["spirit_id"]}/49jae'
            controls = (
                f'<p class="notice" role="note">{h(svc.MEMORIAL_SCHEDULE_LOCKED)}</p>'
                + field("날짜", input_box, "date", saved["date"], type="date", readonly=True)
                + field("시간", input_box, "start_time", values.get("start_time"), type="time", autofocus=True)
                + field("구분", select_box, "category", ((saved["category"], saved["category"]),), saved["category"])
                + field("제목", input_box, "title", saved["title"], readonly=True, maxlength=200, wide=True)
                + field("메모", textarea, "content", values.get("content"), rows=4, maxlength=2000, wide=True)
                + buttons(button("저장", class_="primary"))
            )
            body = form(path, controls, class_="form-grid")
            body += buttons(link("49재 일정에서 정정·삭제", plan_path, class_="button"))
        else:
            controls = (
                field("날짜", input_box, "date", values.get("date"), type="date", required=True, autofocus=True)
                + field("시간", input_box, "start_time", values.get("start_time"), type="time")
                + field("구분", select_box, "category", svc.SCHEDULE_KINDS, values.get("category"))
                + field("제목", input_box, "title", values.get("title"), required=True, maxlength=200, wide=True)
                + field("메모", textarea, "content", values.get("content"), rows=4, maxlength=2000, wide=True)
                + buttons(button("저장", class_="primary"))
            )
            body = form(path, controls, class_="form-grid")
            if schedule_id is not None:
                body += form(f"{path}/delete", button("일정삭제", class_="danger"), class_="footer-actions",
                             data_confirm="이 일정을 삭제하시겠습니까?")
        title = "일정수정" if schedule_id is not None else "일정추가"
        return self.content(title, panel("일정 정보", body), back=url("/schedule", month=month),
                            status=self.error_status())

    def schedule_delete(self, schedule_id):
        day = svc.delete_schedule(self.conn, schedule_id)
        self.record_write("schedule", schedule_id, "deleted")
        return self.redirect("/schedule", "schedule-deleted", month=day[:7])

    def events(self):
        all_events = svc.events(self.conn)
        years = sorted({db.today().year, *(row["year"] for row in all_events)}, reverse=True)
        year = self.query.get("year", str(max((row["year"] for row in all_events), default=years[0])))
        category = self.query.get("category", "")
        rows = svc.events(self.conn, year, category)
        filters = form("/events",
                       field("행사년도", select_box, "year", (("", "전체 연도"), *years), year, autofocus=True)
                       + field("행사분류", select_box, "category", (("", "전체 분류"), *svc.CATEGORIES), category)
                       + buttons(button("조회", class_="primary")), method="get", class_="filters")
        entries = [
            (h(row["year"]), h(row["category"]), link(row["name"], f'/events/{row["id"]}'),
             h(f'{row["start_on"]} ~ {row["end_on"]}'), h(row["intake_type"]), h(row["fee_type"]),
             h(money(row["amount"])), h(f'{row["lamp_count"]}칸' if row["lamp_count"] else "—"),
             h(f'{row["member_count"]}명'),
             h(f'{row["mailing_count"]}건'),
             link("접수", url("/intake", event=row["id"]), class_="button quiet")
             + domain_links("event", subject=row["name"], event=row["id"]))
            for row in rows
        ]
        if year and str(year).isdigit():
            remember_year = year
        else:
            remember_year = db.today().year
        body = panel("행사 분류", filters) + panel(f"행사 목록 · {len(rows)}건", table(
            ("연도", "분류", "행사명", "기간", "접수", "회비", "금액", "등 위치", "회원수", "우편물수", ""), entries
        ))
        return self.content("행사설정", body, actions=link(
            "행사등록", url("/events/new", year=remember_year, category=category), class_="button primary"
        ))

    def event_editor(self, event_id=None):
        path = f"/events/{event_id or 'new'}"
        existing = dict(svc.get_event(self.conn, event_id)) if event_id else {}
        data = self.query if self.fields is None else self.fields
        source = None
        if data.get("copy_from"):
            if event_id is not None:
                raise svc.RuleError("다른 연도로 복사할 행사는 새로 등록해 주세요.")
            source = svc.get_event(self.conn, svc.record_id(data["copy_from"], "기준 행사"))
            if source["year"] == 9999:
                raise svc.RuleError("복사할 수 있는 이후 행사년도가 없습니다.")
        year = self.query.get("year", str(db.today().year))
        category = self.query.get("category") or svc.CATEGORIES[0]
        defaults = {"year": year, "category": category, "amount": 0,
                    "fee_type": "월회비" if category == db.RECURRING_EVENT else "동참금",
                    "intake_type": "등접수" if category in svc.CATEGORIES[1:4] else "일반접수",
                    "location_prefix": "대웅전", "lamp_count": 108 if category == "인등행사" else 100}
        values = {**defaults, **existing}
        if source is not None:
            values.update({key: source[key] for key in (
                "name", "category", "fee_type", "amount", "intake_type", "lamp_count", "location_prefix",
            )})
            values["year"] = ""
        if self.fields is not None:
            changes = bulk_fields(self.fields, "year category name start_on end_on intake_type fee_type amount "
                                                "lamp_count location_prefix memo")
            values.update(changes)
            source_id = source["id"] if source is not None else None
            saved = self.attempt(lambda: svc.save_event(self.conn, event_id, source_event_id=source_id, **changes))
            if saved is not None:
                event = svc.get_event(self.conn, saved)
                self.record_update("event", saved, existing, event, EVENT_AUDIT_VALUES,
                                   related={"source_event_id": source_id} if source_id is not None else None)
                return self.redirect("/events", "event-saved", year=event["year"], category=event["category"])
        copy_field = hidden("copy_from", source["id"]) if source is not None else ""
        first_year = source["year"] + 1 if source is not None else 1900
        controls = (
            copy_field + field("행사명", input_box, "name", values.get("name"), required=True, autofocus=True, maxlength=100)
            + field("행사년도", input_box, "year", values["year"], type="number", min=first_year, max=9999, required=True)
            + field("행사분류", select_box, "category", svc.CATEGORIES, values["category"])
            + field("시작일", input_box, "start_on", values.get("start_on"), type="date", required=source is not None)
            + field("만료일", input_box, "end_on", values.get("end_on"), type="date", required=source is not None)
            + field("접수종류", select_box, "intake_type", svc.INTAKE_TYPES, values["intake_type"], data_intake_type=True)
            + field("회비구분", select_box, "fee_type", svc.FEE_TYPES, values["fee_type"],
                    hint="정기행사의 회비구분은 월회비입니다.")
            + field("금액 (원)", input_box, "amount", values["amount"], type="number", min=0,
                                           max=svc.MAX_MONEY, required=True)
            + '<div class="lamp-fields wide" data-lamp-fields>'
            + field("등 위치 수", input_box, "lamp_count", values["lamp_count"], type="number", min=0,
                                             max=svc.MAX_LAMP_SLOTS, data_lamp_count=True)
            + field("위치 접두어", input_box, "location_prefix", values["location_prefix"], maxlength=80)
            + "</div>"
            + field("비고", textarea, "memo", values.get("memo"), maxlength=2000, rows=2, wide=True)
            + buttons(button("저장", class_="primary"))
        )
        content = form(path, controls, class_="form-grid")
        back = url("/events", year=existing.get("year") or year, category=existing.get("category") or category)
        if source is not None:
            source_path = f'/events/{source["id"]}'
            reference = link(f'{source["year"]}년 {source["name"]}', source_path)
            hint = '<p class="hint">새 연도와 행사기간을 입력하세요. 검토한 행사 설정만 새 행사에 저장합니다.</p>'
            body = panel("기준 행사", reference + hint) + panel("행사 기본 정보", content)
            return self.content("행사 복사 등록", body, back=source_path, status=self.error_status())
        content += '<p class="hint">행사기간을 비워 두면 선택한 연도의 1월 1일부터 12월 31일까지 설정됩니다.</p>'
        actions = ""
        if event_id and self.user["role"] == auth.ADMIN:
            actions = link("시작일 / 만료일 변경", f"/events/{event_id}/dates", class_="button secondary")
            if existing["year"] < 9999:
                actions += link("다른 연도로 복사", url("/events/new", copy_from=event_id), class_="button secondary")
        label = "행사수정" if event_id else "행사등록"
        return self.content(label, panel("행사 기본 정보", content), back=back,
                            actions=actions, status=self.error_status())

    def intake_fields(self):
        fields = self.fields
        member_ids = [svc.record_id(value, "가족") for value in fields.get("member_ids", ())]
        spirit_ids = [svc.record_id(value, "영가") for value in fields.get("spirit_ids", ())]
        if fields.get("person"):
            group, _, value = fields["person"].partition(":")
            person_id = svc.record_id(value, "동참자")
            svc.choice(group, "동참자", ("가족", "영가"))
            (member_ids if group == "가족" else spirit_ids).append(person_id)
        return {
            "member_ids": member_ids, "spirit_ids": spirit_ids,
            **bulk_fields(fields, "applicant slot_id pledged initial_amount created_on paid_on memo"),
            "method": fields.get("method", "현금"), "worker": fields.get("worker") or "종무실",
        }

    def intake_review_details(self, household, event, fields):
        registration_keys = "member_ids spirit_ids applicant slot_id pledged initial_amount created_on".split()
        draft = svc.registration_inputs(self.conn, event, household, **{key: fields[key] for key in registration_keys})
        family, departed = draft.pop("family"), draft.pop("departed")
        fields.update(draft)
        fields["member_ids"] = [person["id"] for person in family]
        fields["spirit_ids"] = [person["id"] for person in departed]
        people = [("가족", row["id"], row["name"], None, "") for row in family]
        for row in departed:
            sponsor_id = row["bokwi_member_id"]
            sponsor = svc.get_member(self.conn, household["id"], sponsor_id)["name"] if sponsor_id else "미지정"
            people.append(("영가", row["id"], row["name"], sponsor_id, sponsor))
        slot = ""
        if fields["slot_id"]:
            slot = self.conn.execute("SELECT location_label FROM lamp_slot WHERE id = ?", (fields["slot_id"],)).fetchone()[0]

        payment_account = None
        if fields["initial_amount"]:
            fields["paid_on"] = svc.date_value(fields["paid_on"] or fields["created_on"], "입금일")
            fields["memo"] = svc.clean(fields["memo"], "입금 내역", limit=2000)
            account_id = svc.account_for_payment(self.conn, event["category"])
            svc.ledger_values(self.conn, {
                "tx_date": fields["paid_on"], "direction": "수입", "account_id": account_id,
                "amount": fields["initial_amount"], "memo": fields["memo"] or f'{event["name"]} 회비',
                "payer_name": fields["applicant"], "household_id": household["id"],
                "worker": fields["worker"], "method": fields["method"],
            })
            account = self.conn.execute("SELECT name FROM account WHERE id = ?", (account_id,)).fetchone()
            payment_account = (account_id, account["name"])
        return people, slot, payment_account

    def render_intake_review(self, household, event, fields, people, slot, payment_account, nonce, token):
        controls = (hidden("household", household["id"]) + hidden("event", event["id"])
                    + hidden("intake_nonce", nonce) + hidden("intake_review", token))
        controls += "".join(hidden(key, value) for key, value in fields.items() if key not in ("member_ids", "spirit_ids"))
        if event["intake_type"] == "등접수":
            controls += hidden("person", f"{people[0][0]}:{people[0][1]}")
        else:
            controls += "".join(hidden(key, value) for key in ("member_ids", "spirit_ids") for value in fields[key])
        controls += buttons(button("검토한 접수 확정", name="intake_stage", value="confirm", class_="primary"),
                            button("입력 수정", name="intake_stage", value="edit", class_="secondary"))
        facts = [("축원", h(household_label(household))), ("행사", h(event["name"])),
                 ("행사 기간", h(f'{event["start_on"]} ~ {event["end_on"]}')),
                 ("신청자", h(fields["applicant"])), ("접수일", h(fields["created_on"])),
                 ("동참금", money(fields["pledged"])), ("입금액", money(fields["initial_amount"])),
                 ("미납금", money(fields["pledged"] - fields["initial_amount"]))]
        if slot:
            facts.append(("등 위치", h(slot)))
        if payment_account:
            facts.extend([("입금일", h(fields["paid_on"])), ("입금 구분", h(fields["method"])),
                          ("원장 계정", h(payment_account[1])), ("작업자", h(fields["worker"])),
                          ("입금 내역", h(fields["memo"] or f'{event["name"]} 회비'))])
        people_rows = [(h(kind), h(name), h(sponsor or "—")) for kind, _, name, _, sponsor in people]
        body = panel("접수와 입금", metrics(facts)) + panel("동참 대상", table(("구분", "동참자", "복위"), people_rows))
        return self.content("동참·입금 검토", body + form("/intake", controls, class_="footer-actions"))

    def submit_intake(self, household, event):
        if not household or not event:
            raise svc.RuleError("축원과 행사를 먼저 선택해 주세요.")
        # Browser forms send a stage. Existing callers submit explicit participants directly.
        stage = svc.choice(self.fields.get("intake_stage", ""), "접수 작업", ("", "review", "confirm", "edit"))
        if stage == "edit":
            return None
        fields = self.intake_fields()
        event_id, household_id = event["id"], household["id"]
        related = {"household": household_id, "event": event_id}
        if stage:
            nonce = secrets.token_hex(16) if stage == "review" else self.fields.get("intake_nonce", "")
            if not re.fullmatch(r"[0-9a-f]{32}", nonce):
                raise svc.RuleError("동참·입금 내역을 다시 검토해 주세요.")
            if stage == "confirm" and self.conn.execute("""
                SELECT 1 FROM audit_log WHERE actor_id = ? AND action = 'intake'
                AND json_extract(CASE WHEN json_valid(detail_json) THEN detail_json ELSE '{}' END,
                                 '$.related.intake_nonce') = ? LIMIT 1
            """, (self.user["id"], nonce)).fetchone():
                raise svc.RuleError("이 검토에서 접수를 이미 저장했습니다.")
            people, slot, account = self.intake_review_details(household, event, fields)
            event_values = [event[key] for key in ("id", "name", "start_on", "end_on", "intake_type", "category", "amount", "fee_type")]
            token = db.signed_review(self.conn, "intake.confirm", [
                self.user["id"], nonce, household_label(household), event_values, people, slot, account, fields,
            ])
            if stage == "review":
                return self.render_intake_review(household, event, fields, people, slot, account, nonce, token)
            supplied = self.fields.get("intake_review", "")
            if not re.fullmatch(r"[0-9a-f]{64}", supplied) or not hmac.compare_digest(supplied, token):
                raise svc.RuleError("동참 대상이나 접수 정보가 바뀌었습니다. 다시 검토해 주세요.")
            related["intake_nonce"] = nonce

        registration_id = svc.create_registration(self.conn, event_id, household_id, **fields)
        people = svc.participants(self.conn, registration_id)
        payments = svc.payments(self.conn, registration_id)
        self.record_write("registration", registration_id, "applicant", "pledged", "reg_no", "slot_id",
                          "participants", "payment", related={**related,
                              "member": [row["member_id"] for row in people if row["member_id"] is not None],
                              "spirit": [row["spirit_id"] for row in people if row["spirit_id"] is not None],
                              "payment": [row["id"] for row in payments],
                              "ledger": [row["ledger_id"] for row in payments],
                          })
        return self.redirect(f"/intake/{registration_id}", "registered")

    def intake(self):
        data = self.query if self.fields is None else self.fields
        household_id = svc.record_id(data["household"], "축원") if data.get("household") else None
        event_id = svc.record_id(data["event"], "행사") if data.get("event") else None
        household = svc.get_household(self.conn, household_id) if household_id else None
        event = svc.get_event(self.conn, event_id) if event_id else None
        if self.fields is not None:
            submitted = self.attempt(lambda: self.submit_intake(household, event))
            if submitted is not None:
                return submitted
        query = data.get("q", "")
        term = field("성명", input_box, "q", query, autofocus=not household, data_search=True,
                                     maxlength=200, placeholder="가족 또는 대주 이름")
        search = form("/intake", term + hidden("event", event_id) + buttons(button("축원검색", class_="secondary")),
                      method="get", class_="filters")
        matches = svc.search_households(self.conn, query, partial=True) if query.strip() and not household else []
        if matches:
            search += table(("축원번호", "대주", "도로명주소", "관리"), [
                (h(row["chukwon_no"]), h(row["head_name"]), h(row["road_addr"] or "—"),
                 link("선택", url("/intake", household=row["id"], event=event_id),
                      class_="button quiet", aria_label=f'{row["head_name"]} 축원 선택'))
                for row in matches
            ])
        elif query.strip() and not household:
            search += '<p class="empty">찾는 축원이 없습니다.</p>'
        if household:
            search += f'<p class="selection"><strong>{h(household_label(household))}</strong>'
            search += f' {link("축원보기", f"/chukwon/{household_id}")}'
            search += f' {link("동참/시주 조회", f"/chukwon/{household_id}/history")}</p>'
        event_choices = [("", "행사를 골라 주세요.")] + [
            (row["id"], f'{row["year"]} · {row["category"]} · {row["name"]}')
            for row in svc.events(self.conn)
        ]
        event_picker = form(
            "/intake", hidden("household", household_id) + hidden("q", query)
            + field("행사", select_box, "event", event_choices, event_id, required=True,
                                       autofocus=bool(household and not event))
            + buttons(button("행사 선택", class_="secondary")), method="get", class_="filters"
        )
        body = '<div class="split">' + panel("축원 선택", search) + panel("행사 선택", event_picker) + "</div>"
        if household and event:
            body += panel("동참 접수", self.registration_form(household, event, self.fields or {}))
        view_due = data.get("due") == "1"
        records = svc.registrations(self.conn, household_id=household_id, event_id=event_id)
        if view_due:
            records = [row for row in records if row["payment_status"] == "미수"]
        filter_link = link("전체 접수" if view_due else "미수만 보기",
                           url("/intake", household=household_id, event=event_id, due=None if view_due else 1),
                           class_="text-link")
        body += panel("미수 접수" if view_due else "접수 내역", registration_table(records),
                      ident="registrations", action=buttons(
                          filter_link, link("접수·납부 명단",
                                            url("/events/rosters", event=event_id, household=household_id),
                                            class_="button quiet"),
                      ))
        return self.content("행사접수", body, status=self.error_status())

    def registration_form(self, household, event, values):
        household_id = household["id"]
        lamp = event["intake_type"] == "등접수"
        groups = (("가족", "member_ids", svc.members(self.conn, household_id)),
                  ("영가", "spirit_ids", svc.spirits(self.conn, household_id)))
        controls = hidden("household", household_id) + hidden("event", event["id"]) + hidden("intake_stage", "review")
        controls += '<div class="participant-grid wide">'
        first = True
        for label, parameter, people in groups:
            controls += f'<fieldset><legend>{h(label)} 동참</legend>'
            for person in people:
                person_id = str(person["id"])
                opts = {"autofocus": first and not self.error}
                first = False
                if lamp:
                    value = f"{label}:{person_id}"
                    controls += choice_input("person", person["name"], value, type="radio", required=True,
                                             checked=values.get("person") == value, **opts)
                else:
                    controls += check(parameter, person["name"], person_id in values.get(parameter, []), person_id, **opts)
                if label == "영가":
                    controls += f'<small class="hint">복위 {h(person["bokwi_name"] or "미지정")}</small>'
            if not people:
                controls += '<p class="empty">등록된 대상이 없습니다.</p>'
            controls += "</fieldset>"
        controls += "</div>"
        if lamp:
            controls += slot_grid(svc.lamp_slots(self.conn, event["id"]), values.get("slot_id"),
                                  prefix=event["location_prefix"])
        controls += (
            field("신청자", input_box, "applicant", values.get("applicant", household["head_name"]),
                                      required=True, maxlength=60)
            + field("접수일", input_box, "created_on", values.get("created_on", db.today().isoformat()), type="date", required=True)
            + field("동참금 (원)", input_box, "pledged", values.get("pledged", event["amount"]), type="number",
                                           min=0, max=svc.MAX_MONEY, required=True)
            + field("입금액 (원)", input_box, "initial_amount", values.get("initial_amount", 0), type="number",
                                           min=0, max=svc.MAX_MONEY)
            + field("입금일", input_box, "paid_on", values.get("paid_on"), type="date", hint="입금액이 있을 때 비워 두면 접수일을 적용합니다.")
            + field("입금 구분", select_box, "method", svc.METHODS, values.get("method", "현금"))
            + field("작업자", input_box, "worker", values.get("worker", "종무실"), maxlength=60)
            + field("입금 내역", input_box, "memo", values.get("memo"), maxlength=2000)
            + buttons(button("동참·입금 검토", class_="primary"))
        )
        period = metrics([("행사 기간", h(f'{event["start_on"]} ~ {event["end_on"]}'))])
        return period + form("/intake", controls, class_="form-grid")

    def registration(self, registration_id, action=None):
        record = svc.get_registration(self.conn, registration_id)
        base = f"/intake/{registration_id}"
        if self.fields is not None and action == "pay":
            fields = bulk_fields(self.fields, "paid_on method memo worker")
            paid = self.attempt(lambda: svc.add_payment(self.conn, registration_id, self.fields.get("amount"), **fields))
            if paid is not None:
                payment = self.conn.execute("SELECT ledger_id FROM payment WHERE id = ?", (paid,)).fetchone()
                self.record_write("payment", paid, "amount", "paid_on", "method", "memo",
                                  related={"registration": registration_id, "ledger": payment["ledger_id"]})
                return self.redirect(base, "paid")
        if self.fields is not None and action == "slot":
            self.attempt(lambda: svc.change_lamp_slot(self.conn, registration_id, self.fields.get("slot_id")))
            if not self.error:
                self.record_write("registration", registration_id, "slot_id")
                return self.redirect(base, "slot-changed")
        people = svc.participants(self.conn, registration_id)
        participant_names = ", ".join(f'{row["name"]} ({row["kind"]})' for row in people)
        summary = metrics((("동참금", money(record["pledged"])), ("입금액", money(record["paid"])),
                           ("미납금", money(record["outstanding"]))))
        subtitle = (f'<p class="record-line"><strong>{h(record["event_year"])}년 {h(record["event_name"])}</strong>'
                    f'<span>접수 {h(record["reg_no"])}번 · {h(record["created_on"])}</span>'
                    f'{badge(record["payment_status"])}</p>')
        details = [
            ("신청자", h(record["applicant"])),
            ("축원", link(f'{record["chukwon_no"]} · {record["head_name"]}', f'/chukwon/{record["household_id"]}')),
            ("동참자", h(participant_names or "—")),
            ("기간", h(f'{record["term_start"] or record["start_on"]} ~ {record["term_end"] or record["end_on"]}')),
        ]
        if record["location_label"]:
            details.append(("등 위치", h(f'{record["slot_no"]}번 · {record["location_label"]}')))
        body = panel("접수 정보", subtitle + summary + table(("항목", "내용"), [
            (h(label), value) for label, value in details
        ]))
        payment_rows = [
            (h(row["paid_on"]), h(money(row["amount"])), h(row["method"]), h(row["memo"]), badge(row["ledger_status"]))
            for row in svc.payments(self.conn, registration_id)
        ]
        body += panel("회비납부내역",
                      table(("입금일", "금액", "구분", "내역", "원장 상태"), payment_rows, "기록된 입금이 없습니다."))
        actions = ""
        if record["status"] == "접수" and record["outstanding"] > 0:
            if action == "pay":
                values = self.fields or {}
                controls = (
                    field("금액 (원)", input_box, "amount", values.get("amount", record["outstanding"]),
                                                type="number", min=1, max=record["outstanding"], required=True,
                                                autofocus=True)
                    + field("입금일", input_box, "paid_on", values.get("paid_on", db.today()), type="date", required=True)
                    + field("구분", select_box, "method", svc.METHODS, values.get("method", "현금"))
                    + field("작업자", input_box, "worker", values.get("worker", "종무실"), maxlength=60, required=True)
                    + field("내역", input_box, "memo", values.get("memo"), maxlength=2000, wide=True)
                    + buttons(button("입금 저장", class_="primary"))
                )
                body += panel("회비입력", form(f"{base}/pay", controls, class_="form-grid"))
            else:
                actions += link("입금", f"{base}/pay", class_="button primary")
        if record["status"] == "접수" and record["intake_type"] == "등접수":
            if action == "slot":
                values = self.fields or {}
                controls = slot_grid(svc.lamp_slots(self.conn, record["event_id"]),
                                     values.get("slot_id", record["slot_id"]), registration_id,
                                     autofocus=True) + buttons(button("등 위치 저장", class_="primary"))
                body += panel("등 위치 변경", form(f"{base}/slot", controls, class_="form-grid"))
            else:
                actions += link("등 위치 변경", f"{base}/slot", class_="button secondary")
        if not action:
            actions += domain_links("registration", registration=registration_id)
        back = base if action else url("/intake", household=record["household_id"], event=record["event_id"])
        title = "회비입력" if action == "pay" else "등 위치 변경" if action == "slot" else "행사접수 상세"
        return self.content(title, body, back=back, actions=actions, status=self.error_status())

    def ledger(self):
        day = svc.date_value(self.query.get("date") or db.today(), "날짜")
        direction = self.query.get("direction", "")
        controls = (
            field("날짜", input_box, "date", day, type="date", required=True, autofocus=True)
            + field("수입/지출", select_box, "direction", (("", "전체"), *svc.DIRECTIONS), direction)
            + buttons(button("조회", class_="secondary"))
        )
        records = svc.ledger_rows(self.conn, day, day, direction=direction)
        snapshot = svc.get_close(self.conn, day)
        actions = []
        back = url("/ledger", date=day, direction=direction)
        if not snapshot:
            actions.extend([
                link("수입 입력", url("/ledger/new", date=day, direction="수입", return_to=back), class_="button primary"),
                link("지출 입력", url("/ledger/new", date=day, direction="지출", return_to=back), class_="button secondary"),
            ])
        actions.append(link("일일 결산", url("/ledger/close", date=day), class_="button secondary"))
        if self.user["role"] in (auth.ADMIN, auth.CLERK):
            actions.append(link("이체 증빙", "/ledger/bank-evidence", class_="button secondary"))
        heading = f'{day} · {"결산 완료" if snapshot else "거래 내역"}'
        body = panel("날짜 조회", form("/ledger", controls, method="get", class_="filters"))
        body += panel(heading, ledger_metrics(svc.totals(records)) + ledger_table(records, back))
        return self.content("사찰 수입·지출", body, actions="".join(actions), status=self.error_status())

    def ledger_editor(self, ledger_id=None):
        if ledger_id:
            existing = dict(svc.get_ledger(self.conn, ledger_id))
            self.attempt(lambda: svc.ensure_editable(self.conn, existing))
        else:
            existing = {}
        data = self.fields if self.fields is not None else self.query
        return_to = ledger_return(data.get("return_to"), existing.get("tx_date") or data.get("date"))
        path = f"/ledger/{ledger_id}/edit" if ledger_id else "/ledger/new"
        values = {
            "tx_date": self.query.get("date", db.today()),
            "direction": self.query.get("direction", "수입"),
            "household_id": self.query.get("household", ""),
            "worker": "종무실",
            **existing,
        }
        if self.fields is not None and not self.error:
            changes = bulk_fields(self.fields, "tx_date direction account_id amount memo payer_name household_id worker method")
            if ledger_id:
                changes = {key: value for key, value in changes.items() if key in self.fields}
            values.update(changes)
            if ledger_id:
                self.attempt(lambda: svc.update_ledger(self.conn, ledger_id, **changes))
                saved = ledger_id
            else:
                saved = self.attempt(lambda: svc.add_ledger(self.conn, **changes))
            if not self.error:
                self.record_update("ledger", saved, existing, svc.get_ledger(self.conn, saved), LEDGER_AUDIT_VALUES)
                return ledger_redirect(return_to, "ledger-saved")
        title = "수입지출 수정" if ledger_id else "수입지출 입력"
        if existing and (existing["status"] != "미결산" or svc.receipt_uses_ledger(self.conn, ledger_id)):
            return self.content(title, "", back=return_to, status=self.error_status())
        linked = svc.linked_payment(self.conn, ledger_id) if ledger_id else None
        direction = values["direction"]
        options = account_controls(svc.accounts(self.conn), values.get("account_id"), linked is not None)
        households = [("", "연결 안 함")] + [(row["id"], household_label(row))
                                          for row in svc.search_households(self.conn)]
        controls = (
            hidden("return_to", return_to)
            + field("날짜", input_box, "tx_date", values["tx_date"], type="date", required=True, autofocus=True)
            + field("수입/지출", select_box, "direction", svc.DIRECTIONS, direction,
                                          data_account_direction=True, disabled=bool(linked))
            + options
            + field("금액 (원)", input_box, "amount", values.get("amount"), type="number", min=1, max=svc.MAX_MONEY,
                                          required=True)
            + field("구분", select_box, "method", svc.METHODS, values.get("method", "현금"))
            + field("축원", select_box, "household_id", households, values.get("household_id"), disabled=bool(linked))
            + field("입금자명", input_box, "payer_name", values.get("payer_name"), maxlength=60, readonly=bool(linked),
                    hint=svc.receipt_payer_note(existing) if existing else "")
            + field("작업자", input_box, "worker", values["worker"], maxlength=60, required=True)
            + field("내역", textarea, "memo", values.get("memo"), maxlength=2000, rows=2, wide=True)
        )
        if linked:
            controls += (hidden("direction", direction) + hidden("account_id", values["account_id"])
                         + hidden("household_id", values["household_id"]))
            controls += '<p class="hint wide">행사 회비로 기록한 금액, 날짜, 구분, 내역은 회비납부내역에도 반영됩니다.</p>'
        controls += buttons(button("저장", class_="primary"))
        return self.content(title, panel("거래 정보", form(path, controls, class_="form-grid", data_account_form=True)),
                            back=return_to, status=self.error_status())

    def ledger_action(self, ledger_id, action):
        row = svc.get_ledger(self.conn, ledger_id)
        return_to = ledger_return(self.fields.get("return_to"), row["tx_date"])
        if action == "restore":
            mutation, notice = svc.restore_ledger, "ledger-restored"
        else:
            mutation, notice = svc.delete_ledger, "ledger-deleted"
        self.attempt(lambda: mutation(self.conn, ledger_id))
        if not self.error:
            self.record_update("ledger", ledger_id, row, svc.get_ledger(self.conn, ledger_id), LEDGER_AUDIT_VALUES)
            return ledger_redirect(return_to, notice)
        body = panel("거래 내역", metrics((("거래일", row["tx_date"]), ("금액", money(row["amount"])),
                                          ("상태", row["status"]))))
        return self.content("수입지출 처리", body, back=return_to, status=self.error_status())

    def ledger_close(self):
        data = self.fields if self.fields is not None else self.query
        day = svc.date_value(data.get("date") or db.today(), "결산일")
        if self.fields is not None:
            self.attempt(lambda: svc.close_day(self.conn, day, self.fields.get("worker") or "종무실"))
            if not self.error:
                closed = svc.get_close(self.conn, day)
                self.record_write("daily_close", closed["id"], "status", "closed_on", "income", "expense", "net", "count")
                return self.redirect("/ledger/close", "closed", date=day)
        controls = (
            field("날짜", input_box, "date", day, type="date", required=True, autofocus=True)
            + buttons(button("조회", class_="secondary"))
        )
        closed = svc.get_close(self.conn, day)
        records = svc.ledger_rows(self.conn, day, day, status="결산" if closed else "미결산")
        summary = closed if closed else svc.totals(records)
        body = panel("결산일 조회", form("/ledger/close", controls, method="get", class_="filters"))
        close_body = ledger_metrics(summary)
        if closed:
            close_body += (f'<p class="record-line"><strong>결산 완료</strong><span>작업자 {h(closed["worker"])}</span>'
                           f'<time>{h(closed["closed_at"][:16].replace("T", " "))}</time></p>')
        close_body += ledger_table(records, url("/ledger", date=day), actions=False)
        if not closed:
            close_controls = (
                hidden("date", day)
                + field("작업자", input_box, "worker", data.get("worker", "종무실"), maxlength=60, required=True)
                + buttons(button("일일 결산 처리", class_="primary", disabled=not records))
            )
            close_body += form("/ledger/close", close_controls, class_="filters close-form",
                               data_confirm="선택한 날짜의 모든 미결산 내역을 결산하시겠습니까?")
        body += panel("결산 내역" if closed else "결산 대상 · 미결산", close_body)
        return self.content("일일 결산", body, back=url("/ledger", date=day), status=self.error_status())

    def transfer_download(self, kind, extension, rows, *, entity_id=None):
        payload, content_type, count = transfer.binary_export(rows, extension)
        auth.audit(self.conn, self.user, f"export.{kind}", kind, entity_id, {"rows": count})
        self.attachment = (f"{kind}.{extension}", content_type)
        return HTTPStatus.OK, payload

    def member_export(self, extension):
        contacts = self.user["role"] == auth.ADMIN
        if self.query.get("contacts") == "1" and not contacts:
            auth.audit(self.conn, self.user, "access.denied", "member_export", None,
                       {"route": "member_export", "method": "GET", "ids": []})
            self.error = auth.DENIED_ERROR
            return self.content("접근 제한", "", back="/", status=403)
        if self.query.get("contacts") == "0":
            contacts = False
        return self.transfer_download("members", extension, transfer.member_export_rows(self.conn, contacts=contacts))

    def ledger_export(self, extension):
        return self.transfer_download("ledger", extension, transfer.ledger_export_rows(
            self.conn, start=self.query.get("from"), end=self.query.get("to"),
            direction=self.query.get("direction", ""), status=self.query.get("status", ""),
            account_id=self.query.get("account_id"), worker=self.query.get("worker", ""),
        ))

    def admin_office(self):
        values = self.office
        if self.fields is not None:
            result = self.attempt(lambda: office_profile.save(self.conn, self.fields))
            if result is not None:
                previous, updated = result
                changed = tuple(key for key in updated if updated[key] != previous[key])
                self.record_write("office_profile", 1, *changed)
                return self.redirect("/admin/office", "office-saved")
            values = values | self.fields
        controls = "".join(
            field(label, input_box, key, values.get(key), maxlength=limit, required=key == "office_name")
            for key, (label, limit) in office_profile.LABELS.items()
        ) + buttons(button("저장", class_="primary"))
        return self.content("사찰 정보", panel("종무실 표시 정보", form("/admin/office", controls, class_="form-grid")),
                            status=self.error_status())

    def memorial_archives(self):
        archives = memorial_archive.workbooks(self.conn)
        rows = [
            (link(row["source_name"], "/admin/temple-archive/" + row["digest"]),
             badge("이전 판본") if row["workbook_format"] == "memorial-2015-legacy" else "",
             h(row["worksheet"]), h(row["row_count"]), h(row["saved_at"][:10]))
            for row in archives
        ]
        actions = ""
        if memorial_archive.live_workspace(self.conn):
            actions = link("사찰 대장 이관", "/admin/temple-archive/import", class_="button primary")
        return self.content(
            "위패·등 접수 자료 보관함",
            table(("대장", "판본", "시트", "보관 행", "이관 날짜"), rows, "보관된 사찰 대장이 없습니다."),
            actions=actions, back="/admin/import",
        )

    def memorial_archive_import(self):
        memorial_archive.require_live(self.conn)
        path = "/admin/temple-archive/import"
        back = "/admin/temple-archive"
        if self.fields is None:
            upload = field("사찰 대장 사본 (XLSX, XLS, XLT)", input_box, "file", type="file",
                           accept=".xlsx,.xls,.xlt", required=True, autofocus=True)
            return self.content(
                "사찰 대장 이관",
                form(path, upload + buttons(button("검토 시작", class_="primary")),
                     enctype="multipart/form-data", class_="stack-form"),
                back=back,
            )
        stage = svc.choice(self.fields.get("stage"), "이관 단계", ("upload", "commit"))
        filename = memorial_archive.source_display_name(self.fields.get("filename", ""))
        if stage == "commit":
            try:
                raw = b64decode(self.fields.get("payload", "").encode("ascii"), altchars=b"-_", validate=True)
            except (Base64Error, UnicodeEncodeError) as exc:
                raise svc.RuleError("위패 대장 사본을 다시 선택해 주세요.") from exc
            summary = memorial_archive.save_import(self.conn, filename, raw, self.user,
                                                   self.fields.get("review_token", ""))
            return self.redirect(back + "/" + summary["sha256"])
        raw = self.fields["file"]
        _, summary, token = memorial_archive.pending_import(self.conn, filename, raw, self.user)
        archive_title = "등 접수 대장" if summary["format"] == "lantern-register" else "위패 대장"
        if summary["already_saved"]:
            return self.content("이미 이관한 " + archive_title,
                                link("보관한 자료 보기", back + "/" + summary["sha256"]), back=back)
        columns = ("원본 행", "검토 필요 행")
        values = (h(summary["rows"]), h(summary["review_rows"]))
        if summary["format"] != "lantern-register":
            columns += ("영가 입력 칸",)
            values += (h(summary["memorial_values"]),)
        counts = table(columns, [values])
        if summary["format"] == "memorial-2015-legacy":
            counts = ('<p class="hint">입금 확인 열이 없는 이전 위패 대장입니다. 이후 판본과 대조해 주세요.</p>'
                      + counts)
        controls = (
            hidden("stage", "commit") + hidden("filename", filename) + hidden("review_token", token)
            + hidden("payload", urlsafe_b64encode(raw).decode("ascii"))
            + buttons(button("보관 확정", class_="primary"))
        )
        return self.content(archive_title + " 이관 검토", f"<p>{h(filename)}</p>" + counts + form(path, controls), back=back)

    def memorial_archive_detail(self, digest):
        workbook, rows = memorial_archive.workbook_rows(self.conn, digest)
        labels = {
            "number-only": "번호만 기재",
            "sheet-note": "시트 메모",
            "cell-error": "원본 셀 오류",
            "conflicting-merge-groups": "병합 범위가 서로 다름",
            "group-names-differ": "병합 범위에서 명단이 다름",
            "merged-cell-has-value": "병합 아래에 별도 값이 있음",
            "missing-memorial-entries": "영가 기록 미기재",
            "prior-memorial-revision": "이전 판본 · 대조 필요",
            "missing-applicant": "신청자 또는 명단 미기재",
            "missing-enshrinement-data": "신청 또는 비고 미기재",
            "index-only": "순번만 기재",
        }
        base = "/admin/temple-archive/" + digest
        lantern = workbook["workbook_format"] == "lantern-register"
        review = self.query.get("review") == "1"
        if review:
            rows = [row for row in rows if row["issues"]]
        requested = self.query.get("page", "1")
        page = int(requested) if re.fullmatch(r"[1-9][0-9]{0,3}", requested) else 1
        page_size = 50
        maximum_page = max(1, (len(rows) + page_size - 1) // page_size)
        page = min(page, maximum_page)
        start = (page - 1) * page_size
        display = []
        for row in rows[start:start + page_size]:
            status = "<br>".join(h(labels.get(issue, issue)) for issue in row["issues"])
            if lantern:
                source = f'{row["source_sheet"]} · {row["source_line"]}행'
                source_values = "<br>".join(f'{h(cell["label"])} {h(cell["value"])}'
                                            for cell in row["source_cells"] if cell["column"] not in ("A", "B", "C"))
                display.append((link(source, f'{base}/{row["row_number"]}'), h(row["sequence"]),
                                h(row["applicant"]), h(row["dharma_name"]), source_values, status))
                continue
            source = str(row["row_number"])
            if row["group_row_number"] != row["row_number"]:
                source += f' (병합 시작 {row["group_row_number"]}행)'
            memorial = "<br>".join(h(entry["relationship"] + " · " + entry["value"])
                                    for entry in row["entries"])
            display.append((
                link(source, f'{base}/{row["row_number"]}'), h(row["sequence"]), h(row["applicant"]),
                h(row["dharma_name"]),
                h(row["declared_count"]), memorial, h(row["request"]), h(row["note"]),
                h(row["payment_confirmation"]), status,
            ))
        pagination = []
        for label, number in (("이전 페이지", page - 1), ("다음 페이지", page + 1)):
            if 1 <= number <= maximum_page:
                pagination.append(link(label, base + f"?page={number}&review={int(review)}"))
        headers = (("원본 위치", "번호", "신도명", "불명", "접수 기록", "검토") if lantern else
                   ("원본 행", "순번", "명단·이름", "법명", "영가수", "영가 기록", "신청", "비고", "입금 확인", "검토"))
        body = (
            f'<p>{h(workbook["source_name"])} · {h(workbook["worksheet"])} · '
            f'{len(rows)}행 · {page}/{maximum_page} 페이지</p>'
            + link("전체 행" if review else "검토 필요 행", base + ("?review=0" if review else "?review=1"))
            + table(headers, display, "해당하는 행이 없습니다.")
            + " ".join(pagination)
        )
        return self.content("등 접수 대장 확인" if lantern else "위패 대장 확인", body,
                            back="/admin/temple-archive")

    def memorial_archive_row(self, digest, row_value):
        row_number = svc.record_id(row_value, "원본 행")
        back = "/admin/temple-archive/" + digest
        path = f"{back}/{row_number}"
        source = memorial_archive.source_row(self.conn, digest, row_number)
        row = source["row"]
        if "source_cells" in row:
            if self.fields is not None:
                raise svc.RuleError("등 접수 대장 행에서는 원본 내용을 조회할 수 있습니다.")
            heading = h(source["source_name"]) + " · " + h(row["source_sheet"]) + f' · {row["source_line"]}행'
            values = [(h(cell["column"]), h(cell["label"]), h(cell["value"])) for cell in row["source_cells"]]
            actions = link("축원 초안", path + "/household", class_="button primary") if row["applicant"].strip() else ""
            return self.content("등 접수 대장 행", f"<p>{heading}</p>" + table(("열", "구분", "원본 값"), values),
                                actions=actions, back=back)
        if self.fields is not None:
            stage = svc.choice(self.fields.get("stage"), "연결 단계", ("confirm", "remove"))
            if stage == "remove":
                link_id = svc.record_id(self.fields.get("link_id"), "연결")
                memorial_archive.remove_link(self.conn, digest, row_number, link_id, self.user)
                return self.redirect(path, "memorial-link-removed")
            memorial_archive.confirm_link(
                self.conn, digest, row_number, self.fields.get("column"), self.fields.get("code"),
                self.user, self.fields.get("review_token", ""),
            )
            return self.redirect(path, "memorial-link-saved")
        headers = ("명단·이름", "법명", "영가수", "신청", "비고", "입금 확인")
        values = (row["applicant"], row["dharma_name"], row["declared_count"],
                  row["request"], row["note"], row["payment_confirmation"])
        contents = f'<p>{h(source["source_name"])} · {h(source["worksheet"])} · {row_number}행</p>'
        if source["workbook_format"] == "memorial-2015-legacy":
            contents += '<p class="hint">이전 판본입니다. 입금 확인 열이 없습니다.</p>'
        contents += table(headers, [tuple(map(h, values))])
        if row["entries"]:
            contents += table(("열", "관계 구분", "원문"),
                              [(h(e["column"]), h(e["relationship"]), h(e["value"])) for e in row["entries"]])
        body = panel("원본 기록", contents)

        links = []
        for record in memorial_archive.links_for_row(self.conn, digest, row_number):
            name = (link(record["spirit_name"], f'/chukwon/{record["household_id"]}/spirit/{record["spirit_id"]}')
                    if record["spirit_id"] else h("현재 정보 없음"))
            remove = form(path, hidden("stage", "remove") + hidden("link_id", record["id"])
                          + button("연결 해제", class_="quiet"),
                          data_confirm="위패 대장과 이 영가의 연결을 해제하시겠습니까?")
            links.append((h(record["column_name"]), h(record["public_code"]), name,
                          h(record["chukwon_no"]), remove))
        body += panel("저장한 연결", table(("열", "영가코드", "영가명", "축원번호", "관리"), links,
                                      "확인하여 연결한 영가가 없습니다."))
        if row["entries"]:
            column = self.query.get("column", "")
            code = self.query.get("code", "")
            choices = tuple((entry["column"], f'{entry["column"]} · {entry["relationship"]}')
                            for entry in row["entries"])
            controls = (
                field("원본 열", select_box, "column", choices, column)
                + field("영가코드", input_box, "code", code, maxlength=18, required=True)
                + buttons(button("연결 검토", class_="primary"), link("영가관리", "/spirits", class_="button"))
            )
            body += panel("영가 연결", form(path, controls, method="get", class_="filters"))
            if code:
                entry, target, token = memorial_archive.link_preview(self.conn, digest, row_number, column,
                                                                    code, self.user)
                comparison = table(("원본 영가 기록", "현재 영가", "축원번호", "복위"),
                                   [(h(entry["value"]), h(target["name"]), h(target["chukwon_no"]),
                                     h(target["sponsor_name"]))])
                confirmation = form(path, hidden("stage", "confirm") + hidden("column", column)
                                    + hidden("code", target["public_code"]) + hidden("review_token", token)
                                    + buttons(button("연결 확정", class_="primary")))
                body += panel("연결할 기록 확인", comparison + confirmation)
        actions = link("축원 초안", path + "/household", class_="button primary") if row["applicant"].strip() else ""
        return self.content("위패 대장 행", body, actions=actions, back=back)

    def archive_household(self, digest, row_value):
        row_number = svc.record_id(row_value, "원본 행")
        source = memorial_archive.source_row(self.conn, digest, row_number)
        row = source["row"]
        applicant = row["applicant"].strip()
        if not applicant:
            raise svc.RuleError("원본에 신청자 이름이 있는 대장 행을 선택해 주세요.")
        back = f"/admin/temple-archive/{digest}/{row_number}"
        path = back + "/household"
        recorded = self.conn.execute("""
            SELECT 1 FROM audit_log WHERE action = 'archive_household'
            AND json_extract(CASE WHEN json_valid(detail_json) THEN detail_json ELSE '{}' END,
                             '$.related.digest') = ?
            AND json_extract(CASE WHEN json_valid(detail_json) THEN detail_json ELSE '{}' END,
                             '$.related.row') = ? LIMIT 1
        """, (digest, row_number)).fetchone()
        if recorded:
            raise svc.RuleError("이 대장 행에서 새 축원을 이미 저장했습니다.")
        values = self.fields if self.fields is not None else {
            "head_name": row["applicant"], "head_dharma_name": row["dharma_name"],
        }
        entered_name = values.get("head_name", "").strip()
        candidates = self.conn.execute("""
            SELECT h.*, m.name AS head_name, m.dharma_name, m.relation AS head_relation,
                   m.calendar AS head_calendar, m.birth_y, m.birth_m, m.birth_d, m.birth_hour,
                   m.mobile AS head_mobile, m.ord AS head_order, m.family_note
            FROM household h JOIN member m ON m.id = h.head_member_id AND m.household_id = h.id
            WHERE m.name IN (?, ?) ORDER BY h.chukwon_no, h.id
        """, (applicant, entered_name)).fetchall()
        review = db.signed_review(self.conn, "archive_household", [
            self.user["id"], self.session_token, digest, row_number, [tuple(match) for match in candidates],
        ])
        supplied = values.get("archive_review", "")
        reviewed = hmac.compare_digest(review.encode("ascii"), supplied.encode("utf-8"))
        acknowledged = reviewed and svc.flag(values.get("different_household"))
        if self.fields is not None and not reviewed:
            self.error = "원본 행과 동일한 이름의 기존 축원을 다시 확인해 주세요."
        elif self.fields is not None:
            def save():
                if candidates and not acknowledged:
                    raise svc.RuleError("같은 이름의 축원과 대조하고 별도 세대인지 확인해 주세요.")
                with db.atomic(self.conn):
                    fields = self.household_changes()
                    fields["kind"] = self.fields.get("kind", "신도")
                    household_id = svc.create_household(self.conn, self.fields.get("head_name"),
                                                        **fields)
                    saved = svc.get_household(self.conn, household_id)
                    svc.save_member(self.conn, household_id, saved["head_member_id"],
                                    dharma_name=self.fields.get("head_dharma_name"))
                    return saved

            saved = self.attempt(save)
            if saved is not None:
                self.record_update("household", saved["id"], {}, saved,
                                   related={"digest": digest, "row": row_number,
                                            "member": saved["head_member_id"]})
                return self.redirect(f'/chukwon/{saved["id"]}', "household-saved")
        sheet = row.get("source_sheet", source["worksheet"])
        source_line = row.get("source_line", row_number)
        heading = f'{h(source["source_name"])} · {h(sheet)} · {h(source_line)}행'
        if source["workbook_format"] == "memorial-2015-legacy":
            heading += " · 이전 판본"
        intro = panel("원본 기록", f'<p>{heading}</p><p>신청자 {h(applicant)} · 불명 {h(row["dharma_name"])}</p>')
        confirm = ""
        if candidates:
            matches = [(link(household_label(match), f'/chukwon/{match["id"]}'), h(match["dharma_name"]),
                        "원본 신청자" if match["head_name"] == applicant else "입력한 대주")
                       for match in candidates]
            intro += panel("동일한 이름의 기존 축원", table(("축원", "대주 법명", "일치 기준"), matches))
            confirm = check("different_household", "기존 축원과 다른 세대임을 확인했습니다",
                            acknowledged, required=True)
        review_fields = (
            hidden("archive_review", review)
            + field("대주 법명(불명)", input_box, "head_dharma_name", values.get("head_dharma_name"), maxlength=60)
            + confirm
        )
        editor = self.household_form(values, path, new=True, review_fields=review_fields, save_label="축원 초안 저장")
        title = "등 접수 대장" if "source_cells" in row else "위패 대장"
        return self.content(title + " 축원 초안", intro + panel("새 축원", editor), back=back,
                            status=self.error_status())

    def admin_import(self):
        exports = buttons(link("신도 CSV 내보내기", "/export/members.csv", class_="button secondary"),
                          link("신도 Excel 내보내기", "/export/members.xlsx", class_="button secondary"))
        if self.fields is None:
            upload = field("가져올 파일 (CSV 또는 XLSX)", input_box, "file", type="file",
                           accept=".csv,.xlsx", required=True, autofocus=True)
            contents = ('<p>최대 5MB, 자료 50,000행까지 검토할 수 있습니다.</p>'
                        + form("/admin/import", upload + buttons(button("검토 시작", class_="primary")),
                               enctype="multipart/form-data", class_="stack-form") + exports)
            archived = link("위패·등 접수 자료 보관함", "/admin/temple-archive", class_="button secondary")
            return self.content("자료 가져오기", panel("신도 자료", contents) + archived)
        stage = svc.choice(self.fields.get("stage"), "가져오기 단계", ("upload", "review", "commit"))
        filename = self.fields.get("filename", "")
        if stage == "upload":
            data = self.fields["file"]
            extension = Path(filename).suffix.lower()
        else:
            extension = svc.choice(self.fields.get("extension"), "파일 형식", (".csv", ".xlsx"))
            try:
                data = b64decode(self.fields.get("payload", "").encode("ascii"), altchars=b"-_", validate=True)
            except (Base64Error, UnicodeError) as exc:
                raise svc.RuleError("가져올 파일을 다시 선택해 주세요.") from exc
            filename = "members" + extension
        choices = transfer.cli_choices([
            f"{name.removeprefix('choice_')}={value}" for name, value in self.fields.items()
            if name.startswith("choice_") and value
        ])
        if stage == "commit":
            try:
                result = transfer.commit_import(self.conn, filename, data, choices, self.user,
                                                self.fields.get("review_token", ""))
            except transfer.StaleReview as exc:
                self.error = str(exc)
                review = transfer.dry_run(self.conn, filename, data)
                return self.render_import_review(review, extension, data, {}, status=409)
            return self.render_import_result(result, exports)
        review = transfer.dry_run(self.conn, filename, data, choices)
        return self.render_import_review(review, extension, data, choices)

    def render_import_review(self, review, extension, data, choices, *, status=200):
        pending = {group.number: group for group in review.groups if group.candidates}
        families = {number: candidate for group in review.groups for number, candidate in group.family_candidates.items()}
        heads = {row.number: row.head for group in review.groups for row in group.rows}
        differences = {}
        for group in review.groups:
            for number, label, previous, incoming in group.differences():
                differences.setdefault(number, []).append((h(label), h(previous), h(incoming)))
        rows = []
        for number, state, message in review.results:
            controls = ""
            if state == transfer.AMBIGUOUS and number in families:
                candidate = families[number]
                options = (("", "선택하세요"), (candidate["id"], f'기존 가족 #{candidate["id"]} 갱신'),
                           ("new", "새 가족으로 추가"), ("skip", "건너뛰기"))
                controls = field(f"{number}행 가족 처리", select_box, f"choice_family_{number}", options, required=True)
            elif state == transfer.AMBIGUOUS:
                group = pending[number]
                numbered = bool(group.rows[0].household_no)
                options = [("", "선택하세요")]
                options.extend((item["id"], f'기존 세대 #{item["chukwon_no"]}' + (" 갱신" if numbered else ""))
                               for item in group.candidates)
                options.extend((("new", "새 세대로 추가" if numbered else "새 세대"), ("skip", "건너뛰기")))
                controls = field(f"{number}행 처리", select_box, f"choice_{number}", options, required=True)
            changes = differences.get(number) if state in (transfer.UPDATE, transfer.AMBIGUOUS) else None
            comparison = table(("항목", "현재 값", "가져올 값"), changes) if changes else ""
            rows.append((h(number), h(heads.get(number, "—")), h(state), h(message or "—"), comparison, controls))
        counts = table(tuple(review.counts), [tuple(h(count) for count in review.counts.values())])
        details = table(("행", "대주", "처리 결과", "축원번호 또는 안내", "변경 항목", "선택"), rows)
        payload = hidden("payload", urlsafe_b64encode(data).decode("ascii")) + hidden("extension", extension)
        selected = "".join(hidden(f"choice_{number}", value) for number, value in choices.items())
        if review.ready:
            token = transfer.review_token(self.conn, review, choices, self.user)
            details = form("/admin/import", details + payload + selected + hidden("stage", "commit")
                           + hidden("review_token", token) + buttons(button("확정", class_="primary")))
        elif review.counts[transfer.AMBIGUOUS] and not review.counts[transfer.ERROR]:
            details = form("/admin/import", details + payload + selected + hidden("stage", "review")
                           + buttons(button("선택 검토", class_="primary")))
        body = panel("검토 집계", counts) + panel("행별 검토", details)
        return self.content("자료 가져오기 검토", body, status=status, back="/admin/import")

    def render_import_result(self, result, exports):
        counts = []
        for name, label in (("household", "축원 세대"), ("member", "가족")):
            counts.append((h(label), *(h(result[key][name]) for key in ("before", "expected", "actual"))))
        numbers = ", ".join(result["household_numbers"]) or "변경 없음"
        body = table(("항목", "저장 전", "예상 건수", "실제 건수"), counts)
        body += f'<p role="status">변경한 축원번호 {h(numbers)}</p>' + exports
        return self.content("가져오기 대조 결과", panel("저장 건수", body), back="/admin/import")

    def ledger_report(self):
        period = self.query.get("period", "일")
        start_field = self.query.get("date") or db.today()
        end_field = self.query.get("end") or start_field
        start, end = svc.period_bounds(period, start_field, end_field)
        direction = self.query.get("direction", "")
        status = self.query.get("status", "")
        account_id = self.query.get("account_id", "")
        worker = self.query.get("worker", "")
        controls = (
            field("일/월/년/기간", select_box, "period", ("일", "월", "년", "기간"), period, autofocus=True,
                                           data_report_period=True)
            + field("기준일", input_box, "date", start_field, type="date", required=True)
            + field("기간 마지막 날", input_box, "end", end_field, type="date", data_report_end=True)
            + field("수입/지출", select_box, "direction", (("", "전체"), *svc.DIRECTIONS), direction)
            + field("조회 구분", select_box, "status", (("", "입출금내역"), ("삭제", "삭제내역"),
                                                      ("미결산", "미결산내역"), ("결산", "결산내역")), status)
            + field("계정과목", select_box, "account_id", account_report_options(svc.accounts(self.conn)), account_id)
            + field("작업자", input_box, "worker", worker, maxlength=60)
            + buttons(button("조회", class_="primary"))
        )
        records = svc.ledger_rows(self.conn, start, end, direction=direction, status=status,
                                  account_id=account_id, worker=worker)
        page_size = 100
        last_page = max(1, (len(records) + page_size - 1) // page_size)
        requested = svc.number(self.query.get("page", "1"), "페이지", 1, 100_000)
        page_number = min(requested, last_page)
        offset = (page_number - 1) * page_size
        report_scope = {"period": period, "date": start_field, "end": end_field, "direction": direction,
                        "status": status, "account_id": account_id, "worker": worker}
        back = url("/ledger/report", **report_scope, page=page_number if page_number > 1 else None)
        nearby = []
        for label, number in (("이전 페이지", page_number - 1), ("다음 페이지", page_number + 1)):
            if 1 <= number <= last_page:
                nearby.append(link(label, url("/ledger/report", **report_scope, page=number), class_="button"))
        body = panel("조회 조건", form("/ledger/report", controls, method="get", class_="form-grid report-filters"))
        legend = str(start) if start == end else f"{start} ~ {end}"
        actions = ""
        if self.user["role"] in auth.ROLE_POLICY[("ledger_export", "GET")]:
            filters = {"from": start, "to": end, "direction": direction, "status": status,
                       "account_id": account_id, "worker": worker}
            actions = buttons(*(link(f"{kind} 내보내기", url(f"/export/ledger.{ext}", **filters),
                                     class_="button secondary") for kind, ext in (("CSV", "csv"), ("Excel", "xlsx"))))
            days = (date.fromisoformat(end) - date.fromisoformat(start)).days
            closing = url("/ledger/closing", **{"from": start if days <= 365 else end, "to": end})
            actions += buttons(link("여러 날 결산 검토", closing, class_="button secondary"))
        summary = f'<p>전체 {len(records):,}건 · {page_number}/{last_page} 페이지</p>'
        visible = records[offset:offset + page_size]
        batch_state = "삭제" if status == "삭제" else "미결산"
        selected_ids = set()
        batch_controls = ""
        if self.user["role"] in auth.ROLE_POLICY[("ledger_batch.review", "POST")]:
            selected_ids = {row["id"] for row in visible
                            if row["status"] == batch_state and (batch_state == "삭제" or not row["has_receipt"])}
        if selected_ids:
            choices = (("restore", "삭제 취소·복원"),) if batch_state == "삭제" else (
                ("date", "날짜 변경"), ("delete", "삭제내역으로 이동"),
            )
            batch_controls = form(
                "/ledger/selected",
                hidden("stage", "preview") + hidden("return_to", back)
                + check("all_visible", "이 페이지의 처리 가능한 거래 모두 선택", data_ledger_batch_all=True)
                + '<span data-ledger-batch-count aria-live="polite">0건 선택</span>'
                + field("선택 거래 처리", select_box, "operation", choices, choices[0][0], data_ledger_batch_action=True)
                + (field("새 날짜", input_box, "destination", type="date", data_ledger_batch_date=True)
                   if batch_state == "미결산" else "")
                + buttons(button("선택 거래 검토", class_="primary", data_ledger_batch_review=True)),
                id="ledger-selected", class_="filters", data_ledger_batch=True,
            )
        listing = ledger_table(visible, back, selectable=selected_ids)
        body += panel(legend, actions + ledger_metrics(svc.totals(records)) + summary
                      + batch_controls + listing + buttons(*nearby))
        return self.content("수입지출현황", body, back="/ledger")


def slot_grid(slots, selected, registration_id=None, *, prefix="", autofocus=False):
    inputs = []
    for row in slots:
        occupied = row["registration_id"] is not None and row["registration_id"] != registration_id
        location = row["location_label"].removeprefix(prefix + " ") if prefix else row["location_label"]
        checked = str(row["id"]) == str(selected) and not occupied
        ident = f'slot-{row["id"]}'
        selector = input_box("slot_id", row["id"], type="radio", disabled=occupied,
                             required=not occupied, checked=checked, autofocus=autofocus and checked, id=ident)
        inputs.append(
            f'<label class="slot{" occupied" if occupied else ""}" for="{ident}" title="{h(row["location_label"])}">'
            f'{selector}'
            f'<span><strong>{h(row["slot_no"])}번</strong> <small>{h(location)}</small> '
            f'<small>{h("배정됨") if occupied else ""}</small></span></label>'
        )
    return (
        '<fieldset class="slots wide"><legend>등 위치</legend>'
        f'<div class="slot-tools"><p>{h(prefix)}{" · " if prefix else ""}배정된 위치는 선택할 수 없습니다.</p>'
        f'{check("free_only", "빈번호보기", data_free_slots=True)}</div>'
        f'<div class="slot-grid">{"".join(inputs)}</div></fieldset>'
    )


def registration_table(rows, *, show_created_on=False):
    entries = [
        (link(f'{row["event_year"]} · {row["event_name"]}', f'/intake/{row["id"]}'),
         h(row["reg_no"]), *((h(row["created_on"]),) if show_created_on else ()),
         link(household_label(row), f'/chukwon/{row["household_id"]}'),
         h(row["applicant"]), h(row["location_label"] or "—"), h(money(row["pledged"])),
         h(money(row["paid"])), h(money(row["outstanding"])), badge(row["payment_status"]),
         link("입금", f'/intake/{row["id"]}/pay', class_="button quiet") if row["payment_status"] == "미수" else "")
        for row in rows
    ]
    date_heading = ("접수일",) if show_created_on else ()
    balance_headings = ("누적 입금액", "현재 미납금") if show_created_on else ("입금액", "미납금")
    return table(("행사", "접수번호", *date_heading, "축원", "신청자", "등 위치", "동참금",
                  *balance_headings, "상태", "관리"), entries, "접수 내역이 없습니다.")


def account_controls(accounts, selected, locked=False):
    selected_row = next((row for row in accounts if str(row["id"]) == str(selected)), None)
    root_selected = selected_row["root_id"] if selected_row else None
    middle_selected = selected_row["middle_id"] if selected_row else None
    tags = {"관": [], "항": [], "목": []}
    for row in accounts:
        level = row["level"]
        label = row["name"]
        active_id = {"관": root_selected, "항": middle_selected, "목": selected}.get(level)
        if level == "항":
            parent = next(account["name"] for account in accounts if account["id"] == row["parent_id"])
            label = f"{parent} › {label}"
        if level == "목":
            label = f'{row["root_name"]} › {row["middle_name"]} › {label}'
        tags[level].append(f'<option{attributes(value=row["id"], data_direction=row["direction"],
                                                 data_parent=row["parent_id"], data_root=row["root_id"],
                                                 selected=str(row["id"]) == str(active_id))}>{h(label)}</option>')

    controls = []
    for level, data_name in (("관", "data_account_root"), ("항", "data_account_middle"), ("목", "data_account_leaf")):
        leaf = level == "목"
        options = f'<option value="">{"선택" if leaf else "전체"}</option>{"".join(tags[level])}'
        controls.append(field(f"계정명({level})", select_html, "account_id" if leaf else None, options,
                              ident=data_name.removeprefix("data_").replace("_", "-"),
                              disabled=locked, required=leaf and not locked, **{data_name: True}))
    return "".join(controls)


def account_report_options(accounts):
    by_id = {row["id"]: row for row in accounts}
    choices = [("", "전체 계정")]
    for row in accounts:
        names = [row["name"]]
        current = row
        while current["parent_id"] is not None:
            current = by_id[current["parent_id"]]
            names.append(current["name"])
        path = " › ".join(reversed(names))
        choices.append((row["id"], f'{row["direction"]} · {path}'))
    return [choices[0], *sorted(choices[1:], key=lambda pair: pair[1])]


def ledger_return(value, fallback_day):
    if value:
        try:
            parsed = urlsplit(value)
        except ValueError:
            return url("/ledger", date=fallback_day)
        if (not parsed.netloc and not parsed.scheme and
                (parsed.path in ("/ledger", "/ledger/report") or re.fullmatch(r"/chukwon/[0-9]+/history", parsed.path))):
            names = ("date", "direction", "period", "end", "status", "account_id", "worker", "page")
            params = {key: values[-1] for key, values in parse_qs(parsed.query).items() if key in names}
            return url(parsed.path, **params)
    return url("/ledger", date=fallback_day)


def ledger_redirect(return_to, notice):
    separator = "&" if "?" in return_to else "?"
    return HTTPStatus.SEE_OTHER, return_to + separator + urlencode({"notice": notice})


def ledger_table(rows, return_to, *, actions=True, selectable=()):
    entries = []
    for row in rows:
        path = f'/ledger/{row["id"]}'
        action = ""
        if actions and row["status"] == "미결산" and not row["has_receipt"]:
            action = buttons(link("수정", url(f"{path}/edit", return_to=return_to), class_="button quiet"),
                             form(f"{path}/delete", hidden("return_to", return_to) + button("삭제", class_="quiet danger"),
                                  data_confirm="이 거래를 삭제내역으로 이동하시겠습니까?"))
        if actions and row["status"] == "삭제":
            action = form(f"{path}/restore", hidden("return_to", return_to) + button("복원", class_="quiet"))
        columns = (
            h(row["tx_date"]), badge(row["direction"]), h(row["account_path"] or row["account_name"]),
            h(money(row["amount"])), h(row["memo"] or "—"), h(row["payer_name"] or "—"),
            h(row["chukwon_no"] or "—"), h(row["method"]), h(row["worker"]), badge(row["status"]),
        )
        if selectable:
            selector = input_box("ledger_ids", row["id"], type="checkbox", form="ledger-selected",
                                 aria_label=f'거래 {row["id"]} 선택') if row["id"] in selectable else ""
            columns = (selector, *columns)
        entries.append(columns + (action,) if actions else columns)
    headings = ("날짜", "수입/지출", "계정과목", "금액", "내역", "입금자명", "축원번호", "구분", "작업자", "상태")
    if selectable:
        headings = ("선택", *headings)
    return table(headings + ("관리",) if actions else headings, entries, "조회된 거래가 없습니다.")


ROUTES = (
    (r"/login", "login", "GET POST"),
    (r"/logout", "logout", "POST"),
    (r"/account/password", "account_password", "GET POST"),
    (r"/admin/users", "admin_users", "GET POST"),
    (r"/admin/users/([0-9]{1,18})", "admin_user", "GET POST"),
    (r"/admin/audit", "admin_audit", "GET"),
    (r"/admin/office", "admin_office", "GET POST"),
    (r"/admin/import", "admin_import", "GET POST"),
    (r"/admin/temple-archive", "memorial_archives", "GET"),
    (r"/admin/temple-archive/import", "memorial_archive_import", "GET POST"),
    (r"/admin/temple-archive/([0-9a-f]{64})", "memorial_archive_detail", "GET"),
    (r"/admin/temple-archive/([0-9a-f]{64})/([0-9]{1,18})", "memorial_archive_row", "GET POST"),
    (r"/admin/temple-archive/([0-9a-f]{64})/([0-9]{1,18})/household", "archive_household", "GET POST"),
    (r"/export/members\.(csv|xlsx)", "member_export", "GET"),
    (r"/export/ledger\.(csv|xlsx)", "ledger_export", "GET"),
    (r"/", "home", "GET"),
    (r"/chukwon", "chukwon", "GET"),
    (r"/chukwon/new", "household_new", "GET POST"),
    (r"/chukwon/road-addresses", "saved_road_address_lookup", "GET"),
    (r"/chukwon/([0-9]{1,18})", "household", "GET POST"),
    (r"/chukwon/([0-9]{1,18})/delete", "remove_household", "POST"),
    (r"/chukwon/([0-9]{1,18})/flags/confirm", "confirm_household_flags", "POST"),
    (r"/chukwon/([0-9]{1,18})/history", "household_history", "GET"),
    (r"/chukwon/([0-9]{1,18})/member/new", "member_editor", "GET POST"),
    (r"/chukwon/([0-9]{1,18})/member/([0-9]{1,18})", "member_editor", "GET POST"),
    (r"/chukwon/([0-9]{1,18})/member/([0-9]{1,18})/(head|delete)", "member_action", "POST"),
    (r"/chukwon/([0-9]{1,18})/spirit/new", "spirit_editor", "GET POST"),
    (r"/chukwon/([0-9]{1,18})/spirit/([0-9]{1,18})", "spirit_editor", "GET POST"),
    (r"/chukwon/([0-9]{1,18})/spirit/([0-9]{1,18})/delete", "remove_spirit", "POST"),
    (r"/events", "events", "GET"),
    (r"/events/new", "event_editor", "GET POST"),
    (r"/events/([0-9]{1,18})", "event_editor", "GET POST"),
    (r"/intake", "intake", "GET POST"),
    (r"/intake/([0-9]{1,18})", "registration", "GET"),
    (r"/intake/([0-9]{1,18})/(pay|slot)", "registration", "GET POST"),
    (r"/ledger", "ledger", "GET"),
    (r"/ledger/new", "ledger_editor", "GET POST"),
    (r"/ledger/close", "ledger_close", "GET POST"),
    (r"/ledger/report", "ledger_report", "GET"),
    (r"/ledger/([0-9]{1,18})/edit", "ledger_editor", "GET POST"),
    (r"/ledger/([0-9]{1,18})/(delete|restore)", "ledger_action", "POST"),
    (r"/receipts", "receipts", "GET"),
    (r"/receipts/new", "receipt_new", "GET POST"),
    (r"/receipts/statement", "receipt_statement", "GET"),
    (r"/receipts/([0-9]{1,18})/print", "receipt_preview", "GET"),
    (r"/receipts/([0-9]{1,18})/void", "receipt_void", "POST"),
    (r"/print", "print_hub", "GET"),
    (r"/spirits/mail", "memorial_mail", "POST"),
    (r"/print/(chukwon|spirit-chukwon|lamp|wipae|labels|combined|envelope|roster|dues-card)", "print_preview", "GET"),
    (r"/birthdays", "birthdays", "GET"),
    (r"/birthdays/letter", "birthday_letters", "GET POST"),
    (r"/modum", "modum", "GET POST"),
    (modum_deletion.PATH, "modum_delete_households", "POST"),
    (r"/modum/settings/new", "modum_settings", "GET POST"),
    (r"/modum/settings/([0-9]{1,18})", "modum_settings", "GET POST"),
    (r"/modum/([0-9]{1,18})/export\.xlsx", "modum_export", "GET"),
    (r"/sms", "sms", "GET POST"),
    (r"/schedule", "schedule", "GET"),
    (r"/schedule/print", "schedule_print", "GET"),
    (r"/schedule/new", "schedule_editor", "GET POST"),
    (r"/schedule/([0-9]{1,18})", "schedule_editor", "GET POST"),
    (r"/schedule/([0-9]{1,18})/delete", "schedule_delete", "POST"),
)
ROUTES = tuple((re.compile(pattern), name, methods.split()) for pattern, name, methods in ROUTES) + tuple(
    (re.compile(route.pattern), route.name, list(route.roles)) for route in domains.ROUTES
)


def parse_form(data, *, max_fields=2048, extra_multiple=()):
    params = parse_qs(data, keep_blank_values=True, max_num_fields=max_fields)
    multiple = {"member_ids", "spirit_ids", "ledger_ids", "household_ids", "close_dates", *extra_multiple}
    return {key: values if key in multiple else values[-1] for key, values in params.items()}


class Handler(BaseHTTPRequestHandler):
    def log_request(self, code="-", size="-"):
        method = getattr(self, "command", None) or "-"
        try:
            path = urlsplit(getattr(self, "path", "")).path or "-"
        except ValueError:
            path = "-"
        self.log_message("%s %s %s", method, path, code)

    def log_error(self, *_):
        # The protocol handler may include the raw request line in its error message.
        # The status and parsed path are already recorded by log_request.
        pass

    def do_GET(self):
        self.dispatch()

    def do_POST(self):
        self.dispatch()

    def dispatch(self):
        if not self.valid_host():
            self.send_text(HTTPStatus.FORBIDDEN, "로컬 주소에서 접속해 주세요.")
            return
        if self.command == "POST" and not self.same_origin():
            self.send_text(HTTPStatus.FORBIDDEN, "이 화면에서 양식을 열어 다시 시도해 주세요.")
            return
        try:
            parsed = urlsplit(self.path)
            extra_multiple = ("ids",) if parsed.path == "/receipts/statement" else ()
            query = parse_form(parsed.query, extra_multiple=extra_multiple)
        except ValueError:
            self.send_text(HTTPStatus.BAD_REQUEST, "요청 형식을 확인해 주세요.")
            return
        if self.command == "GET" and parsed.path in STATIC_FILES:
            filename, content_type = STATIC_FILES[parsed.path]
            self.respond(HTTPStatus.OK, (STATIC_ROOT / filename).read_bytes(), content_type)
            return
        token = self.read_session_token()
        fields, form_error = None, None
        if self.command == "POST" and (parsed.path == "/login" or auth.TOKEN.fullmatch(token)):
            fields, form_error = self.post_fields(parsed.path)
        with closing(db.connect(self.server.db_path)) as conn:
            page = Page(conn, parsed.path, query, fields)
            page.session_token = token
            try:
                # Hold the write lock from permission checking through the business write and audit.
                route = self.find_route(page.path)
                letter_preview = self.command == "POST" and route[0] == "birthday_letters"
                review_only = letter_preview or (route[0] in ("admin_import", "memorial_archive_import") and fields is not None
                               and fields.get("stage") != "commit")
                write_scope = (self.command == "POST" and route[0] not in (None, "login")
                               and auth.TOKEN.fullmatch(token) and not review_only)
                with db.atomic(conn) if write_scope else nullcontext():
                    status, body = self.authorized_route(page, form_error, route, refresh=not review_only)
            except svc.NotFound as exc:
                page.error = str(exc)
                status, body = page.content("자료를 찾을 수 없습니다", "", back="/", status=404)
            except svc.RuleError as exc:
                page.error = str(exc)
                status, body = page.content("입력 확인", "", back="/", status=422)
            except sqlite3.OperationalError as exc:
                if getattr(exc, "sqlite_errorcode", None) not in (sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED):
                    raise
                page.error = "다른 기록을 저장 중입니다. 잠시 후 다시 시도해 주세요."
                status, body = page.content("저장 대기", "", back="/", status=503)
        if status == HTTPStatus.SEE_OTHER:
            self.respond(status, b"", "text/html; charset=utf-8", location=body, cookie=page.set_cookie)
        elif page.attachment:
            filename, content_type = page.attachment
            self.respond(status, body, content_type, attachment=filename)
        else:
            self.respond(status, body.encode(), "text/html; charset=utf-8", cookie=page.set_cookie,
                         image_preview=parsed.path == "/messages")

    def read_session_token(self):
        cookies = SimpleCookie()
        try:
            cookies.load(self.headers.get("Cookie", ""))
        except CookieError:
            return ""
        session = cookies.get(auth.COOKIE_NAME)
        return session.value if session else ""

    def post_fields(self, path):
        content_type = self.headers.get_content_type()
        is_import = path in ("/admin/import", "/admin/temple-archive/import", "/ledger/bank-evidence")
        is_message = path == "/messages"
        is_upload = (is_import or is_message) and content_type == "multipart/form-data"
        if not is_upload and content_type != "application/x-www-form-urlencoded":
            return None, (415, "양식 형식을 확인해 주세요.")
        try:
            length = int(self.headers.get("Content-Length", "0"))
            limit = transfer.MAX_FILE * 2 if is_import else 131_072
            if is_message:
                limit += MAX_MESSAGE_IMAGE * 3
            if not 0 <= length <= limit:
                return None, (413, "입력한 자료가 너무 큽니다.")
            data = self.rfile.read(length)
            if len(data) != length:
                raise ValueError("incomplete form")
            if is_upload:
                return (self.upload_fields(data) if is_import else self.message_fields(data)), None
            max_fields = transfer.MAX_ROWS + 6 if is_import else 2048
            fields = parse_form(data.decode("utf-8"), max_fields=max_fields)
            if is_import and fields.get("stage") == "upload":
                raise ValueError("invalid upload")
            return fields, None
        except ValueError:
            return None, (400, "요청 형식을 확인해 주세요.")

    def multipart_parts(self, data):
        content_type = self.headers["Content-Type"]
        message = BytesParser(policy=policy.default).parsebytes(
            b"Content-Type: " + content_type.encode("ascii") + b"\r\n\r\n" + data)
        if not message.is_multipart() or message.defects:
            raise ValueError("invalid multipart form")
        return message.iter_parts()

    def upload_fields(self, data):
        part, = self.multipart_parts(data)
        filename = part.get_filename()
        if not filename or part.get_param("name", header="content-disposition") != "file":
            raise ValueError("missing upload")
        payload = part.get_payload(decode=True)
        if payload is None or part.defects:
            raise ValueError("invalid upload body")
        return {"stage": "upload", "filename": filename, "file": payload}

    def message_fields(self, data):
        fields = {}
        for index, part in enumerate(self.multipart_parts(data)):
            name = part.get_param("name", header="content-disposition")
            payload = part.get_payload(decode=True)
            if (index >= 2048 or not name or payload is None or part.defects
                    or part.get_content_disposition() != "form-data"):
                raise ValueError("invalid message form")
            filename = part.get_filename()
            if name == "image_file":
                if filename:
                    if name in fields:
                        raise ValueError("multiple message images")
                    fields[name] = filename, payload
            elif filename is not None:
                raise ValueError("unexpected form upload")
            elif name == "household_ids":
                fields.setdefault(name, []).append(payload.decode("utf-8"))
            else:
                fields[name] = payload.decode("utf-8")
        return fields

    def valid_host(self):
        port = self.server.server_port
        hosts = {f"localhost:{port}", f"127.0.0.1:{port}"}
        if port == 80:
            hosts.update(("localhost", "127.0.0.1"))
        return self.headers.get("Host", "").lower() in hosts

    def same_origin(self):
        origin = self.headers.get("Origin")
        return self.headers.get("Sec-Fetch-Site") != "cross-site" and (
            origin is None or origin == f'http://{self.headers["Host"]}'
        )

    def authorized_route(self, page, form_error, route, *, refresh):
        name, args, methods = route
        if name != "login":
            page.user = auth.session_user(page.conn, page.session_token, refresh=refresh)
            if not page.user:
                if self.command == "GET":
                    return page.redirect("/login", next=auth.local_next(self.path))
                page.error = "로그인이 필요합니다."
                return page.content("로그인", "", status=401)
            if name is None:
                page.error = "요청한 화면을 찾을 수 없습니다."
                return page.content("화면을 찾을 수 없습니다", "", back="/", status=404)
            role = page.user["role"]
            if methods and self.command not in methods and any(
                role in auth.ROLE_POLICY.get((name, method), ()) for method in methods
            ):
                page.error = "이 화면에서 사용할 수 없는 요청입니다."
                return page.content("요청 방법 확인", "", back="/", status=405)
            if role not in auth.ROLE_POLICY.get((name, self.command), ()):
                auth.audit(page.conn, page.user, "access.denied", name or "unknown", None,
                           {"route": name or "unknown", "method": self.command,
                            "ids": [value for value in args if isinstance(value, int)]})
                page.error = auth.DENIED_ERROR
                return page.content("접근 제한", "", back="/", status=403)
        if form_error:
            error, page.error = form_error
            return page.content("요청 확인", "", status=error)
        status, body = self.route(page, name, args)
        if self.command == "POST" and status == HTTPStatus.SEE_OTHER and not page.replayed and name in (
                *auth.CLERK_POST, *auth.ADMIN_POST, *auth.DOMAIN_POST):
            entity, entity_id, detail = page.write_record
            auth.audit(page.conn, page.user, name, entity, entity_id, {"route": name, **detail})
        return status, body

    def find_route(self, path):
        for pattern, name, methods in ROUTES:
            match = pattern.fullmatch(path)
            if match:
                args = [int(value) if value.isascii() and value.isdigit() else value for value in match.groups()]
                return name, args, methods
        return None, (), ()

    def route(self, page, name, args):
        if "." in name:
            return domains.handler(name)(page, *args)
        return getattr(page, name)(*args)

    def send_text(self, status, text):
        self.respond(status, text.encode(), "text/plain; charset=utf-8")

    def respond(self, status, body, content_type, *, location=None, cookie=None, attachment=None,
                image_preview=False):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        policy = "default-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'"
        if image_preview:
            policy += "; img-src 'self' data:"
        self.send_header("Content-Security-Policy", policy)
        if attachment:
            self.send_header("Content-Disposition", f'attachment; filename="{attachment}"')
        if location is not None:
            self.send_header("Location", location)
        if cookie is not None:
            self.send_header("Set-Cookie", cookie)
        self.end_headers()
        self.wfile.write(body)


def make_server(db_path, port=8765, handler_class=Handler):
    server = ThreadingHTTPServer(("127.0.0.1", port), handler_class)
    server.db_path = db_path
    return server
