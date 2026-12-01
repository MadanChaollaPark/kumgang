"""회계 기간 마감과 인쇄 미리보기."""

from collections import Counter, defaultdict
from dataclasses import dataclass
import re

from .. import auth, db, services as svc
from ..web import (badge, button, buttons, field, form, h, hidden, input_box, link,
                   metrics, money, panel, select_box, table, textarea, url)


ROOT = "/accounting"
CLOSE = ROOT + "/close"
REPORTS = {"계표": ROOT + "/schedule", "결의서": ROOT + "/resolution",
           "총계정원장": ROOT + "/general-ledger"}
SIGNERS = ROOT + "/signers"
PRESETS = ROOT + "/presets"
ACCOUNTS = ROOT + "/accounts"
BUDGET = ROOT + "/budget"
CASH_FLOW = ROOT + "/cash-flow"
SIGNER_ROLES = (("proposer", "발의자"), ("organizer", "정리자"), ("author", "작성자"))
PERIOD_WIDTHS = {"일": 10, "월": 7, "년": 4}
PERIOD_PATTERNS = {"일": r"[0-9]{4}-[0-9]{2}-[0-9]{2}", "월": r"[0-9]{4}-[0-9]{2}", "년": r"[0-9]{4}"}
ACCOUNT_LEVELS = {"관": 0, "항": 1, "목": 2}
ACCOUNT_NAME_LIMIT = 60
CLOSE_VALUES = ("income", "expense", "count", "carry_in", "carry_out", "closed_at", "reopened_at")


@dataclass(frozen=True)
class Period:
    kind: str
    key: str
    start: str
    end: str

    def params(self):
        return {"kind": self.kind, "period": self.key}


def get_period(data, *, closing=False, required=False):
    kinds = ("월", "년") if closing else tuple(PERIOD_WIDTHS)
    kind = svc.choice(data.get("kind", "" if required else "월"), "결산 단위", kinds)
    key = data.get("period", "" if required else db.today().isoformat()[:PERIOD_WIDTHS[kind]])
    if not re.fullmatch(PERIOD_PATTERNS[kind], key):
        raise svc.RuleError("기간을 일은 YYYY-MM-DD, 월은 YYYY-MM, 년은 YYYY 형식으로 입력해 주세요.")
    base = key + {"일": "", "월": "-01", "년": "-01-01"}[kind]
    start, end = svc.period_bounds(kind, base)
    return Period(kind, key, start, end)


def period_fields(kind, key, *, closing=False):
    choices = (("월", "월"), ("년", "년")) if closing else ("일", "월", "년")
    return (field("결산 단위", select_box, "kind", choices, kind, autofocus=True)
            + field("기간", input_box, "period", key, required=True, maxlength=10,
                    hint="일 YYYY-MM-DD · 월 YYYY-MM · 년 YYYY" if not closing else "월 YYYY-MM · 년 YYYY"))


def close_link(period, label="기간 결산"):
    path = url("/ledger/close", date=period.key) if period.kind == "일" else url(CLOSE, **period.params())
    return link(label, path, class_="button secondary")


def report_scope(conn, data, *, required=False):
    period = get_period(data, required=required)
    direction = svc.choice(data.get("direction", ""), "수입/지출", ("", *svc.DIRECTIONS))
    accounts = {row["id"]: row for row in svc.accounts(conn)}
    account_id = data.get("account_id", "")
    if account_id:
        account_id = svc.record_id(account_id, "계정과목")
        if account_id not in accounts:
            raise svc.RuleError("조회할 계정과목을 골라 주세요.")
    return period, direction, account_id, accounts


def report_options(data):
    return {
        "payment_date": svc.date_value(data.get("payment_date"), "결제일자", optional=True),
        "show_balance": svc.choice(data.get("show_balance", "1"), "잔고 표시", ("0", "1")),
        "include_balance": svc.choice(data.get("include_balance", "0"), "이전 잔고 합산", ("0", "1")),
    }


def account_path(account):
    return " › ".join(value for value in (account["root_name"], account["middle_name"], account["name"]) if value)


