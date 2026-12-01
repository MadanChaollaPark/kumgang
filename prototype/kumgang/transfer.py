"""로컬 축원·연결 의식 자료 가져오기와 CSV/XLSX 내보내기."""

import csv
from contextlib import contextmanager
from dataclasses import dataclass, field
from hashlib import sha256
import hmac
from io import BytesIO, StringIO
import json
from pathlib import PurePosixPath
import re
from xml.etree import ElementTree as ET
from xml.sax.saxutils import escape
from zipfile import BadZipFile, ZIP_DEFLATED, ZipFile

from . import auth, db
from . import services as svc


MAX_FILE = 5 * 1024 * 1024
MAX_ROWS = 50_000
MAX_COLUMNS = 32
MAX_XML = 64 * 1024 * 1024
CSV_TYPE = "text/csv; charset=utf-8"
XLSX_TYPE = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
MAIN = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
OFFICE = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
PACKAGE = "http://schemas.openxmlformats.org/package/2006/relationships"
DANGEROUS_PREFIX = "=+-@\t\r\n"
XML_ESCAPE = re.compile(r"_x[0-9a-fA-F]{4}_|[\x00-\x08\x0b\x0c\x0e-\x1f\ufffe\uffff]")
XML_UNESCAPE = re.compile(r"_x([0-9a-fA-F]{4})_")
HOUSEHOLD_FIELDS = {
    "신도 구분": "kind", "전화번호": "phone", "휴대전화": "mobile", "우편번호": "zipcode",
    "도로명주소": "road_addr", "상세주소": "addr_detail", "주소불명": "addr_unknown",
    "문자 수신 동의": "sms_ok", "검토 필요": "flags_review",
}
HOUSEHOLD_DEFAULTS = dict.fromkeys(HOUSEHOLD_FIELDS.values(), "")
HOUSEHOLD_DEFAULTS.update(kind="신도", addr_unknown=0, sms_ok=0, flags_review=0)
HOUSEHOLD_FLAGS = {"addr_unknown", "sms_ok", "flags_review"}
HOUSEHOLD_PROFILE_HEADERS = {label: name for name, (label, _) in svc.HOUSEHOLD_PROFILE_FIELDS.items()}
MEMBER_PROFILE_HEADERS = {label: name for name, (label, _) in svc.MEMBER_PROFILE_FIELDS.items()}
PROFILE_HEADERS = (*HOUSEHOLD_PROFILE_HEADERS, *MEMBER_PROFILE_HEADERS)
MEMBER_HEADERS = ("축원번호", "대주", *HOUSEHOLD_FIELDS, "성명", "관계", "생년월일", "음양",
                  "가족 휴대전화", "순서", "대주 여부", "가족번호", *PROFILE_HEADERS)
MEMBER_CONTACT_HEADERS = set(HOUSEHOLD_FIELDS) - {"신도 구분"} | {"가족 휴대전화", *PROFILE_HEADERS}
MEMBER_HEADER_ALIASES = {"불명": "법명", "법명(불명)": "법명"}
LINKED_RITE_HEADER = "연결 의식"
EVENT_KEY = ("year", "category", "name")
EVENT_FIELDS = (*EVENT_KEY, "start_on", "end_on", "intake_type", "fee_type", "amount",
                "lamp_count", "location_prefix", "memo")
REGISTRATION_FIELDS = ("reg_no", "applicant", "pledged", "created_on", "status")
RITE_KEY = ("kind", "calendar", "leap_month", "rite_y", "rite_m", "rite_d")
RITE_FIELDS = (*RITE_KEY, "patron_name", "tablet_text", "memo", "status")
LEDGER_HEADERS = ("날짜", "수입/지출", "계정", "금액", "구분", "입금자명", "축원번호", "결산 여부")
NEW, UPDATE, SAME, AMBIGUOUS, ERROR, SKIP = ("신규", "수정", "변경 없음", "검토 필요", "오류", "건너뛰기")
IMPORT_LABELS = {
    **{name: label for label, name in HOUSEHOLD_FIELDS.items()},
    **{name: label for label, name in (HOUSEHOLD_PROFILE_HEADERS | MEMBER_PROFILE_HEADERS).items()},
    "head_name": "대주", "name": "성명", "relation": "관계", "calendar": "음양",
    "birth_y": "생년", "birth_m": "생월", "birth_d": "생일", "ord": "순서",
}


def safe_cell(value):
    if not isinstance(value, str):
        return value
    if value.startswith(("'", *DANGEROUS_PREFIX)) or value.lstrip().startswith(tuple(DANGEROUS_PREFIX)):
        return "'" + value
    return value


def original_cell(value):
    if value.startswith("'"):
        unquoted = value[1:]
        if safe_cell(unquoted) != unquoted:
            return unquoted
    return value


def write_csv(rows):
    text = StringIO(newline="")
    csv.writer(text).writerows([safe_cell(cell) for cell in row] for row in rows)
    return text.getvalue().encode("utf-8-sig")


def bounded_rows(rows):
    output = []
    for row in rows:
        if len(output) > MAX_ROWS or len(row) > MAX_COLUMNS:
            raise svc.RuleError("한 파일에 자료 50,000행, 32열까지 가져올 수 있습니다.")
        output.append(list(row))
    return output


def read_csv(data):
    try:
        return bounded_rows(csv.reader(StringIO(data.decode("utf-8-sig"), newline=""), strict=True))
    except (UnicodeDecodeError, csv.Error) as exc:
        raise svc.RuleError("UTF-8 CSV 파일의 형식을 확인해 주세요.") from exc


def column_name(index):
    letters = ""
    while index:
        index, remainder = divmod(index - 1, 26)
        letters = chr(65 + remainder) + letters
    return letters


