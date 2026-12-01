"""영가 검색과 선택 범위 인쇄."""

import json
from itertools import groupby

from .. import auth, services as svc
from ..web import (
    button, buttons, field, form, format_jesa, h, hidden, input_box, link, metrics, money, panel,
    select_box, table, textarea, url,
)
from . import household_print


VIEWS = (("spirit", "영가명·복위·코드"), ("household", "축원번호·대주"))
SORTS = {
    "name": ("영가명", "s.name, h.chukwon_no, s.ord, s.id"),
    "household": ("축원번호", "h.chukwon_no, s.ord, s.id"),
    "memorial": ("제사 월일", "s.jesa_month IS NULL, s.jesa_month, s.jesa_day, s.name, s.id"),
}
PRINTS = {
    "tablet": "위패", "sponsor": "복위별 위패", "prayer": "영가축원문",
    "roster": "영가 명부", "lantern": "양면등표", "cheonhonmun": "천혼문",
}
SIZES = (("small", "소"), ("standard", "중"), ("large", "대"))
LAYOUTS = (("horizontal", "가로"), ("vertical", "세로"))
PAPERS = (("default", "기본 용지"), ("a4-landscape", "A4 가로 (보관 양식 여백)"))
LANDSCAPE_KINDS = ("tablet", "sponsor", "lantern")
TABLET_PAPER_LIMIT = "A4 가로 위패의 인쇄 가능 높이는 177 mm입니다. 대형 위패는 기본 용지를 사용해 주세요."
PAGE_SIZE = 50
MAX_PRINT = 1000
PRESETS = "/spirits/presets"
RITE_TEXT_LIMIT = 8000
MAIL_PATH = "/spirits/mail"
MAIL_CONTENT_PATH = MAIL_PATH + "/content"
MAIL_FORMATS = {"envelope": "우편봉투", "labels": "우편 라벨", "postcard": "엽서", "letter": "편지"}
DUES_PATH = "/spirits/dues"
DUES_AMOUNTS = (("동참금", "pledged"), ("총납입액", "paid"), ("미납금", "outstanding"))


def filters(query):
    view = svc.choice(query.get("view", "spirit"), "검색 기준", tuple(key for key, _ in VIEWS))
    sort = svc.choice(query.get("sort", "household" if view == "household" else "name"),
                      "정렬", tuple(SORTS))
    return {
        "q": svc.clean(query.get("q"), "검색어", limit=100),
        "code": svc.clean(query.get("code"), "영가코드", limit=18).upper(),
        "view": view, "sort": sort,
        "kind": svc.choice(query.get("kind", ""), "신도 구분", ("", *svc.HOUSEHOLD_KINDS)),
        "event": svc.number(query.get("event"), "행사", 1, 999_999_999_999_999_999, optional=True),
        "month": svc.number(query.get("month"), "제사 월", 1, 12, optional=True),
    }


def matches(conn, selection, limit, offset=0):
    event_id = selection["event"]
    if event_id:
        svc.get_event(conn, event_id)
    lookup = ("INSTR(h.chukwon_no, :q) OR INSTR(COALESCE(head.name, ''), :q)"
              if selection["view"] == "household" else
              "INSTR(s.name, :q) OR INSTR(COALESCE(sponsor.name, head.name, ''), :q)"
              " OR INSTR(s.public_code, :upper_q)")
    return conn.execute(f"""
        SELECT s.*, h.chukwon_no, h.kind, head.name AS head_name,
               h.road_addr, h.addr_detail, h.zipcode, h.addr_unknown, h.flags_review,
               head.household_id AS head_household_id,
               CASE WHEN s.bokwi_member_id IS NULL THEN head.household_id
                    ELSE sponsor.household_id END AS sponsor_household_id,
               COALESCE(sponsor.name, head.name, '') AS sponsor_name,
               COALESCE(sponsor.id, head.id) AS sponsor_id, COUNT(*) OVER () AS total
        FROM spirit s JOIN household h ON h.id = s.household_id
        LEFT JOIN member head ON head.id = h.head_member_id
        LEFT JOIN member sponsor ON sponsor.id = s.bokwi_member_id
        WHERE (:q = '' OR {lookup})
          AND (:code = '' OR s.public_code = :code)
          AND (:kind = '' OR h.kind = :kind)
          AND (:month IS NULL OR s.jesa_month = :month)
          AND (:event IS NULL OR EXISTS (
              SELECT 1 FROM registration r
              WHERE r.event_id = :event AND r.status = '접수' AND r.household_id = s.household_id
                AND (r.spirit_id = s.id OR EXISTS (
                    SELECT 1 FROM registration_participant p WHERE p.registration_id = r.id AND p.spirit_id = s.id
                ))
          ))
        ORDER BY {SORTS[selection["sort"]][1]}
        LIMIT :limit OFFSET :offset
    """, selection | {"upper_q": selection["q"].upper(), "limit": limit, "offset": offset}).fetchall()