def account_choices(accounts):
    return [("", "전체 계정")] + [
        (aid, f'{account["direction"]} · {account["level"]} · {account_path(account)}')
        for aid, account in accounts.items()
    ]


def totals_display(summary):
    return [("총 세입", money(summary["income"])), ("총 세출", money(summary["expense"])),
            ("거래 건수", f'{summary["count"]:,}건')]


def index(page):
    period, direction, account_id, accounts = report_scope(page.conn, page.query)
    options = report_options(page.query)
    name = svc.clean(page.query.get("name"), "이름", limit=60)
    chukwon_no = svc.clean(page.query.get("chukwon_no"), "축원번호", limit=20)
    rows = svc.ledger_rows(page.conn, period.start, period.end, direction=direction, account_id=account_id)
    if name or chukwon_no:
        rows = [row for row in rows if row["status"] == "결산" and name.casefold() in row["payer_name"].casefold()
                and chukwon_no in (row["chukwon_no"] or "")]
    summary = svc.totals(rows)
    controls = (
        period_fields(period.kind, period.key)
        + field("수입/지출", select_box, "direction", (("", "전체"), *svc.DIRECTIONS), direction)
        + field("계정과목", select_box, "account_id", account_choices(accounts), account_id)
        + field("입금자 이름", input_box, "name", name, maxlength=60)
        + field("축원번호", input_box, "chukwon_no", chukwon_no, maxlength=20,
                hint="이름·축원번호는 결산 거래 조회에만 적용됩니다.")
        + field("결제일자", input_box, "payment_date", options["payment_date"], type="date")
        + field("계표 잔고 표시", select_box, "show_balance", (("1", "표시"), ("0", "숨김")), options["show_balance"])
        + field("계표 이전 잔고 합산", select_box, "include_balance", (("0", "제외"), ("1", "합산")),
                options["include_balance"])
        + buttons(button("조회", class_="primary"),
                  *(button(f"{label} 미리보기", formaction=path, class_="secondary") for label, path in REPORTS.items()))
    )
    data = [(h(row["tx_date"]), badge(row["direction"]), h(row["account_path"] or row["account_name"]),
             money(row["amount"]), h(row["payer_name"]), h(row["chukwon_no"]), h(row["memo"]), badge(row["status"]))
            for row in rows]
    preset_link = ""
    if page.user["role"] in (auth.ADMIN, auth.CLERK):
        path = url(PRESETS, **period.params(), direction=direction, account_id=account_id, **options)
        preset_link = link("저장한 보고서 조건", path, class_="button secondary")
    body = panel("조회 및 인쇄 조건", form(ROOT, controls, method="get", class_="form-grid"), action=preset_link)
    body += panel("거래 내역", metrics([*totals_display(summary), ("기간 증감", money(summary["net"]))])
                  + table(("거래일", "구분", "계정과목", "금액", "입금자", "축원번호", "내역", "상태"), data))
    return page.content("회계관리", body, actions=(
        close_link(period, "일일 결산" if period.kind == "일" else "기간 결산")
        + link("결재란 설정", SIGNERS, class_="button secondary")
        + link("계정과목관리", ACCOUNTS, class_="button secondary")
        + link("연간 예산", url(BUDGET, year=period.key[:4]), class_="button secondary")
        + link("월별 자금 흐름", url(CASH_FLOW, year=period.key[:4]), class_="button secondary")
    ))


def find_close(conn, kind, period):
    return conn.execute("SELECT * FROM period_close WHERE kind = ? AND period = ?", (kind, period)).fetchone()