def write_xlsx(rows):
    sheet = StringIO()
    sheet.write(f'<worksheet xmlns="{MAIN}"><sheetData>')
    for number, row in enumerate(rows, 1):
        sheet.write(f'<row r="{number}">')
        for index, cell in enumerate(row, 1):
            label = f"{column_name(index)}{number}"
            if isinstance(cell, int):
                sheet.write(f'<c r="{label}"><v>{cell}</v></c>')
            else:
                value = str(safe_cell(cell if cell is not None else ""))
                value = XML_ESCAPE.sub(
                    lambda match: "_x005F_" + match[0][1:] if match[0].startswith("_x")
                    else f"_x{ord(match[0]):04X}_", value)
                content = escape(value, {"\r": "&#13;"})
                sheet.write(f'<c r="{label}" t="inlineStr"><is><t xml:space="preserve">{content}</t></is></c>')
        sheet.write('</row>')
    sheet.write('</sheetData></worksheet>')
    output = BytesIO()
    with ZipFile(output, "w", compression=ZIP_DEFLATED) as workbook:
        workbook.writestr("[Content_Types].xml", """
            <Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
              <Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>
              <Default Extension="xml" ContentType="application/xml"/>
              <Override PartName="/xl/workbook.xml"
                ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>
              <Override PartName="/xl/worksheets/sheet1.xml"
                ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>
            </Types>
        """.strip())
        workbook.writestr("_rels/.rels", f'<Relationships xmlns="{PACKAGE}"><Relationship Id="rId1" '
                          f'Type="{OFFICE}/officeDocument" Target="xl/workbook.xml"/></Relationships>')
        workbook.writestr("xl/workbook.xml", f'<workbook xmlns="{MAIN}" xmlns:r="{OFFICE}"><sheets>'
                          '<sheet name="자료" sheetId="1" r:id="rId1"/></sheets></workbook>')
        workbook.writestr("xl/_rels/workbook.xml.rels", f'<Relationships xmlns="{PACKAGE}">'
                          f'<Relationship Id="rId1" Type="{OFFICE}/worksheet" '
                          'Target="worksheets/sheet1.xml"/></Relationships>')
        workbook.writestr("xl/worksheets/sheet1.xml", sheet.getvalue())
    return output.getvalue()


def xml_part(archive, name):
    data = archive.read(name).decode("utf-8-sig")
    if "<!DOCTYPE" in data or "<!ENTITY" in data:
        raise ValueError("XML declarations")
    return ET.fromstring(data)


def spreadsheet_text(element):
    parent = element.find(f"{{{MAIN}}}is")
    if parent is not None:
        element = parent
    plain = element.findtext(f"{{{MAIN}}}t", "")
    value = plain + "".join(part.text or "" for part in element.findall(f"{{{MAIN}}}r/{{{MAIN}}}t"))
    decoded = XML_UNESCAPE.sub(lambda match: chr(int(match[1], 16)), value)
    return decoded.encode("utf-16", errors="surrogatepass").decode("utf-16")


def sheet_cells(sheet, strings):
    rows = sheet.find(f"{{{MAIN}}}sheetData")
    if sheet.tag != f"{{{MAIN}}}worksheet" or rows is None:
        raise ValueError("sheetData")
    previous = 0
    for row in rows:
        position = int(row.get("r", previous + 1))
        if not previous < position <= MAX_ROWS + 1:
            raise ValueError("row position")
        for _ in range(previous + 1, position):
            yield []
        previous = position
        cells = []
        for cell in row:
            if cell.find(f"{{{MAIN}}}f") is not None:
                raise svc.RuleError("수식이 포함된 XLSX입니다. 값으로 저장한 뒤 다시 가져와 주세요.")
            ref = re.fullmatch(r"([A-Z]{1,3})([0-9]+)", cell.get("r", ""))
            if ref:
                column = 0
                for letter in ref[1]:
                    column = column * 26 + ord(letter) - 64
                if int(ref[2]) != position:
                    raise ValueError("cell row")
            elif "r" not in cell.attrib:
                column = len(cells) + 1
            else:
                raise ValueError("cell reference")
            if not len(cells) < column <= MAX_COLUMNS:
                raise ValueError("cell column")
            value = cell.findtext(f"{{{MAIN}}}v", "")
            kind = cell.get("t", "n")
            if kind == "s":
                if not value.isascii() or not value.isdigit():
                    raise ValueError("shared string index")
                value = strings[int(value)]
            elif kind == "inlineStr":
                value = spreadsheet_text(cell)
            elif kind not in ("n", "str", "b", "d"):
                raise ValueError("cell type")
            cells.extend([""] * (column - len(cells) - 1))
            cells.append(value)
        yield cells


def read_xlsx(data):
    try:
        with ZipFile(BytesIO(data)) as archive:
            names = archive.namelist()
            if len(names) != len(set(names)) or sum(item.file_size for item in archive.infolist()) > MAX_XML:
                raise ValueError("package size")
            if "[Content_Types].xml" not in names or "_rels/.rels" not in names:
                raise ValueError("package metadata")
            workbook = xml_part(archive, "xl/workbook.xml")
            sheets = workbook.findall(f"{{{MAIN}}}sheets/{{{MAIN}}}sheet")
            if len(sheets) != 1:
                raise ValueError("sheet count")
            sheet_id = sheets[0].attrib[f"{{{OFFICE}}}id"]
            relationships = xml_part(archive, "xl/_rels/workbook.xml.rels")
            relation, = (item for item in relationships if item.get("Id") == sheet_id)
            target = relation.attrib["Target"]
            if relation.get("TargetMode") == "External" or relation.get("Type") != f"{OFFICE}/worksheet":
                raise ValueError("external worksheet")
            sheet_name = target.lstrip("/") if target.startswith("/") else f"xl/{target}"
            if not re.fullmatch(r"xl/worksheets/[^/]+\.xml", sheet_name):
                raise ValueError("worksheet path")
            strings = []
            if "xl/sharedStrings.xml" in names:
                shared = xml_part(archive, "xl/sharedStrings.xml")
                strings = [spreadsheet_text(item) for item in shared.findall(f"{{{MAIN}}}si")]
            return bounded_rows(sheet_cells(xml_part(archive, sheet_name), strings))
    except svc.RuleError:
        raise
    except (BadZipFile, ET.ParseError, ValueError, KeyError, IndexError, RuntimeError, NotImplementedError) as exc:
        raise svc.RuleError("XLSX 파일이 손상되었거나 단일 시트 형식이 아닙니다.") from exc


def read_upload(filename, data):
    if not 0 < len(data) <= MAX_FILE:
        raise svc.RuleError("5MB 이하의 비어 있지 않은 파일을 선택해 주세요.")
    extension = PurePosixPath(filename).suffix.lower()
    if extension == ".csv":
        return read_csv(data)
    if extension == ".xlsx":
        return read_xlsx(data)
    raise svc.RuleError("CSV 또는 XLSX 파일을 선택해 주세요.")


