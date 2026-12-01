"""축원, 행사 접수, 수납 및 결산의 업무 규칙."""

import calendar
from datetime import date
from functools import wraps
import hmac
import json
import re

from . import db


CATEGORIES = db.EVENT_CATEGORIES
INTAKE_TYPES = ("일반접수", "등접수")
FEE_TYPES = ("동참금", "월회비")
DIRECTIONS = ("수입", "지출")
METHODS = ("구분없음", "현금", "카드", "통장1", "통장2", "기타")
HOUSEHOLD_KINDS = ("신도", "비신도")
HOUSEHOLD_PROFILE_FIELDS = {
    "area_code": ("지역번호", 12), "workplace": ("직장", 100), "workplace_address": ("직장주소", 200),
}
MEMBER_PROFILE_FIELDS = {"dharma_name": ("법명", 60), "family_note": ("가족 비고", 2000)}
JESA_CALENDARS = {"": "미지정", "양": "양력", "음": "음력"}
SEARCH_FIELDS = ("성명", "주소", "축원번호", "전화", "영가명", "직장", "가족 비고")
SEARCH_ADDRESS = {"": "전체 주소", "known": "우편 발송 가능", "unknown": "주소 확인 필요"}
SEARCH_ORDER = {
    "": "축원번호", "name": "대주 성명", "address": "주소", "phone": "전화번호",
    "mobile": "휴대전화", "entered": "입력순", "dharma": "대주 법명",
}
PAYMENT_ACCOUNTS = dict(zip(CATEGORIES, db.PAYMENT_ACCOUNT_NAMES))
CLOSED_ERROR = "결산된 내역은 수정할 수 없습니다"
MAX_MONEY = 999_999_999_999
MAX_LAMP_SLOTS = 1000
SCHEDULE_KINDS = ("예불", "법회", "행사", "봉사", "기타")
MEMORIAL_SCHEDULE_LOCKED = "49재 일정에 연결된 일정의 날짜·구분·제목 변경과 삭제는 49재 일정 화면에서 해 주세요."
SMS_ARCHIVED = "보관(미발송)"
MASKED_DONOR_ID = "******-*******"


class RuleError(ValueError):
    """입력값 또는 업무 상태로 작업을 진행할 수 없다."""


class NotFound(RuleError):
    """요청한 업무 기록이 없다."""


def writes(function):
    @wraps(function)
    def transactional(conn, *args, **kwargs):
        with db.atomic(conn):
            return function(conn, *args, **kwargs)

    return transactional


def clean(value, label, *, required=False, limit=200):
    value = str(value if value is not None else "").strip()
    if required and not value:
        raise RuleError(f"{label}을(를) 입력해 주세요.")
    if len(value) > limit:
        raise RuleError(f"{label}은(는) {limit}자까지 입력할 수 있습니다.")
    return value


def choice(value, label, options):
    if value not in options:
        raise RuleError(f"{label}을(를) 목록에서 골라 주세요.")
    return value


def number(value, label, minimum, maximum, *, optional=False):
    if optional and value in ("", None):
        return None
    if not re.fullmatch(r"[0-9]{1,18}", str(value if value is not None else "")):
        raise RuleError(f"{label}은(는) 숫자로 입력해 주세요.")
    value = int(value)
    if not minimum <= value <= maximum:
        raise RuleError(f"{label}은(는) {minimum:,}~{maximum:,} 범위로 입력해 주세요.")
    return value


def record_id(value, label):
    return number(value, label, 1, 999_999_999_999_999_999)


def selection_tokens(values):
    if isinstance(values, str):
        values = (values,)
    return list(dict.fromkeys(token for value in values for token in re.split(r"[\s,]+", str(value)) if token))


def selected_ids(values, label):
    return list(dict.fromkeys(record_id(token, label) for token in selection_tokens(values)))


def date_value(value, label, *, optional=False):
    if optional and value in ("", None):
        return None
    try:
        return date.fromisoformat(str(value)).isoformat()
    except ValueError as exc:
        raise RuleError(f"{label} 날짜를 확인해 주세요.") from exc


def flag(value):
    return int(value in (True, 1, "1", "on", "true"))


def get_household(conn, household_id):
    row = conn.execute("""
        SELECT h.*, m.name AS head_name
        FROM household h LEFT JOIN member m ON m.id = h.head_member_id
        WHERE h.id = ?
    """, (household_id,)).fetchone()
    if row is None:
        raise NotFound("축원 자료를 찾을 수 없습니다.")
    return row


def members(conn, household_id):
    return conn.execute("""
        SELECT * FROM member WHERE household_id = ? ORDER BY ord, id
    """, (household_id,)).fetchall()


def spirits(conn, household_id):
    return conn.execute("""
        SELECT s.*, m.name AS bokwi_name
        FROM spirit s LEFT JOIN member m ON m.id = s.bokwi_member_id
        WHERE s.household_id = ? ORDER BY s.ord, s.id
    """, (household_id,)).fetchall()


def get_member(conn, household_id, member_id):
    row = conn.execute("""
        SELECT * FROM member WHERE household_id = ? AND id = ?
    """, (household_id, member_id)).fetchone()
    if row is None:
        raise NotFound("이 축원의 가족을 찾을 수 없습니다.")
    return row


def get_spirit(conn, household_id, spirit_id):
    row = conn.execute("""
        SELECT * FROM spirit WHERE household_id = ? AND id = ?
    """, (household_id, spirit_id)).fetchone()
    if row is None:
        raise NotFound("이 축원의 영가를 찾을 수 없습니다.")
    return row


SAVED_ROAD_ADDRESS_LIMIT = 20


def saved_road_addresses(conn, query):
    query = clean(query, "도로명 또는 우편번호", required=True)
    postal_search = query.isdecimal()
    if postal_search and not re.fullmatch(r"[0-9]{5}", query):
        raise RuleError("우편번호를 다섯 자리 숫자로 입력해 주세요.")
    return conn.execute("""
        WITH eligible AS (
            SELECT zipcode, trim(road_addr, ' ' || char(9) || char(10) || char(13)) AS road_addr
            FROM household WHERE addr_unknown = 0 AND flags_review = 0
              AND zipcode GLOB '[0-9][0-9][0-9][0-9][0-9]'
        )
        SELECT DISTINCT zipcode, road_addr FROM eligible
        WHERE road_addr != '' AND ((? AND zipcode = ?) OR (NOT ? AND instr(road_addr, ?) > 0))
        ORDER BY road_addr, zipcode LIMIT ?
    """, (postal_search, query, postal_search, query, SAVED_ROAD_ADDRESS_LIMIT + 1)).fetchall()


def household_values(fields):
    zipcode = clean(fields.get("zipcode"), "우편번호", limit=5)
    if zipcode and not re.fullmatch(r"[0-9]{5}", zipcode):
        raise RuleError("우편번호를 다섯 자리 숫자로 입력해 주세요.")
    return (
        choice(fields.get("kind", "신도"), "신도 구분", HOUSEHOLD_KINDS),
        clean(fields.get("phone"), "전화번호", limit=40),
        clean(fields.get("mobile"), "휴대전화", limit=40),
        zipcode,
        clean(fields.get("road_addr"), "도로명주소"),
        clean(fields.get("addr_detail"), "상세주소"),
        flag(fields.get("addr_unknown")),
        flag(fields.get("sms_ok")),
        clean(fields.get("memo"), "비고", limit=2000),
        *profile_values(fields, HOUSEHOLD_PROFILE_FIELDS).values(),
    )


def profile_values(fields, definitions):
    return {name: clean(fields.get(name), label, limit=maximum)
            for name, (label, maximum) in definitions.items()}


