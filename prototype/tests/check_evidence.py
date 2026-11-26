"""Check evidence coverage and local references from the driver entry point."""

import argparse
from hashlib import file_digest
import json
from pathlib import Path, PurePosixPath
import re
import unittest


ROOT = Path(__file__).resolve().parents[2]
DOCS = ROOT / 'docs'
INDEX = DOCS / 'EVIDENCE_INDEX.md'
GUIDE = DOCS / 'WORKFLOW_GUIDE.md'
NOTES = ROOT / 'work/notes'
VIDEOS = {f'{number:02}' for number in range(1, 13)}
TAGS = {'Observed', 'Inferred', 'Needs confirmation'}
VIDEO_CITATION = re.compile(
    r'영상 (\d{2}) (\d{2}):(\d{2}) · `work/frames/(\d{2})_[^/]+/f_(\d{5})\.jpg`'
)
NOTE_CITATION = re.compile(
    r'^- (Observed|Inferred|Needs confirmation) '
    r'\[(\d{2}) f_(\d{5}) (\d{2}):(\d{2})\] .+$',
    re.MULTILINE,
)
IMAGE_LINK = re.compile(r'\]\((evidence/[^)]+\.jpg)\)')
PUBLIC_LOCATOR = re.compile(
    r'영상 (?:0[1-9]|1[0-2]) \d{2}:[0-5]\d\b'
    r'|https?://[^/\s)]+/[^\s)>]+'
    r'|`work/(?:[\w.=-]+/)*[\w.=-]+\.[a-zA-Z0-9]+`'
)
MEDIA = {'.avif', '.bmp', '.gif', '.ico', '.jpeg', '.jpg', '.m4v', '.mkv', '.mov', '.mp4',
         '.png', '.svg', '.tiff', '.webm', '.webp'}


class EvidenceChecks(unittest.TestCase):
    def setUp(self):
        self.assertTrue(INDEX.is_file(), INDEX)
        self.index = INDEX.read_text(encoding='utf-8')

    def test_claim_rows(self):
        rows = [line[2:-2].split(' | ') for line in self.index.splitlines()
                if line.startswith('| EV-')]
        self.assertGreaterEqual(len(rows), 60)
        ids = []
        sections = set(re.findall(r'^## (.+)$', GUIDE.read_text(encoding='utf-8'), re.MULTILINE))
        for parts in rows:
            self.assertEqual(len(parts), 5, parts)
            claim_id, claim, tag, source, section = parts
            self.assertRegex(claim_id, r'^EV-\d{3}$')
            self.assertTrue(claim and source)
            self.assertIn(tag, TAGS)
            self.assertIn(section, sections)
            ids.append(claim_id)
        self.assertEqual(len(ids), len(set(ids)))

    def test_video_citations_cover_all_tutorials(self):
        citations = VIDEO_CITATION.findall(self.index)
        self.assertEqual({fields[0] for fields in citations}, VIDEOS)
        for video, minutes, seconds, directory_video, frame in citations:
            self.assertEqual(video, directory_video)
            self.assertEqual(int(minutes) * 60 + int(seconds), (int(frame) - 1) * 3)

    def test_evidence_image_links_match_files(self):
        links = set(IMAGE_LINK.findall(self.index))
        self.assertGreaterEqual(len(links), 8)
        self.assertLessEqual(len(links), 14)
        for relative in links:
            self.assertTrue((DOCS / relative).is_file(), relative)
        images = {(path.relative_to(DOCS)).as_posix() for path in (DOCS / 'evidence').glob('*.jpg')}
        self.assertEqual(links, images)

    def test_notes_cover_each_tutorial(self):
        for video in sorted(VIDEOS):
            with self.subTest(video=video):
                path = NOTES / f'{video}.md'
                self.assertTrue(path.is_file(), path)
                entries = NOTE_CITATION.findall(path.read_text(encoding='utf-8'))
                self.assertGreaterEqual(len(entries), 15)
                for _, entry_video, frame, minutes, seconds in entries:
                    self.assertEqual(entry_video, video)
                    self.assertEqual(int(minutes) * 60 + int(seconds), (int(frame) - 1) * 3)


