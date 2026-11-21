# 2라운드 빌드 보고서

2026-11-20 KST · BUILDER · `STATE/PLAN.md` 시제품 핵심 업무

## 작업 결과

| 범위 | 구현 |
| --- | --- |
| 축원·가족·영가 | 축원 등록·수정·삭제, 성명·주소·축원번호·전화·영가명 검색 및 부분일치, 가족·영가 등록·수정·삭제, 대주변경, 동참·납부·시주 원장 조회 |
| 행사설정·접수 | 연도 및 5개 큰항목 필터, 행사 등록·수정, 등 위치 생성·배정·변경, 빈번호보기, 동참 인원, 회비 분납과 미수/완납, 회비납부내역 |
| 수입·지출·결산 | 계정 관/항/목, 수입·지출 등록·수정, 일일 결산, 일·월·년·기간 현황, 삭제내역과 복원 |
| 저장 | SQLite 외래키, 거래 원 단위 정수, 행사 입금과 원장의 원자적 기록, 결산 내역 잠금, 발급 대상 수입 검증과 기부금영수증 중복 방지 |
| 화면 | 크림색·짙은 녹색의 한국어 UI, 페이지별 첫 입력 초점, 기본 Tab/Enter, Alt+1~6, 검색 및 돌아가기 키, 한국 표준시 |
| 근거 | `GOAL.md`, `sources/INDEX.md`, `STATE/PLAN.md`, 업무 가이드와 영상 노트 01·02·09~12를 읽었다. 공개용 마스킹 이미지 09의 f00027, 10의 f00025, 11의 f00007을 열어 접수종류, 빈번호보기, 계정 관/항/목을 확인했다. |

