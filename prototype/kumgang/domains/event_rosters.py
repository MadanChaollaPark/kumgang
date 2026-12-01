"""K16 event registration, payment, and mailing rosters."""

from collections import defaultdict
import json

from .. import auth, services as svc
from ..web import badge, button, buttons, field, form, h, input_box, link, metrics, money, panel, select_box, table, url


PATH = "/events/rosters"
STATES = (("active", "접수"), ("all", "전체 접수 상태"), ("canceled", "취소"))
PAYMENT_STATES = (("", "전체 납부 상태"), ("unpaid", "미납"), ("partial", "일부납부"), ("paid", "완납"))
VIEWS = (("registrations", "접수·회비 현황"), ("payments", "납부 내역"))
SORTS = (
    ("reg", "접수번호"), ("member", "회원번호"), ("applicant", "신청자"),
    ("address", "주소"), ("household", "축원번호"),
)
NUMBER_LABELS = {
    "reg_first": "접수번호 시작", "reg_last": "접수번호 끝",
    "member_first": "회원번호 시작", "member_last": "회원번호 끝", "slot": "등번호",
}
REG_COLUMNS = (
    "연도", "행사명", "접수번호", "회원번호", "신청자", "축원번호", "동참자", "등 위치",
    "접수일", "접수 상태", "납부 상태", "동참금", "입금액", "미수금",
)
PAY_COLUMNS = ("연도", "행사명", "접수번호", "신청자", "축원번호", "입금일", "구분", "납부 금액", "원장 상태")
MAIL_COLUMNS = ("축원번호", "대주", "우편번호", "도로명주소", "상세주소")
MONEY_COLUMNS = {"동참금", "입금액", "미수금", "납부 금액"}


def filters(query):
    scope = {
        "event": svc.number(query.get("event"), "행사", 1, 999_999_999_999_999_999, optional=True),
        "household": svc.number(query.get("household"), "축원", 1, 999_999_999_999_999_999, optional=True),
        "year": svc.number(query.get("year"), "행사년도", 1900, 9999, optional=True),
        "category": svc.choice(query.get("category", ""), "행사분류", ("", *svc.CATEGORIES)),
        "state": svc.choice(query.get("state", "active"), "접수 상태", tuple(value for value, _ in STATES)),
        "payment": svc.choice(query.get("payment", ""), "납부 상태", tuple(value for value, _ in PAYMENT_STATES)),
        "sort": svc.choice(query.get("sort", "reg"), "정렬 기준", tuple(value for value, _ in SORTS)),
        "direction": svc.choice(query.get("direction", "asc"), "정렬 순서", ("asc", "desc")),
        "view": svc.choice(query.get("view", "registrations"), "명단", tuple(value for value, _ in VIEWS)),
        "paid_first": svc.date_value(query.get("paid_first"), "입금 시작일", optional=True),
        "paid_last": svc.date_value(query.get("paid_last"), "입금 종료일", optional=True),
    }
    for key, label in NUMBER_LABELS.items():
        scope[key] = svc.number(query.get(key), label, 1, 999_999_999_999_999_999, optional=True)
    for prefix, label in (("reg", "접수번호"), ("member", "회원번호"), ("paid", "입금일")):
        first, last = scope[f"{prefix}_first"], scope[f"{prefix}_last"]
        if first is not None and last is not None and first > last:
            raise svc.RuleError(f"{label}의 시작 값은 끝 값보다 클 수 없습니다.")
    return scope


def payment_status(row):
    if row["status"] == "취소":
        return "취소"
    if row["outstanding"] <= 0:
        return "완납"
    return "일부납부" if row["paid"] else "미납"


def in_range(value, first, last):
    return (first is None or value >= first) and (last is None or value <= last)


