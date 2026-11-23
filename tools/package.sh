#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."

python3 - <<'PY'
from hashlib import sha256
import json
import os
from pathlib import Path
import re
from tempfile import TemporaryDirectory
from zipfile import ZIP_DEFLATED, ZipFile

root = Path.cwd()
target = root / "kumgang-deliverables.zip"
required = {
    "README.md", "PARITY_MATRIX.md", "prototype/README.md", "prototype/run.py",
    "prototype/run_tests.sh", "walkthroughs/REPORT.md", "walkthroughs/output.log",
    "walkthroughs/run.sh", "walkthroughs/run_walkthroughs.py",
}
paths = set(required)
patterns = (
    "docs/*.md", "prototype/kumgang/*.py", "prototype/kumgang/static/*.css",
    "prototype/kumgang/static/*.js", "prototype/tests/*.py", "prototype/bench/*.py",
)
for pattern in patterns:
    paths.update(path.relative_to(root).as_posix() for path in root.glob(pattern))
screenshots = (
    "a_household", "a_family", "a_spirit", "b_intake", "b_paid", "c_ledger", "c_closed",
    "d_receipt_preview", "d_receipt_history", "e_print_hub", "e_chukwon_preview",
    "f_login", "f_denied", "f_audit", "g_dryrun", "g_reconciled",
)
for name in screenshots:
    path = root / "walkthroughs" / "screenshots" / f"{name}.png"
    if name.startswith("g_") and not path.is_file():
        continue
    paths.add(path.relative_to(root).as_posix())

guards = re.compile(
    rb"""KUMGANG_(?:ADMIN|NEW|ACTOR)_PASSWORD=[^"\$\s]+|\bpassword\s*=\s*['"][^'"]+['"]"""
)
blocked_path = re.compile(r"(^|/)(?:work|sources|__pycache__|data)(?:/|$)|\.mp4$|\.db(?:[.-]|$)|\.bak")

with TemporaryDirectory(prefix=".package-", dir=root) as staging:
    candidate = Path(staging) / target.name
    hashes = {}
    with ZipFile(candidate, "w", compression=ZIP_DEFLATED, compresslevel=5) as archive:
        for relative in sorted(paths):
            path = root / relative
            if blocked_path.search(relative) or not path.is_file() or path.resolve() != path:
                raise SystemExit(f"배포 경로를 확인해 주세요. {relative}")
            data = path.read_bytes()
            if path.suffix == ".png" and not data.startswith(b"\x89PNG\r\n\x1a\n"):
                raise SystemExit(f"화면 캡처 파일이 손상되었습니다. {relative}")
            if path.suffix != ".png" and guards.search(data):
                raise SystemExit(f"배포 파일의 비밀번호 패턴 검사 실패. {relative}")
            # Preserve public locators while stripping links to excluded vendor stills.
            if relative == "docs/EVIDENCE_INDEX.md":
                data = re.sub(rb" \xc2\xb7 \[[^\[\]\n]+\]\(evidence/[^)]+\.jpg\)", b"", data)
            hashes[relative] = sha256(data).hexdigest()
            archive.writestr(relative, data)
        manifest = {"format": 1, "files": sorted(paths), "sha256": hashes}
        archive.writestr("RELEASE_MANIFEST.json", json.dumps(manifest, ensure_ascii=False, indent=2) + "\n")
    with ZipFile(candidate) as archive:
        if (archive.testzip() is not None or set(archive.namelist()) != {*paths, "RELEASE_MANIFEST.json"}
                or any(sha256(archive.read(name)).hexdigest() != digest for name, digest in hashes.items())):
            raise SystemExit("배포 파일의 압축 또는 해시 검사를 통과하지 못했습니다.")
    os.replace(candidate, target)
print(f"{target.name} ({len(paths)}개 파일 + 배포 목록)")
PY
