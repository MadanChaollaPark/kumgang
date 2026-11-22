# Round 4 · 빌더 보고

근거 검사 4개와 단위·HTTP 테스트 97개를 통과했다. 축원 삭제 거부, 영수증 납부자 확인, 로컬 로그인·권한·감사, 이전 버전의 동의·주소불명 검토를 구현했다. 추가 작업으로 로컬 SQLite 백업·복원과 실행 줄 커버리지 측정을 마쳤다. 브라우저 실행은 이 환경의 TCP 바인딩 제한으로 A–F 모두 SKIP, 종료 77이었다.

## 수행한 작업과 변경 파일

| 단계 | 변경과 검증 | 파일 |
| --- | --- | --- |
| A1 · 축원 삭제 | 수입·지출 또는 납부 기록과 활성 미수 접수의 삭제 거부가 HTTP 422와 한국어 안내를 반환한다. 결산 귀속, 미수 접수와 배정된 자리가 보존된다. | `prototype/kumgang/services.py`, `prototype/kumgang/web.py`, `prototype/tests/test_round3.py`, `prototype/tests/test_round4.py` |
| A2 · 기부금영수증 | 거래 ID, 축원, 연도, 기부자명과 로그인 계정을 묶어 HMAC 확인값을 만든다. 변경 후 재확인, 다른 사용자 확인값 거부, 빈 납부자 기본값 표시, 취소·재발급을 검사했다. 초기 가상 시주에는 입금자명을 명시했다. | `prototype/kumgang/db.py`, `prototype/kumgang/services.py`, `prototype/kumgang/seed.py`, `prototype/kumgang/web.py`, `prototype/tests/test_round2.py`, `prototype/tests/test_round3.py`, `prototype/tests/test_round4.py`, `prototype/tests/test_services.py` |
| B1–B7 · 로그인과 감사 | 솔트가 있는 scrypt 비밀번호, 해시로 저장한 세션, 로그인 제한, 역할별 서버 권한, 로컬 계정·비밀번호 관리, 조회와 연결 검사가 가능한 감사 화면을 추가했다. 업무 POST와 감사는 같은 쓰기 트랜잭션을 사용한다. 변경 필드명과 구조화된 값은 남기고 자유 입력 원문과 개인 식별 값은 제외했다. | `prototype/kumgang/auth.py`, `prototype/kumgang/db.py`, `prototype/kumgang/web.py`, `prototype/kumgang/static/app.css`, `prototype/run.py`, `prototype/README.md` |
| B8–B10 · 접근 검증 | 가상 관리자·종무원·조회 계정으로 직접 POST, 세션 만료·회전·무효화, 감사 기록 변경 거부, 감사 실패 시 업무 롤백을 검사했다. 시나리오 A–E에 로그인 절차를 추가하고 F의 로그인·403·감사 조회 화면을 작성했다. 인증된 HTTP와 403 응답으로 필요한 선택자를 점검했다. | `prototype/tests/test_web.py`, `prototype/tests/test_round3.py`, `prototype/tests/test_round4.py`, `walkthroughs/run_walkthroughs.py` |
| C · 이전 표시 검토 | 기존 자료를 처음 업그레이드할 때 켜진 표시를 검토 대상으로 지정한다. 축원검색 필터와 종무원 이상 확인 경로를 추가했다. 확인 전 문자 보관과 봉투·라벨에서 제외하고 확인 후 자격을 재계산한다. | `prototype/kumgang/db.py`, `prototype/kumgang/services.py`, `prototype/kumgang/web.py`, `prototype/tests/test_round4.py`, `prototype/README.md` |
| D · 증거·실행기 | Python 탐색과 Playwright 미설치 시 SKIP을 추가했다. 아카이브 로그와 파일 수를 확인해 인덱스를 재생성했다. 영향받은 업무의 테스트, 화면 근거 및 열린 항목을 갱신했다. | `walkthroughs/run.sh`, `walkthroughs/REPORT.md`, `walkthroughs/output.log`, `work/index_gaps.md`, `work/make_index.py`, `sources/INDEX.md`, `PARITY_MATRIX.md`, `STATE/BUILD_REPORT.md` |
| 추가 · 백업·복원 | SQLite 스냅숏, 무결성·외래 키·감사 연결 검사, 기존 백업 덮어쓰기 방지와 최신 스키마 보호를 추가했다. 가상 파일을 대상으로 CLI 왕복과 오류 시 원본 보존을 검사했다. 복원 시 세션을 폐기하고 복원 기록을 남긴다. | `prototype/kumgang/db.py`, `prototype/kumgang/maintenance.py`, `prototype/run.py`, `prototype/tests/test_round4.py`, `prototype/README.md`, `PARITY_MATRIX.md` |