def active_snapshots(conn, kind, *, start="", end):
    # 빈 날짜에 뒤늦게 입력한 거래는 기존 일일 결산을 지나지 않고 추가될 수 있다.
    # 저장한 합계와 현재 장부를 비교하여 그러한 기간을 확정된 이월에 사용하지 않는다.
    return conn.execute("""
        SELECT p.*,
               (p.income <> COALESCE(SUM(CASE WHEN l.direction = '수입' THEN l.amount END), 0)
                OR p.expense <> COALESCE(SUM(CASE WHEN l.direction = '지출' THEN l.amount END), 0)
                OR p.count <> COUNT(l.id)
                OR MAX(CASE WHEN l.status = '미결산' THEN 1 ELSE 0 END) = 1) AS stale
        FROM period_close p
        LEFT JOIN ledger l
          ON l.tx_date BETWEEN (p.period || CASE p.kind WHEN '월' THEN '-01' ELSE '-01-01' END)
                           AND (p.period || CASE p.kind WHEN '월' THEN '-31' ELSE '-12-31' END)
         AND l.status <> '삭제'
        WHERE p.kind = ? AND p.period BETWEEN ? AND ? AND p.reopened_at IS NULL
        GROUP BY p.id
        ORDER BY p.period
    """, (kind, start, end)).fetchall()


def later_close(conn, period):
    return conn.execute("""
        SELECT period FROM period_close WHERE kind = ? AND period > ? AND reopened_at IS NULL
        ORDER BY period DESC LIMIT 1
    """, (period.kind, period.key)).fetchone()


def containing_year(conn, period):
    if period.kind == "월":
        row = find_close(conn, "년", period.key[:4])
        if row and not row["reopened_at"]:
            return row


def period_panel(title, kind, entries):
    return panel(title, table(("기간", "결산 확인"), [
        (h(key), link(f"{key} {kind} 결산 확인", url(CLOSE, kind=kind, period=key))) for key in entries
    ]))


