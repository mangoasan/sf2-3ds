#!/usr/bin/env python3
"""A fight from the map and what follows it, with the buttons: Tournament 4 (Iron) from a made save, the results, the money and the experience,
the dialogs of the quests, the shop they open, the next stage on the map, the same after a new start of the program.

The bot may win or lose; both ways are checked by what stages.xml and story.xml say. Emulator, not a console."""
import argparse
import time
from pathlib import Path

from sf2_console import Console, make_save
from sf2_recovery import ROOT, sha256

FIGHT = 'ZONE_1|Tournament|4'
WORDS = ('language=rus', 'film=1', 'tutorial=END', 'level=2', 'exp=20', 'money=240', 'item=WEAPON_KNIVES:100', 'win=ZONE_1|BOSS_LYNX|1', 'battle=ZONE_1|Tournament',
         *(f'win=ZONE_1|Tournament|{n}' for n in (1, 2, 3)), 'focus=ZONE_1|Tournament|', 'set=Title_Assistant:characterMay',
         'set=Avatar_Assistant_1:character_may_1', 'set=StrangerTriggerLevel:5')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--app', default=ROOT / 'build/fighter-preview')
    args = parser.parse_args()
    save = make_save(args.app, ROOT / 'build/fighter-preview/checks/tournament.sf2', *WORDS)
    story = []
    with Console(args.app, 'tournament', save=save) as c:
        c.calm('dojo', 90)
        s = c.read()
        if (s['save_state'], s['level'], s['money'], s['language']) != (1, 2, 240, 'rus') or s['window']:
            raise RuntimeError(f'the save was not read: {s}')
        c.touch(32 + 64, 120)
        s = c.calm('map', 60)
        if s['battles'] != 2 or s['focus'] != 'ZONE_1|Tournament|':
            raise RuntimeError(f'the map: {s}')
        c.picture('01-map')
        c.press('RIGHT', after=.3)                              # Lynx stands to the right of the Tournament: there and back, the focus follows
        other = c.read()['focus']
        c.press('LEFT', after=.3)
        if other != 'ZONE_1|BOSS_LYNX|' or c.read()['focus'] != 'ZONE_1|Tournament|':
            raise RuntimeError(f'the focus on the map: {other} {c.read()["focus"]}')
        c.press('A', after=.3)
        s = c.calm('fight', 60)
        if s['fight'] != FIGHT:
            raise RuntimeError(f'another fight: {s}')
        c.press('START', after=.4)                              # the pause stops the fight
        a = c.wait(lambda s: s['window'] == 'pause', 5, 'the pause')
        time.sleep(.5)
        c.picture('02-pause')
        c.press('START', after=.4)
        won = c.fight(picture='03-fight')
        s = c.calm('map', 60)
        time.sleep(.6)
        story.append(f'the bot {"won" if won else "lost"}: money {a["money"]} -> {s["money"]}, experience {a["experience"]} -> {s["experience"]}, level {s["level"]}')
        if won and (s['money'] < 240 + 170 or s['experience'] != 70) or not won and (s['money'] < 240 or s['experience'] != 20):
            raise RuntimeError(f'the reward: {story} {s}')
        if not won:                                             # ArmorAdvice: 150 coins are there and no armour
            s = c.wait(lambda s: s['window'] == 'dialog', 20, 'the advice of May')
            c.picture('04-advice')
        story += c.dialogs()
        s = c.calm()
        story.append(f'after the dialogs: {s["scene"]}')
        if not won and s['scene'] != 'shop':
            raise RuntimeError(f'May did not lead into the shop: {s}')
        c.picture('05-after')
        if s['scene'] == 'shop':
            c.touch(32 + 64, 120)
            c.dialogs()
            c.calm('map', 60)
        c.picture('06-map-again')
        if s['save_failures'] or c.read()['unknown'] > 8:
            raise RuntimeError(f'saving or the quests: {c.read()}')
        last = c.read()
    with Console(args.app, 'tournament', fresh=False) as c:
        c.calm('dojo', 90)
        s = c.read()
        if any(s[k] != last[k] for k in ('money', 'bonus', 'experience', 'level', 'focus')):
            raise RuntimeError(f'the progress was lost: {last} {s}')
        c.touch(32 + 64, 120)
        c.calm('map', 60)
        time.sleep(1.5)
        c.picture('07-map-next-start')
        if c.read()['window']:                                  # what May said is over: the quest must not be in the save any more
            raise RuntimeError(f'a finished quest speaks again: {c.read()}')
        c.save('report.json', dict(status='PASS', app_sha256=sha256((Path(args.app) / 'sf2-fighter-preview.3dsx').read_bytes()), story=story, last=last))
    print('\n'.join(story))


if __name__ == '__main__':
    main()