`test_closed_household_donation_blocks_delete_and_keeps_attribution`의 기대 HTTP 상태를 200에서 422로 되돌렸다. 기존 발급 테스트의 가상 원장에 명시적 입금자명을 추가했고, 납부자 불일치 발급 테스트는 화면에서 받은 확인값을 제출하도록 수정했다. 인증을 추가하며 기존 요청 로그 테스트에 관리자 쿠키를 전달했다. 기존 업무 검증과 동시 발급 검증은 계속 실행한다.

## 실행한 명령과 결과

명령은 `/workspace/kumgang`에서 실행했다. 빌더 환경의 HTTP 테스트는 운영 핸들러에 실제 요청 바이트를 전달한다. 표의 근거 테스트와 단위·HTTP 테스트는 별도 집계다.

| 시점 | 명령 | 종료 | 결과 |
| --- | --- | ---: | --- |
| A 첫 실행 | `nice -n 10 bash prototype/run_tests.sh` | 1 | 근거 4 통과, 단위·HTTP 65 통과, 새 테스트 데이터 설정 오류 6. 회비 접수의 참가자와 시주금 계정 목을 명시해 수정했다. |
| A 재실행 | `nice -n 10 bash prototype/run_tests.sh` | 0 | 근거 4, 단위·HTTP 71 통과. 실패 0. |
| B 인증 연결 | `nice -n 10 bash prototype/run_tests.sh` | 0 | 근거 4, 단위·HTTP 71 통과. 실패 0. |
| B 권한·감사 및 F | `nice -n 10 bash prototype/run_tests.sh` | 0 | 근거 4, 단위·HTTP 92 통과. 실패 0. 감사 오류 모의 테스트가 HTTP 503을 확인하도록 후속 실행에서 정리했다. |
| C | `nice -n 10 bash prototype/run_tests.sh` | 0 | 근거 4, 단위·HTTP 95 통과. 실패 0. |
| D | `nice -n 10 bash prototype/run_tests.sh` | 0 | 근거 4, 단위·HTTP 95 통과. 실패 0. |
| 추가 작업 및 최종 | `nice -n 10 bash prototype/run_tests.sh` | 0 | 각각 근거 4, 단위·HTTP 97 통과. 실패 0. |
| Python | `python3 -m py_compile prototype/kumgang/*.py prototype/tests/*.py prototype/run.py walkthroughs/run_walkthroughs.py` | 0 | 구문 오류 0. |
| JS / 실행기 | `node --check prototype/kumgang/static/app.js` 및 `bash -n walkthroughs/run.sh` | 각각 0 | 오류 0. |
| 브라우저 | `bash walkthroughs/run.sh` | 77 | 통과 0, 실패 0, SKIP 6. 로컬 TCP 바인딩이 거부되어 Chromium에 도달하지 못했다. 임시 경로와 프로세스를 정리했다. |
| Playwright 미설치 분기 | `KUMGANG_PYTHON=/usr/bin/python3 bash walkthroughs/run.sh` | 77 | 미설치 SKIP 안내 1건. |
| 아카이브 | `tail -4 work/archive.log`, `nice -n 10 python3 work/make_index.py` | 각각 0 | `ARCHIVE_DONE 2339`, 로컬 파일 2,329개, 변환 텍스트 2,003개를 확인했다. 인덱스 재생성 결과 `ok 560`. |
| 아카이브 문구 | `grep -n "still in progress" sources/INDEX.md` | 1 | 일치 0. |
| 삭제 안내 | `grep -c "보관 처리" prototype/kumgang/services.py` | 1 | 일치 0. |
| 비밀값 문구 | 아래 검색 명령 | 1 | 앱 코드와 실행 문서에서 일치 0. 가상 비밀번호·토큰 원문 부재는 HTTP/CLI 테스트에서 별도 확인했다. |
| 변경 검사 | `git diff --check -- prototype walkthroughs docs PARITY_MATRIX.md STATE/BUILD_REPORT.md work sources/INDEX.md` | 0 | 공백 오류 0. 업무표에는 K01–K26이 순서대로 있고 IN-PROGRESS 21, TODO 5, VERIFIED 0이다. |

