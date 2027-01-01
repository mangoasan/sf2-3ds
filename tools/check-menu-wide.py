#!/usr/bin/env python3
"""The menus as an Old 3DS shows them with 3D off: 800 columns, read from the memory of the console (a picture of Azahar has 400).

check-menu-wide.py APP --save SAVE [--name NAME] [--other PICTURES] [--fight FIGHT ...]
PASS: every menu still has 800 columns after four seconds. other: the pictures of an earlier run, to compare point by point.
The software renderer is slow, and the time of its GPU says nothing about a console."""
import argparse
import json
import struct
import sys
import time
from pathlib import Path

from PIL import Image, ImageChops

from sf2_console import Console, lab
from sf2_recovery import ROOT

COLUMNS = 348 - 32                                              # FighterTelemetry of main.cpp: columns and top_buffer are the first two of its last eight words


def buffer(c):
    at = c.fighter + COLUMNS
    columns, begin = struct.unpack('<2I', c.rpc.read_memory(at, 8))
    page, size, raw = begin & ~4095, 240 * columns * 3, b''
    while len(raw) < (begin & 4095) + size:
        raw += c.rpc.read_memory(page + len(raw), 4096)
    return columns, Image.frombytes('RGB', (240, columns), raw[begin & 4095:][:size], 'raw', 'BGR').transpose(Image.Transpose.ROTATE_90)


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('app', type=Path)
    p.add_argument('--save', type=Path, required=True)
    p.add_argument('--name', default='menu-wide')
    p.add_argument('--other', type=Path)
    p.add_argument('--fight', action='append', default=[], help='only these fights instead of the menus, for example ZONE_1|BOSS_LYNX|1')
    a = p.parse_args()
    keep = lab.set_option
    # Only the software renderer leaves the true picture in the memory of the console.
    lab.set_option = lambda text, key, value: keep(keep(text, key, value), 'graphics_api', '0')
    out, bad = {}, []
    with Console(a.app, a.name, save=a.save, depth=0) as c:
        c.pass_film()
        c.calm('dojo', 180)
        c.dialogs()

        def shot(name):
            time.sleep(4)
            columns, picture = buffer(c)
            picture.save(c.checks / f'{name}.png')
            out[name] = dict(columns=columns, layers=round(c.read()['layers'], 2))
            if columns != 800:
                bad.append(f'{name}: {columns} columns')
            if a.other and (a.other / f'{name}.png').exists():
                old = Image.open(a.other / f'{name}.png').convert('RGB')
                if old.size == picture.size:
                    d = ImageChops.difference(old, picture)
                    h = [max(v) for v in d.getdata()]
                    out[name].update(most=max(h), over_8=sum(v > 8 for v in h))
                else:
                    out[name]['other'] = f'{old.size[0]} columns'
            print(name, out[name], flush=True)

        def go(item, scene):
            c.touch(32 + 64 * item, 120)
            c.dialogs()
            c.calm(scene, 180)
        if a.fight:
            go(1, 'map')
            for n, fight in enumerate(a.fight):
                c.ask_fight(fight)
                c.wait(lambda s: s['stage'] == 2 and s['scene'] == 'fight', 180)
                shot(f'fight-{n}')
                c.press('START', after=2)
                shot(f'pause-{n}')
                c.press('B', after=1)
        else:
            shot('dojo')
            go(1, 'map'); shot('map')
            c.press('START', after=1); shot('roll'); c.press('B', after=1)
            go(2, 'shop'); shot('shop')
            c.press('R', after=1); shot('shop-armor')
            go(3, 'profile'); shot('profile')
            c.press('R', after=1); shot('profile-moves')
        c.save('report.json', out)
    print('FAIL ' + '; '.join(bad) if bad else 'PASS')
    return bool(bad)


if __name__ == '__main__':
    sys.exit(main())
