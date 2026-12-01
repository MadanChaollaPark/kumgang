"""Review, reject a stale selection, remove, and restore fictional ledger rows."""

import re
from urllib.parse import urlencode


def selected_ledger_journey(page, expect, screenshots, ctx):
    page.goto("/ledger/report")
    day = page.locator("header time").get_attribute("datetime")
    report = f"/ledger/report?date={day}"
    page.goto(report)
    master = page.get_by_label("이 페이지의 처리 가능한 거래 모두 선택", exact=True)
    review = page.get_by_role("button", name="선택 거래 검토", exact=True)
    expect(review).to_be_disabled()
    master.check()
    count = page.locator('[form="ledger-selected"][name="ledger_ids"]').count()
    assert count >= 2
    expect(page.locator("[data-ledger-batch-count]")).to_have_text(f"{count}건 선택")
    page.get_by_label("선택 거래 처리", exact=True).select_option("delete")
    review.click()
    expect(page.get_by_role("heading", name="선택 거래 검토")).to_be_visible()

    second_tab = page.context.new_page()
    try:
        second_tab.goto(report)
        second_tab.get_by_role("link", name="수정", exact=True).first.click()
        second_tab.get_by_label("내역", exact=True).fill("가상 동시 편집")
        second_tab.get_by_role("button", name="저장", exact=True).click()
        expect(second_tab.get_by_role("status")).to_have_text("수입지출 내역을 저장했습니다.")
    finally:
        second_tab.close()
    page.get_by_label("선택 거래와 처리 내용을 확인했습니다", exact=True).check()
    page.get_by_role("button", name="선택 거래 확정", exact=True).click()
    expect(page.get_by_role("alert")).to_contain_text("검토한 뒤 선택한 거래")

    page.get_by_role("link", name="돌아가기", exact=True).click()
    master.check()
    page.get_by_label("선택 거래 처리", exact=True).select_option("delete")
    review.click()
    expect(page.get_by_text(re.compile(rf"삭제내역으로 이동 · {count}건"))).to_be_visible()
    page.screenshot(path=screenshots / "k23_batch_review.png", full_page=True)
    page.get_by_label("선택 거래와 처리 내용을 확인했습니다", exact=True).check()
    page.get_by_role("button", name="선택 거래 확정", exact=True).click()
    expect(page.get_by_role("status")).to_have_text("선택한 거래를 삭제내역으로 이동했습니다.")

    page.goto("/ledger/report?" + urlencode({"date": day, "status": "삭제"}))
    master.check()
    review.click()
    expect(page.get_by_text(re.compile(rf"삭제 취소·복원 · {count}건"))).to_be_visible()
    page.get_by_label("선택 거래와 처리 내용을 확인했습니다", exact=True).check()
    page.get_by_role("button", name="선택 거래 확정", exact=True).click()
    expect(page.get_by_role("status")).to_have_text("선택한 거래를 복원했습니다.")
    page.screenshot(path=screenshots / "k23_batch_restored.png", full_page=True)


SCENARIOS = (
    ("K23. 선택 거래 검토·동시 정정·삭제 복원", selected_ledger_journey,
     ("k23_batch_review.png", "k23_batch_restored.png")),
)
