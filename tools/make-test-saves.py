#!/usr/bin/env python3
"""Saves in front of every boss, to look at the pace on a console: make-test-saves.py FOLDER [--app BUILD_DATA]. One folder for each place with a
save.sf2 in it; the map stands on the fight, A begins it. The player wears the best his shop sells for coins at the level of the fight."""
import argparse
import importlib.util
import os
import subprocess
import sys
import tempfile
from pathlib import Path

import sf2_weapons as W
from sf2_console import make_save
from sf2_recovery import ROOT

spec = importlib.util.spec_from_file_location('act2', ROOT / 'tools/check-game-act2.py')
A = importlib.util.module_from_spec(spec)
spec.loader.exec_module(A)
SEEN = ('RangedAvailableTag:1', 'MagicAvailableTag:1', 'StrangerTriggerLevel:99', 'ShowUpgrades:1', 'DiscipleFlag:1', 'Title_Assistant:characterMay', 'Avatar_Assistant_1:character_may_1')
KINDS = {z: ('Tournament', 'Survival', 'Duel', *(('Challenge',) if z > 1 else ())) for z in A.BOSSES}


def gear(level, labels):
    out = []
    for kind in ('Weapon', 'Armor', 'Helm', 'Ranged', 'Magic'):
        rows = [(int(i.get('Level', '0')), n) for n, i in W.catalogue().items() if i.get('Type') == kind and i.get('ShopHide') != '1' and i.get('PackLabel', '') in ('', *labels)
                and (i.get('Price') or kind == 'Magic') and not i.get('PaidItem') and int(i.get('Level', '0')) <= level]
        if rows:
            out += [f'item={max(rows)[1]}:{level * 100}', f'wear={kind}:{max(rows)[1]}']
    return out


def words(zone, level, won, focus, more=()):
    """won: the fights of the boss of this zone that are behind him; all zones before it are finished."""
    done, labels = range(1, zone), [f'ZONE_{z}' for z in range(1, zone + 1)] + (['ZONE_IM'] if more else [])
    out = ['language=rus', 'film=1', 'tutorial=END', f'level={level}', 'exp=0', 'money=5000000', 'bonus=500', f'zone={focus.split("|")[0]}', f'focus={focus}|', *(f'label={n}' for n in labels)]
    out += [f'battle=ZONE_{z}|{b}' for z in range(1, zone + 1) for b in (A.BOSSES[z], *KINDS[z])]
    for z in range(1, zone + 1):
        out += [f'win=ZONE_{z}|{A.BOSSES[z]}|{n}' for n in range(1, 7 if z in done else won + 1)]
        out += [f'win=ZONE_{z}|{b}|{n}' for b in ('Tournament', 'Challenge') if b in KINDS[z] for n in range(1, 25)] + [f'win=ZONE_{z}|{b}|1' for b in ('Survival', 'Duel')]
    return out + (['win=ZONE_6|QuestBattle|1'] if zone == 6 else []) + [f'set={s}' for s in SEEN] + gear(level, labels) + list(more)


LATER = [f'ZONE_{z}|{b}_INTERMISSION' for z in A.BOSSES for b in (A.BOSSES[z], *KINDS[z])]
PLATINUM = ('win=ZONE_6|FINAL_BATTLE|1', 'set=DenominationDigits:5', 'set=CoinIcon:platinum.png', 'money=99000000000', *(f'battle={b}' for b in LATER))
PLACES = {
    '01-rys': words(1, 8, 5, 'ZONE_1|BOSS_LYNX'),
    '02-otshelnik': words(2, 14, 5, 'ZONE_2|BOSS_HERMIT'),
    '03-myasnik': words(3, 20, 5, 'ZONE_3|BOSS_BUTCHER'),
    '04-osa': words(4, 26, 5, 'ZONE_4|BOSS_WASP'),
    '05-vdova': words(5, 32, 5, 'ZONE_5|BOSS_HUNTRESS'),
    '06-segun-5': words(6, 36, 4, 'ZONE_6|BOSS_SAMURAI'),
    '07-segun-6': words(6, 36, 5, 'ZONE_6|BOSS_SAMURAI'),
    '08-finalnaya-bitva': words(6, 37, 6, 'ZONE_6|FINAL_BATTLE') + ['battle=ZONE_6|FINAL_BATTLE'],
    '09-interlyudiya-vse-bossy': words(6, 40, 6, 'ZONE_1|BOSS_LYNX_INTERMISSION', PLATINUM),
    '10-tolpa-vyzhivanie-6': words(6, 36, 5, 'ZONE_6|Survival'),
}

TITAN = {'BOSS_SAMURAI_INTERMISSION-1': '10-vhod-v-akt-7', 'MINIBOSS_CYPHER-1': '11-kiber', 'MINIBOSS_HYPERION-1': '12-giperion', 'MINIBOSS_ANCIENT-1': '13-drevniy', 'MINIBOSS_SHROUD2-1': '14-savan',
         **{f'C3_BOSS_TITAN-{n}': f'{14 + n}-titan-{n}' for n in range(1, 7)}}

# Things of act 7 that cost rubies, so that every one can be tried.
TRY = {'16-titan-2': {'Magic': 'MAGIC_ACID_CLOUD'}, '17-titan-3': {'Magic': 'MAGIC_FIRE_AURA'}, '18-titan-4': {'Magic': 'MAGIC_SAWMILL'},
       '19-titan-5': {'Magic': 'MAGIC_FIRE_AURA', 'Ranged': 'RANGED_SUPER_MINE'}, '20-titan-6': {'Ranged': 'RANGED_BLASTER'}}


def titan(folder, app):
    """Act 7: the saves of the story itself, played by engine/tests/test_zones.c, with the best things of the shop on the player."""
    with tempfile.TemporaryDirectory(prefix='sf2-saves-') as d:
        subprocess.run([sys.executable, ROOT / 'tools/verify-zones.py', '--act7'], env=dict(os.environ, SF2_ZONES_SAVES=d), check=True)
        for path in sorted(Path(d).glob('*.sf2')):
            place, level = path.stem.rsplit('-', 1)
            boss = place.split('-')[0]
            zone = 6 if boss == 'BOSS_SAMURAI_INTERMISSION' else 7
            labels = [f'ZONE_{z}' for z in range(1, zone + 1)] + ['ZONE_IM'] + ['ZONE_7_2', 'ZONE_7_3'][:2 if boss.startswith('C3_') else boss in ('MINIBOSS_ANCIENT', 'MINIBOSS_SHROUD2')]
            row = ['language=rus', 'film=1', 'bonus=500', f'focus=ZONE_{zone}|{boss}|', *gear(int(level), labels)]
            for kind, name in TRY.get(TITAN[place], {}).items():
                row = [w for w in row if not w.startswith(f'wear={kind}:')] + [f'item={name}:{int(level) * 100}', f'wear={kind}:{name}']
            (folder / TITAN[place]).mkdir(parents=True, exist_ok=True)
            made = make_save(app, folder / TITAN[place] / 'save.sf2', *row, base=path)
            print(TITAN[place], made.stat().st_size, 'level', level, [w for w in row if w.startswith('wear')])


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('folder', type=Path)
    parser.add_argument('--app', type=Path, default=ROOT / 'build/recovery/day6b')
    args = parser.parse_args()
    for name, row in PLACES.items():
        (args.folder / name).mkdir(parents=True, exist_ok=True)
        path = make_save(args.app, args.folder / name / 'save.sf2', *row)
        print(name, path.stat().st_size, [w for w in row if w.startswith('wear')])
    titan(args.folder, args.app)
