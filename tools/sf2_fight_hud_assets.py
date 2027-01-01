"""Lossless original HUD pictures -> PICA200 textures, one file per element.

timer   fonts/sakkalShadowNumbers.png, its glyph table from the .fnt
marks   textures/misc/Round_Undone.png, Round_Done.png
faces   the portraits avatar_hero.png (Shadow) and the Avatar of the opponent in
        stages.xml (Template Man_Kungfu: man_kungfu.png), cut to their opaque part
hits    textures/fight/hits/hitBatch.png: First_Strike, Head_Hit, Critical, Combo, shock
        (plist rotation and trim undone)
digits  fonts/Carter_one_45.png, the number of a combo
names   fonts/eng/sakkal.png with the English names of the two fighters
Pixels are copied, never resampled or recoloured; the label atlas and the bar
texture are not touched. The application builds mipmaps from these textures.
"""
import importlib.util
import json
import plistlib
import xml.etree.ElementTree as ElementTree
import zlib

from PIL import Image

from sf2_fight_hits import STAGES, WARRIOR
from sf2_fight_labels_assets import morton, numbers
from sf2_recovery import ROOT, INPUT, sha256

ASSETS = INPUT / 'assets/768'
LOCALIZATION = INPUT / 'unpacked/files/assets/localization.xml'
WORDS = INPUT / 'unpacked/files/assets/localizations/eng.xml'
SETTINGS = INPUT / 'unpacked/files/assets/internalSettings.xml'
RESULT_WORDS = ('goldPrize', 'goldPerfect', 'goldFirstStrike', 'goldCombo', 'goldShock', 'goldTurtleStyle')
STYLE_WORDS = ('goldTurtleStyle', 'goldHardStyle', 'goldBrutalStyle', 'goldAgressiveStyle', 'goldCrazyStyle', 'goldFantasticStyle')
FONT = 'fonts/sakkalShadowNumbers'
MARKS = ('textures/misc/Round_Undone.png', 'textures/misc/Round_Done.png')