@writes
def create_household(conn, head_name, *, created_on=None, chukwon_no=None, **fields):
    head_name = clean(head_name, "대주 성명", required=True, limit=60)
    created_on = date_value(created_on or db.today(), "입력일")
    previous_id = conn.execute(
        "SELECT seq FROM sqlite_sequence WHERE name = 'household'"
    ).fetchone()
    if chukwon_no is None:
        serial = (previous_id[0] if previous_id else 0) + 1
        while conn.execute("SELECT 1 FROM household WHERE chukwon_no = ?", (f"{serial:06d}",)).fetchone():
            serial += 1
        chukwon_no = f"{serial:06d}"
    household_id = conn.execute("""
        INSERT INTO household (
            chukwon_no, kind, phone, mobile, zipcode, road_addr, addr_detail,
            addr_unknown, sms_ok, memo, area_code, workplace, workplace_address, created_on
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, (chukwon_no, *household_values(fields), created_on)).lastrowid
    head_id = save_member(conn, household_id, name=head_name, relation="본인",
                          mobile=fields.get("mobile"), ord=1)
    change_head(conn, household_id, head_id)
    return household_id


@writes
def update_household(conn, household_id, **fields):
    previous = get_household(conn, household_id)
    values = {**dict(previous), **fields}
    conn.execute("""
        UPDATE household SET kind = ?, phone = ?, mobile = ?, zipcode = ?, road_addr = ?,
            addr_detail = ?, addr_unknown = ?, sms_ok = ?, memo = ?, area_code = ?,
            workplace = ?, workplace_address = ? WHERE id = ?
    """, (*household_values(values), household_id))


@writes
def confirm_household_flags(conn, household_id):
    get_household(conn, household_id)
    conn.execute("UPDATE household SET flags_review = 0 WHERE id = ?", (household_id,))


def household_delete_blocker(conn, household_id):
    if conn.execute("""
        SELECT EXISTS(SELECT 1 FROM ledger WHERE household_id = ?)
            OR EXISTS(SELECT 1 FROM payment WHERE household_id = ?)
    """, (household_id, household_id)).fetchone()[0]:
        return "수입·지출 또는 납부 기록이 있는 축원은 삭제할 수 없습니다. 기록을 정리하거나 관리자에게 문의해 주세요."
    if conn.execute("""
        SELECT 1 FROM registration WHERE household_id = ? AND status = '접수'
    """, (household_id,)).fetchone():
        return "진행 중인 행사 접수가 있는 축원은 삭제할 수 없습니다."
    if conn.execute("SELECT 1 FROM receipt WHERE household_id = ?", (household_id,)).fetchone():
        return "기부금영수증 발급 내역이 있는 축원은 삭제할 수 없습니다."
    # Round 9 contract: linked K18/K26 records must not disappear silently with the household.
    if conn.execute("SELECT 1 FROM living_rite WHERE household_id = ?", (household_id,)).fetchone():
        return "생전예수재·위패 기록이 있는 축원은 삭제할 수 없습니다. 해당 기록을 먼저 정리해 주세요."
    if conn.execute("""
        SELECT 1 FROM memorial_plan JOIN spirit ON spirit.id = memorial_plan.spirit_id
        WHERE spirit.household_id = ?
    """, (household_id,)).fetchone():
        return "49재 일정이 있는 축원은 삭제할 수 없습니다. 해당 일정을 먼저 정리해 주세요."
    return None


@writes
def delete_household(conn, household_id):
    get_household(conn, household_id)
    blocker = household_delete_blocker(conn, household_id)
    if blocker:
        raise RuleError(blocker)
    conn.execute("""
        UPDATE import_match SET household_id = NULL, applied_hash = COALESCE(applied_hash, file_sha256)
        WHERE household_id = ?
    """, (household_id,))
    conn.execute("DELETE FROM household WHERE id = ?", (household_id,))


def birth_parts(fields):
    year = number(fields.get("birth_y"), "생년", 1, 9999, optional=True)
    month = number(fields.get("birth_m"), "생월", 1, 12, optional=True)
    day = number(fields.get("birth_d"), "생일", 1, 31, optional=True)
    if month is not None and day is not None:
        max_day = 30 if fields.get("calendar") == "음" else calendar.monthrange(year or 2000, month)[1]
        if day > max_day:
            raise RuleError("생년월일을 확인해 주세요.")
    return year, month, day


def member_relation(value):
    return clean(value, "관계", required=True, limit=40)


@writes
def save_member(conn, household_id, member_id=None, **fields):
    get_household(conn, household_id)
    previous = get_member(conn, household_id, member_id) if member_id is not None else {}
    fields = {**dict(previous), **fields}
    order = number(fields.get("ord"), "순서", 1, 99999, optional=True)
    if order is None:
        order = conn.execute(
            "SELECT COALESCE(MAX(ord), 0) + 1 FROM member WHERE household_id = ?", (household_id,)
        ).fetchone()[0]
    values = (
        clean(fields.get("name"), "성명", required=True, limit=60),
        member_relation(fields.get("relation")),
        choice(fields.get("calendar", "양"), "음양", ("양", "음")),
        *birth_parts(fields),
        clean(fields.get("birth_hour"), "생시", limit=40),
        clean(fields.get("mobile"), "휴대전화", limit=40),
        order,
        *profile_values(fields, MEMBER_PROFILE_FIELDS).values(),
    )
    if member_id is None:
        return conn.execute("""
            INSERT INTO member (name, relation, calendar, birth_y, birth_m, birth_d,
                birth_hour, mobile, ord, dharma_name, family_note, household_id)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (*values, household_id)).lastrowid
    conn.execute("""
        UPDATE member SET name = ?, relation = ?, calendar = ?, birth_y = ?, birth_m = ?,
            birth_d = ?, birth_hour = ?, mobile = ?, ord = ?, dharma_name = ?, family_note = ? WHERE id = ?
    """, (*values, member_id))
    return member_id


@writes
def change_head(conn, household_id, member_id):
    get_member(conn, household_id, member_id)
    conn.execute("UPDATE household SET head_member_id = ? WHERE id = ?", (member_id, household_id))


@writes
def delete_member(conn, household_id, member_id):
    if get_household(conn, household_id)["head_member_id"] == member_id:
        raise RuleError("대주를 변경한 뒤 이 가족을 삭제할 수 있습니다.")
    get_member(conn, household_id, member_id)
    if conn.execute("SELECT 1 FROM spirit WHERE bokwi_member_id = ?", (member_id,)).fetchone():
        raise RuleError("이 가족은 영가의 복위입니다. 영가 정보에서 복위를 먼저 변경해 주세요.")
    linked = conn.execute("""
        SELECT 1 FROM registration_participant p JOIN registration r ON r.id = p.registration_id
        WHERE p.member_id = ? AND r.status = '접수'
    """, (member_id,)).fetchone()
    if linked:
        raise RuleError("행사에 동참 중인 가족은 삭제할 수 없습니다.")
    conn.execute("DELETE FROM member WHERE id = ?", (member_id,))


def jesa_values(fields, previous):
    month = number(fields.get("jesa_month"), "제사 월", 1, 12, optional=True)
    day = number(fields.get("jesa_day"), "제사 일", 1, 31, optional=True)
    kind = choice(fields.get("jesa_calendar", ""), "제사 달력", tuple(JESA_CALENDARS))
    leap = flag(fields.get("jesa_leap_month"))
    if leap and (kind != "음" or month is None or day is None):
        raise RuleError("윤달은 음력 제사 월과 일을 입력한 경우에 선택해 주세요.")
    if (not kind and previous and not previous["jesa_calendar"]
            and (month, day) == (previous["jesa_month"], previous["jesa_day"])):
        return month, day, kind, leap
    if (month is None) != (day is None):
        raise RuleError("제사 월과 일을 함께 입력해 주세요.")
    if month is not None:
        greatest_solar_day = calendar.monthrange(2000, month)[1]
        day_limit = {"양": greatest_solar_day, "음": 30, "": max(30, greatest_solar_day)}[kind]
        if day > day_limit:
            raise RuleError("선택한 제사 달력의 월과 일 범위를 확인해 주세요.")
    return month, day, kind, leap


def jesa_occurrence(year, month, day, kind, leap=False):
    """Resolve a saved anniversary for a requested calendar year."""
    if kind not in ("양", "음") or month is None or day is None:
        return None, "제사 달력과 날짜를 입력해 주세요."
    if kind == "양":
        try:
            return date(year, month, day), ""
        except ValueError:
            return None, "해당 연도에 이 양력 날짜가 없습니다."
    try:
        from korean_lunar_calendar import KoreanLunarCalendar
    except ImportError:
        return None, "이 실행 환경에서 음력 환산을 사용할 수 없습니다."
    lunar = KoreanLunarCalendar()
    stamp = year * 10000 + month * 100 + day
    if not lunar.KOREAN_LUNAR_MIN_VALUE <= stamp <= lunar.KOREAN_LUNAR_MAX_VALUE:
        return None, "이 음력 날짜는 환산 자료의 범위를 벗어납니다."
    if not lunar.setLunarDate(year, month, day, bool(leap)) or lunar.isIntercalation != bool(leap):
        return None, "해당 연도에 이 음력 날짜가 없습니다."
    return date.fromisoformat(lunar.SolarIsoFormat()), ""


