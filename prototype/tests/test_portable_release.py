from hashlib import sha256
from importlib.util import module_from_spec, spec_from_file_location
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from zipfile import ZipFile


ROOT = Path(__file__).resolve().parents[2]
SPEC = spec_from_file_location("kumgang_release_check", ROOT / "tools/check_release.py")
release_check = module_from_spec(SPEC)
SPEC.loader.exec_module(release_check)


class PortableUnpackTests(unittest.TestCase):
    def setUp(self):
        self.folder = Path(self.enterContext(TemporaryDirectory(prefix="압축 검증 ")))
        self.target = self.folder / "새 설치"
        self.target.mkdir()
        self.candidate = self.folder / "fixture.zip"

    def archive(self, entries, **changes):
        manifest = {"format": 1, "files": list(entries),
                    "sha256": {name: sha256(content).hexdigest() for name, content in entries.items()}}
        with ZipFile(self.candidate, "w") as target:
            for name, content in entries.items():
                target.writestr(name, content)
            target.writestr(release_check.MANIFEST, json.dumps(manifest | changes, ensure_ascii=False))

    def test_hangul_and_spaces_extract_without_rewriting_names(self):
        data = b"fictional package fixture"
        self.archive({"docs/사찰 설명.txt": data, "prototype/run.py": b"example"})
        release_check.unpack(self.candidate, self.target)
        self.assertEqual((self.target / "docs" / "사찰 설명.txt").read_bytes(), data)
        self.assertTrue((self.target / release_check.MANIFEST).is_file())

    def test_windows_aliases_and_file_directory_overlap_are_rejected_before_writes(self):
        for names in (
            ("tool.py", "tool.py."), ("ordinary.txt", " ordinary.txt"), ("docs/page.txt ",),
            ("Docs/a.txt", "docs/b.txt"), ("Readme.txt", "README.TXT/a.txt"), ("docs/COM¹.txt",),
        ):
            with self.subTest(names=names):
                self.archive({name: b"fixture" for name in names})
                with self.assertRaisesRegex(ValueError, "배포 경로"):
                    release_check.unpack(self.candidate, self.target)
                self.assertEqual(list(self.target.iterdir()), [])

    def test_corrupt_or_unsupported_manifest_is_rejected(self):
        data = {"readme.txt": b"fixture"}
        for changes in ({"files": [[]]}, {"files": ["readme.txt"] * 2}, {"format": 2},
                        {"sha256": None}, {"sha256": {"readme.txt": "wrong type or size"}}):
            with self.subTest(changes=changes):
                self.archive(data, **changes)
                with self.assertRaisesRegex(ValueError, release_check.MANIFEST_ERROR):
                    release_check.unpack(self.candidate, self.target)
                self.assertEqual(list(self.target.iterdir()), [])
        self.archive(data, sha256={"readme.txt": "0" * 64})
        with self.assertRaisesRegex(ValueError, "배포 해시"):
            release_check.unpack(self.candidate, self.target)
        self.assertEqual(list(self.target.iterdir()), [])

    def test_nonempty_destination_is_kept_untouched(self):
        existing = self.target / "readme.txt"
        existing.write_bytes(b"keep existing")
        self.archive({"readme.txt": b"fixture"})
        with self.assertRaisesRegex(ValueError, "빈 설치 폴더"):
            release_check.unpack(self.candidate, self.target)
        self.assertEqual(existing.read_bytes(), b"keep existing")

    def test_clean_install_subprocesses_cannot_import_producer_modules(self):
        producer = str(self.folder / "producer")
        inherited = {"PYTHONPATH": producer, "PYTHONHOME": producer, "PYTHONUSERBASE": producer,
                     "KUMGANG_ACTOR_PASSWORD": "fixture only"}
        self.archive({"prototype/run.py": b"package placeholder"})
        with patch.dict(os.environ, inherited), patch.object(release_check.subprocess, "run") as runner:
            release_check.clean_install(self.candidate, self.target)
        self.assertEqual(runner.call_count, 3)
        for invocation in runner.call_args_list:
            self.assertIn("-S", invocation.args[0])
            self.assertEqual(invocation.kwargs["cwd"], self.target)
            env = invocation.kwargs["env"]
            self.assertEqual(env["PYTHONPATH"], "prototype")
            self.assertEqual(env["PYTHONNOUSERSITE"], "1")
            self.assertNotIn("PYTHONHOME", env)
            self.assertNotIn("PYTHONUSERBASE", env)
            self.assertNotIn("KUMGANG_ACTOR_PASSWORD", env)
