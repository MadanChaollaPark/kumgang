"""K12/K13 print scopes and original household forms."""

from collections import defaultdict
from dataclasses import dataclass

from .. import auth, db, services as svc
from ..web import (
    PRINT_KINDS, address, button, buttons, check, field, form, h, hidden, input_box, link, money, panel,
    select_box, table, textarea, url,
)


ADDRESSES = tuple(svc.SEARCH_ADDRESS.items())
SORTS = (("", "축원번호 기본 순서"), ("number", "축원번호"), ("name", "대주 성명"), ("address", "주소"))
DIRECTIONS = (("asc", "오름차순"), ("desc", "내림차순"))
PARTICIPANTS = (("all", "등록된 대상 전체"), ("selected", "선택한 가족·영가"))
SCOPE_FIELDS = (
    "scope", "modum", "event", "numbers", "household", "household_ids", "ids",
    "filter_scope", "q", "field", "partial", "member_kind", "flags_review", "address_status", "search_order",
    "number_first", "number_last", "sort", "direction", "prayer_text", "participants", "member_ids", "spirit_ids",
)
SEARCH_FIELDS = {"q", "field", "partial", "member_kind", "flags_review", "filter_scope", "search_order"}
FILTER_FIELDS = {"address_status", "number_first", "number_last", "sort", "prayer_text"}
LANTERN_FIELDS = (
    ("lamp_layout", "등표 형태", (("vertical", "세로형"), ("horizontal", "가로형"))),
    ("lamp_faces", "등표 인쇄 면", (("single", "한 면"), ("pair", "앞·뒤 한 장"))),
    ("lamp_paper", "등표 용지", (("portrait", "A4 세로 · 210 × 297 mm"), ("landscape", "A4 가로 · 297 × 210 mm"))),
)
POSTAL_PAPERS = {
    "postcard": (("standard", "148 × 100 mm"), ("alternate", "A6 · 148 × 105 mm")),
    "letter": (("standard", "A4 · 210 × 297 mm"), ("alternate", "A5 · 148 × 210 mm")),
}
POSTAL_LENGTHS = {"postcard": 240, "letter": 8000}


@dataclass(frozen=True)
class Selection:
    households: list
    scope: str
    household_id: int | None
    event_id: int | None
    member_ids: set | None
    spirit_ids: set | None
    prayer: str

    @property
    def limited(self):
        return self.member_ids is not None

    def includes(self, participant):
        if not self.limited:
            return True
        return (participant["member_id"] in self.member_ids or participant["spirit_id"] in self.spirit_ids)


def scope_params(params):
    scope = {key: params[key] for key in SCOPE_FIELDS if params.get(key) not in (None, "", (), [])}
    if not scoped_search(params, source_scope(params)):
        scope = {key: value for key, value in scope.items() if key not in SEARCH_FIELDS}
    if not scope.get("sort") and scope.get("direction") == "asc":
        scope.pop("direction")
    if scope.get("participants") == "all":
        scope.pop("participants")
    for key in ("household_ids", "member_ids", "spirit_ids"):
        if key in scope:
            scope[key] = ",".join(svc.selection_tokens(scope[key]))
    return scope


def expanded_scope(params, selection):
    return (scoped_search(params, selection.scope) or selection.limited or params.get("direction") == "desc"
            or any(params.get(key) for key in FILTER_FIELDS))


def postal_address(row):
    return bool(row["road_addr"].strip() and not row["addr_unknown"] and not row["flags_review"])


def natural_number(value):
    return (0, int(value)) if value.isascii() and value.isdigit() else (1, value)


def source_scope(params):
    if params.get("scope"):
        return params["scope"]
    if params.get("household"):
        return "selected"
    if params.get("event"):
        return "event"
    if any(params.get(key) for key in ("household_ids", "ids", "numbers")):
        return "selected"
    return "all"


def scoped_search(params, scope):
    return bool(scope == "search" or svc.flag(params.get("filter_scope")) or params.get("member_kind")
                or params.get("search_order")
                or (params.get("field") and (params.get("q") or svc.flag(params.get("flags_review")))))


def search(conn, params):
    return svc.search_households(
        conn, params.get("q", ""), params.get("field", "성명"), svc.flag(params.get("partial")),
        params.get("member_kind", ""), review_only=svc.flag(params.get("flags_review")),
        sort=params.get("search_order", ""),
    )