def filtered_registrations(conn, scope):
    event = scope["event"]
    if event:
        svc.get_event(conn, event)
    if scope["household"]:
        svc.get_household(conn, scope["household"])
    status = dict(STATES)[scope["state"]]
    due = dict(PAYMENT_STATES)[scope["payment"]] if scope["payment"] else None
    registrations = []
    for record in svc.registrations(conn, event_id=event, household_id=scope["household"]):
        if scope["year"] and record["event_year"] != scope["year"]:
            continue
        if scope["category"] and record["category"] != scope["category"]:
            continue
        if scope["state"] != "all" and record["status"] != status:
            continue
        if due is not None and payment_status(record) != due:
            continue
        if not in_range(record["reg_no"], scope["reg_first"], scope["reg_last"]):
            continue
        if scope["slot"] is not None and scope["slot"] != record["slot_no"]:
            continue
        registrations.append(dict(record))

    households = json.dumps(sorted({row["household_id"] for row in registrations}))
    contacts = {row["id"]: row for row in conn.execute("""
        SELECT id, zipcode, road_addr, addr_detail, addr_unknown, flags_review
        FROM household WHERE id IN (SELECT value FROM json_each(?))
    """, (households,))}
    registration_ids = json.dumps([row["id"] for row in registrations])
    related = defaultdict(list)
    for row in conn.execute("""
        SELECT p.registration_id, p.member_id, COALESCE(m.name, s.name) AS name
        FROM registration_participant p
        LEFT JOIN member m ON m.id = p.member_id LEFT JOIN spirit s ON s.id = p.spirit_id
        WHERE p.registration_id IN (SELECT value FROM json_each(?))
        ORDER BY p.registration_id, p.id
    """, (registration_ids,)):
        related[row["registration_id"]].append(row)

    result = []
    member_scope = scope["member_first"] is not None or scope["member_last"] is not None
    for row in registrations:
        participants = related[row["id"]]
        members = tuple(sorted({person["member_id"] for person in participants if person["member_id"] is not None}))
        matches = [value for value in members if in_range(value, scope["member_first"], scope["member_last"])]
        if member_scope and not matches:
            continue
        row["member_numbers"] = members
        row["matched_member"] = min(matches, default=None)
        row["participants"] = ", ".join(person["name"] for person in participants if person["name"])
        row["contact"] = contacts.get(row["household_id"])
        result.append(row)
    return sorted_registrations(result, scope)


def sorted_registrations(rows, scope):
    selectors = {
        "reg": lambda row: row["reg_no"],
        "member": lambda row: row["matched_member"],
        "applicant": lambda row: row["applicant"].casefold(),
        "address": lambda row: (row["contact"]["road_addr"] or None) if row["contact"] else None,
        "household": lambda row: row["chukwon_no"],
    }
    key = selectors[scope["sort"]]
    populated, absent = [], []
    for row in rows:
        value = key(row)
        if value is None:
            absent.append(row)
        else:
            populated.append((value, row))
    populated.sort(key=lambda pair: (pair[0], pair[1]["event_id"], pair[1]["reg_no"], pair[1]["id"]),
                   reverse=scope["direction"] == "desc")
    return [row for _, row in populated] + absent


def payment_rows(conn, registrations, scope):
    ids = json.dumps([row["id"] for row in registrations])
    groups = defaultdict(list)
    for row in conn.execute("""
        SELECT p.registration_id, p.paid_on, p.method, p.amount, l.status
        FROM payment p JOIN ledger l ON l.id = p.ledger_id
        WHERE p.registration_id IN (SELECT value FROM json_each(?)) AND l.status <> '삭제'
          AND (? IS NULL OR p.paid_on >= ?) AND (? IS NULL OR p.paid_on <= ?)
        ORDER BY p.registration_id, p.paid_on, p.id
    """, (ids, scope["paid_first"], scope["paid_first"], scope["paid_last"], scope["paid_last"])):
        groups[row["registration_id"]].append(row)
    return [
        (row, (row["event_year"], row["event_name"], row["reg_no"], row["applicant"], row["chukwon_no"],
               payment["paid_on"], payment["method"], payment["amount"], payment["status"]))
        for row in registrations for payment in groups[row["id"]]
    ]


def registration_rows(registrations):
    return [
        (row, (row["event_year"], row["event_name"], row["reg_no"],
               ", ".join(map(str, row["member_numbers"])), row["applicant"], row["chukwon_no"], row["participants"],
               row["location_label"], row["created_on"], row["status"], payment_status(row),
               row["pledged"], row["paid"], row["outstanding"]))
        for row in registrations
    ]


def mailing_rows(registrations):
    rows = []
    seen = set()
    for row in registrations:
        contact = row["contact"]
        if (row["household_id"] in seen or row["status"] != "접수" or not contact
                or not contact["road_addr"] or contact["addr_unknown"] or contact["flags_review"]):
            continue
        seen.add(row["household_id"])
        rows.append((row, (row["chukwon_no"], row["head_name"], contact["zipcode"],
                           contact["road_addr"], contact["addr_detail"])))
    return rows


def selected_report(conn, scope, mailing=False):
    # Keep registrations, participants and the ledger on the same read snapshot.
    with conn:
        conn.execute("BEGIN")
        rows = filtered_registrations(conn, scope)
        if scope["view"] == "payments":
            payments = payment_rows(conn, rows, scope)
            if not mailing:
                return "행사 납부 내역", PAY_COLUMNS, payments
            eligible = {row["id"] for row, _ in payments}
            rows = [row for row in rows if row["id"] in eligible]
        if mailing:
            return "행사 우편 명단", MAIL_COLUMNS, mailing_rows(rows)
        return "접수·회비 현황", REG_COLUMNS, registration_rows(rows)


