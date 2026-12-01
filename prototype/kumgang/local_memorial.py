"""Read the supported historical temple workbook layouts as source records."""

from dataclasses import dataclass
from hashlib import sha256
from io import BytesIO
import re
from xml.etree import ElementTree as ET
from zipfile import BadZipFile, ZipFile

from . import transfer
from .services import RuleError


MEMORIAL_HEADERS = (
    "명단", "법명", "영가수", "엄부", "자모", "조부", "조모", "증조부모",
    "고조부모", "기타", "입금확인",
)
LEGACY_MEMORIAL_HEADERS = MEMORIAL_HEADERS[:-1]
ENSHRINEMENT_HEADERS = ("순번", "법명", "이름", "신청", "열1")
FORMATS = {
    MEMORIAL_HEADERS: "memorial-2015",
    LEGACY_MEMORIAL_HEADERS: "memorial-2015-legacy",
    ENSHRINEMENT_HEADERS: "enshrinement-2020",
}
HEADER_ROW = 3
MAX_SHEETS = 16
MAX_PACKAGE_PARTS = 256
MAX_CELL_CHARS = 4096
MERGE_ADDRESS = re.compile(r"([A-Z]{1,3})([1-9][0-9]*):([A-Z]{1,3})([1-9][0-9]*)")


@dataclass(frozen=True)
class MemorialEntry:
    column: str
    relationship: str
    value: str


@dataclass(frozen=True)
class MemorialRow:
    row_number: int
    group_row_number: int
    applicant: str
    dharma_name: str
    declared_count: str
    request: str
    note: str
    payment_confirmation: str
    sequence: str
    entries: tuple[MemorialEntry, ...]
    issues: tuple[str, ...]
    merged_columns: tuple[str, ...]


@dataclass(frozen=True)
class MemorialWorkbook:
    format: str
    sha256: str
    sheet: str
    rows: tuple[MemorialRow, ...]


def workbook_sheets(archive):
    parts = archive.infolist()
    names = {part.filename for part in parts}
    if (len(parts) > MAX_PACKAGE_PARTS or len(parts) != len(names)
            or sum(part.file_size for part in parts) > transfer.MAX_XML):
        raise ValueError("package size")
    if not {"[Content_Types].xml", "_rels/.rels"}.issubset(names):
        raise ValueError("package metadata")

    main = f"{{{transfer.MAIN}}}"
    workbook = transfer.xml_part(archive, "xl/workbook.xml")
    sheets = workbook.findall(f"{main}sheets/{main}sheet")
    if not 0 < len(sheets) <= MAX_SHEETS:
        raise ValueError("sheet count")
    relationships = transfer.xml_part(archive, "xl/_rels/workbook.xml.rels")
    shared_strings = []
    if "xl/sharedStrings.xml" in names:
        shared = transfer.xml_part(archive, "xl/sharedStrings.xml")
        shared_strings = [transfer.spreadsheet_text(item) for item in shared.findall(f"{main}si")]

    visited = set()
    for sheet in sheets:
        sheet_id = sheet.attrib[f"{{{transfer.OFFICE}}}id"]
        relation, = (item for item in relationships if item.get("Id") == sheet_id)
        if relation.get("TargetMode") == "External" or relation.get("Type") != f"{transfer.OFFICE}/worksheet":
            raise ValueError("worksheet relationship")
        target = relation.attrib["Target"]
        path = target.lstrip("/") if target.startswith("/") else f"xl/{target}"
        if path in visited or not re.fullmatch(r"xl/worksheets/[^/]+\.xml", path):
            raise ValueError("worksheet path")
        visited.add(path)
        xml = transfer.xml_part(archive, path)
        rows = list(transfer.sheet_cells(xml, shared_strings))
        if any(len(cell) > MAX_CELL_CHARS for row in rows for cell in row):
            raise ValueError("cell length")
        yield sheet.attrib["name"], xml, rows


def trim_row(row):
    """Remove formatting-only tail cells when matching the known headers."""
    values = tuple(value.strip() for value in row)
    end = len(values)
    while end and not values[end - 1]:
        end -= 1
    return values[:end]


