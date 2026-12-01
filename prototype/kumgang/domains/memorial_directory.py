"""영가 검색과 선택 범위 인쇄."""

from itertools import groupby

from .. import services as svc
from ..web import button, buttons, field, form, h, input_box, link, panel, select_box, table, url


VIEWS = (("spirit", "영가명·복위·코드"), ("household", "축원번호·대주"))
SORTS = {
    "name": ("영가명", "s.name, h.chukwon_no, s.ord, s.id"),
    "household": ("축원번호", "h.chukwon_no, s.ord, s.id"),
    "memorial": ("제사 월일", "s.jesa_month IS NULL, s.jesa_month, s.jesa_day, s.name, s.id"),
}
PRINTS = {
    "tablet": "위패", "sponsor": "복위별 위패", "prayer": "영가축원문",
    "roster": "영가 명부", "lantern": "양면등표",
}
SIZES = (("small", "소"), ("standard", "중"), ("large", "대"))
LAYOUTS = (("horizontal", "가로"), ("vertical", "세로"))
PAGE_SIZE = 50
MAX_PRINT = 1000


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
        memorial = f'{row["jesa_month"]}월 {row["jesa_day"]}일' if row["jesa_month"] else "—"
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


def index(page):
    selection = filters(page.query)
    page_no = svc.number(page.query.get("page", "1"), "페이지", 1, 100_000)
    rows = matches(page.conn, selection, PAGE_SIZE, (page_no - 1) * PAGE_SIZE)
    total = rows[0]["total"] if rows else 0
    events = ((row["id"], f'{row["year"]}년 · {row["name"]}') for row in svc.events(page.conn))
    controls = (
        field("검색 기준", select_box, "view", VIEWS, selection["view"])
        + field("검색어", input_box, "q", selection["q"], maxlength=100, autofocus=True)
        + field("신도 구분", select_box, "kind", (("", "전체"), *svc.HOUSEHOLD_KINDS), selection["kind"])
        + field("행사", select_box, "event", (("", "전체"), *events), selection["event"])
        + field("제사 월", select_box, "month", (("", "전체"), *((i, f"{i}월") for i in range(1, 13))),
                selection["month"])
        + field("정렬", select_box, "sort", tuple((key, item[0]) for key, item in SORTS.items()), selection["sort"])
        + buttons(button("검색", class_="primary"), link("조건 초기화", "/spirits", class_="button quiet"))
    )
    query = {key: value for key, value in selection.items() if value not in (None, "")}
    paging = []
    if page_no > 1:
        paging.append(link("이전 페이지", url("/spirits", **query, page=page_no - 1)))
    if page_no * PAGE_SIZE < total:
        paging.append(link("다음 페이지", url("/spirits", **query, page=page_no + 1)))
    output = buttons(*(link(label, url("/spirits/print", **query, format=kind), class_="button")
                       for kind, label in PRINTS.items())) if rows else ""
    results = table(("영가코드", "영가명", "복위", "축원번호", "사망일", "제사", "출력"),
                    list_rows(rows, actions=True), "조건에 맞는 영가가 없습니다.")
    content = panel("검색 조건", form("/spirits", controls, method="get", class_="filters"))
    content += panel("검색 결과", f"<p>{total:,}명</p>" + output + results + buttons(*paging))
    return page.content("영가관리", content)


def grouping(rows):
    ordered = sorted(rows, key=lambda row: (row["chukwon_no"], row["sponsor_id"] or 0, row["ord"], row["id"]))
    return groupby(ordered, key=lambda row: (row["chukwon_no"], row["sponsor_id"]))


def print_cards(rows, kind, size, layout):
    size_class = " memorial-" + size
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
    selection = filters(page.query)
    kind = svc.choice(page.query.get("format", "tablet"), "양식", tuple(PRINTS))
    size = svc.choice(page.query.get("size", "standard"), "크기", tuple(key for key, _ in SIZES))
    layout = svc.choice(page.query.get("layout", "horizontal"), "방향", tuple(key for key, _ in LAYOUTS))
    rows = matches(page.conn, selection, MAX_PRINT + 1)
    if len(rows) > MAX_PRINT:
        raise svc.RuleError("한 번에 1,000명까지 인쇄할 수 있습니다. 검색 조건을 더 좁혀 주세요.")
    query = {key: value for key, value in selection.items() if value not in (None, "")}
    base = query | {"format": kind, "size": size, "layout": layout}
    options = []
    if kind in ("tablet", "sponsor", "lantern"):
        options.extend(link(label, url("/spirits/print", **(base | {"size": option})), class_="button")
                       for option, label in SIZES)
    if kind == "lantern":
        options.extend(link(label, url("/spirits/print", **(base | {"layout": option})), class_="button")
                       for option, label in LAYOUTS)
    cards = print_cards(rows, kind, size, layout)
    content = (f'<div class="screen-only"><p>{len(rows):,}명</p>{buttons(*options)}</div>'
               + ('<div class="print-stack">' + "".join(cards) + "</div>" if cards
                  else '<p class="empty">인쇄할 영가가 없습니다.</p>'))
    return page.print_document(f"{PRINTS[kind]} 미리보기", content, url("/spirits", **query), printable=bool(cards))