def rendered_table(headings, records, *, interactive=False):
    rows = []
    for source, values in records:
        cells = []
        for label, value in zip(headings, values, strict=True):
            cell = h(money(value)) if label in MONEY_COLUMNS else h(value if value not in (None, "") else "—")
            if interactive and label == "접수번호":
                cell = link(str(value), f'/intake/{source["id"]}', aria_label=f'{value}번 접수 상세')
            if interactive and label == "등 위치" and source["slot_no"]:
                cell = link(value, f'/chukwon/{source["household_id"]}',
                            aria_label=f'{source["slot_no"]}번 등 위치 축원 보기')
            if interactive and label == "납부 상태":
                cell = badge(value)
            cells.append(cell)
        rows.append(cells)
    return table(headings, rows, "조회된 명단이 없습니다.")


def scope_form(page, scope):
    events = svc.events(page.conn)
    years = sorted({row["year"] for row in events}, reverse=True)
    choices = [("", "전체 행사"), *((row["id"], f'{row["year"]} · {row["name"]}') for row in events)]
    controls = (
        field("명단", select_box, "view", VIEWS, scope["view"])
        + field("행사년도", select_box, "year", (("", "전체 연도"), *years), scope["year"])
        + field("행사분류", select_box, "category", (("", "전체 분류"), *svc.CATEGORIES), scope["category"])
        + field("행사", select_box, "event", choices, scope["event"])
        + field("접수 상태", select_box, "state", STATES, scope["state"])
        + field("납부 상태", select_box, "payment", PAYMENT_STATES, scope["payment"])
    )
    for key, label in NUMBER_LABELS.items():
        controls += field(label, input_box, key, scope[key], type="number", min=1)
    controls += (
        field("입금 시작일", input_box, "paid_first", scope["paid_first"], type="date", hint="납부 내역에 적용")
        + field("입금 종료일", input_box, "paid_last", scope["paid_last"], type="date", hint="납부 내역에 적용")
        + field("정렬 기준", select_box, "sort", SORTS, scope["sort"])
        + field("정렬 순서", select_box, "direction", (("asc", "오름차순"), ("desc", "내림차순")), scope["direction"])
    )
    if scope["household"]:
        controls += (field("축원 범위", select_box, "household",
                           (("", "전체 축원"), (scope["household"], "선택한 축원")), scope["household"]))
    return form(PATH, controls + buttons(button("조회", class_="primary")), method="get", class_="form-grid")


def summary(headings, records):
    return metrics((("조회 건수", f"{len(records)}건"), *(
        (label, money(sum(values[index] for _, values in records)))
        for index, label in enumerate(headings) if label in MONEY_COLUMNS
    )))


def index(page):
    scope = filters(page.query)
    title, headings, rows = selected_report(page.conn, scope)
    actions = []
    if page.user["role"] in (auth.ADMIN, auth.CLERK):
        actions = [
            link("회비현황 인쇄" if scope["view"] == "registrations" else "납부 내역 인쇄",
                 url(f"{PATH}/print", **scope), class_="button secondary"),
            link("CSV 내보내기", url(f"{PATH}/export", format="csv", **scope), class_="button quiet"),
            link("Excel 내보내기", url(f"{PATH}/export", format="xlsx", **scope), class_="button quiet"),
        ]
    if page.user["role"] == auth.ADMIN and scope["view"] == "registrations":
        actions.extend((
            link("우편 명단 인쇄", url(f"{PATH}/mailing/print", **scope), class_="button quiet"),
            link("우편 명단 Excel", url(f"{PATH}/mailing/export", format="xlsx", **scope), class_="button quiet"),
        ))
    body = panel("조회 조건", scope_form(page, scope))
    body += panel(title, summary(headings, rows) + rendered_table(headings, rows, interactive=True))
    return page.content("행사접수현황", body, back=url("/intake", event=scope["event"], household=scope["household"]),
                        actions="".join(actions))


def printable(page, mailing=False):
    scope = filters(page.query)
    title, headings, rows = selected_report(page.conn, scope, mailing=mailing)
    css = "event-roster-print" if mailing else "event-roster-print event-roster-wide"
    content = (f'<section class="{css}"><h2>{h(title)}</h2>'
               + summary(headings, rows) + rendered_table(headings, rows) + "</section>")
    return page.print_document(title, content, url(PATH, **scope), printable=bool(rows))


def export(page, mailing=False):
    extension = svc.choice(page.query.get("format", "csv"), "파일 형식", ("csv", "xlsx"))
    scope = filters(page.query)
    _, headings, rows = selected_report(page.conn, scope, mailing=mailing)
    name = "event-mailing" if mailing else "event-payments" if scope["view"] == "payments" else "event-registrations"
    return page.transfer_download(name, extension, (headings, *(values for _, values in rows)))


def mailing_print(page):
    return printable(page, mailing=True)


def mailing_export(page):
    return export(page, mailing=True)