def source_merges(sheet, format_name, row_count):
    main = f"{{{transfer.MAIN}}}"
    merges = {}
    for item in sheet.findall(f"{main}mergeCells/{main}mergeCell"):
        match = MERGE_ADDRESS.fullmatch(item.attrib["ref"])
        if not match:
            raise ValueError("merge address")
        first_column, first_text, last_column, last_text = match.groups()
        first, last = int(first_text), int(last_text)
        if first <= last < HEADER_ROW:
            continue
        if (format_name != "memorial-2015" or first_column != last_column
                or first_column not in {"B", "C", "K"} or not HEADER_ROW < first < last <= row_count):
            raise ValueError("unsupported data merge")
        for number in range(first, last + 1):
            columns = merges.setdefault(number, {})
            if first_column in columns:
                raise ValueError("overlapping column merge")
            columns[first_column] = first
    return merges


def historical_rows(sheet, rows, headers):
    format_name = FORMATS[headers]
    merges = source_merges(sheet, format_name, len(rows))
    groups = {}
    for row_number, columns in merges.items():
        origins = set(columns.values())
        if len(origins) == 1:
            origin = next(iter(origins))
            if rows[row_number - 1] and rows[row_number - 1][0].strip():
                groups.setdefault(origin, set()).add(rows[row_number - 1][0].strip())

    for number, cells in enumerate(rows[HEADER_ROW:], start=HEADER_ROW + 1):
        if not any(value.strip() for value in cells):
            continue
        if any(value.strip() for value in cells[len(headers):]):
            raise ValueError("additional data columns")
        values = cells[:len(headers)] + [""] * (len(headers) - len(cells))
        issues = []
        if headers in (MEMORIAL_HEADERS, LEGACY_MEMORIAL_HEADERS):
            applicant, dharma_name, declared_count = values[:3]
            payment_confirmation = values[10] if headers == MEMORIAL_HEADERS else ""
            if headers == LEGACY_MEMORIAL_HEADERS:
                issues.append("prior-memorial-revision")
            entries = tuple(
                MemorialEntry(chr(65 + index), headers[index], values[index])
                for index in range(3, 10) if values[index].strip()
            )
            columns = merges.get(number, {})
            origins = set(columns.values())
            group_number = next(iter(origins)) if len(origins) == 1 else number
            if len(origins) > 1:
                issues.append("conflicting-merge-groups")
            if len(groups.get(group_number, ())) > 1:
                issues.append("group-names-differ")
            if any(origin != number and values[ord(column) - 65].strip() for column, origin in columns.items()):
                issues.append("merged-cell-has-value")
            if not entries:
                issues.append("missing-memorial-entries")
            sequence = request = note = ""
        else:
            sequence, dharma_name, applicant, request, note = values
            columns = {}
            group_number = number
            declared_count = payment_confirmation = ""
            entries = ()
            if not any(value.strip() for value in values[1:]):
                issues.append("index-only")
            elif not request.strip() and not note.strip():
                issues.append("missing-enshrinement-data")
        if not applicant.strip():
            issues.append("missing-applicant")
        yield MemorialRow(
            number, group_number, applicant, dharma_name, declared_count, request, note,
            payment_confirmation, sequence, entries, tuple(issues), tuple(sorted(columns)),
        )


def parse_memorial_workbook(raw: bytes) -> MemorialWorkbook:
    """Read source cells without inferring identities, transactions, or payments."""
    if not 0 < len(raw) <= transfer.MAX_FILE:
        raise RuleError("5MB 이하의 비어 있지 않은 XLSX 파일을 선택해 주세요.")
    try:
        with ZipFile(BytesIO(raw)) as archive:
            active = [part for part in workbook_sheets(archive) if any(trim_row(row) for row in part[2])]
        (title, xml, rows), = active
        headers = trim_row(rows[HEADER_ROW - 1])
        parsed = tuple(historical_rows(xml, rows, headers))
        if not parsed:
            raise ValueError("no historical records")
        return MemorialWorkbook(FORMATS[headers], sha256(raw).hexdigest(), title, parsed)
    except RuleError:
        raise
    except (BadZipFile, ET.ParseError, ValueError, KeyError, IndexError, RuntimeError, NotImplementedError) as exc:
        raise RuleError("영가위패 또는 위패봉안 자료의 XLSX 양식을 확인해 주세요.") from exc
