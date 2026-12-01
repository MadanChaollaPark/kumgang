"""가상 자료로 종무실 업무를 실행하고 각 단계의 화면을 기록한다."""

from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from hashlib import sha256
from importlib.util import module_from_spec, spec_from_file_location
import os
from pathlib import Path
import re
import secrets
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import monotonic, sleep, time
from types import SimpleNamespace
from urllib.error import URLError
from urllib.request import ProxyHandler, build_opener

WALKTHROUGHS = Path(__file__).resolve().parent
ROOT = WALKTHROUGHS.parent
SCREENSHOTS = WALKTHROUGHS / "screenshots"
KST = timezone(timedelta(hours=9))
IMPORT_NAME = "가상 가져오기대주"
IMPORT_MOBILE = "010-0000-7240"
LOG_FILE = WALKTHROUGHS / "output.log"

REQUIRED_LABELS = tuple(
    (path, label, None) for path, labels in (
        ("/chukwon/new", ("대주 성명", "신도 구분", "도로명주소", "상세주소", "우편번호", "주소불명", "문자 수신 동의")),
        ("/chukwon/1/member/new", ("성명", "관계", "생년", "생월", "생일")),
        ("/chukwon/1/spirit/new", ("영가명", "본관", "성별", "복위와의 관계", "복위")),
        ("/intake", ("성명", "행사")),
        ("/intake?household=25&event={event}", ("동참금 (원)", "입금액 (원)", "입금 내역")),
        ("/intake/{registration}/pay", ("금액 (원)", "내역")),
        ("/ledger", ("날짜",)),
        ("/ledger/new", ("날짜", "수입/지출", "계정명(목)", "금액 (원)", "축원", "내역")),
        ("/receipts/new", ("축원", "기부 연도")),
        ("/receipts/new?household=1&year=2026", ("{day} 시주금 선택",)),
        ("/print", ("대상", "양식")),
    ) for label in labels
) + (
    ("/login", "아이디", None), ("/login", "비밀번호", None),
    ("/login", "로그인", "button"), ("/login", "로그인", "heading"),
    ("/ledger/new#viewer", "저장", "button"),
    ("/ledger/new#denied", "이 작업을 할 권한이 없습니다.", "alert"),
    ("/ledger/new#denied", "로그아웃", "button"),
    ("/admin/audit", "감사 기록", "heading"),
    ("/admin/audit", "시간", "columnheader"), ("/admin/audit", "작업자", "columnheader"),
    ("/admin/audit", "작업", "columnheader"),
    ("/admin/audit", "ledger_editor", "cell"), ("/admin/audit", "access.denied", "cell"),
    ("/admin/audit", "login.success", "cell"),
    ("/admin/import", "가져올 파일 (CSV 또는 XLSX)", None),
    ("/admin/import", "검토 시작", "button"),
    ("/admin/import#ambiguous", "자료 가져오기 검토", "heading"),
    ("/admin/import#ambiguous", "검토 필요", "cell"),
    ("/admin/import#ambiguous", "2행 처리", None),
    ("/admin/import#ambiguous", "새 세대", "option"),
    ("/admin/import#ambiguous", "선택 검토", "button"),
    ("/admin/import#review", "확정", "button"),
    ("/admin/import#result", "가져오기 대조 결과", "heading"),
    ("/admin/import#result", "축원 세대", "cell"), ("/admin/import#result", "가족", "cell"),
    ("/admin/import#result", "신도 Excel 내보내기", "link"),
    ("/receipts?household=1", "{receipt_no} 명세서 선택", None),
    ("/receipts?household=1", "기부자별 발급명세서", "button"),
    ("/receipts/statement?ids={receipt_id}", "기부자별 발급명세서 미리보기", "heading"),
    ("/receipts/statement?ids={receipt_id}", "발급 합계", "group"),
    ("/receipts/statement?ids={receipt_id}", "돌아가기", "link"),
    ("/receipts?household=1", "{receipt_no}", "link"),
    ("/receipts/{receipt_id}/print", "취소 사유", None),
    ("/receipts/{receipt_id}/print", "영수증 취소", "button"),
    ("/receipts/{receipt_id}/print?notice=receipt-voided", "기부금영수증을 취소했습니다.", "status"),
    ("/receipts/new?household=1&year=2026", "기부 내용 검토", "button"),
    ("/receipts?household=1", "{reissued_no} 명세서 선택", None),
    ("/receipts/statement?ids={receipt_id}&ids={reissued_id}", "취소된 발급", "heading"),
    ("/receipts/statement?ids={receipt_id}&ids={reissued_id}", "{receipt_no}", "cell"),
)


class EnvironmentUnavailable(RuntimeError):
    pass


class ScenarioInterrupted(RuntimeError):
    pass