def member_export_rows(conn, *, contacts):
    # Keep the household rows and their linked records on one SQLite snapshot.
    with read_snapshot(conn):
        linked = list(linked_rite_export_rows(conn)) if contacts else []
        for index, row in enumerate(household_export_rows(conn, contacts=contacts)):
            extra = LINKED_RITE_HEADER if index == 0 else ""
            yield (*row, extra) if linked else row
        for number, member_id, data in linked:
            cells = {"축원번호": number, "가족번호": member_id}
            yield (*[cells.get(header, "") for header in MEMBER_HEADERS], data)


def household_export_rows(conn, *, contacts, modum_id=None):
    indices = [index for index, label in enumerate(MEMBER_HEADERS) if contacts or label not in MEMBER_CONTACT_HEADERS]
    yield tuple(MEMBER_HEADERS[index] for index in indices)
    rows = conn.execute("""
        SELECT h.chukwon_no, h.kind, h.phone, h.mobile, h.zipcode, h.road_addr, h.addr_detail,
               h.addr_unknown, h.sms_ok, h.flags_review, head.name AS head_name,
               m.id AS member_id, m.name, m.relation, m.birth_y, m.birth_m, m.birth_d,
               m.calendar, m.mobile AS member_mobile, m.ord, m.id = h.head_member_id AS is_head,
               h.area_code, h.workplace, h.workplace_address, m.dharma_name, m.family_note
        FROM household h LEFT JOIN member head ON head.id = h.head_member_id
        LEFT JOIN member m ON m.household_id = h.id
        WHERE (? IS NULL OR EXISTS (
            SELECT 1 FROM household_modum hm WHERE hm.household_id = h.id AND hm.modum_id = ?
        ))
        ORDER BY h.chukwon_no, m.ord, m.id
    """, (modum_id, modum_id))
    for row in rows:
        values = [row[key] for key in HOUSEHOLD_FIELDS.values()]
        parts = [row[key] for key in ("birth_y", "birth_m", "birth_d")]
        birthday = "{:04d}-{:02d}-{:02d}".format(*(value or 0 for value in parts)) if any(parts) else ""
        cells = (row["chukwon_no"], row["head_name"] or "", *values, row["name"] or "", row["relation"] or "",
                 birthday, row["calendar"] or "", row["member_mobile"], row["ord"] or "",
                 row["is_head"] or 0, row["member_id"] or "",
                 *(row[key] or "" for key in (*HOUSEHOLD_PROFILE_HEADERS.values(), *MEMBER_PROFILE_HEADERS.values())))
        yield cells if contacts else tuple(cells[index] for index in indices)


def record_fields(row, fields):
    return {key: row[key] for key in fields}


def registration_dependencies(conn, registration):
    return bool(registration["term_start"] or registration["term_end"] or registration["renewed_from_id"]
                or conn.execute("""
                    SELECT 1 FROM payment WHERE registration_id = :id
                    UNION ALL SELECT 1 FROM arrears_adjustment WHERE registration_id = :id
                    UNION ALL SELECT 1 FROM registration WHERE renewed_from_id = :id
                    LIMIT 1
                """, {"id": registration["id"]}).fetchone())


def linked_rite_export_rows(conn):
    rites = conn.execute("""
        SELECT l.*, h.chukwon_no
        FROM living_rite l
        JOIN household h ON h.id = l.household_id
        JOIN member m ON m.id = l.member_id AND m.household_id = h.id
        JOIN registration r ON r.id = l.registration_id AND r.household_id = h.id
        ORDER BY h.chukwon_no, l.id
    """)
    registrations = {}
    for rite in rites:
        registration_id = rite["registration_id"]
        if registration_id not in registrations:
            registration = conn.execute("""
                SELECT r.*, s.slot_no FROM registration r LEFT JOIN lamp_slot s ON s.id = r.slot_id
                WHERE r.id = ?
            """, (registration_id,)).fetchone()
            participants = svc.participants(conn, registration_id)
            member_ids = sorted(person["member_id"] for person in participants if person["member_id"] is not None)
            # Transfers of departed participants require the separate spirit and sponsor records.
            if not member_ids or len(member_ids) != len(participants):
                registrations[registration_id] = None
            else:
                event = svc.get_event(conn, registration["event_id"])
                registrations[registration_id] = {
                    "event": record_fields(event, EVENT_FIELDS),
                    "registration": {**record_fields(registration, REGISTRATION_FIELDS),
                                     "slot_no": registration["slot_no"], "members": member_ids,
                                     "requires_backup": registration_dependencies(conn, registration)},
                }
        linked = registrations[registration_id]
        if linked is not None:
            data = {"version": 1, "source_rite": rite["id"], **linked, "rite": record_fields(rite, RITE_FIELDS)}
            yield rite["chukwon_no"], rite["member_id"], auth.canonical_json(data)


def ledger_export_rows(conn, **filters):
    yield LEDGER_HEADERS
    for row in svc.ledger_rows(conn, **filters):
        yield (row["tx_date"], row["direction"], row["account_path"] or row["account_name"], row["amount"], row["method"],
               row["payer_name"], row["chukwon_no"] or "", row["status"])


def binary_export(rows, extension):
    rows = list(rows)
    if extension == "csv":
        return write_csv(rows), CSV_TYPE, len(rows) - 1
    return write_xlsx(rows), XLSX_TYPE, len(rows) - 1


@dataclass
class ImportRow:
    number: int
    household_no: str
    head: str
    household: dict
    member: dict
    member_id: int | None
    is_head: bool

    @property
    def applied_hash(self):
        return values_hash([self.household_no, self.head, self.household, self.member, self.member_id, self.is_head])


def values_hash(values):
    return sha256(auth.canonical_json(values).encode()).hexdigest()


@dataclass
class PersonChange:
    row_number: int | None
    previous: dict | None
    values: dict
    head: bool

    @property
    def changed(self):
        return self.previous != self.values


