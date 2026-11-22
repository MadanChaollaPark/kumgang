# Round 2 빌드 보고서

2026-11-21 KST · BUILDER · `STATE/PLAN.md`

라운드 2 체크포인트에 있던 여섯 모듈과 워크스루 초안을 이어받았다. 보관본 변환을 다시 실행했고, 인쇄 설정 복귀와 영수증 기본 주소의 오류를 수정했다. 최종 검사에서 서비스·HTTP 테스트 54개와 근거 검사 4개가 통과했다. HTTP 요청은 테스트용 SQLite 파일과 실제 서버 핸들러를 사용해 메모리 바이트 스트림으로 검증했다.

## 계획별 결과

| 항목 | 결과 | 구현 및 확인 |
| --- | --- | --- |
| A · 보관본 | 완료 | 수집 로그 끝은 `ARCHIVE_DONE 2339`다. `sources/archive/snap` 2,329개와 `work/archive_txt` 2,004개를 확인했다. 변환기는 HTML 텍스트 2,003개를 작성하고 바이너리 컨테이너 40개를 하나의 목록에 기록했으며 기타 입력 307개를 건너뛰었다. `sources/INDEX.md` §6의 Archives 항목에 결과를 반영했다. |
| B1 · 기부금영수증 | 완료 | 축원·기부 연도별 가용 수입 선택, 발급내역, A4 미리보기, 원 단위 한글 금액, 마스킹, 직인 자리, 사유를 포함한 발급 취소. 동일 내역의 중복·동시 발급을 거부하며 취소 후 다시 선택할 수 있다. 취소본의 번호와 거래 스냅샷은 유지된다. 주소불명 축원의 기본 기부자 주소는 공란으로 저장한다. |
| B2 · 인쇄 | 완료 | 전체·모듬·행사·축원번호를 대상으로 축원문, 영가축원문, 74 × 210 mm 등표, 세로 위패, A4 3 × 8 주소 라벨 HTML을 만든다. 등표는 실제 배정 위치와 동참자를 표시한다. 인쇄 허브로 돌아갈 때 대상·양식·선택 축원번호를 보존한다. |
| B3 · 생일 | 완료 | 양력 월일 범위, 세는 나이, 신도 구분으로 조회하고 선택 인원의 연령대별 편지를 미리본다. 기간 조건을 쓰지 않으면 음력 생일도 원래 달력 구분으로 표시한다. |
| B4 · 모듬 | 완료 | 세대 수, 모듬·성명 검색, 일괄 추가·제거와 실제 변경 수, 선택 인쇄·문자 작성 연결을 확인했다. 잘못된 축원 ID가 포함되면 전체 변경을 취소한다. |
| B5 · 문자 | 완료 | 선택 축원 또는 모듬에서 대표 휴대전화와 수신 동의를 확인한다. 적격 축원별로 로컬 SQLite에 `보관(미발송)`을 저장한다. SMS 함수의 네트워크 클라이언트 참조 검사도 통과했다. |
| B6 · 일정 | 완료 | 한국 표준시 현재 월을 기본값으로 쓰는 월별 목록과 날짜·시간·구분·제목·메모 등록·수정·삭제를 확인했다. 오늘 일정이 홈에 즉시 반영된다. |
| C · 자동 검사 | 완료 | 기존 29개와 라운드 2의 25개 서비스·HTTP 테스트, 별도 근거 검사 4개가 통과했다. 실패 0, 건너뜀 0. |
| D · 워크스루 초안 | 초안 검증 완료, 시나리오 미실행 | 체크포인트의 시나리오 A는 임시 DB와 포트를 쓰고 서버 종료를 처리한다. Python·셸 구문과 Playwright 모듈 가져오기를 확인했다. 브라우저 실행, 키보드 동작, 스크린샷과 출력 로그 생성은 미실행이다. |
| E · README | 완료 | 새 화면과 Alt 단축키, 문자 보관 방식, 미리보기에서 대상 유지, 브라우저 인쇄·PDF 저장 안내를 확인했다. |