def list_rows(rows, *, actions):
    result = []
    for row in rows:
        household = f'/chukwon/{row["household_id"]}'
        death_date = row["death_date"] or "—"
        memorial = format_jesa(row)
        values = (h(row["public_code"]), h(row["name"]), h(row["sponsor_name"]),
                  h(row["chukwon_no"]), h(death_date), h(memorial))
        if actions:
            values = (
                values[0], link(row["name"], f'{household}/spirit/{row["id"]}'), values[2],
                link(row["chukwon_no"], household), *values[4:],
                link("위패", url("/spirits/print", code=row["public_code"]), class_="button quiet"),
            )
        result.append(values)
    return result


def print_options(params):
    kind = svc.choice(params.get("format", "tablet"), "양식", tuple(PRINTS))
    paper = svc.choice(params.get("paper", "default"), "용지", tuple(key for key, _ in PAPERS))
    return {
        "format": kind,
        "size": svc.choice(params.get("size", "standard"), "크기", tuple(key for key, _ in SIZES)),
        "layout": svc.choice(params.get("layout", "horizontal"), "방향", tuple(key for key, _ in LAYOUTS)),
        "paper": paper if kind in LANDSCAPE_KINDS else "default",
    }


def paper_fits(options):
    return not (options["paper"] == "a4-landscape" and options["format"] in ("tablet", "sponsor")
                and options["size"] == "large")


def settings_form(query, options, text="", preset_id=None):
    controls = "".join(hidden(key, value) for key, value in query.items())
    if preset_id:
        controls += hidden("preset_id", preset_id)
    controls += (
        field("양식", select_box, "format", PRINTS.items(), options["format"])
        + field("위패·등표 크기", select_box, "size", SIZES, options["size"])
        + field("등표 방향", select_box, "layout", LAYOUTS, options["layout"])
        + field("용지", select_box, "paper", PAPERS, options["paper"],
                hint="A4 가로는 위패·복위별 위패·양면등표에 적용됩니다.")
        + field("천혼문 본문", textarea, "rite_text", text, rows=6, maxlength=RITE_TEXT_LIMIT, wide=True,
                hint="천혼문에 사용할 본문을 입력해 주세요.")
        + field("새 설정 이름", input_box, "name", "", maxlength=100)
        + buttons(
            button("미리보기", class_="primary"),
            button("새 설정 저장", formaction=PRESETS, class_="secondary"),
            link("저장한 인쇄 설정", PRESETS, class_="button quiet"),
        )
    )
    return form("/spirits/print", controls, class_="form-grid")


