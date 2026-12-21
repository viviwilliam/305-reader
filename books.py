"""Local, read-only document decoding. No scripts, web content or file extraction."""
from __future__ import annotations

import ctypes
import html
import io
import os
import posixpath
import re
import struct
import threading
import zipfile
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import unquote

from lxml import etree
from PIL import Image, ImageFilter, ImageOps

IMAGES = {'.jpg', '.jpeg', '.png', '.bmp', '.webp', '.tif', '.tiff', '.gif'}
FORMATS = {'.epub', '.mobi', '.txt', '.pdf', '.cbz', '.zip', '.md'} | IMAGES
PDF_LOCK = threading.RLock()
Image.MAX_IMAGE_PIXELS = 60_000_000


def by_number(name):
    return [int(x) if x.isdecimal() else x.lower() for x in re.split(r'(\d+)', str(name))]


def clean_title(path):
    title = Path(path).stem if not Path(path).is_dir() else Path(path).name
    title = re.split(r'(?i)\s*\((?:z-lib|1lib|annas-archive)|\s+--\s+', title)[0]
    return title.strip() or Path(path).name


def decode(raw, encoding='自动'):
    if encoding != '自动':
        return raw.decode(encoding, 'replace').lstrip('\ufeff'), encoding
    if raw[:2] in (b'\xff\xfe', b'\xfe\xff'):
        return raw.decode('utf-16', 'replace'), 'UTF-16'
    if raw[:512].count(0) > 55:
        order = 'le' if raw[1:512:2].count(0) > raw[:512:2].count(0) else 'be'
        return raw.decode('utf-16-' + order, 'replace'), 'UTF-16-' + order.upper()
    for enc in ('utf-8-sig', 'gb18030', 'big5'):
        try:
            return raw.decode(enc), enc.upper().replace('-SIG', '')
        except UnicodeDecodeError:
            pass
    return raw.decode('gb18030', 'replace'), 'GB18030'


HEADING = re.compile(
    r'(?im)^[ \t　]*(?:#{1,5}[ \t]+|第[零〇○一二三四五六七八九十百千两万廿壹贰叁肆伍陆柒捌玖拾\d \t　]{1,14}'
    r'[卷章回部节篇集话幕]|chapter\s+\w+|卷[一二三四五六七八九十\d]+|序章|楔子|前言|后记|尾声|番外|终章)[^\n]{0,55}$')


@dataclass
class Book:
    path: Path
    kind: str = 'text'
    titles: list = field(default_factory=list)
    parts: list = field(default_factory=list)
    pages: list = field(default_factory=list)
    offsets: list = field(default_factory=lambda: [0])
    encoding: str = ''
    pdf: object = None
    arc: object = None
    toc: list = field(default_factory=list)
    alt: object = None

    @property
    def count(self):
        return len(self.parts) if self.kind == 'text' else len(self.pages)

    def add_part(self, name, body):
        body = body.strip()
        if not body:
            return
        name = name.strip() or body.split('\n', 1)[0].strip()[:36]
        n, start = 1, 0
        while start < len(body):
            k = len(body)
            if k-start > 16000:
                k = body.rfind('\n', start+8000, start+15000)
                if k < 0:
                    k = start+14000
            s = body[start:k].strip()
            start = k
            if s:
                self.parts.append(s)
                self.titles.append(name[:80] + (f' · {n}' if n > 1 else ''))
                self.offsets.append(self.offsets[-1] + len(s))
                n += 1

    def add_text(self, s, name=''):
        s = re.sub(r'\n(?:[ \t　]*\n)+', '\n', s.replace('\r\n', '\n').replace('\r', '\n'))
        s = s.replace('\x00', '').strip()
        if not s:
            return
        marks = list(HEADING.finditer(s))
        if (len(marks) < 2 or len(s) < 1100) and len(s) <= 16000:
            self.add_part(name or (marks[0][0] if marks else ''), s)
            return
        prev, label = 0, name or s.partition('\n')[0].strip()[:28] or '开篇'
        for i, m in enumerate(marks):
            if i+1 < len(marks) and marks[i+1].start() - m.end() < 4:
                if marks[i+1][0].strip() == m[0].strip():
                    self.add_part(label, s[prev:m.start()])
                    prev = marks[i+1].start()
                continue
            if m.start()-prev > 75 or not s[prev:m.start()].strip():
                self.add_part(label, s[prev:m.start()])
                prev = m.start()
            label = m[0].strip()
        self.add_part(label, s[prev:])

    def image(self, index):
        ref = self.pages[index]
        if self.arc:
            if self.arc.getinfo(ref).file_size > 120 * 1024**2:
                raise ValueError('单张图片过大')
            ref = io.BytesIO(self.arc.read(ref))
        with Image.open(ref) as im:
            if im.width * im.height > 72_000_000:
                raise ValueError('图片像素过多')
            im = ImageOps.exif_transpose(im)
            if 'A' in im.getbands() or 'transparency' in im.info:
                im = im.convert('RGBA')
                paper = Image.new('RGB', im.size, 'white')
                paper.paste(im, mask=im.getchannel('A'))
                return paper
            return im.convert('RGB')

    def close(self):
        if self.arc:
            self.arc.close()
        if self.pdf:
            with PDF_LOCK:
                self.pdf.close()