@writes
def save_spirit(conn, household_id, spirit_id=None, **fields):
    get_household(conn, household_id)
    previous = get_spirit(conn, household_id, spirit_id) if spirit_id is not None else {}
    fields = {**dict(previous), **fields}
    bokwi_id = number(fields.get("bokwi_member_id"), "복위", 1, 999_999_999_999_999_999, optional=True)
    if bokwi_id is not None:
        get_member(conn, household_id, bokwi_id)
    order = number(fields.get("ord"), "순서", 1, 99999, optional=True)
    if order is None:
        order = conn.execute(
            "SELECT COALESCE(MAX(ord), 0) + 1 FROM spirit WHERE household_id = ?", (household_id,)
        ).fetchone()[0]
    values = (
        clean(fields.get("name"), "영가명", required=True, limit=60),
        clean(fields.get("bongwan"), "본관", limit=40),
        choice(fields.get("gender", ""), "성별", ("", "남", "여", "미상")),
        clean(fields.get("relation_to_bokwi"), "복위와의 관계", limit=60),
        bokwi_id,
        date_value(fields.get("death_date"), "사망일", optional=True),
        *jesa_values(fields, previous), order,
    )
    if spirit_id is None:
        return conn.execute("""
            INSERT INTO spirit (name, bongwan, gender, relation_to_bokwi, bokwi_member_id,
                death_date, jesa_month, jesa_day, jesa_calendar, jesa_leap_month, ord, household_id)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (*values, household_id)).lastrowid
    conn.execute("""
        UPDATE spirit SET name = ?, bongwan = ?, gender = ?, relation_to_bokwi = ?,
            bokwi_member_id = ?, death_date = ?, jesa_month = ?, jesa_day = ?, jesa_calendar = ?,
            jesa_leap_month = ?, ord = ? WHERE id = ?
    """, (*values, spirit_id))
    return spirit_id


@writes
def delete_spirit(conn, household_id, spirit_id):
    get_spirit(conn, household_id, spirit_id)
    linked = conn.execute("""
        SELECT 1 FROM registration_participant p JOIN registration r ON r.id = p.registration_id
        WHERE p.spirit_id = ? AND r.status = '접수'
    """, (spirit_id,)).fetchone()
    if linked:
        raise RuleError("행사에 동참 중인 영가는 삭제할 수 없습니다.")
    if conn.execute("SELECT 1 FROM memorial_plan WHERE spirit_id = ?", (spirit_id,)).fetchone():
        raise RuleError("49재 일정이 있는 영가는 삭제할 수 없습니다. 해당 일정을 먼저 정리해 주세요.")
    conn.execute("DELETE FROM spirit WHERE id = ?", (spirit_id,))


def digits(value):
    return re.sub(r"[^0-9]", "", value)


def search_households(conn, query="", field="성명", partial=False, kind="", *, review_only=False,
                      address_status="", sort=""):
    choice(field, "검색 기준", SEARCH_FIELDS)
    choice(kind, "검색 대상", ("", *HOUSEHOLD_KINDS))
    choice(address_status, "주소 조건", SEARCH_ADDRESS)
    choice(sort, "세대 정렬", SEARCH_ORDER)
    query = clean(query, "검색어")
    condition = ""
    if address_status or (query and field == "주소"):
        conn.create_function("kg_strip", 1, str.strip, deterministic=True)
    if query:
        if field == "전화":
            query = digits(query)
            if not query:
                return []
            conn.create_function("kg_digits", 1, digits, deterministic=True)
        operator = "> 0" if partial else "= 1"

        def match(column):
            return f"INSTR({column}, :query) {operator}"

        def related(table, column):
            return f"EXISTS (SELECT 1 FROM {table} x WHERE x.household_id = h.id AND {match(column)})"

        conditions = {
            "성명": related("member", "x.name"),
            "영가명": related("spirit", "x.name"),
            "가족 비고": related("member", "x.family_note"),
            "전화": " OR ".join((match("kg_digits(h.phone)"), match("kg_digits(h.mobile)"),
                                 related("member", "kg_digits(x.mobile)"))),
            "주소": match("kg_strip(h.road_addr || ' ' || h.addr_detail)"),
            "직장": " OR ".join((match("h.workplace"), match("h.workplace_address"))),
            "축원번호": " OR ".join((match("h.chukwon_no"), match("LTRIM(h.chukwon_no, '0')"))),
        }
        condition = f"AND ({conditions[field]})"
    known = "(NOT h.addr_unknown AND NOT h.flags_review AND kg_strip(h.road_addr) <> '')"
    address_filter = f"AND {known} = :known" if address_status else ""
    ordering = {
        "": "", "name": "m.name", "address": "h.road_addr",
        "phone": "kg_digits(h.phone)", "mobile": "kg_digits(h.mobile)",
        "entered": "h.id", "dharma": "m.dharma_name",
    }
    if sort in ("phone", "mobile"):
        conn.create_function("kg_digits", 1, digits, deterministic=True)
    column = ordering[sort]
    order_by = f"({column} IS NULL OR {column} = ''), {column}, " if column else ""
    return conn.execute(f"""
        SELECT h.*, m.name AS head_name
        FROM household h LEFT JOIN member m ON m.id = h.head_member_id
        WHERE (:kind = '' OR h.kind = :kind) AND (NOT :review OR h.flags_review = 1)
        {condition} {address_filter}
        ORDER BY {order_by}h.chukwon_no, h.id
    """, {"kind": kind, "review": review_only, "query": query,
          "known": address_status == "known"}).fetchall()


def get_event(conn, event_id):
    row = conn.execute("SELECT * FROM event WHERE id = ?", (event_id,)).fetchone()
    if row is None:
        raise NotFound("행사를 찾을 수 없습니다.")
    return row


def events(conn, year=None, category=""):
    if year not in (None, ""):
        year = number(year, "행사년도", 1900, 9999)
    else:
        year = None
    choice(category, "행사분류", ("", *CATEGORIES))
    return conn.execute("""
        SELECT e.*, (SELECT count(DISTINCT p.member_id) + count(DISTINCT p.spirit_id)
            FROM registration r JOIN registration_participant p ON p.registration_id = r.id
            WHERE r.event_id = e.id AND r.status = '접수') AS member_count,
            (SELECT count(DISTINCT h.id)
             FROM registration r JOIN household h ON h.id = r.household_id
             WHERE r.event_id = e.id AND r.status = '접수'
               AND h.addr_unknown = 0 AND h.flags_review = 0 AND trim(h.road_addr) <> '') AS mailing_count
        FROM event e
        WHERE (? IS NULL OR e.year = ?) AND (? = '' OR e.category = ?)
        ORDER BY e.year DESC, e.start_on, e.id
    """, (year, year, category, category)).fetchall()


def slot_label(prefix, slot_no):
    row, position = divmod(slot_no - 1, 12)
    row_name = chr(ord("A") + row) if row < 26 else str(row + 1)
    return f"{prefix} {row_name}열 {position + 1:02d}"


@writes
def save_event(conn, event_id=None, *, source_event_id=None, **fields):
    if event_id is not None and source_event_id is not None:
        raise RuleError("다른 연도로 복사할 행사는 새로 등록해 주세요.")
    previous = get_event(conn, event_id) if event_id is not None else {}
    fields = {**dict(previous), **fields}
    year = number(fields.get("year"), "행사년도", 1900, 9999)
    category = choice(fields.get("category"), "행사분류", CATEGORIES)
    name = clean(fields.get("name"), "행사명", required=True, limit=100)
    if source_event_id is None:
        start = date_value(fields.get("start_on") or f"{year}-01-01", "시작일")
        end = date_value(fields.get("end_on") or f"{year}-12-31", "만료일")
    else:
        source = get_event(conn, source_event_id)
        if year <= source["year"]:
            raise RuleError("기준 행사보다 이후의 연도를 입력해 주세요.")
        start = date_value(fields.get("start_on"), "시작일")
        end = date_value(fields.get("end_on"), "만료일")
        if start[:4] != str(year):
            raise RuleError("시작일은 새 행사년도에 속해야 합니다.")
    if end < start:
        raise RuleError("만료일은 시작일과 같거나 이후여야 합니다.")
    intake_type = choice(fields.get("intake_type", "일반접수"), "접수종류", INTAKE_TYPES)
    default_fee = "월회비" if category == db.RECURRING_EVENT else "동참금"
    fee_type = choice(fields.get("fee_type", default_fee), "회비구분", FEE_TYPES)
    if category == db.RECURRING_EVENT and fee_type != "월회비":
        raise RuleError("정기행사는 회비구분이 월회비만 가능합니다.")
    amount = number(fields.get("amount", 0), "금액", 0, MAX_MONEY)
    count = 0
    prefix = ""
    if intake_type == "등접수":
        count = number(fields.get("lamp_count"), "등 위치 수", 1, MAX_LAMP_SLOTS)
        prefix = clean(fields.get("location_prefix"), "위치 접두어", limit=80) or "대웅전"
    if conn.execute("""
        SELECT 1 FROM event WHERE year = ? AND category = ? AND name = ? AND id <> ?
    """, (year, category, name, event_id or 0)).fetchone():
        raise RuleError("같은 연도와 분류에 같은 이름의 행사가 있습니다.")
    values = (year, category, name, start, end, intake_type, fee_type, amount,
              count, prefix, clean(fields.get("memo"), "비고", limit=2000))
    if event_id is None:
        event_id = conn.execute("""
            INSERT INTO event (year, category, name, start_on, end_on, intake_type,
                fee_type, amount, lamp_count, location_prefix, memo)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, values).lastrowid
    else:
        has_registrations = conn.execute(
            "SELECT 1 FROM registration WHERE event_id = ? LIMIT 1", (event_id,)
        ).fetchone()
        if has_registrations and any((
            previous["year"] != year, previous["category"] != category,
            previous["intake_type"] != intake_type, previous["fee_type"] != fee_type,
        )):
            raise RuleError("접수가 있는 행사는 연도, 분류, 접수종류 또는 회비구분을 바꿀 수 없습니다.")
        if conn.execute("""
            SELECT 1 FROM lamp_slot s JOIN registration r ON r.slot_id = s.id
            WHERE s.event_id = ? AND s.slot_no > ?
        """, (event_id, count)).fetchone():
            raise RuleError("이미 배정된 등 위치는 줄일 수 없습니다.")
        conn.execute("""
            UPDATE event SET year = ?, category = ?, name = ?, start_on = ?, end_on = ?,
                intake_type = ?, fee_type = ?, amount = ?, lamp_count = ?, location_prefix = ?,
                memo = ? WHERE id = ?
        """, (*values, event_id))
        conn.execute("DELETE FROM lamp_slot WHERE event_id = ? AND slot_no > ?", (event_id, count))
    conn.executemany("""
        INSERT INTO lamp_slot (event_id, slot_no, location_label) VALUES (?, ?, ?)
        ON CONFLICT (event_id, slot_no) DO UPDATE SET location_label = excluded.location_label
    """, ((event_id, slot_no, slot_label(prefix, slot_no)) for slot_no in range(1, count + 1)))
    return event_id


