"""Keep both checked 2015 lantern worksheet layouts as historical source rows."""

from dataclasses import dataclass
from hashlib import sha256
from math import isfinite
import re

from . import transfer
from .local_memorial import MemorialRow, MemorialWorkbook
from .services import RuleError


FAMILY_COUNTS = ("no", "신도명", "불명", "가족등", "영가등", "금액", "입금일", "비고")
LANTERN_NUMBERS = ("no", "신도명", "불명", "등번호", "", "입금일", "금액", "비고")
SUBHEADERS = ("", "", "", "가족", "영가", "", "", "")
TITLE = re.compile(r"[0-9]{4}년초파일등접수현황")
MAX_ROWS_PER_SHEET = 5000


@dataclass(frozen=True)
class LanternCell:
    column: str
    label: str
    value: str


@dataclass(frozen=True)
class LanternRow(MemorialRow):
    source_sheet: str
    source_line: int
    source_cells: tuple[LanternCell, ...]


def headings(sheet, row):
    return tuple(str(value).strip().casefold() for value in sheet.row_values(row))


def layout(sheet):
    title = re.sub(r"\s+", "", str(sheet.cell_value(0, 0)))
    if not TITLE.fullmatch(title) or sheet.ncols != 8 or not 4 < sheet.nrows <= MAX_ROWS_PER_SHEET:
        raise ValueError("worksheet title or dimensions")
    if headings(sheet, 3) == FAMILY_COUNTS:
        return "counts", ("번호", *FAMILY_COUNTS[1:]), (1, 2)
    if headings(sheet, 2) == LANTERN_NUMBERS and headings(sheet, 3) == SUBHEADERS:
        return "numbers", ("번호", "신도명", "불명", "가족 등번호", "영가 등번호",
                           "입금일", "금액", "비고"), (1,)
    raise ValueError("worksheet headings")


def cell_value(cell, workbook, reader):
    if cell.ctype in (reader.XL_CELL_EMPTY, reader.XL_CELL_BLANK):
        return ""
    if cell.ctype == reader.XL_CELL_DATE:
        date = reader.xldate_as_datetime(cell.value, workbook.datemode)
        return date.isoformat() if (date.hour or date.minute or date.second or date.microsecond) else date.date().isoformat()
    if cell.ctype == reader.XL_CELL_NUMBER:
        if not isfinite(cell.value):
            raise ValueError("invalid number")
        return str(int(cell.value)) if cell.value.is_integer() else repr(cell.value)
    if cell.ctype == reader.XL_CELL_ERROR:
        return reader.error_text_from_code.get(cell.value, f"오류 {cell.value}")
    text = str(cell.value)
    if len(text) > 4096:
        raise ValueError("cell text length")
    return text


def source_row(sheet, number, values, labels, index, issues):
    key = index * MAX_ROWS_PER_SHEET + number
    cells = tuple(LanternCell(chr(ord("A") + i), labels[i], value)
                  for i, value in enumerate(values) if value.strip())
    return LanternRow(
        row_number=key, group_row_number=key, applicant=values[1], dharma_name=values[2],
        declared_count="", request="", note=values[7], payment_confirmation="", sequence=values[0],
        entries=(), issues=tuple(issues), merged_columns=(), source_sheet=sheet.name,
        source_line=number, source_cells=cells,
    )


def read_sheet(sheet, workbook, reader, index):
    kind, labels, note_rows = layout(sheet)
    rows = []
    for r in note_rows:
        values = tuple(cell_value(cell, workbook, reader) for cell in sheet.row(r))
        if any(value.strip() for value in values):
            rows.append(source_row(sheet, r + 1, values, ("시트 메모",) * 8, index, ["sheet-note"]))
    for r in range(4, sheet.nrows):
        cells = sheet.row(r)
        values = tuple(cell_value(cell, workbook, reader) for cell in cells)
        if not any(value.strip() for value in values):
            continue
        issues = []
        if values[0].strip() and not any(value.strip() for value in values[1:]):
            issues.append("number-only")
        elif not values[1].strip():
            issues.append("missing-applicant")
        if any(cell.ctype == reader.XL_CELL_ERROR for cell in cells):
            issues.append("cell-error")
        rows.append(source_row(sheet, r + 1, values, labels, index, issues))
    return kind, rows


def parse_lantern_workbook(raw):
    if not raw or len(raw) > transfer.MAX_FILE:
        raise RuleError("등 접수 대장 사본은 5MB까지 이관할 수 있습니다.")
    try:
        import xlrd
    except ImportError as exc:
        raise RuleError("XLT 또는 XLS 형식을 읽으려면 xlrd 2.0.2가 필요합니다.") from exc
    try:
        book = xlrd.open_workbook(file_contents=raw, on_demand=True)
        try:
            if not 0 < book.nsheets <= 8:
                raise ValueError("worksheet count")
            rows, sheet_names, layouts = [], [], set()
            for index, sheet in enumerate(book.sheets()):
                if not sheet.nrows:
                    continue
                kind, source_rows = read_sheet(sheet, book, xlrd, index)
                if kind in layouts:
                    raise ValueError("duplicate worksheet layout")
                layouts.add(kind)
                rows.extend(source_rows)
                sheet_names.append(sheet.name)
            if not rows:
                raise ValueError("workbook has no source rows")
            return MemorialWorkbook("lantern-register", sha256(raw).hexdigest(), " · ".join(sheet_names), tuple(rows))
        finally:
            book.release_resources()
    except (ValueError, IndexError, OverflowError, OSError, xlrd.XLRDError) as exc:
        raise RuleError("등 접수 대장 사본의 시트와 열 구성을 확인해 주세요.") from exc