**Inferred** 일반접수는 한 축원의 여러 사람을 담고 등접수는 한 사람과 한 위치를 연결한다. 위치는 접두어 아래 12칸 단위로 부여한다. 날짜별 결산은 해당 날짜의 미결산 거래 전체를 잠근다. 근거 및 운영상 확인 사항은 업무 가이드의 [행사설정](../docs/WORKFLOW_GUIDE.md#기도관리-행사설정), [행사접수](../docs/WORKFLOW_GUIDE.md#행사접수), [수입지출현황·결산](../docs/WORKFLOW_GUIDE.md#수입지출현황결산)에 있다.

## 변경 파일

- `prototype/run.py`, `prototype/README.md` — 로컬 실행, 데이터 파일과 초기화 옵션, 화면 사용법
- `prototype/kumgang/__init__.py`, `db.py`, `seed.py`, `services.py` — 스키마, 초기 자료, 업무 규칙 및 원장 연결
- `prototype/kumgang/web.py`, `static/app.css`, `static/app.js` — HTTP, 양식, 한국어 화면 및 키보드 동작
- `prototype/tests/test_services.py`, `prototype/tests/test_web.py` — SQLite·HTTP 검증
- `prototype/run_tests.sh`, `prototype/tests/check_evidence.py` — 근거 검사와 새 테스트를 연속으로 실행하고 이전 라운드 전용 문구를 갱신
- `.gitignore` — `prototype/data/`와 `*.db` 추가
- `STATE/BUILD_REPORT.md` — 현재 라운드 기록

## 실행 명령과 실제 결과

명령은 모두 `/workspace/kumgang`에서 실행했다. Python 버전은 3.13.5였다.

```bash
python3 -c "import sys; sys.path.insert(0,'prototype'); from kumgang import db,seed; c=db.connect(':memory:'); db.init(c); seed.seed(c); print(c.execute('select count(*) from household').fetchone()); print(tuple(c.execute('select count(*) from household').fetchone()))"
python3 -c "import sys; sys.path.insert(0,'prototype'); from kumgang import db,seed; c=db.connect(':memory:'); db.init(c); seed.seed(c); print({t:c.execute(f'select count(*) from {t}').fetchone()[0] for t in ['household','member','spirit','event','lamp_slot','registration','payment','ledger','daily_close','modum','schedule']}); print(c.execute('pragma foreign_key_check').fetchall()); print(seed.seed(c))"
```

두 명령 모두 종료 0. 세대 수는 `(25,)`였다. 가족 65, 영가 15, 행사 10, 등 위치 488, 접수 20, 입금 15, 원장 35, 일일 결산 4, 모듬 3, 일정 5를 확인했다. 외래키 위반은 0건이었고 같은 연결에서 두 번째 `seed()`는 `False`를 반환했다.

```bash
python3 -m unittest discover -s prototype/tests -p test_services.py -v
bash prototype/run_tests.sh
result=$?
printf 'EXIT=%s\n' "$result"
exit "$result"
```

서비스 단독 실행은 17개 통과, 0개 실패였다. 전체 최종 실행은 근거 4개, 서비스 17개, HTTP 12개로 **33개 통과, 0개 실패, 0개 건너뜀, `EXIT=0`**이었다. 최종 출력의 근거 검사 시간은 0.002초, 서비스·HTTP 검사는 0.536초였다.

HTTP 검사는 GET 17개 경로의 200과 한국어 제목, 축원·가족·영가 저장 후 303, HTML 이스케이프, 행사 설정, 등 위치 점유 경쟁, 분납, 원장 정정·복원 및 일일 결산을 확인했다. 첫 TCP 테스트는 소켓 생성에서 12개 오류를 냈다. Unix 소켓 객체는 생성됐으나 바인드와 연결된 쌍의 데이터 전송은 거부됐다. 이후 테스트는 같은 서버 핸들러에 메모리 바이트 스트림으로 실제 HTTP 요청을 전달했고, 핸들러 응답을 `http.client`로 파싱했다. SQLite는 각 검사에서 실제 임시 파일을 사용했다. TCP 사용이 가능하면 테스트 실행기가 임시 포트의 실제 서버를 사용한다.

```bash
python3 prototype/run.py --port 8765 --reset > prototype/data/startup-check.log 2>&1 &
server_pid=$!
trap 'kill "$server_pid" 2>/dev/null || true' EXIT
wait "$server_pid"
startup_result=$?
cat prototype/data/startup-check.log
printf 'STARTUP_EXIT=%s\n' "$startup_result"
curl --noproxy '*' --max-time 3 -sS http://localhost:8765/ > prototype/data/loopback.html
curl_result=$?
printf 'CURL_EXIT=%s\n' "$curl_result"
if grep -q 축원 prototype/data/loopback.html; then printf 'HOME_TEXT=present\n'; else printf 'HOME_TEXT=unavailable\n'; fi
```

시작 명령은 `[Errno 1] Operation not permitted`로 종료 1이었다. curl은 접속 실패로 종료 7, 홈 텍스트 확인은 `HOME_TEXT=unavailable`이었다. 이 환경에서는 TCP 실행 수용 기준을 확인하지 못했다.

```bash
PYTHONPATH=prototype python3 - <<'PY'
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
import run
from kumgang import db, services

with TemporaryDirectory(dir=Path('prototype/data')) as directory:
    path = Path(directory) / 'startup.db'
    run.prepare_database(path)
    with closing(db.connect(path)) as conn:
        print('first_seed', conn.execute('SELECT count(*) FROM household').fetchone()[0])
        services.create_household(conn, '가상 확인자')
    run.prepare_database(path)
    with closing(db.connect(path)) as conn:
        print('restart', conn.execute('SELECT count(*) FROM household').fetchone()[0])
        assert conn.execute('SELECT count(*) FROM household').fetchone()[0] == 26
    run.prepare_database(path, reset=True)
    with closing(db.connect(path)) as conn:
        print('after_reset', conn.execute('SELECT count(*) FROM household').fetchone()[0])
        assert conn.execute('SELECT count(*) FROM household').fetchone()[0] == 25
    foreign_path = Path(directory) / 'foreign.db'
    with closing(db.connect(foreign_path)) as conn:
        conn.execute('CREATE TABLE preserved (id INTEGER)')
    try:
        run.prepare_database(foreign_path, reset=True)
    except ValueError as exc:
        print('foreign_db_guard', exc)
    else:
        raise AssertionError('expected guard')
    with closing(db.connect(foreign_path)) as conn:
        assert conn.execute('SELECT count(*) FROM preserved').fetchone()[0] == 0
PY
node --check prototype/kumgang/static/app.js
python3 -m py_compile prototype/run.py prototype/kumgang/*.py prototype/tests/*.py
bash -n prototype/run_tests.sh
git diff --check
git check-ignore prototype/data/kumgang.db prototype/check.db
```

위 명령은 모두 종료 0이었다. 초기화 확인 결과는 `first_seed 25`, `restart 26`, `after_reset 25`였다. 다른 SQLite 파일에 대한 초기화는 거부됐고 기존 표에 접근할 수 있었다. `git check-ignore`는 두 경로 모두를 출력했다.

홈·행사접수·원장 HTML을 실제 핸들러에서 받아 오프라인 렌더링을 시도했다. 로컬 HTML에서 CSS와 JavaScript 링크만 상대 경로로 바꿨다.

```bash
timeout 25s nice -n 10 google-chrome --headless --no-sandbox --disable-gpu --disable-background-networking --disable-component-update --disable-sync --disable-default-apps --no-first-run --no-proxy-server --user-data-dir="$PWD/prototype/data/visual/chrome" --window-size=1366,900 --screenshot="$PWD/prototype/data/visual/home.png" "file://$PWD/prototype/data/visual/home.html" > prototype/data/visual/chrome.log 2>&1
timeout 15s nice -n 10 google-chrome --headless --no-sandbox --no-zygote --single-process --disable-breakpad --disable-crash-reporter --disable-crashpad-for-testing --disable-gpu --disable-background-networking --disable-component-update --disable-sync --disable-default-apps --no-first-run --no-proxy-server --user-data-dir="$PWD/prototype/data/visual/chrome-single" --window-size=1366,900 --screenshot="$PWD/prototype/data/visual/home.png" "file://$PWD/prototype/data/visual/home.html" > prototype/data/visual/chrome-single.log 2>&1
```

첫 실행은 Crashpad의 `setsockopt` 거부로 종료 133, 두 번째는 브라우저 프로세스의 `shutdown` 거부로 종료 134였다. 스크린샷은 생성되지 않았다. 검증용 HTTP 데이터베이스는 각 테스트에서 정리됐다. 스모크 진단 파일은 무시 경로 `prototype/data/`에 있다. 실행한 서버나 브라우저 프로세스는 남아 있지 않다.

## 후속 범위 및 검증 대기

- 로컬 TCP 접속과 브라우저에서의 화면·키보드 동작은 소켓 사용이 허용되는 환경에서 검증해야 한다.
- 큰항목 다섯 개를 지원한다. 월회비 구분은 저장하며 월별 납입표·기간연장·취소·환불은 후속 업무다. 주소는 직접 입력한다.
- 기부금영수증 저장 규칙은 테스트했다. 발급·발급내역 화면, 인쇄 미리보기, 생일·일정·모듬·회계 계표 및 문자 발송함 화면은 계획의 다음 라운드 범위다. 인쇄 링크는 다음 라운드 안내 화면을 연다.
- Playwright 워크스루, 이관 노트, 관리자 질문, 최종 압축물은 계획에 명시된 이후 라운드에 남아 있다.