def refine(households, params):
    postal = svc.choice(params.get("address_status", ""), "주소 조건", tuple(value for value, _ in ADDRESSES))
    first = svc.number(params.get("number_first"), "시작 축원번호", 1, 999_999_999_999_999_999, optional=True)
    last = svc.number(params.get("number_last"), "끝 축원번호", 1, 999_999_999_999_999_999, optional=True)
    if first is not None and last is not None and first > last:
        raise svc.RuleError("끝 축원번호는 시작 축원번호 이상이어야 합니다.")
    if postal:
        households = [row for row in households if postal_address(row) == (postal == "known")]
    if first is not None or last is not None:
        earliest = (0, first or 1)
        latest = (0, last or 999_999_999_999_999_999)
        households = [row for row in households if earliest <= natural_number(row["chukwon_no"]) <= latest]
    sort = svc.choice(params.get("sort", ""), "정렬 기준", tuple(value for value, _ in SORTS))
    direction = svc.choice(params.get("direction", "asc"), "정렬 순서", ("asc", "desc"))
    if not sort and direction == "desc":
        sort = "number"
    keys = {
        "number": lambda row: natural_number(row["chukwon_no"]),
        "name": lambda row: (row["head_name"] or "").casefold(),
        "address": lambda row: address(row),
    }
    if sort:
        return sorted(households, key=keys[sort], reverse=direction == "desc")
    return households


def participant_ids(conn, household_id, params):
    mode = svc.choice(params.get("participants", "all"), "동참자 범위", ("all", "selected"))
    if mode == "all":
        return None, None
    if household_id is None:
        raise svc.RuleError("가족과 영가의 개별 선택은 한 축원의 인쇄 설정에서 해 주세요.")
    members = set(svc.selected_ids(params.get("member_ids", ()), "가족"))
    spirits = set(svc.selected_ids(params.get("spirit_ids", ()), "영가"))
    allowed_members = {row["id"] for row in svc.members(conn, household_id)}
    allowed_spirits = {row["id"] for row in svc.spirits(conn, household_id)}
    if not members <= allowed_members or not spirits <= allowed_spirits:
        raise svc.RuleError("선택한 축원에 없는 가족 또는 영가가 포함되어 있습니다.")
    return members, spirits


def select(conn, params):
    scope = svc.choice(source_scope(params), "인쇄 대상", ("all", "search", "selected", "modum", "event"))
    household_id = svc.record_id(params["household"], "축원") if params.get("household") else None
    if household_id is not None:
        svc.get_household(conn, household_id)
    event_id = None
    if scope == "event" or (scope in ("search", "selected") and params.get("event")):
        event_id = svc.record_id(params.get("event"), "행사")
        svc.get_event(conn, event_id)
    ids = params.get("household_ids") or params.get("ids") or ([household_id] if household_id else ())
    numbers = params.get("numbers", "")
    range_only = (scope == "selected" and not ids and not numbers
                  and (params.get("number_first") or params.get("number_last")))
    base_scope = "all" if range_only else scope
    apply_search = scoped_search(params, scope)
    if apply_search and base_scope in ("all", "search"):
        households = search(conn, params)
    else:
        households = svc.print_households(
            conn, base_scope, modum_id=params.get("modum", ""), event_id=event_id,
            household_ids=ids, numbers=numbers,
        )
        if apply_search:
            matching = {row["id"]: index for index, row in enumerate(search(conn, params))}
            households = [row for row in households if row["id"] in matching]
            if params.get("search_order"):
                households.sort(key=lambda row: matching[row["id"]])
    if household_id is not None:
        households = [row for row in households if row["id"] == household_id]
    elif ids and scope != "selected":
        limited = {row["id"] for row in svc.selected_households(conn, ids)}
        households = [row for row in households if row["id"] in limited]
    if event_id is not None and scope != "event":
        in_event = {row["household_id"] for row in svc.active_registrations(conn, event_id)}
        households = [row for row in households if row["id"] in in_event]
    households = refine(households, params)
    members, spirits = participant_ids(conn, household_id, params)
    prayer = svc.clean(params.get("prayer_text"), "축원 문구", limit=500)
    return Selection(households, scope, household_id, event_id, members, spirits, prayer)


