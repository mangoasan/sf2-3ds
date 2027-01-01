"""Pictures, names, rules and Move weights of the style bar.

The weight of every Move of the pack is read from the Move object of the original loader
(+0xa0, what 0x4a4023f4 multiplies by). The columns of the bar are one pixel wide; each is
repeated here so that filtering finds no neighbour.
"""
import json
import struct
import xml.etree.ElementTree as ElementTree

from sf2_fight_hud_assets import HITS, SETTINGS, STYLE_WORDS, WORDS, pack as pack_texture
from sf2_recovery import ROOT, sha256

BARS = 'textures/fight/bars/batchFightBars'
NAMES = (('Hard', 2, 40), ('Brutal', 2, 90), ('Aggressive', 2, 140), ('Crazy', 2, 190), ('Fantastic', 180, 40))
REPEAT = 8


def prepare(destination, pack, world):
    root = ElementTree.parse(SETTINGS).getroot()
    levels = next(root.iter('StyleLevels'))
    rows = levels.findall('Style')
    columns = [((BARS, r.get('BarImage')), None, 200 + 16 * i + k, 4) for i, r in enumerate(rows) for k in range(REPEAT)]
    record = pack_texture(destination, 'style', (512, 256), [((BARS, 'CrazyBar_Empty.png'), None, 4, 8)] + columns +
                          [((HITS, n + '.png'), None, x, y) for n, x, y in NAMES])
    if [r.get('TextImage') for r in rows] != [''] + [n + '.png' for n, _, _ in NAMES]:
        raise ValueError('styles differ from the pictures')
    record['sources'].append(dict(path=SETTINGS.relative_to(ROOT).as_posix(), sha256=sha256(SETTINGS.read_bytes())))
    record['sources'].append(dict(path=WORDS.relative_to(ROOT).as_posix(), sha256=sha256(WORDS.read_bytes())))
    frames = record['frames']
    shown = [frames[0]] + [frames[1 + REPEAT * i + REPEAT // 2] for i in range(len(rows))] + frames[1 + REPEAT * len(rows):]
    words = {r.get('Title'): r.text for r in ElementTree.parse(WORDS).getroot().iter('Word')}
    prize = next(root.iter('RewardsPrize')).find('Styles')
    weights = [struct.unpack('<f', bytes(world.o.uc.mem_read(world.moves[k]['arm'] + 0xa0, 4)))[0] for k in pack.chosen[0]]
    record.update(words=[words[t] for t in STYLE_WORDS], move_weights=weights, loader='original 0x4a44a248, Move +0xa0')
    number = lambda v: repr(float(v)) + 'f'
    lines = ['// Generated losslessly from SF2 1.9.38; PICA200 RGBA8.', '#pragma once', '#include "generated_panel_assets.h"', '#include "sf2/fight_style.h"',
             f'constexpr HudTextureSpec kStyleTexture = {{{json.dumps(record["file"])}, {record["width"]}, {record["height"]}, {record["bytes"]}u, {record["crc32"]}u}};',
             '/* The empty bar, the column of each style, the name of each style but the first. */', 'constexpr HudPart kStyleParts[] = {']
    lines += ['    {' + ', '.join(str(f[k]) for k in ('x', 'y', 'width', 'height', 'left', 'top', 'source_width', 'source_height')) + '},  // ' + f['name'] for f in shown]
    lines += ['};', 'constexpr Sf2FightStyleRules kStyleRules = {' + ', '.join(number(levels.get(k)) for k in ('StylePerHit', 'DecreaseSpeed', 'Penalty')) +
              ', {' + ', '.join(number(r.get('StyleMultiplier')) for r in rows) + '}};',
              '/* RewardsPrize Styles and the words of the results, by style. */',
              'constexpr float kStylePrizes[] = {' + ', '.join(number(p.get('Value')) for p in prize) + '};',
              'constexpr const char *kStyleWords[] = {' + ', '.join(json.dumps(w) for w in record['words']) + '};',
              '/* StyleFactor of every Move of the pack, in its order. */',
              'constexpr float kMoveStyle[] = {' + ', '.join(f'{w:.9g}'.join(('', '' if '.' in f'{w:.9g}' or 'e' in f'{w:.9g}' else '.0')) + 'f' for w in weights) + '};']
    (destination / 'source/generated_style_assets.h').write_text('\n'.join(lines) + '\n')
    return record
