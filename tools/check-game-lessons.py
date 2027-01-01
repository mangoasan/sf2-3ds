#!/usr/bin/env python3
"""The lessons of a new player with the buttons only, up to the first fight of Lynx's men: moving, strikes, the fight with the disciple,
the knives, the map. In Russian. Emulator, not a console."""
import argparse
import time

from sf2_console import Console
from sf2_recovery import ROOT, sha256


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--app', default=ROOT / 'build/fighter-preview')
    args = parser.parse_args()
    story = []
    with Console(args.app, 'lessons') as c:
        c.wait(lambda s: s['scene'] == 'film' and not s['wanted'], 60, 'the film')
        c.press('A')
        c.calm('dojo', 60)
        c.wait(lambda s: s['window'] == 'dialog', 15, 'the sensei')
        story += c.dialogs()
        c.touch(32 + 64 * 4, 120)                               # Russian
        c.wait(lambda s: s['window'] == 'settings', 10)
        c.press('DOWN'); c.press('DOWN'); c.press('A')
        c.press('B', after=.6)
        if c.read()['language'] != 'rus':
            raise RuntimeError('the language did not change')
        c.hold(stick=(1, 0))
        c.wait(lambda s: s['tutorial'] == 2, 15, 'the lesson of strikes')
        c.rpc.set_input()
        for n in range(80):                                     # five strikes that land
            s = c.read()
            if s['tutorial'] != 2:
                break
            apart = s['enemy_x'] - s['player_x']
            if abs(apart) > 100:
                c.press(stick=(1 if apart > 0 else -1, 0), seconds=.12, after=.2)
            else:
                c.press('A' if n % 2 else 'B', after=.35)
            if n == 6:
                c.picture('01-strikes')
        c.wait(lambda s: s['window'] == 'dialog', 20, 'the invitation to fight')
        c.picture('02-invitation')
        story += c.dialogs()
        fights = 0
        while True:                                             # a defeat: the sensei sends the player again
            c.calm('fight', 60)
            fights += 1
            won = c.fight(picture='03-disciple')
            s = c.calm('dojo', 60)
            if won:
                break
            if fights == 6:
                raise RuntimeError('the disciple is too strong for the bot')
            c.wait(lambda s: s['window'] == 'dialog' or s['scene'] == 'fight', 20, 'the second try')
            c.dialogs()
        story.append(f'fights with the disciple: {fights}')
        s = c.read()
        if s['money'] < 70 or s['experience'] != 10 or s['tutorial'] != 5:
            raise RuntimeError(f'the reward: {s}')
        story.append(f'money {s["money"]}')
        c.picture('04-to-shop')
        c.touch(32 + 64 * 2, 120)
        c.calm('shop', 60)
        time.sleep(.5)
        c.picture('05-shop')
        money = c.read()['money']
        for buy in (False, True):                               # the window that asks: no, then yes
            for tries in range(1, 6):                           # on a busy Mac one press can fall between two frames
                c.press('A', seconds=.12, after=.5)
                if c.read()['window'] == 'dialog':
                    break
            else:
                raise RuntimeError('the shop did not ask before the purchase')
            story.append(f'presses on the price: {tries}')
            c.picture('05-sure')
            c.press('A' if buy else 'B', after=.6)
            s = c.read()
            if s['money'] != money - 50 * buy:
                raise RuntimeError(f'the knives, answer {buy}: {s}')
        c.picture('06-bought')
        c.wait(lambda s: s['window'] == 'dialog', 20, 'the advice about Lynx')
        story += c.dialogs()
        c.touch(32 + 64, 120)
        c.calm('map', 60)
        c.wait(lambda s: s['tutorial'] == 9, 10, 'the lesson of the map')
        c.picture('07-map')
        for tries in range(1, 6):                               # on a busy Mac one press can fall between two frames
            c.press('A', seconds=.12, after=1)
            if c.read()['window'] == 'dialog':
                break
        c.wait(lambda s: s['window'] == 'dialog', 20, 'Lynx')
        story.append(f'presses on the fight button: {tries}')
        c.picture('08-lynx')
        story.append(c.read()['dialog'])
        c.press('A', after=.3)
        story.append(c.read()['dialog'])
        c.press('A')
        s = c.wait(lambda s: not s['wanted'] and (s['scene'] == 'fight' or s['window'] == 'dialog'), 60, 'the first fight of the act')
        time.sleep(1)
        c.picture('09-first-fight')
        if s['scene'] != 'fight':                               # not in this build: the game says so and lets the player go on
            story.append('the first fight is not in the build: ' + s['dialog'])
            c.press('A', after=.6)
            s = c.calm('map', 20)
            if s['window'] or s['tutorial'] != 9:
                raise RuntimeError(f'the player cannot go on: {s}')
        else:
            story.append('the first fight of the act begins')
        c.save('report.json', dict(status='PASS', app_sha256=sha256((c.folder / 'sf2-fighter-preview.3dsx').read_bytes()), story=story, last=c.read()))
    print('\n'.join(story))


if __name__ == '__main__':
    main()
