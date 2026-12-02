"""OCR for straight, ruled price tables. Never writes to the database."""
import csv
import io
import re
import subprocess
from bisect import bisect_right


def boundaries(image, vertical):
    from PIL import Image
    size = (image.width, 1) if vertical else (1, image.height)
    values = list(image.resize(size, Image.Resampling.BOX).getdata())
    groups = []
    for i, value in enumerate(values):
        if value < 105:
            if groups and groups[-1][-1] == i - 1:
                groups[-1].append(i)
            else:
                groups.append([i])
    return [g[len(g)//2] for g in groups]


def preview(data):
    from PIL import Image, ImageDraw
    with Image.open(io.BytesIO(data), formats=('PNG', 'JPEG')) as source:
        if source.width * source.height > 10000000:
            raise ValueError('Слишком большое изображение')
        gray = source.convert('L')
    binary = gray.point(lambda p: 0 if p < 105 else 255)
    xs, ys = boundaries(binary, True), boundaries(binary, False)
    if not (3 <= len(xs) <= 22 and 3 <= len(ys) <= 102):
        raise ValueError('Не видна сетка таблицы: загрузите ровный снимок с заголовками и границами')
    # Remove grid lines and coloured backgrounds before recognising sparse cells.
    draw = ImageDraw.Draw(binary)
    for x in xs:
        draw.line((x, 0, x, gray.height), fill=255, width=5)
    for y in ys:
        draw.line((0, y, gray.width, y), fill=255, width=5)
    buf = io.BytesIO()
    binary.save(buf, format='PNG')
    out = subprocess.run(['tesseract', 'stdin', 'stdout', '-l', 'rus+eng', '--psm', '11', 'tsv'],
                         input=buf.getvalue(), capture_output=True, timeout=45, check=True)
    cells = {}
    for word in csv.DictReader(io.StringIO(out.stdout.decode()), delimiter='\t', quoting=csv.QUOTE_NONE):
        if word['level'] != '5' or not word['text'].strip():
            continue
        col = bisect_right(xs, int(word['left']) + int(word['width'])/2) - 1
        row = bisect_right(ys, int(word['top']) + int(word['height'])/2) - 1
        cells.setdefault((row,col), []).append((int(word['left']),word['text']))
    def cell(row,col):
        return ' '.join(w for _, w in sorted(cells.get((row,col), [])))
    result = []
    for row in range(1,len(ys)-1):
        for col in range(1,len(xs)-1):
            header = cell(0,col).lower().replace(' ', '')
            volume = re.fullmatch(r'(\d+)(мл|ml|л|l)', header)
            value = cell(row,col).replace(' ', '')
            if value:
                result.append(dict(oil_name=cell(row,0), volume=int(volume[1]) * (1000 if volume[2] in ('л','l') else 1) if volume else '',
                                   price=value if value.isdecimal() else ''))
    if not result:
        raise ValueError('Не удалось распознать цены')
    return result