@dataclass
class ImportGroup:
    key: str
    rows: list = field(default_factory=list)
    target: dict | None = None
    candidates: list = field(default_factory=list)
    family_candidates: dict = field(default_factory=dict)
    household: dict = field(default_factory=dict)
    people: list = field(default_factory=list)
    results: list = field(default_factory=list)
    comparison: list = field(default_factory=list)
    replayed: bool = False
    reassign_number: bool = False
    linked_rows: list = field(default_factory=list)
    linked_results: list = field(default_factory=list)
    linked_changes: list = field(default_factory=list)

    @property
    def number(self):
        return self.rows[0].number

    @property
    def changed(self):
        return bool(self.changed_fields)

    @property
    def changed_fields(self):
        return field_changes(self.target, self.household)

    @property
    def applied_hash(self):
        return values_hash([row.applied_hash for row in self.rows])

    def differences(self):
        for row in self.rows:
            number = row.number
            candidate = self.family_candidates.get(number)
            if candidate is None:
                continue
            yield number, "기존 가족 성명", candidate["name"], row.member["name"]
            yield number, "기존 가족 관계", candidate["relation"], row.member["relation"]
            yield number, "연결된 영가 (복위)", candidate["spirits"], ""
            yield number, "연결된 행사 참가", candidate["registrations"], ""
        if self.target:
            yield from ((self.number, IMPORT_LABELS[key], self.target[key], self.household[key])
                        for key in self.changed_fields)
            for _, change in self.people:
                for key in field_changes(change.previous, change.values):
                    label = IMPORT_LABELS[key]
                    if change.head and key == "name":
                        label = "대주"
                    if key == "mobile":
                        label = "가족 휴대전화"
                    yield change.row_number or self.number, label, (change.previous or {}).get(key), change.values[key]
        elif self.comparison:
            yield from self.comparison
        elif self.candidates:
            row = self.rows[0]
            incoming = {**row.household, "head_name": row.head}
            for candidate in self.candidates:
                for key in field_changes(candidate, incoming):
                    label = f'#{candidate["chukwon_no"]} {IMPORT_LABELS[key]}'
                    yield self.number, label, candidate[key], incoming[key]


def field_changes(previous, incoming):
    return sorted(key for key, value in incoming.items() if previous is None or previous[key] != value)


@dataclass
class ImportReview:
    digest: str
    groups: list
    errors: list

    @property
    def results(self):
        return sorted([*self.errors, *(result for group in self.groups
                                       for result in (*group.results, *group.linked_results))])

    @property
    def counts(self):
        counts = dict.fromkeys((NEW, UPDATE, SAME, AMBIGUOUS, ERROR, SKIP), 0)
        for _, status, _ in self.results:
            counts[status] += 1
        return counts

    @property
    def ready(self):
        return bool(self.groups) and all(status not in (ERROR, AMBIGUOUS) for _, status, _ in self.results)


def boolean(text, label):
    return int(svc.choice(text, label, ("0", "1"))) if text else 0


def phone(text, label):
    text = svc.clean(text, label, limit=40)
    if text and (not re.fullmatch(r"\+?[0-9 ()-]+", text) or not 7 <= len(svc.digits(text)) <= 15):
        raise svc.RuleError(f"{label} 형식을 확인해 주세요.")
    return text


def birth_values(value, calendar):
    if not value:
        return dict.fromkeys(("birth_y", "birth_m", "birth_d"))
    if not re.fullmatch(r"[0-9]{4}(?:-[0-9]{2}(?:-[0-9]{2})?)?", value):
        raise svc.RuleError("생년월일은 YYYY-MM-DD 형식으로 입력해 주세요.")
    parts = [int(item) or None for item in value.split("-")]
    parts.extend([None] * (3 - len(parts)))
    fields = dict(zip(("birth_y", "birth_m", "birth_d"), parts))
    svc.birth_parts({**fields, "calendar": calendar})
    return fields


def household_number(text):
    if not re.fullmatch(r"[0-9]{1,18}", text) or int(text) == 0:
        raise svc.RuleError("축원번호는 1~18자리 숫자로 입력해 주세요.")
    return text.zfill(6)


def normalized_row(number, values):
    head = svc.clean(values["대주"], "대주 이름", required=True, limit=60)
    household_no = household_number(values["축원번호"]) if values.get("축원번호") else ""
    household_fields = HOUSEHOLD_FIELDS | HOUSEHOLD_PROFILE_HEADERS
    household = {field_name: values[label] for label, field_name in household_fields.items() if label in values}
    if household.get("kind") == "":
        household["kind"] = "신도"
    for name in HOUSEHOLD_FLAGS.intersection(household):
        label = next(label for label in HOUSEHOLD_FIELDS if HOUSEHOLD_FIELDS[label] == name)
        household[name] = boolean(household[name], label)
    for name, label in (("phone", "전화번호"), ("mobile", "휴대전화")):
        if name in household:
            household[name] = phone(household[name], label)
    svc.household_values(household)
    name = svc.clean(values.get("성명"), "성명", limit=60)
    relation = values.get("관계", "")
    has_head_flag = bool(values.get("대주 여부", ""))
    is_head = (bool(boolean(values["대주 여부"], "대주 여부")) if has_head_flag else
               (not name or name == head and relation in ("", "본인", "대주", "세대주")))
    if is_head and name and name != head:
        raise svc.RuleError("대주와 대주로 표시한 가족의 성명이 다릅니다.")
    if not is_head and not name:
        raise svc.RuleError("가족 성명을 입력해 주세요.")
    member = {"name": name or head}
    if relation or not is_head:
        member["relation"] = svc.member_relation(relation)
    if "음양" in values:
        member["calendar"] = svc.choice(values["음양"] or "양", "음양", ("양", "음"))
    if "생년월일" in values:
        member.update(birth_values(values["생년월일"], member.get("calendar", "양")))
    if "가족 휴대전화" in values:
        member["mobile"] = phone(values["가족 휴대전화"], "가족 휴대전화")
    if values.get("순서"):
        member["ord"] = svc.number(values["순서"], "순서", 1, 99999)
    member_profile = {field_name: values[label] for label, field_name in MEMBER_PROFILE_HEADERS.items() if label in values}
    validated_profile = svc.profile_values(member_profile, svc.MEMBER_PROFILE_FIELDS)
    member.update({key: validated_profile[key] for key in member_profile})
    member_id = svc.number(values.get("가족번호"), "가족번호", 1, 999_999_999_999_999_999, optional=True)
    return ImportRow(number, household_no, head, household, member, member_id, is_head)


def linked_object(value, fields):
    if not isinstance(value, dict) or set(value) != set(fields):
        raise svc.RuleError("연결 의식 자료의 형식을 확인해 주세요.")
    return value


def linked_text(value, label, *, limit, required=False):
    if not isinstance(value, str):
        raise svc.RuleError(f"{label}은(는) 문자로 입력해 주세요.")
    return svc.clean(value, label, limit=limit, required=required)


