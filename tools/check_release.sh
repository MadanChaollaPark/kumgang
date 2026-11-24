#!/usr/bin/env bash
set -euo pipefail

candidate=$1
archive=$2
root=$(dirname -- "$archive")
clean=
cleanup() {
    rm -f -- "$candidate"
    if [[ -n "$clean" ]]; then
        rm -rf -- "$clean"
    fi
}
trap cleanup EXIT

if ! clean=$(mktemp -d "$root/.release-check.XXXXXX"); then
    echo "실패 | 배포 설치 검사 폴더를 만들지 못했습니다." >&2
    exit 1
fi
if ! (
    set -e
    unzip -q "$candidate" -d "$clean" || exit 1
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

mv -fT -- "$candidate" "$archive"