def lamp_slots(conn, event_id):
    return conn.execute("""
        SELECT s.*, r.id AS registration_id, r.reg_no
        FROM lamp_slot s LEFT JOIN registration r ON r.slot_id = s.id
        WHERE s.event_id = ? ORDER BY s.slot_no
    """, (event_id,)).fetchall()


def registrations(conn, *, registration_id=None, household_id=None, event_id=None):
    return conn.execute("""
        WITH paid AS (
            SELECT p.registration_id, SUM(p.amount) AS total
            FROM payment p JOIN ledger l ON l.id = p.ledger_id
            WHERE l.status <> '삭제' GROUP BY p.registration_id
        )
        SELECT r.*, h.chukwon_no, m.name AS head_name, e.name AS event_name,
            e.year AS event_year, e.category, e.start_on, e.end_on, e.intake_type,
            s.slot_no, s.location_label, COALESCE(p.total, 0) AS paid,
            r.pledged - COALESCE(p.total, 0) AS outstanding,
            CASE WHEN r.status = '취소' THEN '취소'
                WHEN COALESCE(p.total, 0) = r.pledged THEN '완납' ELSE '미수' END AS payment_status
        FROM registration r JOIN event e ON e.id = r.event_id
        JOIN household h ON h.id = r.household_id
        LEFT JOIN member m ON m.id = h.head_member_id
        LEFT JOIN lamp_slot s ON s.id = r.slot_id
        LEFT JOIN paid p ON p.registration_id = r.id
        WHERE (? IS NULL OR r.id = ?) AND (? IS NULL OR r.household_id = ?)
            AND (? IS NULL OR r.event_id = ?)
        ORDER BY r.created_on DESC, r.id DESC
    """, (registration_id, registration_id, household_id, household_id, event_id, event_id)).fetchall()


def get_registration(conn, registration_id):
    rows = registrations(conn, registration_id=registration_id)
    if not rows:
        raise NotFound("행사 접수를 찾을 수 없습니다.")
    return rows[0]


def participants(conn, registration_id):
    return conn.execute("""
        SELECT p.member_id, p.spirit_id, COALESCE(m.name, s.name) AS name,
            CASE WHEN p.member_id IS NULL THEN '영가' ELSE '가족' END AS kind
        FROM registration_participant p LEFT JOIN member m ON m.id = p.member_id
        LEFT JOIN spirit s ON s.id = p.spirit_id
        WHERE p.registration_id = ? ORDER BY p.id
    """, (registration_id,)).fetchall()


def payments(conn, registration_id):
    return conn.execute("""
        SELECT p.*, l.status AS ledger_status
        FROM payment p JOIN ledger l ON l.id = p.ledger_id
        WHERE p.registration_id = ? ORDER BY p.paid_on, p.id
    """, (registration_id,)).fetchall()


def household_activity(conn, household_id, start=None, end=None):
    start = date_value(start, "시작일", optional=True)
    end = date_value(end, "마지막 날", optional=True)
    ledger = ledger_rows(conn, start, end, household_id=household_id)
    participation = [row for row in registrations(conn, household_id=household_id)
                     if (start is None or row["created_on"] >= start) and (end is None or row["created_on"] <= end)]
    payment_rows = conn.execute("""
        SELECT p.*, l.status AS ledger_status, r.reg_no, e.name AS event_name
        FROM payment p JOIN ledger l ON l.id = p.ledger_id
        JOIN registration r ON r.id = p.registration_id JOIN event e ON e.id = r.event_id
        WHERE r.household_id = ? AND (? IS NULL OR p.paid_on >= ?) AND (? IS NULL OR p.paid_on <= ?)
        ORDER BY r.created_on DESC, r.id DESC, p.paid_on, p.id
    """, (household_id, start, start, end, end)).fetchall()
    return {"start": start, "end": end, "participation": participation, "payments": payment_rows, "ledger": ledger}


def validate_slot(conn, event, slot_id, registration_id=None):
    if event["intake_type"] == "일반접수":
        if slot_id:
            raise RuleError("일반접수 행사에는 등 위치를 배정할 수 없습니다.")
        return None
    slot_id = record_id(slot_id, "등 위치")
    slot = conn.execute("""
        SELECT id FROM lamp_slot WHERE id = ? AND event_id = ?
    """, (slot_id, event["id"])).fetchone()
    if slot is None:
        raise RuleError("선택한 행사에서 등 위치를 골라 주세요.")
    if conn.execute("""
        SELECT 1 FROM registration WHERE slot_id = ? AND id <> ?
    """, (slot_id, registration_id or 0)).fetchone():
        raise RuleError("이미 배정된 등 위치입니다. 빈번호를 선택해 주세요.")
    return slot_id


def registration_inputs(conn, event, household, *, member_ids=(), spirit_ids=(), applicant=None, slot_id=None,
                        pledged=None, initial_amount=0, created_on=None):
    household_id = household["id"]
    family = [get_member(conn, household_id, i) for i in dict.fromkeys(member_ids)]
    departed = [get_spirit(conn, household_id, i) for i in dict.fromkeys(spirit_ids)]
    participant_count = len(family) + len(departed)
    if (event["intake_type"] == "등접수" and participant_count != 1
            or event["intake_type"] == "일반접수" and participant_count < 1):
        if event["intake_type"] == "등접수":
            raise RuleError("등접수는 가족 또는 영가 한 사람을 선택해 주세요.")
        raise RuleError("동참할 가족 또는 영가를 선택해 주세요.")
    slot_id = validate_slot(conn, event, slot_id)
    applicant = clean(applicant or household["head_name"], "신청자", required=True, limit=60)
    pledged = number(event["amount"] if pledged is None or pledged == "" else pledged,
                     "동참금", 0, MAX_MONEY)
    initial_amount = number(initial_amount or 0, "입금액", 0, MAX_MONEY)
    if initial_amount > pledged:
        raise RuleError("입금액이 동참금을 초과합니다.")
    created_on = date_value(created_on or db.today(), "접수일")
    return {"family": family, "departed": departed, "slot_id": slot_id, "applicant": applicant,
            "pledged": pledged, "initial_amount": initial_amount, "created_on": created_on}


