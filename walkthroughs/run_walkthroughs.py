"""새 축원에 가족과 영가를 등록하고 각 단계의 화면을 기록한다."""

from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
import os
from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import monotonic, sleep
from urllib.error import URLError
from urllib.request import ProxyHandler, build_opener

from playwright.sync_api import Error as BrowserError, expect, sync_playwright


WALKTHROUGHS = Path(__file__).resolve().parent
ROOT = WALKTHROUGHS.parent
SCREENSHOTS = WALKTHROUGHS / "screenshots"
KST = timezone(timedelta(hours=9))


class EnvironmentUnavailable(RuntimeError):
    pass


def log(message):
    stamp = datetime.now(KST).strftime("%Y-%m-%d %H:%M:%S")
    line = f"[{stamp} KST] {message}"
    print(line, flush=True)
    with (WALKTHROUGHS / "output.log").open("a", encoding="utf-8") as output:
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
    with TemporaryDirectory(prefix=".round2-", dir=WALKTHROUGHS) as temp:
        temp = Path(temp)
        startup_log = temp / "server.log"
        env = {**os.environ, "PYTHONIOENCODING": "utf-8"}
        with startup_log.open("w", encoding="utf-8") as output:
            server = subprocess.Popen(
                [sys.executable, str(ROOT / "prototype" / "run.py"),
                 "--db", str(temp / "walkthrough.db"), "--port", "0", "--reset"],
                cwd=ROOT, stdout=output, stderr=subprocess.STDOUT, env=env
            )
        try:
            yield ready_url(server, startup_log)
        finally:
            if server.poll() is None:
                server.terminate()
                try:
                    server.wait(timeout=4)
                except subprocess.TimeoutExpired:
                    server.kill()
                    server.wait(timeout=4)


def new_household(page):
    page.goto("/chukwon/new")
    head = page.get_by_label("대주 성명")
    expect(head).to_be_focused()
    head.fill("가상별가람")
    head.press("Tab")
    expect(page.get_by_label("신도 구분")).to_be_focused()
    page.get_by_label("도로명주소").fill("가상시 연꽃로 640")
    page.get_by_label("상세주소").fill("가상동 101호")
    postal_code = page.get_by_label("우편번호")
    postal_code.fill("00640")
    postal_code.press("Enter")
    expect(page.get_by_role("status")).to_have_text("축원을 저장했습니다.")
    expect(page.get_by_role("heading", name="축원문", exact=True)).to_be_visible()
    expect(page.locator("#family")).to_contain_text("가상별가람")
    page.screenshot(path=SCREENSHOTS / "a_household.png", full_page=True)

    page.get_by_role("link", name="가족입력", exact=True).click()
    member = page.get_by_label("성명", exact=True)
    expect(member).to_be_focused()
    member.fill("가상봄나리")
    member.press("Tab")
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
    page.screenshot(path=SCREENSHOTS / "a_family.png", full_page=True)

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
    expect(page.locator("#spirits")).to_contain_text("가상해나무")
    expect(page.locator("#spirits")).to_contain_text("가상별가람")
    expect(page.locator("#spirits")).to_be_focused()
    page.screenshot(path=SCREENSHOTS / "a_spirit.png", full_page=True)


def main():
    log("시작 | A. 축원·가족·영가")
    try:
        with local_app() as base_url, sync_playwright() as browser_tools:
            try:
                browser = browser_tools.chromium.launch(headless=True)
            except BrowserError as exc:
                if "Operation not permitted" in str(exc) or "Permission denied" in str(exc):
                    raise EnvironmentUnavailable("이 실행 환경에서 Chromium을 시작할 수 없습니다.") from exc
                raise
            try:
                page = browser.new_page(base_url=base_url, viewport={"width": 1440, "height": 1000}, locale="ko-KR")
                SCREENSHOTS.mkdir(exist_ok=True)
                new_household(page)
            finally:
                browser.close()
    except EnvironmentUnavailable as exc:
        log(f"SKIP | {exc}")
        return 77
    except Exception as exc:
        log(f"실패 | {exc}")
        return 1
    log("통과 | A. 축원·가족·영가 | screenshots/a_household.png, a_family.png, a_spirit.png")
    return 0


if __name__ == "__main__":
    sys.exit(main())
