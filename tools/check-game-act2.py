#!/usr/bin/env python3
"""The story of act 2, 3, 4, 5 or 6 (--zone) from its open map to the map of the next act, as tools/check-game-act1.py walks act 1: every fight the
build has in the zone begins, loads its files and ends at once with a victory. So this checks the story, the locks, the files and the memory,
not the fights.

A fight that asks for things of a level (RequireItem) refuses him until he has bought or upgraded them, with the money the fights gave.

The order is the one the quests of all these zones ask for (engine/tests/test_zones.c walks it without pictures): Challenge opens behind
Tournament 6, the duel behind fight 2 of the boss, the next act behind his fight 6. A battle whose fight is not in the build is named in the
report and ends the walk with FAIL. The report is in checks/act<zone>. Emulator, not a console."""
import argparse
import importlib.util
import json
import traceback
from pathlib import Path

from sf2_console import Console, make_save
from sf2_recovery import ROOT, sha256

spec = importlib.util.spec_from_file_location('act1', ROOT / 'tools/check-game-act1.py')
act1 = importlib.util.module_from_spec(spec)
spec.loader.exec_module(act1)

BOSSES = {1: 'BOSS_LYNX', 2: 'BOSS_HERMIT', 3: 'BOSS_BUTCHER', 4: 'BOSS_WASP', 5: 'BOSS_HUNTRESS', 6: 'BOSS_SAMURAI'}
# The act before is behind him; what he wears is the best its shop sells for coins, with the upgrades of his level. The level of acts 3 and 4 is near
# the one test_zones.c comes there with (13, 19, 25); the coins are ten times his (211150, 1105700): buy_gear upgrades what it sees first, and with his
# own purse it went back to Survival again and again for the things of level 17 that Challenge 18 asks for.
STARTS = {
    2: dict(level=7, money=60000, worn=dict(Weapon='WEAPON_MACHETE', Armor='ARMOR_GREEN', Helm='HELM_CLOSED')),
    3: dict(level=13, money=2000000, worn=dict(Weapon='WEAPON_STEEL_NUNCHAKU', Armor='ARMOR_CHAIN', Helm='HELM_BRONZE', Ranged='RANGED_KUNAI')),
    4: dict(level=19, money=10000000, worn=dict(Weapon='WEAPON_YARI', Armor='ARMOR_LEGIONER', Helm='HELM_LEGIONER', Ranged='RANGED_HUNTING_KUNAI', Magic='MAGIC_ENERGY_BALL')),
    5: dict(level=25, money=40000000, worn=dict(Weapon='WEAPON_KUSARIGAMA', Armor='ARMOR_MANTLE_OF_NIGHT', Helm='HELM_CROWN_OF_NIGHT', Ranged='RANGED_NEEDLE', Magic='MAGIC_ENERGY_BALL')),
    6: dict(level=31, money=100000000, worn=dict(Weapon='WEAPON_BATTLE_HAMMERS', Armor='ARMOR_DRAGONS_BLOOD', Helm='HELM_DARKNESS', Ranged='RANGED_ANCIENT_CHAKRAM', Magic='MAGIC_LIGHTNING_ARROW')),
}
# What the quests of the acts before have left behind: the words about ranged weapons and magic are said, the next stranger waits for his level.
SAID = {2: (), 3: ('RangedAvailableTag:1', 'StrangerTriggerLevel:15'), 4: ('RangedAvailableTag:1', 'MagicAvailableTag:1', 'StrangerTriggerLevel:21'), 5: ('RangedAvailableTag:1', 'MagicAvailableTag:1', 'StrangerTriggerLevel:27'),
        6: ('RangedAvailableTag:1', 'MagicAvailableTag:1', 'StrangerTriggerLevel:33')}
SECTIONS = {2: ('weapon', 'armour', 'helmet', 'ranged weapon'), 3: ('weapon', 'armour', 'helmet', 'ranged weapon', 'magic'), 4: ('weapon', 'armour', 'helmet', 'ranged weapon', 'magic'), 5: ('weapon', 'armour', 'helmet', 'ranged weapon', 'magic'), 6: ('weapon', 'armour', 'helmet', 'ranged weapon', 'magic')}


def order_of(zone):
    t, c, h = (f'ZONE_{zone}|{b}|' for b in ('Tournament', 'Challenge', BOSSES[zone]))
    # In zone 6 the fight of the story ZONE_6|QuestBattle|1 stands before guard 5, and the last battle behind the boss.
    return [h] + [t] * 6 + [h] + [c] * 6 + [f'ZONE_{zone}|Survival|', f'ZONE_{zone}|Duel|'] + [t] * 6 + [h] + [c] * 6 + [t] * 6 + [h] + [c] * 6 + \
        [h] * (1 + (zone == 6)) + [t] * 6 + [c] * 6 + [h] + ['ZONE_6|FINAL_BATTLE|'] * (zone == 6)