@writes
def create_registration(conn, event_id, household_id, *, member_ids=(), spirit_ids=(),
                        applicant=None, slot_id=None, pledged=None, initial_amount=0,
                        paid_on=None, method="현금", memo="", worker="종무실",
                        created_on=None):
    event = get_event(conn, event_id)
    household = get_household(conn, household_id)
    inputs = registration_inputs(conn, event, household, member_ids=member_ids, spirit_ids=spirit_ids,
                                 applicant=applicant, slot_id=slot_id, pledged=pledged,
                                 initial_amount=initial_amount, created_on=created_on)
    family, departed = inputs["family"], inputs["departed"]
    participant_count = len(family) + len(departed)
    reg_no = conn.execute("""
        SELECT COALESCE(MAX(reg_no), 0) + 1 FROM registration WHERE event_id = ?
    """, (event_id,)).fetchone()[0]
    member_id = family[0]["id"] if family and participant_count == 1 else None
    spirit_id = departed[0]["id"] if departed and participant_count == 1 else None
    registration_id = conn.execute("""
        INSERT INTO registration (event_id, household_id, member_id, spirit_id, reg_no,
            slot_id, applicant, pledged, created_on)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, (event_id, household_id, member_id, spirit_id, reg_no, inputs["slot_id"], inputs["applicant"],
          inputs["pledged"], inputs["created_on"])).lastrowid
    conn.executemany("""
        INSERT INTO registration_participant (registration_id, member_id, spirit_id) VALUES (?, ?, ?)
    """, [(registration_id, person["id"], None) for person in family] +
          [(registration_id, None, person["id"]) for person in departed])
    if inputs["initial_amount"]:
        add_payment(conn, registration_id, inputs["initial_amount"], paid_on=paid_on or inputs["created_on"],
                    method=method, memo=memo, worker=worker)
    return registration_id


@writes
def change_lamp_slot(conn, registration_id, slot_id):
    registration = get_registration(conn, registration_id)
    event = get_event(conn, registration["event_id"])
    if registration["status"] != "접수" or event["intake_type"] != "등접수":
        raise RuleError("진행 중인 등접수에만 위치를 배정할 수 있습니다.")
    slot_id = validate_slot(conn, event, slot_id, registration_id)
    conn.execute("UPDATE registration SET slot_id = ? WHERE id = ?", (slot_id, registration_id))


def accounts(conn):
    return conn.execute("""
        SELECT a.*, parent.name AS middle_name, grandparent.name AS root_name,
            parent.id AS middle_id, grandparent.id AS root_id
        FROM account a LEFT JOIN account parent ON parent.id = a.parent_id
        LEFT JOIN account grandparent ON grandparent.id = parent.parent_id
        ORDER BY a.direction DESC, grandparent.name, parent.name, a.name, a.id
    """).fetchall()


def account_for_payment(conn, category):
    row = conn.execute("""
        SELECT id FROM account WHERE payment_code = ?
    """, (PAYMENT_ACCOUNTS[category],)).fetchone()
    if row is None:
        raise RuleError("행사 수입 계정을 찾을 수 없습니다.")
    return row["id"]


@writes
def add_payment(conn, registration_id, amount, *, paid_on=None, method="현금",
                memo="", worker="종무실"):
    registration = get_registration(conn, registration_id)
    if registration["status"] != "접수":
        raise RuleError("취소된 행사 접수에는 입금할 수 없습니다.")
    amount = number(amount, "입금액", 1, MAX_MONEY)
    if amount > registration["outstanding"]:
        raise RuleError("입금액이 미납금을 초과합니다.")
    paid_on = date_value(paid_on or db.today(), "입금일")
    memo = clean(memo, "내역", limit=2000) or f'{registration["event_name"]} 회비'
    household_id = registration["household_id"]
    ledger_id = add_ledger(
        conn, tx_date=paid_on, direction="수입", account_id=account_for_payment(conn, registration["category"]),
        amount=amount, memo=memo, payer_name=registration["applicant"], household_id=household_id,
        worker=worker, method=method,
    )
    return conn.execute("""
        INSERT INTO payment (registration_id, household_id, paid_on, amount, method, memo, ledger_id)
        VALUES (?, ?, ?, ?, ?, ?, ?)
    """, (registration_id, household_id, paid_on, amount, method, memo, ledger_id)).lastrowid


def get_close(conn, close_date):
    return conn.execute("SELECT * FROM daily_close WHERE close_date = ?", (close_date,)).fetchone()


def ensure_open_date(conn, transaction_date):
    if get_close(conn, transaction_date):
        raise RuleError("이미 결산된 날짜입니다. 다른 날짜를 선택해 주세요.")


def get_ledger(conn, ledger_id):
    row = conn.execute("SELECT * FROM ledger WHERE id = ?", (ledger_id,)).fetchone()
    if row is None:
        raise NotFound("수입지출 내역을 찾을 수 없습니다.")
    return row


def ledger_values(conn, fields, *, stored_payer=None):
    tx_date = date_value(fields.get("tx_date"), "날짜")
    ensure_open_date(conn, tx_date)
    direction = choice(fields.get("direction"), "수입/지출", DIRECTIONS)
    account_id = record_id(fields.get("account_id"), "계정과목")
    account = conn.execute("""
        SELECT id FROM account WHERE id = ? AND direction = ? AND level = '목'
    """, (account_id, direction)).fetchone()
    if account is None:
        raise RuleError("수입/지출에 맞는 계정명(목)을 선택해 주세요.")
    amount = number(fields.get("amount"), "금액", 1, MAX_MONEY)
    household_id = number(fields.get("household_id"), "축원", 1, 999_999_999_999_999_999, optional=True)
    payer_name = clean(fields.get("payer_name"), "입금자명", limit=60)
    payer_defaulted = 0
    if household_id is not None:
        household = get_household(conn, household_id)
        if not payer_name and stored_payer is None:
            payer_name = household["head_name"] or ""
            payer_defaulted = int(bool(payer_name))
    if stored_payer is not None:
        payer_name, payer_defaulted = stored_payer
    return (tx_date, direction, account_id, amount, clean(fields.get("memo"), "내역", limit=2000),
            payer_name, household_id, clean(fields.get("worker", "종무실"), "작업자", required=True, limit=60),
            choice(fields.get("method", "현금"), "구분", METHODS), payer_defaulted)


@writes
def add_ledger(conn, **fields):
    return conn.execute("""
        INSERT INTO ledger (tx_date, direction, account_id, amount, memo, payer_name,
            household_id, worker, method, payer_defaulted) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, ledger_values(conn, fields)).lastrowid


def receipt_uses_ledger(conn, ledger_id):
    return conn.execute("""
        SELECT 1 FROM receipt_item i JOIN receipt r ON r.id = i.receipt_id
        WHERE i.ledger_id = ? AND r.voided_at IS NULL LIMIT 1
    """, (ledger_id,)).fetchone() is not None


def ensure_editable(conn, row):
    if row["status"] == "결산":
        raise RuleError(CLOSED_ERROR)
    if row["status"] == "삭제":
        raise RuleError("삭제된 내역을 먼저 복원해 주세요.")
    if receipt_uses_ledger(conn, row["id"]):
        raise RuleError("기부금영수증에 사용된 내역은 수정하거나 삭제할 수 없습니다.")


def linked_payment(conn, ledger_id):
    return conn.execute("SELECT * FROM payment WHERE ledger_id = ?", (ledger_id,)).fetchone()


def ensure_payment_fits(conn, payment, amount, *, credit=0):
    if payment and payment["registration_id"] is not None:
        registration = get_registration(conn, payment["registration_id"])
        if amount > registration["outstanding"] + credit:
            raise RuleError("변경 후 입금액이 동참금을 초과합니다.")


@writes
def update_ledger(conn, ledger_id, **fields):
    previous = get_ledger(conn, ledger_id)
    ensure_editable(conn, previous)
    changes = {**dict(previous), **fields}
    payer = clean(changes.get("payer_name"), "입금자명", limit=60)
    preserve = "payer_name" not in fields or bool(payer and payer == previous["payer_name"])
    stored_payer = (previous["payer_name"], previous["payer_defaulted"]) if preserve else None
    values = ledger_values(conn, changes, stored_payer=stored_payer)
    tx_date, direction, account_id, amount, memo, payer_name, household_id, _, method, _ = values
    payment = linked_payment(conn, ledger_id)
    if payment:
        if (direction, account_id, household_id, payer_name) != (
            previous["direction"], previous["account_id"], previous["household_id"], previous["payer_name"]
        ):
            raise RuleError("행사 입금과 연결된 방향, 계정, 축원, 입금자명은 변경할 수 없습니다.")
        ensure_payment_fits(conn, payment, amount, credit=payment["amount"])
        conn.execute("""
            UPDATE payment SET paid_on = ?, amount = ?, method = ?, memo = ? WHERE id = ?
        """, (tx_date, amount, method, memo, payment["id"]))
    conn.execute("""
        UPDATE ledger SET tx_date = ?, direction = ?, account_id = ?, amount = ?, memo = ?,
            payer_name = ?, household_id = ?, worker = ?, method = ?, payer_defaulted = ? WHERE id = ?
    """, (*values, ledger_id))


@writes
def move_ledger_date(conn, ledger_id, destination):
    row = get_ledger(conn, ledger_id)
    ensure_editable(conn, row)
    ensure_open_date(conn, row["tx_date"])
    destination = date_value(destination, "새 날짜")
    ensure_open_date(conn, destination)
    payment = linked_payment(conn, ledger_id)
    if payment:
        ensure_payment_fits(conn, payment, row["amount"], credit=payment["amount"])
        conn.execute("UPDATE payment SET paid_on = ? WHERE id = ?", (destination, payment["id"]))
    conn.execute("UPDATE ledger SET tx_date = ? WHERE id = ?", (destination, ledger_id))


@writes
def delete_ledger(conn, ledger_id):
    row = get_ledger(conn, ledger_id)
    ensure_editable(conn, row)
    conn.execute("""
        UPDATE ledger SET status = '삭제', deleted_at = ? WHERE id = ?
    """, (db.now().isoformat(timespec="seconds"), ledger_id))


@writes
def restore_ledger(conn, ledger_id):
    row = get_ledger(conn, ledger_id)
    if row["status"] != "삭제":
        raise RuleError("삭제된 내역만 복원할 수 있습니다.")
    ensure_open_date(conn, row["tx_date"])
    ensure_payment_fits(conn, linked_payment(conn, ledger_id), row["amount"])
    conn.execute("UPDATE ledger SET status = '미결산', deleted_at = NULL WHERE id = ?", (ledger_id,))