def filter_controls(params):
    return (
        (hidden("search_order", params["search_order"]) if params.get("search_order") else "")
        + field("검색어", input_box, "q", params.get("q"), maxlength=200)
        + field("검색 기준", select_box, "field", svc.SEARCH_FIELDS, params.get("field", "성명"))
        + field("신도 구분", select_box, "member_kind", (("", "전체신도"), *svc.HOUSEHOLD_KINDS),
                params.get("member_kind", ""))
        + check("partial", "검색어 포함으로 찾기", svc.flag(params.get("partial")))
        + check("flags_review", "검토 필요", svc.flag(params.get("flags_review")))
        + field("주소 조건", select_box, "address_status", ADDRESSES, params.get("address_status", ""))
        + field("시작 축원번호", input_box, "number_first", params.get("number_first"), inputmode="numeric")
        + field("끝 축원번호", input_box, "number_last", params.get("number_last"), inputmode="numeric")
        + field("정렬 기준", select_box, "sort", SORTS, params.get("sort", ""))
        + field("정렬 순서", select_box, "direction", DIRECTIONS, params.get("direction", "asc"))
        + field("축원 문구", textarea, "prayer_text", params.get("prayer_text", ""), rows=2, maxlength=500, wide=True)
    )


def personal_controls(conn, household_id, params):
    chosen_family = set(svc.selected_ids(params.get("member_ids", ()), "가족"))
    chosen_spirits = set(svc.selected_ids(params.get("spirit_ids", ()), "영가"))
    controls = field("동참자 범위", select_box, "participants", PARTICIPANTS, params.get("participants", "all"),
                     hint="일부만 인쇄할 때는 선택한 가족·영가를 고르세요.")
    for key, label, rows, chosen in (
        ("member_ids", "가족", svc.members(conn, household_id), chosen_family),
        ("spirit_ids", "영가", svc.spirits(conn, household_id), chosen_spirits),
    ):
        if rows:
            options = "".join(check(key, row["name"], row["id"] in chosen, value=row["id"]) for row in rows)
            controls += f'<fieldset class="wide"><legend>{label}</legend>{options}</fieldset>'
    return controls


def matched_panel(selection):
    households = selection.households
    rows = [(h(row["chukwon_no"]), h(row["head_name"]), h(row["kind"])) for row in households]
    return panel(f"인쇄 대상 · {len(rows)}세대", table(("축원번호", "대주", "구분"), rows, "해당하는 축원이 없습니다."))


def prayer_line(selection):
    return f'<p class="prayer-text">{h(selection.prayer)}</p>' if selection.prayer else ""


def envelope_cards(households):
    return [
        '<article class="print-paper envelope-sheet"><h2>받는 분</h2>'
        f'<p>{h(row["head_name"])} 님</p><p>{h(address(row))}</p><p>{h(row["zipcode"])}</p></article>'
        for row in households if postal_address(row)
    ]


def label_cards(households):
    cards = [
        f'<article class="address-label"><strong>{h(row["head_name"])} 님</strong>'
        f'<p>{h(address(row))}</p><p>{h(row["zipcode"])}</p></article>'
        for row in households if postal_address(row)
    ]
    return ['<section class="print-paper label-grid">' + "".join(cards[offset:offset + 24]) + "</section>"
            for offset in range(0, len(cards), 24)]


def lantern_options(params):
    return {
        key: svc.choice(params.get(key, choices[0][0]), label, tuple(value for value, _ in choices))
        for key, label, choices in LANTERN_FIELDS
    }


def lantern_controls(options):
    return "".join(field(label, select_box, key, choices, options[key]) for key, label, choices in LANTERN_FIELDS)


def lantern_preview_controls(params, options):
    scope = scope_params(params)
    controls = "".join(hidden(key, value) for key, value in scope.items())
    controls += lantern_controls(options) + buttons(button("등표 미리보기 갱신", class_="secondary"))
    if options["lamp_faces"] == "pair":
        position = "왼쪽에 앞면, 오른쪽에 뒷면" if options["lamp_layout"] == "vertical" else "위에 앞면, 아래에 뒷면"
        hint = f'<p class="hint">접수 한 건당 A4 한 장에 {position}을 배치합니다. 접거나 자를 위치를 확인해 주세요.</p>'
    else:
        hint = ""
    return '<div class="no-print">' + panel(
        "등표 인쇄 설정", hint + form("/print/lamp", controls, method="get", class_="form-grid"),
    ) + "</div>"