def read_font(path):
    spec = importlib.util.spec_from_file_location('verify_fight_timer', ROOT / 'tools/verify-fight-timer.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.read_font(path)


def warrior(attribute):
    """Attribute of the Warrior the application fights (the one of sf2_fight_hits), through its Templates."""
    root = ElementTree.parse(STAGES).getroot()
    zone, battle, fight = WARRIOR
    row = root.find(f"./Zones/Zone[@Name='{zone}']/Battle[@Name='{battle}']/Fight[@Name='{fight}']").findall('.//Warrior')[0]
    templates = {t.get('Name'): t for t in root.iter('Template')}
    while row is not None:
        if row.get(attribute):
            return row.get(attribute)
        row = templates.get(row.get('Template'))
    raise RuntimeError('the opponent has no ' + attribute)


HITS = 'textures/fight/hits/hitBatch'
NUMBER_FONT = 'fonts/Carter_one_45'
# Order of SF2_MESSAGE_*; hot_ground.png (4) belongs to a battle rule that is not ported.
HIT_PLACES = (('First_Strike.png', 2, 2), ('Head_Hit.png', 2, 40), ('Critical.png', 2, 78), ('Combo.png', 244, 2), ('shock.png', 244, 40))


def plist_frame(atlas, row):
    """The whole source picture of a plist frame."""
    x, y, w, h = numbers(row['frame'])
    image = atlas.crop((x, y, x + (h if row['rotated'] else w), y + (w if row['rotated'] else h)))
    if row['rotated']:
        image = image.transpose(Image.Transpose.ROTATE_90)
    sx, sy, sw, sh = numbers(row['sourceColorRect'])
    if image.size != (sw, sh):
        raise ValueError('plist dimensions differ')
    original = Image.new('RGBA', tuple(numbers(row['sourceSize'])))
    original.paste(image, (sx, sy))
    return original


def tile(canvas):
    width, height = canvas.size
    rgba, raw = canvas.tobytes(), bytearray(width * height * 4)
    for py in range(height):
        for px in range(width):
            src = (py * width + px) * 4
            dst = ((py // 8) * (width // 8) * 64 + (px // 8) * 64 + morton(px & 7, py & 7)) * 4
            raw[dst:dst + 4] = rgba[src:src + 4][::-1]      # GPU_RGBA8 byte order: A B G R
    return bytes(raw)


def pack(destination, name, size, pictures, border=False, repeat_rows=0):
    """pictures: (path, box or None, x, y); returns the manifest record. border repeats the
    outermost pixels once in the gap around each picture, so that neighbours drawn side by
    side show no seam under linear filtering. repeat_rows: a picture of one row is also pasted that
    many times above and below itself."""
    canvas, frames, files = Image.new('RGBA', size), [], []
    for path, box, x, y in pictures:
        if isinstance(path, tuple):                         # (atlas without suffix, frame)
            atlas = Image.open(ASSETS / (path[0] + '.png')).convert('RGBA')
            image = plist_frame(atlas, plistlib.loads((ASSETS / (path[0] + '.plist')).read_bytes())['frames'][path[1]])
            files += [path[0] + '.png', path[0] + '.plist']
            path = path[1]
        else:
            image = Image.open(ASSETS / path).convert('RGBA')
            files.append(path)
        full = image.size
        box = box or (0, 0, *full)
        part = image.crop(box)
        if x + part.width > size[0] or y + part.height > size[1]:
            raise ValueError(f'{path} does not fit')
        if border:
            w, h = part.size
            for dx, dy, edge in ((-1, 0, (0, 0, 1, h)), (w, 0, (w - 1, 0, w, h)), (0, -1, (0, 0, w, 1)), (0, h, (0, h - 1, w, h))):
                canvas.paste(part.crop(edge), (x + dx, y + dy))
        if part.height == 1:
            for dy in range(-repeat_rows, repeat_rows + 1):
                canvas.paste(part, (x, y + dy))
        canvas.paste(part, (x, y))
        frames.append(dict(name=path, x=x, y=y, width=part.width, height=part.height, left=box[0], top=box[1],
                           source_width=full[0], source_height=full[1], rgba_sha256=sha256(part.tobytes())))
    raw = tile(canvas)
    (destination / f'romfs/fight/{name}.rgba8').write_bytes(raw)
    return dict(file=f'romfs:/fight/{name}.rgba8', width=size[0], height=size[1], bytes=len(raw), crc32=zlib.crc32(raw),
                sha256=sha256(raw), frames=frames,
                sources=[dict(path=(ASSETS / p).relative_to(ROOT).as_posix(), sha256=sha256((ASSETS / p).read_bytes()))
                         for p in dict.fromkeys(files)])


def prepare(destination):
    (destination / 'romfs/fight').mkdir(parents=True, exist_ok=True)
    line, glyphs = read_font(ASSETS / (FONT + '.fnt'))
    faces = [f'image/users/image/{n}.png' for n in ('avatar_hero', warrior('Avatar'))]
    boxes = [Image.open(ASSETS / p).convert('RGBA').getchannel('A').getbbox() for p in faces]
    result = dict(
        timer=pack(destination, 'timer', (256, 256), [(FONT + '.png', None, 0, 0)]),
        marks=pack(destination, 'marks', (128, 32), [(p, None, 4 + 48 * i, 4) for i, p in enumerate(MARKS)]),
        faces=pack(destination, 'faces', (1024, 512), [(p, b, 8 + 512 * i, 8) for i, (p, b) in enumerate(zip(faces, boxes))]))
    result['hits'] = pack(destination, 'hits', (512, 128), [((HITS, n), None, x, y) for n, x, y in HIT_PLACES])
    result['digits'] = pack(destination, 'digits', (256, 256), [(NUMBER_FONT + '.png', None, 0, 0)])
    number_line, number_glyphs = read_font(ASSETS / (NUMBER_FONT + '.fnt'))
    number_glyphs = [g for g in number_glyphs if ord('0') <= g[0] <= ord('9')]
    words = {r.get('Title'): r.text for r in ElementTree.parse(WORDS).getroot().iter('Word')}
    names = [words[title] for title in ('NAME_SHADOW', warrior('FirstName'))]
    row = next(r for r in ElementTree.parse(LOCALIZATION).getroot().iter('Font') if r.get('Name') == 'sakkal')
    name_font = row.get('File')[:-len('.fnt')]
    name_line, name_glyphs = read_font(ASSETS / row.get('File'))
    name_glyphs = [g for g in name_glyphs if chr(g[0]) in ''.join(names)]
    result['names'] = pack(destination, 'names', (512, 512), [(name_font + '.png', None, 0, 0)])
    result['names'].update(words=names, font={k: row.get(k) for k in ('File', 'Scale', 'CustomHeightScale', 'ShiftY')})
    result['names']['sources'] += [dict(path=p.relative_to(ROOT).as_posix(), sha256=sha256(p.read_bytes())) for p in (WORDS, LOCALIZATION, STAGES)]
    # EndFightDialog: the shadow is one row of pixels; it is repeated here so that filtering finds no other row.
    result_glyphs = read_font(ASSETS / row.get('File'))[1]
    result_words = [words[t] for t in RESULT_WORDS] + ['']
    result_glyphs = [g for g in result_glyphs if chr(g[0]) in ''.join(result_words + [words[t] for t in STYLE_WORDS]) + ' \xd70123456789']
    place = 'textures/fight/popups/result/'
    result['results'] = pack(destination, 'results', (512, 512), [(place + 'Background_Shadow.png', None, 8, 8)] +
                             [(place + f'Label_{n}.png', None, 8, 40 + 152 * i) for i, n in enumerate(('Win', 'Lose', 'Timesup'))] +
                             [('textures/misc/gold.png', None, 424, 40)], repeat_rows=8)
    result['results'].update(words=result_words, sources=result['results']['sources'] + [
        dict(path=p.relative_to(ROOT).as_posix(), sha256=sha256(p.read_bytes())) for p in (WORDS, STAGES, SETTINGS)])
    for name, font in (('timer', FONT), ('digits', NUMBER_FONT), ('names', name_font)):
        result[name]['sources'].append(dict(path=(ASSETS / (font + '.fnt')).relative_to(ROOT).as_posix(),
                                            sha256=sha256((ASSETS / (font + '.fnt')).read_bytes())))
    rows = ['// Generated losslessly from SF2 1.9.38; PICA200 RGBA8.', '#pragma once', '#include <cstdint>', '#include "sf2/fight_names.h"', '#include "sf2/fight_results.h"', '#include "sf2/fight_timer.h"',
            'struct HudTextureSpec { const char *file; uint16_t width, height; uint32_t bytes, crc; };',
            '/* x, y: place in the texture; left, top: where the part was in its whole picture. */',
            'struct HudPart { uint16_t x, y, width, height, left, top, source_width, source_height; };']
    for name, r in result.items():
        title = name.capitalize()
        rows.append(f'constexpr HudTextureSpec k{title}Texture = {{{json.dumps(r["file"])}, {r["width"]}, {r["height"]}, {r["bytes"]}u, {r["crc32"]}u}};')
        rows.append(f'constexpr HudPart k{title}Parts[] = {{')
        rows += ['    {' + ', '.join(str(f[k]) for k in ('x', 'y', 'width', 'height', 'left', 'top', 'source_width', 'source_height')) + '},  // ' +
                 f['name'] for f in r['frames']]
        rows.append('};')
    for title, height, table in (('Timer', line, glyphs), ('Number', number_line, number_glyphs), ('Name', name_line, name_glyphs)):
        rows.append(f'constexpr int32_t k{title}LineHeight = {height};')
        rows.append(f'constexpr Sf2FontGlyph k{title}Glyphs[] = {{')
        rows += ['    {' + ', '.join(str(v) for v in g) + ', 0},' for g in table]
        rows += ['};', f'constexpr uint32_t k{title}GlyphCount = {len(table)}u;']
    rows.append('constexpr Sf2FightNameFont kNameFont = {%d, %sf, %sf, %sf};' % (name_line, *(repr(float(row.get(k))) for k in ('Scale', 'CustomHeightScale', 'ShiftY'))))
    rows.append('constexpr Sf2FontGlyph kResultGlyphs[] = {')
    rows += ['    {' + ', '.join(str(v) for v in g) + ', 0},' for g in result_glyphs]
    rows += ['};', f'constexpr uint32_t kResultGlyphCount = {len(result_glyphs)}u;',
             '/* Rows of the results; the word of the style comes from kStyleWords. */',
             'constexpr const char *kResultWords[] = {' + ', '.join(json.dumps(w) for w in result_words) + '};']
    prize = next(ElementTree.parse(SETTINGS).getroot().iter('RewardsPrize'))
    factor = lambda name: repr(float(prize.find(name).get('Value'))) + 'f'
    rows.append('constexpr Sf2FightPrizeFactors kPrizeFactors = {' + ', '.join(
        factor(n) for n in ('Perfect', 'FirstStrike', 'ComboCount', 'Shock', 'Styles/Turtle')) + '};')
    rows.append('constexpr float kPrizeShare = ' + factor('DefaultPrizeBaseFactor') + ';')
    zone, battle, number = WARRIOR
    rewards = ElementTree.parse(STAGES).getroot().findall(f"./Zones/Zone[@Name='{zone}']/Battle[@Name='{battle}']/Fight[@Name='{number}']/Rewards/Reward")
    if len(rewards) != 2:
        raise ValueError('two Rewards expected: defeat and victory')
    rows.append('/* Money and PrizeBase (-1: none) of the two Rewards of the fight: defeat, victory. */')
    rows.append('struct FightReward { int64_t money; float prize_base; };')
    rows.append('constexpr FightReward kRewards[] = {' + ', '.join(
        '{%d, %sf}' % (int(r.get('Money', '0')), repr(float(r.get('PrizeBase', '-1')))) for r in rewards) + '};')
    rows.append('constexpr const char *kNames[] = {' + ', '.join(json.dumps(n) for n in names) + '};')
    (destination / 'source/generated_panel_assets.h').write_text('\n'.join(rows) + '\n')
    return result
