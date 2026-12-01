# 로컬 사찰 자료 파일 사용

시연 자료와 별도의 경로에서 실제 사찰 자료를 준비합니다. Windows의 PowerShell에서 프로젝트 폴더를 열고 실행합니다.

```powershell
$database = Join-Path $env:LOCALAPPDATA 'YeonhwaTemple/office.db'
python prototype/run.py --live --db $database --check
python prototype/run.py --live --db $database
```

최초 준비 때 표시된 비밀번호로 `admin`에 로그인하고 **비밀번호 변경**을 엽니다. 사찰 파일에는 빈 업무 장부와 기본 계정과목이 준비됩니다. 이후 같은 파일을 열면 저장한 자료를 이어서 사용할 수 있습니다.

## 위패 대장 사본 이관

지원하는 XLSX는 `명단, 법명, 영가수, 엄부, 자모, 조부, 조모, 증조부모, 고조부모, 기타, 입금확인` 또는 `순번, 법명, 이름, 신청, 열1`이 셋째 행에 있는 양식입니다. 원본은 보관하고 사본 경로를 지정합니다.

```powershell
python prototype/run.py --db $database --archive-memorial '위패 대장 사본.xlsx' --actor admin
```

행 수, 검토 필요 행 수, 영가 입력 칸 수를 원본과 대조합니다. 검토 결과의 `review_token`을 입력해 확정합니다.

```powershell
python prototype/run.py --db $database --archive-memorial '위패 대장 사본.xlsx' --actor admin --commit --review-token '<검토 결과의 확인값>'
```

웹에서 **자료 가져오기 → 위패 자료 보관함**을 엽니다. 시트의 원래 행 번호, 병합 범위 시작 행, 영가 기록, 신청 및 입금 확인 원문을 볼 수 있습니다. **검토 필요 행**을 선택하면 명단이 서로 다른 병합 범위와 기재가 빠진 행이 표시됩니다. 동일 파일을 다시 가져오면 기존 보관 기록을 사용합니다.

보관함은 이전 위패 원장의 조회용입니다. 축원·영가·접수·회계에 반영할 정보는 종무원이 원본 증빙과 일치 여부를 확인한 뒤 각 업무 화면에서 등록합니다. 금강장사 네이티브 백업, 옛 한셀 양식, 재무 PDF 및 다른 열 구성의 파일은 별도 매핑이 필요합니다.

## 보관 및 복원

자료 파일과 원본 복사본은 사용자 계정에서 관리합니다. 위패 대장을 이관한 뒤 [관리자 안내](ADMIN_GUIDE.md)의 백업과 복원을 사용합니다. 백업에는 보관함의 자료가 포함됩니다. 시험과 브라우저 화면 캡처에는 가상 자료를 사용합니다.
