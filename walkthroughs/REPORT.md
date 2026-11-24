# 종무실 브라우저 검증

각 시나리오는 `--reset`으로 준비한 독립 임시 가상 자료와 별도 Chromium 페이지에서 실행합니다. A–E와 G는 임시 관리자 계정으로 로그인한 뒤 시작합니다.

| 시나리오 | 수행 순서 | 확인하는 결과 | 캡처 경로 | 업무 ID |
| --- | --- | --- | --- | --- |
| A · 축원·가족·영가 | 신규 축원에서 대주와 주소 저장 → 배우자와 생일 저장 → 복위를 선택해 영가 저장 | 새 양식의 주소불명·문자 수신 동의 해제, 입력 초점과 Enter 저장, 영가 행의 성별 여와 복위 가상별가람 | `screenshots/a_household.png`, `screenshots/a_family.png`, `screenshots/a_spirit.png` | K04, K05, K06, K25의 동의 기본값 |
| B · 인등 접수와 분납 | 가상 축원 검색 → 대웅전 인등 선택 → 2번 위치에 30,000원 접수 → 후속 입금 → 당일 원장 | 100,000원 동참금, 위치와 미수 70,000원, 잔금 납부 뒤 미수 0원, 두 입금이 같은 인등 계정으로 원장에 반영 | `screenshots/b_intake.png`, `screenshots/b_paid.png` | K15, K16 |
| C · 수입·지출과 일일 결산 | 오늘 시주금 수입 50,000원과 사무용품 지출 12,000원 입력 → 당일 합계 → 마감 확인 → 저장 전 확보한 수정 주소 재접속 | 수입·지출·순액·거래 건수 증분, 두 행의 결산 상태, 결산 행 수정 화면의 HTTP 422와 한국어 안내 | `screenshots/c_ledger.png`, `screenshots/c_closed.png` | K22, K23, K24의 일일 결산 |
| D · 기부금영수증 | 시주금이 있는 초기 축원에 두 회비 항목 추가 → 시주금으로 발급 → 발급내역에서 해당 건 선택 → 기부자별 발급명세서 | 기도·인등 회비 제외, 식별번호 가림, 발급 번호와 직인 자리, 명세서 합계 80,000원과 금 팔만원정 | `screenshots/d_receipt_preview.png`, `screenshots/d_receipt_history.png`, `screenshots/d_donor_statement.png` | K19, K20 |
| E · 전체신도 인쇄 | 전체신도와 축원문을 선택해 미리보기 → 돌아가기 | 두 세대 이상의 대주·가족 표시, 설정 화면에서 선택한 대상과 양식 유지 | `screenshots/e_print_hub.png`, `screenshots/e_chukwon_preview.png` | K12 |
| F · 권한·감사 | 로그인 화면 → 조회 계정의 원장 입력 시도 → 관리자 감사 기록 조회 | HTTP 403과 한국어 안내, 감사 기록의 시간·작업자·작업 열, 거부 및 로그인 기록 | `screenshots/f_login.png`, `screenshots/f_denied.png`, `screenshots/f_audit.png` | K01, K22 |
| G · 가져오기·내보내기 | 동명·동일 휴대전화의 가상 CSV를 올려 검토 → 새 세대 선택 → 확정 → 신도 Excel 다운로드 | 검토 필요 1행, 축원·가족의 예상과 실제 각각 1건 증가, XLSX에서 새 축원번호 확인 | `screenshots/g_dryrun.png`, `screenshots/g_reconciled.png` | K01, K04, K05 |

3–5차 드라이버 실행에서 각각 A–E, A–F, A–G가 통과했습니다. [실행 로그](output.log)

<!-- RUN:BEGIN -->
실행 시작 2026-11-23 22:12:14 KST · 종료 2026-11-23 22:12:29 KST
통과 7 · 실패 0 · 건너뜀 0 · 종료 코드 0

| 화면 캡처 | SHA-256 | 바이트 |
| --- | --- | ---: |
| `screenshots/a_family.png` | `5698d374eda00c765f1cce7bb5a2007e072c2ef88f121224ce1ce189845d8d4d` | 114388 |
| `screenshots/a_household.png` | `990a2f3cad190c500f70d6a9e4c004ef51d287254c8444b3a520e573880af95d` | 107925 |
| `screenshots/a_spirit.png` | `2b7c40f3624010d6c7fbd198425a5894c175539a50a232bed9f33981bc5410d4` | 121773 |
| `screenshots/b_intake.png` | `a0d486ee33a370b2df9400e64192d58fe24c5b281e6a737529aca45c7c7c0720` | 96132 |
| `screenshots/b_paid.png` | `72d314bfd1aa4f45a26e9c6131fab222d3a21df393ae25683fe62a7f71fa5513` | 122908 |
| `screenshots/c_closed.png` | `28be34cf73c682f7d941738068270fe89691ac2734bc18bf4bacc39ef10bbffe` | 112904 |
| `screenshots/c_ledger.png` | `e6e97babfca3ba913a6dc10d869670917e7d200523c06e7432047c970e7b8ca5` | 120796 |
| `screenshots/d_donor_statement.png` | `6dfc6556e965ee5b3b9de5a4a554ff54e6d7215dff6eebec6d63022656d065e4` | 77429 |
| `screenshots/d_receipt_history.png` | `919f3fe56ba1447180a2328205e4dc09831c73264668c936ff8078146cc7d077` | 79722 |
| `screenshots/d_receipt_preview.png` | `181c786fa1deca1375529e077237731d65a05baff54573f718c7e5f18ede1a18` | 100904 |
| `screenshots/e_chukwon_preview.png` | `32cc83925ef60110cc6dab8e4578c9663f97ddd51c593b1b3fc4808ca86ca47b` | 95127 |
| `screenshots/e_print_hub.png` | `593d83b1baf5646ed31558402e9cec577ab803d442d85899b3c2336d092185f5` | 59110 |
| `screenshots/f_audit.png` | `b95179868efe92926fb153b8204147a78d3684c3d8709b8f2001dbf29c605487` | 118748 |
| `screenshots/f_denied.png` | `6f2c3b75c12d46c911a8f835e1a3cf8ec1e480b717a5e1b72d81df9d77af8c84` | 51186 |
| `screenshots/f_login.png` | `82236ab363f823efd1807df7caf0a6597a021c30f9564caf3c380c1347bce19f` | 22638 |
| `screenshots/g_dryrun.png` | `a78283a1f79bee41111faff4ae131010e75509e7be791b9dc7a3dd81caae7b58` | 76396 |
| `screenshots/g_reconciled.png` | `47100757d30e2b2caeee3937c3698a21c3c9de1ae90f0e33e0fcc18fce3f8ebb` | 67971 |
<!-- RUN:END -->
