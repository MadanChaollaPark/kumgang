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
실행 시작 2026-11-26 10:39:04 KST · 종료 2026-11-26 10:39:40 KST
통과 11 · 실패 0 · 건너뜀 0 · 종료 코드 0

| 화면 캡처 | SHA-256 | 바이트 |
| --- | --- | ---: |
| `screenshots/a_family.png` | `f63b6b138cef85eadb703e182315821832f3d7581b3d40f0012d2b5f10a0f762` | 127132 |
| `screenshots/a_household.png` | `a89446a8aebc7ac316d6e38ebf6109c94ceca331a886bfeb0d3203ed2c0822d7` | 118414 |
| `screenshots/a_spirit.png` | `c2a9d5c662571f322dcb8e4673be501aecc67a93dfc6160a58fac6a1b871be8a` | 135145 |
| `screenshots/b_intake.png` | `016e2ac3beb42148dda85de8c32eb45752d583e99886e8f141330cdabe9fd4b2` | 102014 |
| `screenshots/b_paid.png` | `d77f57877d93e1fe153083f3768df03f746e0198e9d08fb76866928abfd3ec76` | 127017 |
| `screenshots/c_closed.png` | `fa6c962ee41b20f6b4c28a814bf15628eb24f8a107732f882755e3c099482be1` | 117487 |
| `screenshots/c_ledger.png` | `6e96fe5a020303a1af4f3701110c0fa95b19c336a2c07b989c5d1d19d4b11e3a` | 124907 |
| `screenshots/d_donor_statement.png` | `49e49d501100eff425804c24771f179355f520c600680f4dbbb765e9f5399b44` | 84763 |
| `screenshots/d_receipt_history.png` | `c8e3b858c332f6f2eacd6e0707b351fc5d66376592b3076c121bd14d0b3b386b` | 83807 |
| `screenshots/d_receipt_preview.png` | `3630849a34d649376fa5053b0703bd732589d3e55b1a4a862b49ea386d10f75b` | 104899 |
| `screenshots/d_statement_reissued.png` | `0e8491bad334fd5ec48dd62a536bcb6b74b22e1995314b66d2a66cef9bfb72fd` | 90882 |
| `screenshots/e_chukwon_preview.png` | `99b0c97b2146df83095f504cd3ce7202a06024089d6b4a462738a7903e932ae8` | 99296 |
| `screenshots/e_print_hub.png` | `28899813385d09bb80f3ca8b0f06f8f88e664c9e325ba627224344f1878bcac7` | 63311 |
| `screenshots/f_audit.png` | `76c5c85520f6a283b4c49d0fc4d4ed0153d4982740f6d2eab6140a832769ce6b` | 131950 |
| `screenshots/f_denied.png` | `64647dc9c2f8cc59144af08f44804940733a25eaf05894fa089f2d805abab60c` | 58754 |
| `screenshots/f_login.png` | `a282ac22e9a6f7eb90b80c56b3110c86d69a911bb5867e0f18494b8e0a091f44` | 22497 |
| `screenshots/g_dryrun.png` | `79a8e6c630189d78a9a8cd74b535c3ce4285bbdf7faa71f81a604c26884fb3da` | 80422 |
| `screenshots/g_reconciled.png` | `fb3ba2c054dd719628c6a87257785472309b429122f8ff06efa0bfbd74286d76` | 72101 |
| `screenshots/k18_rite_print.png` | `07b69e17f05b6f60811503082916663d7532eeb04d5d730e80621acbab08351c` | 76952 |
| `screenshots/k21_two_copies.png` | `861385ea12650fac13f7b66080d2ee7768fc2c5fa5bec43d2dc889f5170337ef` | 154662 |
| `screenshots/k24_closed.png` | `3c522fee17428aad790e653f3f8cfb923f5039f42890daf057702923f18b7c35` | 101697 |
| `screenshots/k24_schedule.png` | `6a46659c82ff23ec5335f3f7339f0d3e82d8b7faaca83e4b06f8c115e1d99015` | 95006 |
| `screenshots/k25_archived.png` | `6228dbce53475d583de10b7a790f7bbde0c8a49e53531a7e2732ada6f787a718` | 92261 |
| `screenshots/k25_review.png` | `dd218278d104c2a878026990a3297e136a71b6c3c6aae9190d135e4631224dff` | 96028 |
<!-- RUN:END -->