근거로 `GOAL.md`, `sources/INDEX.md`, `STATE/PLAN.md`, `STATE/CHECKLIST.md`, 직전 보고서, `/workspace/vendor-hunt/workflow-maps/KUMGANG_WORKFLOWS.md`, 업무 가이드와 영상 노트 03·04·05·06·08을 읽었다. 마스킹한 영상 프레임 03 f_00005, 04 f_00014, 08 f_00011을 열어 문자 대상 옵션과 영가·신도 출력 양식 선택을 확인했다.

## 변경 파일

- 이번 재개 작업에서 수정한 파일은 `prototype/kumgang/services.py`, `prototype/kumgang/web.py`, `prototype/tests/test_round2.py`, `prototype/README.md`, `sources/INDEX.md`, `STATE/BUILD_REPORT.md`다.
- 체크포인트에 포함돼 검증한 라운드 2 파일은 `prototype/kumgang/db.py`, `prototype/kumgang/seed.py`, `prototype/kumgang/static/app.css`, `prototype/kumgang/static/app.js`, `walkthroughs/run.sh`, `walkthroughs/run_walkthroughs.py`와 앞줄의 시제품 파일이다.
- `nice`로 실행한 변환 작업이 `work/archive_txt/*.txt`와 `work/archive_txt/BINARIES.md`를 다시 생성했다.

## 실행 명령과 실제 결과

작업 디렉터리는 `/workspace/kumgang`이다.

```bash
nice -n 10 python3 work/read_archive.py
tail -n 1 work/archive.log
ls sources/archive/snap | wc -l
ls work/archive_txt | wc -l
rg -c '^\| `' work/archive_txt/BINARIES.md
```

종료 코드는 모두 0이었다. 변환기의 일부 입력에서 디코딩 대체 문자 경고가 나왔다. 마지막 줄은 `HTML converted: 2003; binaries listed: 40; other snapshots skipped: 307`이었다. 후속 명령은 순서대로 `ARCHIVE_DONE 2339`, `2329`, `2004`, `40`을 출력했다.

```bash
bash prototype/run_tests.sh
result=$?
printf 'EXIT=%s\n' "$result"
exit "$result"
```

수정 전 체크포인트에서 서비스·HTTP 테스트 52개와 근거 검사 4개가 통과했다. 수정 후 최종 출력은 다음과 같다.

```text
Ran 4 tests in 0.065s
OK
HTTP transport: in-process byte streams (TCP denied by environment)
Ran 54 tests in 4.183s
OK
EXIT=0
```

```bash
node --check prototype/kumgang/static/app.js && python3 -m py_compile prototype/run.py prototype/kumgang/*.py prototype/tests/*.py walkthroughs/run_walkthroughs.py && bash -n prototype/run_tests.sh && bash -n walkthroughs/run.sh && git diff --check
nice -n 10 /workspace/venv/bin/python -c 'import runpy; runpy.run_path("walkthroughs/run_walkthroughs.py", run_name="walkthrough_import_check"); print("Playwright import OK")'
rg -n 'urllib|http\.client|smtplib|requests|socket' prototype/kumgang -g '*.py'
```

정적 검사와 Playwright 가져오기는 종료 0이었고 가져오기 명령은 `Playwright import OK`를 출력했다. 전체 Python 소스 검색은 종료 0이었고 `web.py:11`의 공용 URL·양식 파서 `urllib.parse` 한 줄을 출력했다. SMS 함수 경로 검사는 1개 통과했다.

## 미실행 및 확인 대기

- 루프백 curl, 브라우저와 PDF 렌더링, 워크스루 A 및 스크린샷은 미실행이다. TCP 허용 환경에서 검증할 항목이다. 이번 작업에서 워크스루 서버와 브라우저를 띄우지 않았다.
- **Inferred** 시제품은 축원·기부 연도의 유효 원장 수입을 선택 대상으로 삼고 발급일의 연도로 일련번호를 만든다. 취소 영수증과 거래 스냅샷을 보관한다.
- **Needs confirmation** 실제 영수증 발급 대상 수입, 법정 양식과 번호·직인 운영 기준, 실물 인쇄 여백, 생일 나이와 음력 환산 규칙은 확인이 필요하다. 시제품 생일 조건은 올해 기준 세는 나이와 양력 기간 검색을 사용한다.
