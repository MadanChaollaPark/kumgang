# Lane foundation-import · FOUNDATION (K04–K06 import replay, I9)

범위는 `STATE/PLAN.md` 3.1과 `docs/CONTRACTS.md`의 가져오기 계약을 따른다.

## Workflow notes

- **Observed** — 참고 제품의 축원 가족사항에서 이름, 관계, 생년, 음양, 순서를 확인하고 가족을 추가한다. 공식 영상 01 00:57, `docs/EVIDENCE_INDEX.md` EV-005.
- **Observed** — 영가의 복위는 영가 입력에서 지정한다. 공식 영상 01 01:54, `docs/EVIDENCE_INDEX.md` EV-007.
- **Inferred** — 관리자가 CSV 또는 XLSX에서 가족번호 충돌을 검토하고 `건너뛰기`를 확정하면 해당 행의 선택을 파일 SHA-256과 행 번호로 기록한다. 같은 파일을 다시 검토하면 반영한 행은 `변경 없음`, 건너뛴 가족은 `건너뛰기`로 집계된다. 파일을 그대로 다시 확정해도 추가 저장이나 감사 기록은 생기지 않는다.
- **Inferred** — 같은 원본 파일을 다시 올리고 `n행 가족 다시 검토`를 누르면 해당 가족 행과 기존에 연결된 세대를 확인한다. 선택한 한 행만 서명된 검토에 포함한다. 이미 반영된 다른 행의 가족과 현재 대주는 기존 가족 갱신 후보에서 제외한다. 확정 시 선택한 행의 기록을 `반영`으로 바꾸고 다른 행과 세대 정보 및 이후 수동 정정을 유지한다.
- **Inferred** — 전체 가져오기와 한 행 다시 검토에서 확정 전에 검토 대상 가족이 삭제되고 같은 세대에 같은 번호와 정보로 다시 등록되어도 현재 상태에서 다시 검토해야 한다. 이전 검토로 확정하면 가족, 가져오기 연결·행 결과, 감사 기록은 그대로 유지된다. 같은 확정 요청을 반복해도 가족이나 감사 기록은 추가되지 않는다. 파일 내용을 편집해서 다시 올리면 새 SHA-256으로 파일 전체를 검토한다.
- **Inferred** — 확정 시 변경된 세대와 가족마다 `import_change`에 한 건씩 변경 필드 이름을 기록하고 단일 `import.commit` 감사 기록에 연결한다. 감사 상세에는 행 집계, 저장 증가 건수, 최대 500건의 미리보기가 들어간다. 검토 선택, 저장, 변경 기록, 감사 기록은 하나의 트랜잭션에서 처리한다.
- **Inferred** — 이전 버전의 파일별 세대 및 가족 일치 기록은 그대로 사용한다. 행별 선택을 저장하기 전에 만든 일치 기록에서는 누락된 가족 일치만으로 건너뛴 행과 나중에 삭제된 가족을 구분할 수 없다.

## User guide steps

1. **Inferred** — 관리자로 `자료 가져오기`에서 CSV 또는 XLSX를 선택하고 `검토 시작`을 누른다.
2. **Inferred** — `n행 가족 처리`에서 기존 가족의 이름, 관계, 복위와 행사 연결 건수를 확인한다. 보류할 행은 `건너뛰기`를 고르고 `선택 검토` 후 `확정`한다. `가져오기 대조 결과`에서 저장 전, 예상, 실제 건수를 확인한다.
3. **Inferred** — 같은 파일을 다시 올려 `행별 검토`와 `검토 집계`에서 보류한 가족이 `건너뛰기`로 표시되는지 확인한다.
4. **Inferred** — 해당 행의 `n행 가족 다시 검토`를 누르고 `새 가족으로 추가` 또는 화면에 표시된 기존 가족 갱신을 고른다. `선택 검토`에서 변경값을 확인한 뒤 `확정`한다. 다시 검토하라는 안내가 나오면 현재 가족과 변경값을 확인한 뒤 처리 방법을 다시 선택한다. `가져오기 대조 결과`에서 가족 수를 확인한다. 같은 원본 파일을 다시 올리면 처리한 행에서 다시 검토 버튼이 사라진다.

## Questions for the temple administrator or 투투컴퓨터

- **Needs confirmation** — 공급받는 엑셀의 축원번호와 가족번호가 시스템 간에 유지되는지, 가족 관계와 음력 생년월일이 어떤 형식으로 제공되는지 확인한다.

## Proposed map appendix entries

- **Inferred** — K04–K05의 로컬 이관 기록에 CSV/XLSX의 건너뛴 가족 한 행 다시 검토를 추가한다. I9에는 감사 상세의 미리보기와 `import_change`의 전체 변경 기록을 기록한다.
- **Inferred** — K06의 가족번호 충돌 검토에서 새 가족을 추가해도 기존 가족에 연결된 복위와 행사 내역을 유지한다.

## Proposed parity matrix row update

- **Inferred** — K04–K06/I9 검증에는 CSV/XLSX 재검토, 한 행 다시 검토, 중복·동시 확정, 600건 감사 기록 및 롤백이 포함된다. `foundation_skip_replay.png`는 통합 Chromium 실행 후 근거로 연결한다.

## Contract requests

- **Inferred** — 한 행 다시 검토는 기존 관리자 화면과 행별 기록을 사용한다. 전체 가져오기와 한 행 다시 검토는 이미 설치된 스키마 9의 가족 식별값을 확인한다.

## Build report

Windows 번들 Python으로 `PYTHONUTF8=1`과 `-B`를 사용했다.

| 확인 | 결과 |
| --- | --- |
| `-m unittest discover -s prototype/tests -p test_lane_foundation_import.py -v` | 종료 코드 0, 12개 통과 |
| `-m unittest discover -s prototype/tests -p 'test_round[567].py' -k import -v` | 종료 코드 0, 18개 통과. 기존 `ImportIdentityTests`, 권한 검사, CLI, 재실행 검증 포함 |
| `-m unittest discover -s prototype/tests -p test_round3.py -k test_walkthrough_labels_exist_in_rendered_pages -v` | 종료 코드 0, 1개 통과 |
| `-m unittest discover -s prototype/tests -p test_contracts.py -k test_lane_scenarios_follow_discovery_contract -v` | 종료 코드 0, 1개 통과 |
| 새 폴더에 실행 파일 압축 해제 후 `prototype/run.py --reset --check` | 종료 코드 0 |
| Chromium (Node Playwright) | 건너뛰기, 대주 생년 수정, 한 행 다시 검토와 확정, CSV 대조, 중복 확정 거부 확인 |
| `git diff --check` | 종료 코드 0 |
