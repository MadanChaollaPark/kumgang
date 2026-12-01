"""Annual leaf-account budgets and cash-flow views of the office ledger."""

from collections import Counter, defaultdict

from .accounting import BUDGET, CASH_FLOW, ROOT, account_path
from .. import auth, db, services as svc
from ..web import badge, button, buttons, field, form, h, hidden, input_box, link, metrics, money, panel, select_box, table, url


SOURCE_LABELS = {
    "": "장부 전체 (미결산·결산)",
    "미결산": "미결산 거래",
    "결산": "결산 거래",
}


def scope(data, *, required=False):
    year = svc.number(data.get("year", None if required else db.today().year), "회계연도", 1, 9999)
    status = svc.choice(data.get("status", ""), "장부 기준", SOURCE_LABELS)
    return year, status


def annual_rows(conn, year, status, account_id=None):
    return svc.ledger_rows(conn, f"{year:04d}-01-01", f"{year:04d}-12-31", status=status, account_id=account_id)


def filter_fields(year, status):
    return (
        field("회계연도", input_box, "year", year, type="number", min=1, max=9999, step=1, required=True)
        + field("장부 기준", select_box, "status", SOURCE_LABELS.items(), status)
    )


def report_heading(year, status, account_scope):
    source = f"{year}년 · {SOURCE_LABELS[status]} · {account_scope} · 거래일 기준 (원)"
    return f'<p class="paper-meta">{h(source)}</p>'


def output(page, path, title, heading, report, controls, params):
    if page.query.get("print") == "1":
        paper = f'<article class="print-paper receipt-sheet accounting-report"><h2>{h(title)}</h2>{heading}{report}</article>'
        return page.print_document(f"{title} 미리보기", paper, url(path, **params))
    body = panel("조회 조건", form(path, controls + buttons(button("조회", class_="primary")),
                                 method="get", class_="filters"))
    body += panel("조회 결과", heading + report)
    actions = link("인쇄 미리보기", url(path, **params, print="1"), class_="button secondary")
    return page.content(title, body, actions=actions, back=ROOT)


def index(page):
    year, status = scope(page.query)
    conn = page.conn
    accounts = sorted((row for row in svc.accounts(conn) if row["level"] == "목"),
                      key=lambda row: (row["direction"] != "수입", account_path(row), row["id"]))
    planned = {row["account_id"]: row["amount"] for row in conn.execute("""
        SELECT account_id, amount FROM annual_budget WHERE year = ? AND removed_at IS NULL
    """, (year,))}
    transactions = annual_rows(conn, year, status)
    actual = Counter()
    for row in transactions:
        actual[row["account_id"]] += row["amount"]
    lines = []
    planned_direction = Counter()
    can_edit = page.user["role"] == auth.ADMIN and page.query.get("print") != "1"
    for account in accounts:
        aid = account["id"]
        amount = planned.get(aid)
        actual_amount = actual[aid]
        if amount is not None:
            planned_direction[account["direction"]] += amount
        path = url(f"{BUDGET}/{aid}", year=year, status=status)
        action = link("예산 수정" if amount is not None else "예산 등록", path) if can_edit else ""
        lines.append((
            badge(account["direction"]), h(account_path(account)),
            money(amount) if amount is not None else "미편성", money(actual_amount),
            money(actual_amount - amount) if amount is not None else "—", action,
        ))
    if can_edit:
        columns = ("구분", "계정과목", "연간 예산", "장부 실적", "실적 − 예산", "예산 편성")
    else:
        columns = ("구분", "계정과목", "연간 예산", "장부 실적", "실적 − 예산")
        lines = [row[:-1] for row in lines]
    totals = svc.totals(transactions)
    report = metrics([
        ("수입 예산", money(planned_direction["수입"])), ("수입 실적", money(totals["income"])),
        ("지출 예산", money(planned_direction["지출"])), ("지출 실적", money(totals["expense"])),
    ]) + table(columns, lines)
    return output(page, BUDGET, "연간 예산", report_heading(year, status, "전체 계정과목 (목)"),
                  report, filter_fields(year, status), {"year": year, "status": status})


def budget_line(conn, year, account_id):
    return conn.execute("SELECT * FROM annual_budget WHERE year = ? AND account_id = ?",
                        (year, account_id)).fetchone()


def leaf_account(conn, account_id):
    account = next((row for row in svc.accounts(conn) if row["id"] == account_id), None)
    if account is None:
        raise svc.NotFound("계정과목을 찾을 수 없습니다.")
    if account["level"] != "목":
        raise svc.RuleError("예산을 편성할 계정과목의 목을 선택해 주세요.")
    return account


def budget_snapshot(row):
    if row is None:
        return {}
    return {key: row[key] for key in ("year", "account_id", "amount", "revision", "removed_at")}