def xml(data):
    return etree.fromstring(data, etree.XMLParser(recover=True, resolve_entities=False, no_network=True))


def relative(base, href):
    return posixpath.normpath(posixpath.join(posixpath.dirname(base),
                               unquote(href.split('#', 1)[0]).replace('\\', '/'))).lstrip('/')


def epub_index(z):
    files = set(z.namelist())
    opf = None
    if 'META-INF/container.xml' in files:
        root = xml(z.read('META-INF/container.xml'))
        if root is not None:
            opf = next(iter(root.xpath('//*[local-name()="rootfile"]/@full-path')), None)
    if opf not in files:
        opf = next((n for n in files if n.lower().endswith('.opf')), None)
    if not opf:
        raise ValueError('找不到 EPUB 目录文件')
    root = xml(z.read(opf))
    manifest, cover = {}, None
    for item in root.xpath('//*[local-name()="item"]'):
        fn = relative(opf, item.get('href', ''))
        manifest[item.get('id')] = fn
        if 'cover-image' in item.get('properties', ''):
            cover = fn
    for item in root.xpath('//*[local-name()="meta" and @name="cover"]'):
        cover = manifest.get(item.get('content')) or cover
    order = [manifest.get(item.get('idref')) for item in root.xpath('//*[local-name()="itemref"]')]
    order = [n for n in order if n in files]
    if not order:
        order = [n for n in manifest.values() if n in files and n.lower().endswith(('html', 'htm'))]
    images = [n for n in manifest.values() if n in files and Path(n).suffix.lower() in IMAGES]
    if cover not in images:
        cover = next((n for n in images if 'cover' in n.lower()), None)
    return order, images, cover


BLOCKS = re.compile(r'(?is)</?(?:p|div|h[1-6]|li|tr|br|section|blockquote|mbp:pagebreak|hr)\b[^>]*>')
IGNORE = re.compile(r'(?is)<(head|style|script|rt)\b[^>]*>.*?</\1\s*>|<!--.*?-->')
TAGS = re.compile(r'<[^<>]{1,3000}>')
IMAGE_REF = re.compile(r'''(?is)<(?:[\w-]+:)?(?:img|image)\s[^>]*?\b(?:src|href)\s*=\s*['"]([^'"]+)''')
TITLE = re.compile(r'(?is)<(h[1-4]|title)\b[^>]*>(.*?)</\1\s*>')


def strip_html(data):
    data = IGNORE.sub('', data)
    data = BLOCKS.sub('\n', data)
    return html.unescape(TAGS.sub('', data)).replace('\xa0', ' ').replace('\u200b', '')


