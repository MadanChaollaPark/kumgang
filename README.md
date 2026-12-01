# 연화 사찰 사무실

축원·행사 접수·수입지출을 위한 한국어 로컬 사찰 사무실 시제품입니다.

Windows에서 압축을 푼 뒤 **tools → Start Temple Office.cmd**를 열면 빈 사찰 자료 파일을 준비하고 브라우저에 로그인 화면을 엽니다. 최초 비밀번호는 실행 창에 표시됩니다. 정상 종료하려면 실행 창에서 `Ctrl+C`를 누릅니다.

가상 자료로 연습하려면 Python 3.12 이상에서 압축을 푼 폴더를 열고 다음 명령을 실행합니다.

```sh
python3 prototype/run.py
```

Windows PowerShell에서 Python 실행기를 사용하는 경우 `py -3.13 prototype/run.py`로 실행합니다.

브라우저에서 [로컬 사무실](http://127.0.0.1:8765)을 열고 터미널에 표시된 최초 관리자 비밀번호로 로그인합니다.

- [별도 사찰 자료 파일과 위패 대장 이관](docs/LOCAL_TEMPLE_PILOT.md)
- [설치와 운영자 계정 관리](docs/ADMIN_GUIDE.md)
- [종무실 업무 사용법](docs/USER_GUIDE.md)
- [CSV/XLSX와 SQLite 자료 이관](docs/MIGRATION_NOTE.md)
- [공개 근거와 업무 흐름](docs/WORKFLOW_GUIDE.md)
- [업무 검증표](PARITY_MATRIX.md) · [브라우저 검증 기록](walkthroughs/REPORT.md) · [대량 자료 계측](docs/BENCHMARK.md)

`bash prototype/run_tests.sh`로 근거, SQLite 및 HTTP 검사를 실행합니다. 시제품의 상세 옵션은 [실행 안내](prototype/README.md)에 있습니다.
