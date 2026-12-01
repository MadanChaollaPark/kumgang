# 연화 사찰 사무실

가상 연화사의 축원·행사 접수·수입지출을 위한 한국어 로컬 시제품입니다.

Python 3.13에서 압축을 푼 폴더를 열고 다음 명령을 실행합니다.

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
