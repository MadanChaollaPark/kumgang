from hashlib import sha256
from io import BytesIO
import unittest
from zipfile import ZipFile

from kumgang import transfer
from kumgang.local_memorial import (
    ENSHRINEMENT_HEADERS, MEMORIAL_HEADERS, MemorialEntry, parse_memorial_workbook,
)
from kumgang.services import RuleError


def workbook(rows, *, merges=(), extra_sheet="", formula=False):
    memory = BytesIO()
    source = transfer.write_xlsx(rows)
    with ZipFile(BytesIO(source)) as original, ZipFile(memory, "w") as result:
        for filename in original.namelist():
            value = original.read(filename).decode("utf-8")
            if filename == "xl/worksheets/sheet1.xml":
                if merges:
                    ranges = "".join(f'<mergeCell ref="{ref}"/>' for ref in merges)
                    value = value.replace("</worksheet>", f"<mergeCells>{ranges}</mergeCells></worksheet>")
                if formula:
                    value = value.replace('<c r="A4"><v>', '<c r="A4"><f>1+1</f><v>')
            elif filename == "xl/workbook.xml" and extra_sheet:
                value = value.replace("</sheets>", '<sheet name="Sheet2" sheetId="2" r:id="rId2"/></sheets>')
            elif filename == "xl/_rels/workbook.xml.rels" and extra_sheet:
                relation = (f'<Relationship Id="rId2" Type="{transfer.OFFICE}/worksheet" '
                            'Target="/xl/worksheets/sheet2.xml"/>')
                value = value.replace("</Relationships>", f"{relation}</Relationships>")
            result.writestr(filename, value)
        if extra_sheet:
            result.writestr("xl/worksheets/sheet2.xml", f'<worksheet xmlns="{transfer.MAIN}">'
                            f'<sheetData>{extra_sheet}</sheetData></worksheet>')
    return memory.getvalue()


class LocalMemorialTests(unittest.TestCase):
    def test_preserves_raw_names_relationship_text_and_excel_merge_origin(self):
        raw = workbook(
            [["가상 위패 명단"], [], MEMORIAL_HEADERS,
             ["가상가", "가상법명", 3, " 가상 망자 한 분 ", "", "가상 망자 두 분", "", "", "", "", "보류"],
             ["가상나", "", "", "", "가상 망자 세 분"], [],
             ["가상다", "", "", "", "", "", "", "", "", "검토용 자유기재"]],
            merges=("A1:K1", "B4:B5", "C4:C5", "K4:K5"), extra_sheet=" ",
        )
        result = parse_memorial_workbook(raw)
        self.assertEqual((result.format, result.sha256, result.sheet),
                         ("memorial-2015", sha256(raw).hexdigest(), "자료"))
        root, continuation, single = result.rows
        self.assertEqual((root.row_number, continuation.row_number, single.row_number), (4, 5, 7))
        self.assertEqual((root.group_row_number, continuation.group_row_number, single.group_row_number), (4, 4, 7))
        self.assertEqual((root.applicant, continuation.applicant), ("가상가", "가상나"))
        self.assertEqual(root.issues, ("group-names-differ",))
        self.assertEqual(continuation.issues, ("group-names-differ",))
        self.assertEqual((root.dharma_name, root.declared_count, root.payment_confirmation), ("가상법명", "3", "보류"))
        self.assertEqual((continuation.dharma_name, continuation.declared_count, continuation.payment_confirmation),
                         ("", "", ""))
        self.assertEqual(root.merged_columns, ("B", "C", "K"))
        self.assertEqual(root.entries, (MemorialEntry("D", "엄부", " 가상 망자 한 분 "),
                                        MemorialEntry("F", "조부", "가상 망자 두 분")))
        self.assertEqual(continuation.entries, (MemorialEntry("E", "자모", "가상 망자 세 분"),))
        self.assertEqual(single.entries, (MemorialEntry("J", "기타", "검토용 자유기재"),))

    def test_preserves_incomplete_enshrinement_lines_for_review(self):
        raw = workbook([["가상 위패봉안"], [], ENSHRINEMENT_HEADERS,
                        ["001", "가상법명", "가상가", "두 위", "비고는 원문 그대로"],
                        ["002"], ["003", "", "가상나"], ["004", "", "", "가상 기재"]])
        result = parse_memorial_workbook(raw)
        self.assertEqual(result.format, "enshrinement-2020")
        full, index_only, without_details, without_name = result.rows
        self.assertEqual((full.sequence, full.applicant, full.request, full.note),
                         ("001", "가상가", "두 위", "비고는 원문 그대로"))
        self.assertEqual(full.issues, ())
        self.assertEqual(index_only.issues, ("index-only", "missing-applicant"))
        self.assertEqual(without_details.issues, ("missing-enshrinement-data",))
        self.assertEqual(without_name.issues, ("missing-applicant",))
        self.assertFalse(any(row.entries for row in result.rows))

    def test_reports_conflicting_merge_roots_without_reassigning_row(self):
        raw = workbook([["가상 문서"], [], MEMORIAL_HEADERS,
                        ["가상가", "법명", 1, "첫 원문"], ["가상나", "", 2, "둘째 원문"],
                        ["가상다", "", "", "셋째 원문"]], merges=("B4:B5", "C5:C6"))
        contested = parse_memorial_workbook(raw).rows[1]
        self.assertEqual((contested.group_row_number, contested.applicant), (5, "가상나"))
        self.assertIn("conflicting-merge-groups", contested.issues)

    def test_rejects_unmapped_workbooks_additional_data_sheets_and_formulas(self):
        rows = [["가상 문서"], [], ENSHRINEMENT_HEADERS, [1, "", "가상가"]]
        for raw in (b"not-a-workbook", workbook([["다른 제목"]]),
                    workbook(rows, extra_sheet='<row r="1"><c r="A1"><v>1</v></c></row>'),
                    workbook(rows, formula=True),
                    workbook(rows[:3] + [[1, "", "가상가", "", "", "지원하지 않는 열"]])):
            with self.subTest(raw_size=len(raw)), self.assertRaises(RuleError):
                parse_memorial_workbook(raw)


if __name__ == "__main__":
    unittest.main()
