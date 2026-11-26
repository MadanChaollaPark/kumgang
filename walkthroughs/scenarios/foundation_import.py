"""Fictional CSV reconciliation and family-link preservation in the browser."""

import sys
from pathlib import Path


LABELS = (
    ("/admin/import", "가져올 파일 (CSV 또는 XLSX)", None),
    ("/admin/import", "검토 시작", "button"),
    ("/admin/import#ambiguous", "3행 가족 처리", None),
    ("/admin/import#ambiguous", "건너뛰기", "option"),
    ("/admin/import#ambiguous", "선택 검토", "button"),
    ("/admin/import#review", "확정", "button"),
    ("/admin/import#result", "가져오기 대조 결과", "heading"),
    ("/admin/import#replay", "자료 가져오기 검토", "heading"),
    ("/admin/import#replay", "검토 집계", "heading"),
    ("/admin/import#replay", "이전에 건너뛴 가족", "cell"),
)


def skip_replay(page, expect, screenshots, ctx):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "prototype"))
    from kumgang import transfer

    head = "가상연꽃"
    sponsor = "가상솔잎"
    incoming = "가상해오름"
    spirit = "가상봄빛 영가"
    mobile = "010-0000-6410"
    address = "가상시 연꽃로 11"

    page.goto("/chukwon/new")
    page.get_by_label("대주 성명", exact=True).fill(head)
    page.get_by_label("휴대전화", exact=True).fill(mobile)
    page.get_by_label("도로명주소", exact=True).fill("가상시 연꽃로 10")
    page.get_by_label("대주 성명", exact=True).press("Enter")
    expect(page.get_by_role("status")).to_have_text("축원을 저장했습니다.")
    household_path = page.url.split("?", 1)[0]
    number, _, _ = page.locator(".record-line strong").inner_text().partition(" · ")

    page.get_by_role("link", name="가족입력", exact=True).click()
    page.get_by_label("성명", exact=True).fill(sponsor)
    relation = page.get_by_label("관계", exact=True)
    relation.fill("자")
    relation.press("Enter")
    expect(page.get_by_role("status")).to_have_text("가족 정보를 저장했습니다.")
    sponsor_path = page.get_by_role("link", name=f"{sponsor} 가족 수정", exact=True).get_attribute("href")
    member_id = sponsor_path.rsplit("/", 1)[1]

    page.get_by_role("link", name="영가입력", exact=True).click()
    name = page.get_by_label("영가명", exact=True)
    name.fill(spirit)
    page.get_by_label("복위", exact=True).select_option(label=sponsor)
    name.press("Enter")
    expect(page.get_by_role("status")).to_have_text("영가 정보를 저장했습니다.")

    shared = (number, head, mobile, address)
    rows = [("축원번호", "대주", "휴대전화", "도로명주소", "성명", "관계", "가족번호"),
            (*shared, head, "본인", ""), (*shared, incoming, "자", member_id)]
    data = transfer.write_csv(rows)

    def upload(payload):
        page.goto("/admin/import")
        file = page.get_by_label("가져올 파일 (CSV 또는 XLSX)", exact=True)
        expect(file).to_be_focused()
        file.set_input_files({"name": "fictional-family.csv", "mimeType": "text/csv", "buffer": payload})
        page.get_by_role("button", name="검토 시작", exact=True).click()
        expect(page.get_by_role("heading", name="자료 가져오기 검토", exact=True)).to_be_visible()

    def row_with(text):
        return page.get_by_role("row").filter(has=page.get_by_role("cell", name=text, exact=True))

    upload(data)
    conflict = row_with("가족번호가 같은 다른 사람일 수 있습니다.")
    expect(conflict.get_by_role("cell", name="검토 필요", exact=True)).to_be_visible()
    expect(conflict.get_by_role("cell", name="연결된 영가 (복위)", exact=True)).to_be_visible()
    page.get_by_label("3행 가족 처리", exact=True).select_option(label="건너뛰기")
    page.get_by_role("button", name="선택 검토", exact=True).click()
    page.get_by_role("button", name="확정", exact=True).click()
    expect(page.get_by_role("heading", name="가져오기 대조 결과", exact=True)).to_be_visible()
    expect(page.get_by_role("status")).to_have_text(f"변경한 축원번호 {number}")

    upload(data)
    skipped = row_with("이전에 건너뛴 가족")
    expect(skipped.get_by_role("cell", name="3", exact=True)).to_be_visible()
    expect(skipped.get_by_role("cell", name="건너뛰기", exact=True)).to_be_visible()
    expect(row_with("이전에 반영된 행(이후 수정 유지)").get_by_role("cell", name="변경 없음", exact=True)).to_be_visible()
    count_table = page.get_by_role("table").filter(has=page.get_by_role("columnheader", name="건너뛰기", exact=True))
    expect(count_table.get_by_role("cell")).to_have_text(["0", "0", "1", "0", "0", "1"])
    page.screenshot(path=screenshots / "foundation_skip_replay.png", full_page=True)
    page.get_by_role("button", name="확정", exact=True).click()
    expect(page.get_by_role("heading", name="가져오기 대조 결과", exact=True)).to_be_visible()
    expect(page.get_by_role("status")).to_have_text("변경한 축원번호 변경 없음")

    page.goto(household_path)
    expect(page.get_by_label("도로명주소", exact=True)).to_have_value(address)
    expect(page.locator("#family").get_by_role("cell", name=incoming, exact=True)).to_have_count(0)
    expect(row_with(spirit).get_by_role("cell", name=sponsor, exact=True)).to_be_visible()

    rows[2] = (*shared, incoming, "자", "")
    corrected = transfer.write_csv(rows)
    upload(corrected)
    page.get_by_role("button", name="확정", exact=True).click()
    expect(page.get_by_role("heading", name="가져오기 대조 결과", exact=True)).to_be_visible()
    _, before, expected, actual = row_with("가족").get_by_role("cell").all_text_contents()
    assert int(before) + 1 == int(expected) == int(actual), (before, expected, actual)
    page.goto(household_path)
    expect(page.locator("#family").get_by_role("cell", name=incoming, exact=True)).to_be_visible()
    expect(row_with(spirit).get_by_role("cell", name=sponsor, exact=True)).to_be_visible()

    upload(corrected)
    expect(count_table.get_by_role("cell")).to_have_text(["0", "0", "2", "0", "0", "0"])


SCENARIOS = (("FOUNDATION. 가족 가져오기 건너뛰기·재검토·정정", skip_replay, ("foundation_skip_replay.png",)),)