def index(page, saved=None, *, directory_query=None):
    current = json.loads(saved["settings_json"]) if saved else {}
    params = current | (page.query if directory_query is None else directory_query)
    selection = filters(params)
    page_no = svc.number(params.get("page", "1"), "페이지", 1, 100_000)
    rows = matches(page.conn, selection, PAGE_SIZE, (page_no - 1) * PAGE_SIZE)
    total = rows[0]["total"] if rows else 0
    events = ((row["id"], f'{row["year"]}년 · {row["name"]}') for row in svc.events(page.conn))
    controls = (
        (hidden("code", selection["code"]) if selection["code"] else "")
        + field("검색 기준", select_box, "view", VIEWS, selection["view"])
        + field("검색어", input_box, "q", selection["q"], maxlength=100, autofocus=True)
        + field("신도 구분", select_box, "kind", (("", "전체"), *svc.HOUSEHOLD_KINDS), selection["kind"])
        + field("행사", select_box, "event", (("", "전체"), *events), selection["event"])
        + field("제사 월", select_box, "month", (("", "전체"), *((i, f"{i}월") for i in range(1, 13))),
                selection["month"])
        + field("정렬", select_box, "sort", tuple((key, item[0]) for key, item in SORTS.items()), selection["sort"])
        + buttons(button("검색", class_="primary"), link("조건 초기화", "/spirits", class_="button quiet"))
    )
    query = {key: value for key, value in selection.items() if value not in (None, "")}
    directory = f'{PRESETS}/{saved["id"]}' if saved else "/spirits"
    paging = []
    if page_no > 1:
        paging.append(link("이전 페이지", url(directory, **query, page=page_no - 1)))
    if page_no * PAGE_SIZE < total:
        paging.append(link("다음 페이지", url(directory, **query, page=page_no + 1)))
    output = buttons(*(link(label, url("/spirits/print", **query, format=kind), class_="button")
                       for kind, label in PRINTS.items() if kind != "cheonhonmun")) if rows else ""
    results = table(("영가코드", "영가명", "복위", "축원번호", "사망일", "제사", "출력"),
                    list_rows(rows, actions=True), "조건에 맞는 영가가 없습니다.")
    content = panel("검색 조건", form(directory, controls, method="get", class_="filters"))
    content += panel("검색 결과", f"<p>{total:,}명</p>" + output + results + buttons(*paging))
    report_scope = query | {"page": page_no}
    if saved:
        report_scope["preset_id"] = saved["id"]
    if rows:
        postal = mailing_form(report_scope, *(button(label, name="format", value=kind, class_="secondary")
                                              for kind, label in MAIL_FORMATS.items()))
        content += panel("검색 결과 우편 인쇄", postal)
    if page.user["role"] in (auth.ADMIN, auth.CLERK):
        if rows:
            content += panel("동참회비", dues_form(report_scope, button("회비현황 인쇄", class_="secondary")))
        name = saved["name"] if saved else "인쇄 설정"
        content += panel(name, settings_form(query, print_options(params), current.get("rite_text", ""),
                                             saved["id"] if saved else None))
    return page.content("영가관리", content)


def mailing_form(scope, *actions):
    carried = "".join(hidden(key, value) for key, value in scope.items())
    return form(MAIL_PATH, carried + buttons(*actions))


def directory_context(page, params):
    context = {"page": svc.number(params.get("page", 1), "페이지", 1, 100_000)}
    if params.get("preset_id") and page.user["role"] in auth.ROLE_POLICY[("memorial_directory.saved_preset", "GET")]:
        context["preset_id"] = svc.record_id(params["preset_id"], "저장한 인쇄 설정")
    return context


def restore_directory(page, selection, context):
    directory_query = selection | {"page": context["page"]}
    if "preset_id" in context:
        return saved_preset(page, context["preset_id"], directory_query=directory_query)
    return index(page, directory_query=directory_query)


def mailing_content(page):
    return mailing(page, compose=True)