def close(page):
    posted = page.fields is not None
    period = get_period(page.fields if posted else page.query, closing=True, required=posted)
    conn = page.conn
    saved = find_close(conn, period.kind, period.key)
    rows = svc.ledger_rows(conn, period.start, period.end)
    summary = svc.totals(rows)
    unclosed = Counter(row["tx_date"] for row in rows if row["status"] == "미결산")
    missing_months = []
    if period.kind == "년":
        valid_months = {row["period"] for row in active_snapshots(
            conn, "월", start=period.start[:7], end=period.end[:7]) if not row["stale"]}
        missing_months = sorted({row["tx_date"][:7] for row in rows} - valid_months)

    snapshots = active_snapshots(conn, period.kind, end=period.key)
    active = bool(saved and not saved["reopened_at"])
    previous = [row for row in snapshots if row["period"] < period.key]
    stale_previous = [row["period"] for row in previous if row["stale"]]
    reopened_previous = [row["period"] for row in conn.execute("""
        SELECT period FROM period_close WHERE kind = ? AND period < ? AND reopened_at IS NOT NULL
        ORDER BY period
    """, (period.kind, period.key))]
    current_stale = any(row["stale"] for row in snapshots if row["period"] == period.key)
    stale = active and bool(current_stale or stale_previous or reopened_previous or missing_months)
    carry_in = previous[-1]["carry_out"] if previous else 0
    later = later_close(conn, period)
    year = containing_year(conn, period)

    def validate_close():
        if active:
            raise svc.RuleError("이미 결산한 기간입니다. 다시 열고 현재 장부를 확인해 주세요.")
        if unclosed:
            raise svc.RuleError("미결산 거래가 있습니다. 아래 목록에서 일일 결산을 먼저 완료해 주세요.")
        if missing_months:
            raise svc.RuleError("거래가 있는 달의 월 결산을 먼저 완료해 주세요.")
        if year or later:
            raise svc.RuleError("아래에 표시한 결산을 먼저 다시 열어 주세요.")
        if stale_previous:
            raise svc.RuleError("이전 결산이 장부와 다릅니다. 아래에 표시한 기간의 결산을 확인해 주세요.")
        if reopened_previous:
            raise svc.RuleError("다시 열린 이전 기간을 먼저 결산해 주세요.")

    if posted:
        page.attempt(validate_close)
        if not page.error:
            current = dict(period.params(), income=summary["income"], expense=summary["expense"],
                           count=summary["count"], carry_in=carry_in, carry_out=carry_in + summary["net"],
                           closed_at=db.now().isoformat(timespec="seconds"), worker=page.user["display_name"])
            conn.execute("""
                INSERT INTO period_close (kind, period, income, expense, count, carry_in, carry_out, closed_at, worker)
                VALUES (:kind, :period, :income, :expense, :count, :carry_in, :carry_out, :closed_at, :worker)
                ON CONFLICT (kind, period) DO UPDATE SET income = excluded.income, expense = excluded.expense,
                    count = excluded.count, carry_in = excluded.carry_in, carry_out = excluded.carry_out,
                    closed_at = excluded.closed_at, worker = excluded.worker, reopened_at = NULL
            """, current)
            updated = find_close(conn, period.kind, period.key)
            if saved:
                page.record_update("period_close", updated["id"], saved, updated, CLOSE_VALUES)
            else:
                page.record_write("period_close", updated["id"], "kind", "period", *CLOSE_VALUES,
                                  before={}, after={key: updated[key] for key in CLOSE_VALUES + ("kind", "period")})
            return page.redirect(CLOSE, "period-closed", **period.params())

    controls = period_fields(period.kind, period.key, closing=True) + buttons(button("조회", class_="secondary"))
    body = panel("결산 기간 선택", form(CLOSE, controls, method="get", class_="filters"))
    state = ("장부 변경 · 재결산 필요" if stale else "결산 완료") if active else (
        "다시 열림" if saved else "결산 대기")
    totals = saved if active else summary
    incoming = saved["carry_in"] if active else carry_in
    outgoing = saved["carry_out"] if active else carry_in + summary["net"]
    outcome = (f'<p class="record-line"><strong>{h(period.key)} {h(period.kind)} 결산</strong>{badge(state)}</p>'
               + metrics([*totals_display(totals), ("전기이월", money(incoming)), ("차기이월", money(outgoing))]))
    if saved:
        outcome += (f'<p class="hint">결산 작업자 {h(saved["worker"])} · '
                    f'<time>{h(saved["closed_at"].replace("T", " "))}</time></p>')
        if saved["reopen_reason"]:
            outcome += f'<p class="hint">최근 재개 사유 {h(saved["reopen_reason"])}</p>'
    if stale:
        outcome += '<p class="alert error">저장된 결산과 현재 장부가 다릅니다. 장부 확인 후 다시 결산해 주세요.</p>'

    if page.user["role"] == auth.ADMIN:
        if active and not later and not year:
            reopen_controls = (
                field("다시 열기 사유", textarea, "reason", required=True, maxlength=200, rows=2)
                + buttons(button("결산 다시 열기", class_="danger"))
            )
            outcome += form(f'{CLOSE}/{saved["id"]}/reopen', reopen_controls, class_="filters close-form",
                            data_confirm=f"{period.key} 결산을 다시 여시겠습니까?")
        elif not active:
            blocked = bool(unclosed or missing_months or stale_previous or reopened_previous or later or year)
            close_controls = (hidden("kind", period.kind) + hidden("period", period.key)
                              + buttons(button("기간 결산 처리", class_="primary", disabled=blocked)))
            outcome += form(CLOSE, close_controls, class_="close-form",
                            data_confirm=f"{period.key} 전체 거래를 기간 결산하시겠습니까?")

    body += panel("저장된 결산" if active else "현재 장부 합계", outcome)
    if unclosed:
        queue = [(h(day), f"{count:,}건", link(f"{day} 일일 결산", url("/ledger/close", date=day)))
                 for day, count in sorted(unclosed.items())]
        body += panel("미결산 일자", table(("거래일", "미결산 건수", "처리"), queue))
    if missing_months:
        body += period_panel("월 결산이 필요한 달", "월", missing_months)
    if stale_previous:
        body += period_panel("장부가 변경된 이전 결산", period.kind, stale_previous)
    if reopened_previous:
        body += period_panel("다시 열린 이전 결산", period.kind, reopened_previous)
    if later:
        body += period_panel("먼저 다시 열 결산 · 이후 기간", period.kind, [later["period"]])
    if year:
        body += period_panel("먼저 다시 열 결산 · 해당 연도", "년", [year["period"]])
    actions = "".join(link(f"{label} 미리보기", url(path, **period.params()), class_="button secondary")
                      for label, path in REPORTS.items())
    return page.content("기간 결산", body, actions=actions, back=url(ROOT, **period.params()), status=page.error_status())


