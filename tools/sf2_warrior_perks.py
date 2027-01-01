#!/usr/bin/env python3
"""Perks of the opponents as a file of the console: moves/warriors.sf2 (TREE).

<Fight Name="ZONE_1_BOSS_LYNX_6.e2.v1"> for a file battle/<Name>.sf2, with the <Perk> elements of its Warrior in stages.xml, their <Set>, and
the <Perk> Rules of the fight that are for the Bot. Only Perks with Triggers; those that open Moves are in the loadout of the pack, and
PERK_BEGINNER is in the battle itself. A Perk the engine does not know stays in the file: sf2_fight_perk_known leaves it out of the fight,
and act.json names it. A fight whose Warriors come from Groups keeps its Perks in act.json only, as before; what they throw is here."""
import copy
import json
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

import sf2_battles as B
import sf2_data_files as D
import sf2_fight_triggers as FT

OWN = re.compile(r'(?P<id>.*?)(?:\.e(?P<enemy>\d+)\.v(?P<variant>\d+))?$')


def of_warrior(element, rules, templates, number=1):
    """[<Perk>]: those of the Warrior and of its Templates, then those of the Rules."""
    rows, at = [], element
    while at is not None:
        rows += at.findall('Perks/Perk')
        at = templates.get(at.get('Template'))
    rows += [p for p in rules if p.get('ApplyTo', 'Bot') == 'Bot' and p.get('Round') in (None, str(number))]          # 0x4a6d42c8 -> 0x4a4bdf54
    out, seen = [], set()
    for p in rows:
        if p.get('Name') not in seen:
            seen.add(p.get('Name'))
            out.append(p)
    return out


def tree(battles):
    """battles: act.json 'battles', {file name: {'where': 'ZONE_1/BOSS_LYNX/6'}}."""
    root, out = ET.parse(B.STAGES).getroot(), ET.Element('Warriors')
    templates = {t.get('Name'): t for t in root.iter('Template')}
    prepared = {p.get('Name'): p for p in FT.preprocess(ET.parse(FT.PERKS).getroot()) if p.tag == 'Perk'}
    for name, row in sorted(battles.items()):
        _, _, fight = B.elements(tuple(row['where'].split('/')))
        m, warriors = OWN.match(name), fight.findall('Warriors/Warrior')
        number = int(m['enemy'] or 1)
        plain = number <= len(warriors) and all(w.find('Groups') is None for w in warriors)
        perks = [p for p in (of_warrior(warriors[number - 1], fight.findall('Rules/Perk'), templates, number) if plain else ())
                 if p.get('Name') != 'PERK_BEGINNER' and p.get('Name') in prepared and prepared[p.get('Name')].find('Trigger') is not None]
        children = row.get('children', ())
        mine = [p for p in fight.findall('Rules/Perk') if p.get('ApplyTo') == 'Player' and not p.get('Round') and p.get('Eclipse') != '1'
                and p.get('Name') in prepared and prepared[p.get('Name')].find('Trigger') is not None]
        if not perks and not children and not mine:
            continue
        here = ET.SubElement(out, 'Fight', Name=name)
        for p in mine:                                          # <Perk ApplyTo="Player"> of the Rules: the player has it for this fight (ZONE_4 Challenge 16)
            ET.SubElement(here, 'Mine', Name=p.get('Name'))
        for more in row.get('more', ()):                        # rows of the pack the console adds to his loadout: 'magic/LightningArrow'
            ET.SubElement(here, 'More', Loadout=more)
        for child in children:                                  # what he throws, and the bomb: docs/FIGHT_CHILDREN.md
            ET.SubElement(here, 'Child', Item=child['item'], Loadout=child['loadout'], **dict(zip(('Skeleton', 'Weapon', 'Armor', 'Helm'), child['models'])))
        for p in perks:
            one = ET.SubElement(here, 'Perk', Name=p.get('Name'))
            for s in p.findall('Set'):
                one.append(copy.deepcopy(s))
    return out


def tactics():
    """Names the SetTactic Actions of the Perks of the Warriors ask for."""
    return sorted({t.get('Name') for p in FT.definitions(FT.OF_WARRIORS).findall('Perk') for t in p.iter('SetTactic')})


def prepare(destination):
    """Writes the file beside the pack of the act; {fight: names of the Perks the engine has}."""
    destination = Path(destination)
    made = tree(json.loads((destination / 'act.json').read_text())['battles'])
    D.write_tree(destination / 'romfs/moves/warriors.sf2', made)
    return {f.get('Name'): [p.get('Name') for p in f.findall('Perk')] for f in made}


if __name__ == '__main__':
    print(json.dumps(prepare(sys.argv[1]), indent=1))