def linked_event(value):
    event = linked_object(value, EVENT_FIELDS)
    planned = {
        "year": svc.number(event["year"], "행사년도", 1900, 9999),
        "category": svc.choice(event["category"], "행사분류", svc.CATEGORIES),
        "name": linked_text(event["name"], "행사명", limit=100, required=True),
        "start_on": svc.date_value(event["start_on"], "시작일"),
        "end_on": svc.date_value(event["end_on"], "만료일"),
        "intake_type": svc.choice(event["intake_type"], "접수종류", svc.INTAKE_TYPES),
        "fee_type": svc.choice(event["fee_type"], "회비구분", svc.FEE_TYPES),
        "amount": svc.number(event["amount"], "금액", 0, svc.MAX_MONEY),
        "lamp_count": svc.number(event["lamp_count"], "등 위치 수", 0, svc.MAX_LAMP_SLOTS),
        "location_prefix": linked_text(event["location_prefix"], "위치 접두어", limit=80),
        "memo": linked_text(event["memo"], "행사 비고", limit=2000),
    }
    if planned["end_on"] < planned["start_on"]:
        raise svc.RuleError("만료일은 시작일과 같거나 이후여야 합니다.")
    if (planned["intake_type"] == "등접수") != bool(planned["lamp_count"] and planned["location_prefix"]) or (
        planned["intake_type"] == "일반접수" and (planned["lamp_count"] or planned["location_prefix"])
    ):
        raise svc.RuleError("행사의 접수종류와 등 위치 설정을 확인해 주세요.")
    return planned


def linked_registration(value, event):
    row = linked_object(value, (*REGISTRATION_FIELDS, "slot_no", "members", "requires_backup"))
    if not isinstance(row["members"], list) or not isinstance(row["requires_backup"], bool):
        raise svc.RuleError("연결한 행사 접수의 가족 목록과 백업 여부를 확인해 주세요.")
    members = sorted(svc.record_id(member, "참가 가족번호") for member in row["members"])
    if not members or len(set(members)) != len(members):
        raise svc.RuleError("연결한 행사 접수에 중복 없는 참가 가족을 지정해 주세요.")
    slot = row["slot_no"]
    status = svc.choice(row["status"], "행사 접수 상태", ("접수", "취소"))
    if event["intake_type"] == "등접수":
        if len(members) != 1:
            raise svc.RuleError("등접수에는 참가 가족 한 명을 지정해 주세요.")
        if slot is not None or status == "접수":
            slot = svc.number(slot, "등 위치 번호", 1, event["lamp_count"])
    elif slot is not None:
        raise svc.RuleError("일반접수 행사에는 등 위치를 배정할 수 없습니다.")
    return {
        "reg_no": svc.record_id(row["reg_no"], "행사 접수 번호"),
        "applicant": linked_text(row["applicant"], "신청자", limit=60, required=True),
        "pledged": svc.number(row["pledged"], "동참금", 0, svc.MAX_MONEY),
        "created_on": svc.date_value(row["created_on"], "접수일"),
        "status": status, "slot_no": slot, "members": members, "requires_backup": row["requires_backup"],
    }


def linked_rite_fields(value):
    row = linked_object(value, RITE_FIELDS)
    calendar = svc.choice(row["calendar"], "의식 음양", ("양", "음"))
    leap = svc.number(row["leap_month"], "윤달", 0, 1)
    if leap and calendar != "음":
        raise svc.RuleError("윤달은 음력 날짜에만 선택할 수 있습니다.")
    year = svc.number(row["rite_y"], "의식 연도", 1900, 2100)
    month = svc.number(row["rite_m"], "의식 월", 1, 12)
    day = svc.number(row["rite_d"], "의식 일", 1, 30 if calendar == "음" else 31)
    if calendar == "양":
        svc.date_value(f"{year:04d}-{month:02d}-{day:02d}", "의식")
    return {
        "kind": svc.choice(row["kind"], "의식 종류", ("생전예수재", "생전위패")),
        "calendar": calendar, "leap_month": leap, "rite_y": year, "rite_m": month, "rite_d": day,
        "patron_name": linked_text(row["patron_name"], "의식 대상 성명", limit=60, required=True),
        "tablet_text": linked_text(row["tablet_text"], "위패 문구", limit=200),
        "memo": linked_text(row["memo"], "의식 비고", limit=2000),
        "status": svc.choice(row["status"], "의식 상태", ("접수", "취소")),
    }


def parse_linked_rite(values):
    if any(value for key, value in values.items() if key not in ("축원번호", "가족번호", LINKED_RITE_HEADER)):
        raise svc.RuleError("연결 의식 행에는 축원번호, 가족번호, 연결 의식만 입력해 주세요.")
    try:
        data = json.loads(values[LINKED_RITE_HEADER])
    except (ValueError, RecursionError) as exc:
        raise svc.RuleError("연결 의식 자료의 형식을 확인해 주세요.") from exc
    data = linked_object(data, ("version", "source_rite", "event", "registration", "rite"))
    if type(data["version"]) is not int or data["version"] != 1:
        raise svc.RuleError("연결 의식 자료의 버전을 확인해 주세요.")
    event = linked_event(data["event"])
    return {
        "source_rite": svc.record_id(data["source_rite"], "의식 번호"),
        "member": svc.record_id(values.get("가족번호"), "의식 가족번호"),
        "event": event, "registration": linked_registration(data["registration"], event),
        "rite": linked_rite_fields(data["rite"]),
    }


