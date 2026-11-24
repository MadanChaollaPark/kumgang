# 시제품의 위험도에 따른 구문 실행 목표

| 모듈 | 최소 구문 실행률 | 중점 경로 |
| --- | ---: | --- |
| `kumgang.auth` | 88% | 로그인과 차단, 세션 만료, 역할 변경, 감사 연결 |
| `kumgang.maintenance` | 88% | 스키마별 복원, 관리자 확인, 손상으로 인한 거부, 원본 보존 |
| `kumgang.transfer` | 88% | CSV/XLSX 검증, 모호한 번호 검토, 재반영 방지, 실패 롤백 |
| `kumgang.services` | 90% | 접수·입금·원장·결산, 기부금 중복과 취소, 연결 데이터 검증 |
| `kumgang.web` | 90% | HTTP 권한, 검토·확정 요청, 출력 escaping, 한국어 오류 |
| `run.py` | 35% | 초기화 및 관리 명령. 하위 프로세스 CLI 검사는 아래 수치에 포함되지 않습니다. |

저장소 루트에서 다음 명령으로 단위 및 HTTP 검사 중 실행된 구문을 측정합니다. 이 측정은 목표와 비교하는 자료입니다.

```sh
mkdir -p STATE/logs/trace
nice -n 10 python3 -m trace --count --missing --summary --coverdir STATE/logs/trace \
  --ignore-dir /usr/lib:/usr/local/lib:/workspace/venv --module unittest discover \
  -s prototype/tests -p 'test_*.py'
```