def mailing(page, *, compose=False):
    params = page.fields
    formats = tuple(household_print.POSTAL_PAPERS) if compose else (*MAIL_FORMATS, "directory")
    kind = svc.choice(params.get("format"), "우편 양식", formats)
    selection = filters(params)
    context = directory_context(page, params)
    if kind == "directory":
        return restore_directory(page, selection, context)

    rows = matches(page.conn, selection, MAX_PRINT + 1)
    if len(rows) > MAX_PRINT:
        raise svc.RuleError("한 번에 영가 1,000명의 검색 결과까지 처리할 수 있습니다. 검색 조건을 더 좁혀 주세요.")
    candidate_ids = {row["household_id"] for row in rows}
    recipients = {}
    for row in rows:
        household_id = row["household_id"]
        if (row["sponsor_household_id"] == household_id == row["head_household_id"]
                and row["head_name"] and household_print.postal_address(row)):
            recipients.setdefault(household_id, row)

    scope = {key: value for key, value in selection.items() if value not in (None, "")} | context
    excluded = len(candidate_ids) - len(recipients)
    back = button("돌아가기", name="format", value="directory", class_="secondary", data_back_link=True)
    content = ('<div class="no-print">'
               f"<p>검색 영가 {len(rows):,}명 · 우편 인쇄 대상 {len(recipients):,}세대 · 확인 필요 {excluded:,}세대</p>"
               + mailing_form(scope, back))
    staff = page.user["role"] in (auth.ADMIN, auth.CLERK)
    if kind in household_print.POSTAL_PAPERS:
        paper = household_print.postal_paper(params, kind)
        body = household_print.postal_body(params, kind) if compose else ""
        cards = household_print.postal_cards(recipients.values(), kind, paper, page.office, body)
        if recipients and staff:
            content += household_print.postal_editor(MAIL_CONTENT_PATH, kind, paper, body, scope | {"format": kind})
        elif recipients and kind == "postcard":
            content += mailing_form(scope | {"format": kind}, *(
                button(label, name="paper", value=value, class_="secondary")
                for value, label in household_print.POSTAL_PAPERS[kind]
            ))
    elif kind == "envelope":
        cards = household_print.envelope_cards(recipients.values())
    else:
        cards = household_print.label_cards(recipients.values())

    if not recipients:
        content += '<p class="empty">선택한 조건에 우편 인쇄할 자료가 없습니다.</p>'
    elif not cards:
        message = ("편지 본문을 입력하고 미리보기를 확인해 주세요." if staff
                   else "편지 본문은 종무원 또는 관리자가 입력할 수 있습니다.")
        content += f'<p class="empty">{h(message)}</p>'
    content += "</div>"
    if cards:
        content += '<div class="print-stack">' + "".join(cards) + "</div>"
    return page.print_document(f"영가 {MAIL_FORMATS[kind]} 미리보기", content, None, printable=bool(cards))


def dues_form(scope, action):
    carried = "".join(hidden(key, value) for key, value in scope.items())
    return form(DUES_PATH, carried + buttons(action))


def dues_registrations(conn, spirits, event):
    positions = conn.execute("""
        SELECT r.id, MIN(scoped.key) AS position
        FROM json_each(?) scoped JOIN spirit s ON s.id = scoped.value
        JOIN registration r ON r.household_id = s.household_id
        WHERE r.status = '접수' AND (? IS NULL OR r.event_id = ?)
          AND (r.spirit_id = s.id OR EXISTS (
              SELECT 1 FROM registration_participant p WHERE p.registration_id = r.id AND p.spirit_id = s.id
          ))
        GROUP BY r.id ORDER BY position, r.event_id, r.reg_no, r.id
    """, (json.dumps([row["id"] for row in spirits]), event, event)).fetchall()
    if not positions:
        return []
    records = {row["id"]: row for row in svc.active_registrations(conn, event)}
    return [records[row["id"]] for row in positions]


