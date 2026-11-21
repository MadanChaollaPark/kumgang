#!/usr/bin/env python3
"""Save selected, irreversibly masked excerpts from the local frame set."""

from pathlib import Path

import cv2


ROOT = Path(__file__).resolve().parents[1]
FRAMES = ROOT / 'work/frames'
EVIDENCE = ROOT / 'docs/evidence'

# Coordinates are in the original 1280×618 frames. Cover populated fields,
# whole result bodies and identity-bearing headers, with padding at each edge.
HOUSEHOLD = [(494, 91, 613, 117), (421, 117, 690, 144),
             (421, 144, 536, 171), (612, 144, 690, 171),
             (421, 171, 496, 198), (421, 198, 893, 277)]
RECEPTION = [(224, 78, 325, 104), (471, 77, 694, 101), (411, 101, 740, 121),
             (146, 158, 402, 185), (682, 141, 724, 164)]
RECEIPT_ROWS = [(413, 195, 861, 270), (413, 306, 861, 353),
                (466, 396, 537, 420)]
CROPS = {
    # Blank record entry; all visible fields are empty or generic defaults.
    (1, 2): ((325, 22, 1041, 609), [(494, 91, 613, 117)]),
    (1, 14): ((325, 22, 1041, 609), HOUSEHOLD + [
        (404, 424, 505, 453), (542, 376, 674, 403), (344, 493, 1018, 519)]),
    (1, 39): ((325, 22, 1041, 609), HOUSEHOLD + [(682, 417, 821, 441)]),
    (3, 5): ((227, 104, 1055, 537), [
        (240, 112, 419, 135), (239, 181, 511, 231), (580, 185, 725, 211)]),
    (4, 14): ((2, 20, 1276, 611), []),
    (8, 11): ((70, 22, 1215, 613), []),
    (9, 10): ((263, 105, 1018, 515), []),
    (9, 27): ((263, 105, 1018, 515), []),
    (10, 11): ((2, 22, 1276, 613), RECEPTION + RECEIPT_ROWS),
    (10, 25): ((2, 22, 1276, 613), RECEPTION[:3] + [
        (146, 158, 359, 185), (918, 140, 1263, 179)]),
    (11, 7): ((381, 39, 900, 577), []),
    (11, 35): ((2, 22, 1276, 613), [(147, 168, 863, 189), (882, 168, 1265, 208)]),
    (12, 2): ((2, 22, 1276, 613), [(146, 200, 1263, 238)]),
    (12, 26): ((2, 22, 1276, 613), [(146, 200, 1263, 238)]),
}


def mask(frame, box):
    left, top, right, bottom = box
    region = frame[top:bottom, left:right]
    # Collapse each blurred box to a uniform color, so no character strokes survive.
    blurred = cv2.GaussianBlur(region, (0, 0), 12)
    region[:] = cv2.mean(blurred)[:3]


def main():
    EVIDENCE.mkdir(parents=True, exist_ok=True)
    for (video, number), (crop, boxes) in CROPS.items():
        directory, = FRAMES.glob(f'{video:02}_*')
        source = directory / f'f_{number:05}.jpg'
        frame = cv2.imread(str(source))
        if frame is None or frame.shape[:2] != (618, 1280):
            raise ValueError(f'Unexpected frame dimensions: {source}')
        for box in boxes:
            mask(frame, box)
        left, top, right, bottom = crop
        target = EVIDENCE / f'{video:02}_f{number:05}.jpg'
        if not cv2.imwrite(str(target), frame[top:bottom, left:right],
                           [cv2.IMWRITE_JPEG_QUALITY, 80]):
            raise OSError(f'Could not save {target}')
    print(f'Created {len(CROPS)} evidence excerpts')


if __name__ == '__main__':
    main()