비밀값 검색에 사용한 명령

```sh
grep -rnIE "KUMGANG_ADMIN_PASSWORD=|password *= *['\"][^'\"]+['\"]" prototype/kumgang prototype/run.py prototype/README.md walkthroughs
```

Round 4 빌더 로그는 로컬 `STATE/logs/round4_builder_*.log`에 있다. Round 3 드라이버의 A–E 화면은 [당시 기록](logs/iter03_walkthrough_tests.txt)의 2026-11-22 20:55:50–54 KST 통과 5개와 대응한다. Round 4 화면 수집은 [브라우저 보고서](../walkthroughs/REPORT.md)에 표시했다.

## 실행 줄 커버리지

공개 패키지 설치를 아래 두 명령으로 시도했다. 각각 종료 1이며 패키지 후보를 받지 못했다.

```sh
nice -n 10 env TMPDIR="$PWD/prototype/data/.round4-pip" PIP_DISABLE_PIP_VERSION_CHECK=1 /workspace/venv/bin/pip install --no-cache-dir --retries 0 --timeout 8 --target "$PWD/prototype/data/.round4-coverage" coverage
nice -n 10 env TMPDIR="$PWD/prototype/data/.round4-pip" PIP_DISABLE_PIP_VERSION_CHECK=1 /workspace/venv/bin/pip install --index-url https://pypi.org/simple --no-cache-dir --retries 0 --timeout 8 --target "$PWD/prototype/data/.round4-coverage" coverage
```

표준 라이브러리 `trace`로 단위·HTTP 테스트 프로세스의 실행 줄을 측정했다. 종료 0, 97개 통과, 실패 0이다.

```sh
nice -n 10 python3 -m trace --count --missing --summary --coverdir prototype/data/.round4-trace --ignore-dir /usr/lib:/usr/local/lib:/workspace/venv --module unittest discover -s prototype/tests -p 'test_*.py'
```

| 모듈 | 실행 가능 줄 | 커버리지 |
| --- | ---: | ---: |
| `auth.py` | 207 | 91% |
| `db.py` | 78 | 98% |
| `maintenance.py` | 60 | 18% |
| `seed.py` | 120 | 100% |
| `services.py` | 799 | 94% |
| `web.py` | 1585 | 95% |
| `run.py` | 84 | 36% |

이 측정은 테스트 프로세스의 줄만 집계한다. 별도 프로세스로 실행하는 CLI와 브라우저 흐름의 줄 커버리지, 분기 커버리지는 미측정이다. 핵심 서비스 및 인증 코드의 출시 목표로 실행 줄 80% 이상과 권한 거부·롤백·세션 폐기·기부자 재검토 시나리오의 지속 통과를 제안한다.

## 열린 검증과 작업

- A–F의 Round 4 브라우저 실행과 F의 가상 데이터 화면 `f_login.png`, `f_denied.png`, `f_audit.png`는 드라이버와 검토자 확인을 기다린다. 삭제 거부, 불일치 납부자 확인, 이전 플래그 확인의 별도 브라우저 장면도 열린 상태다.
- 마이그레이션 전의 시주 기록은 입금자 기본값 여부를 복원할 근거가 부족하다. 확인값에는 거래 ID와 기부자 정보가 들어가며 같은 ID의 원장 값이 다른 작업자에 의해 수정된 경우의 재검토는 열려 있다. SQLite 파일 전체를 다시 구성할 수 있는 로컬 관리자에 대한 외부 감사 기준점도 열려 있다.
- 법정 영수증 양식, 업체 백업 호환성, CSV/XLSX 이관과 조정, 10,000명 벤치마크, 설치 패키지 검증 및 다음 계획의 업무 격차는 `PARITY_MATRIX.md`와 `STATE/PLAN.md`의 열린 범위를 따른다.

SUMMARY: Round 4 근거 검사 4개와 단위·HTTP 97개 통과. 브라우저 A–F는 TCP 제한으로 종료 77이며 드라이버 검증 대기.
