#!/usr/bin/env python3
"""The achievements of the port (engine/src/achievements.c) over Achievements.xml and <AchievementCounter> of internalSettings.xml; ASan, UBSan.

Every attribute and condition of the counters must be known; every icon and word must exist. Then fights of chance go through the program and
through a second reading of the rules here, written from the same XML: the counts, the popups and their order, the achievements, the rows of the
page must be equal. Saves go out and in, a save of version 1 too. The rules are read in the code of the original (docs/ACHIEVEMENTS.md); the
original is not run here."""
import hashlib
import random
import re
import subprocess
import tempfile
from pathlib import Path

import sf2_data_files as D
import sf2_game_files
import sf2_ui_assets
from sf2_recovery import ROOT

KNOWN = {'Name', 'Type', 'Value', 'EclipseMode', 'CounterSpan', 'OnFightEnd', 'Animation', 'Weapon', 'Fight', 'MinDifficulty', 'MaxDifficulty'}
BOSSES = ('BOSSES', 'BOSSES_REPLAYABLE', 'FINAL_BATTLE_TITAN')
NAMES = (['Kick', 'Unarmed'], ['Arms', 'Unarmed'], ['Unarmed'], ['Melee'], ['Kick'])


class Model:
    def __init__(self, counters, lists):
        self.counters, self.lists = counters, lists
        self.total, self.given, self.won = {}, {}, set()

    def fight(self, name, kind, weapon, last, eclipse, difficulty):
        self.name, self.kind, self.weapon, self.last, self.difficulty = name, kind, weapon, last, difficulty
        self.here = [c for c in self.counters if c.get('EclipseMode') in (None, str(eclipse))]
        self.n, self.broken = {c.get('Name'): 0 for c in self.here}, set()
        self.told, self.queue, self.struck, self.shocked, self.clean = set(self.given), [], False, False, True

    def add(self, test):
        for c in self.here:
            if not test(c) or any((b.get('Type') == self.kind) == (b.get('Not') == '1') for b in c.findall('Battle')):
                continue
            if not float(c.get('MinDifficulty', '-inf')) < self.difficulty < float(c.get('MaxDifficulty', 'inf')) and (c.get('MinDifficulty') or c.get('MaxDifficulty')):
                continue
            self.n[c.get('Name')] += 1
            if c.get('CounterSpan') != 'Fight':
                self.tell(c)

    def tell(self, c):
        before, found = self.total.get(c.get('Name'), 0), None
        now = before + self.n[c.get('Name')]
        for a in self.lists.get(c.get('Name'), ()):
            need = int(a.get('CounterValue'))
            if before <= need <= now and a.get('Name') not in self.told:
                self.told.add(a.get('Name'))
                found = a
        if found is not None:
            self.queue.append(found)

    def type(self, word):
        return lambda c: (c.get('Type') or c.get('Name')) == word

    def hit(self, mine, first, head, block, shock, disarm, fatal, names):
        if not mine:
            self.struck, self.shocked = True, self.shocked or shock
            if not block:
                self.broken.add('BlockedRound')
            return
        if first and not block:
            self.add(self.type('FirstHits'))
        if disarm:
            self.add(self.type('Disarm'))
        for c in self.here:
            if c.get('Type') == 'RestrictedAnimation' and (c.get('Animation') not in names or c.get('Weapon', self.weapon) != self.weapon):
                self.broken.add(c.get('Name'))
        if fatal:
            self.add(lambda c: c.get('Type') == 'RestrictedAnimation' and c.get('Name') not in self.broken)
            if head:
                self.add(self.type('HeadHitRound'))
            self.add(lambda c: c.get('Name') == 'BlockedRound' and self.struck and 'BlockedRound' not in self.broken)

    def reach(self, word, number):
        self.add(lambda c: c.get('Type') == word and float(c.get('Value')) <= number)

    def round(self, won, perfect, health, seconds):
        if won:
            self.add(lambda c: c.get('Type') == 'RoundQuicker' and seconds <= float(c.get('Value')))
            self.reach('RoundLonger', seconds)
            self.add(lambda c: c.get('Type') == 'HealthRemained' and health <= float(c.get('Value')))
            if perfect:
                self.add(self.type('PerfectRound'))
            if self.shocked:
                self.add(self.type('ShockWin'))
        self.clean = self.clean and bool(won)
        self.struck = self.shocked = False
        self.broken -= {c.get('Name') for c in self.here if c.get('CounterSpan') == 'Round'}

    def end(self, won, beaten, rounds, cap):
        if not won:
            self.add(self.type('Losses'))
        else:
            if self.kind in BOSSES:
                self.add(self.type('BossWin' if self.last else 'BodyguardsWin'))
                if self.last and self.clean:
                    self.add(self.type('BossNoLose'))
            elif self.last and self.kind in ('TOURNAMENT', 'CHALLENGE'):
                self.add(self.type({'TOURNAMENT': 'TournamentsBeaten', 'CHALLENGE': 'ChallangesBeaten'}[self.kind]))
            self.add(lambda c: c.get('Type') == 'FightBeaten' and c.get('Fight') == self.name)
            self.add(lambda c: c.get('Type') == 'WinBattle' and all(w.get('Name') in self.won | {self.name} for w in c.findall('WinBattle')))
            self.add(self.type('DifficultyWin'))
        if cap:
            self.add(self.type('MaximumLevel'))
        if self.kind in ('SURVIVAL', 'SURVIVE'):
            self.reach('SurvivalRounds', beaten)
        for c in self.here:
            if c.get('CounterSpan') == 'Fight' and not any((b.get('Type') == self.kind) == (b.get('Not') == '1') for b in c.findall('Battle')):
                self.n[c.get('Name')] = int(self.n[c.get('Name')] == rounds)
                self.tell(c)

    def close(self):
        new = 0
        for c in self.here:
            name = c.get('Name')
            if not self.n[name]:
                continue
            self.total[name] = 1 if c.get('Type') == 'WinBattle' else self.total.get(name, 0) + self.n[name]
            for a in self.lists.get(name, ()):
                if int(a.get('CounterValue')) <= self.total[name] and a.get('Name') not in self.given:
                    self.given[a.get('Name')] = 0
                    new += 1
        return new

    def popups(self):
        out = [(-int(a.get('Priority')), -i, a.get('Name')) for i, a in enumerate(self.queue)]
        return [name for _, _, name in sorted(out)]

    def rows(self):
        out = []
        for name, all_of in self.lists.items():
            value = self.total.get(name, 0)
            for a in all_of:
                need, mine = int(a.get('CounterValue')), a.get('Name') in self.given
                if not mine and a.get('Hidden') == '1':
                    continue
                out.append(f'{a.get("Name")}:{need if mine else min(need, value)}/{need}:{int(mine)}{self.given.get(a.get("Name"), 0)}')
                if not mine and value < need:
                    break
        return out


