from contextlib import closing
from importlib.util import find_spec
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import patch

PROTOTYPE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROTOTYPE))

from kumgang import local_lantern
from kumgang.services import RuleError


class Sheet:
    def __init__(self, name, rows):
        self.name = name
        self.nrows = len(rows)
        self.ncols = 8
        self.cells = [list(row) + [""] * (8 - len(row)) for row in rows]

    def row_values(self, row):
        return self.cells[row]

    def cell_value(self, row, column):
        return self.cells[row][column]

    def row(self, index):
        return [SimpleNamespace(value=value, ctype=2 if isinstance(value, float) else (1 if value else 6))
                for value in self.cells[index]]


@unittest.skipUnless(find_spec("xlrd"), "legacy worksheet reader is optional")
class LanternWorkbookTests(unittest.TestCase):
    def read(self, source_sheets):
        class Workbook:
            nsheets = len(source_sheets)
            datemode = 0

            def sheets(self):
                return source_sheets

            def release_resources(self):
                pass

        with patch("xlrd.open_workbook", return_value=Workbook()):
            return local_lantern.parse_lantern_workbook(b"fictional legacy workbook")

    def test_preserves_both_worksheet_layouts_and_unassigned_serial_numbers(self):
        title = ("2015년 초파일 등 접수 현황",)
        counts = Sheet("가상 수량", [
            title, (), ("", "", "", "", "", "원본 메모"),
            local_lantern.FAMILY_COUNTS, (1.0, "가상 신도", "가상 불명", 2.0, 1.0, 90000.0), (2.0,),
        ])
        numbers = Sheet("가상 등번호", [
            title, (), local_lantern.LANTERN_NUMBERS, local_lantern.SUBHEADERS,
            (1.0, "가상 신도", "가상 불명", 4.0, 8.0),
        ])
        result = self.read([counts, numbers])
        self.assertEqual(result.format, "lantern-register")
        self.assertEqual(len(result.rows), 4)
        self.assertEqual(result.rows[0].issues, ("sheet-note",))
        self.assertEqual(result.rows[2].issues, ("number-only",))
        self.assertNotEqual(result.rows[1].row_number, result.rows[3].row_number)
        self.assertEqual(result.rows[1].source_line, result.rows[3].source_line)
        self.assertEqual(result.rows[1].dharma_name, "가상 불명")
        self.assertEqual(result.rows[1].source_cells[-1].value, "90000")
        self.assertEqual(result.rows[3].source_cells[-1].label, "영가 등번호")

    def test_rejects_other_layouts_and_duplicated_sections(self):
        data = [("2015년 초파일 등 접수 현황",), (), (), local_lantern.FAMILY_COUNTS, (1.0, "가상")]
        with self.assertRaisesRegex(RuleError, "시트"):
            self.read([Sheet("가상", data), Sheet("중복", data)])
        with self.assertRaisesRegex(RuleError, "열 구성"):
            self.read([Sheet("기타", [("다른 문서",), *data[1:]])])
