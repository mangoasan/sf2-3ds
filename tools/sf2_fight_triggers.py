#!/usr/bin/env python3
"""The Perks that act during a fight, as a file of the console (TREE, sf2_data_files.py).

Every <Perk> is the one of perks.xml after the preparation of the original (0x4a6fa328: the Templates filled in, the ID of the
whole file), and the steps <UpgradeLevel> of CharacterProgress.xml stand inside of it. <Attributes> are the names ModAttributes
may change, in the order of internalSettings.xml. Nothing is rewritten for the port: Events, Conditions, Actions and <Set> stay
as they are, engine/src/fight_triggers.c reads them once before the fight.
"""
import argparse
import copy
import json
import xml.etree.ElementTree as ET
import zlib
from pathlib import Path

import sf2_data_files as D
from sf2_perk_assets import preprocess
from sf2_recovery import INPUT, ROOT, sha256

ASSETS = INPUT / 'unpacked/files/assets'
PERKS, PROGRESS, SETTINGS = ASSETS / 'perks.xml', ASSETS / 'CharacterProgress.xml', ASSETS / 'internalSettings.xml'
# In the order they were checked against the original (tools/verify-fight-triggers.py).
ACT_1 = ('PERK_FURIOUS', 'PERK_PAIN_RAGE', 'PERK_DESPERATE', 'PERK_COBRA', 'PERK_AVENGER', 'PERK_HELM_BREAKER', 'PERK_ROCK', 'PERK_CONCUSSION',
         'PERK_ANTI_SHOCK')
# Enchantments of the things (<Enchantments> of list.xml and the <Perks> of the Warriors). The TIME_BOMB ones make the player Bomb: an
# opponent gets them only with his <Child Item="LIGHTNING">, the player with Assets::arm_bomb. LIFESTEAL and the others of magic wait for magic.
ENCHANTMENTS = tuple(f'PERK_ITEM_SPECIAL_{name}' for name in (
    'TIME_BOMB_WEAPON', 'TIME_BOMB_RANGED', 'TIME_BOMB_MAGIC', 'INTOXICATION_WEAPON', 'INTOXICATION_RANGED', 'BLEEDING_WEAPON', 'PRECISION_WEAPON', 'OVERHEAT_WEAPON', 'BLOODRAGE_WEAPON', 'LIFESTEAL_WEAPON', 'WEAKNESS_WEAPON',
    'ENFEEBLE_WEAPON', 'FRENZY_WEAPON', 'STUN_WEAPON', 'REGENERATION_HELM', 'REGENERATION_ARMOR', 'REJUVENATION_HELM', 'REJUVENATION_ARMOR',
    'DAMAGE_RETURN_HELM', 'DAMAGE_RETURN_ARMOR', 'DAMAGE_ABSORPTION_HEAD_HELM', 'DAMAGE_ABSORPTION_BODY_ARMOR', 'OVERHEAT_DEFENSE_HELM',
    'OVERHEAT_DEFENSE_ARMOR', 'FRENZY_DEFENSE_HELM', 'FRENZY_DEFENSE_ARMOR', 'SHIELDING_HELM', 'SHIELDING_ARMOR', 'CRITICAL_PROTECTION_HELM',
    'BLEEDING_RANGED', 'PRECISION_RANGED',
    # What only the forge gives (forge.xml, docs/FORGE.md).
    'MAGIC_DAMAGE_RECHARGE_WEAPON', 'OVERHEAT_RANGED', 'WEAKNESS_RANGED', 'BLOODRAGE_RANGED', 'OVERHEAT_MAGIC', 'INTOXICATION_MAGIC', 'WEAKNESS_MAGIC',
    'BLOODRAGE_MAGIC', 'MAGIC_PAIN_RECHARGE_ARMOR', 'MAGIC_PAIN_RECHARGE_HELM', 'LIFESTEAL_RANGED', 'ENFEEBLE_RANGED', 'FRENZY_RANGED', 'STUN_RANGED',
    'LIFESTEAL_MAGIC', 'BLEEDING_MAGIC', 'ENFEEBLE_MAGIC', 'FRENZY_MAGIC', 'STUN_MAGIC'))