def ledger_rows(conn, start=None, end=None, *, direction="", status="", household_id=None,
                account_id=None, worker=""):
    choice(direction, "수입/지출", ("", *DIRECTIONS))
    choice(status, "조회 구분", ("", "미결산", "결산", "삭제"))
    start = date_value(start, "시작일", optional=True)
    end = date_value(end, "마지막 날", optional=True)
    if start and end and start > end:
        raise RuleError("마지막 날은 시작일과 같거나 이후여야 합니다.")
    if account_id:
        account_id = record_id(account_id, "계정과목")
    else:
        account_id = None
    worker = clean(worker, "작업자", limit=60)
    return conn.execute("""
        SELECT l.*, h.chukwon_no, a.name AS account_name, a.receipt_eligible,
            root.name || ' › ' || parent.name || ' › ' || a.name AS account_path,
            p.registration_id AS linked_registration_id,
            EXISTS(SELECT 1 FROM receipt_item i JOIN receipt r ON r.id = i.receipt_id
                   WHERE i.ledger_id = l.id AND r.voided_at IS NULL) AS has_receipt
        FROM ledger l JOIN account a ON a.id = l.account_id
        LEFT JOIN account parent ON parent.id = a.parent_id
        LEFT JOIN account root ON root.id = parent.parent_id
        LEFT JOIN household h ON h.id = l.household_id
        LEFT JOIN payment p ON p.ledger_id = l.id
        WHERE (? IS NULL OR l.tx_date >= ?) AND (? IS NULL OR l.tx_date <= ?)
            AND (? = '' OR l.direction = ?) AND (? IS NULL OR l.household_id = ?)
            AND ((? = '' AND l.status <> '삭제') OR l.status = ?)
            AND (? IS NULL OR ? IN (a.id, parent.id, root.id))
            AND (? = '' OR l.worker = ?)
        ORDER BY l.tx_date DESC, l.id DESC
    """, (start, start, end, end, direction, direction, household_id, household_id,
          status, status, account_id, account_id, worker, worker)).fetchall()


def totals(rows):
    income = sum(row["amount"] for row in rows if row["direction"] == "수입")
    expense = sum(row["amount"] for row in rows if row["direction"] == "지출")
    return {"income": income, "expense": expense, "net": income - expense, "count": len(rows)}


def period_bounds(period, start, end=None):
    start = date_value(start, "기준일")
    day = date.fromisoformat(start)
    if period == "일":
        return start, start
    if period == "월":
        last_day = calendar.monthrange(day.year, day.month)[1]
        return day.replace(day=1).isoformat(), day.replace(day=last_day).isoformat()
    if period == "년":
        return date(day.year, 1, 1).isoformat(), date(day.year, 12, 31).isoformat()
    if period == "기간":
        end = date_value(end, "마지막 날")
        if end < start:
            raise RuleError("마지막 날은 시작일과 같거나 이후여야 합니다.")
        return start, end
    raise RuleError("일, 월, 년, 기간 중 하나를 골라 주세요.")


@writes
def close_day(conn, close_date, worker="종무실"):
    close_date = date_value(close_date, "결산일")
    ensure_open_date(conn, close_date)
    worker = clean(worker, "작업자", required=True, limit=60)
    aggregate = totals(ledger_rows(conn, close_date, close_date, status="미결산"))
    if not aggregate["count"]:
        raise RuleError("결산할 미결산 내역이 없습니다.")
    conn.execute("""
        INSERT INTO daily_close (close_date, income, expense, net, count, closed_at, worker)
        VALUES (?, ?, ?, ?, ?, ?, ?)
    """, (close_date, aggregate["income"], aggregate["expense"], aggregate["net"],
          aggregate["count"], db.now().isoformat(timespec="seconds"), worker))
    conn.execute("""
        UPDATE ledger SET status = '결산', closed_on = ?
        WHERE tx_date = ? AND status = '미결산'
    """, (close_date, close_date))
    return aggregate


def receipt_donor_identity(household, donor_name=None, donor_addr=None, donor_birth=None):
    donor_name = clean(donor_name or household["head_name"], "기부자 성명", required=True, limit=60)
    if donor_addr is None:
        donor_addr = ""
        if not household["addr_unknown"]:
            donor_addr = f'{household["road_addr"]} {household["addr_detail"]}'.strip()
    donor_addr = clean(donor_addr, "기부자 주소", limit=400)
    return donor_name, donor_addr, masked_donor_id(donor_birth)


def selected_receipt_donations(conn, household_id, year, ledger_ids):
    requested = selected_ids(ledger_ids, "기부 내역")
    if not requested:
        raise RuleError("기부 내역을 하나 이상 골라 주세요.")
    income = {row["id"]: row for row in receipt_income_rows(conn, household_id, year)}
    selected = []
    for ledger_id in requested:
        row = income.get(ledger_id)
        if row is None:
            get_ledger(conn, ledger_id)
        error = receipt_eligibility_error(row)
        if error:
            raise RuleError(error)
        selected.append(row)
    return selected


@writes
def issue_receipt(conn, household_id, year, ledger_ids, *, issued_on=None,
                  donor_name=None, donor_birth=None, donor_addr=None, donor_confirmed=False,
                  donor_review="", user_id=None):
    household = get_household(conn, household_id)
    year = number(year, "기부 연도", 1900, 9999)
    issued_on = date_value(issued_on or db.today(), "발급일")
    issue_year = int(issued_on[:4])
    donor_name, donor_addr, donor_birth = receipt_donor_identity(household, donor_name, donor_addr, donor_birth)
    selected = selected_receipt_donations(conn, household_id, year, ledger_ids)
    mismatches = receipt_donor_mismatches(selected, donor_name)
    if (mismatches or donor_confirmed or donor_review) and not (
        donor_confirmed and re.fullmatch(r"[0-9a-f]{64}", donor_review)
        and hmac.compare_digest(donor_review, receipt_review_token(conn, household_id, year,
                                                                 selected, donor_name, donor_addr, donor_birth, user_id))
    ):
        details = ", ".join(
            f'{row["tx_date"]} {row["account_name"]} (거래 {row["id"]}번, {receipt_payer_label(row)})'
            for row in mismatches or selected
        )
        message = ("납부자와 기부자가 다른 내역을 확인해 주세요." if mismatches
                   else "선택한 기부 내역과 기부자 정보를 다시 확인해 주세요.")
        raise RuleError(f"{message} {details}")
    items = [(row["id"], row["amount"], row["tx_date"], row["account_name"]) for row in selected]
    sequence = conn.execute("""
        SELECT COALESCE(MAX(CAST(SUBSTR(receipt_no, 6) AS INTEGER)), 0) + 1
        FROM receipt WHERE receipt_no LIKE ?
    """, (f"{issue_year:04d}-%",)).fetchone()[0]
    receipt_id = conn.execute("""
        INSERT INTO receipt (receipt_no, household_id, donor_name, donor_birth, donor_addr,
            issued_on, year, total) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
    """, (f"{issue_year:04d}-{sequence:04d}", household_id, donor_name,
          donor_birth, donor_addr, issued_on, year,
          sum(item[1] for item in items))).lastrowid
    conn.executemany("""
        INSERT INTO receipt_item (receipt_id, ledger_id, amount, tx_date, account_name)
        VALUES (?, ?, ?, ?, ?)
    """, [(receipt_id, *item) for item in items])
    return receipt_id


def eligible_donations(conn, household_id, year):
    return [row for row in receipt_income_rows(conn, household_id, year) if not receipt_eligibility_error(row)]


def receipt_income_rows(conn, household_id, year):
    year = number(year, "기부 연도", 1900, 9999)
    return ledger_rows(conn, f"{year}-01-01", f"{year}-12-31", direction="수입", household_id=household_id)


def receipt_eligibility_error(row):
    if row is None or not row["receipt_eligible"]:
        return "선택한 내역 중 발급 대상 축원·연도의 유효한 수입이 아닌 항목이 있습니다."
    if row["has_receipt"]:
        return "이미 영수증에 포함된 내역은 다시 발급할 수 없습니다."
    return ""


def receipt_donor_mismatches(rows, donor_name):
    return [row for row in rows if row["payer_defaulted"]
            or row["payer_name"].strip() not in ("", donor_name.strip())]


def receipt_payer_note(row):
    if row["payer_defaulted"] == 2:
        return "입금자 확인 필요(이전 버전 자료)"
    if row["payer_defaulted"] == 1:
        return "입금자 미입력(대주 기본값)"
    return ""


def receipt_payer_label(row):
    return " · ".join(filter(None, (row["payer_name"], receipt_payer_note(row))))


def masked_donor_id(value):
    value = str(value or MASKED_DONOR_ID).strip() or MASKED_DONOR_ID
    if not re.fullmatch(r"(?:[0-9]{6}|[*]{6})-[*]{7}", value):
        raise RuleError("기부자 식별번호는 뒷자리를 가린 형식으로 입력해 주세요.")
    return value


def receipt_review_token(conn, household_id, year, rows, donor_name, donor_addr, donor_id, user_id):
    keys = ("id", "tx_date", "amount", "payer_name", "payer_defaulted", "account_id")
    reviewed = [[row[key] for key in keys] for row in sorted(rows, key=lambda row: row["id"])]
    return db.signed_review(conn, "receipt", [household_id, year, reviewed, donor_name.strip(),
                                               donor_addr.strip(), donor_id, user_id])


def household_flag_token(conn, household, user_id):
    keys = ("id", "sms_ok", "addr_unknown", "mobile", "phone", "zipcode", "road_addr", "addr_detail")
    return db.signed_review(conn, "household.flags", [*[household[key] for key in keys], user_id])


RECEIPT_SORTS = {
    "date": "r.issued_on DESC",
    "no": "SUBSTR(r.receipt_no, 1, 4) DESC, CAST(SUBSTR(r.receipt_no, 6) AS INTEGER) DESC",
    "amount": "r.total DESC",
}