def log(message):
    stamp = datetime.now(KST).strftime("%Y-%m-%d %H:%M:%S")
    line = f"[{stamp} KST] {message}"
    print(line, flush=True)
    if LOG_FILE is not None:
        with LOG_FILE.open("a", encoding="utf-8") as output:
            output.write(line + "\n")


def ready_url(server, startup_log):
    opener = build_opener(ProxyHandler({}))
    deadline = monotonic() + 10
    while monotonic() < deadline:
        output = startup_log.read_text(encoding="utf-8")
        if server.poll() is not None:
            if "Operation not permitted" in output or "Permission denied" in output:
                raise EnvironmentUnavailable("이 실행 환경에서 로컬 서버를 시작할 수 없습니다.")
            raise RuntimeError(f"시제품 시작 실패 (종료 {server.returncode})\n{output.strip()}")
        match = re.search(r"http://127\.0\.0\.1:([0-9]+)", output)
        if match:
            url = match[0]
            try:
                with opener.open(url, timeout=1) as response:
                    if response.status == 200:
                        return url
            except (OSError, URLError):
                pass
        sleep(0.1)
    raise RuntimeError(f"제한 시간 내에 시제품 응답을 받지 못했습니다.\n{output.strip()}")


@contextmanager
def local_app():
    with TemporaryDirectory(prefix=".app-", dir=WALKTHROUGHS) as temp:
        temp = Path(temp)
        startup_log = temp / "server.log"
        database = str(temp / "walkthrough.db")
        entry = [sys.executable, str(ROOT / "prototype" / "run.py"), "--db", database]
        env = {**os.environ, "PYTHONIOENCODING": "utf-8"}
        admin_password = secrets.token_urlsafe(16)
        viewer_password = secrets.token_urlsafe(16)
        env["KUMGANG_ADMIN_PASSWORD"] = admin_password
        with startup_log.open("w", encoding="utf-8") as output:
            server = subprocess.Popen(
                [*entry, "--port", "0", "--reset"],
                cwd=ROOT, stdout=output, stderr=subprocess.STDOUT, env=env
            )
        try:
            base_url = ready_url(server, startup_log)
            subprocess.run([*entry, "--add-user", "viewer", "--role", "조회", "--actor", "admin"], cwd=ROOT,
                           env={**env, "KUMGANG_NEW_PASSWORD": viewer_password,
                                "KUMGANG_ACTOR_PASSWORD": admin_password},
                           capture_output=True, encoding="utf-8", check=True, timeout=10)
            yield base_url, admin_password, viewer_password
        finally:
            if server.poll() is None:
                server.terminate()
                try:
                    server.wait(timeout=4)
                except subprocess.TimeoutExpired:
                    server.kill()
                    server.wait(timeout=4)


def new_household(page, expect, screenshots):
    page.goto("/chukwon/new")
    head = page.get_by_label("대주 성명", exact=True)
    expect(head).to_be_focused()
    expect(page.get_by_label("주소불명", exact=True)).not_to_be_checked()
    expect(page.get_by_label("문자 수신 동의", exact=True)).not_to_be_checked()
    head.fill("가상별가람")
    head.press("Tab")
    expect(page.get_by_label("신도 구분", exact=True)).to_be_focused()
    page.get_by_label("도로명주소", exact=True).fill("가상시 연꽃로 640")
    page.get_by_label("상세주소", exact=True).fill("가상동 101호")
    postal_code = page.get_by_label("우편번호", exact=True)
    postal_code.fill("00640")
    postal_code.press("Enter")
    expect(page.get_by_role("status")).to_have_text("축원을 저장했습니다.")
    expect(page.get_by_role("heading", name="축원문", exact=True)).to_be_visible()
    expect(page.locator("#family")).to_contain_text("가상별가람")
    page.screenshot(path=screenshots / "a_household.png", full_page=True)

    page.get_by_role("link", name="가족입력", exact=True).click()
    member = page.get_by_label("성명", exact=True)
    expect(member).to_be_focused()
    member.fill("가상봄나리")
    member.press("Tab")
    dharma_name = page.get_by_label("법명(불명)", exact=True)
    expect(dharma_name).to_be_focused()
    dharma_name.fill("가상명연")
    dharma_name.press("Tab")
    relation = page.get_by_label("관계", exact=True)
    expect(relation).to_be_focused()
    relation.fill("배우자")
    page.get_by_label("생년", exact=True).fill("1988")
    page.get_by_label("생월", exact=True).fill("5")
    page.get_by_label("생일", exact=True).fill("14")
    relation.press("Enter")
    expect(page.get_by_role("status")).to_have_text("가족 정보를 저장했습니다.")
    expect(page.locator("#family")).to_contain_text("가상봄나리")
    expect(page.locator("#family")).to_be_focused()
    page.screenshot(path=screenshots / "a_family.png", full_page=True)

    page.get_by_role("link", name="영가입력", exact=True).click()
    spirit = page.get_by_label("영가명", exact=True)
    expect(spirit).to_be_focused()
    spirit.fill("가상해나무")
    page.get_by_label("본관", exact=True).fill("가상 연화")
    page.get_by_label("성별", exact=True).select_option("여")
    page.get_by_label("복위와의 관계", exact=True).fill("모친")
    page.get_by_label("복위", exact=True).select_option(label="가상별가람")
    spirit.press("Enter")
    expect(page.get_by_role("status")).to_have_text("영가 정보를 저장했습니다.")
    spirits = page.locator("#spirits")
    saved = spirits.get_by_role("row").filter(has=page.get_by_role("cell", name="가상해나무", exact=True))
    expect(saved.get_by_role("cell", name="여", exact=True)).to_be_visible()
    expect(saved.get_by_role("cell", name="가상별가람", exact=True)).to_be_visible()
    expect(spirits).to_be_focused()
    page.screenshot(path=screenshots / "a_spirit.png", full_page=True)


