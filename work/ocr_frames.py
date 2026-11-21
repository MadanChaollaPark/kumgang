#!/usr/bin/env python3
"""OCR the sampled tutorial frames locally without altering source images."""

from concurrent.futures import ThreadPoolExecutor
import os
from pathlib import Path
import subprocess

import cv2


WORK = Path(__file__).resolve().parent
OCR = WORK / 'ocr'


def recognize(frame):
    output = OCR / frame.parent.name / f'{frame.stem}.txt'
    if output.is_file():
        return output.read_text(encoding='utf-8').strip()
    source = cv2.imread(str(frame), cv2.IMREAD_COLOR)
    enlarged = cv2.resize(source, None, fx=2, fy=2, interpolation=cv2.INTER_CUBIC)
    grayscale = cv2.cvtColor(enlarged, cv2.COLOR_BGR2GRAY)
    success, png = cv2.imencode('.png', grayscale)
    if not success:
        raise RuntimeError(f'Cannot encode {frame}')
    result = subprocess.run(
        ['tesseract', 'stdin', 'stdout', '-l', 'kor+eng', '--psm', '6'],
        input=png.tobytes(), stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=True,
        env={**os.environ, 'OMP_THREAD_LIMIT': '1'},
    ).stdout.decode('utf-8').strip()
    temporary = output.with_suffix('.tmp')
    temporary.write_text(result + '\n', encoding='utf-8')
    temporary.replace(output)
    return result


def main():
    cv2.setNumThreads(1)
    videos = sorted(path for path in (WORK / 'frames').iterdir() if path.is_dir())
    if [video.name[:2] for video in videos] != [f'{n:02}' for n in range(1, 13)]:
        raise RuntimeError('Expected all 12 sampled tutorials')
    with ThreadPoolExecutor(max_workers=2) as workers:
        for video in videos:
            frames = sorted(video.glob('f_*.jpg'))
            if not frames:
                raise RuntimeError(f'No frames in {video}')
            (OCR / video.name).mkdir(parents=True, exist_ok=True)
            sections = [f'# {video.name}', '']
            previous = None
            for frame, result in zip(frames, workers.map(recognize, frames), strict=True):
                seconds = (int(frame.stem.split('_')[1]) - 1) * 3
                sections.extend([
                    f'## {frame.stem} ({seconds // 60:02}:{seconds % 60:02})',
                    'same as previous' if result == previous else result,
                    '',
                ])
                previous = result
            (OCR / f'{video.name}.md').write_text('\n'.join(sections), encoding='utf-8')
            print(f'{video.name}: {len(frames)} frames', flush=True)
    print('OCR_DONE', flush=True)


if __name__ == '__main__':
    main()
