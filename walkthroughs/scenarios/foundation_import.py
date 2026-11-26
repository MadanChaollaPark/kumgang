"""관리자가 건너뛴 가족을 다시 확인하고 정정한 CSV를 반영한다."""

import csv
from io import StringIO


IMPORT_PATH = "/admin/import"
FILE_LABEL = "가져올 파일 (CSV 또는 XLSX)"
REPLAY_NOTICE = "이전에 건너뛴 가족입니다. 파일에서 가족 정보를 수정한 뒤 다시 올려 주세요."
CAPTURE = "foundation_skip_replay.png"
LABELS = (
    (IMPORT_PATH, FILE_LABEL, None),
    (IMPORT_PATH, "검토 시작", "button"),
    (IMPORT_PATH + "#ambiguous", "3행 가족 처리", None),
    (IMPORT_PATH + "#ambiguous", "건너뛰기", "option"),
    (IMPORT_PATH + "#ambiguous", "선택 검토", "button"),
    (IMPORT_PATH + "#review", "확정", "button"),
    (IMPORT_PATH + "#replay", "자료 가져오기 검토", "heading"),
    (IMPORT_PATH + "#replay", "건너뛰기", "columnheader"),
    (IMPORT_PATH + "#replay", "건너뛰기", "cell"),
    (IMPORT_PATH + "#replay", REPLAY_NOTICE, "cell"),
    (IMPORT_PATH + "#replay", "돌아가기", "link"),
    (IMPORT_PATH + "#result", "가져오기 대조 결과", "heading"),
    (IMPORT_PATH + "#result", "축원 세대", "cell"),
    (IMPORT_PATH + "#result", "가족", "cell"),
    (IMPORT_PATH + "#result", "신도 CSV 내보내기", "link"),
)
HEAD = "가상 이관 대주"
ORIGINAL = "가상 기존 가족"
CORRECTED = "가상 이관 가족"
NUMBER = "876543"
MOBILE = "010-0000-8765"
HEAD_ROW = (NUMBER, HEAD, MOBILE, HEAD, "본인", "1980-02-29", "양", "")
ORIGINAL_ROW = (NUMBER, HEAD, MOBILE, ORIGINAL, "배우자", "1984-03-10", "양", "")
CORRECTED_ROW = (NUMBER, HEAD, MOBILE, CORRECTED, "외손녀", "2000-02-29", "양", "")
HEADERS = ("축원번호", "대주", "휴대전화", "성명", "관계", "생년월일", "음양", "가족번호")


def import_rows(*rows):
    output = StringIO(newline="")
    csv.writer(output).writerows((HEADERS, *rows))
    return output.getvalue().encode("utf-8-sig")


def upload(page, expect, data):
    page.goto(IMPORT_PATH)
    page.get_by_label(FILE_LABEL, exact=True).set_input_files(
        {"name": "fictional.csv", "mimeType": "text/csv", "buffer": data})
    page.get_by_role("button", name="검토 시작", exact=True).click()
    expect(page.get_by_role("heading", name="자료 가져오기 검토", exact=True)).to_be_visible()


def confirm(page, expect, *, added_households, added_members):
    page.get_by_role("button", name="확정", exact=True).click()
    expect(page.get_by_role("heading", name="가져오기 대조 결과", exact=True)).to_be_visible()
    for label, added in (("축원 세대", added_households), ("가족", added_members)):
        row = page.get_by_role("row").filter(has=page.get_by_role("cell", name=label, exact=True))
        _, before, expected, actual = row.get_by_role("cell").all_text_contents()
        assert int(before) + added == int(expected) == int(actual), (label, before, expected, actual)


def exported_family(page, name):
    with page.expect_download() as downloaded:
        page.get_by_role("link", name="신도 CSV 내보내기", exact=True).click()
    with downloaded.value.path().open(encoding="utf-8-sig", newline="") as source:
        row, = (row for row in csv.DictReader(source) if row["축원번호"] == NUMBER and row["성명"] == name)
    return row


def skip_replay_and_correct(page, expect, screenshots, ctx):
    upload(page, expect, import_rows(HEAD_ROW, ORIGINAL_ROW))
    confirm(page, expect, added_households=1, added_members=2)
    original_id = exported_family(page, ORIGINAL)["가족번호"]
    source = import_rows(HEAD_ROW, (*CORRECTED_ROW[:-1], original_id))
    upload(page, expect, source)
    page.get_by_label("3행 가족 처리", exact=True).select_option(label="건너뛰기")
    page.get_by_role("button", name="선택 검토", exact=True).click()
    confirm(page, expect, added_households=0, added_members=0)

    upload(page, expect, source)
    row = page.get_by_role("row").filter(has=page.get_by_role("cell", name="3", exact=True))
    expect(row.get_by_role("cell", name="건너뛰기", exact=True)).to_be_visible()
    expect(row.get_by_role("cell", name=REPLAY_NOTICE, exact=True)).to_be_visible()
    counts = page.get_by_role("table").filter(has=page.get_by_role("columnheader", name="건너뛰기", exact=True))
    expect(counts.get_by_role("cell")).to_have_text(["0", "0", "1", "0", "0", "1"])
    page.screenshot(path=screenshots / CAPTURE, full_page=True)

    corrected = import_rows(HEAD_ROW, CORRECTED_ROW)
    upload(page, expect, corrected)
    confirm(page, expect, added_households=0, added_members=1)
    saved = exported_family(page, CORRECTED)
    assert (saved["관계"], saved["생년월일"]) == ("외손녀", "2000-02-29")
    assert saved["가족번호"] != original_id
    upload(page, expect, corrected)
    expect(page.get_by_role("cell", name="변경 없음", exact=True)).to_have_count(2)


SCENARIOS = (("FOUNDATION. 가족 건너뛰기 재검토와 파일 정정", skip_replay_and_correct, (CAPTURE,)),)
