"""Occurrences shown by the office calendar and its outbox handoffs."""

from collections import defaultdict
from dataclasses import dataclass
from datetime import date
from functools import lru_cache

from . import services as svc

try:
    from korean_lunar_calendar import KoreanLunarCalendar
except ModuleNotFoundError as exc:
    if exc.name != "korean_lunar_calendar":
        raise
    KoreanLunarCalendar = None


@dataclass(frozen=True)
class LunarDay:
    month: int
    day: int
    intercalary: bool
    day_name: str


@lru_cache(maxsize=4096)
def lunar_day(day):
    """Convert a supported solar date to its Korean lunar date and 일진."""
    if KoreanLunarCalendar is None:
        return None
    converter = KoreanLunarCalendar()
    if not converter.setSolarDate(day.year, day.month, day.day):
        return None
    day_name = converter.getGapJaString().split()[2]
    return LunarDay(converter.lunarMonth, converter.lunarDay, converter.isIntercalation, day_name)


def date_range(start, end):
    first = date.fromisoformat(svc.date_value(start, "시작일"))
    last = date.fromisoformat(svc.date_value(end, "종료일"))
    if not 0 <= (last - first).days <= 365:
        raise svc.RuleError("조회 기간은 시작일부터 366일 이내로 설정해 주세요.")
    return first, last


def week_bounds(day):
    sunday = day.toordinal() - (day.weekday() + 1) % 7
    first = date.fromordinal(max(sunday, date.min.toordinal()))
    last = date.fromordinal(min(sunday + 6, date.max.toordinal()))
    return first.isoformat(), last.isoformat()


def dated_birthdays(conn, start, end):
    """Return occurrences with member IDs and actual solar ISO dates."""
    first, last = date_range(start, end)
    by_birthday = defaultdict(list)
    for ordinal in range(first.toordinal(), last.toordinal() + 1):
        day = date.fromordinal(ordinal)
        by_birthday["양", day.month, day.day].append(day)
        lunar = lunar_day(day)
        # The member record stores the lunar month and day without a leap-month flag.
        if lunar is not None and not lunar.intercalary:
            by_birthday["음", lunar.month, lunar.day].append(day)

    members = conn.execute("""
        SELECT m.id, m.household_id, m.name, m.mobile, m.calendar, m.birth_m, m.birth_d,
               head.name AS head_name, h.chukwon_no
        FROM member m JOIN household h ON h.id = m.household_id
        LEFT JOIN member head ON head.id = h.head_member_id
        WHERE m.birth_m IS NOT NULL AND m.birth_d IS NOT NULL
        ORDER BY h.chukwon_no, m.ord, m.id
    """)
    results = [
        {**dict(member), "date": day.isoformat()}
        for member in members
        for day in by_birthday.get((member["calendar"], member["birth_m"], member["birth_d"]), ())
    ]
    return sorted(results, key=lambda row: row["date"])


def event_expiries(conn, start, end):
    first, last = date_range(start, end)
    return conn.execute("""
        SELECT r.id, r.event_id, r.household_id, r.reg_no, head.name AS head_name, e.name AS event_name,
               COALESCE(r.term_end, e.end_on) AS expiry
        FROM registration r JOIN event e ON e.id = r.event_id
        JOIN household h ON h.id = r.household_id
        LEFT JOIN member head ON head.id = h.head_member_id
        WHERE r.status = '접수' AND COALESCE(r.term_end, e.end_on) BETWEEN ? AND ?
          AND NOT EXISTS (
              SELECT 1 FROM registration newer WHERE newer.renewed_from_id = r.id AND newer.status = '접수'
          )
        ORDER BY expiry, e.id, r.reg_no, r.id
    """, (first.isoformat(), last.isoformat())).fetchall()
