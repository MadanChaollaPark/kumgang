#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "${BASH_SOURCE[0]}")"
python=${KUMGANG_PYTHON:-}
if [[ -z "$python" ]]; then
    if [[ -x /workspace/venv/bin/python ]]; then
        python=/workspace/venv/bin/python
    else
        python=python3
    fi
fi
if ! command -v "$python" >/dev/null 2>&1; then
    echo "SKIP | Python 실행 파일을 찾을 수 없습니다. ($python)"
    exit 77
fi
if ! "$python" -c 'import playwright' >/dev/null 2>&1; then
    echo "SKIP | 이 실행 환경에 Playwright가 설치되어 있지 않습니다."
    exit 77
fi
if nice -n 10 "$python" run_walkthroughs.py; then
    :
else
    exit "$?"
fi

root=$(cd .. && pwd)
archive="$root/kumgang-deliverables.zip"
candidate="$root/.release-candidate.zip"
trap 'rm -f -- "$candidate"' EXIT
if ! bash ../tools/package.sh --output "$candidate"; then
    echo "실패 | 브라우저 검증 결과를 배포 파일로 묶지 못했습니다." >&2
    exit 1
fi
bash ../tools/check_release.sh "$candidate" "$archive"

digest=$(sha256sum "$archive")
printf '[%s KST] 패키지 | kumgang-deliverables.zip sha256=%s\n' \
    "$(TZ=Asia/Seoul date '+%Y-%m-%d %H:%M:%S')" "${digest%% *}" | tee -a output.log
