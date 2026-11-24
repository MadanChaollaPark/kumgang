# 종무실 브라우저 검증

각 시나리오는 `--reset`으로 준비한 독립 임시 가상 자료와 별도 Chromium 페이지에서 실행합니다. A–E와 G는 임시 관리자 계정으로 로그인한 뒤 시작합니다.

| 시나리오 | 수행 순서 | 확인하는 결과 | 캡처 경로 | 업무 ID |
| --- | --- | --- | --- | --- |
| A · 축원·가족·영가 | 신규 축원에서 대주와 주소 저장 → 배우자와 생일 저장 → 복위를 선택해 영가 저장 | 새 양식의 주소불명·문자 수신 동의 해제, 입력 초점과 Enter 저장, 영가 행의 성별 여와 복위 가상별가람 | `screenshots/a_household.png`, `screenshots/a_family.png`, `screenshots/a_spirit.png` | K04, K05, K06, K25의 동의 기본값 |
| B · 인등 접수와 분납 | 가상 축원 검색 → 대웅전 인등 선택 → 2번 위치에 30,000원 접수 → 후속 입금 → 당일 원장 | 100,000원 동참금, 위치와 미수 70,000원, 잔금 납부 뒤 미수 0원, 두 입금이 같은 인등 계정으로 원장에 반영 | `screenshots/b_intake.png`, `screenshots/b_paid.png` | K15, K16 |
| C · 수입·지출과 일일 결산 | 오늘 시주금 수입 50,000원과 사무용품 지출 12,000원 입력 → 당일 합계 → 마감 확인 → 저장 전 확보한 수정 주소 재접속 | 수입·지출·순액·거래 건수 증분, 두 행의 결산 상태, 결산 행 수정 화면의 HTTP 422와 한국어 안내 | `screenshots/c_ledger.png`, `screenshots/c_closed.png` | K22, K23, K24의 일일 결산 |
| D · 기부금영수증 | 시주금이 있는 초기 축원에 두 회비 항목 추가 → 시주금으로 발급 → 발급내역에서 해당 건 선택 → 기부자별 발급명세서 → 영수증 취소 → 같은 시주로 재발급 → 두 건을 명세서에서 조회 | 기도·인등 회비 제외, 식별번호 가림, 발급 번호와 직인 자리, 명세서 합계 80,000원과 금 팔만원정, 취소 건 별도 표시와 재발급 합계 일치 | `screenshots/d_receipt_preview.png`, `screenshots/d_receipt_history.png`, `screenshots/d_donor_statement.png`, `screenshots/d_statement_reissued.png` | K19, K20 |
| E · 전체신도 인쇄 | 전체신도와 축원문을 선택해 미리보기 → 돌아가기 | 두 세대 이상의 대주·가족 표시, 설정 화면에서 선택한 대상과 양식 유지 | `screenshots/e_print_hub.png`, `screenshots/e_chukwon_preview.png` | K12 |
| F · 권한·감사 | 로그인 화면 → 조회 계정의 원장 입력 시도 → 관리자 감사 기록 조회 | HTTP 403과 한국어 안내, 감사 기록의 시간·작업자·작업 열, 거부 및 로그인 기록 | `screenshots/f_login.png`, `screenshots/f_denied.png`, `screenshots/f_audit.png` | K01, K22 |
| G · 가져오기·내보내기 | 동명·동일 휴대전화의 가상 CSV를 올려 검토 → 새 세대 선택 → 확정 → 신도 Excel 다운로드 | 검토 필요 1행, 축원·가족의 예상과 실제 각각 1건 증가, XLSX에서 새 축원번호 확인 | `screenshots/g_dryrun.png`, `screenshots/g_reconciled.png` | K01, K04, K05 |

3–5차 드라이버 실행에서 각각 A–E, A–F, A–G가 통과했습니다. [실행 로그](output.log)

<!-- RUN:BEGIN -->
실행 시작 2026-11-24 20:11:59 KST · 종료 2026-11-24 20:12:11 KST
통과 7 · 실패 0 · 건너뜀 0 · 종료 코드 0

| 화면 캡처 | SHA-256 | 바이트 |
| --- | --- | ---: |
| `screenshots/a_family.png` | `075c9ba2ff4b0aa436e81eda7e0db0654aa61f8f83274366e5a0c44d3caab793` | 114094 |
| `screenshots/a_household.png` | `b3b9957767bb7688ccc6a4a4411c94aa1e89263eb8e95aa36fdd94906af553e5` | 107618 |
| `screenshots/a_spirit.png` | `c3788f53a216a0d00541f1d26fcdfa45636f712cf6740024b1b893a87118c9e5` | 121475 |
| `screenshots/b_intake.png` | `8d708cae8afc20ed3f578ffe8d6b14907b86304e4ee242a7554b5e45a13d23b3` | 95875 |
| `screenshots/b_paid.png` | `f5bedf1592e8e5ac3d19e4b2706d2abb50e841465b827a5e1aec6389ff6d23cf` | 122187 |
| `screenshots/c_closed.png` | `588af34f3e55e89137b1f33ac1de45f7e7dd20e4cc9ab30ebd83091bfa2947a9` | 112329 |
| `screenshots/c_ledger.png` | `45ffc96c1759baab61562ebae8eb23863acee7bcfdf71761c23a7a0a2e0d78f8` | 120079 |
| `screenshots/d_donor_statement.png` | `d4dcce6893cd75b2d86d6a3510c70e6131d19a2c4c25299ace5160a31aa82faf` | 80598 |
| `screenshots/d_receipt_history.png` | `bddc8e979ddac8c1034bd8d3f4e3f2724c7450039c0e05179cc6484e646b22e3` | 79405 |
| `screenshots/d_receipt_preview.png` | `4999980f10172876aa9605a8a9b238d15cd27de66a873ea0bddf0458e5ef293b` | 100516 |
| `screenshots/d_statement_reissued.png` | `d3773d765fe2cd50b147a0279952d7d45d0aaa4f25391d6dcb32618476d96c17` | 86775 |
| `screenshots/e_chukwon_preview.png` | `5c2440c621095c02638f79404be1c1e646c7f717910c654f27d659eb25436dfc` | 94899 |
| `screenshots/e_print_hub.png` | `cd5b187f7d6aa59326978b8ad4cff3182705c1b72a109904bd9e8c8a1f79bac7` | 58876 |
| `screenshots/f_audit.png` | `0206211caf57649a7af2ce4029262f5704999b74e4c9bbd9a0efba6b86a726d1` | 126066 |
| `screenshots/f_denied.png` | `7df16062894682e5d95fc0194f8df9bb8d260387d2f30a1f468e92fd8857644a` | 51026 |
| `screenshots/f_login.png` | `a522695049029c3532bb3c166c9de02903566f5d59189ddb3d80894f7d9bea30` | 22511 |
| `screenshots/g_dryrun.png` | `dd9fd2543585e9206e35afb1a4c3f82d0b9ed45cb7dfce64897b0d641e2a5e67` | 76171 |
| `screenshots/g_reconciled.png` | `6704b1a854c5b2c09aa6e63c90c68b3165f6f0bc47b12579165dbe470556ef9c` | 67727 |
<!-- RUN:END -->
