"""개인별 회계 보고서 인쇄 조건 저장 및 다시 열기."""

from hmac import compare_digest
import json

from . import accounting as reports
from .. import db, services as svc
from ..web import button, buttons, field, form, h, hidden, input_box, link, panel, select_box, table, url


VIEWS = {
    "계표": reports.account_schedule,
    "결의서": reports.resolution,
    "총계정원장": reports.general_ledger,
}
OPTION_KEYS = {
    "계표": ("payment_date", "show_balance", "include_balance"),
    "결의서": ("payment_date",),
    "총계정원장": (),
}
ENTITY = "accounting_report_preset"
REMOVED_ACCOUNT = "계정과목이 삭제되어 이 조건을 사용할 수 없습니다."
REOPEN_LIST = "저장한 보고서 조건 목록을 다시 열어 선택해 주세요."
NOT_FOUND = "저장한 보고서 조건을 찾을 수 없습니다. " + REOPEN_LIST


def print_options(report, data):
    keys = OPTION_KEYS[report]
    values = reports.report_options({key: data[key] for key in keys if key in data})
    return {key: values[key] for key in keys}


def owned_preset(page, preset_id):
    return page.conn.execute("""
        SELECT * FROM accounting_report_preset WHERE owner_id = ? AND id = ?
    """, (page.user["id"], preset_id)).fetchone()


def review_token(page, row, action):
    return db.signed_review(page.conn, f"accounting.report_preset.{action}", [
        page.user["id"], page.session_token, dict(row),
    ])


def is_current_review(page, row, action, supplied):
    return compare_digest(supplied.encode("utf-8"), review_token(page, row, action).encode("ascii"))


def reopen_list(page, message, status):
    page.error = message
    return page.content("저장한 보고서 조건", "", back=reports.PRESETS, status=status)


