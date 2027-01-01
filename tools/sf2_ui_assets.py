#!/usr/bin/env python3
"""Pictures, fonts and words of the menus: files of type ATLS, FONT and WORD (tools/sf2_data_files.py).

The menus of the original are drawn 768 units high; the top screen has 240 rows and, with 3D off, 800 columns. Pictures are kept
at 0.625 of their size, two texels for each pixel of 400 x 240 and one for each of the 800 columns. The empty edges are cut off;
a file keeps where the rest lay in its picture, in units of the original, so the console does not know the scale.

ATLS: sheets, pictures, bytes of strings, 0; sheet: width, height (u16), format, offset, bytes (u32); picture, sorted by name:
name (u32), sheet, x, y, width, height, 0 (u16), left, top, width, height, canvas width, height (f32); strings; pixels from a multiple of 16.
FONT: glyphs, line height, base (f32), 0, sheet as above; glyph, sorted by code: code, x, y, width, height (u16), left, top, advance (f32) in
units of the original font; pixels.
"""
import math
import plistlib
import re
import struct
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

import sf2_data_files as D
from sf2_recovery import INPUT, ROOT
from sf2_roots import labels, picture, pictures

ART, TABLES = INPUT / 'assets/768', INPUT / 'unpacked/files/assets'
NOTO_LATIN = INPUT / 'assets/fonts/NotoSans-Regular.ttf'
NOTO_CJK = INPUT / 'unpacked/MODELS/assets/fonts/NotoSansMonoCJKsc-Regular.otf'
ALL_LANGUAGES = ('eng', 'rus', 'fra', 'ger', 'ita', 'spa', 'por', 'tur', 'jpn', 'kor', 'chn', 'chn_tr')
LATIN_LANGUAGES = ('eng', 'fra', 'ger', 'ita', 'spa', 'por', 'tur')
CJK_LANGUAGES = ('jpn', 'kor', 'chn', 'chn_tr')
SCALE = 0.625
RGBA8, RGB8, RGB565, A8, A4 = 0, 1, 3, 8, 11
VERSION = 1
MORTON = [(sum((k >> (2 * b) & 1) << b for b in range(3)), sum((k >> (2 * b + 1) & 1) << b for b in range(3))) for k in range(64)]


