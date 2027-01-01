#!/usr/bin/env python3
"""Every fight the build has, one after another, from the map: it opens, both fighters act for some seconds, strikes land, nothing fails, the
memory comes back. The name of a fight is written into the program (sf2_app_request), so the quests before it are not played here.

The player wears what a player of that level could wear. Emulator, not a console; a picture of every fight is kept for the eye."""
import argparse
import json
import time
from pathlib import Path

from sf2_console import Console, make_save
from sf2_recovery import ROOT, sha256

WORDS = ('language=rus', 'film=1', 'tutorial=END', 'level=8', 'exp=0', 'money=5000', 'item=WEAPON_KNIVES:100', 'win=ZONE_1|BOSS_LYNX|1', 'battle=ZONE_1|Tournament',
         'focus=ZONE_1|Tournament|', 'set=Title_Assistant:characterMay', 'set=Avatar_Assistant_1:character_may_1', 'set=StrangerTriggerLevel:99')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--app', default=ROOT / 'build/fighter-preview')
    parser.add_argument('--only', default='', help='a part of the name')
    parser.add_argument('--zone', default='ZONE', help='the beginning of the zone: ZONE_2')
    parser.add_argument('--level', type=int, default=8, help='of the player')
    parser.add_argument('--open', action='store_true', help='each fight only opens, is seen and ends at once with a victory')
    parser.add_argument('--times', type=int, default=1)
    parser.add_argument('--easy', action='store_true', help='every opponent of a fight, with 1%% of health')
    parser.add_argument('--seconds', type=float, default=8)
    parser.add_argument('--wear', default='', help='more words of make_save, with spaces between')
    parser.add_argument('--model', default='old')
    parser.add_argument('--speed', type=int, default=400, help='percent of the pace of a console; the seconds are those of the game')
    args = parser.parse_args()
    act = json.loads((Path(args.app) / 'act.json').read_text())
    names = [f'{r["Zone"]}|{r["Battle"]}|{r["Fight"]}' for r in act['listing'] if r['Zone'].startswith(args.zone)]
    names = [n for n in names if args.only in n]
    words = [f'level={args.level}' if w.startswith('level=') else w for w in WORDS]
    save = make_save(args.app, ROOT / 'build/fighter-preview/checks/battles.sf2', *words, *args.wear.split())
    rows, memory, bad, left = {}, None, [], list(names) * args.times
    fresh, name = dict(save=save), 'the start'

    def one(c, name):
        nonlocal memory
        started, row = time.monotonic(), {}
        c.ask_fight(name)
        s = c.wait(lambda s: not s['wanted'] and (s['scene'] == 'fight' or s['window'] == 'dialog'), 90, name)
        if s['scene'] != 'fight':
            bad.append(f'{name}: {s["dialog"]}')
            c.dialogs()
            return
        row['load_s'] = round(time.monotonic() - started, 1)
        c.wait(lambda s: s['stage'] == 2, 40, f'{name}: the start')
        touches, end, places = c.read()['touches'], time.monotonic() + args.seconds * 100 / args.speed, set()
        turn = 0
        if args.open:
            c.rest(1.5)
            s = c.read()
            row.update(linear_free=s['linear_free'], heap_used=s['heap_used'], draw_ms=round(s['draw_ms'], 2))
            c.picture(name.replace('|', '_'))
            c.win()
            c.calm(timeout=90)
            c.dialogs()
            c.calm('map', 60)
            rows[name] = row
            print(name, row, flush=True)
            return
        if args.easy:
            row['won'] = c.fight(easy=True, timeout=400, picture=name.replace('|', '_'))
            row['map'] = None
            c.calm('map', 60)
            rows[name] = row
            print(name, row, flush=True)
            return
        while time.monotonic() < end and not c.read()['over']:
            s = c.read()
            places.add(round(s['enemy_x'] / 20))
            apart = s['enemy_x'] - s['player_x']
            turn += 1
            if abs(apart) > 120:
                c.press(stick=(1 if apart > 0 else -1, 0), seconds=.1, after=.05)
            else:
                c.press('A' if turn % 2 else 'B', after=.15)
            if turn == 12:
                c.picture(name.replace('|', '_'))
        s = c.read()
        row.update(touches=s['touches'] - touches, enemy_moved=len(places), draw_ms=round(s['draw_ms'], 2), frame_ms=round(s['frame_ms'], 2),
                   player=round(s['player_health'], 3), enemy=round(s['enemy_health'], 3), linear_free=s['linear_free'], heap_used=s['heap_used'])
        if not row['touches'] or len(places) < 2:
            bad.append(f'{name}: nobody fights {row}')
        if c.read()['over']:
            c.fight()
        else:
            c.press('START', after=.5)
            c.wait(lambda s: s['window'] == 'pause', 10, 'the pause')
            c.press('LEFT'); c.press('LEFT'); c.press('LEFT'); c.press('A')      # home: the fight is given up
        c.wait(lambda s: s['wanted'] or s['scene'] != 'fight', 20, 'the way out')
        c.calm('map', 60)
        c.rest(.3)
        s = c.read()
        here = s['linear_free'], s['heap_used']
        memory = memory or here                                 # the heap keeps the files of the last fight: only the same fight compares
        row['map'] = here
        again = rows.get(name, {}).get('map', here)
        if here[0] != memory[0] or here != again:
            bad.append(f'{name}: the memory of the map {memory} -> {here}, the same fight before {again}')
            memory = here
        rows[name] = row
        print(name, row, flush=True)

    idle = 0                                                    # starts one after another that did not reach a fight
    while left and idle < 3:                                    # a fight that stops the program costs only itself
        before = len(left)
        try:
            with Console(args.app, 'battles', model=args.model, speed=args.speed, **fresh) as c:
                c.calm('dojo', 90)
                c.dialogs()
                c.touch(32 + 64, 120)
                c.calm('map', 60)
                c.dialogs()
                memory = None
                while left:
                    name = left.pop(0)
                    one(c, name)
        except RuntimeError as e:
            bad.append(f'{name}: {str(e)[:1500]}')
            print(bad[-1], flush=True)
            failed = ROOT / 'build/fighter-preview/checks/battles/failed.png'
            if failed.exists():
                failed.replace(failed.with_name(f'failed-{name.replace("|", "_")}-{len(bad)}.png'))
        idle = idle + 1 if len(left) == before else 0
        fresh = dict(fresh=False)
    bad += [f'{name}: not fought, the game does not start' for name in left]
    status = 'FAIL' if bad else 'PASS'
    (ROOT / 'build/fighter-preview/checks/battles/report.json').write_text(json.dumps(dict(status=status, app_sha256=sha256((Path(args.app) / 'sf2-fighter-preview.3dsx').read_bytes()), bad=bad, fights=rows), indent=1, ensure_ascii=False) + '\n')
    print(f'{status}: {len(rows)} of {len(names)} fights')
    print('\n'.join(bad))
    if bad:
        raise SystemExit(1)


if __name__ == '__main__':
    main()