def check_data(counters, root):
    names = [c.get('Name') for c in counters]
    if len(set(names)) != len(names):
        raise SystemExit('a counter stands twice')
    for c in counters:
        if set(c.attrib) - KNOWN or {n.tag for n in c} - {'Battle', 'WinBattle'}:
            raise SystemExit(f'{c.get("Name")}: something new in it: {c.attrib}')
    words = {language: sf2_ui_assets.words(language) for language in ('rus', 'eng')}
    for c in root:
        if c.get('Name') not in names:
            raise SystemExit(f'{c.get("Name")} is not counted')
        needs = [int(a.get('CounterValue')) for a in c]
        if needs != sorted(needs):
            raise SystemExit(f'{c.get("Name")}: not in the order of CounterValue')
        for a in c:
            if not (sf2_ui_assets.ART / f'image/achievements/{a.get("Icon")}.png').exists():
                raise SystemExit(f'{a.get("Name")}: no picture {a.get("Icon")}')
            for language, table in words.items():
                for key in (a.get('Name'), a.get('Description').split('{')[0], *re.findall(r'\{%(.*?)\}', a.get('Description'))):
                    if key not in table:
                        raise SystemExit(f'{key}: no word in {language}')


def main():
    data = sf2_game_files.achievements()
    counters, root = list(data.find('AchievementCounter')), data.find('Achievements')
    lists = {c.get('Name'): list(c) for c in root}
    check_data(counters, root)
    stages = D.load_xml(sf2_game_files.TABLES / 'stages.xml')
    fights = []
    for z in stages.find('Zones'):
        for b in z.findall('Battle'):
            of = [f.get('Name') for f in b.findall('Fight')]
            fights += [(f'{z.get("Name")}|{b.get("Name")}|{n}', b.get('Type'), int(n == of[-1])) for n in of]
    named = {c.get('Fight') for c in counters if c.get('Fight')} | {w.get('Name') for c in counters for w in c.findall('WinBattle')}
    absent = sorted(named - {f[0] for f in fights})
    special = [f for f in fights if f[0] in named]
    dice, model, script, want = random.Random(19), Model(counters, lists), [], []

    def say(*words):
        script.append(' '.join(str(w) for w in words))

    for n in range(900):
        name, kind, last = special[n // 3 % len(special)] if n % 3 == 0 else dice.choice(fights)
        sure = n % 3 == 0 and n // 3 < 2 * len(special)     # every named fight is won once in both modes
        eclipse = n // 3 // len(special) if sure else int(dice.random() < .3)
        weapon, hard = dice.choice(('Fists', 'WEAPON_KNIVES')), dice.choice((0, 1, 1.3, 2, 2.6, 4, 5.2, 9))
        say('fight', name, kind, weapon, last, eclipse, hard)
        model.fight(name, kind, weapon, last, eclipse, hard)
        gauntlet = kind in ('SURVIVAL', 'SURVIVE')
        rounds, wins, beaten, style = 10 if gauntlet else dice.choice((1, 2, 3)), [0, 0], 0, dice.choice(NAMES)
        while wins[0] < rounds and wins[1] < (1 if gauntlet else rounds):
            for k in range(dice.randrange(1, 7)):
                hit = [int(dice.random() < p) for p in (.75, .2 if k else .9, .25, .2, .06, .05, 0)]
                names = style if dice.random() < .93 else dice.choice(NAMES)
                say('hit', *hit, ','.join(names)); model.hit(*hit, names)
                if dice.random() < .2:
                    many = dice.randrange(3, 12); say('combo', many); model.reach('ComboCount', many)
                if dice.random() < .1:
                    level = dice.randrange(0, 6); say('style', level); model.reach('Style', level)
            won = int(sure or dice.random() < (.9 if gauntlet else .7))
            if won and dice.random() < .95:
                hit = [1, 0, dice.randrange(2), int(dice.random() < .1), 0, 0, 1]
                say('hit', *hit, ','.join(style)); model.hit(*hit, style)
            end = won, dice.randrange(2), dice.choice((.02, .09, .2, .7, 1)), dice.choice((5, 10, 11, 60, 90, 95))
            say('round', *end); model.round(*end)
            wins[not won] += 1
            beaten += won
            if not sure and dice.random() < .01:
                break                                       # a surrender: the counts of its rounds stay (0x4a409058)
        else:
            end = int(wins[0] == rounds), beaten, rounds, int(dice.random() < .01)
            say('end', *end); model.end(*end)
            if end[0]:
                say('won', name, 1, 0)
                model.won.add(name)                         # the fight counts itself in the account after the counters were asked
        say('popups'); want.append(' '.join(['popups', *model.popups()]))
        say('close'); want.append(f'new {model.close()}')
        if model.given and dice.random() < .2:
            one = dice.choice(sorted(model.given))
            row = next(a for a in root.iter('Achievement') if a.get('Name') == one)
            bonus, model.given[one] = (0 if model.given[one] else int(row.get('BonusPrize'))), 1
            say('take', one); want.append(f'take {int(bonus > 0)} {bonus} {sum(not t for t in model.given.values())}')
        if n % 25 == 0:
            say('rows'); want.append(' '.join(['rows', *model.rows()]))
            say('save'); want.append('save')
    say('dump')
    want += [('counters', model.total), ('feats', model.given)]
    progress = D.load_xml(sf2_game_files.TABLES / 'CharacterProgress.xml')
    last = progress.find('Thresholds').findall('Threshold')[-1]
    before = progress.find('Thresholds').findall('Threshold')[-2]
    for level, has, gain, answer in ((int(before.get('Level')), 0, int(before.get('Exp')), 1), (int(before.get('Level')), 0, int(before.get('Exp')) - 1, 0), (1, 0, 10 ** 9, 0), (int(last.get('Level')), 0, 10 ** 9, 0)):
        say('cap', level, has, gain); want.append(f'cap {answer}')
    say('old'); want.append('old')
    say('dump'); want += [None, None]
    say('full'); want.append('full')

    with tempfile.TemporaryDirectory(prefix='sf2-feats-') as d:
        d = Path(d)
        D.write_tree(d / 'achievements.sf2', data)
        D.write_tree(d / 'stages.sf2', stages)
        D.write_tree(d / 'progress.sf2', progress)
        subprocess.run(['clang', '-std=c11', '-g', '-O1', '-Wall', '-Wextra', '-Werror', '-fsanitize=address,undefined', '-fno-sanitize-recover=all', '-I', ROOT / 'engine/include',
                        ROOT / 'engine/tests/test_achievements.c', *(ROOT / f'engine/src/{s}.c' for s in ('achievements', 'account', 'data_tree')), '-o', d / 't'], check=True)
        run = subprocess.run([d / 't', d], input='\n'.join(script) + '\n', capture_output=True, text=True)
    if run.returncode:
        raise SystemExit(f'exit {run.returncode} {run.stderr[-2500:]} {run.stdout[-500:]}')
    got = run.stdout.splitlines()
    if len(got) != len(want):
        raise SystemExit(f'{len(got)} answers, {len(want)} expected')
    largest, proved = '', []
    for n, (a, b) in enumerate(zip(got, want)):
        if isinstance(b, tuple):
            same = a.split()[0] == b[0] and {k: int(v) for k, v in (x.split('=') for x in a.split()[1:])} == {k: v for k, v in b[1].items()}
        elif b in ('save', 'full'):
            same, largest = a.startswith(b + ' '), a
        elif b == 'old':
            same = a.split()[1] != '0' and a.split()[2] == '0'
        elif b is None:
            same = True
            proved.append(a)
        else:
            same = a == b
        if not same:
            raise SystemExit(f'answer {n}: {a}\nexpected: {b}')
    # A save of version 1: the beaten fights, the defeats and the whole battles that its fights prove.
    adopted = dict(x.split('=') for x in proved[0].split()[1:])
    for c in counters:
        if c.get('Type') == 'FightBeaten' and c.get('EclipseMode') != '1' and (c.get('Name') in adopted) != (c.get('Fight') in model.won):
            raise SystemExit(f'{c.get("Name")} of an old save: {adopted.get(c.get("Name"))}')
    never = sorted(c.get('Name') for c in counters if c.get('Name') not in model.total)
    if never != ['DailyBeaten', 'Enchantments', 'HeadKick'] or absent:      # docs/ACHIEVEMENTS.md, 6: nothing feeds them
        raise SystemExit(f'counters that no fight moved: {never}; fights the XML has not: {absent}')
    print(f'{len(counters)} counters, {sum(map(len, lists.values()))} achievements, 900 fights of chance: {len(model.total)} counters moved, {len(model.given)} achievements given; not moved {never}; '
          f'{largest}; result {hashlib.sha256(run.stdout.encode()).hexdigest()}')


if __name__ == '__main__':
    main()