def ledger_row(page, memo):
    return page.get_by_role("row").filter(has=page.get_by_role("cell", name=memo, exact=True))


def amount(text):
    return int(text.strip().removesuffix("원").replace(",", ""))


def lamp_intake(page, expect, screenshots):
    page.goto("/intake")
    page.get_by_label("성명", exact=True).fill("진한결")
    page.get_by_role("button", name="축원검색", exact=True).click()
    page.get_by_role("link", name="진한결 축원 선택", exact=True).click()
    page.get_by_label("행사", exact=True).select_option(label="2026 · 인등행사 · 대웅전 인등")
    page.get_by_role("button", name="행사 선택", exact=True).click()
    page.get_by_role("radio", name="진한결", exact=True).check()
    page.get_by_role("radio", name="2번 A열 02", exact=True).check()
    expect(page.get_by_label("동참금 (원)", exact=True)).to_have_value("100000")
    page.get_by_label("입금액 (원)", exact=True).fill("30000")
    page.get_by_label("입금 내역", exact=True).fill("가상 인등 첫 입금")
    page.get_by_role("button", name="동참·입금 검토", exact=True).click()
    page.get_by_role("button", name="검토한 접수 확정", exact=True).click()
    expect(page.get_by_role("status")).to_have_text("행사 접수를 저장했습니다.")
    expect(page.get_by_role("definition")).to_have_text(["100,000원", "30,000원", "70,000원"])
    expect(page.get_by_role("cell", name="2번 · 대웅전 A열 02", exact=True)).to_be_visible()
    expect(page.get_by_role("link", name="입금", exact=True)).to_be_visible()
    page.screenshot(path=screenshots / "b_intake.png", full_page=True)

    page.get_by_role("link", name="입금", exact=True).click()
    expect(page.get_by_label("금액 (원)", exact=True)).to_have_value("70000")
    page.get_by_label("내역", exact=True).fill("가상 인등 잔금")
    page.get_by_role("button", name="입금 저장", exact=True).click()
    expect(page.get_by_role("status")).to_have_text("입금을 기록했습니다.")
    expect(page.get_by_role("definition")).to_have_text(["100,000원", "100,000원", "0원"])
    expect(ledger_row(page, "가상 인등 첫 입금").get_by_role("cell", name="30,000원", exact=True)).to_be_visible()
    expect(ledger_row(page, "가상 인등 잔금").get_by_role("cell", name="70,000원", exact=True)).to_be_visible()

    page.goto("/ledger")
    for memo, value in (("가상 인등 첫 입금", "30,000원"), ("가상 인등 잔금", "70,000원")):
        entry = ledger_row(page, memo)
        expect(entry.get_by_role("cell", name=value, exact=True)).to_be_visible()
        expect(entry.get_by_role("cell", name="행사수입 › 행사 동참금 › 인등", exact=True)).to_be_visible()
    page.screenshot(path=screenshots / "b_paid.png", full_page=True)


def fill_ledger(page, day, direction, account, value, memo, household=None):
    page.goto("/ledger/new")
    page.get_by_label("날짜", exact=True).fill(day)
    page.get_by_label("수입/지출", exact=True).select_option(direction)
    page.get_by_label("계정명(목)", exact=True).select_option(label=account)
    page.get_by_label("금액 (원)", exact=True).fill(str(value))
    page.get_by_label("내역", exact=True).fill(memo)
    if household:
        page.get_by_label("축원", exact=True).select_option(label=household)


def add_ledger(page, expect, day, direction, account, value, memo, household=None):
    fill_ledger(page, day, direction, account, value, memo, household)
    page.get_by_role("button", name="저장", exact=True).click()
    expect(page.get_by_role("status")).to_have_text("수입지출 내역을 저장했습니다.")