def read_epub(book):
    book.arc = z = zipfile.ZipFile(book.path)
    order, images, cover = epub_index(z)
    pics, image_set = [], set(images)
    weight = total = 0
    for fn in order:
        if fn in image_set:
            pics.append(fn)
            continue
        total += z.getinfo(fn).file_size
        if total > 300 * 1024**2:
            raise ValueError('EPUB 的正文过大')
        data = decode(z.read(fn))[0]
        for match in IMAGE_REF.finditer(data):
            ref = relative(fn, html.unescape(match[1]))
            if ref in image_set and (not pics or pics[-1] != ref):
                pics.append(ref)
        title = next((html.unescape(TAGS.sub('', m[2])).strip() for m in TITLE.finditer(data)
                      if TAGS.sub('', m[2]).strip()), '')
        body = strip_html(data).strip()
        weight += len(body)
        if body:
            book.add_text(body, title)
    if not pics and not weight:
        pics = sorted(images, key=by_number)
    if pics and (not weight or (len(pics) >= 4 and weight < len(pics)*42)):
        book.kind, book.pages = 'comic', pics
        book.titles = []
    else:
        z.close()
        book.arc = None


def num(b, offset, size=4):
    return int.from_bytes(b[offset:offset+size], 'big')


def mobi_info(f):
    f.seek(0)
    head = f.read(78)
    if head[60:68] not in (b'BOOKMOBI', b'TEXtREAd'):
        raise ValueError('无效的 MOBI 文件')
    records = [n for n, in struct.iter_unpack('>I4x', f.read(num(head, 76, 2) * 8))]
    records.append(f.seek(0, 2))
    if len(records) < 3 or records != sorted(records):
        raise ValueError('MOBI 记录损坏')
    f.seek(records[0])
    h = f.read(min(1024**2, records[1] - records[0]))
    return records, h


def mobi_cover(f):
    rec, h = mobi_info(f)
    first = num(h, 108)
    p = 16 + num(h, 20)
    preferred = first
    if h[p:p+4] == b'EXTH':
        for _ in range(min(num(h, p+8), 2048)):
            if h[p:p+4] == b'EXTH':
                p += 12
            size = num(h, p+4)
            if size < 8:
                break
            if num(h, p) == 201:
                preferred += num(h, p+8, size-8)
                break
            p += size
    for i in [preferred, *range(first, first+6)]:
        if 0 < i < len(rec)-1 and 1200 < rec[i+1]-rec[i] < 15*1024**2:
            f.seek(rec[i])
            data = f.read(rec[i+1]-rec[i])
            if data.startswith((b'\xff\xd8', b'\x89PNG', b'GIF')):
                return data


