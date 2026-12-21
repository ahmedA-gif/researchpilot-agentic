"""Local OCR reading order and normalized word geometry for scanned pages."""
import csv
import io
import shutil
import subprocess


def parse_words(tsv, width, height):
    words = []
    for row in csv.DictReader(io.StringIO(tsv), delimiter='\t', quoting=csv.QUOTE_NONE):
        value = (row.get('text') or '').strip()
        if row.get('level') != '5' or not value:
            continue
        left, top, w, h = (int(row[key]) for key in ('left', 'top', 'width', 'height'))
        if w <= 0 or h <= 0 or left < 0 or top < 0 or left + w > width or top + h > height:
            continue
        words.append({
            'text': value,
            'line': ':'.join(row[key] for key in ('block_num', 'par_num', 'line_num')),
            'left': left / width, 'top': top / height, 'width': w / width, 'height': h / height,
        })
    return words


def scan_page(page):
    if not shutil.which('tesseract'):
        return []
    scale = min(2.6, 2200 / max(page.rect.width, page.rect.height, 1))
    import pymupdf
    pixmap = page.get_pixmap(matrix=pymupdf.Matrix(scale, scale), alpha=False)
    try:
        result = subprocess.run(
            ['tesseract', 'stdin', 'stdout', '--psm', '3', 'tsv'],
            input=pixmap.tobytes('png'), capture_output=True, timeout=25, check=True,
        )
        return parse_words(result.stdout.decode('utf-8', errors='replace'), pixmap.width, pixmap.height)
    except (subprocess.SubprocessError, OSError, ValueError, KeyError):
        return []


def quote_boxes(words, quote):
    target = ' '.join(quote.split())
    source = ' '.join(word['text'] for word in words)
    if not target or target not in source or source.find(target) != source.rfind(target):
        return []
    start = source.index(target)
    end = start + len(target)
    lines = {}
    cursor = 0
    for word in words:
        next_cursor = cursor + len(word['text'])
        if cursor < end and next_cursor > start:
            lines.setdefault(word['line'], []).append(word)
        cursor = next_cursor + 1
    boxes = []
    for line in lines.values():
        left = min(word['left'] for word in line)
        top = min(word['top'] for word in line)
        right = max(word['left'] + word['width'] for word in line)
        bottom = max(word['top'] + word['height'] for word in line)
        boxes.append({'left': left, 'top': top, 'width': right - left, 'height': bottom - top})
    return boxes
