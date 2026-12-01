"""업무 영역 모듈의 경로, 권한, 메뉴 및 연결 계약 (Round 8 frozen contract, Round 9 readiness hook).

The planner owns this file. Builders implement the handler functions named here in their own
module under ``kumgang/domains/`` and must not change routes, roles, menus or link hooks.
Propose changes in the lane report instead.

Handler contract
- ``def handler(page, *args)`` returns ``(status, body)`` exactly like the methods of ``web.Page``.
  Use ``page.content(...)``, ``page.redirect(...)``, ``page.print_document(...)`` and the HTML
  helpers in ``kumgang.web`` (``h``, ``field``, ``form``, ``table`` ...). Escape every value with ``h``.
- ``page.fields`` is the parsed POST form (``None`` on GET). ``page.query`` is the query string.
- Every route listed with ``audited`` methods runs inside one write transaction. A successful
  audited POST must return ``page.redirect(...)`` (303) after calling ``page.record_write`` or
  ``page.record_update``; the shell then appends the hash-chained audit row with action
  ``<module>.<handler>``. Validation failures set ``page.error`` (or raise ``services.RuleError``)
  and render with status 422; nothing is committed or audited for them.
- Roles are enforced by the shell before the handler runs. Denied requests get 403 and an
  ``access.denied`` audit row. Handlers must not re-implement or widen role checks.
"""

from dataclasses import dataclass, field
from importlib import import_module
import re

ADMIN, CLERK, VIEWER = "관리자", "종무원", "조회"
ALL = (ADMIN, CLERK, VIEWER)
STAFF = (ADMIN, CLERK)
ONLY_ADMIN = (ADMIN,)
ID = "([0-9]{1,18})"


@dataclass(frozen=True)
class DomainRoute:
    pattern: str
    module: str
    handler: str
    roles: dict = field(default_factory=dict)
    audited: tuple = ("POST",)

    @property
    def name(self):
        return f"{self.module}.{self.handler}"


def _r(pattern, module, handler, **roles):
    return DomainRoute(pattern, module, handler, roles)