def daily_close(page, expect, screenshots):
    page.goto("/ledger")
    day = page.get_by_label("날짜", exact=True).input_value()
    income, expense, net, count = page.get_by_role("definition").all_text_contents()
    income_memo, expense_memo = "가상 시주 수입 5만원", "가상 사무용품 지출"
    add_ledger(page, expect, day, "수입", "보시금 › 시주금 › 시주금", 50_000, income_memo)
    add_ledger(page, expect, day, "지출", "운영비 › 일반운영비 › 사무용품비", 12_000, expense_memo)
    page.goto(f"/ledger?date={day}")
    expect(page.get_by_role("definition")).to_have_text([
        f"{amount(income) + 50_000:,}원", f"{amount(expense) + 12_000:,}원",
        f"{amount(net) + 38_000:,}원", f"{int(count.removesuffix('건')) + 2}건",
    ])
    income_row, expense_row = ledger_row(page, income_memo), ledger_row(page, expense_memo)
    expect(income_row.get_by_role("cell", name="50,000원", exact=True)).to_be_visible()
    expect(expense_row.get_by_role("cell", name="12,000원", exact=True)).to_be_visible()
    edit_url = income_row.get_by_role("link", name="수정", exact=True).get_attribute("href")
    page.screenshot(path=screenshots / "c_ledger.png", full_page=True)

    page.get_by_role("link", name="일일 결산", exact=True).click()
    page.once("dialog", lambda dialog: dialog.accept())
    page.get_by_role("button", name="일일 결산 처리", exact=True).click()
    expect(page.get_by_role("status")).to_have_text("일일 결산을 완료했습니다.")
    for memo in (income_memo, expense_memo):
        expect(ledger_row(page, memo).get_by_role("cell", name="결산", exact=True)).to_be_visible()
    page.screenshot(path=screenshots / "c_closed.png", full_page=True)
    response = page.goto(edit_url)
    assert response.status == 422, f"결산 후 수정 화면 응답 {response.status}"
    expect(page.get_by_role("alert")).to_have_text("결산된 내역은 수정할 수 없습니다")


def donation_receipt(page, expect, screenshots):
    page.goto("/ledger")
    day = page.get_by_label("날짜", exact=True).input_value()
    household = "000001 · 김하늘"
    for name in ("기도", "인등"):
        add_ledger(page, expect, day, "수입", f"행사수입 › 행사 동참금 › {name}", 30_000, f"가상 {name} 회비", household)
    page.goto("/receipts/new")
    page.get_by_label("축원", exact=True).select_option(label=household)
    page.get_by_label("기부 연도", exact=True).fill(day[:4])
    page.get_by_role("button", name="시주내역 조회", exact=True).click()
    expect(page.get_by_role("cell", name="기도", exact=True)).to_have_count(0)
    expect(page.get_by_role("cell", name="인등", exact=True)).to_have_count(0)
    expect(page.get_by_role("checkbox")).to_have_count(1)
    issue_form = page.url
    page.get_by_label(f"{day} 시주금 선택", exact=True).check()
    page.get_by_label("기부내용 표시 방식", exact=True).select_option("selected_total")
    page.get_by_role("button", name="기부 내용 검토", exact=True).click()
    expect(page.get_by_role("heading", name="내부 검토용", exact=True)).to_be_visible()
    page.locator("input[name=selection_confirmed]").check()
    page.get_by_role("button", name="발급", exact=True).click()
    expect(page.get_by_role("status")).to_have_text("기부금영수증을 발급했습니다.")
    expect(page.get_by_role("heading", name="기부금영수증 미리보기", exact=True)).to_be_visible()
    receipt = page.get_by_role("article")
    for text in ("(직인)", "금 팔만원정", "******-*******", "80,000원", "선택 내역 합계", "금전"):
        expect(receipt).to_contain_text(text)
    page.screenshot(path=screenshots / "d_receipt_preview.png", full_page=True)
    page.get_by_role("link", name="돌아가기", exact=True).click()
    expect(page.get_by_role("heading", name="기부금영수증 발급내역", exact=True)).to_be_visible()
    issued = page.get_by_role("row").filter(has=page.get_by_role("cell", name="김하늘", exact=True))
    expect(issued.get_by_role("link", name=f"{day[:4]}-0001", exact=True)).to_be_visible()
    expect(issued.get_by_role("cell", name="발급", exact=True)).to_be_visible()
    expect(issued.get_by_role("cell", name="80,000원", exact=True)).to_be_visible()
    page.screenshot(path=screenshots / "d_receipt_history.png", full_page=True)
    issued.get_by_label(f"{day[:4]}-0001 명세서 선택", exact=True).check()
    page.get_by_role("button", name="기부자별 발급명세서", exact=True).click()
    expect(page.get_by_role("heading", name="기부자별 발급명세서 미리보기", exact=True)).to_be_visible()
    expect(page.get_by_role("group", name="발급 합계", exact=True)).to_have_text("합계 80,000원 금 팔만원정")
    expect(page.get_by_role("article")).to_contain_text("(직인)")
    page.screenshot(path=screenshots / "d_donor_statement.png", full_page=True)

    first_no, next_no = f"{day[:4]}-0001", f"{day[:4]}-0002"
    page.get_by_role("link", name="돌아가기", exact=True).click()
    page.get_by_role("link", name=first_no, exact=True).click()
    page.get_by_label("취소 사유", exact=True).fill("가상 재발급 검증")
    page.once("dialog", lambda dialog: dialog.accept())
    page.get_by_role("button", name="영수증 취소", exact=True).click()
    expect(page.get_by_role("status")).to_have_text("기부금영수증을 취소했습니다.")

    page.goto(issue_form)
    page.get_by_label("기부내용 표시 방식", exact=True).select_option("all_eligible")
    page.get_by_role("button", name="기부 내용 검토", exact=True).click()
    page.locator("input[name=selection_confirmed]").check()
    page.get_by_role("button", name="발급", exact=True).click()
    expect(page.get_by_role("status")).to_have_text("기부금영수증을 발급했습니다.")
    page.get_by_role("link", name="돌아가기", exact=True).click()
    for receipt_no in (first_no, next_no):
        page.get_by_label(f"{receipt_no} 명세서 선택", exact=True).check()
    page.get_by_role("button", name="기부자별 발급명세서", exact=True).click()
    expect(page.get_by_role("heading", name="취소된 발급", exact=True)).to_be_visible()
    expect(page.get_by_role("table").nth(1).get_by_role("cell", name=first_no, exact=True)).to_be_visible()
    expect(page.get_by_role("group", name="발급 합계", exact=True)).to_have_text("합계 80,000원 금 팔만원정")
    page.screenshot(path=screenshots / "d_statement_reissued.png", full_page=True)