def words_of(zone, gear=None):
    """The save, in the words of engine/tests/make_save.c. Duel and Challenge of the act are on the map and locked, as the victory over the boss
    before leaves them: their quests open only a battle that is there. The marks BOSS_..._LOCKED of the acts up to this one are gone."""
    start, boss = STARTS[zone], f'ZONE_{zone}|{BOSSES[zone]}'
    out = ['language=rus', 'film=1', 'tutorial=END', f'level={start["level"]}', 'exp=0', f'money={start["money"]}', 'bonus=50', f'zone=ZONE_{zone}', f'focus={boss}|', f'label=ZONE_{zone}', f'label=ZONE_{zone}_DONATE', 'set=ShowUpgrades:1']
    for slot, name in start['worn'].items():
        out += [f'item={name}:{(gear or start["level"]) * 100}', f'wear={slot}:{name}']
    before = range(1, zone)
    kinds = {z: (BOSSES[z], 'Tournament', 'Survival', 'Duel', *(('Challenge',) if z > 1 else ())) for z in before}
    out += [f'battle=ZONE_{z}|{b}' for z in before for b in kinds[z]] + [f'battle={boss}', *(f'battle=ZONE_{zone}|{b}' for b in ('Tournament', 'Survival'))]
    out += [f'locked=ZONE_{zone}|{b}' for b in ('Duel', 'Challenge')] + ['locked=ZONE_2|Ascension', *(f'away=ZONE_{z}|{BOSSES[z]}_LOCKED' for z in range(2, zone + 1))]
    for z in before:
        out += [f'win=ZONE_{z}|{BOSSES[z]}|{n}' for n in range(1, 7)] + [f'win=ZONE_{z}|{b}|{n}' for b in kinds[z] if b in ('Tournament', 'Challenge') for n in range(1, 25)]
        out += [f'win=ZONE_{z}|Survival|1', f'win=ZONE_{z}|Duel|1']
    return out + [f'set={s}' for s in SAID[zone]]

def buy_gear(w, upgrade=False):
    """Equip or buy the highest-level affordable item in each section; if upgrade=True, also upgrade worn items (e.g. Ranged lvl 10->11)."""
    c = w.c
    c.touch(32 + 64 * 3, 120)
    c.dialogs(middle=w.middle)
    if c.calm(timeout=60)['scene'] == 'profile':
        for _ in range(3):
            c.press('A', after=.35)
    c.touch(32 + 64 * 2, 120)
    c.dialogs(middle=w.middle)
    if c.calm(timeout=60)['scene'] != 'shop':
        return False
    changed = False
    for tab, what in enumerate(w.sections):
        if tab:
            c.press('R', after=.3)
        last = -1
        while c.read()['shop_row'] != last:                     # strongest item of current level is at the bottom
            last = c.read()['shop_row']
            c.press('DOWN', after=.05)
        for _ in range(30):
            s = c.read()
            worn = s['shop_state'] & 2
            if worn and not upgrade:
                break
            if (s['shop_state'] & 1) and not worn:              # owned but not worn: equip it
                c.press('X', after=.45)
                if c.read()['shop_state'] & 2:
                    w.tell(f'   trained: equipped a {what}')
                    changed = True
                break
            if not (s['shop_state'] & 4):                       # coin item or coin upgrade
                c.press('A', after=.45)
                if c.read()['window'] == 'dialog':
                    c.press('A', after=.5)
                c.dialogs(middle=w.middle)
                now = c.calm(timeout=60)
                if now['money'] < s['money']:
                    w.tell(f'   trained: {"upgraded" if worn else "bought"} a {what} for {s["money"] - now["money"]}')
                    changed = True
                    if not upgrade:
                        break
                    continue
                if now['scene'] != 'shop':
                    return changed
            if worn or s['shop_row'] % 100 == 0:
                break
            c.press('UP', after=.1)
    return changed


