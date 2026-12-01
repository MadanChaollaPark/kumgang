"""Build a release archive from verified fictional walkthroughs."""

import argparse
from hashlib import sha256
from importlib.util import module_from_spec, spec_from_file_location
import json
import os
from pathlib import Path
import re
from tempfile import TemporaryDirectory
from zipfile import ZIP_DEFLATED, ZipFile

root = Path(__file__).resolve().parents[1]
parser = argparse.ArgumentParser(description="검증된 배포 파일을 만듭니다.")
parser.add_argument("--output", type=Path, default=root / "kumgang-deliverables.zip")
args = parser.parse_args()
target = (Path.cwd() / args.output).resolve()
required = {
    "README.md", "PARITY_MATRIX.md", "prototype/README.md", "prototype/run.py",
    "prototype/run_tests.sh", "prototype/requirements-optional.txt", "walkthroughs/REPORT.md", "walkthroughs/output.log",
    "walkthroughs/run.sh", "walkthroughs/run_walkthroughs.py", "tools/package.sh",
    "tools/package.py", "tools/check_release.sh", "tools/check_release.py", "tools/Start Temple Office.cmd",
}
paths = set(required)
patterns = (
    "docs/*.md", "docs/lanes/*.md", "prototype/kumgang/*.py", "prototype/kumgang/static/*.css",
    "prototype/kumgang/static/*.js", "prototype/tests/*.py", "prototype/tests/*.md",
    "prototype/tests/fixtures/*.sql", "prototype/bench/*.py",
    "prototype/kumgang/domains/*.py", "walkthroughs/scenarios/*.py",
)
for pattern in patterns:
    paths.update(path.relative_to(root).as_posix() for path in root.glob(pattern))
screenshots = (
    "a_household", "a_family", "a_spirit", "b_intake", "b_paid", "c_ledger", "c_closed",
    "d_receipt_preview", "d_receipt_history", "d_donor_statement", "d_statement_reissued", "e_print_hub", "e_chukwon_preview",
    "f_login", "f_denied", "f_audit", "g_dryrun", "g_reconciled",
)
for name in screenshots:
    paths.add(f"walkthroughs/screenshots/{name}.png")
for document in ("PARITY_MATRIX.md", "walkthroughs/REPORT.md"):
    for match in re.findall(r"(?:walkthroughs/)?screenshots/[^\s`<>\]\)]+\.png\b",
                            (root / document).read_text(encoding="utf-8")):
        paths.add("walkthroughs/" + match.removeprefix("walkthroughs/"))
report = (root / "walkthroughs/REPORT.md").read_text(encoding="utf-8")
begin, end = "<!-- RUN:BEGIN -->", "<!-- RUN:END -->"
run_block, closed, _ = report.partition(begin)[2].partition(end)
if not closed or report.count(begin) != 1 or report.count(end) != 1:
    raise SystemExit("브라우저 실행 기록 블록을 확인해 주세요.")
summaries = re.findall(r"^통과 ([0-9]+) · 실패 ([0-9]+) · 건너뜀 ([0-9]+) · 종료 코드 (-?[0-9]+)$",
                       run_block, re.M)
if len(summaries) != 1 or tuple(map(int, summaries[0]))[1:] != (0, 0, 0) or int(summaries[0][0]) == 0:
    raise SystemExit("브라우저 실행 기록에 실패, 건너뜀 또는 유효하지 않은 종료 요약이 있습니다.")
hash_rows = re.findall(
    r"^\| `(screenshots/[^\s`]+\.png)` \| `([0-9a-f]{64})` \| ([0-9]+) \|$", run_block, re.M)
run_images = {f"walkthroughs/{path}": (digest, int(size)) for path, digest, size in hash_rows}
if not run_images or len(run_images) != len(hash_rows):
    raise SystemExit("브라우저 실행 기록의 화면 해시 목록을 확인해 주세요.")

image_paths = {path for path in paths if path.endswith(".png")}


def checked_images(image_paths):
    images = {}
    missing = []
    for relative in sorted(image_paths):
        path = root / relative
        if not path.is_file():
            missing.append(relative)
            continue
        if path.resolve() != path:
            raise SystemExit(f"배포 경로를 확인해 주세요. {relative}")
        data = path.read_bytes()
        if not data.startswith(b"\x89PNG\r\n\x1a\n"):
            raise SystemExit(f"화면 캡처 파일이 손상되었습니다. {relative}")
        if relative in run_images and run_images[relative] != (sha256(data).hexdigest(), len(data)):
            raise SystemExit(f"브라우저 실행 기록과 화면 캡처가 일치하지 않습니다. {relative}")
        images[relative] = data
    if missing:
        raise SystemExit("배포에 필요한 화면 캡처가 없습니다.\n" + "\n".join(missing))
    return images


images = checked_images(image_paths)
# Every discovered scenario (core A-G plus walkthroughs/scenarios/*.py) must have passed in this run.
spec = spec_from_file_location("kumgang_release_walkthroughs", root / "walkthroughs/run_walkthroughs.py")
walkthroughs = module_from_spec(spec)
spec.loader.exec_module(walkthroughs)
expected_images = {f"walkthroughs/screenshots/{name}" for _, _, files in walkthroughs.SCENARIOS for name in files}
scenario_count = len(walkthroughs.SCENARIOS)
if int(summaries[0][0]) != scenario_count:
    raise SystemExit(f"브라우저 실행 기록의 통과 수가 시나리오 수({scenario_count})와 다릅니다.")
paths.update(expected_images)
image_paths = {path for path in paths if path.endswith(".png")}
images.update(checked_images(image_paths - images.keys()))
if set(run_images) != image_paths:
    raise SystemExit("배포 화면 목록과 브라우저 실행 기록이 일치하지 않습니다.")
if expected_images != set(run_images):
    raise SystemExit("브라우저 실행 기록의 화면 목록이 시나리오 화면 목록과 다릅니다.")

guards = re.compile(
    rb"""KUMGANG_(?:ADMIN|NEW|ACTOR)_PASSWORD=[^"\$\s]+|\bpassword\s*=\s*['"][^'"]+['"]"""
)
blocked_path = re.compile(r"(^|/)(?:work|sources|__pycache__|data)(?:/|$)|\.mp4$|\.db(?:[.-]|$)|\.bak")

with TemporaryDirectory(prefix=".package-", dir=target.parent) as staging:
    candidate = Path(staging) / target.name
    hashes = {}
    with ZipFile(candidate, "w", compression=ZIP_DEFLATED, compresslevel=5) as archive:
        for relative in sorted(paths):
            path = root / relative
            if blocked_path.search(relative) or not path.is_file() or path.resolve() != path:
                raise SystemExit(f"배포 경로를 확인해 주세요. {relative}")
            data = images[relative] if relative in images else path.read_bytes()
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