def print_households(page, expect, screenshots):
    page.goto("/print")
    page.get_by_label("대상", exact=True).select_option(label="전체신도")
    page.get_by_label("양식", exact=True).select_option(label="축원문")
    page.get_by_role("button", name="미리보기", exact=True).click()
    expect(page.get_by_role("heading", name="축원문 미리보기", exact=True)).to_be_visible()
    sheets = page.get_by_role("article")
    for index, (head, family) in enumerate((("김하늘", "박하람"), ("박서연", "이봄이"))):
        expect(sheets.nth(index)).to_contain_text(f"대주 {head}")
        expect(sheets.nth(index).get_by_role("listitem").filter(has_text=f"배우자 {family}")).to_be_visible()
    page.screenshot(path=screenshots / "e_chukwon_preview.png")
    back = page.get_by_role("link", name="돌아가기", exact=True)
    expect(back).to_have_attribute("href", "/print?scope=all&format=chukwon")
    back.click()
    expect(page.get_by_label("대상", exact=True)).to_have_value("all")
    expect(page.get_by_label("양식", exact=True)).to_have_value("chukwon")
    page.screenshot(path=screenshots / "e_print_hub.png", full_page=True)

    page.goto("/chukwon")
    page.get_by_label("검색어", exact=True).fill("김하늘")
    page.get_by_role("button", name="검색", exact=True).click()
    page.get_by_role("link", name="검색 결과 인쇄", exact=True).click()
    expect(page.get_by_role("heading", name="인쇄 대상 · 1세대", exact=True)).to_be_visible()
    expect(page.get_by_label("검색어", exact=True)).to_have_value("김하늘")
    page.get_by_label("양식", exact=True).select_option("roster")
    page.get_by_role("button", name="미리보기", exact=True).click()
    expect(page.get_by_role("heading", name="전체신도 명단 미리보기", exact=True)).to_be_visible()
    expect(page.get_by_role("article")).to_contain_text("김하늘")
    expect(page.get_by_role("article")).not_to_contain_text("박서연")

    page.goto("/print")
    page.get_by_label("대상", exact=True).select_option("selected")
    page.get_by_label("양식", exact=True).select_option("roster")
    page.get_by_label("시작 축원번호", exact=True).fill("000001")
    page.get_by_label("끝 축원번호", exact=True).fill("000001")
    page.get_by_role("button", name="미리보기", exact=True).click()
    expect(page.get_by_role("article")).to_contain_text("김하늘")
    expect(page.get_by_role("article")).not_to_contain_text("박서연")

    page.goto("/chukwon/1")
    page.get_by_role("link", name="인쇄 양식과 동참자 선택", exact=True).click()
    page.get_by_label("양식", exact=True).select_option("combined")
    page.get_by_label("동참자 범위", exact=True).select_option("selected")
    page.get_by_role("checkbox", name="김하늘", exact=True).check()
    page.get_by_role("button", name="미리보기", exact=True).click()
    expect(page.get_by_role("heading", name="가족·영가 축원문 미리보기", exact=True)).to_be_visible()
    expect(page.get_by_role("article").get_by_role("listitem")).to_contain_text("김하늘")
    expect(page.get_by_role("article")).not_to_contain_text("박하람")