def read_mobi(book):
    with book.path.open('rb') as f:
        rec, h = mobi_info(f)
        count, mode = num(h, 8, 2), num(h, 0, 2)
        if num(h, 12, 2):
            raise ValueError('无法读取受保护的 MOBI')
        if mode not in (1, 2) or num(h,36) >= 8:
            raise ValueError('暂不支持这种 MOBI 编码，请使用 EPUB 或 TXT 版本')
        if count >= len(rec)-1 or num(h, 4) > 250*1024**2:
            raise ValueError('MOBI 正文过大或记录不完整')
        flags = num(h, 242, 2) if num(h, 20) >= 228 else 0
        if mode == 2:
            lib = ctypes.CDLL(str(Path(__file__).with_name('palmdoc.dll')))
            unpack = lib.decode_record
            unpack.argtypes = (ctypes.c_char_p, ctypes.c_int, ctypes.c_void_p, ctypes.c_int)
            unpack.restype = ctypes.c_int
            buf = ctypes.create_string_buffer(65536)
        stream = bytearray()
        for i in range(1, count+1):
            f.seek(rec[i])
            raw = f.read(rec[i+1]-rec[i])
            end = len(raw)
            for _ in range((flags >> 1).bit_count()):
                skip = 0
                for shift in range(0, 28, 7):
                    b = raw[end-1-shift//7]
                    skip |= (b & 127) << shift
                    if b & 128:
                        break
                end -= skip
            if flags & 1 and end:
                end -= (raw[end-1] & 3) + 1
            if not 0 <= end <= len(raw) or len(stream) > 250*1024**2:
                raise ValueError('MOBI 数据异常')
            if mode == 2:
                length = unpack(raw, end, buf, len(buf))
                if length < 0:
                    raise ValueError('MOBI 文本记录损坏')
                stream.extend(buf[:length])
            else:
                stream.extend(raw[:end])
    data = stream.decode('cp1252' if num(h,28)==1252 else 'utf-8', 'replace')
    pending = ''
    for chunk in re.split(r'(?i)<mbp:pagebreak[^>]*>', data):
        text = strip_html(chunk).strip()
        if text:
            pending += text + '\n'
            if len(pending) > 65:
                book.add_text(pending)
                pending = ''
    book.add_text(pending)


def open_book(path, encoding='自动'):
    p = Path(path)
    ext = p.suffix.lower()
    b = Book(p)
    try:
        if p.is_dir() or ext in IMAGES:
            b.kind = 'comic'
            folder = p if p.is_dir() else p.parent
            b.pages = sorted((f for f in folder.iterdir() if f.suffix.lower() in IMAGES and f.is_file()), key=by_number)
        elif ext in ('.zip', '.cbz'):
            b.kind, b.arc = 'comic', zipfile.ZipFile(p)
            b.pages = sorted((n for n in b.arc.namelist() if Path(n).suffix.lower() in IMAGES
                              and not n.startswith('__MACOSX/')), key=by_number)
        elif ext == '.pdf':
            import pymupdf
            with PDF_LOCK:
                b.kind, b.pdf = 'pdf', pymupdf.open(p)
                if b.pdf.needs_pass:
                    raise ValueError('请先打开无密码的 PDF 版本')
                b.pages = range(len(b.pdf))
                b.toc = [(n-1, '　'*(min(lvl, 4)-1)+title) for lvl, title, n in b.pdf.get_toc() if 0<n<=len(b.pdf)]
        elif ext == '.epub':
            read_epub(b)
        elif ext == '.mobi':
            read_mobi(b)
        elif ext in ('.txt', '.md'):
            if p.stat().st_size > 160*1024**2:
                raise ValueError('文本超过 160 MB，请分卷后再读')
            txt, b.encoding = decode(p.read_bytes(), encoding)
            b.add_text(txt)
        else:
            raise ValueError('不支持的格式')
        if not b.count:
            raise ValueError('没有找到可阅读的文字或图片')
        return b
    except Exception:
        b.close()
        raise


def pdf_image(book, index, scale, crop=None):
    import pymupdf as mu
    with PDF_LOCK:
        page = book.pdf[index]
        pix = page.get_pixmap(matrix=mu.Matrix(scale, scale), clip=crop, colorspace=mu.csRGB, alpha=False)
        return Image.frombytes('RGB', (pix.width, pix.height), pix.samples)


def resize_page(im, size, enhanced, strength=1):
    if not enhanced:
        return im.resize(size, Image.Resampling.BILINEAR)
    im = im.resize(size, Image.Resampling.LANCZOS, reducing_gap=3.0)
    radius, amount, gain = [(0.70, 40, 1.01), (0.90, 78, 1.032), (1.05, 128, 1.055)][strength]
    im = im.filter(ImageFilter.UnsharpMask(radius=radius, percent=amount, threshold=3))
    return im.point([max(0, min(255, round((i-145)*gain+145))) for i in range(256)]*3)


def thumbnail(path):
    p = Path(path)
    ext = p.suffix.lower()
    data = None
    if ext == '.mobi':
        with p.open('rb') as f:
            data = mobi_cover(f)
    elif ext == '.epub':
        with zipfile.ZipFile(p) as z:
            order, images, cover = epub_index(z)
            if not cover:
                for n in order[:3]:
                    m = IMAGE_REF.search(decode(z.read(n))[0])
                    if m and relative(n, m[1]) in images:
                        cover = relative(n, m[1])
                        break
            if not cover and images:
                cover = next((i for i in images if z.getinfo(i).file_size > 15000), images[0])
            if cover and z.getinfo(cover).file_size < 32*1024**2:
                data = z.read(cover)
    elif ext in IMAGES or ext in ('.cbz', '.zip', '.pdf') or p.is_dir():
        b = open_book(p)
        try:
            if b.kind == 'pdf':
                with PDF_LOCK:
                    r = b.pdf[0].rect
                    return pdf_image(b, 0, 360 / max(r.width, r.height))
            im = b.image(0)
            im.thumbnail((300, 420), Image.Resampling.LANCZOS)
            return im
        finally:
            b.close()
    if data:
        with Image.open(io.BytesIO(data)) as im:
            im.thumbnail((300, 420), Image.Resampling.LANCZOS)
            return im.convert('RGB')
