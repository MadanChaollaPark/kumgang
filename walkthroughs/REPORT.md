# 종무실 브라우저 검증

각 시나리오는 `--reset`으로 준비한 독립 임시 가상 자료와 별도 Chromium 페이지에서 실행합니다. A–E와 G는 임시 관리자 계정으로 로그인한 뒤 시작합니다.

| 시나리오 | 수행 순서 | 확인하는 결과 | 캡처 경로 | 업무 ID |
| --- | --- | --- | --- | --- |
| A · 축원·가족·영가 | 신규 축원에서 대주와 주소 저장 → 배우자와 생일 저장 → 복위를 선택해 영가 저장 | 새 양식의 주소불명·문자 수신 동의 해제, 입력 초점과 Enter 저장, 영가 행의 성별 여와 복위 가상별가람 | `screenshots/a_household.png`, `screenshots/a_family.png`, `screenshots/a_spirit.png` | K04, K05, K06, K25의 동의 기본값 |
| B · 인등 접수와 분납 | 가상 축원 검색 → 대웅전 인등 선택 → 2번 위치에 30,000원 접수 → 후속 입금 → 당일 원장 | 100,000원 동참금, 위치와 미수 70,000원, 잔금 납부 뒤 미수 0원, 두 입금이 같은 인등 계정으로 원장에 반영 | `screenshots/b_intake.png`, `screenshots/b_paid.png` | K15, K16 |
| C · 수입·지출과 일일 결산 | 오늘 시주금 수입 50,000원과 사무용품 지출 12,000원 입력 → 당일 합계 → 마감 확인 → 저장 전 확보한 수정 주소 재접속 | 수입·지출·순액·거래 건수 증분, 두 행의 결산 상태, 결산 행 수정 화면의 HTTP 422와 한국어 안내 | `screenshots/c_ledger.png`, `screenshots/c_closed.png` | K22, K23, K24의 일일 결산 |
| D · 기부금영수증 | 시주금이 있는 초기 축원에 두 회비 항목 추가 → 발급 대상 조회 → 시주금으로 발급 → 미리보기에서 발급내역으로 이동 | 기도·인등 회비 제외, 마스킹된 식별번호, 직인 자리, 한글 금 팔만원정, 발급이력의 번호와 합계 | `screenshots/d_receipt_preview.png`, `screenshots/d_receipt_history.png` | K19, K20의 발급내역 |
| E · 전체신도 인쇄 | 전체신도와 축원문을 선택해 미리보기 → 돌아가기 | 두 세대 이상의 대주·가족 표시, 설정 화면에서 선택한 대상과 양식 유지 | `screenshots/e_print_hub.png`, `screenshots/e_chukwon_preview.png` | K12 |
| F · 권한·감사 | 로그인 화면 → 조회 계정의 원장 입력 시도 → 관리자 감사 기록 조회 | HTTP 403과 한국어 안내, 감사 기록의 시간·작업자·작업 열, 거부 및 로그인 기록 | `screenshots/f_login.png`, `screenshots/f_denied.png`, `screenshots/f_audit.png` | K01, K22 |
| G · 가져오기·내보내기 | 동명·동일 휴대전화의 가상 CSV를 올려 검토 → 새 세대 선택 → 확정 → 신도 Excel 다운로드 | 검토 필요 1행, 축원·가족의 예상과 실제 각각 1건 증가, XLSX에서 새 축원번호 확인 | `screenshots/g_dryrun.png`, `screenshots/g_reconciled.png` (드라이버 캡처 대기) | K01, K04, K05 |

Round 3 드라이버 실행에서 A–E가 2026-11-22 20:55:50–54 KST에 통과했습니다. 5개 통과, 실패 0개, 종료 코드 0입니다. 기존 A–E 이미지는 해당 실행 결과입니다. [Round 3 드라이버 로그](../STATE/logs/iter03_walkthrough_tests.txt)

Round 4 드라이버 실행에서 A–F가 2026-11-22 21:39:27–35 KST에 통과했습니다. 6개 통과, 실패 0개, 종료 코드 0이며 A–F 화면은 이 실행에서 캡처했습니다. [Round 4 드라이버 로그](../STATE/logs/iter04_walkthrough_tests.txt)

Round 5 G를 작성했고 `test_walkthrough_labels_exist_in_rendered_pages`가 동일 프로세스 HTTP 핸들러에서 새 화면 선택자를 확인했습니다. 빌더 브라우저 명령은 로컬 TCP 권한 제한으로 A–G 모두 SKIP(77)했습니다. Round 5 A–G 실브라우저 검증과 G 화면 두 장은 드라이버 실행 대기 중입니다. [실행 로그](output.log)