def receipts(conn, household_id=None, *, sort="date"):
    order = RECEIPT_SORTS[choice(sort, "발급내역 정렬", RECEIPT_SORTS)]
    return conn.execute(f"""
        SELECT r.*, h.chukwon_no FROM receipt r JOIN household h ON h.id = r.household_id
        WHERE ? IS NULL OR r.household_id = ? ORDER BY {order}, r.id DESC
    """, (household_id, household_id)).fetchall()


DONOR_ID_MISMATCH = "기부자 식별번호가 서로 다른 발급 내역은 한 명세서에 합칠 수 없습니다."
DONOR_ID_UNKNOWN = (
    "식별번호가 없는 발급 내역이 있어 같은 기부자인지 확인할 수 없습니다. "
    "발급 내역에서 기부자 정보를 정정한 뒤 다시 선택해 주세요."
)


class DonorIdentifierChoice(RuleError):
    def __init__(self, message, identifiers):
        super().__init__(message)
        self.identifiers = sorted(identifiers)


def statement_identifier(value):
    value = (value or "").strip()
    if value in ("", MASKED_DONOR_ID):
        return ""
    return masked_donor_id(value)


def donor_statement(conn, *, ids=(), household_id=None, year=None, donor=None, birth=None):
    if ids:
        if len(ids) > 500:
            raise RuleError("명세서에는 한 번에 500건까지 선택할 수 있습니다.")
        params = tuple(dict.fromkeys(record_id(value, "발급 내역") for value in ids))
        condition = f"r.id IN ({', '.join('?' for _ in params)})"
    else:
        params = (record_id(household_id, "축원"), number(year, "기부 연도", 1900, 9999),
                  clean(donor, "기부자 성명", required=True, limit=60))
        condition = "r.household_id = ? AND r.year = ? AND r.donor_name = ?"
    rows = conn.execute(f"""
        SELECT r.*, h.chukwon_no,
               (SELECT MIN(tx_date) FROM receipt_item WHERE receipt_id = r.id) AS from_date,
               (SELECT MAX(tx_date) FROM receipt_item WHERE receipt_id = r.id) AS to_date
        FROM receipt r JOIN household h ON h.id = r.household_id
        WHERE {condition} ORDER BY r.issued_on DESC, r.id DESC
    """, params).fetchall()
    if not ids and birth is not None:
        selected = statement_identifier(birth)
        rows = [row for row in rows if statement_identifier(row["donor_birth"]) == selected]
    if (ids and len(rows) != len(params)) or not rows:
        raise RuleError("명세서에 표시할 발급 내역을 선택해 주세요.")
    if len({(row["household_id"], row["year"], row["donor_name"]) for row in rows}) != 1:
        raise RuleError("같은 축원, 기부자 및 기부 연도의 발급 내역만 선택해 주세요.")
    identifiers = {statement_identifier(row["donor_birth"]) for row in rows}
    if len(identifiers) > 1:
        message = DONOR_ID_MISMATCH if len(identifiers - {""}) > 1 else DONOR_ID_UNKNOWN
        if not ids and birth is None:
            raise DonorIdentifierChoice(message, identifiers - {""})
        raise RuleError(message)
    return rows


def get_receipt(conn, receipt_id):
    row = conn.execute("SELECT * FROM receipt WHERE id = ?", (receipt_id,)).fetchone()
    if row is None:
        raise NotFound("기부금영수증을 찾을 수 없습니다.")
    return row


def receipt_items(conn, receipt_id):
    return conn.execute("""
        SELECT * FROM receipt_item WHERE receipt_id = ? ORDER BY tx_date, ledger_id
    """, (receipt_id,)).fetchall()


@writes
def void_receipt(conn, receipt_id, reason):
    receipt = get_receipt(conn, receipt_id)
    if receipt["voided_at"]:
        raise RuleError("이미 취소된 영수증입니다.")
    reason = clean(reason, "취소 사유", required=True, limit=200)
    conn.execute("UPDATE receipt SET voided_at = ?, void_reason = ? WHERE id = ?",
                 (db.now().isoformat(timespec="seconds"), reason, receipt_id))


def korean_amount(amount):
    """원 단위 정수 표기에 일십·일백·일천을 쓰고 만 이상 단위 사이는 띄우지 않는다."""
    if not 0 <= amount < 10 ** 20:
        raise ValueError("한글로 표시할 수 있는 금액 범위를 벗어났습니다.")
    if amount == 0:
        return "영"
    digits_ko = "영일이삼사오육칠팔구"
    groups = []
    for group_unit in ("", "만", "억", "조", "경"):
        amount, group = divmod(amount, 10000)
        if group:
            parts = []
            for place, unit in ((1000, "천"), (100, "백"), (10, "십"), (1, "")):
                digit, group = divmod(group, place)
                if digit:
                    parts.append(digits_ko[digit] + unit)
            groups.append("".join(parts) + group_unit)
    return "".join(reversed(groups))


def modum_groups(conn):
    return conn.execute("""
        SELECT g.id, g.name, g.filter_json != '' AS has_filter, COUNT(h.id) AS count,
               COUNT(CASE WHEN h.addr_unknown = 0 AND trim(h.road_addr) != '' THEN h.id END) AS mailing_count
        FROM modum g LEFT JOIN household_modum m ON m.modum_id = g.id
        LEFT JOIN household h ON h.id = m.household_id GROUP BY g.id ORDER BY g.id
    """).fetchall()


def get_modum(conn, group_id):
    group_id = record_id(group_id, "모듬")
    group = conn.execute("SELECT * FROM modum WHERE id = ?", (group_id,)).fetchone()
    if group is None:
        raise NotFound("모듬을 찾을 수 없습니다.")
    return group


@writes
def save_modum(conn, name, group_id=None, original_name=None):
    name = clean(name, "모듬명", required=True, limit=60)
    if group_id is not None:
        group = get_modum(conn, group_id)
        if original_name != group["name"]:
            raise RuleError("모듬명이 바뀌었습니다. 다시 열어 확인해 주세요.")
        if name == original_name:
            raise RuleError("현재 이름과 다른 모듬명을 입력해 주세요.")
    if conn.execute("SELECT 1 FROM modum WHERE name = ?", (name,)).fetchone():
        raise RuleError("이미 사용 중인 모듬명입니다.")
    if group_id is None:
        return conn.execute("INSERT INTO modum (name) VALUES (?)", (name,)).lastrowid
    conn.execute("UPDATE modum SET name = ? WHERE id = ?", (name, group_id))
    return group_id


def modum_filter_values(data):
    return {
        "q": clean(data.get("q"), "검색어"),
        "kind": choice(data.get("kind", ""), "신도 구분", ("", *HOUSEHOLD_KINDS)),
        "address": choice(data.get("address", ""), "주소 조건", ("", "known", "unknown")),
        "membership": choice(data.get("membership", ""), "소속 조건", ("", "grouped", "ungrouped")),
    }


def saved_modum_filters(conn, group_id):
    raw = get_modum(conn, group_id)["filter_json"]
    if not raw:
        raise RuleError("이 모듬에 저장된 검색 조건이 없습니다.")
    try:
        return modum_filter_values(json.loads(raw))
    except (ValueError, AttributeError) as exc:
        raise RuleError("저장된 검색 조건을 다시 설정해 주세요.") from exc


@writes
def save_modum_filters(conn, group_id, criteria):
    group = get_modum(conn, group_id)
    criteria = modum_filter_values(criteria)
    if not any(criteria.values()):
        raise RuleError("저장할 검색 조건을 하나 이상 선택해 주세요.")
    conn.execute("UPDATE modum SET filter_json = ? WHERE id = ?",
                 (json.dumps(criteria, ensure_ascii=False), group["id"]))
    return group["id"]


def modum_household_ids(conn, group_id):
    group_id = get_modum(conn, group_id)["id"]
    return {row[0] for row in conn.execute(
        "SELECT household_id FROM household_modum WHERE modum_id = ?", (group_id,)
    )}


def modum_search(conn, filters, group_id=""):
    scope = modum_household_ids(conn, group_id) if group_id else None
    rows = search_households(conn, filters["q"], partial=True, kind=filters["kind"])
    if scope is not None:
        rows = [row for row in rows if row["id"] in scope]
    membership = filters["membership"]
    if membership:
        grouped = {row[0] for row in conn.execute("SELECT DISTINCT household_id FROM household_modum")}
        rows = [row for row in rows if (row["id"] in grouped) == (membership == "grouped")]
    address_mode = filters["address"]
    if address_mode:
        rows = [row for row in rows
                if (not row["addr_unknown"] and bool(row["road_addr"].strip())) == (address_mode == "known")]
    return rows


def selected_households(conn, values):
    ids = selected_ids(values, "축원")
    if not ids:
        raise RuleError("축원을 하나 이상 골라 주세요.")
    return [get_household(conn, household_id) for household_id in ids]


def plan_modum_members(conn, group_id, household_ids, action, *, filters=None, source_group=""):
    choice(action, "모듬 작업", ("add", "add-matching", "remove", "clear"))
    existing = modum_household_ids(conn, group_id)
    if action == "clear":
        chosen = existing
    elif action == "add-matching":
        if filters is None:
            raise RuleError("검색 조건을 확인해 주세요.")
        chosen = {row["id"] for row in modum_search(conn, filters, source_group)}
        if not chosen:
            raise RuleError("검색 결과에 해당하는 축원이 없습니다.")
    else:
        chosen = {row["id"] for row in selected_households(conn, household_ids)}
    changed = chosen - existing if action in ("add", "add-matching") else chosen & existing
    return existing, chosen, changed