def login(page, user, pw):
    page.goto("/login")
    page.get_by_label("아이디", exact=True).fill(user)
    page.get_by_label("비밀번호", exact=True).fill(pw)
    page.get_by_role("button", name="로그인", exact=True).click()
    page.wait_for_url("/")


def permissions_audit(page, expect, screenshots, admin_password, viewer_password):
    page.goto("/login")
    expect(page.get_by_role("heading", name="로그인", exact=True)).to_be_visible()
    page.screenshot(path=screenshots / "f_login.png", full_page=True)
    login(page, "viewer", viewer_password)
    day = datetime.now(KST).date().isoformat()
    fill_ledger(page, day, "수입", "보시금 › 시주금 › 시주금", 10_000, "가상 권한 확인")
    with page.expect_response(lambda response: response.url.endswith("/ledger/new")
                              and response.request.method == "POST") as submitted:
        page.get_by_role("button", name="저장", exact=True).click()
    assert submitted.value.status == 403, f"조회 계정의 저장 응답 {submitted.value.status}"
    expect(page.get_by_role("alert")).to_have_text("이 작업을 할 권한이 없습니다.")
    page.screenshot(path=screenshots / "f_denied.png", full_page=True)
    page.get_by_role("button", name="로그아웃", exact=True).click()
    login(page, "admin", admin_password)
    page.goto("/admin/audit")
    expect(page.get_by_role("heading", name="감사 기록", exact=True)).to_be_visible()
    for heading in ("시간", "작업자", "작업"):
        expect(page.get_by_role("columnheader", name=heading, exact=True)).to_be_visible()
    denied = page.get_by_role("row").filter(has=page.get_by_role("cell", name="ledger_editor", exact=True))
    expect(denied.get_by_role("cell", name="access.denied", exact=True)).to_be_visible()
    expect(page.get_by_role("cell", name="login.success", exact=True)).to_have_count(2)
    page.screenshot(path=screenshots / "f_audit.png", full_page=True)


def import_export(page, expect, screenshots):
    sys.path.insert(0, str(ROOT / "prototype"))
    from kumgang import transfer

    for _ in range(2):
        response = page.request.post("/chukwon/new", form={
            "head_name": IMPORT_NAME, "kind": "신도", "mobile": IMPORT_MOBILE,
        }, max_redirects=0)
        assert response.status == 303, f"가상 중복 세대 준비 응답 {response.status}"
    payload = transfer.write_csv((("대주", "휴대전화"), (IMPORT_NAME, IMPORT_MOBILE)))
    page.goto("/admin/import")
    page.get_by_label("가져올 파일 (CSV 또는 XLSX)", exact=True).set_input_files(
        {"name": "fictional.csv", "mimeType": "text/csv", "buffer": payload})
    page.get_by_role("button", name="검토 시작", exact=True).click()
    expect(page.get_by_role("heading", name="자료 가져오기 검토", exact=True)).to_be_visible()
    expect(page.get_by_role("cell", name="검토 필요", exact=True)).to_have_count(1)
    page.screenshot(path=screenshots / "g_dryrun.png", full_page=True)
    page.get_by_label("2행 처리", exact=True).select_option(label="새 세대")
    page.get_by_role("button", name="선택 검토", exact=True).click()
    page.get_by_role("button", name="확정", exact=True).click()
    expect(page.get_by_role("heading", name="가져오기 대조 결과", exact=True)).to_be_visible()
    for label in ("축원 세대", "가족"):
        row = page.get_by_role("row").filter(has=page.get_by_role("cell", name=label, exact=True))
        _, before, expected, actual = row.get_by_role("cell").all_text_contents()
        assert int(before) + 1 == int(expected) == int(actual), (label, before, expected, actual)
    page.screenshot(path=screenshots / "g_reconciled.png", full_page=True)
    with page.expect_download() as downloaded:
        page.get_by_role("link", name="신도 Excel 내보내기", exact=True).click()
    assert downloaded.value.suggested_filename == "members.xlsx"
    header, *rows = transfer.read_xlsx(downloaded.value.path().read_bytes())
    new_households = {row[header.index("축원번호")] for row in rows if row[header.index("대주")] == IMPORT_NAME}
    assert len(new_households) == 3, new_households