# Of the opponents: enchantments of their things, what only a boss can do (Lynx, Butcher, Wasp, Widow, Shogun), the rule of a contest of zone 4.
SET = ('PERK_MONK_SET_WHIRL',)                               # of a whole set of things (sf2/forge.h)
# Of the rules of zone 6 and of the later contests: bleeding that passes on with a blow, the strips of the arena (sf2/battle_rules.h, RandomArea).
RULES = ('PERK_TRANSIENT_BLEEDING', 'PERK_AREA_HEALTH_DEGENERATION', 'PERK_AREA_HEALTH_REGENERATION', 'PERK_AREA_FRAGILITY', 'PERK_AREA_VULNERABILITY')
# Of act 7: of the fighters, of the bosses (mine, the Titan), of the rules.
ACT_7 = ('PERK_SHROUD_FALL', 'PERK_STEEL_FOOT', 'PERK_BLOCK_BREAKER', 'PERK_ENLIGHTENMENT', 'PERK_MIRROR', 'PERK_FULL_POWER', 'PERK_MARTIAL_SPIRIT',
         'PERK_RICOCHET', 'PERK_TITAN_DEATH', 'PERK_MINE', 'PERK_TITAN', 'PERK_TITANS_SHIELD', 'PERK_RULE_THORNS', 'PERK_TRANSIENT_REGENERATION',
         'PERK_NO_THROWS', 'PERK_AREA_LOSE_ON_ANIMATION', 'PERK_RULE_EARTHQUAKE', 'PERK_RULE_ENERGY_PILLAR',
         'PERK_MINE_PLAYER', 'MindThrow')                   # <Perks> of the things themselves
OF_WARRIORS = (*ENCHANTMENTS, *SET, 'PERK_INVISIBILITY', 'PERK_EARTHQUAKE', 'PERK_HERMITSTORM', 'PERK_WASPFLY', 'PERK_TELEPORTATION', 'PERK_ASSISTANTS', 'GREATER_RANGED_DAMAGE',
               'GREATER_MAGIC_DAMAGE', *RULES, *ACT_7)


def definitions(names=ACT_1):
    """<FightPerks>: <Attributes> and the prepared <Perk> elements with their steps."""
    prepared = {p.get('Name'): p for p in preprocess(ET.parse(PERKS).getroot()) if p.tag == 'Perk'}
    steps = {p.get('Name'): p for p in ET.parse(PROGRESS).getroot().find('Perks')}
    out = ET.Element('FightPerks')
    table = ET.SubElement(out, 'Attributes')
    for row in D.load_xml(SETTINGS).iter('Attributes'):
        if row.find('Attribute') is not None:
            for a in row.findall('Attribute'):
                ET.SubElement(table, 'Attribute', Name=a.get('Name'))
            break
    settings = D.load_xml(SETTINGS)
    for tag in ('Regeneration', 'Aspect'):                      # 0x4a4955b8 and the query ?Aspect[]
        out.append(copy.deepcopy(next(settings.iter(tag))))
    if not len(table):
        raise ValueError('internalSettings.xml has no Attributes')
    for name in names:
        perk = copy.deepcopy(prepared[name])
        for step in steps[name].findall('UpgradeLevel') if name in steps else []:
            perk.append(copy.deepcopy(step))
        out.append(perk)
    return out


def step_values(name, step):
    """The <Set> of one step, as a dictionary."""
    for row in ET.parse(PROGRESS).getroot().find('Perks'):
        if row.get('Name') == name:
            for u in row.findall('UpgradeLevel'):
                if int(u.get('Value')) == step:
                    return dict(u.find('Set').attrib)
    raise KeyError((name, step))


def icons(names=ACT_1):
    """Pictures the ModIcon Actions show, without image/skills/ and .png; an Action without one shows the Image of its Perk."""
    found = set()
    for perk in definitions(names).findall('Perk'):
        found |= {m.get('Image') or perk.get('Image') for m in perk.iter('ModIcon')}
    return sorted(i for i in found if i)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('output', type=Path, nargs='?', default=ROOT / 'build/recovery/perks/fight_perks.sf2')
    args = ap.parse_args()
    data = D.write_tree(args.output, definitions())
    print(json.dumps(dict(file=str(args.output), bytes=len(data), sha256=sha256(data), crc32=f'{zlib.crc32(data):08x}', perks=ACT_1, icons=icons())))


if __name__ == '__main__':
    main()