def change_budget(page, year, status, account_id, current, *, removing=False):
    revision = svc.number(page.fields.get("revision"), "예산 수정 번호", 0, 9_223_372_036_854_775_807)
    if revision != (current["revision"] if current else 0):
        raise svc.RuleError("다른 작업에서 예산이 바뀌었습니다. 예산 화면을 다시 열어 확인해 주세요.")
    stamp = db.now().isoformat(timespec="seconds")
    if removing:
        if current is None or current["removed_at"]:
            raise svc.RuleError("편성된 예산을 확인해 주세요.")
        page.conn.execute("""
            UPDATE annual_budget SET updated_at = ?, removed_at = ?, revision = revision + 1 WHERE id = ?
        """, (stamp, stamp, current["id"]))
    else:
        amount = svc.number(page.fields.get("amount"), "예산 금액", 0, svc.MAX_MONEY)
        page.conn.execute("""
            INSERT INTO annual_budget (year, account_id, amount, updated_at)
            VALUES (?, ?, ?, ?)
            ON CONFLICT (year, account_id) DO UPDATE SET amount = excluded.amount,
                updated_at = excluded.updated_at, removed_at = NULL, revision = annual_budget.revision + 1
        """, (year, account_id, amount, stamp))
    saved = budget_line(page.conn, year, account_id)
    page.record_write("annual_budget", saved["id"], "amount", "revision", "removed_at",
                      before=budget_snapshot(current), after=budget_snapshot(saved),
                      related={"year": year, "account_id": account_id})
    return page.redirect(BUDGET, "budget-removed" if removing else "budget-saved", year=year, status=status)


def edit(page, account_id):
    posted = page.fields is not None
    year, status = scope(page.fields if posted else page.query, required=posted)
    account = leaf_account(page.conn, account_id)
    current = budget_line(page.conn, year, account_id)
    if posted:
        return change_budget(page, year, status, account_id, current)

    path = f"{BUDGET}/{account_id}"
    context = hidden("year", year) + hidden("status", status) + hidden("revision", current["revision"] if current else 0)
    amount = current["amount"] if current and not current["removed_at"] else ""
    controls = (
        context + field("예산 금액 (원)", input_box, "amount", amount, type="number",
                        min=0, max=svc.MAX_MONEY, step=1, required=True, autofocus=True)
        + buttons(button("예산 저장", class_="primary"))
    )
    body = report_heading(year, status, f'{account["direction"]} · {account_path(account)}')
    body += form(path, controls, class_="form-grid")
    if current is not None and not current["removed_at"]:
        body += form(path + "/remove", context + buttons(button("예산 항목 제외", class_="danger")),
                     data_confirm="이 계정과목의 연간 예산을 편성에서 제외하시겠습니까?")
    return page.content("연간 예산 편성", panel("계정과목 예산", body), back=url(BUDGET, year=year, status=status))


def remove(page, account_id):
    year, status = scope(page.fields, required=True)
    leaf_account(page.conn, account_id)
    return change_budget(page, year, status, account_id, budget_line(page.conn, year, account_id), removing=True)


def cash_flow(page):
    year, status = scope(page.query)
    accounts = {row["id"]: row for row in svc.accounts(page.conn)}
    raw_account = page.query.get("account_id")
    account_id = svc.record_id(raw_account, "계정과목") if raw_account else None
    if account_id is not None and account_id not in accounts:
        raise svc.RuleError("조회할 계정과목을 선택해 주세요.")
    records = annual_rows(page.conn, year, status, account_id)
    by_month = defaultdict(list)
    for row in records:
        by_month[int(row["tx_date"][5:7])].append(row)
    rows = []
    for month in range(1, 13):
        totals = svc.totals(by_month[month])
        rows.append((h(f"{month}월"), money(totals["income"]), money(totals["expense"]),
                     money(totals["net"]), h(f'{totals["count"]:,}건')))
    annual = svc.totals(records)
    report = metrics([
        ("연간 수입", money(annual["income"])), ("연간 지출", money(annual["expense"])),
        ("연간 순증감", money(annual["net"])), ("거래 건수", h(f'{annual["count"]:,}건')),
    ]) + table(("월", "수입", "지출", "순증감", "거래 건수"), rows)
    choices = [("", "전체 계정")] + [
        (aid, f'{row["direction"]} · {row["level"]} · {account_path(row)}')
        for aid, row in accounts.items()
    ]
    controls = filter_fields(year, status) + field("계정과목", select_box, "account_id", choices, account_id)
    account_scope = "전체 계정" if account_id is None else (
        f'{accounts[account_id]["direction"]} · {account_path(accounts[account_id])}'
    )
    return output(page, CASH_FLOW, "월별 자금 흐름", report_heading(year, status, account_scope),
                  report, controls, {"year": year, "status": status, "account_id": account_id})