def parsed_groups(filename, data):
    source = read_upload(filename, data)
    if not source:
        raise svc.RuleError("머리글과 가져올 행이 필요합니다.")
    labels = [value.strip() for value in source[0]]
    headers = [MEMBER_HEADER_ALIASES.get(label, label) for label in labels]
    if ("대주" not in headers or len(headers) != len(set(headers))
            or not set(headers).issubset((*MEMBER_HEADERS, LINKED_RITE_HEADER))):
        raise svc.RuleError("열 이름을 확인해 주세요. 대주 열이 필요하며 지원 열은 신도 내보내기 파일에서 확인할 수 있습니다.")
    groups, errors, linked = {}, [], []
    for number, cells in enumerate(source[1:], 2):
        if not any(value.strip() for value in cells):
            continue
        try:
            if len(cells) > len(headers):
                raise svc.RuleError("머리글보다 자료 열이 많습니다.")
            values = {key: original_cell(value).strip() for key, value in
                      zip(headers, cells + [""] * (len(headers) - len(cells)))}
            if values.get(LINKED_RITE_HEADER):
                key = f'number:{household_number(values.get("축원번호", ""))}'
                linked.append((key, number, parse_linked_rite(values)))
                continue
            row = normalized_row(number, values)
        except svc.RuleError as exc:
            errors.append((number, ERROR, str(exc)))
            continue
        group_key = f"number:{row.household_no}" if row.household_no else f"row:{number}"
        groups.setdefault(group_key, ImportGroup(group_key)).rows.append(row)
    used = set()
    for key, number, record in linked:
        if key not in groups:
            errors.append((number, ERROR, "연결 의식과 같은 축원번호의 가족 행이 필요합니다."))
        elif record["source_rite"] in used:
            errors.append((number, ERROR, "같은 의식 번호를 파일에 여러 번 지정할 수 없습니다."))
        else:
            groups[key].linked_rows.append((number, record))
            used.add(record["source_rite"])
    if not groups and not errors:
        raise svc.RuleError("가져올 행이 없습니다.")
    return list(groups.values()), errors


def resulting_person(existing, row_number, fields, *, head, next_order, mobile=""):
    defaults = {"name": "", "relation": "본인", "calendar": "양", "birth_y": None, "birth_m": None,
                "birth_d": None, "mobile": mobile, "ord": next_order,
                **dict.fromkeys(MEMBER_PROFILE_HEADERS.values(), "")}
    previous = {key: existing[key] for key in defaults} if existing else None
    values = {**(previous or defaults), **fields}
    svc.birth_parts(values)
    return PersonChange(row_number, previous, values, head)


def family_candidate(conn, member):
    links = conn.execute("""
        SELECT (SELECT COUNT(*) FROM spirit WHERE bokwi_member_id = :id) AS spirits,
               (SELECT COUNT(*) FROM registration r WHERE r.member_id = :id OR EXISTS (
                   SELECT 1 FROM registration_participant p WHERE p.registration_id = r.id AND p.member_id = :id
               )) AS registrations
    """, {"id": member["id"]}).fetchone()
    return {key: member[key] for key in ("id", "name", "relation")} | dict(links)


def plan_group(conn, group, members, prior_members, choices, *, replayed_rows=None):
    first = group.rows[0]
    if any(row.head != first.head or row.household != first.household for row in group.rows):
        raise svc.RuleError("같은 축원번호의 대주 또는 세대 정보가 서로 다릅니다.")
    if replayed_rows is None:
        group.household = {**(HOUSEHOLD_DEFAULTS if not group.target else {}), **first.household}
        if group.target and group.target["flags_review"]:
            group.household["flags_review"] = 1
    head_id = group.target["head_member_id"] if group.target else None
    head_rows = [row for row in group.rows if row.is_head]
    if len(head_rows) > 1:
        raise svc.RuleError("같은 축원번호에 대주가 두 명 이상입니다.")
    by_id = {person["id"]: person for person in members}
    by_identity = {}
    for person in members:
        if person["id"] != head_id:
            by_identity.setdefault((person["name"], person["relation"]), []).append(person)
    used = {head_id}
    outcomes = dict(replayed_rows or {})
    used.update(prior_members[number] for number in outcomes if number in prior_members)
    next_order = max((person["ord"] for person in members), default=1)
    for row in group.rows:
        if row.number in outcomes:
            continue
        if row.is_head:
            previous = by_id.get(head_id)
        else:
            previous = by_id.get(prior_members.get(row.number, row.member_id))
            if previous and previous["id"] == head_id:
                raise svc.RuleError("대주의 가족번호를 다른 가족에게 사용할 수 없습니다.")
            if (previous and row.member_id == previous["id"]
                    and any(normalized_name(previous[key]) != normalized_name(row.member[key])
                            for key in ("name", "relation"))):
                group.family_candidates[row.number] = family_candidate(conn, previous)
                choice = choices.get(f"family_{row.number}")
                if choice is None:
                    outcomes[row.number] = (AMBIGUOUS, "가족번호가 같은 다른 사람일 수 있습니다.")
                    continue
                if choice == "skip":
                    outcomes[row.number] = (SKIP, "검토에서 건너뛴 가족")
                    continue
                if choice == "new":
                    previous = None
                elif choice != str(previous["id"]):
                    outcomes[row.number] = (ERROR, "목록에 있는 가족 검토 선택지를 골라 주세요.")
                    continue
            elif previous is None:
                matches = by_identity.get((row.member["name"], row.member["relation"]), ())
                if len(matches) > 1:
                    raise svc.RuleError("같은 이름과 관계의 가족이 여러 명입니다. 가족번호를 확인해 주세요.")
                previous = matches[0] if matches else None
            if previous and previous["id"] in used:
                raise svc.RuleError("한 가족이 파일에 여러 번 지정되어 있습니다.")
            if previous:
                used.add(previous["id"])
            else:
                next_order += 1
        change = resulting_person(previous, row.number, row.member, head=row.is_head,
                                  next_order=1 if row.is_head else next_order,
                                  mobile=first.household.get("mobile", "") if row.is_head else "")
        group.people.append((previous["id"] if previous else None, change))
    if replayed_rows is None and group.people and not head_rows:
        group.people.insert(0, (head_id, resulting_person(by_id.get(head_id), None,
                            {"name": first.head}, head=True, next_order=1,
                            mobile=first.household.get("mobile", ""))))
    changed_people = {change.row_number or first.number for _, change in group.people if change.changed}
    for row in group.rows:
        if row.number in outcomes:
            group.results.append((row.number, *outcomes[row.number]))
            continue
        status = (NEW if not group.target else UPDATE if row.number in changed_people
                  or row.number == first.number and group.changed else SAME)
        group.results.append((row.number, status, group.target["chukwon_no"] if group.target else row.household_no))


def normalized_name(value):
    return "".join((value or "").split())


def contact_numbers(values):
    return {svc.digits(values.get(key, "")) for key in ("phone", "mobile")} - {""}


def number_collision(row, household):
    incoming = contact_numbers(row.household)
    current = contact_numbers(household)
    if (normalized_name(row.head) != normalized_name(household["head_name"])
            or incoming and current and incoming.isdisjoint(current)):
        return "축원번호가 같은 다른 세대일 수 있습니다."
    if (not incoming or not current) and any(
        key in row.household and row.household[key].strip() != household[key].strip()
        for key in ("road_addr", "addr_detail", "zipcode")
    ):
        return "연락처로 같은 세대인지 확인할 수 없습니다."
    return ""


