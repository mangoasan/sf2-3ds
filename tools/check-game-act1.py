#!/usr/bin/env python3
"""The story of act 1 from the end of the lessons to the map of act 2, with the buttons: every bodyguard, the whole Tournament, Survival, the
duel, Lynx, and every dialog, shop visit and stranger the quests bring in between; one new start of the program on the way.

No fight is played: each begins, loads its files and ends at once with a victory (sf2_app_request "+"); --play plays them with the buttons
against an opponent with 1% of health. So this checks the story, the rewards, the levels, the locks and the memory, not the fights: those have
tools/check-game-battles.py and the comparisons with the original. Emulator, not a console."""
import argparse
import json
import random
import time
import traceback
from pathlib import Path

import sf2_data_files
import sf2_ui_assets
from sf2_console import Console, make_save
from sf2_recovery import ROOT, sha256

WORDS = ('language=rus', 'film=1', 'tutorial=MAP', 'level=1', 'exp=10', 'money=26', 'item=WEAPON_KNIVES:100', 'wear=Weapon:WEAPON_KNIVES')
T, L = 'ZONE_1|Tournament|', 'ZONE_1|BOSS_LYNX|'
ORDER = [L] + [T] * 4 + [L] + [T] * 4 + [L, 'ZONE_1|Survival|', 'ZONE_1|Duel|'] + [T] * 6 + [L] + [T] * 5 + [L] + [T] * 5 + [L]


def challenges(zone=1):
    """First lines of the windows with FIGHT on the middle button: a Stranger offers the shop on the right, and that is no answer to him."""
    words, out = sf2_ui_assets.words('rus'), []
    for part in (f'quest_extensions/zone_{zone}/story.xml', 'quests.xml'):
        for d in sf2_data_files.load_xml(sf2_ui_assets.TABLES / part).iter('Dialog'):
            line = d.find('Line')
            if line is not None and any(b.get('Type') == 'Middle' and b.get('Text') == 'dlgStoryBtnFight' for b in d.findall('Button')):
                out.append(words.get(line.get('Text', '').split('{')[0], ''))
    return tuple(sorted({w for w in out if w}))