def dues(page):
    params = page.fields
    selection = filters(params)
    stage = svc.choice(params.get("stage", "preview"), "회비현황 작업", ("preview", "directory"))
    context = directory_context(page, params)
    if stage == "directory":
        return restore_directory(page, selection, context)

    spirits = matches(page.conn, selection, MAX_PRINT + 1)
    if len(spirits) > MAX_PRINT:
        raise svc.RuleError("한 번에 영가 1,000명의 검색 결과까지 처리할 수 있습니다. 검색 조건을 더 좁혀 주세요.")
    registrations = dues_registrations(page.conn, spirits, selection["event"])
    scope = {key: value for key, value in selection.items() if value not in (None, "")} | context
    back = button("돌아가기", name="stage", value="directory", class_="secondary", data_back_link=True)
    content = f'<div class="no-print">{dues_form(scope, back)}</div>'
    if not registrations:
        content += panel("인쇄 대상", '<p class="empty">선택한 영가에 연결된 유효한 접수가 없습니다.</p>')
    else:
        headings = ("행사", "접수번호", *(label for label, _ in DUES_AMOUNTS))
        totals = (("검색 영가", f"{len(spirits):,}명"), ("접수 건수", f"{len(registrations):,}건"),
                  *((label + " 합계", money(sum(row[key] for row in registrations))) for label, key in DUES_AMOUNTS))
        entries = [
            (h(f'{row["event_year"]}년 · {row["event_name"]}'), h(row["reg_no"]),
             *(h(money(row[key])) for _, key in DUES_AMOUNTS))
            for row in registrations
        ]
        content += ('<div class="print-stack"><article class="print-paper roster-sheet">'
                    '<h2>영가 동참회비 현황</h2>' + metrics(totals) + table(headings, entries) + '</article></div>')
    return page.print_document("영가 회비현황 미리보기", content, None, printable=bool(registrations))


def grouping(rows):
    ordered = sorted(rows, key=lambda row: (row["chukwon_no"], row["sponsor_id"] or 0, row["ord"], row["id"]))
    return groupby(ordered, key=lambda row: (row["chukwon_no"], row["sponsor_id"]))


def print_cards(rows, kind, size, layout, rite_text=""):
    size_class = " memorial-" + size
    if kind == "cheonhonmun":
        return [
            '<article class="print-paper chukwon-sheet memorial-rite"><h2>천혼문</h2>'
            f'<p>{h(row["name"])} 영가 · 복위 {h(row["sponsor_name"])}</p>'
            f'<p class="memorial-rite-text">{h(rite_text)}</p></article>' for row in rows
        ]
    if kind == "tablet":
        return [
            f'<article class="print-paper tablet-card{size_class}"><h2>故 {h(row["name"])} 영가</h2>'
            f'<p>복위 {h(row["sponsor_name"])}</p></article>' for row in rows
        ]
    if kind in ("sponsor", "prayer"):
        items = []
        for (number, _), group in grouping(rows):
            people = list(group)
            names = "".join(f'<li>{h(row["name"])} 영가</li>' for row in people)
            paper = "tablet-card" + size_class if kind == "sponsor" else "chukwon-sheet"
            items.append(
                f'<article class="print-paper {paper}"><h2>{PRINTS[kind]}</h2>'
                f'<p>축원번호 {h(number)} · 복위 {h(people[0]["sponsor_name"])}</p><ul>{names}</ul></article>'
            )
        return items
    if kind == "lantern":
        return [
            f'<article class="print-paper memorial-lantern{size_class} memorial-{layout}">'
            f'<p>{side}</p><h2>{h(row["name"])} 영가</h2><p>복위 {h(row["sponsor_name"])}</p></article>'
            for row in rows for side in ("앞면", "뒷면")
        ]
    return [
        '<article class="print-paper chukwon-sheet"><h2>영가 명부</h2>'
        + table(("영가코드", "영가명", "복위", "축원번호", "사망일", "제사"),
                list_rows(rows[start:start + 24], actions=False), "")
        + "</article>" for start in range(0, len(rows), 24)
    ]


