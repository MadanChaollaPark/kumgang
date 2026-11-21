"""Check evidence coverage and local references from the driver entry point."""

from pathlib import Path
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


if __name__ == '__main__':
    print('EVIDENCE CHECKS', flush=True)
    unittest.main(verbosity=2)