def assess_import(conn, filename, data, choices):
    groups, errors = parsed_groups(filename, data)
    digest = sha256(data).hexdigest()
    existing = [dict(row) for row in svc.search_households(conn)]
    by_id = {item["id"]: item for item in existing}
    by_number = {item["chukwon_no"]: item for item in existing}
    by_contact = {}
    for item in existing:
        for digits in contact_numbers(item):
            by_contact.setdefault((item["head_name"], digits), []).append(item)
    prior = {item["group_key"]: item for item in conn.execute(
        "SELECT group_key, household_id, applied_hash FROM import_match WHERE file_sha256 = ?", (digest,))}
    previous_members = {item["row_number"]: item for item in conn.execute("""
        SELECT row_number, member_id, applied_hash FROM import_member_match WHERE file_sha256 = ?
    """, (digest,))}
    prior_member_ids = {number: match["member_id"] for number, match in previous_members.items()}
    previous_outcomes = {item["row_number"]: item for item in conn.execute("""
        SELECT row_number, outcome, applied_hash FROM import_row_outcome WHERE file_sha256 = ?
    """, (digest,))}
    used = {}
    allowed_choices = set()
    for group in groups:
        row = group.rows[0]
        applied = prior.get(group.key)
        ambiguity = ""
        replayed_rows = None
        if applied is not None:
            if applied["household_id"] is None and applied["applied_hash"] is None:
                group.replayed = True
                group.results = [(item.number, SKIP, "이전에 건너뛴 행") for item in group.rows]
                continue
            # A v5 match also represents a previously accepted group of these exact bytes.
            if applied["applied_hash"] in (None, digest, group.applied_hash) and all(
                item.number not in previous_members
                or previous_members[item.number]["applied_hash"] in (None, item.applied_hash)
                for item in group.rows
            ):
                replayed_rows = {}
                for item in group.rows:
                    outcome = previous_outcomes.get(item.number)
                    if outcome and outcome["applied_hash"] == item.applied_hash and outcome["outcome"] == SKIP:
                        key = f"family_{item.number}"
                        if applied["household_id"] is not None and key in choices:
                            if choices[key] != "skip":
                                continue  # Only explicitly retried family rows go through planning again.
                            allowed_choices.add(key)
                        replayed_rows[item.number] = (SKIP, "이전에 건너뛴 가족")
                    else:
                        replayed_rows[item.number] = (SAME, "이전에 반영된 행(이후 수정 유지)")
                if len(replayed_rows) == len(group.rows):
                    group.replayed = True
                    group.results = [(number, *result) for number, result in replayed_rows.items()]
                    continue
        if applied is not None and applied["household_id"] is not None:
            group.target = by_id[applied["household_id"]]
        elif row.household_no:
            group.target = by_number.get(row.household_no)
            ambiguity = number_collision(row, group.target) if group.target else ""
            if ambiguity:
                group.candidates = [group.target]
                group.target = None
        else:
            matches = {item["id"]: item for number in contact_numbers(row.household)
                       for item in by_contact.get((row.head, number), ())}
            if len(matches) == 1:
                group.target, = matches.values()
            elif matches:
                group.candidates = sorted(matches.values(), key=lambda item: item["chukwon_no"])
                ambiguity = "이름과 전화번호가 일치하는 세대가 여러 곳입니다."
        if ambiguity:
            allowed_choices.add(row.number)
            choice = choices.get(row.number, "")
            if not choice:
                group.results = [(row.number, AMBIGUOUS, ambiguity)]
                if row.household_no:
                    candidate, = group.candidates
                    preview = ImportGroup(group.key, rows=group.rows, target=candidate)
                    try:
                        plan_group(conn, preview, svc.members(conn, candidate["id"]), prior_member_ids, {})
                    except svc.RuleError:
                        pass  # The household comparison remains available even if family rows need repair.
                    else:
                        group.comparison = [
                            (row.number, f"{number}행 {label}" if number != row.number else label, old, new)
                            for number, label, old, new in preview.differences()
                        ]
                continue
            if choice == "skip":
                group.results = [(item.number, SKIP, "검토에서 건너뛴 행") for item in group.rows]
                continue
            if choice == "new":
                group.reassign_number = bool(row.household_no)
            else:
                group.target = next((item for item in group.candidates if str(item["id"]) == choice), None)
                if group.target is None:
                    group.results = [(row.number, ERROR, "목록에 있는 검토 선택지를 골라 주세요.")]
                    continue
        try:
            target_id = group.target["id"] if group.target else None
            if target_id and target_id in used:
                raise svc.RuleError(f"{used[target_id]}행과 같은 세대를 지정했습니다. 한 축원번호로 묶어 주세요.")
            plan_group(conn, group, svc.members(conn, target_id) if target_id else (), prior_member_ids, choices,
                       replayed_rows=replayed_rows)
            if target_id:
                used[target_id] = row.number
        except svc.RuleError as exc:
            group.results = [(item.number, ERROR, str(exc)) for item in group.rows]
        allowed_choices.update(f"family_{number}" for number in group.family_candidates)
    for number in choices.keys() - allowed_choices:
        if isinstance(number, str):
            number = int(number.removeprefix("family_"))
        errors.append((number, ERROR, "현재 검토 목록에 없는 선택입니다. 파일을 다시 확인해 주세요."))
    return ImportReview(digest, groups, errors)


@contextmanager
def read_snapshot(conn):
    if conn.in_transaction:
        yield
        return
    conn.execute("BEGIN")
    try:
        yield
    finally:
        conn.rollback()


def dry_run(conn, filename, data, choices=None):
    with read_snapshot(conn):
        return assess_import(conn, filename, data, choices or {})


def review_token(conn, review, choices, actor):
    groups = [[group.key, group.target, group.candidates, group.family_candidates, group.household,
               group.reassign_number, [(member_id, change.row_number, change.previous, change.values, change.head)
                                       for member_id, change in group.people]]
              for group in review.groups]
    return db.signed_review(conn, "member.import",
                            [review.digest, review.results, groups, sorted(choices.items(), key=lambda item: str(item[0])),
                             actor["id"]])


def verify_review_token(conn, review, choices, actor, token):
    return (re.fullmatch(r"[0-9a-f]{64}", token) is not None
            and hmac.compare_digest(token, review_token(conn, review, choices, actor)))