def save(page):
    data = page.fields
    label = svc.clean(data.get("label"), "조건 이름", limit=60, required=True)
    report = svc.choice(data.get("report"), "보고서", tuple(VIEWS))
    period, direction, account_id, accounts = reports.report_scope(page.conn, data, required=True)
    if account_id and direction and accounts[account_id]["direction"] != direction:
        raise svc.RuleError("수입·지출 구분에 맞는 계정과목을 골라 주세요.")
    options = print_options(report, data)
    owner = page.user["id"]
    if page.conn.execute("""
        SELECT 1 FROM accounting_report_preset WHERE owner_id = ? AND label = ?
    """, (owner, label)).fetchone():
        raise svc.RuleError("이미 사용한 조건 이름입니다.")
    preset_id = page.conn.execute("""
        INSERT INTO accounting_report_preset
            (owner_id, label, report, kind, period, direction, account_id, account_scoped, options_json)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, (owner, label, report, period.kind, period.key, direction,
          account_id or None, bool(account_id), json.dumps(options))).lastrowid
    page.record_write(ENTITY, preset_id, "label", "report", "period", "direction", "account_id", "print_options",
                      related={"report": report})
    return page.redirect(reports.PRESETS, "accounting-report-preset-saved")


def save_form(data, accounts):
    default_period = reports.get_period({})
    kind = data.get("kind", default_period.kind)
    key = data.get("period", default_period.key)
    account_id = data.get("account_id", "")
    choices = reports.account_choices(accounts)
    if account_id and all(str(value) != str(account_id) for value, _ in choices):
        choices.append((account_id, "사용할 수 없는 계정과목 · 다시 선택"))
    label = data.get("label", "")
    controls = (
        field("조건 이름", input_box, "label", label, required=True, maxlength=60)
        + field("보고서", select_box, "report", tuple(VIEWS), data.get("report", "계표"))
        + reports.period_fields(kind, key)
        + field("수입/지출", select_box, "direction", (("", "전체"), *svc.DIRECTIONS), data.get("direction", ""))
        + field("계정과목", select_box, "account_id", choices, account_id)
        + field("계표·결의서 결제일자", input_box, "payment_date", data.get("payment_date"), type="date")
        + field("계표 잔고 표시", select_box, "show_balance", (("1", "표시"), ("0", "숨김")),
                data.get("show_balance", "1"))
        + field("계표 이전 잔고 합산", select_box, "include_balance", (("0", "제외"), ("1", "합산")),
                data.get("include_balance", "0"))
        + buttons(button("보고서 조건 저장", class_="primary"))
    )
    return ('<p class="hint">입력한 기간을 그대로 저장합니다. 결의서 결제일자를 비우면 기간 마지막 날을 표시합니다.</p>'
            + form(reports.PRESETS, controls, class_="form-grid"))


def format_options(row):
    options = print_options(row["report"], json.loads(row["options_json"]))
    payment = options.get("payment_date")
    labels = []
    if row["report"] == "결의서":
        payment = payment or reports.get_period(dict(row), required=True).end
    if payment:
        labels.append(f"결제일자 {payment}")
    if row["report"] == "계표":
        labels.append(f'잔고 {"표시" if options["show_balance"] == "1" else "숨김"}')
        if options["show_balance"] == "1":
            labels.append(f'이전 잔고 {"합산" if options["include_balance"] == "1" else "제외"}')
    return " · ".join(labels) or "기본 서식"


def preset_rows(page, accounts):
    rows = []
    for row in page.conn.execute("""
        SELECT * FROM accounting_report_preset WHERE owner_id = ? ORDER BY label, id
    """, (page.user["id"],)):
        path = f'{reports.PRESETS}/{row["id"]}'
        account = accounts.get(row["account_id"])
        removed = row["account_scoped"] and account is None
        account_name = reports.account_path(account) if account else "전체 계정"
        preview_link = ""
        if removed:
            account_name = REMOVED_ACCOUNT
        else:
            target = url(path, review_token=review_token(page, row, "preview"))
            preview_link = link("미리보기", target, aria_label=f'{row["label"]} 미리보기', class_="button secondary")
        remove_controls = (hidden("review_token", review_token(page, row, "remove"))
                           + button("삭제", class_="quiet", aria_label=f'{row["label"]} 삭제'))
        remove_form = form(path + "/remove", remove_controls, data_confirm="저장한 보고서 조건을 삭제하시겠습니까?")
        rows.append((h(row["label"]), h(row["report"]), h(f'{row["period"]} · {row["kind"]}'),
                     h(row["direction"] or "수입·지출"), h(account_name), h(format_options(row)),
                     buttons(preview_link, remove_form)))
    return rows


def index(page):
    posted = page.fields is not None
    if posted:
        result = page.attempt(lambda: save(page))
        if result is not None:
            return result
    accounts = {row["id"]: row for row in svc.accounts(page.conn)}
    body = panel("내 보고서 조건", table(("조건 이름", "보고서", "기간", "구분", "계정과목", "인쇄 옵션", "작업"),
                                     preset_rows(page, accounts), empty="저장한 보고서 조건이 없습니다."))
    data = page.fields if posted else {key: value for key, value in page.query.items() if key != "label"}
    body += panel("보고서 조건 추가", save_form(data, accounts))
    return page.content("저장한 보고서 조건", body, back=reports.ROOT, status=page.error_status())


def preview(page, preset_id):
    # Keep the saved account reference and the report's ledger reads on the same snapshot.
    with page.conn:
        page.conn.execute("BEGIN")
        row = owned_preset(page, preset_id)
        if row is None:
            return reopen_list(page, NOT_FOUND, 404)
        if row["account_scoped"] and row["account_id"] is None:
            return reopen_list(page, REMOVED_ACCOUNT, 422)
        if not is_current_review(page, row, "preview", page.query.get("review_token", "")):
            return reopen_list(page, REOPEN_LIST, 409)
        data = {key: row[key] for key in ("kind", "period", "direction", "account_id")}
        data.update(print_options(row["report"], json.loads(row["options_json"])))
        return VIEWS[row["report"]](page, data=data, back=reports.PRESETS)


def remove(page, preset_id):
    row = owned_preset(page, preset_id)
    if row is None:
        return reopen_list(page, NOT_FOUND, 404)
    if not is_current_review(page, row, "remove", page.fields.get("review_token", "")):
        return reopen_list(page, REOPEN_LIST, 409)
    page.conn.execute("DELETE FROM accounting_report_preset WHERE id = ? AND owner_id = ?",
                      (row["id"], page.user["id"]))
    page.record_write(ENTITY, row["id"], "removed", related={"report": row["report"]})
    return page.redirect(reports.PRESETS, "accounting-report-preset-removed")