class ReleaseEvidenceChecks(unittest.TestCase):
    def test_public_locators(self):
        rows = [line[2:-2].split(' | ') for line in INDEX.read_text(encoding='utf-8').splitlines()
                if line.startswith('| EV-')]
        self.assertGreaterEqual(len(rows), 60)
        for parts in rows:
            self.assertEqual(len(parts), 5, parts)
            self.assertRegex(parts[3], PUBLIC_LOCATOR, parts[0])

    def test_manifest_paths_exist(self):
        manifest = json.loads((ROOT / 'RELEASE_MANIFEST.json').read_text(encoding='utf-8'))
        files = manifest.get('files')
        self.assertIsInstance(files, list)
        hashes = manifest.get('sha256')
        if hashes is not None:
            self.assertEqual(set(hashes), set(files))
        for value in files:
            self.assertIsInstance(value, str)
            entry = PurePosixPath(value)
            self.assertFalse(entry.is_absolute() or '..' in entry.parts, value)
            path = ROOT / entry
            self.assertTrue(path.is_file() and path.resolve().is_relative_to(ROOT), value)
            walkthrough_output = value == 'walkthroughs/output.log' or value.startswith('walkthroughs/screenshots/')
            if hashes is not None and not walkthrough_output:
                with path.open('rb') as handle:
                    self.assertEqual(file_digest(handle, 'sha256').hexdigest(), hashes[value], value)
        for path in DOCS.rglob('*.md'):
            for target in re.findall(r'\]\(([^\s)#]+)(?:#[^)]+)?\)', path.read_text(encoding='utf-8')):
                if target in files:
                    self.assertTrue((ROOT / target).is_file(), target)

    def test_vendor_media_excluded(self):
        for path in ROOT.rglob('*'):
            if not path.is_file() or path.suffix.lower() not in MEDIA:
                continue
            relative = path.relative_to(ROOT).as_posix()
            # Only our generated walkthrough PNGs: <letter-or-id>_<slug>.png
            # (e.g. a_family.png, k17_adjusted.png, foundation_skip_replay.png).
            self.assertRegex(relative, r'^walkthroughs/screenshots/[a-z0-9]+_[a-z0-9_]+\.png$')
        self.assertFalse((ROOT / 'sources').exists())
        self.assertFalse((ROOT / 'work').exists())


def main():
    global ROOT, DOCS, INDEX, GUIDE, NOTES
    parser = argparse.ArgumentParser(description='업무 근거 자료 검사')
    parser.add_argument('--root', type=Path, default=ROOT)
    ROOT = parser.parse_args().root.resolve()
    DOCS = ROOT / 'docs'
    INDEX = DOCS / 'EVIDENCE_INDEX.md'
    GUIDE = DOCS / 'WORKFLOW_GUIDE.md'
    NOTES = ROOT / 'work/notes'
    frames = VIDEO_CITATION.finditer(INDEX.read_text(encoding='utf-8')) if INDEX.is_file() else ()
    citations = [match.group(0).split('`')[1] for match in frames]
    if NOTES.is_dir() and citations and all((ROOT / frame).is_file() for frame in citations):
        print('EVIDENCE CHECKS · 연구 자료', flush=True)
        checks = EvidenceChecks
    elif (ROOT / 'RELEASE_MANIFEST.json').is_file():
        print('EVIDENCE CHECKS · 배포 파일', flush=True)
        checks = ReleaseEvidenceChecks
    else:
        parser.exit(1, '근거 검사에 필요한 연구 프레임 또는 배포 목록을 찾을 수 없습니다.\n')
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(checks)
    return int(not unittest.TextTestRunner(verbosity=2).run(suite).wasSuccessful())


if __name__ == '__main__':
    raise SystemExit(main())
