#!/usr/bin/env python3
"""Pictures of the Action Effect of a Move (0x4a496658, event 7 -> 0x4a4a6990 -> 0x4a4a6618): moves/effects.sf2 and fight/effect_<Sequence>.rgba8.

One picture stays TimeScale / 60 seconds of the fight (0x4a4a6724, 0x4a151758). The picture stands at the point of <Position>, its width is
multiplied with the side of the fighter; with Follow="0" it stays where it began, with "1" it goes with the node until a StopEffect of its Name,
a StopFollowEffect (<Leave>) or the end of its model (0x4a4a6c10), not until the end of the Move. The engine tells when an Action runs; Number says
which of the Effects of its Move (or Trigger) it is, in the order of moves.xml. Only Effects with Object="Nodes" of Me, Enemy and Parent are written."""
import concurrent.futures
import itertools
import json
import math
import os
import plistlib
import re
import sys
import zlib
import xml.etree.ElementTree as ET
from pathlib import Path

import sf2_data_files as D
from sf2_roots import picture
from sf2_fight_hud_assets import pack as pack_texture
from sf2_recovery import INPUT
from sf2_scene_formats import convert

MOVES, FOLDER = INPUT / 'unpacked/files/assets/animations/moves.xml', 'textures/effects/magic/'
HITS = 'textures/effects/fight/'


TRIGGERS = ('TornadoEffect', 'WhirlEffect1', 'WhirlEffect2', 'WhirlEffect3')              # of the perk of the Monk's set; the packs tell of their Actions by number (shown.sf2)


