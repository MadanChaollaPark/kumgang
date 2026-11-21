#!/usr/bin/env python3
"""Convert archived HTML to local text and list container metadata only."""

from pathlib import Path
import re
import subprocess

from bs4 import BeautifulSoup


ROOT = Path(__file__).resolve().parents[1]
ARCHIVE = ROOT / 'sources/archive'
OUTPUT = ROOT / 'work/archive_txt'
BINARY_SUFFIXES = {'.exe', '.reg', '.arj', '.zip', '.rar', '.cab', '.z02'}
DOC_SUFFIXES = {'.txt', '.htm', '.html', '.hlp', '.chm', '.rtf', '.pdf',
                '.doc', '.docx', '.mdb', '.dbf', '.frt', '.frx', '.rpt'}
HTML = re.compile(rb'<(?:!doctype|html|head|title|body|frameset)\b', re.I)


def convert(path, raw):
    if path.name[:4] < '2006':
        for encoding in ('cp949', 'euc-kr', 'utf-8'):
            try:
                decoded = raw.decode(encoding)
                break
            except UnicodeDecodeError:
                continue
        else:
            decoded = raw
    else:
        decoded = raw
    soup = BeautifulSoup(decoded, 'html.parser')
    for element in soup(['style', 'script']):
        element.decompose()
    return soup.get_text(separator='\n', strip=True)


def list_binary(path):
    listing = subprocess.run(['7z', 'l', '-slt', str(path)], capture_output=True,
                             text=True, errors='replace', check=False)
    members = listing.stdout.partition('----------')[2]
    names = list(dict.fromkeys(re.findall(r'^Path = (.+)$', members, re.M)))
    docs = [name for name in names if Path(name).suffix.lower() in DOC_SUFFIXES]
    result = '목록 열림' if listing.returncode == 0 else f'목록 실패 (종료 {listing.returncode})'
    if result == '목록 열림' and not docs:
        doc_info = '문서 후보 없음'
    elif docs:
        doc_info = ', '.join(f'`{name}`' for name in docs)
    else:
        doc_info = '확인 불가'
    return f'| `{path.name}` | {path.stat().st_size} | {result} | {len(names)} | {doc_info} |'


def main():
    OUTPUT.mkdir(exist_ok=True)
    report = [
        '# 보관본 바이너리 목록',
        '',
        '로컬 스냅샷에서 `7z l -slt`로 이름, 크기, 내부 문서 후보 확장자를 기록했다. 파일 추출·실행·역분석은 수행하지 않았다.',
        '',
        '| 스냅샷 | 바이트 | 7z 결과 | 내부 항목 수 | 문서·양식·스키마 후보 |',
        '|---|---:|---|---:|---|',
    ]
    pages = binaries = skipped = 0
    snapshots = {}
    for directory in ('snap', 'bin', 'dlphp'):
        for path in (ARCHIVE / directory).glob('*'):
            if path.is_file():
                snapshots.setdefault(path.name, path)
    for path in sorted(snapshots.values(), key=lambda snapshot: snapshot.name):
        if path.suffix.lower() in BINARY_SUFFIXES:
            report.append(list_binary(path))
            binaries += 1
        elif re.search(r'(?:thumb|\.jpe?g$|\.gif$|\.png$)', path.name, re.I):
            skipped += 1
        else:
            raw = path.read_bytes()
            if HTML.search(raw[:4096]):
                (OUTPUT / f'{path.name}.txt').write_text(convert(path, raw) + '\n', encoding='utf-8')
                pages += 1
            else:
                skipped += 1
    (OUTPUT / 'BINARIES.md').write_text('\n'.join(report) + '\n', encoding='utf-8')
    print(f'HTML converted: {pages}; binaries listed: {binaries}; other snapshots skipped: {skipped}')


if __name__ == '__main__':
    main()