class Walk:
    def __init__(self, c, story, strikes=False, zone=1):
        self.strikes = strikes
        self.c, self.story, self.fights, self.memory, self.lowest = c, story, {}, [], 1 << 30
        self.middle = challenges(zone)
        self.sections = ('weapon', 'armour', 'helmet')      # of the shop, what train() looks at

    def tell(self, text):
        self.story.append(text)
        print(text, flush=True)

    def settle(self):
        """Answers everything the quests bring, fights included, until the map is calm."""
        c = self.c
        for _ in range(60):
            for line in c.dialogs(most=80, middle=self.middle):
                self.tell('   ' + line)
            s = c.calm(timeout=90)
            self.lowest = min(self.lowest, s['linear_free'])
            if s['scene'] == 'fight':
                self.play()
                continue
            if s['scene'] != 'map':
                self.tell(f'   in the {s["scene"]}')
                if s['scene'] == 'shop':
                    self.buy()
                c.touch(32 + 64, 120)
                c.rest(.6)
                continue
            c.rest(1)                                       # a quest may wait some frames before it speaks
            s = c.read()
            if s['scene'] == 'map' and not s['window'] and not s['wanted']:
                self.memory.append((sum(map(len, self.fights.values())), s['linear_free'], s['heap_used']))
                return s
        raise RuntimeError('the quests do not let the player go')

    def buy(self):
        """What the shop offers on its own, if the money is there."""
        c = self.c
        before = c.read()['money']
        c.press('A', after=.5)
        if c.read()['window'] == 'dialog':
            c.press('A', after=.6)
        if c.read()['money'] != before:
            self.tell(f'   bought for {before - c.read()["money"]}')

    def play(self):
        c = self.c
        if self.strikes:
            a = c.wait(lambda s: s['stage'] == 2 or s['scene'] != 'fight', 60, 'the start of the fight')
            won = c.fight(easy=True, timeout=600)
        else:
            a, won = c.win(), True
        name = a['fight']
        s = c.calm(timeout=90)
        self.fights.setdefault(name, []).append(won)
        self.tell(f'{name}: {"won" if won else "lost"}, level {s["level"]}, money {a["money"]} -> {s["money"]}, rubies {s["bonus"]}')
        return won

    def train(self):
        """What a player does who has lost: learns the perks that wait, then buys or upgrades a weapon, an armour and a helmet, the strongest
        his money and his level allow. Nothing weaker than what he wears."""
        c = self.c
        c.touch(32 + 64 * 3, 120)
        c.dialogs(middle=self.middle)
        if c.calm(timeout=60)['scene'] == 'profile':
            for _ in range(3):
                c.press('A', after=.35)
        c.touch(32 + 64 * 2, 120)
        c.dialogs(middle=self.middle)
        if c.calm(timeout=60)['scene'] != 'shop':
            return
        for tab, what in enumerate(self.sections):
            if tab:
                c.press('R', after=.3)
            last = -1
            while c.read()['shop_row'] != last:                 # the strongest stands at the end
                last = c.read()['shop_row']
                c.press('DOWN', after=.05)
            for _ in range(30):
                s = c.read()
                worn, bought = s['shop_state'] & 2, False
                if not s['shop_state'] & 4 and (worn or not s['shop_state'] & 1):
                    c.press('A', after=.45)
                    if c.read()['window'] == 'dialog':
                        c.press('A', after=.5)
                    c.dialogs(middle=self.middle)
                    now = c.calm(timeout=60)
                    bought = now['money'] < s['money']
                    if bought:
                        self.tell(f'   trained: {"upgraded" if worn else "bought"} a {what} for {s["money"] - now["money"]}')
                    if now['scene'] != 'shop':
                        return
                if bought:
                    continue                                    # the next step of the same thing
                if worn or s['shop_row'] % 100 == 0:            # shop_row: section * 100 + row
                    break
                c.press('UP', after=.1)

    def choose(self, battle):
        """The battle by the cross. The lesson of the eclipse waits for its button first: A presses the sun, its words go on, and he looks again."""
        if self.find(battle):
            return True
        self.c.press('A', after=1)
        for _ in range(4):
            if self.c.read()['scene'] != 'map':
                return False
            self.c.dialogs(middle=self.middle)
            self.c.rest(.4)
        return self.find(battle)

    def find(self, battle):
        c = self.c
        for _ in range(6):                                      # a quest may have led to the map of another act (the lesson of the eclipse): back with L and R
            here = c.read()['focus']
            if here[:6] == battle[:6] or not here.startswith('ZONE_'):
                break
            c.press('L' if here[5] > battle[5] else 'R', after=1.5)
            c.calm('map')
            c.dialogs(middle=self.middle)
        ways = random.Random(battle)                            # every point can be reached with the cross, but no fixed circle of presses meets all of them, least with the sun among them
        for n in range(90):
            if c.read()['focus'] == battle:
                return True
            c.press(ways.choice(('UP', 'DOWN', 'LEFT', 'RIGHT')))
            c.rest(.05)
        return c.read()['focus'] == battle


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--app', default=ROOT / 'build/fighter-preview')
    parser.add_argument('--speed', type=int, default=400, help='percent of the pace of a console')
    parser.add_argument('--play', action='store_true', help='strike with the buttons instead of the victory at once')
    args = parser.parse_args()
    save = make_save(args.app, ROOT / 'build/fighter-preview/checks/act1.sf2', *WORDS)
    story, missed, fights, defeats, status = [], [], {}, {}, 'FAIL'
    try:
        order, start = list(ORDER), dict(save=save, speed=args.speed)
        while order:
            with Console(args.app, 'act1', **start) as c:
                start = dict(fresh=False, speed=args.speed)
                w = Walk(c, story, args.play)
                c.calm('dojo', 90)
                w.settle()
                c.picture(f'map-{len(ORDER) - len(order):02d}')
                again = len(order) > len(ORDER) // 2            # the second half after a new start of the program
                while order and not (again and len(order) <= len(ORDER) // 2):
                    battle = order.pop(0)
                    if not w.choose(battle):
                        missed.append(f'{battle} is not on the map before {len(order)} more')
                        w.tell(missed[-1])
                        continue
                    before, lost = c.read()['fights'], defeats.get(battle, 0)
                    c.press('A', seconds=.12, after=.8)
                    quiet = 0                                   # one quest may speak after another: the fight or three seconds of silence end it
                    while quiet < 15:
                        for line in c.dialogs(middle=w.middle):
                            w.tell('   ' + line)
                            quiet = 0
                        s = c.calm(timeout=90)
                        if s['scene'] == 'fight':
                            break
                        c.rest(.2)
                        quiet += 1
                    if s['scene'] != 'fight':
                        missed.append(f'{battle}: no fight began, {s["scene"]} {s["focus"]}')
                        w.tell(missed[-1])
                        w.settle()
                        continue
                    won = w.play()
                    w.settle()
                    defeats[battle] = 0 if won else lost + 1
                    if not won:                                 # he learns and buys, and tries again
                        if lost + 1 >= 6:
                            missed.append(f'{battle}: lost {lost + 1} times one after another, trained every time')
                            w.tell(missed[-1])
                        else:
                            order.insert(0, battle)
                        w.train()
                        w.settle()
                    if c.read()['fights'] == before:
                        missed.append(f'{battle}: no fight was counted')
                last = c.read()
                c.picture(f'end-{len(ORDER) - len(order):02d}')
                for name, results in w.fights.items():
                    fights.setdefault(name, []).extend(results)
                w.tell(f'memory of the map (fights, linear free, heap used): {w.memory}; the least free: {w.lowest}')
                for step in (1,):                               # act 2 must be open: R goes to its map
                    if not order:
                        c.press('R', after=1.5)
                        c.calm('map')
                        c.rest(1)
                        c.picture('act-2')
                        s = c.read()
                        w.tell(f'after R the focus is {s["focus"]}')
                        if not s['focus'].startswith('ZONE_2'):
                            missed.append('the map of act 2 is not open')
        status = 'PASS' if not missed else 'FAIL'
    except Exception:
        missed.append(traceback.format_exc()[-1500:])
    path = ROOT / 'build/fighter-preview/checks/act1/report.json'
    path.write_text(json.dumps(dict(status=status, speed=args.speed, played=args.play, app_sha256=sha256((Path(args.app) / 'sf2-fighter-preview.3dsx').read_bytes()), missed=missed, fights=fights, story=story),
                               indent=1, ensure_ascii=False, default=str) + '\n')
    print(f'{status}: {sum(map(len, fights.values()))} fights, {len(fights)} different')
    print('\n'.join(missed))
    raise SystemExit(status != 'PASS')


if __name__ == '__main__':
    main()
