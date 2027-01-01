#!/usr/bin/env python3
"""3DS HOME Menu appearance & CIA packaging for Shadow Fight 2 1.9.38 port.

Generates from original game art/sound (NEVER stored in repository):
  - Crisp 48x48 and 24x24 HOME Menu icon PNGs
  - Localized SMDH metadata (all 12 3DS HOME Menu languages)
  - Multi-layer 3D CGFX banner (background depth + fighter silhouette + front logo) + short gong audio
  - .bnr (CBMD) and .cia via official bannertool (v1.2.3) and makerom (v0.19.0)
"""
import io
import math
import os
import re
import struct
import subprocess
import wave
from pathlib import Path

from PIL import Image, ImageDraw, ImageEnhance, ImageFilter

TITLE_ID = '000400000F5F2000'
UNIQUE_ID = '0xF5F20'
PRODUCT_CODE = 'CTR-P-SF2P'
APP_VERSION = (1, 0, 0)  # v1.0 public release

# All 12 languages supported by Nintendo 3DS HOME Menu SMDH.
# Keep title clean ("Shadow Fight 2") on every language slot so HOME Menu & suspended banner show no extra clutter.
SMDH_META = {
    lang: ('Shadow Fight 2', 'Shadow Fight 2', 'Nekki')
    for lang in ('default', 'jp', 'en', 'fr', 'de', 'it', 'es', 'sc', 'ko', 'nl', 'pt', 'ru', 'tc')
}

SMDH_FLAGS = {
    'jp': ('-js', '-jl', '-jp'),
    'en': ('-es', '-el', '-ep'),
    'fr': ('-fs', '-fl', '-fp'),
    'de': ('-gs', '-gl', '-gp'),
    'it': ('-is', '-il', '-ip'),
    'es': ('-ss', '-sl', '-sp'),
    'sc': ('-scs', '-scl', '-scp'),
    'ko': ('-ks', '-kl', '-kp'),
    'nl': ('-ds', '-dl', '-dp'),
    'pt': ('-ps', '-pl', '-pp'),
    'ru': ('-rs', '-rl', '-rp'),
    'tc': ('-tcs', '-tcl', '-tcp'),
}


def _find_art(assets_root, rel):
    p = Path(assets_root) / 'assets/768' / rel
    if p.exists():
        return p
    p2 = Path(assets_root) / 'unpacked/files/assets/768' / rel
    if p2.exists():
        return p2
    raise FileNotFoundError(f'Missing original art: {rel} under {assets_root}')


def _find_sound(assets_root, name):
    for rel in (f'assets/sounds/{name}', f'unpacked/files/assets/sounds/{name}'):
        p = Path(assets_root) / rel
        if p.exists():
            return p
    raise FileNotFoundError(f'Missing original sound: {name} under {assets_root}')