SCENARIOS = (
    ("A. 축원·가족·영가", new_household, ("a_household.png", "a_family.png", "a_spirit.png")),
    ("B. 인등 접수·분납", lamp_intake, ("b_intake.png", "b_paid.png")),
    ("C. 수입·지출과 일일 결산", daily_close, ("c_ledger.png", "c_closed.png")),
    ("D. 기부금영수증", donation_receipt,
     ("d_receipt_preview.png", "d_receipt_history.png", "d_donor_statement.png", "d_statement_reissued.png")),
    ("E. 전체신도 인쇄", print_households, ("e_print_hub.png", "e_chukwon_preview.png")),
    ("F. 권한·감사", permissions_audit, ("f_login.png", "f_denied.png", "f_audit.png")),
    ("G. 가져오기·내보내기", import_export, ("g_dryrun.png", "g_reconciled.png")),
)
CORE_SCENARIOS = SCENARIOS
SCENARIO_DIR = WALKTHROUGHS / "scenarios"


def discover_scenarios(directory=SCENARIO_DIR):
    """Load lane scenarios from walkthroughs/scenarios/*.py (Round 8 discovery contract).

    Each module defines SCENARIOS = ((name, function, (png, ...)), ...) and may define
    LABELS = ((path, label, role_or_None), ...). function(page, expect, screenshots, ctx) runs after
    an administrator sign-in on a fresh fictional database. PNG names start with the module's
    first underscore-separated token plus "_" (k17_term.py -> k17_*.png).
    """
    found = []
    for path in sorted(directory.glob("*.py")):
        if path.name.startswith("_"):
            continue
        spec = spec_from_file_location(f"kumgang_walkthrough_{path.stem}", path)
        module = module_from_spec(spec)
        spec.loader.exec_module(module)
        prefix = path.stem.split("_", 1)[0] + "_"
        for name, function, files in getattr(module, "SCENARIOS", ()):
            if not files or any(not file.startswith(prefix) or not file.endswith(".png") for file in files):
                raise ValueError(f"{path.name}: 화면 캡처 이름은 {prefix}*.png 형식이어야 합니다.")
            found.append((name, function, tuple(files)))
    return tuple(found)


def lane_labels(directory=SCENARIO_DIR):
    labels = []
    for path in sorted(directory.glob("*.py")):
        if path.name.startswith("_"):
            continue
        spec = spec_from_file_location(f"kumgang_walkthrough_labels_{path.stem}", path)
        module = module_from_spec(spec)
        spec.loader.exec_module(module)
        labels.extend((path.stem, *item) for item in getattr(module, "LABELS", ()))
    return tuple(labels)


LANE_SCENARIOS = discover_scenarios()
SCENARIOS = CORE_SCENARIOS + LANE_SCENARIOS
names = [file for _, _, files in SCENARIOS for file in files]
if len(names) != len(set(names)):
    raise ValueError("브라우저 검증 화면 캡처 이름이 중복되었습니다.")
del names


def run_scenario(scenario, screenshots, base_url, admin_password, viewer_password):
    try:
        from playwright.sync_api import Error as BrowserError, expect, sync_playwright
        from playwright.sync_api import TimeoutError as BrowserTimeout
    except ModuleNotFoundError as exc:
        if exc.name != "playwright":
            raise
        raise EnvironmentUnavailable("이 실행 환경에 Playwright가 설치되어 있지 않습니다.") from exc
    with sync_playwright() as browser_tools:
        executable = os.environ.get("KUMGANG_WALKTHROUGH_CHROMIUM") or os.environ.get("PLAYWRIGHT_CHROMIUM_EXECUTABLE")
        launch_options = {"executable_path": executable} if executable else {}
        try:
            browser = browser_tools.chromium.launch(headless=True, **launch_options)
        except BrowserError as exc:
            unavailable = ("Operation not permitted", "Permission denied", "Executable doesn't exist",
                           "Host system is missing dependencies", "No usable sandbox")
            if any(reason in str(exc) for reason in unavailable):
                raise EnvironmentUnavailable("이 실행 환경에서 Chromium을 시작할 수 없습니다.") from exc
            raise
        wall_started = time()
        monotonic_started = monotonic()
        try:
            context = browser.new_context(base_url=base_url, viewport={"width": 1440, "height": 1000}, locale="ko-KR")
            page = context.new_page()
            page.set_default_timeout(10000)
            if scenario is permissions_audit:
                scenario(page, expect, screenshots, admin_password, viewer_password)
            elif any(scenario is item[1] for item in LANE_SCENARIOS):
                login(page, "admin", admin_password)
                ctx = SimpleNamespace(base_url=base_url, admin_password=admin_password,
                                      viewer_password=viewer_password, login=lambda user, pw: login(page, user, pw))
                scenario(page, expect, screenshots, ctx)
            else:
                login(page, "admin", admin_password)
                scenario(page, expect, screenshots)
        except BrowserTimeout as exc:
            # On resume, elapsed wall time can jump while the monotonic clock was stopped.
            clock_gap = (time() - wall_started) - (monotonic() - monotonic_started)
            if clock_gap >= 5:
                raise ScenarioInterrupted(f"시계 차이 {clock_gap:.1f}초 · {' '.join(str(exc).splitlines())}") from exc
            raise
        finally:
            browser.close()


