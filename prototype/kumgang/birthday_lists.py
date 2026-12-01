"""Shared birthday search and annual greeting-scope filters."""

from datetime import date
import re

from . import db, services as svc
from .calendar_entries import date_range, dated_birthdays


BASIS = (("recorded", "저장된 생일 월일"), ("calendar", "달력의 실제 생일"))
PEOPLE = (("", "대주와 가족"), ("head", "대주"), ("family", "대주 외 가족"))
ADDRESSES = (("", "전체 주소"), ("mailable", "우편 발송 가능"), ("review", "주소 확인 필요"))
SORTS = (("birthday", "생일"), ("name", "이름"), ("number", "축원번호"))
DIRECTIONS = (("asc", "오름차순"), ("desc", "내림차순"))
LETTER_BODY_LIMIT = 2000
LABELS = {
    "start": "양력 시작 월일", "end": "양력 끝 월일", "min_age": "최소 나이", "max_age": "최대 나이",
    "kind": "신도 구분", "basis": "생일 기준", "year": "기준 연도", "people": "대상 범위",
    "address": "주소 조건", "sort": "정렬 기준", "direction": "정렬 순서", "whole_year": "전체 기간",
}
OPTION_LABELS = {
    "basis": dict(BASIS), "people": dict(PEOPLE), "address": dict(ADDRESSES), "sort": dict(SORTS),
    "direction": dict(DIRECTIONS), "whole_year": {"1": "예"},
}


def literal_letter_body(value):
    text = value.replace("\r\n", "\n").replace("\r", "\n")
    if len(text) > LETTER_BODY_LIMIT:
        raise svc.RuleError(f"편지 본문은 {LETTER_BODY_LIMIT:,}자까지 입력할 수 있습니다.")
    if re.search(r"[\x00-\x08\x0b-\x1f\x7f]", text):
        raise svc.RuleError("편지 본문에서 사용할 수 없는 문자를 지워 주세요.")
    return text if text.strip() else ""


def search_scope(params):
    scope = {key: str(params[key]) for key in LABELS if params.get(key) not in (None, "")}
    svc.birthday_bound(scope.get("start"), LABELS["start"])
    svc.birthday_bound(scope.get("end"), LABELS["end"])
    first = svc.number(scope.get("min_age"), LABELS["min_age"], 1, 150, optional=True)
    last = svc.number(scope.get("max_age"), LABELS["max_age"], 1, 150, optional=True)
    if first is not None and last is not None and first > last:
        raise svc.RuleError("최대 나이를 최소 나이 이상으로 입력해 주세요.")
    svc.number(scope.get("year"), LABELS["year"], 1900, 9999, optional=True)
    if "kind" in scope:
        svc.choice(scope["kind"], LABELS["kind"], svc.HOUSEHOLD_KINDS)
    for key, choices in OPTION_LABELS.items():
        if key in scope:
            svc.choice(scope[key], LABELS[key], tuple(choices))
    if "start_on" in params or "end_on" in params:
        start_on, end_on = date_range(params.get("start_on"), params.get("end_on"))
        scope.update(start_on=start_on.isoformat(), end_on=end_on.isoformat())
    return scope


def display_filter(key, value):
    return OPTION_LABELS.get(key, {}).get(value, value)


def dated_scope(scope):
    return "start_on" in scope or scope.get("basis") == "calendar"


def annual_dates(year, start, end):
    last_year = year + 1 if start > end else year
    if last_year > 9999:
        raise svc.RuleError("연도가 넘어가는 생일 범위를 확인해 주세요.")

    def boundary(value, target_year, *, starting):
        month, day = map(int, value.split("-"))
        try:
            return date(target_year, month, day)
        except ValueError:
            # The only validated month/day that can disappear is February 29.
            return date(target_year, 3, 1) if starting else date(target_year, 2, 28)

    return boundary(start, year, starting=True), boundary(end, last_year, starting=False)


def recorded_date(member, year):
    month, day = member["birth_m"], member["birth_d"]
    month_day = f"{month:02d}-{day:02d}"
    if member["calendar"] != "양":
        return f"음력 {month_day}"
    try:
        return date(year, month, day).isoformat()
    except ValueError:
        return month_day


def occurrence_key(member, dated):
    return f'{member["id"]}:{member["birthday_date"]}' if dated else str(member["id"])


def find(conn, params, *, month=None):
    scope = search_scope(params)
    year = int(scope.get("year", db.today().year))
    base = {key: scope[key] for key in ("min_age", "max_age", "kind") if key in scope}
    dated = dated_scope(scope)
    if dated:
        if "start_on" in scope:
            first, last = date_range(scope["start_on"], scope["end_on"])
        else:
            first, last = annual_dates(year, scope.get("start", "01-01"), scope.get("end", "12-31"))
        if first > last:
            return []
        matches = dated_birthdays(conn, first.isoformat(), last.isoformat())
        profiles = {
            (target_year, row["id"]): row
            for target_year in {first.year, last.year}
            for row in svc.birthdays(conn, **base, year=target_year)
        }
        rows = [
            {**dict(profiles[(int(match["date"][:4]), match["id"])]), "birthday_date": match["date"]}
            for match in matches if (int(match["date"][:4]), match["id"]) in profiles
        ]
    else:
        bounds = {key: scope[key] for key in ("start", "end") if key in scope}
        crosses_year = (
            "year" in scope and "start" in bounds and "end" in bounds and bounds["start"] > bounds["end"]
        )
        segments = [(year, bounds)]
        if crosses_year:
            if year == 9999:
                raise svc.RuleError("연도가 넘어가는 생일 범위를 확인해 주세요.")
            segments = [(year, {"start": bounds["start"], "end": "12-31"}),
                        (year + 1, {"start": "01-01", "end": bounds["end"]})]
        rows = [
            {**dict(member), "birthday_date": recorded_date(member, target_year), "birthday_year": target_year}
            for target_year, segment in segments
            for member in svc.birthdays(conn, **base, **segment, year=target_year)
            if bounds or scope.get("whole_year") or month is None or member["birth_m"] == month
        ]

    people, addresses = scope.get("people"), scope.get("address")
    if people or addresses:
        households = {row["id"]: row for row in conn.execute("""
            SELECT id, head_member_id, road_addr, addr_unknown, flags_review FROM household
        """)}
        filtered = []
        for row in rows:
            household = households.get(row["household_id"])
            if household is None:
                continue
            is_head = row["id"] == household["head_member_id"]
            if people and is_head != (people == "head"):
                continue
            can_mail = bool(household["road_addr"] and not household["addr_unknown"] and not household["flags_review"])
            if addresses and can_mail != (addresses == "mailable"):
                continue
            filtered.append(row)
        rows = filtered

    by_birthday = ((lambda row: row["birthday_date"]) if dated
                   else (lambda row: (row["birthday_year"], row["birth_m"], row["birth_d"])))
    ordering = {
        "birthday": by_birthday,
        "name": lambda row: row["name"].casefold(),
        "number": lambda row: row["chukwon_no"],
    }
    sort = ordering[scope.get("sort", "birthday")]
    return sorted(rows, key=sort, reverse=scope.get("direction") == "desc")