def reopen(page, close_id):
    reason = svc.clean(page.fields.get("reason"), "다시 열기 사유", required=True, limit=200)
    conn = page.conn
    saved = conn.execute("SELECT * FROM period_close WHERE id = ?", (close_id,)).fetchone()
    if saved is None:
        raise svc.NotFound("기간 결산을 찾을 수 없습니다.")
    if saved["reopened_at"]:
        raise svc.RuleError("이미 다시 열린 기간입니다.")
    period = get_period(dict(saved))
    if later_close(conn, period) or containing_year(conn, period):
        raise svc.RuleError("이후 기간 또는 해당 연도 결산을 먼저 다시 열어 주세요.")
    conn.execute("UPDATE period_close SET reopened_at = ?, reopen_reason = ? WHERE id = ?",
                 (db.now().isoformat(timespec="seconds"), reason, close_id))
    updated = find_close(conn, period.kind, period.key)
    page.record_update("period_close", close_id, saved, updated, CLOSE_VALUES)
    return page.redirect(CLOSE, "period-reopened", **period.params())


def preset_names(conn, report):
    return {row["role_label"]: row["name"] for row in conn.execute(
        "SELECT role_label, name FROM signer_preset WHERE report = ?", (report,))}


def signers(page):
    posted = page.fields is not None
    data = page.fields if posted else page.query
    report = svc.choice(data.get("report", "" if posted else "결의서"), "보고서", tuple(REPORTS))
    names = preset_names(page.conn, report)
    if posted:
        values = [(report, label, svc.clean(data.get(key), label, limit=60), ord_)
                  for ord_, (key, label) in enumerate(SIGNER_ROLES, 1)]
        page.conn.executemany("""
            INSERT INTO signer_preset (report, role_label, name, ord) VALUES (?, ?, ?, ?)
            ON CONFLICT (report, role_label) DO UPDATE SET name = excluded.name, ord = excluded.ord
        """, values)
        first_id = page.conn.execute(
            "SELECT id FROM signer_preset WHERE report = ? AND role_label = ?",
            (report, SIGNER_ROLES[0][1])).fetchone()["id"]
        changed = [label for _, label, name, _ in values if names.get(label) != name]
        page.record_write("signer_preset", first_id, "name", related={"report": report, "changed_roles": changed})
        return page.redirect(SIGNERS, "signers-saved", report=report)

    picker = (field("보고서", select_box, "report", tuple(REPORTS), report, autofocus=True)
              + buttons(button("조회", class_="secondary")))
    body = panel("보고서 선택", form(SIGNERS, picker, method="get", class_="filters"))
    can_edit = page.user["role"] == auth.ADMIN
    editor = hidden("report", report) + "".join(
        field(label, input_box, key, names.get(label, ""), maxlength=60, readonly=not can_edit)
        for key, label in SIGNER_ROLES
    )
    if can_edit:
        editor = form(SIGNERS, editor + buttons(button("결재란 저장", class_="primary")), class_="form-grid")
    else:
        editor = f'<div class="form-grid">{editor}</div>'
    body += panel(f"{report} 결재란", editor)
    return page.content("결재란 설정", body, back=ROOT)


def opening_balances(conn, period):
    return {row["account_id"]: row["balance"] for row in conn.execute("""
        SELECT account_id, SUM(CASE direction WHEN '수입' THEN amount ELSE -amount END) AS balance
        FROM ledger WHERE tx_date < ? AND status <> '삭제' GROUP BY account_id
    """, (period.start,))}