def report_run(report, screenshots, names, started, finished, passed, failed=0, skipped=0, exit_code=0):
    begin, end = "<!-- RUN:BEGIN -->", "<!-- RUN:END -->"
    source = report.read_text(encoding="utf-8")
    if source.count(begin) != 1 or source.count(end) != 1 or source.index(begin) >= source.index(end):
        raise ValueError("브라우저 검증 보고서의 실행 기록 위치를 확인해 주세요.")
    rows = []
    for name in sorted(names):
        data = (screenshots / name).read_bytes()
        rows.append(f"| `screenshots/{name}` | `{sha256(data).hexdigest()}` | {len(data)} |")
    lines = [
        "", f"실행 시작 {started:%Y-%m-%d %H:%M:%S} KST · 종료 {finished:%Y-%m-%d %H:%M:%S} KST",
        f"통과 {passed} · 실패 {failed} · 건너뜀 {skipped} · 종료 코드 {exit_code}",
        "", "| 화면 캡처 | SHA-256 | 바이트 |", "| --- | --- | ---: |", *rows, "",
    ]
    before, _, remaining = source.partition(begin)
    _, _, after = remaining.partition(end)
    report.write_text(before + begin + "\n".join(lines) + end + after, encoding="utf-8")


def capture_scenario(name, scenario, files, screenshots):
    for attempt in (1, 2):
        try:
            with TemporaryDirectory(prefix=".scenario-", dir=screenshots) as temporary:
                captures = Path(temporary)
                with local_app() as app:
                    run_scenario(scenario, captures, *app)
                missing = [file for file in files if not (captures / file).is_file()]
                if missing:
                    raise RuntimeError(f"필요한 화면 캡처가 없습니다. {', '.join(missing)}")
                for file in files:
                    (captures / file).replace(screenshots / file)
            return
        except ScenarioInterrupted as exc:
            if attempt == 2:
                raise
            log(f"재시도 | {name} | {exc}")


def capture_scenarios(screenshots, scenarios=None):
    passed = 0
    failed = skipped = 0
    for name, scenario, files in SCENARIOS if scenarios is None else scenarios:
        try:
            capture_scenario(name, scenario, files, screenshots)
        except EnvironmentUnavailable as exc:
            skipped += 1
            log(f"SKIP | {name} | {exc}")
        except Exception as exc:
            failed += 1
            log(f"실패 | {name} | {type(exc).__name__}: {' '.join(str(exc).splitlines())}")
        else:
            passed += 1
            log(f"통과 | {name} | {', '.join('screenshots/' + file for file in files)}")
    return passed, failed, skipped


def run_to(output, scenarios):
    """Capture scenarios outside the release evidence directories."""
    global LOG_FILE
    LOG_FILE = None
    output.mkdir(parents=True, exist_ok=True)
    _, failed, skipped = capture_scenarios(output, scenarios)
    if failed:
        return 1
    if skipped:
        return 77
    missing = [file for _, _, files in scenarios for file in files if not (output / file).is_file()]
    return 1 if missing else 0


def run_lane(prefix, output):
    selected = tuple(item for item in LANE_SCENARIOS if all(file.startswith(prefix) for file in item[2]))
    if not selected:
        print(f"실패 | {prefix}로 시작하는 브라우저 검증 시나리오가 없습니다.", file=sys.stderr)
        return 1
    return run_to(output, selected)


def main():
    if len(sys.argv) == 5 and sys.argv[1] == "--only" and sys.argv[3] == "--out":
        return run_lane(sys.argv[2], Path(sys.argv[4]).resolve())
    if len(sys.argv) == 3 and sys.argv[1] == "--out":
        return run_to(Path(sys.argv[2]).resolve(), SCENARIOS)
    if len(sys.argv) != 1:
        print("사용법: run_walkthroughs.py [[--only 접두어] --out 폴더]", file=sys.stderr)
        return 2
    started = datetime.now(KST)
    with TemporaryDirectory(prefix=".captures-", dir=WALKTHROUGHS) as temporary:
        screenshots = Path(temporary)
        passed, failed, skipped = capture_scenarios(screenshots)
        if failed:
            return 1
        if skipped:
            return 77
        names = [name for _, _, images in SCENARIOS for name in images]
        if any(not (screenshots / name).is_file() for name in names):
            log("실패 | 브라우저 검증에서 필요한 화면 캡처를 만들지 못했습니다.")
            return 1
        report = WALKTHROUGHS / "REPORT.md"
        staged_report = screenshots / report.name
        staged_report.write_bytes(report.read_bytes())
        report_run(staged_report, screenshots, names, started, datetime.now(KST), passed)
        SCREENSHOTS.mkdir(exist_ok=True)
        for name in names:
            (screenshots / name).replace(SCREENSHOTS / name)
        staged_report.replace(report)
    return 0


if __name__ == "__main__":
    sys.exit(main())