def lantern_cards(conn, selection, options, office_name, *, sort_households=False):
    ranks = {row["id"]: rank for rank, row in enumerate(selection.households)}
    assignments = {row["id"] for row in conn.execute("""
        SELECT r.id
        FROM registration r JOIN lamp_slot s ON s.id = r.slot_id AND s.event_id = r.event_id
        WHERE r.status = '접수' AND (? IS NULL OR r.event_id = ?)
    """, (selection.event_id, selection.event_id))}
    registrations = (
        row for row in svc.active_registrations(conn, selection.event_id)
        if row["id"] in assignments and row["location_label"] and row["household_id"] in ranks
    )
    cards = []
    for row in sorted(registrations, key=lambda item: (
        ranks[item["household_id"]] if sort_households else 0, item["event_id"], item["slot_no"],
    )):
        people = [person for person in svc.participants(conn, row["id"]) if selection.includes(person)]
        if selection.limited and not people:
            continue
        names = ", ".join(person["name"] for person in people) or row["applicant"]
        cards.append(lantern_card(row, names, options, office_name))
    return cards


def lantern_card(row, names, options, office_name):
    layout, paper = options["lamp_layout"], options["lamp_paper"]
    style = f"lamp-{layout} lamp-stock-{paper}"
    heading = f'<h2>{h(row["event_name"])}</h2>'
    location = f'<p class="lamp-location">{h(row["location_label"])}</p>'
    temple = f'<p>{h(row["event_year"])}년 · {h(office_name)}</p>'
    names_line = f'<p class="lamp-name">{h(names)}</p>'
    if options["lamp_faces"] == "single":
        css = "print-paper lamp-card"
        if (layout, paper) != ("vertical", "portrait"):
            css += " " + style
        return f'<article class="{css}">{temple}{heading}{location}{names_line}</article>'
    return (
        f'<article class="lamp-sheet {style}">'
        f'<section class="print-paper lamp-card lamp-front" aria-label="앞면">'
        f'<p class="lamp-face-label">앞면</p>{temple}{heading}{location}</section>'
        f'<section class="print-paper lamp-card lamp-back" aria-label="뒷면">'
        f'<p class="lamp-face-label">뒷면</p>{heading}{location}{names_line}</section></article>'
    )


def postal_scope(params):
    scope = scope_params(params)
    scope.pop("prayer_text", None)
    return scope


def postal_paper(params, kind):
    return svc.choice(params.get("paper", "standard"), "용지", tuple(key for key, _ in POSTAL_PAPERS[kind]))


def postal_body(params, kind):
    text = svc.clean(params.get("postal_body"), "본문", required=kind == "letter", limit=POSTAL_LENGTHS[kind])
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    if kind == "postcard" and text.count("\n") >= 8:
        raise svc.RuleError("엽서 본문은 8줄까지 입력할 수 있습니다.")
    return text


def postal_editor(path, kind, paper, text, scope):
    label = "엽서 뒷면 본문" if kind == "postcard" else "편지 본문"
    controls = "".join(hidden(key, value) for key, value in scope.items())
    controls += field("용지", select_box, "paper", POSTAL_PAPERS[kind], paper)
    controls += field(label, textarea, "postal_body", text, rows=5, wide=True, required=kind == "letter",
                      maxlength=POSTAL_LENGTHS[kind], hint="비우면 주소 면만 인쇄합니다." if kind == "postcard" else "")
    controls += buttons(button("본문 미리보기", class_="primary"))
    return panel("우편 인쇄 설정", form(path, controls, class_="form-grid"))


