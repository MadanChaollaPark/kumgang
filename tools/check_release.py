"""Verify a package in a fresh workspace before replacing the release archive."""

import argparse
from hashlib import sha256
import json
import os
from pathlib import Path, PurePosixPath, PureWindowsPath
import re
import secrets
import subprocess
import sys
from tempfile import TemporaryDirectory
from zipfile import BadZipFile, ZipFile


MANIFEST = "RELEASE_MANIFEST.json"
MANIFEST_ERROR = "배포 목록과 압축을 푼 파일 목록이 일치하지 않습니다."
WINDOWS_INVALID = frozenset('<>:"\\|?*')


def member_paths(files):
    names = {name.casefold() for name in files}
    directory_names = {}
    for name in sorted(files):
        path = PurePosixPath(name)
        if (path.is_absolute() or not path.parts or path.as_posix() != name
                or any(part == ".." or part != part.strip(" ") or part.endswith(".")
                       or any(character in WINDOWS_INVALID or ord(character) < 32 for character in part)
                       or PureWindowsPath(part).is_reserved() for part in path.parts)):
            raise ValueError(f"배포 경로를 확인해 주세요. {name}")
        for directory in path.parents:
            if not directory.parts:
                continue
            relative = directory.as_posix()
            folded = relative.casefold()
            if folded in names or directory_names.setdefault(folded, relative) != relative:
                raise ValueError(f"배포 경로를 확인해 주세요. {name}")
        yield name, path


def unpack(candidate, destination):
    if not destination.is_dir() or any(destination.iterdir()):
        raise ValueError("빈 설치 폴더를 선택해 주세요.")
    with ZipFile(candidate) as archive:
        manifest_data = archive.read(MANIFEST)
        manifest = json.loads(manifest_data)
        if not isinstance(manifest, dict) or type(manifest.get("format")) is not int or manifest["format"] != 1:
            raise ValueError(MANIFEST_ERROR)
        declared = manifest.get("files")
        if not isinstance(declared, list) or not declared or any(not isinstance(name, str) for name in declared):
            raise ValueError(MANIFEST_ERROR)
        hashes = manifest.get("sha256")
        names = archive.namelist()
        files = set(names) - {MANIFEST}
        if (len(set(name.casefold() for name in names)) != len(names)
                or len(declared) != len(files) or files != set(declared) or not isinstance(hashes, dict)
                or files != set(hashes) or any(not isinstance(digest, str) or not re.fullmatch(r"[0-9a-f]{64}", digest)
                                               for digest in hashes.values())):
            raise ValueError(MANIFEST_ERROR)
        for name, path in tuple(member_paths(files)):
            target = destination.joinpath(*path.parts)
            contents = archive.read(name)
            if sha256(contents).hexdigest() != hashes[name]:
                raise ValueError(f"배포 해시가 일치하지 않습니다. {name}")
            target.parent.mkdir(parents=True, exist_ok=True)
            with target.open("xb") as file:
                file.write(contents)
        (destination / MANIFEST).write_bytes(manifest_data)


def install_environment():
    env = {name: value for name, value in os.environ.items()
           if not name.upper().startswith(("PYTHON", "KUMGANG_"))}
    env.update(PYTHONPATH="prototype", PYTHONUTF8="1", PYTHONNOUSERSITE="1")
    env["KUMGANG_ADMIN_PASSWORD"] = secrets.token_urlsafe(16)
    return env


def clean_install(candidate, destination):
    unpack(candidate, destination)
    env = install_environment()
    for arguments in (
        ("prototype/run.py", "--reset", "--check", "--port", "0"),
        ("prototype/tests/check_evidence.py",),
        ("-m", "unittest", "discover", "-s", "prototype/tests", "-p", "test_*.py", "-q"),
    ):
        subprocess.run([sys.executable, "-B", "-S", *arguments], cwd=destination, env=env, check=True)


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
