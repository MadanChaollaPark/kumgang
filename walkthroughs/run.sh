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
if ! bash ../tools/package.sh; then
    echo "실패 | 브라우저 검증 결과를 배포 파일로 묶지 못했습니다." >&2
    exit 1
fi

if ! clean=$(mktemp -d "$root/.release-check.XXXXXX"); then
    echo "실패 | 배포 설치 검사 폴더를 만들지 못했습니다." >&2
    exit 1
fi
trap 'rm -rf -- "$clean"' EXIT
if ! (
    set -e
    unzip -q "$archive" -d "$clean" || exit 1
    cd "$clean" || exit 1
    python3 - <<'PY' || exit 1
from hashlib import sha256
import json
from pathlib import Path

root = Path.cwd()
manifest_path = root / "RELEASE_MANIFEST.json"
manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
hashes = manifest["sha256"]
extracted = {path.relative_to(root).as_posix() for path in root.rglob("*")
             if path.is_file() and path != manifest_path}
if extracted != set(manifest["files"]) or extracted != set(hashes):
    raise SystemExit("배포 목록과 압축을 푼 파일 목록이 일치하지 않습니다.")
for name, digest in hashes.items():
    path = root / name
    if path.resolve() != path or sha256(path.read_bytes()).hexdigest() != digest:
        raise SystemExit(f"배포 해시가 일치하지 않습니다. {name}")
PY
    install_password=$(python3 -c 'import secrets; print(secrets.token_urlsafe(16))') || exit 1
    KUMGANG_ADMIN_PASSWORD="$install_password" python3 prototype/run.py --reset --check --port 0 || exit 1
    bash prototype/run_tests.sh
); then
    echo "실패 | 배포 파일을 새 폴더에 설치하는 검사를 통과하지 못했습니다." >&2
    exit 1
fi

digest=$(sha256sum "$archive")
printf '[%s KST] 패키지 | kumgang-deliverables.zip sha256=%s\n' \
    "$(TZ=Asia/Seoul date '+%Y-%m-%d %H:%M:%S')" "${digest%% *}" | tee -a output.log