def tiled(image, form):
    """The pixels of a sheet in the order of a PICA200 texture."""
    if form == A4:
        a8 = tiled(image, A8)
        out = bytearray(len(a8) // 2)
        for i in range(0, len(a8), 2):
            out[i >> 1] = ((a8[i] + 8) // 17) | (((a8[i + 1] + 8) // 17) << 4)
        return bytes(out)
    width, height = image.size
    if form == RGB565:
        bands = [image.getchannel(c).tobytes() for c in 'RGB']
        low, high = bytearray(width * height), bytearray(width * height)
        for i, (r, g, b) in enumerate(zip(*bands)):
            v = (r * 31 + 127) // 255 << 11 | (g * 63 + 127) // 255 << 5 | (b * 31 + 127) // 255
            low[i], high[i] = v & 255, v >> 8
        bands = [bytes(low), bytes(high)]
    else:
        bands = [image.getchannel(c).tobytes() for c in {RGBA8: 'ABGR', RGB8: 'BGR', A8: 'L'}[form]]
    n = len(bands)
    out = bytearray(width * height * n)
    for k, (x, y) in enumerate(MORTON):
        for row in range(height // 8):
            at = (row * 8 + y) * width + x
            for b, band in enumerate(bands):
                out[row * width * 8 * n + k * n + b:(row + 1) * width * 8 * n:64 * n] = band[at:at + width - x:8]
    return bytes(out)


def numbers(text):
    return [int(float(v)) for v in re.findall(r'-?[\d.]+', text)]


def sheet_frames(folder, which='batch*.plist'):
    """Pictures of a batch*.plist with its png: name -> whole canvas (the cut edges are empty again)."""
    out = {}
    for path in sorted(folder.glob(which)):
        image = Image.open(path.with_suffix('.png')).convert('RGBA')
        for name, row in plistlib.loads(path.read_bytes())['frames'].items():
            if 'frame' in row:                                      # format 2
                (x, y, w, h), turned = numbers(row['frame']), row['rotated']
                size, (left, top, _, _) = numbers(row['sourceSize']), numbers(row['sourceColorRect'])
            else:                                                   # format 3: the offset of the centre, Y up
                (x, y, _, _), turned, (w, h) = numbers(row['textureRect']), row['textureRotated'], numbers(row['spriteSize'])
                size, (across, up) = numbers(row['spriteSourceSize']), [float(v) for v in re.findall(r'-?[\d.]+', row['spriteOffset'])]
                left, top = int((size[0] - w) / 2 + across), int((size[1] - h) / 2 - up)
            part = image.crop((x, y, x + h, y + w)).transpose(Image.ROTATE_90) if turned else image.crop((x, y, x + w, y + h))
            canvas = Image.new('RGBA', size)
            canvas.paste(part, (left, top))
            out[name] = canvas
    return out


class Atlas:
    """Pictures of one screen. stretch: the picture is drawn wider than it is, all of its columns are the same."""
    def __init__(self, form=RGBA8):
        self.rows, self.form = {}, form

    def add(self, name, image, scale=1.0, stretch=False, trim=True):
        """scale: of the original node, when the picture is always drawn with it."""
        if name in self.rows:
            raise ValueError(f'{name} twice')
        image = image.convert('RGBA')
        W, H = image.width * scale, image.height * scale
        box = image.getchannel('A').point(lambda v: 255 if v > 1 else 0).getbbox() if trim and not stretch else (0, 0, *image.size)
        if box is None:
            raise ValueError(f'{name} is empty')
        if stretch:
            column = image.crop((image.width // 2, 0, image.width // 2 + 1, image.height)).resize((4, image.height))
            rows = max(1, round(H * SCALE))
            small = column.convert('RGBa').resize((4, rows), Image.LANCZOS).convert('RGBA')
            self.rows[name] = [small, (0.0, 0.0, W, H), (W, H), True]
            return
        k = scale * SCALE                                           # texels for a pixel of the picture
        left, top = int(box[0] * k), int(box[1] * k)
        right, bottom = -int(-box[2] * k // 1), -int(-box[3] * k // 1)
        pad = 8
        wide = Image.new('RGBA', (image.width + 2 * pad, image.height + 2 * pad))
        wide.paste(image, (pad, pad))
        if not trim:                                                # an opaque picture: its edge goes on
            wide = Image.new('RGBA', wide.size)
            wide.paste(image.resize(wide.size), (0, 0))
            wide.paste(image, (pad, pad))
        area = [v / k + pad for v in (left, top, right, bottom)]
        area = [max(0, min(v, limit)) for v, limit in zip(area, (*wide.size, *wide.size))]
        small = wide.convert('RGBa').resize((right - left, bottom - top), Image.LANCZOS, box=area).convert('RGBA')
        self.rows[name] = [small, (left / SCALE, top / SCALE, (right - left) / SCALE, (bottom - top) / SCALE), (W, H), False]

    def whole(self, name, image, width, height, scale):
        """An opaque picture centred on a screen of width x height units and cut by it."""
        w, h = width / scale, height / scale
        x, y = (image.width - w) / 2, (image.height - h) / 2
        size = (round(width * SCALE), round(height * SCALE))
        small = image.convert('RGB').resize(size, Image.LANCZOS, box=(max(x, 0), max(y, 0), min(x + w, image.width), min(y + h, image.height)))
        self.rows[name] = [small.convert('RGBA'), (0.0, 0.0, width, height), (width, height), False]

    def place(self, width, height, gap=2):
        """Shelves, the tallest pictures first. Returns the number of sheets and the places."""
        places, sheets, x, y, shelf = {}, 0, gap, gap, 0
        for name, row in sorted(self.rows.items(), key=lambda kv: (-kv[1][0].height, -kv[1][0].width, kv[0])):
            w, h = row[0].size
            edge = 0 if w > width - 2 * gap or h > height - 2 * gap else gap
            if w > width or h > height:
                raise ValueError(f'{name}: {w} x {h} does not fit')
            if edge == 0 and (x, y) != (gap, gap):
                sheets, x, y, shelf = sheets + 1, 0, 0, 0
            elif x + w + edge > width:
                x, y, shelf = gap, y + shelf + gap, 0
            if edge == 0:
                x = y = 0
            if y + h + edge > height:
                sheets, x, y, shelf = sheets + 1, edge, edge, 0
            places[name] = (sheets, x, y)
            x, shelf = x + w + gap, max(shelf, h)
        return sheets + 1, places

    def write(self, path):
        sizes = [(w, h) for w in (64, 128, 256, 512, 1024) for h in (64, 128, 256, 512, 1024)]
        best = None
        for size in sizes:
            try:
                count, places = self.place(*size)
            except ValueError:
                continue
            cost = count * size[0] * size[1] * (9 + count)                 # fewer sheets, unless they are much larger
            if best is None or cost < best[0]:
                best = (cost, size, count, places)
        _, size, count, places = best
        bytes_of = {RGBA8: 4, RGB8: 3, RGB565: 2}[self.form]
        sheets = [Image.new('RGBA', size) for _ in range(count)]
        strings, rows = D.Strings(), []
        for name in sorted(self.rows, key=str.encode):
            small, area, canvas, stretch = self.rows[name]
            sheet, x, y = places[name]
            sheets[sheet].paste(small, (x, y))
            w, h = small.size
            if stretch:
                x, w = x + 1, w - 2
            rows.append(struct.pack('<I6H6f', strings(name), sheet, x, y, w, h, 0, *area, *canvas))
        head = struct.pack('<4I', count, len(rows), len(strings.data), 0)
        table = b''.join(rows) + bytes(strings.data)
        start = len(head) + 16 * count + len(table)
        pad = -start % 16
        each = size[0] * size[1] * bytes_of
        spec = b''.join(struct.pack('<2H3I', *size, self.form, start + pad + each * n, each) for n in range(count))
        data = head + spec + table + bytes(pad) + b''.join(tiled(s, self.form) for s in sheets)
        D.write(path, 'ATLS', VERSION, data)
        return dict(sheets=count, width=size[0], height=size[1], pictures=len(rows), bytes=len(data))


def read_font(path):
    text = path.read_text(encoding='utf-8-sig', errors='replace')
    common = re.search(r'common lineHeight=(-?\d+) base=(-?\d+)', text)
    glyphs = [tuple(int(v) for v in m) for m in re.findall(
        r'char id=(-?\d+)\s+x=(\d+)\s+y=(\d+)\s+width=(\d+)\s+height=(\d+)\s+xoffset=(-?\d+)\s+yoffset=(-?\d+)\s+xadvance=(-?\d+)', text)]
    return int(common[1]), int(common[2]), [g for g in glyphs if g[0] >= 0]


def port_string_chars(language=None):
    """Extra characters used in fighter/source/port_strings.h for one language (or all if language is None)."""
    path = ROOT / 'fighter/source/port_strings.h'
    if not path.exists():
        return set()
    text = path.read_text(encoding='utf-8')
    if language is None:
        return {ord(ch) for ch in text if ord(ch) >= 32}
    m = re.search(rf'/\*\s*{re.escape(language)}\s*\*/\s*\{{(.*?)\}}', text, re.S)
    if not m:
        return set()
    return {ord(ch) for s in re.findall(r'"([^"]*)"', m.group(1)) for ch in s if ord(ch) >= 32}


def compose_native_latin(image, glyphs, missing):
    """Compose missing French glyphs (ë, ï, æ, œ) directly from native sakkal.png strokes so zero mismatched TTF letters appear."""
    from PIL import ImageChops
    gmap = {g[0]: g for g in glyphs}
    out = {}
    dots = None
    if ord('ü') in gmap and ord('u') in gmap:
        gu, gud = gmap[ord('u')], gmap[ord('ü')]
        dh = max(6, gu[6] - gud[6] - 1)
        dots = image.crop((gud[1], gud[2], gud[1] + gud[3], gud[2] + min(gud[4], dh)))
        dbb = dots.getbbox()
        if dbb:
            dots = dots.crop(dbb)
    for code, base_ch in ((0x00eb, 'e'), (0x00ef, 'i')):
        if code in missing and dots is not None and ord(base_ch) in gmap:
            _, gx, gy, gw, gh, gleft, gtop, gadv = gmap[ord(base_ch)]
            base_im = image.crop((gx, gy, gx + gw, gy + gh))
            if base_ch == 'i':
                stem_y = min(gh, max(1, gh - 28))
                base_im = base_im.crop((0, stem_y, gw, gh))
                gtop = gtop + stem_y
                gh = base_im.height
            gap = 4
            cw = max(gw, dots.width) + 2
            ch = dots.height + gap + gh + 2
            canvas = Image.new('L', (cw, ch), 0)
            bx = (cw - gw) // 2
            dx = (cw - dots.width) // 2
            canvas.paste(dots, (dx, 1))
            canvas.paste(base_im, (bx, 1 + dots.height + gap))
            out[code] = (canvas, gleft - bx, gtop - dots.height - gap - 1, gadv)
    for code, c1, c2 in ((0x00e6, 'a', 'e'), (0x0153, 'o', 'e')):
        if code in missing and ord(c1) in gmap and ord(c2) in gmap:
            g1, g2 = gmap[ord(c1)], gmap[ord(c2)]
            im1 = image.crop((g1[1], g1[2], g1[1] + g1[3], g1[2] + g1[4]))
            im2 = image.crop((g2[1], g2[2], g2[1] + g2[3], g2[2] + g2[4]))
            overlap = 5
            top_min = min(g1[6], g2[6])
            bot_max = max(g1[6] + g1[4], g2[6] + g2[4])
            cw = g1[3] + g2[3] - overlap + 2
            ch = bot_max - top_min + 2
            canvas = Image.new('L', (cw, ch), 0)
            canvas.paste(im1, (1, 1 + g1[6] - top_min))
            tmp = Image.new('L', (cw, ch), 0)
            tmp.paste(im2, (1 + g1[3] - overlap, 1 + g2[6] - top_min))
            canvas = ImageChops.lighter(canvas, tmp)
            out[code] = (canvas, g1[5] - 1, top_min - 1, g1[7] + g2[7] - overlap - 2)
    return out


def render_missing_glyphs(line, base, glyphs, extra_codes, ttf_path, source_image=None):
    """Render glyphs missing from a bitmap .fnt: prefer native bitmap composition (æ/ë/ï/œ), fall back to NotoSans-Regular.ttf."""
    have = {g[0] for g in glyphs}
    missing = sorted(c for c in extra_codes if c not in have and c >= 32 and c not in (0xfffc, 0x200b))
    out = {}
    if source_image is not None and missing:
        out.update(compose_native_latin(source_image, glyphs, set(missing)))
        missing = [c for c in missing if c not in out]
    if not missing or not ttf_path.exists():
        return out
    cap_a = next((g for g in glyphs if g[0] == ord('A')), None)
    target_cap = cap_a[4] if cap_a else int(line * 0.55)
    px = max(12, int(target_cap * 1.38))
    font = ImageFont.truetype(str(ttf_path), px)
    bb_a = font.getbbox('A')
    if bb_a and bb_a[3] > bb_a[1]:
        px = max(12, round(px * target_cap / (bb_a[3] - bb_a[1])))
        font = ImageFont.truetype(str(ttf_path), px)
    asc, _ = font.getmetrics()
    for code in missing:
        ch = chr(code)
        bb = font.getbbox(ch)
        adv = max(1, round(font.getlength(ch)))
        if not bb or bb[2] <= bb[0] or bb[3] <= bb[1]:
            continue
        bw, bh = bb[2] - bb[0], bb[3] - bb[1]
        canvas = Image.new('L', (bw + 2, bh + 2), 0)
        ImageDraw.Draw(canvas).text((-bb[0] + 1, -bb[1] + 1), ch, fill=255, font=font)
        if not canvas.getbbox():
            continue
        out[code] = (canvas, bb[0] - 1, base - asc + bb[1] - 1, adv)
    return out


def write_font(path, source, scale, extra_codes=()):
    """scale: texels for a unit of the font."""
    line, base, glyphs = read_font(source)
    image = Image.open(source.with_suffix('.png')).convert('RGBA').getchannel('A')
    made = {}
    for code, x, y, w, h, left, top, advance in glyphs:
        if w < 2 or h < 2:
            made[code] = (None, 0.0, 0.0, advance)
            continue
        wide = Image.new('L', (w + 8, h + 8))
        wide.paste(image.crop((x, y, x + w, y + h)), (4, 4))
        cols, rows = int(w * scale) + 2, int(h * scale) + 2             # at least half a texel of empty edge
        extra_x, extra_y = (cols / scale - w) / 2, (rows / scale - h) / 2
        small = wide.resize((cols, rows), Image.LANCZOS, box=[max(0, min(v, m)) for v, m in (
            (4 - extra_x, w + 8), (4 - extra_y, h + 8), (4 + w + extra_x, w + 8), (4 + h + extra_y, h + 8))])
        made[code] = (small, left - extra_x, top - extra_y, advance)
    for code, (bmp, left, top, advance) in render_missing_glyphs(line, base, glyphs, extra_codes, NOTO_LATIN, source_image=image).items():
        w, h = bmp.size
        wide = Image.new('L', (w + 8, h + 8))
        wide.paste(bmp, (4, 4))
        cols, rows = int(w * scale) + 2, int(h * scale) + 2
        extra_x, extra_y = (cols / scale - w) / 2, (rows / scale - h) / 2
        small = wide.resize((cols, rows), Image.LANCZOS, box=[max(0, min(v, m)) for v, m in (
            (4 - extra_x, w + 8), (4 - extra_y, h + 8), (4 + w + extra_x, w + 8), (4 + h + extra_y, h + 8))])
        made[code] = (small, left - extra_x, top - extra_y, advance)
    order = sorted((c for c in made if made[c][0]), key=lambda c: (-made[c][0].height, c))
    for size in ((128, 128), (256, 128), (256, 256), (512, 256), (512, 512), (1024, 512), (1024, 1024)):
        x = y = 1
        shelf, places = 0, {}
        for c in order:
            w, h = made[c][0].size
            if x + w + 1 > size[0]:
                x, y, shelf = 1, y + shelf + 1, 0
            if y + h + 1 > size[1]:
                break
            places[c] = (x, y)
            x, shelf = x + w + 1, max(shelf, h)
        else:
            break
    else:
        raise ValueError(f'{source.name} does not fit')
    sheet, rows = Image.new('L', size), []
    for c in sorted(made):
        small, left, top, advance = made[c]
        x, y = places.get(c, (0, 0))
        w, h = small.size if small else (0, 0)
        if small:
            sheet.paste(small, (x, y))
        rows.append(struct.pack('<I4H3f', c, x, y, w, h, left, top, advance))
    start = 32 + len(rows) * 24
    head = struct.pack('<I2ff', len(rows), line, base, 1 / scale) + struct.pack('<2H3I', *size, A8, start + -start % 16, size[0] * size[1])
    data = head + b''.join(rows) + bytes(-start % 16) + tiled(sheet, A8)
    D.write(path, 'FONT', VERSION, data)
    return dict(glyphs=len(rows), width=size[0], height=size[1], bytes=len(data))


def write_ttf_font(path, otf_path, codes, max_sheets=3):
    """Pack a CJK or Korean font from the original NotoSansMonoCJKsc-Regular.otf into 2-3 1024x1024 GPU_A4 sheets (512 KB/sheet, 1.0-1.5 MB RAM).
    Using A4 doubles glyph area at the same RAM budget, raising CJK glyph size from blurry 16px to crisp 34-42px!
    FONT v3 layout: 32-byte header (count, line, base, texel=1.0, num_sheets, 0,0,0), num_sheets*16 SheetSpecs, count*24 Glyphs (sheet = x >> 14).
    """
    all_codes = sorted({c for c in codes if c >= 32 and c not in (0xfffc, 0x200b)} | set(range(32, 127)) | {0x00d7})
    best = None
    for px in (44, 42, 40, 38, 36, 34, 32, 30, 28, 26, 24):
        font = ImageFont.truetype(str(otf_path), px)
        asc, desc = font.getmetrics()
        line = float(asc + desc)
        made = {}
        for c in all_codes:
            ch = chr(c)
            adv = float(font.getlength(ch))
            bb = font.getbbox(ch)
            if not bb or bb[2] <= bb[0] or bb[3] <= bb[1]:
                made[c] = (None, 0.0, 0.0, adv)
                continue
            bw, bh = bb[2] - bb[0], bb[3] - bb[1]
            made[c] = ((bw + 2, bh + 2, bb[0], bb[1]), float(bb[0] - 1), float(bb[1] - 1), adv)
        order = sorted((c for c in made if made[c][0]), key=lambda c: (-made[c][0][1], c))
        size = (1024, 1024)
        sheet_idx = 0
        x = y = 1
        shelf, places = 0, {}
        fits = True
        for c in order:
            w, h = made[c][0][0], made[c][0][1]
            if x + w + 1 > size[0]:
                x, y, shelf = 1, y + shelf + 1, 0
            if y + h + 1 > size[1]:
                sheet_idx += 1
                if sheet_idx >= max_sheets:
                    fits = False
                    break
                x, y, shelf = 1, 1, 0
            places[c] = (sheet_idx, x, y)
            x, shelf = x + w + 1, max(shelf, h)
        if fits:
            best = (px, font, line, float(asc), made, places, size, sheet_idx + 1)
            break
    if best is None:
        raise ValueError(f'{path.name} ({len(all_codes)} chars) does not fit {max_sheets}x1024x1024')
    px, font, line, base, made, places, size, num_sheets = best
    sheets = [Image.new('L', size, 0) for _ in range(num_sheets)]
    rows = []
    for c in sorted(made):
        info, left, top, advance = made[c]
        if info:
            w, h, bx0, by0 = info
            si, x, y = places[c]
            glyph_img = Image.new('L', (w, h), 0)
            ImageDraw.Draw(glyph_img).text((-bx0 + 1, -by0 + 1), chr(c), fill=255, font=font)
            glyph_img = glyph_img.point(lambda v: round(255 * (v / 255) ** 0.82))
            sheets[si].paste(glyph_img, (x, y))
            packed_x = (si << 14) | x
        else:
            packed_x = y = w = h = 0
        rows.append(struct.pack('<I4H3f', c, packed_x, y, w, h, left, top, advance))
    table_bytes = 32 + num_sheets * 16 + len(rows) * 24
    pad = -table_bytes % 16
    sheet_bytes = size[0] * size[1] // 2
    specs = bytearray()
    cur_off = table_bytes + pad
    blobs = bytearray()
    for s_img in sheets:
        specs += struct.pack('<2H3I', *size, A4, cur_off, sheet_bytes)
        blobs += tiled(s_img, A4)
        cur_off += sheet_bytes
    head = struct.pack('<I2ff4I', len(rows), line, base, 1.0, num_sheets, 0, 0, 0)
    data = head + bytes(specs) + b''.join(rows) + bytes(pad) + bytes(blobs)
    D.write(path, 'FONT', 3, data)
    return dict(glyphs=len(rows), px=px, sheets=num_sheets, format='A4', width=size[0], height=size[1], bytes=len(data))


CUTS = {'text': (40, 44, 50, 52, 56, 62, 66, 74), 'title': (88, 95)}


def write_cut(path, source, factor, size, only=None, extra_codes=()):
    """The font for one size of the text: a row of texels is a row of the screen and a column half a point of the 400 (one of the 800), with the
    letters where the program puts them, so nothing is scaled when it is drawn. FONT version 2: the base is replaced by the units of a row.
    factor: units of the screen for a unit of the font at the size 1; only: the characters that are kept."""
    line, base, glyphs = read_font(source)
    image = Image.open(source.with_suffix('.png')).convert('RGBA').getchannel('A')
    rows_of, columns_of = size * factor * 240 / 768, size * factor * 240 / 768 * 2          # texels for a unit of the font
    made = {}
    for code, x, y, w, h, left, top, advance in glyphs:
        if only and not only(code):
            continue
        if w < 2 or h < 2:
            made[code] = (None, 0.0, 0.0, advance)
            continue
        x0, y0 = math.floor(left * columns_of - .25), math.floor(top * rows_of - .25)
        x1, y1 = math.ceil((left + w) * columns_of + .25), math.ceil((top + h) * rows_of + .25)
        pad = 8
        wide = Image.new('L', (w + 2 * pad, h + 2 * pad))
        wide.paste(image.crop((x, y, x + w, y + h)), (pad, pad))
        box = [x0 / columns_of - left + pad, y0 / rows_of - top + pad, x1 / columns_of - left + pad, y1 / rows_of - top + pad]
        box = [max(0, min(v, m)) for v, m in zip(box, (*wide.size, *wide.size))]
        small = wide.resize((x1 - x0, y1 - y0), Image.BOX if rows_of < .5 else Image.HAMMING, box=box)
        if size < 60:                                                                       # thin strokes of small letters keep their black
            small = small.point(lambda v: round(255 * (v / 255) ** .8))
        made[code] = (small, x0 / columns_of, y0 / rows_of, advance)
    for code, (bmp, left, top, advance) in render_missing_glyphs(line, base, glyphs, extra_codes, NOTO_LATIN, source_image=image).items():
        if only and not only(code):
            continue
        w, h = bmp.size
        x0, y0 = math.floor(left * columns_of - .25), math.floor(top * rows_of - .25)
        x1, y1 = math.ceil((left + w) * columns_of + .25), math.ceil((top + h) * rows_of + .25)
        pad = 8
        wide = Image.new('L', (w + 2 * pad, h + 2 * pad))
        wide.paste(bmp, (pad, pad))
        box = [x0 / columns_of - left + pad, y0 / rows_of - top + pad, x1 / columns_of - left + pad, y1 / rows_of - top + pad]
        box = [max(0, min(v, m)) for v, m in zip(box, (*wide.size, *wide.size))]
        small = wide.resize((x1 - x0, y1 - y0), Image.BOX if rows_of < .5 else Image.HAMMING, box=box)
        if size < 60:
            small = small.point(lambda v: round(255 * (v / 255) ** .8))
        made[code] = (small, x0 / columns_of, y0 / rows_of, advance)
    order = sorted((c for c in made if made[c][0]), key=lambda c: (-made[c][0].height, c))
    for sheet_size in ((64, 64), (128, 64), (128, 128), (256, 128), (256, 256), (512, 256), (512, 512), (1024, 512)):
        x = y = 1
        shelf, places = 0, {}
        for c in order:
            w, h = made[c][0].size
            if x + w + 1 > sheet_size[0]:
                x, y, shelf = 1, y + shelf + 1, 0
            if y + h + 1 > sheet_size[1]:
                break
            places[c] = (x, y)
            x, shelf = x + w + 1, max(shelf, h)
        else:
            break
    else:
        raise ValueError(f'{source.name} {size} does not fit')
    sheet, table = Image.new('L', sheet_size), []
    for c in sorted(made):
        small, left, top, advance = made[c]
        x, y = places.get(c, (0, 0))
        w, h = small.size if small else (0, 0)
        if small:
            sheet.paste(small, (x, y))
        table.append(struct.pack('<I4H3f', c, x, y, w, h, left, top, advance))
    start = 32 + len(table) * 24
    head = struct.pack('<I3f', len(table), line, 1 / rows_of, 1 / columns_of) + struct.pack('<2H3I', *sheet_size, A8, start + -start % 16, sheet_size[0] * sheet_size[1])
    D.write(path, 'FONT', 2, head + b''.join(table) + bytes(-start % 16) + tiled(sheet, A8))
    return dict(glyphs=len(table), width=sheet_size[0], height=sheet_size[1])


def words(language):
    # Seed from eng.xml so keys missing or blank in a localized XML (e.g. OK, RANGED_MINE, ZONE_2 in por)
    # never render as raw internal key names or empty text.
    out = {}
    if language != 'eng':
        for w in D.load_xml(TABLES / 'localizations/eng.xml').iter('Word'):
            title = w.get('Title')
            if title:
                out[title] = (w.text or '').strip()
    root = D.load_xml(TABLES / f'localizations/{language}.xml')
    for w in root.iter('Word'):
        title = w.get('Title')
        if not title:
            continue
        text = (w.text or '').strip()
        if text or title not in out:
            out[title] = text
    # assets/credits (0x4a318c18): only eng.xml and rus.xml exist in 1.9.38; other languages fall back to eng.xml.
    credits_path = INPUT / f'assets/credits/{language}.xml'
    if not credits_path.exists():
        credits_path = INPUT / 'assets/credits/eng.xml'
    for n, part in enumerate(D.load_xml(credits_path).iter('Part')):
        out[f'Credits|{n}|Name'], out[f'Credits|{n}'] = part.get('Name'), '\n'.join(line.strip() for line in part.text.strip().split('\n'))
    return out


def png(name):
    return Image.open(picture(name))


def common(path):
    """Parts every menu uses: they stay in memory."""
    a = Atlas()
    pieces = sheet_frames(ART / 'textures/buttons/pieces')
    for colour in ('White', 'Dark', 'Green'):
        for state in ('', 'Pressed'):
            for part in ('Left', 'Center', 'Right'):
                a.add(f'Btn{colour}{state}{part}', pieces[f'Btn{colour}{state}{part}.png'], stretch=part == 'Center')
    top = sheet_frames(ART / 'textures/panels/top')
    for name in ('level.png', 'energy.png', 'ruby.png', 'gold.png', 'platinum.png', 'credit.png', 'level_bar_Empty_short.png', 'level_bar_short.png', 'max.png', 'unlimited_energy.png'):
        frame = top.get(name) or (png(f'textures/panels/top/{name}') if (ART / f'textures/panels/top/{name}').exists() else png(f'textures/misc/{name}'))
        a.add(name[:-4], frame)
    a.add('Top_Panel', png('textures/panels/top/Top_Panel.png'), stretch=True)
    for name, frame in sheet_frames(ART / 'textures/buttons/menu/screens').items():
        if name.split('_')[0] in ('Dojo', 'Map', 'Shop', 'Profile', 'Settings'):
            a.add(name[:-4], frame)
    fight = sheet_frames(ART / 'textures/buttons/fight')
    for name in ('FightPause', 'Pause_pressed'):                    # of the bottom screen, 0x4a405ab8
        a.add(name, fight[name + '.png'])
    for name in ('MenuRoll_left', 'MenuRoll_right'):
        a.add(name, png(f'textures/scrolls/common/{name}.png'))
    a.add('MenuRoll_center', png('textures/scrolls/common/MenuRoll_center.png'), stretch=True)
    for name in ('Roll_left', 'Roll_right'):
        a.add(name, png(f'textures/scrolls/common/{name}.png'))
    a.add('Roll_center', png('textures/scrolls/common/Roll_center.png'), stretch=True)
    for name in ('forge_green', 'forge_red', 'forge_purple', 'load_rotate', 'checkboxOn', 'checkboxOff', 'notification_circle', 'notification_ellipse', 'lock', 'tick_red', 'btn_disciple_small', 'ticket'):
        a.add(name, png(f'textures/misc/{name}.png'))
    for name in ('MW_stripe', 'MW_Bottomstripe'):
        a.add(name, png(f'textures/fight/popups/result/{name}.png'))
    for name in ('EnchantmentTornado', 'EnchantmentTornado_desatu'):                    # the perk of the set inside of words
        a.add(name, png(f'image/enchantments/{name}.png'))
    for name, frame in sheet_frames(ART / 'textures/sliders/immunityBig').items():      # the resistance in the results (0x4a368ed8)
        if name in ('black.png', 'white.png', 'yellow.png'):
            a.add('immunity_' + name[:-4], frame, trim=False)
    # The buttons of the map of the quests (ShowMapButton Image=...): the sun and the eclipse (docs/ECLIPSE_PLAN.md).
    for name in ('sun_icon', 'eclipse'):
        a.add(name, png(f'textures/buttons/map/{name}.png'))
    return a.write(path)


def paper(path):
    """Paper of the windows and rolls: high pictures, used by the dialogs, the map and the menu roll."""
    a = Atlas()
    centre = png('textures/fight/popups/result/Background_Center.jpg')
    a.add('Background_Center', centre.resize((centre.width, 768), Image.LANCZOS), trim=False)
    for name in ('Background_left', 'Background_right'):
        a.add(name, png(f'textures/fight/popups/result/{name}.png'))
    for name in ('Paper_left', 'Paper_right'):
        a.add(name, png(f'textures/scrolls/common/{name}.png'))
    a.add('Roll_MAP', png('textures/scrolls/common/Roll_MAP.jpg'), trim=False)
    return a.write(path)


def full(path, name, source, scale=1.5):
    a = Atlas(RGB8)
    a.whole(name, png(source), 1280, 768, scale)
    return a.write(path)


def between(path, logo_name='logo'):
    """The picture between two scenes (0x4a520304): logo*.png over loading.jpg, both in the middle. It stays in memory: one texel for each of the
    800 columns and for each row, 8 bits for a colour."""
    back, logo = png('textures/fullscreen/loading.jpg').convert('RGB'), png(f'textures/{logo_name}.png').convert('RGBA')
    screen = back.resize((1365, 768), Image.LANCZOS).crop((42, 0, 1322, 768)).convert('RGBA')
    screen.alpha_composite(logo, ((1280 - logo.width) // 2, (768 - logo.height) // 2))
    a = Atlas(RGB8)
    a.rows['full'] = [screen.convert('RGB').resize((800, 240), Image.LANCZOS).convert('RGBA'), (0.0, 0.0, 1280.0, 768.0), (1280.0, 768.0), False]
    return a.write(path)


def face(path, name):
    a = Atlas()
    a.add('face', png(f'image/users/image/{name}.png'), scale=0.9)
    return a.write(path)


def zone(path, number, battles):
    """The map of a zone in one sheet, its icons, previews and marks in another."""
    sky = Atlas(RGB8)
    whole = png(f'image/zones/{number}.jpg')
    sky.rows['map'] = [whole.convert('RGB').resize((round(1365 * 800 / 1280), round(649 * SCALE)), Image.LANCZOS).convert('RGBA'),
                       (0.0, 0.0, 1365.0, round(649 * SCALE) / SCALE), (1365.0, 649.0), False]
    record = dict(map=sky.write(path.with_name(path.stem + '_map.sf2')))
    a = Atlas()
    icons = {b.get('Icon') or 'training' for b in battles if b.get('X')}
    for folder, prefix in (('base', 'base'), ('active', 'active'), ('pressed', 'pressed'), ('locked', 'locked'), ('locked_active', 'locked_active')):
        frames = sheet_frames(ART / 'image/battles' / folder)
        for icon in sorted(icons):
            for key in (f'{prefix}_{icon}.png',):
                if key in frames:
                    a.add(key[:-4], frames[key])
    for p in sorted({b.get('Preview') for b in battles if b.get('Preview')}):
        if not picture(f'image/battles/{p}.jpg').exists():       # burning_town of the QuestBattle of zone 6: no such picture in the game; the battle is HIDDEN
            if any(b.get('Type') != 'HIDDEN' for b in battles if b.get('Preview') == p):
                raise RuntimeError(f'no picture {p} of a battle on the map')
            continue
        a.add(f'preview_{p}', png(f'image/battles/{p}.jpg'), trim=False)
    a.add('board', png('image/battles/board.png'))
    for name, frame in sheet_frames(ART / 'textures/sliders/difficulty').items():
        a.add('difficulty_' + name[:-4], frame)
    for folder in ('textures/misc',):
        for name, frame in sheet_frames(ART / folder).items():
            if name in ('indicatorOn.png', 'indicatorOff.png', 'indicatorLocked.png', 'bulb.png', 'inactive_bulb.png', 'red_bulb.png'):
                a.add(name[:-4], frame)
    for b in battles:                                               # the Ascension: its chests and the bar of the resistance (0x4a4d2244)
        if b.get('ShowResistance'):
            for chest in sorted({f.get('RewardImage') for f in b.iter('Fight') if f.get('RewardImage')}):
                a.add(chest, png(f'textures/misc/{chest}.png'))
            for name, frame in sheet_frames(ART / 'textures/sliders/immunity').items():
                if name in ('brown.png', 'yellow.png'):
                    a.add('immunity_' + name[:-4], frame, trim=False)
    if any(b.get('Type') in ('FINAL_BATTLE', 'FINAL_BATTLE_TITAN') for b in battles):       # the film once more (0x4a4cf670)
        a.add('video', png('textures/misc/video.png'))
    record['icons'] = a.write(path)
    return record


def settings(path):
    a = Atlas()
    frames = sheet_frames(ART / 'textures/buttons/menu/settings')
    for name in ('music', 'music_off', 'sound', 'sound_off', 'credits',
                 'usbr', 'rus', 'fra', 'ger', 'ita', 'spa', 'ptbr', 'tur', 'jpn', 'kor', 'chn'):
        a.add(name, frames[name + '.png'])
    for name, frame in sheet_frames(ART / 'textures/fight/pause').items():
        a.add('pause_' + name[:-4], frame, scale=2.08)
    return a.write(path)


ATTRIBUTES = {'WeaponDamage': 'weapon_attack', 'UnarmedDamage': 'unarmed_attack', 'BodyDefense': 'body_armor', 'HeadDefense': 'head_armor',
              'RangedDamage': 'ranged_attack', 'MagicDamage': 'magic_attack'}


def shop(path):
    """What the shop draws over its background (docs/SHOP_LAYOUT.md), in one file, and the pictures of the items of act 1 in another."""
    a = Atlas()
    buttons = sheet_frames(ART / 'textures/screens/shop/buttons', 'shopButtons.plist')
    for name, kind in (('Weapon', 'Weapon'), ('Armor', 'Armor'), ('Helmet', 'Helm'), ('Ranged_weapon', 'Ranged'), ('Magic', 'Magic')):
        for state in ('', '_active'):
            a.add(f'tab_{kind}{state}', buttons[f'{name}{state}.png'])
    for name in ('Left_flag', 'Right_flag', 'Left_flag_properties', 'Left_flag_properties_none', 'Right_flag_properties', 'Right_flag_properties_none'):
        a.add(name, buttons[f'{name}.png'])
    a.add('Info_Panel', png('textures/screens/shop/pieces/Info_Panel.png'))
    a.add('Roll_Shadow', png('textures/screens/shop/pieces/Roll_Shadow.png'))
    # The light window of a try-on (Switch video IMG_0667: the roll goes, a light sakura scene stands in its place while the strike plays):
    # the lightest picture of the sky of the location sakura (ZONE_2 bg, background_2, 256 x 256).
    a.add('tryon_window', Image.open(INPUT / 'unpacked/ZONE_2/assets/768/locations/sakura/bg.png').convert('RGBA').crop((0, 256, 256, 512)))
    icons = sheet_frames(ART / 'image/attributes')
    for attribute, name in ATTRIBUTES.items():
        a.add(f'attribute_{attribute}', icons[f'{name}.png'])
    for n in (0, 2, 4):
        a.add(f'bar_{n}', png(f'textures/screens/profile/param_level_bars/bar_{n}.png'))
    for name in ('star', 'wear', 'jackdaw_green'):
        a.add(name, png(f'textures/misc/{name}.png'))
    of, items = {}, {}
    for i in D.load_xml(TABLES / 'list.xml').iter('Item'):
        of.setdefault(i.get('Image'), set()).add(i.get('Type'))
    for p in sorted((ART / 'image/ut_items/icon').glob('*.png')):       # a file for every section of the shop, as in zone_items
        if p.stem.split('_')[0] in ('weapon', 'armor', 'helm', 'ranged'):
            for kind in sorted(of.get(p.stem, set()) & {'Weapon', 'Armor', 'Helm', 'Ranged', 'Magic'}):
                items.setdefault(kind, Atlas()).add(p.stem, Image.open(p))
    return dict(parts=a.write(path), items={kind: one.write(path.with_name(f'shop_items_1_{kind}.sf2')) for kind, one in items.items()})


def zone_items(folder, zone):
    """Pictures of the items a later zone brings, sold there or won there (the weapon of its boss in the eclipse has no PackLabel): they lie in
    the pack of the zone (sf2_roots.py). A file for every section of the shop, shop_items_<zone>_<Type>.sf2: only the open one is in memory. All
    of them in one sheet took 4 MB for a zone, and an Old 3DS had no room for the shop behind act 2."""
    fights = D.load_xml(TABLES / 'stages.xml').find(f"./Zones/Zone[@Name='ZONE_{zone}']")
    won = {i.get('Name') for r in fights.iter('Reward') for i in r.iter('Item')} if fights is not None else set()        # ZONE_IM is a pack, no Zone
    first, sources, record = {p.stem for p in (ART / 'image/ut_items/icon').glob('*.png')}, pictures('image/ut_items/icon'), {}
    for kind in ('Weapon', 'Armor', 'Helm', 'Ranged', 'Magic'):
        a, names = Atlas(), {i.get('Image') for i in D.load_xml(TABLES / 'list.xml').iter('Item') if i.get('Type') == kind and
                             (i.get('PackLabel') == f'ZONE_{zone}' or (i.get('Name') in won and not i.get('PackLabel')))}
        for name in sorted(n for n in names if n in sources and n not in first):
            a.add(name, Image.open(sources[name]))
        if a.rows:
            record[kind] = a.write(folder / f'shop_items_{zone}_{kind}.sf2')
    return record


def profile(path):
    """The perk tree (docs/SHOP_LAYOUT.md, 6): the pictures of the perks that CharacterProgress.xml offers, their frames and the section button."""
    a = Atlas()
    offered = {o.get('Name') for o in D.load_xml(TABLES / 'CharacterProgress.xml').find('PerkTree').iter('Perk')}
    for p in D.load_xml(TABLES / 'perks.xml').iter('Perk'):
        if p.get('Name') in offered and p.get('Image') and p.get('Image') not in a.rows:
            a.add(p.get('Image'), png(f'image/skills/{p.get("Image")}.png'))
    for name, frame in sheet_frames(ART / 'textures/screens/profile/pieces').items():
        if name.split('.')[0] in ('icons_kick_blocked', 'icons_kick_glow', 'icons_kick_off', 'perkback', 'perkcircle') or re.fullmatch(r'level[1-9]\.png', name):
            a.add(name[:-4], frame)
    tabs = sheet_frames(ART / 'textures/screens/profile/buttons')
    for tab in ('Progress', 'Strikes', 'Achiev', 'Seal'):
        for state in ('Active', 'Inactive'):
            a.add(f'tab_{tab}_{state}', tabs[f'{state}_{tab}.png'])
    for seal in D.load_xml(TABLES / 'list.xml').iter('Item'):        # 6.6; the pictures of the later ones lie with their zones, sf2_roots.py finds them
        if seal.get('Type') == 'Seal' and picture(f'image/users/image/{seal.get("Image")}.png').exists():
            a.add(seal.get('Image'), png(f'image/users/image/{seal.get("Image")}.png'), scale=0.65)
    a.add('Info_Panel', png('textures/screens/shop/pieces/Info_Panel.png'))
    a.add('Roll_Shadow', png('textures/screens/shop/pieces/Roll_Shadow.png'))
    moves = {p.get('Icon') for m in D.load_xml(TABLES / 'animations/moves.xml').iter('Move') for p in m.findall('Profile') if p.get('Show') == '1'}
    for icon in sorted(moves - set(a.rows)):                        # the page of the Moves (6.5)
        a.add(icon, png(f'image/skills/{icon}.png'))
    for name in ('icon_left', 'icon_plus', 'icon_punch', 'icon_kick'):
        a.add(name, png(f'image/combobuttons/{name}.png'))
    return a.write(path)


def achievements(path):
    """The page of the achievements (docs/ACHIEVEMENTS.md): the icons of Achievements.xml, the empty and the full bar of its rows. For the popup
    of a fight a small file each, read when it comes: feat/panel.sf2 and feat/<Icon>.sf2, the icon 65 high (0x4a5c4d14)."""
    page, record = Atlas(), {}
    for name in sorted({a.get('Icon') for a in D.load_xml(TABLES / 'Achievements.xml').iter('Achievement')}):
        icon, one = png(f'image/achievements/{name}.png'), Atlas()
        page.add(name, icon)
        one.add('icon', icon, scale=65 / icon.width)
        record[name] = one.write(path.parent / f'feat/{name}.sf2')['bytes']
    page.add('achiev_progress_empty', sheet_frames(ART / 'textures/screens/profile/pieces')['achiev_progress_empty.png'])
    page.add('Level_bar', sheet_frames(ART / 'textures/panels/top')['Level_bar.png'])
    panel = Atlas()
    panel.add('panel', png('textures/fight/popups/achievement/achievement_panel.png'))
    return dict(page=page.write(path), panel=panel.write(path.parent / 'feat/panel.sf2'), icons=len(record), icon_bytes=sum(record.values()))


def versus(path):
    """The screen before a fight (docs/MAP_LAYOUT.md, 6): both halves of the stripe with their scale 1.59, the sign VS, the mark of the beaten."""
    a = Atlas()
    for side in ('left', 'right'):
        a.add(f'Stripe_{side}', png(f'textures/fullscreen/Stripe_{side}.png'), scale=1.59, trim=False)
    a.add('VS', png('textures/misc/VS.png'))
    beaten = png('textures/misc/botCompleted.png')
    a.add('botCompleted', beaten, scale=425 / beaten.width)         # 0x4a24cddc: 425 wide in the portrait
    return a.write(path)


def sensei(path):
    """The line of the Sensei over a screen (0x4a52566c): his small portrait."""
    a = Atlas()
    a.add('sensei', png('image/users/image/character_sensei_small.png'))
    return a.write(path)


def dojo(path):
    """The button that changes the opponent of the dojo (0x4a4fcaf0)."""
    a = Atlas()
    for name, frame in sheet_frames(ART / 'textures/buttons/dojo').items():
        a.add(name[:-4], frame)
    return a.write(path)


def enchantments(path):
    """Icons of the enchantments of the things in the shop: image/enchantments/batchEnchantments, 60 x 60."""
    import sf2_enchantments
    a, frames = Atlas(), sheet_frames(ART / 'image/enchantments')
    for name in sf2_enchantments.icons():
        a.add(name, frames[f'{name}.png'])
    return a.write(path)


def fight_perks(path):
    """Icons of the perks over the fighters; the HUD draws them with the scale 0.58."""
    import sf2_fight_triggers
    a = Atlas()
    for name in sf2_fight_triggers.icons((*sf2_fight_triggers.ACT_1, *sf2_fight_triggers.OF_WARRIORS)):
        a.add(name, png(f'image/skills/{name}.png'))
    return a.write(path)


def fight_rules(path):
    """The picture beside the countdown of a HotGround (SF2_MESSAGE_HOT_GROUND), in the folder of the messages about hits."""
    a = Atlas()
    a.add('hot_ground', sheet_frames(ART / 'textures/fight/hits', 'hitBatch.plist')['hot_ground.png'])
    return a.write(path)


def ringout(path):
    """The pulsing red edges of a Ringout rule (0x4a40a710, 20 frames of ringout.plist): only a fight with Ringout loads it."""
    a, frames = Atlas(), sheet_frames(INPUT / 'unpacked/ZONE_2/assets/768/textures/fight/rules/ringout', 'ringout.plist')
    for i in range(1, 21):
        a.add(str(i), frames[f'ringout_{i}.png'])
    return a.write(path)


def rule_areas(folder):
    """The strip of a RandomArea and the sign on it, a file for each (rule_views.h): only a fight with this strip loads it."""
    record, sources = {}, INPUT / 'unpacked/ZONE_6/assets/768/textures/fight/rules/randomarea'
    for image in sorted({(a.get('Image'), a.get('Icon')) for a in D.load_xml(TABLES / 'stages.xml').iter('RandomArea')}):
        a, name = Atlas(), Path(image[0]).stem
        a.add('area', Image.open(sources / image[0]))
        if image[1]:
            a.add('icon', Image.open(sources / image[1]))
        record[name] = a.write(folder / f'{name}.sf2')
    return record


def magic(path):
    """The button of the magic on the bottom screen (0x4a417cfc -> 0x4a417a30, magic_ring.h): a texel for a pixel when it is drawn at 2. Only a fight
    with a magic loads it."""
    a, buttons = Atlas(), sheet_frames(ART / 'textures/buttons/fight')
    for name in ('btn_magic_normal', 'btn_magic_action'):
        a.add(name, buttons[name + '.png'])
    for name in ('magic_progress', 'magic_full'):
        a.add(name, png(f'textures/buttons/fight/{name}.png'))
    return a.write(path)


def throw(path):
    """The same button of a thing that is thrown and has to wait (the mine, magic_ring.h); its ring is the one of the magic."""
    a, buttons = Atlas(), sheet_frames(ART / 'textures/buttons/fight')
    for name in ('btn_throw_normal', 'btn_throw_action'):
        a.add(name, buttons[name + '.png'])
    for name in ('magic_progress', 'ranged_full'):
        a.add(name, png(f'textures/buttons/fight/{name}.png'))
    return a.write(path)


def lottery(folder):
    """The wheel of the Ascension (LotteryDialog, docs/ASCENSION_PLAN.md), a file for each of its three scrolls: the scroll, its pointer, the shadow
    over its ends and the pictures of its slots."""
    record, zone = {}, D.load_xml(TABLES / 'stages.xml').find("./Zones/Zone[@Name='ZONE_2']")
    for kind in ('bronze', 'silver', 'gold'):
        a = Atlas()
        a.add('scroll', png(f'textures/lottery/Scroll_{kind}.png'))
        a.add('pointer', png(f'textures/lottery/pointer_{kind}.png'))
        a.add('shadow', png('textures/lottery/scroll_shadow_horizontal.png'))
        for image in sorted({s.get('Image') for l in zone.iter('Lottery') if l.get('Type').lower() == kind for s in l.iter('Slot')}):
            a.add(image, png(f'image/ut_items/icon/{image}.png'))
        record[kind] = a.write(folder / f'lottery_{kind}.sf2')
    return record


def item_set(path):
    """The things of the Monk's set in the window of the set, 200 wide at most. The other <ItemSets> have no things in list.xml."""
    a, tables, sources = Atlas(), D.load_xml(TABLES / 'list.xml'), pictures('image/ut_items/icon')
    images = {i.get('Name'): i.get('Image') for i in tables.iter('Item') if i.get('Image')}
    for i in tables.findall(".//ItemSet[@Name='MONK_SET']/Item"):
        image = Image.open(sources[images[i.get('Name')]])
        a.add(i.get('Name'), image, scale=min(200 / image.width, 180 / image.height))
    return a.write(path)


def prepare(destination, faces=(), zones=(1,)):
    out = Path(destination) / 'romfs/ui'
    out.mkdir(parents=True, exist_ok=True)
    record = dict(common=common(out / 'common.sf2'), paper=paper(out / 'paper.sf2'), settings=settings(out / 'settings.sf2'))
    record['title'] = full(out / 'title.sf2', 'full', 'textures/fullscreen/startLoading.jpg')
    record['title_chn'] = full(out / 'title_chn.sf2', 'full', 'textures/fullscreen/startLoadingChina.jpg')
    record['title_jpn'] = full(out / 'title_jpn.sf2', 'full', 'textures/fullscreen/startLoadingJapan.jpg')
    record['title_kor'] = full(out / 'title_kor.sf2', 'full', 'textures/fullscreen/startLoadingKorea.jpg')
    record['between'] = between(out / 'between.sf2', 'logo')
    record['between_chn'] = between(out / 'between_chn.sf2', 'logoChina')
    record['between_jpn'] = between(out / 'between_jpn.sf2', 'logoJapan')
    record['between_kor'] = between(out / 'between_kor.sf2', 'logoKorea')
    record['loading'] = full(out / 'loading.sf2', 'full', 'textures/fullscreen/loading.jpg')
    record['shop_back'] = full(out / 'shop_back.sf2', 'full', 'textures/fullscreen/dojo_full_bg_light.jpg')
    record['profile_back'] = full(out / 'profile_back.sf2', 'full', 'textures/fullscreen/dojo_full_bg.jpg')
    record['versus_back'] = full(out / 'versus_back.sf2', 'full', 'textures/fullscreen/VS_Fon.jpg')
    record['versus'] = versus(out / 'versus.sf2')
    record['sensei'] = sensei(out / 'sensei.sf2')
    record['dojo'] = dojo(out / 'dojo.sf2')
    record['fight_perks'] = fight_perks(out / 'fight_perks.sf2')
    record['fight_rules'] = fight_rules(out / 'fight_rules.sf2')
    record['ringout'] = ringout(out / 'ringout.sf2')
    record['rule_areas'] = rule_areas(out)
    record['magic'] = magic(out / 'magic.sf2')
    record['throw'] = throw(out / 'throw.sf2')
    record['lottery'] = lottery(out)
    record['item_set'] = item_set(out / 'item_set.sf2')
    # the points of a contest: carterOneNumbers of localization.xml, size 100 of a line of 169 (0x4a406d44)
    record['points_numbers'] = write_font(out / 'points_numbers.sf2', ART / 'fonts/CarterOne_numbers_220.fnt', 100 / 169 * SCALE)
    record['shop'] = shop(out / 'shop.sf2')
    record['enchantments'] = enchantments(out / 'enchantments.sf2')
    for label in labels(tuple(f'ZONE_{z}' for z in zones))[1:]:
        record[f'shop_items_{label[5:]}'] = zone_items(out, label[5:])
    record['profile'] = profile(out / 'profile.sf2')
    record['achievements'] = achievements(out / 'achievements.sf2')
    a = Atlas()
    a.add('loadingGame', png('textures/logos/loadingGame.png'))
    a.add('logo', png('textures/logo.png'))
    record['logo'] = a.write(out / 'logo.sf2')
    for name in sorted(faces):
        record[f'face/{name}'] = face(out / f'face/{name}.sf2', name)
    stages = D.load_xml(TABLES / 'stages.xml')
    for z in stages.iter('Zone'):
        if z.get('FileName') and int(z.get('FileName')) in zones:
            record[f'zone{z.get("FileName")}'] = zone(out / f'zone{z.get("FileName")}.sf2', z.get('FileName'), [b for b in z if b.tag == 'Battle'])
    # size / lineHeight * Scale of localization.xml: the sizes 65 (texts) and 95 (titles) get about two texels for a pixel.
    # All 7 Latin languages share eng/sakkal (supplemented with missing Latin accents like æ/ë/ï/œ from NotoSans-Regular.ttf).
    all_words = {lang: words(lang) for lang in ALL_LANGUAGES}
    latin_extra = {ord(ch) for l in LATIN_LANGUAGES for text in all_words[l].values() for ch in text if ord(ch) >= 32 and ord(ch) < 0x400}
    for l in LATIN_LANGUAGES:
        latin_extra |= port_string_chars(l)
    rus_extra = {ord(ch) for text in all_words['rus'].values() for ch in text if ord(ch) >= 32 and ord(ch) < 0x2100} | port_string_chars('rus')
    for language, source, factor, extra in (
            ('eng', 'eng/sakkal', 1 / 107, latin_extra),
            ('rus', 'rus/optima', 0.67 / 94, rus_extra)):
        for kind, size in (('text', 70), ('title', 110)):
            record[f'{language}_{kind}'] = write_font(out / f'{language}_{kind}.sf2', ART / f'fonts/{source}.fnt', size * factor * SCALE, extra_codes=extra)
        for kind, sizes in CUTS.items():
            for size in sizes:
                record[f'{language}_{kind}_{size}'] = write_cut(out / f'{language}_{kind}_{size}.sf2', ART / f'fonts/{source}.fnt', factor, size, extra_codes=extra)
    # CJK and Korean: multi-sheet 1024x1024 GPU_A4 (512 KB/sheet: 2 sheets = 1 MB for jpn/kor, 3 sheets = 1.5 MB for chn/chn_tr) for crisp 34-42px glyphs.
    for language in CJK_LANGUAGES:
        chars = {ord(ch) for text in all_words[language].values() for ch in text if ord(ch) >= 32} | port_string_chars(language)
        max_s = 2 if language in ('jpn', 'kor') else 3
        record[f'{language}_text'] = write_ttf_font(out / f'{language}_text.sf2', NOTO_CJK, chars, max_sheets=max_s)
    for language in ALL_LANGUAGES:
        D.write_words(out / f'{language}_words.sf2', all_words[language])
    # the number of a new level: carterOneLevel of localization.xml, Scale 2.0, text 65
    record['level_numbers'] = write_font(out / 'level_numbers.sf2', ART / 'fonts/CarterOne_num_240.fnt', 65 * 2 / 185 * SCALE)
    return record


if __name__ == '__main__':
    import json
    import sys
    print(json.dumps(prepare(sys.argv[1], ('character_may_1', 'boss_lynx')), indent=1))