def prepare(destination, names=('InvisibilityCloakPlayer', 'Bomb')):
    """names: Moves of the packs; those without such Actions are passed by. On="Called": of a Trigger, On="Hit": the flash of its HitEffect."""
    destination, out, clips, left = Path(destination), ET.Element('Effects'), {}, []
    (destination / 'romfs/fight').mkdir(parents=True, exist_ok=True)
    moves = {m.get('Name'): m for m in D.load_xml(MOVES).iter('Move')}
    for name in sorted(set(names) & set(moves)):
        for n, e in enumerate(moves[name].findall('Actions/StopFollowEffect')):
            ET.SubElement(out, 'Leave', Move=name, Number=str(n), Name=e.get('Name', ''))
        for n, e in enumerate(moves[name].findall('Actions/Effect')):
            at, sequence = e.find('Position'), e.get('Sequence')
            # On and Frame are here to be read; the engine decides when. TimeScale is 1 without one (0x4a453914).
            if at is None or at.get('Object') != 'Nodes' or at.get('Player') not in ('Me', 'Enemy', 'Parent'):
                left.append(f'{name}/{e.get("Name")}')
                continue
            ET.SubElement(out, 'Effect', Move=name, Number=str(n), On=e.get('Event', 'Frame'), Name=e.get('Name', ''), Frame=e.get('Frame', '0'), Player=at.get('Player'), Follow=at.get('Follow', '0'), Looped=e.get('Looped', '0'), OnBackground=e.get('OnBackground', '0'), Clip=sequence,
                          Scale=e.get('Scale', '1'), TimeScale=e.get('TimeScale', '1'), Node=at.get('Part'), ShiftX=at.get('ShiftX', '0'), ShiftY=at.get('ShiftY', '0'))
            clips.setdefault(sequence, None)
    owners = {t.get('Name'): t for t in D.load_xml(MOVES).iter('Trigger')}
    for name in TRIGGERS:
        for n, e in enumerate(owners[name].findall('Actions/Effect')):
            at = e.find('Position')
            ET.SubElement(out, 'Effect', Move=name, Number=str(n), On='Called', Name=e.get('Name'), Frame='0', Player='Me', Follow=at.get('Follow', '0'), Looped=e.get('Looped', '0'), OnBackground=e.get('OnBackground', '0'), Clip=e.get('Sequence'),
                          Scale=e.get('Scale', '1'), TimeScale=e.get('TimeScale', '1'), Node=at.get('Part'), ShiftX=at.get('ShiftX', '0'), ShiftY=at.get('ShiftY', '0'))
            clips.setdefault(e.get('Sequence'), None)
        for e in owners[name].findall('Actions/HitEffect'):
            ET.SubElement(out, 'Effect', Move=name, On='Hit', Name='', Frame='0', Player='Me', Follow='0', Looped='0', Clip=e.get('FileName'), Scale='0.5', TimeScale='1', Node='', ShiftX='0', ShiftY='0')
            clips.setdefault(e.get('FileName'), None)
        for e in owners[name].findall('Actions/ShakeScreen'):
            ET.SubElement(out, 'Shake', Move=name, **{k: e.get(k, '0') for k in ('Frame', 'PauseTime', 'EffectTime', 'AmplitudeX', 'AmplitudeY', 'FrequencyX', 'FrequencyY')})
    # <ShakeScreen> (0x4a455b78, channel 15): the engine says when, with the Move and the Frame of the Action; these are its numbers (0x4a3f0660).
    for name in sorted(set(names) & set(moves)):
        for e in moves[name].findall('Actions/ShakeScreen'):
            ET.SubElement(out, 'Shake', Move=name, **{k: e.get(k, '0') for k in ('Frame', 'PauseTime', 'EffectTime', 'AmplitudeX', 'AmplitudeY', 'FrequencyX', 'FrequencyY')})
    def _encode_clip(sequence):
        source = next(p for p in (picture(f'{folder}{sequence}.plist') for folder in (FOLDER, HITS)) if p and p.exists())      # picture() names a file that may not be there
        sheet = plistlib.loads(source.read_bytes())
        size = tuple(int(v) for v in re.findall(r'\d+', sheet['metadata']['size']))
        r = pack_texture(destination, 'effect_' + sequence, size, [(str(source.with_suffix('.png')), None, 0, 0)])
        path = destination / 'romfs' / r['file'].removeprefix('romfs:/')
        packed = convert(path.read_bytes(), r['width'], r['height'], 0)[3]      # a quarter of the memory: a boss has up to a dozen sheets of 1 MB
        path.write_bytes(packed)
        r.update(bytes=len(packed), crc32=zlib.crc32(packed))
        return sequence, sheet, r

    jobs = max(1, int(os.environ.get('SF2_JOBS') or min(8, max(1, (os.cpu_count() or 4) - 1))))
    clip_list = list(clips)
    if jobs > 1 and len(clip_list) > 1:
        with concurrent.futures.ThreadPoolExecutor(max_workers=min(jobs, len(clip_list))) as ex:
            encoded = list(ex.map(_encode_clip, clip_list))
    else:
        encoded = [_encode_clip(seq) for seq in clip_list]

    for sequence, sheet, r in encoded:
        clip = ET.SubElement(out, 'Clip', Name=sequence, File=r['file'], Width=str(r['width']), Height=str(r['height']), Bytes=str(r['bytes']), Crc=str(r['crc32']))
        # 0x4a153110 takes <Sequence>_1.png, _2.png ... until one is not there: of magic_ice_pins_end only the first five, though the sheet has
        # 50 more behind a gap, and none of the pictures of another Sequence on the same sheet (magic_ice_pins_middle_1).
        for k in itertools.count(1):
            f = sheet['frames'].get(f'{sequence}_{k}.png')
            if f is None:
                break
            x, y, w, h = (int(v) for v in re.findall(r'-?\d+', f['frame']))
            across, up = (math.floor(float(v)) for v in re.findall(r'-?\d+(?:\.\d+)?', f['offset']))      # some have a half: the table has whole ones
            ET.SubElement(clip, 'P', X=str(x), Y=str(y), W=str(w), H=str(h), R=str(int(f['rotated'])), A=str(across), U=str(up))
    D.write_tree(destination / 'romfs/moves/effects.sf2', out)
    return dict(effects=len(out.findall('Effect')), shakes=[f"{s.get('Move')}/{s.get('Frame')}" for s in out.findall('Shake')], clips={c.get('Name'): len(c) for c in out.findall('Clip')}, left_out=left)


if __name__ == '__main__':
    print(json.dumps(prepare(sys.argv[1])))