def preview(page):
    params = page.fields if page.fields is not None else page.query
    selection = filters(params)
    settings = print_options(params)
    kind, size, layout = (settings[key] for key in ("format", "size", "layout"))
    landscape = settings["paper"] == "a4-landscape"
    fits = paper_fits(settings)
    rite_text = ""
    if kind == "cheonhonmun":
        if page.fields is None:
            raise svc.RuleError("영가관리의 인쇄 설정에서 천혼문 본문을 입력해 주세요.")
        rite_text = svc.clean(params.get("rite_text"), "천혼문 본문", required=True, limit=RITE_TEXT_LIMIT)
    rows = matches(page.conn, selection, MAX_PRINT + 1)
    if len(rows) > MAX_PRINT:
        raise svc.RuleError("한 번에 1,000명까지 인쇄할 수 있습니다. 검색 조건을 더 좁혀 주세요.")
    query = {key: value for key, value in selection.items() if value not in (None, "")}
    base = query | {key: value for key, value in settings.items() if key != "paper" or "paper" in params}
    preset_id = (svc.record_id(params["preset_id"], "저장한 인쇄 설정")
                 if params.get("preset_id") else None)
    choices = base | ({"preset_id": preset_id} if preset_id else {})
    options = []
    if kind in LANDSCAPE_KINDS:
        options.extend(link(label, url("/spirits/print", **(choices | {"size": option})), class_="button")
                       for option, label in SIZES)
    if kind == "lantern":
        options.extend(link(label, url("/spirits/print", **(choices | {"layout": option})), class_="button")
                       for option, label in LAYOUTS)
    cards = print_cards(rows, kind, size, layout, rite_text)
    content = f'<div class="screen-only no-print"><p>{len(rows):,}명</p>{buttons(*options)}</div>'
    if kind in LANDSCAPE_KINDS:
        papers = buttons(*(link(label, url("/spirits/print", **(choices | {"paper": option})), class_="button",
                                aria_current="true" if option == settings["paper"] else None)
                           for option, label in PAPERS))
        content += f'<div class="no-print">{papers}</div>'
    stack_class = "print-stack"
    if landscape:
        stack_class += " memorial-paper-lantern" if kind == "lantern" else " memorial-paper-tablet"
    if not fits:
        content += f'<p class="alert no-print" role="status">{h(TABLET_PAPER_LIMIT)}</p>'
        stack_class += " no-print"
    content += (f'<div class="{stack_class}">' + "".join(cards) + "</div>" if cards
                else '<p class="empty">인쇄할 영가가 없습니다.</p>')
    if kind == "cheonhonmun":
        controls = settings_form(query, settings, rite_text, preset_id)
        content += '<div class="no-print">' + panel("본문 수정", controls) + "</div>"
    back = f"{PRESETS}/{preset_id}" if preset_id else "/spirits"
    return page.print_document(f"{PRINTS[kind]} 미리보기", content, url(back, **base), printable=bool(cards) and fits)


def presets(page):
    if page.fields is not None:
        name = svc.clean(page.fields.get("name"), "설정 이름", required=True, limit=100)
        settings = filters(page.fields) | print_options(page.fields)
        if not paper_fits(settings):
            raise svc.RuleError(TABLET_PAPER_LIMIT)
        if settings["event"] is not None:
            svc.get_event(page.conn, settings["event"])
        if settings["format"] == "cheonhonmun":
            settings["rite_text"] = svc.clean(
                page.fields.get("rite_text"), "천혼문 본문", required=True, limit=RITE_TEXT_LIMIT,
            )
        if page.conn.execute("SELECT 1 FROM memorial_print_preset WHERE name = ? COLLATE NOCASE", (name,)).fetchone():
            raise svc.RuleError("같은 이름의 인쇄 설정이 있습니다.")
        preset_id = page.conn.execute(
            "INSERT INTO memorial_print_preset (name, settings_json) VALUES (?, ?)",
            (name, json.dumps(settings, ensure_ascii=False)),
        ).lastrowid
        page.record_write("memorial_print_preset", preset_id, "name", "settings")
        return page.redirect(f"{PRESETS}/{preset_id}", "memorial-print-preset-saved")
    rows = [(link(row["name"], f'{PRESETS}/{row["id"]}'),) for row in page.conn.execute(
        "SELECT id, name FROM memorial_print_preset ORDER BY name COLLATE NOCASE, id"
    )]
    return page.content("저장한 인쇄 설정", panel("설정 목록", table(("설정 이름",), rows, "저장된 인쇄 설정이 없습니다.")),
                        back="/spirits")


def saved_preset(page, preset_id, *, directory_query=None):
    saved = page.conn.execute(
        "SELECT * FROM memorial_print_preset WHERE id = ?", (preset_id,),
    ).fetchone()
    if saved is None:
        raise svc.NotFound("저장한 인쇄 설정을 찾을 수 없습니다.")
    return index(page, saved, directory_query=directory_query)
