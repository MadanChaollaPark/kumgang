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
exec nice -n 10 "$python" run_walkthroughs.py
