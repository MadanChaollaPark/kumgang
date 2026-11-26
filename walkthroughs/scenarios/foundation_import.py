"""관리자가 건너뛴 가족 한 행을 다시 검토해 반영한다."""

import csv
from io import StringIO


IMPORT_PATH = "/admin/import"
FILE_LABEL = "가져올 파일 (CSV 또는 XLSX)"
REPLAY_NOTICE = "이전에 건너뛴 가족입니다."
RETRY_LABEL = "3행 가족 다시 검토"
RETRY_HEADING = "3행 가족만 검토"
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
    (IMPORT_PATH + "#replay", RETRY_LABEL, "button"),
    (IMPORT_PATH + "#replay", "돌아가기", "link"),
    (IMPORT_PATH + "#retry", RETRY_HEADING, "heading"),
    (IMPORT_PATH + "#retry", "3행 가족 처리", None),
    (IMPORT_PATH + "#retry", "새 가족으로 추가", "option"),
    (IMPORT_PATH + "#retry", "선택 검토", "button"),
    (IMPORT_PATH + "#retry-review", RETRY_HEADING, "heading"),
    (IMPORT_PATH + "#retry-review", "확정", "button"),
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


def retry_skipped_family(page, expect, screenshots, ctx):
    upload(page, expect, import_rows(HEAD_ROW, ORIGINAL_ROW))
    confirm(page, expect, added_households=1, added_members=2)
    original_id = exported_family(page, ORIGINAL)["가족번호"]
    source = import_rows(HEAD_ROW, (*CORRECTED_ROW[:-1], original_id))
    upload(page, expect, source)
    page.get_by_label("3행 가족 처리", exact=True).select_option(label="건너뛰기")
    page.get_by_role("button", name="선택 검토", exact=True).click()
    confirm(page, expect, added_households=0, added_members=0)

    page.goto("/chukwon")
    page.get_by_label("검색어", exact=True).fill(HEAD)
    page.get_by_role("button", name="검색", exact=True).click()
    page.get_by_role("link", name=HEAD, exact=True).click()
    page.get_by_role("link", name=f"{HEAD} 가족 수정", exact=True).click()
    page.get_by_label("생년", exact=True).fill("1984")
    page.get_by_role("button", name="저장", exact=True).click()

    upload(page, expect, source)
    row = page.get_by_role("row").filter(has=page.get_by_role("cell", name="3", exact=True))
    expect(row.get_by_role("cell", name="건너뛰기", exact=True)).to_be_visible()
    expect(row.get_by_role("cell", name=REPLAY_NOTICE, exact=True)).to_be_visible()
    counts = page.get_by_role("table").filter(has=page.get_by_role("columnheader", name="건너뛰기", exact=True))
    expect(counts.get_by_role("cell")).to_have_text(["0", "0", "1", "0", "0", "1"])
    page.screenshot(path=screenshots / CAPTURE, full_page=True)

    row.get_by_role("button", name=RETRY_LABEL, exact=True).click()
    expect(page.get_by_role("heading", name=RETRY_HEADING, exact=True)).to_be_visible()
    expect(page.get_by_role("cell", name="2", exact=True)).to_have_count(0)
    page.get_by_label("3행 가족 처리", exact=True).select_option(label="새 가족으로 추가")
    page.get_by_role("button", name="선택 검토", exact=True).click()
    expect(page.get_by_role("heading", name=RETRY_HEADING, exact=True)).to_be_visible()
    expect(page.get_by_role("cell", name="2000", exact=True)).to_be_visible()
    confirm(page, expect, added_households=0, added_members=1)
    saved = exported_family(page, CORRECTED)
    assert (saved["관계"], saved["생년월일"]) == ("외손녀", "2000-02-29")
    assert saved["가족번호"] != original_id
    assert exported_family(page, ORIGINAL)["가족번호"] == original_id
    assert exported_family(page, HEAD)["생년월일"] == "1984-02-29"
    upload(page, expect, source)
    expect(page.get_by_role("cell", name="변경 없음", exact=True)).to_have_count(2)
    expect(page.get_by_role("button", name=RETRY_LABEL, exact=True)).to_have_count(0)


SCENARIOS = (("FOUNDATION. 건너뛴 가족 한 행 다시 검토와 확정", retry_skipped_family, (CAPTURE,)),)