def enter(w, battle, deny, zone):
    """Asks for the battle that is chosen on the map and answers what is said before it. Refused (RequireItem), he buys required-level gear
    (and upgrades / earns coins in Survival if needed) and asks once more. Returns the last state."""
    c = w.c
    for attempt in range(12):
        refused = False
        c.press('A', seconds=.12, after=.8)
        for quiet in range(15):                             # one quest may speak after another: the fight or three seconds of silence end it
            for line in c.dialogs(middle=w.middle):
                w.tell('   ' + line)
                refused |= bool(line) and deny.startswith(line.rstrip('\ufffd'))
            s = c.calm(timeout=90)
            if s['scene'] == 'shop':                        # ChallengeDenied1..5 sends the player to the shop
                refused = True
            if s['scene'] in ('fight', 'profile') or refused:
                break
            c.rest(.2)
        if s['scene'] == 'profile' and attempt < 11:            # the words of a new level lead there before the fight: back to the map, and he asks again
            w.settle()
            if not w.choose(battle):
                break
            continue
        if not refused or attempt == 11:
            break
        w.tell('   refused: his things are too weak for this fight')
        spent = buy_gear(w, upgrade=False)
        if not spent:
            spent = buy_gear(w, upgrade=True)
        if not spent:
            if c.calm(timeout=60)['scene'] == 'shop':
                c.touch(32 + 64, 120)
            w.settle()
            if w.choose(f'ZONE_{zone}|Survival|'):
                c.press('A', seconds=.12, after=.8)
                c.dialogs(middle=w.middle)
                if c.calm(timeout=90)['scene'] == 'fight':
                    w.play()
                    w.settle()
                    if not buy_gear(w, upgrade=False):
                        buy_gear(w, upgrade=True)
        if c.calm(timeout=60)['scene'] == 'shop':
            c.touch(32 + 64, 120)                           # back to map so settle() does not buy row 0
        w.settle()
        if not w.choose(battle):
            break
    return s


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--app', default=ROOT / 'build/fighter-preview')
    parser.add_argument('--speed', type=int, default=400, help='percent of the pace of a console')
    parser.add_argument('--zone', type=int, choices=sorted(STARTS), default=2, help='the act that is walked')
    parser.add_argument('--gear', type=int, help='level of the things he begins with; without it he must buy better ones on the way')
    parser.add_argument('--steps', type=int, help='only the first battles of the order')
    parser.add_argument('--resume', type=Path, help='a save this walk left behind; the things of --gear are put on again')
    parser.add_argument('--done', type=int, default=0, help='with --resume: the battles of the order that are behind it')
    args = parser.parse_args()
    order, name = order_of(args.zone), f'act{args.zone}'
    args.steps = len(order) if args.steps is None else args.steps
    save = make_save(args.app, ROOT / f'build/fighter-preview/checks/{name}.sf2', *(words_of(args.zone, args.gear) if not args.resume else
                     [w for w in words_of(args.zone, args.gear) if w.startswith(('item=', 'wear='))]), base=args.resume)
    story, missed, fights, status = [], [], {}, 'FAIL'
    try:
        with Console(args.app, name, save=save, speed=args.speed) as c:
            w = act1.Walk(c, story, zone=args.zone)
            w.sections = SECTIONS[args.zone]
            if args.gear: w.buy = lambda: None                  # what the story offers may be weaker than what he wears, and is put on at once
            deny = act1.sf2_ui_assets.words('rus')['challenge_deny']
            c.calm('dojo', 90)
            c.dialogs(middle=w.middle)
            c.touch(32 + 64, 120)
            w.settle()
            c.picture('map-00')
            for n, battle in enumerate(order[args.done:args.steps], args.done + 1):
                if not w.choose(battle):
                    missed.append(f'{battle} is not on the map at step {n}')
                    w.tell(missed[-1])
                    continue
                before, s = c.read()['fights'], enter(w, battle, deny, args.zone)
                if s['scene'] != 'fight':
                    missed.append(f'{battle}: no fight began at step {n}, {s["scene"]} {s["focus"]}')
                    w.tell(missed[-1])
                    w.settle()
                    continue
                w.play()
                w.settle()
                if c.read()['fights'] == before:
                    missed.append(f'{battle}: no fight was counted at step {n}')
            fights = w.fights
            w.tell(f'memory of the map (fights, linear free, heap used): {w.memory}; the least free: {w.lowest}')
            c.picture('end')
            if args.steps >= len(order) and args.zone == 6:  # the film is over and the interlude has begun on the first map
                c.picture('interlude')
                if not c.read()['focus'].startswith('ZONE_1|') or not (args.resume or any('QuestBattle' in n for n in fights)):
                    missed.append(f'the interlude has not begun: {c.read()["focus"]}')
            elif args.steps >= len(order):                  # the next act must be open: R goes to its map
                c.press('R', after=1.5)
                c.calm('map')
                c.rest(1)
                c.picture(f'act-{args.zone + 1}')
                if not c.read()['focus'].startswith(f'ZONE_{args.zone + 1}'):
                    missed.append(f'the map of act {args.zone + 1} is not open')
        status = 'PASS' if not missed else 'FAIL'
    except Exception:
        missed.append(traceback.format_exc()[-1500:])
    (ROOT / f'build/fighter-preview/checks/{name}/report.json').write_text(json.dumps(dict(status=status, speed=args.speed, steps=args.steps,
        app_sha256=sha256((Path(args.app) / 'sf2-fighter-preview.3dsx').read_bytes()), missed=missed, fights=fights, story=story), indent=1, ensure_ascii=False, default=str) + '\n')
    print(f'{status}: {sum(map(len, fights.values()))} fights, {len(fights)} different')
    print('\n'.join(missed))
    raise SystemExit(status != 'PASS')


if __name__ == '__main__':
    main()