def postal_cards(households, kind, paper, office, body):
    css = f"print-paper postal-{kind} postal-{paper}"
    sender = f'<p><strong>{h(office["office_name"])}</strong></p>'
    if office["office_address"]:
        sender += f'<p>{h(office["office_address"])}</p>'
    text = f'<p class="postal-text">{h(body)}</p>'
    cards = []
    for row in households:
        recipient = (
            f'<p><strong>{h(row["head_name"])} 님</strong></p>'
            f'<p>{h(address(row))}</p><p>{h(row["zipcode"])}</p>'
        )
        if kind == "postcard":
            cards.append(
                f'<article class="{css} postal-address-face">'
                f'<section><h2>보내는 분</h2>{sender}</section>'
                f'<section><h2>받는 분</h2>{recipient}</section></article>'
            )
            if body:
                cards.append(f'<article class="{css} postal-text-face">{text}</article>')
        elif body:
            cards.append(
                f'<article class="{css}"><header><p>{db.today().isoformat()}</p>{recipient}</header>'
                f'{text}<footer>{sender}</footer></article>'
            )
    return cards


def postal_preview(page):
    kind = page.path.rsplit("/", 1)[-1]
    submitted = page.fields is not None
    params = page.fields if submitted else page.query
    paper = postal_paper(params, kind)
    scope = postal_scope(params)
    selection = select(page.conn, scope)
    households = [row for row in selection.households if row["head_name"] and postal_address(row)]
    text = postal_body(params, kind) if submitted else ""
    cards = postal_cards(households, kind, paper, page.office, text)
    skipped = len(selection.households) - len(households)
    staff = page.user["role"] in (auth.ADMIN, auth.CLERK)
    content = '<div class="no-print">'
    content += f"<p>우편 인쇄 대상 {len(households):,}세대 · 대주 또는 우편 주소 확인 필요 {skipped:,}세대</p>"
    if households and staff:
        content += postal_editor(page.path, kind, paper, text, scope)
    elif households and kind == "postcard":
        content += buttons(*(link(label, url(page.path, **scope, paper=value), class_="button")
                             for value, label in POSTAL_PAPERS[kind]))
    if not cards:
        message = ("선택한 조건에 우편 인쇄할 자료가 없습니다." if not households
                   else "편지 본문을 입력하고 미리보기를 확인해 주세요." if staff
                   else "편지 본문은 종무원 또는 관리자가 입력할 수 있습니다.")
        content += f'<p class="empty">{h(message)}</p>'
    content += "</div>"
    if cards:
        content += '<div class="print-stack">' + "".join(cards) + "</div>"
    back = url("/print", **(scope | {"scope": selection.scope, "format": kind, "show": "1", "paper": paper}))
    return page.print_document(f"{PRINT_KINDS[kind]} 미리보기", content, back, printable=bool(cards))


def roster_card(conn, selection):
    rows = []
    for household in selection.households:
        family = svc.members(conn, household["id"])
        if selection.limited:
            family = [row for row in family if row["id"] in selection.member_ids]
            if not family:
                continue
        rows.append((h(household["chukwon_no"]), h(household["head_name"]), h(household["kind"]),
                     h(", ".join(row["name"] for row in family))))
    return ['<article class="print-paper roster-sheet"><h2>전체신도 명단</h2>'
            + table(("축원번호", "대주", "구분", "가족"), rows) + "</article>"] if rows else []


def dues_cards(conn, selection):
    cards = []
    registrations = defaultdict(list)
    allowed = {row["id"] for row in selection.households}
    for record in svc.active_registrations(conn, selection.event_id):
        if record["household_id"] in allowed:
            registrations[record["household_id"]].append(record)
    for household in selection.households:
        rows = []
        for record in registrations[household["id"]]:
            if selection.limited and not any(selection.includes(person) for person in svc.participants(conn, record["id"])):
                continue
            payments = svc.payments(conn, record["id"])
            paid_dates = [row["paid_on"] for row in payments if row["ledger_status"] != "삭제"]
            rows.append((
                h(f'{record["event_year"]} {record["event_name"]}'), h(record["reg_no"]),
                h(money(record["pledged"])), h(money(record["paid"])), h(money(record["outstanding"])),
                h(", ".join(paid_dates) or "—"),
            ))
        if rows:
            cards.append(
                '<article class="print-paper dues-card"><h2>회비수납카드</h2>'
                f'<p>{h(household["chukwon_no"])} · {h(household["head_name"])}</p>'
                + table(("행사", "접수번호", "동참금", "입금액", "미수금", "입금일"), rows) + "</article>"
            )
    return cards
