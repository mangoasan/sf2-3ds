#!/usr/bin/env python3
"""What the player brings into a fight (engine/src/fight_player.c) against CharacterProgress.xml and list.xml, read here by another parser: 300
players of a random level with random items and upgrades. ASan, UBSan. The sum itself (0x4a6d559c) is compared with the original in
tools/verify-fight-attributes.py, if it is there; here are only the numbers that go into it."""
import concurrent.futures
import hashlib
import random
import subprocess
import tempfile
from pathlib import Path

import sf2_data_files as D
import sf2_game_files
from sf2_recovery import ROOT

SLOTS = ('Skeleton', 'Armor', 'Helm', 'Weapon', 'Ranged', 'Magic')
SOURCES = ('fight_player', 'shop', 'account', 'data_tree', 'quest')


def main():
    progress, root = D.load_xml(sf2_game_files.TABLES / 'CharacterProgress.xml'), D.load_xml(sf2_game_files.TABLES / 'list.xml')
    start, gain = progress.find('StartingAttributes'), progress.find('LevelAttributeGain')
    names = list(start.attrib)
    lists = {u.get('Name'): u for u in root.find('UpgradeList')}
    rows = {s: [i for i in root.find('Items') if i.get('Type') == s and not i.get('ShopHide')] for s in SLOTS[1:]}

    def steps(item):
        own = item.find('Upgrades')
        if own is None:
            return []
        return list(lists[own.get('Template')] if own.get('Template') else own)

    def value(item, upgrade, name):
        if upgrade > int(item.get('UpgradeLevel', 0)):
            for u in steps(item):
                if int(u.get('UpgradeLevel')) == upgrade:
                    return int(u.get(name, 0))
        return int(item.get(name, 0))

    chance, digest = random.Random(19382), hashlib.sha256()
    with tempfile.TemporaryDirectory(prefix='sf2-player-') as d:
        d = Path(d)
        sf2_game_files.prepare(d, ratings=False)
        subprocess.run(['clang', '-std=c11', '-g', '-O1', '-Wall', '-Wextra', '-Werror', '-fsanitize=address,undefined', '-fno-sanitize-recover=all', '-I', ROOT / 'engine/include',
                        ROOT / 'engine/tests/test_fight_player.c', *(ROOT / f'engine/src/{s}.c' for s in SOURCES), '-o', d / 't'], check=True)
        jobs = []
        for _ in range(300):
            level, worn = chance.randint(1, 52), {}
            for slot in SLOTS[1:]:
                if chance.random() < 0.8:
                    item = chance.choice(rows[slot])
                    worn[slot] = item, chance.choice([int(item.get('UpgradeLevel', 0)), *(int(u.get('UpgradeLevel')) for u in steps(item))])
            jobs.append((level, worn))

        def run(job):
            level, worn = job
            game = d / 'romfs/game'
            r = subprocess.run([d / 't', game / 'items.sf2', game / 'progress.sf2', game / 'user.sf2', str(level), *(f'{i.get("Name")}={u}' for i, u in worn.values())],
                               capture_output=True, text=True)
            if r.returncode:
                raise SystemExit(f'{level}: exit {r.returncode} {r.stdout[-300:]} {r.stderr[-1500:]}')
            got = r.stdout.splitlines()
            row = lambda element: ' '.join(f'{n}={int(element.get(n, 0))}' for n in names)
            want = [f'level {level}', 'start ' + row(start), 'gain ' + row(gain)]
            for line, text in zip(got, want):
                if line != text:
                    raise SystemExit(f'{line!r}, {text!r} expected')
            for slot, line in zip(SLOTS, got[3:]):
                if slot in worn and line != f'{worn[slot][0].get("Name")} ' + ' '.join(f'{n}={value(*worn[slot], n)}' for n in names):
                    raise SystemExit(f'{slot}: {line}')
            if len(got) != 9:
                raise SystemExit(f'{len(got)} lines')
            return r.stdout
        stages, lent = D.load_xml(sf2_game_files.TABLES / 'stages.xml'), 0
        kinds = {i.get('Name'): i.get('Type') for i in root.find('Items')}

        def choices(rules):
            """Slot -> names a fight can put on the player; every rule of act 1 and 2 gives one slot."""
            out = {}
            for r in rules:
                names_of = [c for c in r.iter('EquipItem')] if r.tag in ('RandomRule', 'ComplexRule', 'EquipItem') else []
                if r.get('Eclipse') == '1':
                    continue
                for c in names_of:
                    if c.get('ApplyTo', 'Player') != 'Bot' and c.get('Eclipse') != '1':
                        out.setdefault(kinds[c.get('Name')], set()).add(c.get('Name'))
            return out
        for zone in stages.find('Zones'):
            for battle in zone.findall('Battle') if zone.get('Name') in ('ZONE_1', 'ZONE_2') else ():
                for fight in battle.findall('Fight'):
                    want = choices([*battle.findall('Rules/*'), *fight.findall('Rules/*')])
                    if not want:
                        continue
                    name = '|'.join((zone.get('Name'), battle.get('Name'), fight.get('Name')))
                    r = subprocess.run([d / 't', d / 'romfs/game/stages.sf2', d / 'romfs/game/items.sf2', name, '7'], capture_output=True, text=True)
                    if r.returncode:
                        raise SystemExit(f'{name}: exit {r.returncode} {r.stderr[-1500:]}')
                    seen = {}
                    for line in r.stdout.splitlines():
                        for slot, item in zip(SLOTS, line.split()[1:]):
                            if item != '-':
                                seen.setdefault(slot, set()).add(item)
                    if any(not items <= want.get(slot, set()) for slot, items in seen.items()) or set(seen) != set(want) or \
                            any(len(seen[s]) < min(len(want[s]), 3) for s in want):
                        raise SystemExit(f'{name}: {seen}, {want} expected')
                    lent += 1
                    digest.update(r.stdout.encode())
        with concurrent.futures.ThreadPoolExecutor(3) as pool:
            for text in pool.map(run, jobs):
                digest.update(text.encode())
    print(f'300 players, {sum(len(w) for _, w in jobs)} items, {len(names)} attributes; {lent} fights lend things; result {digest.hexdigest()}')


if __name__ == '__main__':
    main()