def table_counts(conn):
    return dict(conn.execute("""
        SELECT 'household', COUNT(*) FROM household UNION ALL SELECT 'member', COUNT(*) FROM member
    """))


def save_group(conn, group):
    current = group.target
    if not current:
        number = group.rows[0].household_no if not group.reassign_number else None
        household_id = svc.create_household(conn, group.rows[0].head,
                                            chukwon_no=number or None, **group.household)
    else:
        household_id = current["id"]
        if group.changed:
            svc.update_household(conn, household_id, **group.household)
    if group.household.get("flags_review") and (not current or not current["flags_review"]):
        conn.execute("UPDATE household SET flags_review = 1 WHERE id = ?", (household_id,))
    checked_member = []
    for member_id, change in group.people:
        old_id = member_id
        if change.head and not current:
            member_id = svc.get_household(conn, household_id)["head_member_id"]
        if change.changed:
            member_id = svc.save_member(conn, household_id, member_id, **change.values)
        if change.head and (not current or old_id is None):
            svc.change_head(conn, household_id, member_id)
        checked_member.append((member_id, change))
    stored = svc.get_household(conn, household_id)
    if any(stored[key] != value for key, value in group.household.items()):
        raise svc.RuleError("저장한 세대 정보가 검토 결과와 다릅니다.")
    for member_id, change in checked_member:
        member = svc.get_member(conn, household_id, member_id)
        if (any(member[key] != value for key, value in change.values.items())
                or change.head and stored["head_member_id"] != member_id):
            raise svc.RuleError("저장한 가족 정보가 검토 결과와 다릅니다.")
    matched_members = {change.row_number: member_id for member_id, change in checked_member}
    return household_id, stored["chukwon_no"], matched_members


class StaleReview(svc.RuleError):
    """가져오기 검토 후 선택 또는 원본 기록이 바뀌었다."""


def commit_import(conn, filename, data, choices, actor, token):
    with db.atomic(conn):
        review = dry_run(conn, filename, data, choices)
        if not review.ready or not verify_review_token(conn, review, choices, actor, token):
            raise StaleReview("검토 결과 또는 선택이 바뀌었습니다. 다시 검토해 주세요.")
        before = table_counts(conn)
        expected = dict(before)
        changed_numbers = []
        changes = []
        ordered = sorted(review.groups,
                         key=lambda group: (group.reassign_number or not group.rows[0].household_no, group.number))
        for group in ordered:
            if group.replayed:
                continue
            household_id = group.target["id"] if group.target else None
            hashes = {row.number: row.applied_hash for row in group.rows}
            if group.people:
                expected["household"] += int(group.target is None)
                expected["member"] += sum(change.previous is None for _, change in group.people)
                household_id, number, members = save_group(conn, group)
                conn.executemany("""
                    INSERT INTO import_member_match (file_sha256, row_number, member_id, applied_hash)
                    VALUES (?, ?, ?, ?) ON CONFLICT DO NOTHING
                """, [(review.digest, row_number, member_id, hashes[row_number])
                      for row_number, member_id in members.items() if row_number is not None])
                group_changes = list(import_changes(group, household_id, number, members))
                if group_changes:
                    changed_numbers.append(number)
                    changes.extend(group_changes)
            conn.execute("""
                INSERT INTO import_match (file_sha256, group_key, household_id, applied_hash)
                VALUES (?, ?, ?, ?) ON CONFLICT DO NOTHING
            """, (review.digest, group.key, household_id, group.applied_hash if household_id is not None else None))
            conn.executemany("""
                INSERT INTO import_row_outcome (file_sha256, row_number, outcome, applied_hash)
                VALUES (?, ?, ?, ?) ON CONFLICT (file_sha256, row_number) DO UPDATE SET
                    outcome = excluded.outcome, applied_hash = excluded.applied_hash
            """, ((review.digest, number, SKIP if status == SKIP else "반영", hashes[number])
                  for number, status, _ in group.results))
        actual = table_counts(conn)
        if actual != expected:
            raise svc.RuleError("저장 건수가 검토 결과와 달라 전체 가져오기를 취소했습니다.")
        if any(not group.replayed for group in review.groups):
            preview = {"households": [], "members": [], "truncated": max(0, len(changes) - 500)}
            for entity, record in changes[:500]:
                preview[entity + "s"].append(record)
            detail_rows = [(entity, record["id"], auth.canonical_json(record["fields"])) for entity, record in changes]
            auth.audit(conn, actor, "import.commit", "household", None, {
                "sha256": review.digest, "counts": review.counts, **preview,
                "change_count": len(detail_rows), "changes_sha256": auth.import_change_digest(detail_rows),
                "household_added": actual["household"] - before["household"],
                "member_added": actual["member"] - before["member"],
            })
            # auth.audit inserts one row on this connection inside the same write transaction.
            audit_id = conn.execute("SELECT last_insert_rowid()").fetchone()[0]
            conn.executemany("""
                INSERT INTO import_change (audit_id, entity, entity_id, fields_json)
                VALUES (?, ?, ?, ?)
            """, ((audit_id, entity, entity_id, fields) for entity, entity_id, fields in detail_rows))
        return {"counts": review.counts, "before": before, "expected": expected, "actual": actual,
                "household_numbers": sorted(changed_numbers)}


def import_changes(group, household_id, number, members):
    fields = group.changed_fields
    if (not group.target or group.target["head_member_id"] is None) and any(
        change.head for _, change in group.people
    ):
        fields = sorted([*fields, "head_member_id"])
    if fields:
        yield "household", {"id": household_id, "chukwon_no": number,
                            "action": UPDATE if group.target else NEW, "fields": fields}
    for _, change in group.people:
        if change.changed:
            yield "member", {"id": members[change.row_number], "action": UPDATE if change.previous else NEW,
                             "fields": field_changes(change.previous, change.values)}


def cli_choices(entries):
    output = {}
    for entry in entries:
        number, separator, choice = entry.partition("=")
        family = number.startswith("family_")
        number = svc.number(number.removeprefix("family_"), "검토 행 번호", 2, MAX_ROWS + 1)
        if family:
            number = f"family_{number}"
        if not separator or number in output or not re.fullmatch(r"new|skip|[1-9][0-9]{0,17}", choice):
            raise svc.RuleError("검토는 --choice 행번호 또는 family_행번호에 new, skip, 기존 식별번호를 지정해 주세요.")
        output[number] = choice
    return output
