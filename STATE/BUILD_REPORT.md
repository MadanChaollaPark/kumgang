# Round 3 · 빌더 보고

빌더 검증에서 근거 4개와 단위·HTTP 65개가 통과했다. A–E 브라우저 시나리오를 작성했고, 실제 HTTP 핸들러를 프로세스 안에서 호출해 생성된 HTML의 레이블을 확인했다. 브라우저 실행 명령은 로컬 서버 바인딩 제한으로 A–E 모두 `SKIP`, 종료 77이었다. 브라우저 재실행과 이번 라운드 화면 11장 확인은 드라이버와 검토자에게 남아 있다.

## 수행한 작업과 변경 파일

| 단계 | 작업 | 파일 |
| --- | --- | --- |
| A1 · 양식 레이블 | 일반 필드, 체크박스, 등 위치, 참가자, 관·항·목 선택에 고유 ID와 명시적인 한국어 레이블을 연결했다. 실제 HTML의 전체 입력 요소 및 성별·복위의 정확한 레이블을 검사했다. | `prototype/kumgang/web.py`, `prototype/kumgang/static/app.css`, `prototype/tests/test_round3.py`, `prototype/tests/test_web.py` |
| A2 · 불명 및 동의 | 주소불명과 문자 수신 동의를 해제 상태로 렌더링하고, 동의 없는 새 축원의 수신대상·보관함 제외와 주소의 라벨·영수증 전달을 검사했다. 동의 추가와 해제도 검사했다. | `prototype/kumgang/web.py`, `prototype/tests/test_round3.py` |
| A3 · 영수증 | `account.receipt_eligible`을 더하는 마이그레이션과 초기값을 적용했다. 후보 조회와 발급은 같은 판단을 사용한다. 납부자 명의가 다르면 거래를 표시하고 `donor_confirmed=1`을 요구한다. 기도 회비 직접 제출 거부, 명의 검토, 취소·재발급과 재시작 시 계정 설정 유지가 통과했다. | `prototype/kumgang/db.py`, `prototype/kumgang/seed.py`, `prototype/kumgang/services.py`, `prototype/kumgang/web.py`, `prototype/tests/test_round2.py`, `prototype/tests/test_round3.py`, `prototype/README.md`, `docs/WORKFLOW_GUIDE.md` |
| A4 · 원장 귀속 | 원장 또는 납부 기록이 있는 축원 삭제를 막고, 기존 축원 화면에 한국어 메시지와 HTTP 200을 반환한다. 마감된 시주가 원래 축원에 결산 상태로 남아 이력에 표시되는 것을 검사했다. | `prototype/kumgang/services.py`, `prototype/kumgang/web.py`, `prototype/tests/test_round3.py` |
| A5 · 복위 | 영가축원문과 위패에서 각 영가에 지정된 복위를 사용한다. 미지정이면 대주를 표시한다. 복위를 바꾼 뒤 가족을 삭제할 수 있다. 삭제 거부 전후 두 출력과 재지정 후 삭제를 검사했다. | `prototype/kumgang/services.py`, `prototype/kumgang/web.py`, `prototype/tests/test_round3.py`, `prototype/tests/test_services.py` |
| A6 · 요청 로그 | HTTP 메서드·경로·상태를 기록한다. 정상 GET과 POST, 잘못된 요청 줄에서 검색어나 전화번호, 입력 본문이 노출되지 않는 것을 검사했다. | `prototype/kumgang/web.py`, `prototype/tests/test_round3.py` |
| B · 브라우저 | 축원·가족·영가, 인등 분납, 일일 결산, 영수증, 전체 축원문 인쇄의 독립 임시 서버 및 페이지를 작성했다. 시나리오별 결과와 사진 경로를 기록한다. `test_walkthrough_labels_exist_in_rendered_pages`가 작성한 레이블과 생성된 양식을 대조한다. | `walkthroughs/run_walkthroughs.py`, `walkthroughs/REPORT.md`, `walkthroughs/output.log`, `prototype/tests/test_round3.py` |
| C · 검토 근거 | 변경 업무의 테스트, 예정 또는 미확보 화면, 남은 구현과 검증을 표에 남겼다. 검토 상태는 IN-PROGRESS로 유지했다. | `PARITY_MATRIX.md`, `prototype/README.md`, `STATE/BUILD_REPORT.md` |
| 추가 문서 | 공개 관찰 필드와 시제품 테이블의 대응, DBF 및 보고서 파일명 후보, K01의 2004년 백업 변환 지원 기록을 정리했다. K01–K26의 확인 질문을 사찰과 공급사에 맞춰 작성했다. | `docs/MIGRATION_NOTE.md`, `docs/QUESTIONS_FOR_TEMPLE_ADMIN.md` |

## 실행한 명령과 결과

모든 명령은 `/workspace/kumgang`에서 실행했다. 단계별 `bash prototype/run_tests.sh` 출력의 근거 테스트와 단위·HTTP 테스트는 각각 별도 집계다. 빌더 환경의 HTTP 검증은 동일한 운영 핸들러에 요청 바이트를 전달했다.

