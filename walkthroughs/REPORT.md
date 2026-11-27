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
실행 시작 2026-11-27 22:23:17 KST · 종료 2026-11-27 22:23:55 KST
통과 13 · 실패 0 · 건너뜀 0 · 종료 코드 0

| 화면 캡처 | SHA-256 | 바이트 |
| --- | --- | ---: |
| `screenshots/a_family.png` | `a4a6aa6ab8d780a6c36d0b70dda26b851b491c2bd604a38977c94d1da019a2e4` | 125513 |
| `screenshots/a_household.png` | `c7fe202ba56da31b4b46679eb1de124936a8f6234defdba3a4a6eb02d279089f` | 117327 |
| `screenshots/a_spirit.png` | `c6b966b2a4e539ed917378ac3d3cd6868a4f63ab9db3134c5fa08c0eeaafb637` | 133421 |
| `screenshots/b_intake.png` | `f99b8d6132e8867f298ae0e00a91659bacc25659326f2d0267ef1da8c2af348e` | 100123 |
| `screenshots/b_paid.png` | `eb7deb2f8d1b35b5d5209506bc13f26954af54786a48ef6a5d098a2abfa43708` | 126297 |
| `screenshots/c_closed.png` | `a19f1c6064ccd998a7598d005daa380f3cdbae8a50e19003cb6d64ca0e14664f` | 116779 |
| `screenshots/c_ledger.png` | `84c5a284c83255aadd06779814265512ab23cc3b0fed60ee87d7b4c739a8fdce` | 124171 |
| `screenshots/d_donor_statement.png` | `bb4f844f4689e8ed37db7c6918d4a188724c67416fcfcd59ff83f238bd0f3409` | 84724 |
| `screenshots/d_receipt_history.png` | `d56210cf04dc32ae2340cf39a94022ccc03fea52ae930d5eff5b9217966a31e2` | 83575 |
| `screenshots/d_receipt_preview.png` | `ca5f06094001404a57ba40b154e254d5e566125ef114909f8e8dff7bee6c330c` | 104706 |
| `screenshots/d_statement_reissued.png` | `10871ed527ef6ce20436b37fff44ef6291a6935b1490020e1664c8f8c3ea644f` | 90875 |
| `screenshots/e_chukwon_preview.png` | `b7d28908db23c8917dc4aad4283ee8924f4e1359ee91dbe1fb44f1fec7f20384` | 99062 |
| `screenshots/e_print_hub.png` | `16588e71be3b199e28385c56a8f29563782850421cb6945d69ffeb8a0ed2c92d` | 63141 |
| `screenshots/f_audit.png` | `4431b6c187478aef7f0e9508e7cc7e5dfc474da376437681d57b013906d5ffe8` | 131367 |
| `screenshots/f_denied.png` | `a45bb965ba053ce2a8d5c2855941433c77c568b3870a48e7817882cb3e573f31` | 57186 |
| `screenshots/f_login.png` | `533c5fbe14a8d8d064a1daec2d316844c34b3a061c130d7eb63dff7aa00e42a3` | 22411 |
| `screenshots/foundation_skip_replay.png` | `a105aec8e3d2b4721ca50518dfb6768089a4b3145319fad67d6772b9a4579f40` | 79812 |
| `screenshots/g_dryrun.png` | `b4c0462bef59a95fa07c608cc162341f6237d99fc6727d415986259783b71e82` | 80255 |
| `screenshots/g_reconciled.png` | `99b26570351319657807a9d7b1c5b6cd6ea3ce9ea20630d0a496a615e73d3577` | 71937 |
| `screenshots/k18_custom_kept.png` | `3d7af0ae9cae0a404c848aaf5eb4a2dec8fb4e1e4f16864aa04600565919d800` | 110106 |
| `screenshots/k18_rite_list.png` | `43dd0bc6928fb96f31918d094d40202a53f5188ae4e7d459ab0f85ca7006d202` | 83884 |
| `screenshots/k18_rite_print.png` | `7e6275d7c397c1629c15f9a6d8b2d3e544cdfd3d2d29f793bcb1a5ee03f58e12` | 76165 |
| `screenshots/k21_two_copies.png` | `a7b0c2825696899d87017b7a5c4f531b5a8b069c84361095c89233307ed99a82` | 154459 |
| `screenshots/k21_voided.png` | `e78b2de8a3405f97396ac847a12103784b9a934c61e19a43a63ac4572468948d` | 169767 |
| `screenshots/k24_closed.png` | `b4ff47684561c735646458651a28467bb77c64b41882510bbb033a5a794ff504` | 101095 |
| `screenshots/k24_schedule.png` | `5242df760427898bffd490fce11e10fc192256ea025dd36b36eb033a91baec2e` | 94780 |
| `screenshots/k25_archived.png` | `fd970d29c4398cd4eba47dea01185e0cfa721cec9a375557bec3bb0cebfc36e9` | 92183 |
| `screenshots/k25_handoff.png` | `c00d361592bedc342d379974c281ebdef697ba17a3be518820239992534727eb` | 97677 |
| `screenshots/k25_review.png` | `abd7b042ac603a5b9906aa125c78635ab051eb6b4c6992926d7856e7703469e9` | 95924 |
| `screenshots/k26_calendar_locked.png` | `0348028014a1399f892386282f02981fe9cd4e05d4272fa27038b3e4d0bc8666` | 86632 |
| `screenshots/k26_plan_print.png` | `60aa2069670d312d5ff2f31a464288a814a5ea54936eb865af4dea140a7d6b0f` | 87805 |
<!-- RUN:END -->