# Lane ownership: module file kumgang/domains/<module>.py
ROUTES = (
    _r(r"/ledger/bank-evidence", "bank_evidence", "intake", GET=STAFF, POST=STAFF),
    _r(rf"/ledger/bank-evidence/{ID}", "bank_evidence", "detail", GET=STAFF, POST=STAFF),
    _r(r"/ledger/closing", "ledger_closing", "batch", GET=STAFF, POST=ONLY_ADMIN),
    _r(r"/ledger/selected", "ledger_batch", "review", POST=STAFF),
    _r(r"/spirits", "memorial_directory", "index", GET=ALL),
    _r(r"/spirits/print", "memorial_directory", "preview", GET=ALL, POST=STAFF),
    _r(r"/spirits/dues", "memorial_directory", "dues", POST=STAFF),
    _r(r"/spirits/mail/content", "memorial_directory", "mailing_content", POST=STAFF),
    _r(r"/spirits/presets", "memorial_directory", "presets", GET=STAFF, POST=STAFF),
    _r(rf"/spirits/presets/{ID}", "memorial_directory", "saved_preset", GET=STAFF),
    _r(r"/print/postcard", "household_print", "postal_preview", GET=ALL, POST=STAFF),
    _r(r"/print/letter", "household_print", "postal_preview", GET=ALL, POST=STAFF),
    # K17 · lane k17-term · term.py
    _r(rf"/intake/{ID}/extend", "term", "extend", GET=STAFF, POST=STAFF),
    _r(rf"/intake/{ID}/adjust", "term", "adjust", GET=STAFF, POST=STAFF),
    # K26 · lane k26-49jae · jae49.py
    _r(rf"/chukwon/{ID}/spirit/{ID}/49jae", "jae49", "plan", GET=ALL, POST=STAFF),
    _r(rf"/chukwon/{ID}/spirit/{ID}/49jae/delete", "jae49", "remove", POST=STAFF),
    _r(rf"/chukwon/{ID}/spirit/{ID}/49jae/print", "jae49", "print_plan", GET=ALL),
    # K11 · lane k11-sinsu · sinsu.py
    _r(r"/sinsu", "sinsu", "index", GET=ALL),
    _r(r"/sinsu/new", "sinsu", "editor", GET=ALL, POST=STAFF),
    _r(rf"/sinsu/{ID}", "sinsu", "editor", GET=ALL, POST=STAFF),
    _r(rf"/sinsu/{ID}/delete", "sinsu", "remove", POST=ONLY_ADMIN),
    _r(rf"/sinsu/{ID}/print", "sinsu", "print_reading", GET=ALL),
    # K18 · lane k18-rites · rites.py
    _r(r"/rites", "rites", "index", GET=ALL),
    _r(r"/rites/new", "rites", "editor", GET=ALL, POST=STAFF),
    _r(rf"/rites/{ID}", "rites", "editor", GET=ALL, POST=STAFF),
    _r(rf"/rites/{ID}/delete", "rites", "remove", POST=ONLY_ADMIN),
    _r(rf"/rites/{ID}/print", "rites", "print_rite", GET=ALL),
    # K21 · lane k21-member-receipt · member_receipt.py
    _r(rf"/chukwon/{ID}/member/{ID}/receipt", "member_receipt", "issue", GET=STAFF, POST=STAFF),
    _r(rf"/member-receipts/{ID}/print", "member_receipt", "print_copies", GET=STAFF),
    # K24 · lane k24-accounting · accounting.py
    _r(r"/accounting", "accounting", "index", GET=ALL),
    _r(r"/accounting/close", "accounting", "close", GET=ALL, POST=ONLY_ADMIN),
    _r(rf"/accounting/close/{ID}/reopen", "accounting", "reopen", POST=ONLY_ADMIN),
    _r(r"/accounting/schedule", "accounting", "account_schedule", GET=ALL),
    _r(r"/accounting/resolution", "accounting", "resolution", GET=ALL),
    _r(r"/accounting/general-ledger", "accounting", "general_ledger", GET=ALL),
    _r(r"/accounting/signers", "accounting", "signers", GET=ALL, POST=ONLY_ADMIN),
    # K24 · 개인별 회계 보고서 조건
    _r(r"/accounting/presets", "report_presets", "index", GET=STAFF, POST=STAFF),
    _r(rf"/accounting/presets/{ID}", "report_presets", "preview", GET=STAFF),
    _r(rf"/accounting/presets/{ID}/remove", "report_presets", "remove", POST=STAFF),
    # K24 · 계정과목 이름 정정
    _r(r"/accounting/accounts", "accounting", "accounts", GET=ALL),
    _r(rf"/accounting/accounts/{ID}", "accounting", "account", GET=ALL, POST=ONLY_ADMIN),
    _r(r"/accounting/budget", "budget", "index", GET=ALL),
    _r(rf"/accounting/budget/{ID}", "budget", "edit", GET=ONLY_ADMIN, POST=ONLY_ADMIN),
    _r(rf"/accounting/budget/{ID}/remove", "budget", "remove", POST=ONLY_ADMIN),
    _r(r"/accounting/cash-flow", "budget", "cash_flow", GET=ALL),
    # K25 · lane k25-messaging · messaging.py
    _r(r"/messages", "messaging", "compose", GET=STAFF, POST=STAFF),
    _r(r"/messages/templates", "messaging", "templates", GET=STAFF, POST=STAFF),
    _r(rf"/messages/templates/{ID}", "messaging", "template", GET=STAFF, POST=STAFF),
    _r(rf"/messages/templates/{ID}/delete", "messaging", "remove_template", POST=ONLY_ADMIN),
    _r(r"/messages/history", "messaging", "history", GET=ALL),
    _r(r"/birthdays/presets", "birthday_greetings", "presets", GET=STAFF, POST=STAFF),
    _r(rf"/birthdays/presets/{ID}", "birthday_greetings", "edit", GET=STAFF, POST=STAFF),
    _r(r"/events/rosters", "event_rosters", "index", GET=ALL),
    _r(rf"/events/{ID}/dates", "event_dates", "review", GET=ONLY_ADMIN, POST=ONLY_ADMIN),
    _r(r"/events/rosters/print", "event_rosters", "printable", GET=STAFF),
    _r(r"/events/rosters/export", "event_rosters", "export", GET=STAFF),
    _r(r"/events/rosters/mailing/print", "event_rosters", "mailing_print", GET=ONLY_ADMIN),
    _r(r"/events/rosters/mailing/export", "event_rosters", "mailing_export", GET=ONLY_ADMIN),
)

# Extra sidebar entries after the core menu: (path, label, Alt shortcut key).
NAV = (
    ("/spirits", "영가관리", "G"),
    ("/sinsu", "신수보기", "N"),
    ("/rites", "생전예수재·위패", "Y"),
    ("/accounting", "회계관리", "K"),
    ("/messages", "문자 발송 준비", "T"),
)

