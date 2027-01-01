"""Pictures of the flashes and drops of a hit, and which HitEffect Action shows which flash.

The atlases textures/effects/fight/NAME.png are taken whole, as they are; the table of frames
keeps the rotation and the trim of the plist. FileName is read from the Action objects of the
original loader of moves.xml.
"""
import json

from sf2_fight_hud_assets import pack as pack_texture
from sf2_fight_sparks_oracle import FOLDER, clip_rows, numbers
from sf2_fight_hud_oracle import ASSETS
from sf2_recovery import ROOT, sha256

HIT_EFFECT = 9                      # SF2_MOVE_ACTION_HIT_EFFECT
SIZES = {'critical': (512, 1024), 'block': (256, 512), 'hit_blade': (512, 1024)}
DROP = 'textures/misc/drop_blood.png'


def file_name(o, address):
    begin, end = (o.read32(address + 0x1c + 4 * k) for k in (0, 1))
    return bytes(o.uc.mem_read(begin, end - begin)).decode()


def prepare(destination, pack, world):
    shown = [(n, file_name(world.o, world.actions[a]['address'])) for n, a in enumerate(pack.writer.action_ids)
             if world.actions[a]['method'] == HIT_EFFECT]
    clips = list(dict.fromkeys(name for _, name in shown))
    records, parts, first = {}, [], []
    for name in clips:
        record = pack_texture(destination, 'spark_' + name, SIZES[name], [(FOLDER + name + '.png', None, 0, 0)])
        plist = ASSETS / (FOLDER + name + '.plist')
        record['sources'].append(dict(path=plist.relative_to(ROOT).as_posix(), sha256=sha256(plist.read_bytes())))
        first.append(len(parts))
        for row in clip_rows(name):
            x, y, w, h = numbers(row['frame'])
            across, up = numbers(row['offset'])
            parts.append((x, y, w, h, int(row['rotated']), across, up))
        records[name] = dict(record, frame_count=len(parts) - first[-1])
    records['drop'] = pack_texture(destination, 'spark_drop', (16, 16), [(DROP, None, 1, 1)])
    spec = lambda r: f'{{{json.dumps(r["file"])}, {r["width"]}, {r["height"]}, {r["bytes"]}u, {r["crc32"]}u}}'
    lines = ['// Generated losslessly from SF2 1.9.38; PICA200 RGBA8.', '#pragma once', '#include "generated_panel_assets.h"',
             '/* A frame: its place in the atlas, size, 1 when it lies there turned clockwise, offset of its centre (Y up). */',
             'struct SparkPart { uint16_t x, y, width, height, rotated; int16_t across, up; };',
             'struct SparkClip { HudTextureSpec texture; uint32_t first, frames; };', 'constexpr SparkPart kSparkParts[] = {']
    lines += ['    {' + ', '.join(map(str, p)) + '},' for p in parts]
    lines += ['};', 'constexpr SparkClip kSparkClips[] = {']
    lines += [f'    {{{spec(records[n])}, {first[k]}u, {records[n]["frame_count"]}u}},  // {n}' for k, n in enumerate(clips)]
    lines += ['};', f'constexpr HudTextureSpec kDropTexture = {spec(records["drop"])};', 'constexpr float kDropScale = 0.6f;  // 4a4aa51c',
              '/* id of a HitEffect Action of the pack -> its clip. */', 'struct SparkAction { uint32_t id, clip; };', 'constexpr SparkAction kSparkActions[] = {']
    lines += [f'    {{{n}u, {clips.index(name)}u}},' for n, name in shown]
    lines.append('};')
    (destination / 'source/generated_spark_assets.h').write_text('\n'.join(lines) + '\n')
    return dict(clips=records, actions=[dict(id=n, file_name=name) for n, name in shown], loader='original 0x4a44a248, Action +0x1c')