def report_title(title, period, direction, account_id, accounts, *, payment_date=None):
    scope = account_path(accounts[account_id]) if account_id else "전체 계정"
    detail = f'{period.start} ~ {period.end} · {direction or "수입·지출"} · {scope}'
    heading = f'<h2>{h(title)}</h2><p class="paper-meta">{h(detail)}</p>'
    if payment_date:
        heading += f'<p class="paper-meta">결제일자 {h(payment_date)}</p>'
    return heading


def signature_block(conn, report):
    names = preset_names(conn, report)
    return '<div class="receipt-sign">' + "".join(
        f'<p>{h(label)} {h(names.get(label) or "________________")} (서명)</p>' for _, label in SIGNER_ROLES
    ) + "</div>"


def print_report(page, title, period, body, back):
    if back is None:
        back = url(ROOT, **period.params(), **{key: page.query[key] for key in (
            "direction", "account_id", "payment_date", "show_balance", "include_balance", "name", "chukwon_no",
        ) if key in page.query})
    return page.print_document(f"{title} 미리보기", f'<div class="print-stack">{body}</div>', back)


def account_schedule(page, *, data=None, back=None):
    data = page.query if data is None else data
    period, direction, account_id, accounts = report_scope(page.conn, data)
    options = report_options(data)
    records = svc.ledger_rows(page.conn, period.start, period.end, direction=direction, account_id=account_id)
    amounts = defaultdict(lambda: [0, 0])
    for row in records:
        account = accounts[row["account_id"]]
        for aid in (account["id"], account["middle_id"], account["root_id"]):
            if aid is not None:
                amounts[aid][0 if row["direction"] == "수입" else 1] += row["amount"]
    items = sorted((accounts[aid] for aid in amounts),
                   key=lambda account: (account["direction"] != "수입", account_path(account),
                                        ACCOUNT_LEVELS[account["level"]]))
    grouped = [(h(account["level"]), h(account_path(account)), *(money(v) for v in amounts[account["id"]]))
               for account in items]
    summary = svc.totals(records)
    ending = totals_display(summary)
    if options["show_balance"] == "1":
        ending.append(("기간 증감", money(summary["net"])))
        if options["include_balance"] == "1":
            opening = opening_balances(page.conn, period)
            carry = sum(balance for aid, balance in opening.items()
                        if (not direction or accounts[aid]["direction"] == direction)
                        and (not account_id or account_id in (
                            aid, accounts[aid]["middle_id"], accounts[aid]["root_id"])))
            ending.extend((("기간 전 장부잔액", money(carry)), ("잔고 합계", money(carry + summary["net"]))))
    body = (report_title("계표", period, direction, account_id, accounts, payment_date=options["payment_date"])
            + metrics(ending) + table(("단계", "계정과목", "세입", "세출"), grouped)
            + signature_block(page.conn, "계표"))
    return print_report(page, "계표", period, f'<article class="print-paper receipt-sheet">{body}</article>', back)


def resolution(page, *, data=None, back=None):
    data = page.query if data is None else data
    period, direction, account_id, accounts = report_scope(page.conn, data)
    payment_date = report_options(data)["payment_date"] or period.end
    directions = (direction,) if direction else ((accounts[account_id]["direction"],) if account_id else svc.DIRECTIONS)
    records = svc.ledger_rows(page.conn, period.start, period.end, direction=direction, account_id=account_id)
    articles = []
    for current in directions:
        entries = [row for row in reversed(records) if row["direction"] == current]
        rows = [(h(row["tx_date"]), h(row["account_path"] or row["account_name"]), h(row["memo"]), money(row["amount"]))
                for row in entries]
        total = sum(row["amount"] for row in entries)
        if len(directions) > 1 and records and not rows:
            continue
        body = (report_title(f"{current}결의서", period, current, account_id, accounts, payment_date=payment_date)
                + metrics((("결의 금액", money(total)), ("거래 건수", f"{len(rows):,}건")))
                + table(("거래일", "계정과목", "내역", "금액"), rows) + signature_block(page.conn, "결의서"))
        articles.append(f'<article class="print-paper receipt-sheet">{body}</article>')
    return print_report(page, "수입·지출결의서", period, "".join(articles), back)


