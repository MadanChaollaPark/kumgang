# Lane foundation-import · FOUNDATION (K04–K06 import replay, I9)

범위는 `STATE/PLAN.md` 3.1과 `docs/CONTRACTS.md`의 스키마 7 가져오기 계약을 따른다.

## Workflow notes

- **Observed** — 참고 제품의 축원 가족사항에서 이름, 관계, 생년, 음양, 순서를 확인하고 가족을 추가한다. 공식 영상 01 00:57, `docs/EVIDENCE_INDEX.md` EV-005.
- **Observed** — 영가의 복위는 영가 입력에서 지정한다. 공식 영상 01 01:54, `docs/EVIDENCE_INDEX.md` EV-007.
- **Inferred** — 관리자가 CSV 또는 XLSX에서 가족번호 충돌을 검토하고 `건너뛰기`를 확정하면 해당 행의 선택을 파일 SHA-256과 행 번호로 기록한다. 같은 파일을 다시 검토하면 반영한 행은 `변경 없음`, 건너뛴 가족은 `건너뛰기`로 집계된다. 파일을 그대로 다시 확정해도 추가 저장이나 감사 기록은 생기지 않는다.
- **Inferred** — 정정 파일을 다시 올리면 정정한 행은 새 파일의 SHA-256에 `반영`으로 기록된다. 같은 파일을 재검토하면서 기존 CLI의 `--choice family_행번호=new`를 지정해 확정하면 해당 파일의 기존 선택이 `반영`으로 바뀐다. 같은 파일의 다른 반영 행과 이후 수동 정정을 유지한다.
- **Inferred** — 확정 시 변경된 세대와 가족마다 `import_change`에 한 건씩 변경 필드 이름을 기록하고 단일 `import.commit` 감사 기록에 연결한다. 감사 상세에는 행 집계, 저장 증가 건수, 최대 500건의 미리보기가 들어간다. 검토 선택, 저장, 변경 기록, 감사 기록은 하나의 트랜잭션에서 처리한다.
- **Inferred** — 이전 버전의 파일별 세대 및 가족 일치 기록은 그대로 사용한다. 행별 선택을 저장하기 전에 만든 일치 기록에서는 누락된 가족 일치만으로 건너뛴 행과 나중에 삭제된 가족을 구분할 수 없다.

## User guide steps

1. **Inferred** — 관리자로 `자료 가져오기`에서 CSV 또는 XLSX를 선택하고 `검토 시작`을 누른다.
2. **Inferred** — `n행 가족 처리`에서 기존 가족의 이름, 관계, 복위와 행사 연결 건수를 확인한다. 보류할 행은 `건너뛰기`를 고르고 `선택 검토` 후 `확정`한다. `가져오기 대조 결과`에서 저장 전, 예상, 실제 건수를 확인한다.
3. **Inferred** — 같은 파일을 다시 올려 `행별 검토`와 `검토 집계`에서 보류한 가족이 `건너뛰기`로 표시되는지 확인한다.
4. **Inferred** — 원본에서 가족 정보를 정정한다. 다른 사람을 추가하려는 경우 잘못 지정한 가족번호를 비우고 이름, 관계, 생년월일을 확인한다. 정정한 파일을 올리고 다시 검토한 뒤 `확정`한다.

## Questions for the temple administrator or 투투컴퓨터

- **Needs confirmation** — 공급받는 엑셀의 축원번호와 가족번호가 시스템 간에 유지되는지, 가족 관계와 음력 생년월일이 어떤 형식으로 제공되는지 확인한다.

## Proposed map appendix entries

- **Inferred** — K04–K05의 로컬 이관 기록에 CSV/XLSX의 행별 건너뛰기 재확인과 정정 파일 재검토를 추가한다. I9에는 감사 상세의 미리보기와 `import_change`의 전체 변경 기록을 기록한다.
- **Inferred** — K06의 가족번호 충돌 검토에서 새 가족을 추가해도 기존 가족에 연결된 복위와 행사 내역을 유지한다.

## Proposed parity matrix row update

- **Inferred** — K04–K06/I9를 IN-PROGRESS로 유지하고 `test_lane_foundation_import.py`의 CSV/XLSX 재검토, 정정, 600건 감사 기록 및 롤백 테스트를 추가한다. `foundation_skip_replay.png`는 통합 Chromium 실행 후 근거로 연결한다.

## Contract requests

- **Inferred** — 정정 파일의 재검토는 기존 관리자 화면과 스키마 7 계약으로 처리한다.

## Build report

Windows 번들 Python으로 `PYTHONUTF8=1`과 `-B`를 사용했다.

| 확인 | 결과 |
| --- | --- |
| `-m unittest discover -s prototype/tests -p test_lane_foundation_import.py -v` | 종료 코드 0, 8개 통과 |
| `-m unittest discover -s prototype/tests -p 'test_round[567].py' -k import -v` | 종료 코드 0, 18개 통과. 기존 `ImportIdentityTests`, 권한 검사, CLI, 재실행 검증 포함 |
| `-m unittest discover -s prototype/tests -p test_round3.py -k test_walkthrough_labels_exist_in_rendered_pages -v` | 종료 코드 0, 1개 통과 |
| `-m unittest discover -s prototype/tests -p test_contracts.py -k test_lane_scenarios_follow_discovery_contract -v` | 종료 코드 0, 1개 통과 |
| `discover_scenarios()`, `lane_labels()`, `CORE_SCENARIOS` 등록 확인 | 종료 코드 0. 시나리오 G와 FOUNDATION 등록, FOUNDATION 레이블 15개 확인 |
| `git diff --check` | 종료 코드 0 |

Ubuntu 전체 테스트와 시나리오 G 및 FOUNDATION의 Chromium 실행은 통합 후 운영자가 수행한다.