# Buttons the frozen core pages render for lane workflows. Placeholders come from the record.
LINKS = {
    "registration": (("기간 연장", "/intake/{registration}/extend"), ("미수 정정", "/intake/{registration}/adjust")),
    "member": (("개인 기부금영수증", "/chukwon/{household}/member/{member}/receipt"),
               ("신수 입력", "/sinsu/new?member={member}")),
    "spirit": (("49재 일정", "/chukwon/{household}/spirit/{spirit}/49jae"),),
    "household": (("생전예수재·위패", "/rites/new?household={household}"),
                  ("이 축원 문자 준비", "/messages?household={household}")),
    # Round 10 contract: K25 operational-list handoffs from core list pages.
    # Round 11: {filters} carries the reviewed 생일관리 search (start/end/min_age/max_age/kind), URL-encoded
    # with a leading "&", so the K25 audience matches the list the operator saw.
    "birthday_list": (("이 달 생일자 문자 준비", "/messages?source=birthday&month={month}{filters}"),),
    "modum_group": (("이 모듬 문자 준비", "/messages?source=modum&modum={modum}"),),
    "event": (("행사 문자 준비", "/messages?source=event&event={event}"),
              ("접수·납부 명단", "/events/rosters?event={event}")),
}

# Notice keys lane handlers may pass to page.redirect(path, notice).
NOTICES = {
    "bank-evidence-saved": "이체 증빙 초안을 저장했습니다.",
    "bank-evidence-posted": "증빙에 연결한 지출을 기록했습니다.",
    "batch-closed": "검토한 날짜의 결산을 저장했습니다.",
    "event-dates-saved": "검토한 행사 기간을 저장했습니다.",
    "ledger-batch-dated": "선택한 거래의 날짜를 변경했습니다.",
    "ledger-batch-deleted": "선택한 거래를 삭제내역으로 이동했습니다.",
    "ledger-batch-restored": "선택한 거래를 복원했습니다.",
    "term-extended": "기간을 연장하고 새 동참금을 등록했습니다.",
    "arrears-adjusted": "미수 금액을 정정했습니다.",
    "jae49-saved": "49재 일정을 저장했습니다.",
    "jae49-details-saved": "49재 상주와 준비물을 저장했습니다.",
    "jae49-deleted": "49재 일정을 삭제했습니다.",
    "sinsu-saved": "신수 자료를 저장했습니다.",
    "sinsu-deleted": "신수 자료를 삭제했습니다.",
    "rite-saved": "생전예수재·위패 자료를 저장했습니다.",
    "rite-deleted": "생전예수재·위패 자료를 삭제했습니다.",
    "member-receipt-issued": "개인 기부금영수증을 발급했습니다.",
    "period-closed": "기간 결산을 완료했습니다.",
    "period-reopened": "기간 결산을 다시 열었습니다.",
    "signers-saved": "결재란 설정을 저장했습니다.",
    "accounting-report-preset-saved": "보고서 조건을 저장했습니다.",
    "accounting-report-preset-removed": "저장한 보고서 조건을 삭제했습니다.",
    "account-renamed": "계정과목 이름을 바꿨습니다.",
    "budget-saved": "연간 예산을 저장했습니다.",
    "budget-removed": "연간 예산 항목을 제외했습니다.",
    "message-archived": "문자 보관함에 기록했습니다. 실제로 보내지 않았습니다.",
    "birthday-preset-saved": "반복 인사 조건을 저장했습니다.",
    "memorial-print-preset-saved": "영가 인쇄 설정을 저장했습니다.",
    "template-saved": "문구를 저장했습니다.",
    "template-deleted": "문구를 삭제했습니다.",
}


def role_policy():
    by_name = {}
    for route in ROUTES:
        if by_name.setdefault(route.name, route.roles) != route.roles:
            raise ValueError(f"{route.name}: 같은 처리 함수의 경로는 같은 권한을 가져야 합니다.")
    return {(route.name, method): roles for route in ROUTES for method, roles in route.roles.items()}


def audited_names():
    return tuple(sorted({route.name for route in ROUTES if "POST" in route.audited and "POST" in route.roles}))


def handler(name):
    module, function = name.split(".", 1)
    return getattr(import_module(f"{__name__}.{module}"), function)


def is_ready(name):
    """False while a lane handler is still the 501 placeholder (its code calls ``not_ready``).

    Round 9 contract: the shell hides menu entries and record buttons whose target handler is not
    ready, so operators never reach an HTTP 501 page from the normal UI. Direct requests still get 501.
    """
    try:
        function = handler(name)
    except (ImportError, AttributeError):
        return False
    code = getattr(function, "__code__", None)
    return code is not None and "not_ready" not in code.co_names


def path_ready(path):
    """Readiness of the lane route that serves ``path`` (query ignored); core paths are always ready."""
    bare = path.split("?", 1)[0]
    for route in ROUTES:
        if "GET" in route.roles and re.fullmatch(route.pattern, bare):
            return is_ready(route.name)
    return True


def not_ready(page, title):
    """Placeholder response for a lane handler that is not implemented yet (HTTP 501)."""
    page.error = "이 기능은 아직 준비 중입니다."
    return page.content(title, "", back="/", status=501)
