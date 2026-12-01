"""Verify a package in a fresh workspace before replacing the release archive."""

import argparse
from hashlib import sha256
import json
import os
from pathlib import Path, PurePosixPath, PureWindowsPath
import secrets
import subprocess
import sys
from tempfile import TemporaryDirectory
from zipfile import BadZipFile, ZipFile


MANIFEST = "RELEASE_MANIFEST.json"


def unpack(candidate, destination):
    with ZipFile(candidate) as archive:
        manifest_data = archive.read(MANIFEST)
        manifest = json.loads(manifest_data)
        if not isinstance(manifest, dict) or not isinstance(manifest.get("files"), list) or not isinstance(
            manifest.get("sha256"), dict
        ):
            raise ValueError("배포 목록과 압축을 푼 파일 목록이 일치하지 않습니다.")
        hashes = manifest["sha256"]
        names = archive.namelist()
        files = set(names) - {MANIFEST}
        if (len(set(name.casefold() for name in names)) != len(names)
                or files != set(manifest["files"]) or files != set(hashes)):
            raise ValueError("배포 목록과 압축을 푼 파일 목록이 일치하지 않습니다.")
        for name in sorted(files):
            path = PurePosixPath(name)
            if (path.is_absolute() or not path.parts or ".." in path.parts
                    or any(character in name for character in "\\:")
                    or any(PureWindowsPath(part).is_reserved() for part in path.parts)
                    or path.as_posix() != name):
                raise ValueError(f"배포 경로를 확인해 주세요. {name}")
            target = destination.joinpath(*path.parts)
            contents = archive.read(name)
            if sha256(contents).hexdigest() != hashes[name]:
                raise ValueError(f"배포 해시가 일치하지 않습니다. {name}")
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(contents)
        (destination / MANIFEST).write_bytes(manifest_data)


def clean_install(candidate, destination):
    unpack(candidate, destination)
    env = os.environ | {"KUMGANG_ADMIN_PASSWORD": secrets.token_urlsafe(16), "PYTHONUTF8": "1"}
    for arguments in (
        ("prototype/run.py", "--reset", "--check", "--port", "0"),
        ("prototype/tests/check_evidence.py",),
        ("-m", "unittest", "discover", "-s", "prototype/tests", "-p", "test_*.py", "-q"),
    ):
        subprocess.run([sys.executable, "-B", *arguments], cwd=destination, env=env, check=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("candidate", type=Path)
    parser.add_argument("archive", type=Path)
    args = parser.parse_args()
    candidate, archive = args.candidate.resolve(), args.archive.resolve()
    if candidate == archive:
        parser.error("시험 파일과 배포 파일에 서로 다른 경로를 사용해 주세요.")
    try:
        with TemporaryDirectory(prefix=".release-check.", dir=archive.parent) as directory:
            clean_install(candidate, Path(directory))
        candidate.replace(archive)
    except (OSError, KeyError, ValueError, BadZipFile, subprocess.CalledProcessError) as exc:
        print(f"실패 | 배포 파일을 새 폴더에 설치하는 검사를 통과하지 못했습니다. {exc}", file=sys.stderr)
        return 1
    finally:
        candidate.unlink(missing_ok=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
