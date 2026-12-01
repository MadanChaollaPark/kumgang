"""Review and close explicitly selected days together."""

from datetime import date
from hashlib import sha256
from hmac import compare_digest
import json

from .. import auth, db
from .. import services as svc
from ..web import button, buttons, field, form, h, hidden, input_box, link, money, panel, table, url


PATH = "/ledger/closing"
MAX_REVIEW_DAYS = 31
MAX_SEARCH_DAYS = 366
REVIEW_FIELDS = (
    "id", "direction", "account_id", "account_path", "amount", "memo", "payer_name",
    "household_id", "worker", "method", "linked_registration_id",
)
HEADINGS = ("결산일", "수입", "지출", "잔액", "전체", "행사 연결", "직접 입력")


def search_range(values):
    raw_start = values.get("from") or db.today()
    raw_end = values.get("to") or raw_start
    start, end = svc.period_bounds("기간", raw_start, raw_end)
    if (date.fromisoformat(end) - date.fromisoformat(start)).days + 1 > MAX_SEARCH_DAYS:
        raise svc.RuleError("결산 조회 기간은 366일 이내로 선택해 주세요.")
    return start, end


def selected_dates(values):
    requested = svc.selection_tokens(values)
    if not 0 < len(requested) <= MAX_REVIEW_DAYS:
        raise svc.RuleError("결산일을 1개에서 31개까지 선택해 주세요.")
    return sorted({svc.date_value(value, "결산일") for value in requested})


def snapshot_review(conn, dates, actor):
    fingerprint = sha256()
    totals = []
    for day in dates:
        svc.ensure_open_date(conn, day)
        records = svc.ledger_rows(conn, day, day, status="미결산")
        if not records:
            raise svc.RuleError(f"{day}에 결산할 내역이 없습니다.")
        aggregate = svc.totals(records)
        linked = sum(row["linked_registration_id"] is not None for row in records)
        payload = [[row[field] for field in REVIEW_FIELDS] for row in records]
        fingerprint.update(json.dumps([day, payload], ensure_ascii=False, separators=(",", ":")).encode("utf-8"))
        totals.append((day, aggregate, linked))
    token = db.signed_review(conn, "ledger_closing", [actor["id"], dates, fingerprint.hexdigest()])
    return totals, token


def summary_row(day, totals, linked):
    return (h(day), h(money(totals["income"])), h(money(totals["expense"])), h(money(totals["net"])),
            h(totals["count"]), h(linked), h(totals["count"] - linked))


def queue(page):
    start, end = search_range(page.query)
    grouped = {}
    for row in svc.ledger_rows(page.conn, start, end, status="미결산"):
        grouped.setdefault(row["tx_date"], []).append(row)
    controls = (
        field("시작일", input_box, "from", start, type="date", required=True)
        + field("마지막 날", input_box, "to", end, type="date", required=True)
        + buttons(button("조회", class_="primary"))
    )
    body = panel("조회 기간", form(PATH, controls, method="get", class_="filters"))
    can_close = page.user["role"] == auth.ADMIN
    rows = []
    for day, records in grouped.items():
        linked = sum(row["linked_registration_id"] is not None for row in records)
        entry = summary_row(day, svc.totals(records), linked)
        day_link = link(day, url("/ledger/close", date=day))
        if can_close:
            checkbox = input_box("close_dates", day, type="checkbox", aria_label=f"{day} 결산 선택")
            rows.append((checkbox, day_link, *entry[1:]))
        else:
            rows.append((day_link, *entry[1:]))
    if can_close:
        listing = table(("선택", *HEADINGS), rows, "결산할 내역이 없습니다.")
        body += panel("미결산 내역", form(PATH, hidden("stage", "preview") + listing
                                         + buttons(button("결산 검토", disabled=not rows, class_="primary"))))
    else:
        body += panel("미결산 내역", table(HEADINGS, rows, "결산할 내역이 없습니다."))
    return page.content("여러 날 결산 검토", body, back="/ledger/report")


def batch(page):
    if page.fields is None:
        return queue(page)
    days = selected_dates(page.fields.get("close_dates", ()))
    stage = svc.choice(page.fields.get("stage"), "결산 단계", ("preview", "confirm"))
    rows, token = snapshot_review(page.conn, days, page.user)
    if stage == "confirm":
        supplied = page.fields.get("token", "")
        if not svc.flag(page.fields.get("checked")):
            raise svc.RuleError("입금·지출 대조 결과를 확인해 주세요.")
        if not compare_digest(supplied.encode("utf-8"), token.encode("ascii")):
            raise svc.RuleError("검토한 뒤 결산 내역이 바뀌었습니다. 다시 검토해 주세요.")
        for day in days:
            svc.close_day(page.conn, day, page.user["display_name"])
        first = svc.get_close(page.conn, days[0])
        page.record_write("daily_close", first["id"], "days",
                          related={"closed_dates": days, "transactions": sum(item[1]["count"] for item in rows)})
        return page.redirect(PATH, "batch-closed", **{"from": days[0], "to": days[-1]})
    body = table(HEADINGS, [summary_row(*item) for item in rows])
    controls = (
        hidden("stage", "confirm") + hidden("close_dates", "\n".join(days)) + hidden("token", token)
        + field("입금·지출 대조를 마쳤습니다", input_box, "checked", "1", type="checkbox", required=True)
        + buttons(button("선택한 날짜 결산", class_="primary"))
    )
    hint = "<p>행사 연결과 직접 입력 건수를 비교하고 각 날짜의 전체 미결산 거래를 대조합니다.</p>"
    return page.content("여러 날 결산 확인", panel("결산 대상", hint + body + form(PATH, controls)), back=PATH)
