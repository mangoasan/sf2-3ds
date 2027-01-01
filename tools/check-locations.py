#!/usr/bin/env python3
"""Every location of the acts in the game, through the map and the screen of the opponents (Azahar): bytes of its pictures that found no room in VRAM
(must be 0) and one picture of each. check-locations.py APP [--save FILE] [names...]. APP: a folder with sf2-fighter-preview.3dsx and .elf; the save must
have the interlude (tools/make-test-saves.py, 09-interlyudiya-vse-bossy). About 12 seconds a location; the pictures lie in build/fighter-preview/checks/locations/."""
import argparse
import importlib.util
import time
import xml.etree.ElementTree as ET
from pathlib import Path

import sf2_roots
from sf2_console import Console
from sf2_recovery import ROOT, INPUT

spec = importlib.util.spec_from_file_location('quick', ROOT / 'tools/quick-check.py')
Q = importlib.util.module_from_spec(spec)
spec.loader.exec_module(Q)


def places():
    """{location: a fight there}, a plain one before those of the interlude and of a Survival."""
    out = {}
    for zone in ET.parse(INPUT / 'unpacked/files/assets/stages.xml').getroot().find('Zones'):
        if zone.get('Name') not in sf2_roots.PLAYED:
            continue
        for battle in zone.findall('Battle'):
            for fight in battle.findall('Fight'):
                name, place = battle.get('Name'), fight.get('Location') or battle.get('Location')
                if place and not name.endswith('_Stranger'):      # those of the holidays are not in the game
                    out.setdefault(place, []).append((2 * ('INTERMISSION' in name) + ('Survival' in name), f"{zone.get('Name')}|{name}|{fight.get('Name')}"))
    return {k: min(v, key=lambda r: r[0])[1] for k, v in sorted(out.items())}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('app', type=Path)
    parser.add_argument('--save', type=Path, required=True)
    parser.add_argument('names', nargs='*')
    args = parser.parse_intermixed_args()
    bad = []
    with Console(args.app, 'locations', save=args.save, speed=400) as c:
        c.pass_film()
        c.calm('dojo', 90)
        c.dialogs()
        Q.go(c, 1, 'map')
        for place, fight in places().items():
            if args.names and place not in args.names:
                continue
            try:
                c.dialogs()
                c.ask_fight(fight)
                c.calm('fight', 60)
                c.wait(lambda s: s['stage'] == 2, 60)
                c.rest(.5)
                s = c.read()
                print(f"{place:22} {fight:36} outside {s['outside']} VRAM {s['video_free']} linear {s['linear_free']}", flush=True)
                c.picture(place)
                if s['outside']:
                    bad.append(place)
                c.win()
                end = time.monotonic() + 40
                while time.monotonic() < end and (s := c.read())['scene'] == 'fight' and s['over'] and not s['wanted']:
                    c.press('A', after=1)
                c.calm('map', 60)
                c.rest(.6)
            except RuntimeError as e:
                print(f'{place:22} {fight:36} FAILED {str(e)[:200]}', flush=True)
                bad.append(place)
                c.calm('map', 60)
    print('FAIL ' + ' '.join(bad) if bad else 'PASS')
    raise SystemExit(bool(bad))


if __name__ == '__main__':
    main()