@writes
def set_modum_members(conn, group_id, household_ids, action, *, filters=None, source_group=""):
    _, _, changed = plan_modum_members(conn, group_id, household_ids, action, filters=filters, source_group=source_group)
    if action in ("add", "add-matching"):
        conn.executemany("INSERT INTO household_modum (modum_id, household_id) VALUES (?, ?)",
                         [(group_id, household_id) for household_id in sorted(changed)])
    elif action == "clear":
        conn.execute("DELETE FROM household_modum WHERE modum_id = ?", (group_id,))
    else:
        conn.executemany("DELETE FROM household_modum WHERE modum_id = ? AND household_id = ?",
                         [(group_id, household_id) for household_id in sorted(changed)])
    return len(changed)


def active_registrations(conn, event_id=None):
    return [row for row in registrations(conn, event_id=event_id) if row["status"] == "접수"]


def print_households(conn, scope, *, modum_id="", event_id=None, household_ids=(), numbers=""):
    choice(scope, "인쇄 대상", ("all", "modum", "event", "selected"))
    if scope == "selected" and household_ids:
        return sorted(selected_households(conn, household_ids), key=lambda row: row["chukwon_no"])
    households = search_households(conn)
    if scope == "selected":
        wanted = {record_id(token, "축원번호") for token in selection_tokens(numbers)}
        if not wanted:
            raise RuleError("인쇄할 축원번호를 하나 이상 입력해 주세요.")
        selected = [row for row in households if int(row["chukwon_no"]) in wanted]
        if len(selected) != len(wanted):
            raise NotFound("선택한 축원번호 중 찾을 수 없는 번호가 있습니다.")
        return selected
    if scope == "modum":
        allowed = modum_household_ids(conn, modum_id)
    elif scope == "event":
        allowed = {row["household_id"] for row in active_registrations(conn, event_id)}
    else:
        return households
    return [row for row in households if row["id"] in allowed]


def birthday_bound(value, label):
    if not value:
        return None
    message = f"{label}을(를) 월-일 형식으로 입력해 주세요."
    if not re.fullmatch(r"[0-9]{2}-[0-9]{2}", value):
        raise RuleError(message)
    try:
        date.fromisoformat(f"2000-{value}")
    except ValueError as exc:
        raise RuleError(message) from exc
    return value


def birthdays(conn, *, start="", end="", min_age="", max_age="", kind="", year=None):
    start, end = birthday_bound(start, "시작 월일"), birthday_bound(end, "끝 월일")
    min_age = number(min_age, "최소 나이", 1, 150, optional=True)
    max_age = number(max_age, "최대 나이", 1, 150, optional=True)
    if min_age and max_age and min_age > max_age:
        raise RuleError("최대 나이를 최소 나이 이상으로 입력해 주세요.")
    choice(kind, "신도 구분", ("", *HOUSEHOLD_KINDS))
    # Needs confirmation: 세는 나이. 음력 월일은 양력 범위 검색에서 변환하지 않는다.
    year = year if year is not None else db.today().year
    return conn.execute("""
        SELECT m.*, h.chukwon_no, h.kind,
            CASE WHEN m.birth_y <= :year THEN :year - m.birth_y + 1 END AS age
        FROM member m JOIN household h ON h.id = m.household_id
        WHERE m.birth_m IS NOT NULL AND m.birth_d IS NOT NULL
            AND (:kind = '' OR h.kind = :kind)
            AND ((:start IS NULL AND :end IS NULL) OR m.calendar = '양')
            AND CASE WHEN :start > :end THEN
                printf('%02d-%02d', m.birth_m, m.birth_d) >= :start
                OR printf('%02d-%02d', m.birth_m, m.birth_d) <= :end
            ELSE printf('%02d-%02d', m.birth_m, m.birth_d) BETWEEN
                COALESCE(:start, '01-01') AND COALESCE(:end, '12-31') END
            AND (:min_age IS NULL OR age >= :min_age) AND (:max_age IS NULL OR age <= :max_age)
        ORDER BY m.birth_m, m.birth_d, h.chukwon_no, m.ord, m.id
    """, {"start": start, "end": end, "min_age": min_age, "max_age": max_age, "kind": kind, "year": year}).fetchall()


def sms_eligible(row):
    return row["sms_ok"] and not row["flags_review"] and bool(row["mobile"].strip())


def sms_recipients(conn, household_ids=(), modum_id=""):
    if modum_id:
        household_ids = sorted(modum_household_ids(conn, modum_id))
        if not household_ids:
            return []
    households = selected_households(conn, household_ids)
    return [
        {"name": row["head_name"], "number": row["mobile"], "chukwon_no": row["chukwon_no"]}
        for row in households if sms_eligible(row)
    ]


@writes
def archive_sms(conn, body, household_ids=(), modum_id=""):
    body = clean(body, "본문", required=True, limit=2000)
    recipients = sms_recipients(conn, household_ids, modum_id)
    if not recipients:
        raise RuleError("휴대전화와 문자 수신 동의가 있는 대상이 없습니다.")
    stamp = db.now().isoformat(timespec="seconds")
    conn.executemany("""
        INSERT INTO sms_outbox (created_at, recipients_json, body, kind, status)
        VALUES (?, ?, ?, 'SMS', ?)
    """, [(stamp, json.dumps([recipient], ensure_ascii=False), body, SMS_ARCHIVED) for recipient in recipients])
    return len(recipients)


def sms_outbox(conn):
    return [(row, json.loads(row["recipients_json"])) for row in conn.execute(
        "SELECT * FROM sms_outbox ORDER BY id DESC"
    )]


def schedule_month(month):
    if not re.fullmatch(r"[0-9]{4}-[0-9]{2}", month):
        raise RuleError("조회할 달을 확인해 주세요.")
    return date.fromisoformat(date_value(f"{month}-01", "조회할 달"))


def schedules(conn, start, end):
    return conn.execute("""
        SELECT * FROM schedule WHERE date BETWEEN ? AND ? ORDER BY date, start_time, id
    """, (start, end)).fetchall()


def get_schedule(conn, schedule_id):
    row = conn.execute("SELECT * FROM schedule WHERE id = ?", (schedule_id,)).fetchone()
    if row is None:
        raise NotFound("일정을 찾을 수 없습니다.")
    return row


@writes
def save_schedule(conn, schedule_id=None, **fields):
    linked = get_schedule(conn, schedule_id) if schedule_id is not None else None
    if linked is not None and linked["memorial_plan_id"] is None:
        linked = None
    day = date_value(fields.get("date"), "일정")
    start_time = clean(fields.get("start_time"), "시간", limit=5)
    if start_time and not re.fullmatch(r"(?:[01][0-9]|2[0-3]):[0-5][0-9]", start_time):
        raise RuleError("시간은 00:00~23:59 범위로 입력해 주세요.")
    title = clean(fields.get("title"), "제목", required=True, limit=200)
    if linked is not None:
        # Round 10 contract: a 49재 plan owns the date, category and title of its linked rows.
        if (day, fields.get("category"), title) != (linked["date"], linked["category"], linked["title"]):
            raise RuleError(MEMORIAL_SCHEDULE_LOCKED)
        category = linked["category"]
    else:
        category = choice(fields.get("category"), "일정 구분", SCHEDULE_KINDS)
    content = clean(fields.get("content"), "메모", limit=2000)
    values = (day, start_time, category, title, content)
    if schedule_id is None:
        return conn.execute("""
            INSERT INTO schedule (date, start_time, category, title, content) VALUES (?, ?, ?, ?, ?)
        """, values).lastrowid
    get_schedule(conn, schedule_id)
    conn.execute("""
        UPDATE schedule SET date = ?, start_time = ?, category = ?, title = ?, content = ? WHERE id = ?
    """, (*values, schedule_id))
    return schedule_id


@writes
def delete_schedule(conn, schedule_id):
    row = get_schedule(conn, schedule_id)
    if row["memorial_plan_id"] is not None:
        raise RuleError(MEMORIAL_SCHEDULE_LOCKED)
    conn.execute("DELETE FROM schedule WHERE id = ?", (schedule_id,))
    return row["date"]


def dashboard(conn, day=None):
    day = date_value(day or db.today(), "날짜")
    month, month_day = map(int, day.split("-")[1:])
    birthdays = conn.execute("""
        SELECT m.name, h.id AS household_id, h.chukwon_no
        FROM member m JOIN household h ON h.id = m.household_id
        WHERE m.calendar = '양' AND m.birth_m = ? AND m.birth_d = ?
        ORDER BY m.name, m.id
    """, (month, month_day)).fetchall()
    outstanding = sum(row["outstanding"] for row in registrations(conn) if row["status"] == "접수")
    return {"schedules": schedules(conn, day, day), "birthdays": birthdays, "outstanding": outstanding,
            **totals(ledger_rows(conn, day, day))}