def make_icon(assets_root, out_png, out_small_png=None):
    """Build a crisp 48x48 (and optional 24x24 preview) icon: warm parchment + dark Shadow warrior silhouette + crimson '2' seal."""
    # Warm parchment backdrop from original Roll_MAP.jpg (or startLoading.jpg edge)
    bg_src = Image.open(_find_art(assets_root, 'textures/scrolls/common/Roll_MAP.jpg')).convert('RGBA')
    logo = Image.open(_find_art(assets_root, 'textures/logo.png')).convert('RGBA')

    S = 192
    cw, ch = bg_src.size
    side = min(cw, ch)
    crop = bg_src.crop(((cw - side) // 2, (ch - side) // 2, (cw + side) // 2, (ch + side) // 2)).resize((S, S), Image.LANCZOS)
    crop = ImageEnhance.Brightness(crop).enhance(1.12)
    crop = ImageEnhance.Contrast(crop).enhance(1.15)

    # Subtle warm vignette around edges
    vig = Image.new('RGBA', (S, S), (0, 0, 0, 0))
    vd = ImageDraw.Draw(vig)
    for r in range(0, 26, 2):
        alpha = int(110 * (1.0 - r / 26.0))
        vd.rectangle([r, r, S - 1 - r, S - 1 - r], outline=(35, 18, 8, alpha), width=2)
    crop.alpha_composite(vig)

    # Extract Shadow warrior silhouette (left, stopping before the 'S' stem) and '2' stamp (right)
    alpha_l = logo.getchannel('A')
    c_sums = [sum(alpha_l.getpixel((x, y)) for y in range(logo.height)) for x in range(210, 260)]
    sil_end = 210 + min(range(len(c_sums)), key=lambda i: c_sums[i])
    sil = logo.crop((0, 0, sil_end, logo.height))
    sb = sil.getbbox()
    if sb:
        sil = sil.crop(sb)
    seal = logo.crop((678, 0, logo.width, logo.height))
    rb = seal.getbbox()
    if rb:
        seal = seal.crop(rb)

    # Recolor silhouette to crisp charcoal ink, and '2' stamp to iconic crimson seal
    sil_ink = Image.new('RGBA', sil.size, (18, 12, 10, 255))
    sil_ink.putalpha(sil.getchannel('A'))
    seal_red = Image.new('RGBA', seal.size, (200, 26, 22, 255))
    seal_red.putalpha(seal.getchannel('A'))

    sil_h = int(S * 0.76)
    sil_w = max(1, round(sil_ink.width * sil_h / sil_ink.height))
    sil_r = sil_ink.resize((sil_w, sil_h), Image.LANCZOS)

    seal_h = int(S * 0.42)
    seal_w = max(1, round(seal_red.width * seal_h / seal_red.height))
    seal_r = seal_red.resize((seal_w, seal_h), Image.LANCZOS)

    canvas = crop.copy()
    canvas.alpha_composite(sil_r, (8, (S - sil_h) // 2 + 4))
    # Subtle parchment halo behind the red '2' so the silhouette foot never muddies the numeral
    sx, sy = S - seal_w - 12, S - seal_h - 12
    halo = Image.new('RGBA', (seal_w + 10, seal_h + 10), (226, 188, 128, 220))
    canvas.alpha_composite(halo, (sx - 5, sy - 5))
    canvas.alpha_composite(seal_r, (sx, sy))

    # Clean dark ink border with thin inner gold rule
    fd = ImageDraw.Draw(canvas)
    fd.rectangle([0, 0, S - 1, S - 1], outline=(28, 16, 10, 255), width=8)
    fd.rectangle([8, 8, S - 9, S - 9], outline=(180, 128, 56, 200), width=3)

    icon48 = canvas.resize((48, 48), Image.LANCZOS).convert('RGB')
    icon48 = ImageEnhance.Sharpness(icon48).enhance(1.3)
    Path(out_png).parent.mkdir(parents=True, exist_ok=True)
    icon48.save(out_png)
    if out_small_png:
        icon24 = canvas.resize((24, 24), Image.LANCZOS).convert('RGB')
        icon24 = ImageEnhance.Sharpness(icon24).enhance(1.35)
        icon24.save(out_small_png)
    return Path(out_png)


def make_banner_audio(assets_root, out_wav):
    """Clean, melodic iconic SF2 Japanese koto victory chime (~1.90s) from original win.wav (22050 Hz STEREO 16-bit PCM).
    3DS HOME Menu CBMD/BCWAV requires 2-channel stereo <= 3.0s; mono CWAV causes high-pitched beeping/chirping on real hardware.
    Pads frame count to a multiple of 16 so both channels and DATA/CWAV blocks are strictly 32-byte aligned for DSP DMA.
    """
    src = _find_sound(assets_root, 'win.wav')
    with wave.open(str(src), 'rb') as wf:
        ch = wf.getnchannels()
        sw = wf.getsampwidth()
        rate = wf.getframerate()
        n = wf.getnframes()
        raw = wf.readframes(n)
    if sw != 2:
        raise ValueError(f'Unexpected sample width {sw} in win.wav')
    samples = list(struct.unpack(f'<{n * ch}h', raw))
    if ch > 1:
        samples = samples[::ch]
    # Trim leading near-silence so the koto chord starts immediately on HOME Menu hover
    onset = 0
    while onset < min(len(samples), int(rate * 0.25)) and abs(samples[onset]) < 96:
        onset += 1
    samples = samples[onset:]
    max_frames = min(len(samples), int(rate * 1.90))
    # Align frame count to a multiple of 16 -> channel 1 sample offset (ch0_bytes = frames * 2) is 32-byte aligned!
    max_frames = max(16, (max_frames // 16) * 16)
    samples = samples[:max_frames]
    mean = sum(samples) / max(1, len(samples))
    samples = [s - mean for s in samples]
    peak = max((abs(x) for x in samples), default=1.0)
    gain = min(1.0, 24500.0 / max(1.0, peak))
    fade_in = max(1, int(rate * 0.003))
    fade_len = int(rate * 0.50)
    start_fade = max(0, len(samples) - fade_len)
    stereo = []
    for i, s in enumerate(samples):
        v = s * gain
        if i < fade_in:
            v *= i / fade_in
        if i >= start_fade:
            t = 1.0 - (i - start_fade) / max(1, fade_len)
            v *= t * t
        iv = max(-32767, min(32767, int(round(v))))
        stereo.append(iv)
        stereo.append(iv)
    Path(out_wav).parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(out_wav), 'wb') as out:
        out.setnchannels(2)
        out.setsampwidth(2)
        out.setframerate(rate)
        out.writeframes(struct.pack(f'<{len(stereo)}h', *stereo))
    return Path(out_wav)


def _rgba4444_tiles(img):
    """PICA200 RGBA4444 Morton-swizzled tiles matching bannertool image_data_to_tiles."""
    img = img.convert('RGBA')
    w, h = img.size
    pix = img.tobytes()
    out = bytearray(w * h * 2)
    for y in range(h):
        ty = y >> 3
        ly = y & 7
        row_off = y * w * 4
        for x in range(w):
            tx = x >> 3
            lx = x & 7
            tile_idx = ((ty * (w >> 3) + tx) << 6) + (
                (lx & 1) | ((ly & 1) << 1) | ((lx & 2) << 1) | ((ly & 2) << 2) | ((lx & 4) << 2) | ((ly & 4) << 3)
            )
            p = row_off + x * 4
            r, g, b, a = pix[p], pix[p + 1], pix[p + 2], pix[p + 3]
            c = ((r & 0xF0) << 8) | ((g & 0xF0) << 4) | (b & 0xF0) | (a >> 4)
            struct.pack_into('<H', out, tile_idx * 2, c)
    return bytes(out)


def _load_base_cgfx_template(bannertool_header_path):
    text = Path(bannertool_header_path).read_text()
    m = re.search(r'BANNER_CGFX_HEADER\s*\[.*?\]\s*=\s*\{(.*?)\};', text, re.S)
    if not m:
        raise ValueError('BANNER_CGFX_HEADER not found')
    return bytearray(int(h, 16) for h in re.findall(r'0x([0-9a-fA-F]{2})', m.group(1)))


def _clean_title_crop(logo, is_jp=False):
    """Extract ONLY the 'SHADOW FIGHT' lettering and the '2' seal (no silhouette, no clipped edges)."""
    lw, lh = logo.size
    alpha = logo.getchannel('A')
    # 1. Split off left fighter silhouette cleanly
    lo_s, hi_s = (int(lw * 0.30), int(lw * 0.44)) if is_jp else (int(lw * 0.27), int(lw * 0.35))
    col_sums = [sum(alpha.getpixel((x, y)) for y in range(lh)) for x in range(lo_s, hi_s)]
    split_sil = lo_s + min(range(len(col_sums)), key=lambda i: col_sums[i])

    # 2. Split 'SHADOW FIGHT' from the '2' seal
    lo_2, hi_2 = (int(lw * 0.62), int(lw * 0.72)) if is_jp else (int(lw * 0.76), int(lw * 0.84))
    col_sums2 = [sum(alpha.getpixel((x, y)) for y in range(lh)) for x in range(lo_2, hi_2)]
    split_two = lo_2 + min(range(len(col_sums2)), key=lambda i: col_sums2[i])

    title = logo.crop((split_sil, 0, split_two, lh)).copy()
    # Remove tiny leftover foot tip of silhouette in bottom-left corner of EN logo.png (y > 85%, x < 9%)
    if not is_jp:
        tw, th = title.size
        px = title.load()
        for y in range(int(th * 0.80), th):
            for x in range(0, int(tw * 0.08)):
                px[x, y] = (0, 0, 0, 0)
    two = logo.crop((split_two, 0, lw, lh)).copy()
    return title, two


def _stylize_title_ink(im):
    """Crisp ink-black brush lettering (faithful to official SF2 stacked logo) with subtle ivory rim + soft drop shadow."""
    w, h = im.size
    a = im.getchannel('A').point(lambda v: 0 if v < 36 else v)
    ink = Image.new('RGBA', (w, h), (0, 0, 0, 0))
    ipx = ink.load()
    apx = a.load()
    for y in range(h):
        t = y / max(1, h - 1)
        v = int(28 - 14 * t)
        for x in range(w):
            av = apx[x, y]
            if av:
                ipx[x, y] = (v, max(0, v - 4), max(0, v - 6), av)
    pad = 5
    out = Image.new('RGBA', (w + pad * 2, h + pad * 2), (0, 0, 0, 0))
    padded_a = Image.new('L', out.size, 0)
    padded_a.paste(a, (pad, pad))
    # Subtle soft drop shadow baked right behind lettering (no separate shadow quad that can drift in perspective)
    sh_a = padded_a.filter(ImageFilter.GaussianBlur(2.0))
    sh = Image.new('RGBA', out.size, (8, 6, 4, 0))
    sh.putalpha(sh_a.point(lambda v: min(110, int(v * 0.42))))
    out.alpha_composite(sh, (1, 2))
    # Subtle warm-ivory rim (~1.5px) so ink-black text stays razor-sharp on dark themes too
    ring = padded_a.filter(ImageFilter.MaxFilter(3)).filter(ImageFilter.GaussianBlur(0.7))
    rim = Image.new('RGBA', out.size, (250, 244, 232, 0))
    rim.putalpha(ring.point(lambda v: min(210, int(v * 0.85))))
    out.alpha_composite(rim, (0, 0))
    out.alpha_composite(ink, (pad, pad))
    return out


def _stylize_seal_crimson(im):
    """Iconic Shadow Fight 2 vermilion-crimson ink stamp with crisp white '2' cut-out + subtle baked shadow."""
    w, h = im.size
    a = im.getchannel('A')
    grad = Image.new('RGBA', (w, h), (0, 0, 0, 0))
    gpx = grad.load()
    apx = a.load()
    for y in range(h):
        t = y / max(1, h - 1)
        r = int(230 - 30 * t)
        g = int(52 - 18 * t)
        b = int(42 - 14 * t)
        for x in range(w):
            av = apx[x, y]
            if av:
                gpx[x, y] = (r, g, b, av)
    pad = 5
    out = Image.new('RGBA', (w + pad * 2, h + pad * 2), (0, 0, 0, 0))
    padded_a = Image.new('L', out.size, 0)
    padded_a.paste(a, (pad, pad))
    solid_a = padded_a.point(lambda v: 255 if v >= 64 else 0)
    bb = solid_a.getbbox()
    if bb:
        inset = Image.new('RGBA', out.size, (0, 0, 0, 0))
        ImageDraw.Draw(inset).rounded_rectangle(
            [bb[0] + 3, bb[1] + 3, bb[2] - 3, bb[3] - 3],
            radius=4,
            fill=(255, 255, 255, 252),
        )
        sh_a = solid_a.filter(ImageFilter.GaussianBlur(2.0))
        sh = Image.new('RGBA', out.size, (8, 6, 4, 0))
        sh.putalpha(sh_a.point(lambda v: min(115, int(v * 0.45))))
        ring = solid_a.filter(ImageFilter.MaxFilter(3)).filter(ImageFilter.GaussianBlur(0.6))
        rim = Image.new('RGBA', out.size, (250, 244, 232, 0))
        rim.putalpha(ring.point(lambda v: min(175, int(v * 0.70))))
        res = Image.new('RGBA', out.size, (0, 0, 0, 0))
        res.alpha_composite(sh, (1, 2))
        res.alpha_composite(rim, (0, 0))
        res.alpha_composite(inset, (0, 0))
        res.alpha_composite(grad, (pad, pad))
        return res
    out.alpha_composite(grad, (pad, pad))
    return out


def make_banner_3d_cgfx(assets_root, out_cgfx, bannertool_header_path, logo_name='logo', preview_png=None):
    """Build a lightweight, hardware-safe 256x128 RGBA4444 (64 KiB native bannertool format!) 2-layer 3D CGFX banner:
      - Keeps official BANNER_CGFX_HEADER TXOB dimensions (256x128, 65,536 B) untouched and 128-byte aligned (0x1600),
        avoiding Old 3DS HOME Menu banner heap freezes.
      - Stacked classic SF2 logo layout (Photo 3):
          0. Ink-black 'SHADOW FIGHT' lettering (Z = +0.4) with baked soft shadow & light rim
          1. Crimson '2' stamp (Z = +2.4) tucked tightly right beneath FIGHT — comfortable 2.0-unit 3D pop!
    """
    logo = Image.open(_find_art(assets_root, f'textures/{logo_name}.png')).convert('RGBA')
    is_jp = (logo_name == 'logoJapan')
    raw_title, raw_two = _clean_title_crop(logo, is_jp=is_jp)

    tbb = raw_title.getchannel('A').point(lambda v: 255 if v >= 32 else 0).getbbox()
    wbb = raw_two.getchannel('A').point(lambda v: 255 if v >= 32 else 0).getbbox()
    raw_title = raw_title.crop(tbb)
    raw_two = raw_two.crop(wbb)

    # Pack cleanly into official native 256x128 RGBA4444 atlas:
    #   Left  [2..166, 2..126] : SHADOW FIGHT (up to 164x124)
    #   Right [170..254, 2..126]: crimson '2' stamp (up to 84x124)
    t_sc = min(152.0 / raw_title.width, 110.0 / raw_title.height)
    title_fg = _stylize_title_ink(raw_title.resize(
        (max(1, round(raw_title.width * t_sc)), max(1, round(raw_title.height * t_sc))), Image.LANCZOS
    ))
    w_sc = min(72.0 / raw_two.width, 110.0 / raw_two.height)
    two_fg = _stylize_seal_crimson(raw_two.resize(
        (max(1, round(raw_two.width * w_sc)), max(1, round(raw_two.height * w_sc))), Image.LANCZOS
    ))

    atlas = Image.new('RGBA', (256, 128), (0, 0, 0, 0))

    def place_in(img, box):
        bx0, by0, bx1, by1 = box
        px = bx0 + (bx1 - bx0 - img.width) // 2
        py = by0 + (by1 - by0 - img.height) // 2
        atlas.alpha_composite(img, (px, py))
        x0 = max(bx0, px - 1)
        x1 = min(bx1, px + img.width + 1)
        y0 = max(by0, py - 1)
        y1 = min(by1, py + img.height + 1)
        return x0 / 256.0, 1.0 - y1 / 128.0, x1 / 256.0, 1.0 - y0 / 128.0, (x1 - x0), (y1 - y0)

    tu0, tv0, tu1, tv1, tuw, tuh = place_in(title_fg, (2, 2, 166, 126))
    wu0, wv0, wu1, wv1, wuw, wuh = place_in(two_fg, (170, 2, 254, 126))

    # World-space stacked layout inside 3DS HOME Menu safe window X in [-13, +13], Y in [-7.5, +5.5] (center Y = -1.0):
    title_h = 8.1 if not is_jp else 7.4
    title_w = title_h * (tuw / max(1, tuh))
    two_h = 5.4 if not is_jp else 5.0
    two_w = two_h * (wuw / max(1, wuh))

    ty1 = 5.35
    ty0 = ty1 - title_h
    tx0, tx1 = -title_w * 0.5, title_w * 0.5

    wy1 = ty0 + (1.45 if not is_jp else 0.70)
    wy0 = wy1 - two_h
    wx_center = 0.55 if not is_jp else 0.0
    wx0, wx1 = wx_center - two_w * 0.5, wx_center + two_w * 0.5

    # 2 clean painter-ordered quads (back to front) with comfortable 2.0-unit stereo depth (+0.4 -> +2.4):
    quads = [
        (tx0, ty0, tx1, ty1, +0.4, tu0, tv0, tu1, tv1),
        (wx0, wy0, wx1, wy1, +2.4, wu0, wv0, wu1, wv1),
    ]

    if preview_png:
        pw, ph = 400, 240
        prev = Image.new('RGBA', (pw * 2, ph), (225, 218, 202, 255))
        d = ImageDraw.Draw(prev)
        for gy in range(0, ph, 16):
            for gx in range(0, pw, 16):
                if (gx // 16 + gy // 16) % 2:
                    d.rectangle([gx, gy, gx + 15, gy + 15], fill=(210, 202, 184, 255))
        d.rectangle([pw, 0, pw * 2, ph], fill=(22, 22, 28, 255))

        def w2p(wx, wy, xoff):
            px = xoff + int(round(pw * 0.5 + wx * (pw / 28.0)))
            py = int(round(ph * 0.5 - (wy + 1.0) * (ph / 15.0)))
            return px, py

        for xoff in (0, pw):
            for qx0, qy0, qx1, qy1, qz, u0, v0, u1, v1 in quads:
                crop = atlas.crop((
                    int(round(u0 * 256)), int(round((1.0 - v1) * 128)),
                    int(round(u1 * 256)), int(round((1.0 - v0) * 128)),
                ))
                p0x, p1y = w2p(qx0, qy1, xoff)
                p1x, p0y = w2p(qx1, qy0, xoff)
                rw, rh = max(1, p1x - p0x), max(1, p0y - p1y)
                prev.alpha_composite(crop.resize((rw, rh), Image.LANCZOS), (p0x, p1y))
        Path(preview_png).parent.mkdir(parents=True, exist_ok=True)
        prev.save(preview_png)

    # Patch official bannertool CGFX template cleanly to 2 quads (8 vertices, 12 indices) with NATIVE 256x128 RGBA4444
    # texture (65,536 B untouched TXOB size) and strict 16-byte vertex + 128-byte (0x80) texture alignment!
    hdr = _load_base_cgfx_template(bannertool_header_path)
    assert hdr[:4] == b'CGFX' and hdr[0x14f8:0x14fc] == b'IMAG'

    indices = bytearray()
    verts = bytearray()
    for qi, (qx0, qy0, qx1, qy1, qz, u0, v0, u1, v1) in enumerate(quads):
        b = qi * 4
        indices.extend([b, b + 1, b + 2, b + 1, b + 3, b + 2])
        verts += struct.pack('<5f', qx0, qy0, qz, u0, v0)
        verts += struct.pack('<5f', qx1, qy0, qz, u1, v0)
        verts += struct.pack('<5f', qx0, qy1, qz, u0, v1)
        verts += struct.pack('<5f', qx1, qy1, qz, u1, v1)

    while len(indices) % 16:
        indices.append(0)
    idx_off = 0x1500
    vtx_off = idx_off + len(indices)                 # 0x1510 (16-byte aligned)
    tex_off = (vtx_off + len(verts) + 0x7F) & ~0x7F  # 0x1600 (128-byte aligned, matching official 0x1580)
    tex_bytes = _rgba4444_tiles(atlas)               # 256 * 128 * 2 = 65536 bytes (exact native TXOB size!)
    assert len(tex_bytes) == 0x10000

    cgfx = bytearray(hdr[:0x1500])
    cgfx += indices
    cgfx += verts
    cgfx += bytes(tex_off - len(cgfx))
    cgfx += tex_bytes

    # Update only exact structural fields (TXOB width/height/size remain untouched native 256x128 / 0x10000!)
    struct.pack_into('<I', cgfx, 0x000c, len(cgfx))                # total file size (0x11600 = 71,168 B)
    struct.pack_into('<I', cgfx, 0x0e10, len(quads) * 6)           # index count (12)
    struct.pack_into('<I', cgfx, 0x0e14, idx_off - 0x0e14)         # rel offset to indices (0x1500)
    struct.pack_into('<I', cgfx, 0x0e48, len(verts))               # vertex buffer bytes (160)
    struct.pack_into('<I', cgfx, 0x0e4c, vtx_off - 0x0e4c)         # rel offset to vertices (0x1510)
    struct.pack_into('<f', cgfx, 0x0d4c + 0x7c, 16.0)              # AABB half-X
    struct.pack_into('<f', cgfx, 0x0d4c + 0x80, 10.0)              # AABB half-Y
    struct.pack_into('<f', cgfx, 0x0d4c + 0x84, 4.0)               # AABB half-Z
    struct.pack_into('<I', cgfx, 0x1054, tex_off - 0x1054)         # rel offset to 128-byte-aligned texture (0x1600)
    struct.pack_into('<I', cgfx, 0x14fc, len(cgfx) - 0x14f8)       # IMAG section size

    Path(out_cgfx).parent.mkdir(parents=True, exist_ok=True)
    Path(out_cgfx).write_bytes(cgfx)
    return Path(out_cgfx)


SMDH_SLOT_ORDER = ('jp', 'en', 'fr', 'de', 'it', 'es', 'sc', 'ko', 'nl', 'pt', 'ru', 'tc', 'default', 'default', 'default', 'default')


def _rgb565_tiles(img):
    """PICA200 RGB565 Morton-swizzled tiles matching 3DS SMDH icon format (exact match to bannertool)."""
    img = img.convert('RGB')
    w, h = img.size
    pix = img.tobytes()
    out = bytearray(w * h * 2)
    for y in range(h):
        ty, ly = y >> 3, y & 7
        for x in range(w):
            tx, lx = x >> 3, x & 7
            idx = ((ty * (w >> 3) + tx) << 6) + (
                (lx & 1) | ((ly & 1) << 1) | ((lx & 2) << 1) | ((ly & 2) << 2) | ((lx & 4) << 2) | ((ly & 4) << 3)
            )
            p = (y * w + x) * 3
            c = ((pix[p] >> 3) << 11) | ((pix[p + 1] >> 2) << 5) | (pix[p + 2] >> 3)
            struct.pack_into('<H', out, idx * 2, c)
    return bytes(out)


def _utf16_field(text, byte_len):
    raw = text.encode('utf-16le')
    max_bytes = byte_len - 2  # keep at least one UTF-16 NUL terminator
    if len(raw) > max_bytes:
        raw = raw[:max_bytes]
    return raw.ljust(byte_len, b'\x00')


def make_smdh(bannertool, icon_png, out_smdh, small_icon_png=None):
    """Create localized 14,016-byte SMDH with all 12 3DS HOME Menu languages in pure Python.

    Pure-Python UTF-16LE + RGB565 Morton tiling avoids Windows ANSI/CP1251 argv corruption in MinGW bannertool.exe
    while producing byte-exact header, 16 localized title slots, settings, and 48x48/24x24 icons on every OS/locale.
    """
    del bannertool  # kept in signature for caller compatibility
    buf = bytearray(b'SMDH\x00\x00\x00\x00')
    for lang in SMDH_SLOT_ORDER:
        s, l, p = SMDH_META[lang]
        buf += _utf16_field(s, 128) + _utf16_field(l, 256) + _utf16_field(p, 128)
    # ApplicationSettings (0x30 bytes) + 8 reserved bytes:
    # ratings[16]=0, region_lock=0x7fffffff (regionfree), matchmaker[12]=0,
    # flags=0x00000105 (visible | allow3d | recordusage), eula/banner/cec/reserved=0
    buf += bytes(16) + struct.pack('<I', 0x7FFFFFFF) + bytes(12) + struct.pack('<I', 0x00000105) + bytes(20)
    assert len(buf) == 0x2040

    icon_p = Path(icon_png)
    im48 = Image.open(icon_p).convert('RGB')
    if im48.size != (48, 48):
        im48 = im48.resize((48, 48), Image.LANCZOS)
    if small_icon_png and Path(small_icon_png).is_file():
        im24 = Image.open(small_icon_png).convert('RGB')
    elif (icon_p.parent / 'icon24.png').is_file():
        im24 = Image.open(icon_p.parent / 'icon24.png').convert('RGB')
    else:
        im24 = im48.resize((24, 24), Image.LANCZOS)
    if im24.size != (24, 24):
        im24 = im24.resize((24, 24), Image.LANCZOS)

    buf += _rgb565_tiles(im24)
    buf += _rgb565_tiles(im48)
    assert len(buf) == 0x36C0
    Path(out_smdh).parent.mkdir(parents=True, exist_ok=True)
    Path(out_smdh).write_bytes(buf)
    return Path(out_smdh)


def _align_cbmd(raw):
    """Ensure every secondary CGFX chunk is 16-byte aligned and CWAV starts on a 64-byte (32-byte DSP DMA) boundary."""
    assert raw[:4] == b'CBMD' and len(raw) >= 0x88
    offs = list(struct.unpack_from('<14I', raw, 8))
    cwav_off = struct.unpack_from('<I', raw, 0x84)[0]
    active = [(i, o) for i, o in enumerate(offs) if o]
    active.sort(key=lambda x: x[1])
    bounds = [o for _, o in active] + ([cwav_off] if cwav_off else [len(raw)])
    chunks = {}
    for idx, (slot, start) in enumerate(active):
        chunks[slot] = raw[start:bounds[idx + 1]]
    cwav = raw[cwav_off:] if cwav_off else b''

    out = bytearray(0x88)
    out[0:4] = b'CBMD'
    new_offs = [0] * 14
    for slot, _ in active:
        if slot != active[0][0]:
            while len(out) % 0x10:
                out.append(0)
        new_offs[slot] = len(out)
        out += chunks[slot]
    new_cwav_off = 0
    if cwav:
        while len(out) % 0x40:
            out.append(0)
        new_cwav_off = len(out)
        out += cwav
    struct.pack_into('<14I', out, 8, *new_offs)
    struct.pack_into('<I', out, 0x84, new_cwav_off)
    return bytes(out)


def make_banner(bannertool, assets_root, out_bnr, work_dir, bannertool_header_path):
    """Build .bnr with 3D CGFX (localized for JP/default) + short gong audio (relative paths for Windows non-ASCII safety)."""
    work = Path(work_dir).resolve()
    work.mkdir(parents=True, exist_ok=True)
    make_banner_3d_cgfx(assets_root, work / 'banner_default.cgfx', bannertool_header_path, 'logo', work / 'banner_preview.png')
    make_banner_3d_cgfx(assets_root, work / 'banner_jp.cgfx', bannertool_header_path, 'logoJapan', work / 'banner_preview_jp.png')
    make_banner_audio(assets_root, work / 'banner_gong.wav')
    local_bnr = work / 'out.bnr'
    cmd = [
        str(Path(bannertool).resolve()), 'makebanner',
        '-ci', 'banner_default.cgfx',
        '-jjci', 'banner_jp.cgfx',
        '-a', 'banner_gong.wav',
        '-o', 'out.bnr',
    ]
    subprocess.run(cmd, cwd=work, check=True)
    aligned = _align_cbmd(local_bnr.read_bytes())
    Path(out_bnr).parent.mkdir(parents=True, exist_ok=True)
    Path(out_bnr).write_bytes(aligned)
    return Path(out_bnr)


def write_rsf(out_rsf, romfs_dir=None):
    """Write makerom RSF for Shadow Fight 2 3DS (Old + New 3DS, shared SDMC save sdmc:/3ds/sf2/save.sf2)."""
    romfs_posix = str(Path(romfs_dir).resolve()).replace('\\', '/') if romfs_dir else ''
    romfs_section = f'\nRomFs:\n  RootPath: "{romfs_posix}"\n' if romfs_dir else ''
    rsf = f'''BasicInfo:
  Title                   : "Shadow Fight 2"
  CompanyCode             : "00"
  ProductCode             : "{PRODUCT_CODE}"
  ContentType             : Application
  Logo                    : Homebrew

TitleInfo:
  UniqueId                : {UNIQUE_ID}
  Category                : Application

Option:
  UseOnSD                 : true
  EnableCompress          : true
  FreeProductCode         : true
  EnableCrypt             : false
  MediaFootPadding        : true

AccessControlInfo:
  IdealProcessor                : 0
  AffinityMask                  : 1
  Priority                      : 16
  MaxCpu                        : 0x9E
  CoreVersion                   : 2
  DescVersion                   : 2
  ReleaseKernelMajor            : "02"
  ReleaseKernelMinor            : "33"
  UseExtSaveData                : false
  FileSystemAccess:
    - DirectSdmc
  IoAccessControl:
    - FsMountNand
  MemoryType                    : Application
  SystemMode                    : 64MB
  SystemModeExt                 : 124MB
  CpuSpeed                      : 268MHz
  EnableL2Cache                 : false
  CanAccessCore2                : true
  HandleTableSize               : 0x200
  DisableDebug                  : false
  EnableForceDebug              : false
  CanWriteSharedPage            : true
  CanUsePrivilegedPriority      : false
  CanUseNonAlphabetAndNumber    : true
  PermitMainFunctionArgument    : true
  CanShareDeviceMemory          : true
  RunnableOnSleep               : false
  SpecialMemoryArrange          : true
  IORegisterMapping:
    - 1ff00000-1ff7ffff
  MemoryMapping:
    - 1f000000-1f5fffff:r
  SystemCallAccess:
    ControlMemory          : 1
    QueryMemory            : 2
    ExitProcess            : 3
    GetProcessAffinityMask : 4
    SetProcessAffinityMask : 5
    GetProcessIdealProcessor : 6
    SetProcessIdealProcessor : 7
    CreateThread           : 8
    ExitThread             : 9
    SleepThread            : 10
    GetThreadPriority      : 11
    SetThreadPriority      : 12
    GetThreadAffinityMask  : 13
    SetThreadAffinityMask  : 14
    GetThreadIdealProcessor : 15
    SetThreadIdealProcessor : 16
    GetCurrentProcessorNumber : 17
    Run                    : 18
    CreateMutex            : 19
    ReleaseMutex           : 20
    CreateSemaphore        : 21
    ReleaseSemaphore       : 22
    CreateEvent            : 23
    SignalEvent            : 24
    ClearEvent             : 25
    CreateTimer            : 26
    SetTimer               : 27
    CancelTimer            : 28
    ClearTimer             : 29
    CreateMemoryBlock      : 30
    MapMemoryBlock         : 31
    UnmapMemoryBlock       : 32
    CreateAddressArbiter   : 33
    ArbitrateAddress       : 34
    CloseHandle            : 35
    WaitSynchronization1   : 36
    WaitSynchronizationN   : 37
    SignalAndWait          : 38
    DuplicateHandle        : 39
    GetSystemTick          : 40
    GetHandleInfo          : 41
    GetSystemInfo          : 42
    GetProcessInfo         : 43
    GetThreadInfo          : 44
    ConnectToPort          : 45
    SendSyncRequest1       : 46
    SendSyncRequest2       : 47
    SendSyncRequest3       : 48
    SendSyncRequest4       : 49
    SendSyncRequest        : 50
    OpenProcess            : 51
    OpenThread             : 52
    GetProcessId           : 53
    GetProcessIdOfThread   : 54
    GetThreadId            : 55
    GetResourceLimit       : 56
    GetResourceLimitLimitValues : 57
    GetResourceLimitCurrentValues : 58
    GetThreadContext       : 59
    Break                  : 60
    OutputDebugString      : 61
    ControlPerformanceCounter : 62
  ServiceAccessControl:
    - APT:U
    - ac:u
    - am:net
    - cfg:u
    - csnd:SND
    - dsp::DSP
    - fs:USER
    - gsp::Gpu
    - hid:USER
    - ndm:u
    - ptm:u
    - ir:USER
    - ir:rst

SystemControlInfo:
  SaveDataSize: 0K
  RemasterVersion: 0
  StackSize: 0x40000
  JumpId: 0x{TITLE_ID}L
{romfs_section}'''
    Path(out_rsf).write_text(rsf)
    return Path(out_rsf)


def build_cia(makerom, elf_path, smdh_path, bnr_path, out_cia, work_dir, romfs_dir=None):
    """Build installable .cia via official makerom v0.19.0 (uses local ASCII relative paths in work_dir for Windows safety)."""
    import shutil
    work = Path(work_dir).resolve()
    work.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(elf_path, work / 'app.elf')
    shutil.copyfile(smdh_path, work / 'app.smdh')
    shutil.copyfile(bnr_path, work / 'app.bnr')
    write_rsf(work / 'sf2.rsf', romfs_dir=romfs_dir)
    cmd = [
        str(Path(makerom).resolve()), '-f', 'cia',
        '-o', 'out.cia',
        '-elf', 'app.elf',
        '-rsf', 'sf2.rsf',
        '-icon', 'app.smdh',
        '-banner', 'app.bnr',
        '-exefslogo',
        '-target', 't',
        '-major', str(APP_VERSION[0]),
        '-minor', str(APP_VERSION[1]),
        '-micro', str(APP_VERSION[2]),
    ]
    if romfs_dir:
        romfs_abs = Path(romfs_dir).resolve()
        try:
            romfs_arg = os.path.relpath(romfs_abs, work).replace('\\', '/')
        except ValueError:
            # Different Windows drive letter -> fall back to absolute path
            romfs_arg = str(romfs_abs).replace('\\', '/')
        cmd += ['-DAPP_ROMFS=' + romfs_arg]
    subprocess.run(cmd, cwd=work, check=True)
    Path(out_cia).parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(work / 'out.cia', out_cia)
    return Path(out_cia)


if __name__ == '__main__':
    import argparse
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--assets', required=True, help='Unpacked SF2 1.9.38 root (with assets/768 and assets/sounds)')
    ap.add_argument('--tools', default='build/3ds-tools', help='Folder containing makerom, bannertool, and src/bannertool-1.2.3/source/3ds/data.h')
    ap.add_argument('--elf', required=True, help='Compiled universal ARM11 ELF')
    ap.add_argument('--romfs', default=None, help='Optional romfs folder to embed in .cia (omit for SD-data .cia)')
    ap.add_argument('--out', required=True, help='Output directory')
    args = ap.parse_args()
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    tools = Path(args.tools)
    hdr = tools / 'src/bannertool-1.2.3/source/3ds/data.h'
    icon = make_icon(args.assets, out / 'icon48.png', out / 'icon24.png')
    smdh = make_smdh(tools / 'bannertool', icon, out / 'sf2.smdh')
    bnr = make_banner(tools / 'bannertool', args.assets, out / 'sf2.bnr', out / 'banner_work', hdr)
    cia = build_cia(tools / 'makerom', args.elf, smdh, bnr, out / 'ShadowFight2.cia', out / 'cia_work', romfs_dir=args.romfs)
    print('Built:', icon, smdh, bnr, cia)
