#!/usr/bin/env python3
"""Everything the game needs besides the fights that tools/prepare-fighter-preview.py makes: battles and locations as files, menus,
words, portraits, tables, quests, the film, the music of the menus. Works on the folder that script has filled."""
import json
import re
import sys
from pathlib import Path

import sf2_battle_files
import sf2_film_assets
import sf2_game_files
import sf2_ui_assets as ui
from sf2_roots import number, pictures, shown

ZONES = tuple(number(z) for z in shown())


def portraits(needed):
    """Pictures of the dialogs of the quests that are in the game, and of the fighters. Names that have no file come back as missing."""
    have = set(pictures('image/users/image'))
    names = set(needed)
    for source in ('quests.xml', *(['quest_extensions/intermission/story.xml'] if 6 in ZONES else []), *(f'quest_extensions/zone_{z}/{part}.xml' for z in ZONES for part in ('core', 'story'))):
        path = ui.TABLES / source
        if path.exists():
            text = path.read_text()
            names |= {m.lower() for m in re.findall(r'Image="([A-Za-z0-9_]+)"', text) if not m.startswith('_')}
            names |= {m.lower() for m in re.findall(r'Value="(character_\w+)"', text)}
            names |= set(re.findall(r'<ChangePlayerAvatar Avatar="(\w+)"', text))
    return sorted(names & have), sorted(names - have)


def prepare(destination):
    destination = Path(destination)
    act = json.loads((destination / 'act.json').read_text())        # tools/sf2_act_files.py was here before
    battles, faces = sf2_battle_files.prepare(destination, act['listing'])
    names, missing = portraits(faces | set(act['faces']))
    record = dict(battles=battles, act=act, portraits_missing=missing, ui=ui.prepare(destination, names, ZONES), film=sf2_film_assets.prepare(destination),
                  music={n: sf2_film_assets.song(destination / f'romfs/music/{n}.sf2', n) for n in ('menu', 'act')}, game=sf2_game_files.prepare(destination))
    for path in sf2_battle_files.replaced(destination / 'romfs'):
        path.unlink()
    return record


if __name__ == '__main__':
    print(prepare(sys.argv[1])['portraits_missing'])