def general_ledger(page, *, data=None, back=None):
    data = page.query if data is None else data
    period, direction, account_id, accounts = report_scope(page.conn, data)
    records = svc.ledger_rows(page.conn, period.start, period.end, direction=direction, account_id=account_id)
    groups = defaultdict(list)
    for row in reversed(records):
        groups[row["account_id"]].append(row)
    if (account_id and accounts[account_id]["level"] == "목"
            and direction in ("", accounts[account_id]["direction"])):
        groups.setdefault(account_id, [])
    opening = opening_balances(page.conn, period) if groups else {}
    body = report_title("총계정원장", period, direction, account_id, accounts)
    if not groups:
        body += '<p class="empty">표시할 거래가 없습니다.</p>'
    for aid, records_for_account in sorted(groups.items(), key=lambda item: (account_path(accounts[item[0]]), item[0])):
        balance = opening.get(aid, 0)
        rows = [("—", "기간 전 장부잔액", "—", "—", money(balance))]
        for row in records_for_account:
            income = row["amount"] if row["direction"] == "수입" else 0
            expense = row["amount"] if row["direction"] == "지출" else 0
            balance += income - expense
            rows.append((h(row["tx_date"]), h(row["memo"]), money(income), money(expense), money(balance)))
        body += f'<h3>{h(account_path(accounts[aid]))}</h3>' + table(("거래일", "내역", "세입", "세출", "잔액"), rows)
    body += signature_block(page.conn, "총계정원장")
    return print_report(page, "총계정원장", period, f'<article class="print-paper receipt-sheet">{body}</article>', back)


def accounts(page):
    chart = sorted(svc.accounts(page.conn), key=lambda row: (row["direction"] != "수입", account_path(row), row["id"]))
    rows = [(badge(row["direction"]), h(row["level"]), link(account_path(row), f'{ACCOUNTS}/{row["id"]}'))
            for row in chart]
    return page.content("계정과목관리", panel("관·항·목", table(("구분", "단계", "계정과목"), rows)), back=ROOT)


def account(page, account_id):
    row = next((item for item in svc.accounts(page.conn) if item["id"] == account_id), None)
    if row is None:
        raise svc.NotFound("계정과목을 찾을 수 없습니다.")
    path = f"{ACCOUNTS}/{account_id}"
    if page.fields is not None:
        if page.fields.get("original_name") != row["name"]:
            raise svc.RuleError("계정과목 이름이 바뀌었습니다. 다시 열어 확인해 주세요.")
        name = svc.clean(page.fields.get("name"), "계정과목 이름", required=True, limit=ACCOUNT_NAME_LIMIT)
        if name == row["name"]:
            raise svc.RuleError("현재 이름과 다른 이름을 입력해 주세요.")
        duplicate = page.conn.execute("""
            SELECT 1 FROM account WHERE parent_id IS ? AND level = ? AND direction = ? AND name = ? AND id <> ?
        """, (row["parent_id"], row["level"], row["direction"], name, account_id)).fetchone()
        if duplicate:
            raise svc.RuleError("같은 분류에 이미 있는 계정과목 이름입니다.")
        page.conn.execute("UPDATE account SET name = ? WHERE id = ?", (name, account_id))
        page.record_write("account", account_id, "name", before={"name": row["name"]}, after={"name": name})
        return page.redirect(path, "account-renamed")

    chart_path = metrics([("구분", h(row["direction"])), ("단계", h(row["level"])), ("계정과목", h(account_path(row)))])
    body = panel("계정과목", chart_path)
    if page.user["role"] == auth.ADMIN:
        editor = (hidden("original_name", row["name"])
                  + field("계정과목 이름", input_box, "name", row["name"], required=True,
                          maxlength=ACCOUNT_NAME_LIMIT, autofocus=True)
                  + buttons(button("계정과목 이름 저장", class_="primary")))
        body += panel("이름 수정", form(path, editor, class_="form-grid"))
    return page.content("계정과목 상세", body, back=ACCOUNTS)