| 시점 | 명령 | 종료 | 테스트 결과 |
| --- | --- | ---: | --- |
| 기준 | `bash prototype/run_tests.sh` | 0 | 근거 4, 단위·HTTP 54 통과 |
| A1 | `bash prototype/run_tests.sh` | 0 | 근거 4, 단위·HTTP 55 통과 |
| A2 최초 | `bash prototype/run_tests.sh` | 1 | 근거 4, 단위·HTTP 57 통과, 1 오류. 테스트가 select에도 `type` 키를 요구해 검사식을 수정했다. |
| A2 재실행 | `bash prototype/run_tests.sh` | 0 | 근거 4, 단위·HTTP 58 통과 |
| A3 | `bash prototype/run_tests.sh` | 0 | 근거 4, 단위·HTTP 61 통과 |
| A4 | `bash prototype/run_tests.sh` | 0 | 근거 4, 단위·HTTP 62 통과 |
| A5 최초 | `bash prototype/run_tests.sh` | 1 | 근거 4, 단위·HTTP 62 통과, 1 실패. 직접 제출 테스트에 브라우저가 보내는 음양 필드를 추가했다. |
| A5 재실행 | `bash prototype/run_tests.sh` | 0 | 근거 4, 단위·HTTP 63 통과 |
| A6 최초 | `bash prototype/run_tests.sh` | 1 | 근거 4, 단위·HTTP 63 통과, 1 실패. 로그 테스트에서 재사용 시 이전 요청을 유지하는 인프로세스 테스트 연결을 건별로 열도록 수정했다. |
| A6 재실행 | `bash prototype/run_tests.sh` | 0 | 근거 4, 단위·HTTP 64 통과 |
| B | `bash prototype/run_tests.sh` | 0 | 근거 4, 단위·HTTP 65 통과 |
| C 및 추가 문서 후 최종 | `bash prototype/run_tests.sh` | 0 | 근거 4, 단위·HTTP 65 통과, 실패 0, 오류 0. `test_round3.py` 11개 포함. |
| B | `python3 -m py_compile walkthroughs/run_walkthroughs.py` | 0 | 시나리오 문법 검사 통과 |
| 최종 | `python3 -m py_compile prototype/kumgang/*.py prototype/tests/*.py walkthroughs/run_walkthroughs.py` | 0 | 전체 Python 문법 검사 통과 |
| 최종 | `node --check prototype/kumgang/static/app.js` | 0 | JavaScript 문법 검사 통과 |
| B 및 최종 | `bash -n walkthroughs/run.sh` | 0 | 셸 진입점 문법 검사 통과 |
| B | `bash walkthroughs/run.sh` | 77 | 통과 0, 실행 실패 0, 건너뜀 5. 로컬 서버 소켓 바인딩 권한 부족. 로그 시각 2026-11-22 19:13:17–18 KST. |
| 최종 | `grep -rn 'checked="0"' prototype/kumgang` | 1 | 검색 결과 0건 |
| 최종 | `git diff --check` | 2 | 기존 드라이버 소유 `LOOP_LOG.md:38`, `:41`의 줄 끝 공백 2건 |
| 최종 | `git diff --check -- PARITY_MATRIX.md STATE/BUILD_REPORT.md docs prototype walkthroughs` | 0 | 변경한 추적 파일의 공백 오류 0건 |

`find walkthroughs -maxdepth 1 -type d -name '.round3-*'`는 임시 디렉터리를 찾지 못했다. `pgrep -af '^(/workspace/venv/bin/)?python3? .*/prototype/run.py .*walkthrough.db'`는 남은 시나리오 서버를 찾지 못했다. 두 파일에서 소유자가 지정한 Kiro Opus 5.5와 Codex Sol의 역할 및 추론 설정 문구를 확인했다.

## 남은 검증과 의사결정

- 브라우저 A–E의 실제 동작, 통과 로그 및 현재 PNG 11장은 드라이버 실행으로 확인한다. 기존 `a_household.png`와 `a_family.png`는 Round 2의 중간 화면이다. [실행 계획과 화면 목록](../walkthroughs/REPORT.md) · [실행 로그](../walkthroughs/output.log)
- 보시금의 시주금·불전금 및 행사 동참금의 불사만 초기 영수증 후보로 지정한 것은 **Inferred**다. 사찰과 투투컴퓨터에 법정 기부 유형·명의 대조·영수증 양식을 확인해야 한다.
- 이번 라운드는 금융 링크가 있는 축원 삭제를 제한했다. 한국어 메시지의 보관 처리에 해당하는 보관·복구 기능은 열려 있다.
- 공급사 3.0 내보내기/스키마는 미확보 상태다. 인증·권한·감사, 가져오기와 백업 복원, 규모 벤치마크 및 릴리스 포장 등 후속 검증은 계획과 검증표에 남아 있다. [업무 검증표](../PARITY_MATRIX.md) · [라운드 계획](PLAN.md)
