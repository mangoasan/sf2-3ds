#!/usr/bin/env python3
"""Two fighters with what they wear, as the files the 3DS reads: models, Moves, hits and tables of tactics.

Any Warrior of stages.xml against a player with any items of list.xml:

    maker = Maker()                                             # once: the original loaders read the corpus, about 45 s
    pair = maker.prepare_pair(['WEAPON_KNIVES'], ('ZONE_1', 'Tournament', '2'))        # per battle
    pair['files']['pack'], pair['manifest']

The order of the model files is the one of 0x4a6d8310: Skeleton, Weapon, Armor, Helm. A pack holds the Moves the original
selection 0x4a49ac08 gives to exactly these two fighters, with the weapons and with the Fists a shock leaves them
(0x4a49aff0). docs/FIGHT_WEAPONS.md describes the files and what is missing.
"""
import struct
import time
import xml.etree.ElementTree as ET
import zlib

import sf2_atf_native as AN
import sf2_battles as B
import sf2_fight_hits as H
import sf2_fight_pack as PK
import sf2_fight_tactic_tables as TT
from sf2_fight_weapons_oracle import OriginalFightWeapons, game_file
from sf2_model_assets import compile_model_scene
from sf2_recovery import ROOT, sha256

SLOTS = ('Skeleton', 'Weapon', 'Armor', 'Helm', 'Ranged', 'Magic')
MODEL_ORDER = SLOTS[:4]
BARE = 2                                    # a loadout + 2 is the same fighter after the loss of the weapon
require = PK.require
_catalogue = {}


def catalogue():
    if not _catalogue:
        # Only <Items>: an <ItemSet> behind them names its things once more, with the places of its picture.
        # The original keeps the Items in a list (0x4a452a68) and looks for a name from its beginning: of two GlaivebowArrow the first one counts.
        for i in ET.parse(B.ITEMS).getroot().find('Items').iter('Item'):
            _catalogue.setdefault(i.get('Name'), i)
    return _catalogue


# What a new player wears (usersDefault.xml): nothing but the body.
PLAYER_ITEMS = ('Skeleton', 'Fists', 'Body', 'Head')


def worn(names):
    """{slot: Item} of a list of names: the last one of a slot wins."""
    out = {}
    for name in names:
        item = catalogue().get(name)
        require(item is not None, f'no item {name} in list.xml')
        out[item.get('Type')] = item
    require('Skeleton' in out and 'Weapon' in out, f'no skeleton or weapon in {names}')
    return out


def models(items):
    """Paths of the model files, in the order of the original."""
    out = []
    for slot in MODEL_ORDER:
        name = items[slot].get('Model') if slot in items else None
        if name:
            path = game_file(f'assets/models/{name}.xml')
            require(path is not None, f'no model file of {name}')
            out.append(path)
    return out


def held(items):
    """(SubType, Name, WeaponDamage) of the weapon."""
    w = items['Weapon']
    return w.get('SubType').encode(), w.get('Name').encode(), int(w.get('WeaponDamage', 0))


def loadout(weapon, mine=(), theirs=()):
    """The loadout of a fighter with the weapon (SubType, Name, damage)."""
    skeleton = (b'Skeleton', b'Skeleton', b'SKELETON')
    return ((skeleton, (b'Weapon', weapon[0], weapon[1])), 10, tuple(mine), tuple(theirs))


def shop_loadout(weapon, screen):
    """Shop try-on loadout: screen 1 ShopArmor, 2 ShopWeapon, 3 ShopHelm (sf2_move_lock_screen)."""
    skeleton = (b'Skeleton', b'Skeleton', b'SKELETON')
    return ((skeleton, (b'Weapon', weapon[0], weapon[1])), screen, (), ())


def shop_moves(world, rows, seen):
    """{kind: move_name} for each 'shop/<kind>' loadout (moves.xml, Screen locks of the shop):
    - kind: what the shop plays when the thing is put on, the round stage PeacefulRestore (templates ShopPeacefulRestore). For a weapon it
      is its entry, the stance *StartStance-Left of template StanceLeft whose Locks name its SubType (KatanaStartStance-Left for NinjaSword,
      ScytheStartStance-Left for Scythe); FistsStartStance-Left has no Lock and fits every weapon, so it is only the one of Fists (taking
      the first stance gave the hands to every weapon: console video IMG_0663). ShopArmor and ShopHelm hold both stages.
    - 'TryOn/' + kind: what a try-on of a thing not owned plays, the stage TryOn (template ShopTryOn: Shop*SuperSlash, ShopArmor, ShopHelm)."""
    raw = {m.get('Name'): m for m in ET.parse(PK.SOURCE).getroot().iter('Move')}
    templates = lambda name: (raw[name].get('Template') or '').split('|') if name in raw else []
    names = lambda name: {i.get('SubType') for i in raw[name].iter('Item') if i.get('Type') == 'Weapon'} if name in raw else set()
    out = {}
    for key, row in rows:
        if not key.startswith('shop/'):
            continue
        want = {1: 'ShopArmor', 2: 'ShopWeapon', 3: 'ShopHelm'}.get(row[1])
        if not want:
            continue
        kind = key.split('/', 1)[1]
        shown = []
        for m in seen[row][0]:
            locks = world.document[m].find('Locks')
            if locks is not None and any(s.get('Name') == want for s in locks.findall('.//Screen')):
                name = world.moves[m]['name'].decode()
                if name not in ('ShopIdle', 'ShopOther'):
                    shown.append(name)
        tries = [n for n in shown if 'ShopTryOn' in templates(n)]
        if tries:
            out['TryOn/' + kind] = tries[0]
        if want == 'ShopWeapon':
            entry = [n for n in shown if 'StanceLeft' in templates(n) and kind in names(n)] or [n for n in shown if n == 'FistsStartStance-Left']
            if entry:
                out[kind] = entry[0]
        elif tries:
            out[kind] = tries[0]
    return out


# ------------------------------------------------------------ what a fighter throws (docs/FIGHT_CHILDREN.md)
MISSILE = 'SkeletonMissile'
BONES = {'Ranged': MISSILE, 'Magic': 'SkeletonMagic'}     # the <Item Type="Skeleton"> of CreatePlayer beside CopyParentType


def ranged(items):
    """The item of the slot Ranged, None for NoRanged."""
    item = items.get('Ranged')
    return None if item is None or item.get('Name').startswith('No') else item


def magic(items):
    """The item of the slot Magic, None for NoMagic."""
    item = items.get('Magic')
    return None if item is None or item.get('Name').startswith('No') else item


def with_ranged(row, item):
    """A loadout that also holds the ranged weapon (or magic): it opens the Move that throws."""
    return row if item is None else ((*row[0], (item.get('Type').encode(), item.get('SubType', '').encode(), item.get('Name').encode())), *row[1:])


def child_loadout(item, skeleton=None, *clothes):
    """What 0x4a4989a0 gives the child: its skeleton, and the item as its Weapon (<Item CopyParentType="Ranged" Type="Weapon"/>). A skeleton can be
    all it has (the second blade of the Shogun). clothes, armour and helm, open no Move: no <Lock> of moves.xml asks for them."""
    if item.get('Type') == 'Skeleton':
        return ((b'Skeleton', item.get('SubType').encode(), item.get('Name').encode()),), 10, (), ()
    bones = catalogue()[skeleton or BONES.get(item.get('Type'), MISSILE)]
    return ((b'Skeleton', bones.get('SubType').encode(), bones.get('Name').encode()),
            (b'Weapon', item.get('SubType', '').encode(), item.get('Name').encode())), 10, (), ()


def lock_perks():
    """Names of perks that a Lock of moves.xml asks for."""
    return {p.get('Name') for l in ET.parse(PK.SOURCE).getroot().iter('Locks') for p in l.iter('Perk')}


def fighter_key(side, weapon, asked, item=None, perks=()):
    """The name of a loadout of the pack of the act: 'opponent/Claws', with '/ITEM' for a weapon some Lock names, with '+Shuriken' for
    a ranged weapon and '+PERK' for every perk that opens Moves and that not every Warrior has."""
    key = f'{side}/{weapon[0].decode()}' + (f'/{weapon[1].decode()}' if weapon[1].decode() in asked else '')
    if item is not None:
        key += f'+{item.get("SubType")}' + (f'/{item.get("Name")}' if item.get('Name') in asked else '')
    return key + ''.join(f'+{p.decode()}' for p in perks)


def child_models(item, skeleton=None, *clothes):
    if item.get('Type') == 'Skeleton':
        return models({'Skeleton': item})
    return models({**{catalogue()[n].get('Type'): catalogue()[n] for n in clothes}, 'Skeleton': catalogue()[skeleton or BONES.get(item.get('Type'), MISSILE)], 'Weapon': item})


FISTS = (b'Fists', b'Fists', 0)
# The punching bag of the dojo: a skeleton of its own, no weapon and no perks. It has nothing to lose, so its bare twin is the same.
BAG = (((b'Skeleton', b'SkeletonPunchingBag', b'SkeletonPunchingBag'),), 10, (), ())


def loadouts(weapons, perks):
    """Four of them: both fighters, then both after the loss of their weapons."""
    return [loadout(w, perks[i], perks[i ^ 1]) for row in (weapons, (FISTS, FISTS)) for i, w in enumerate(row)]


def battle_loadouts(mine, theirs, player_perks=(), opponent_perks=PK.OPPONENT_PERKS):
    """Weapons and loadouts of two sets of items."""
    weapons = held(mine), held(theirs)
    return weapons, loadouts(weapons, (tuple(player_perks), tuple(opponent_perks)))


def tables_of(weapons, rows):
    """(every SubType, the number of it for each loadout): the opponent's own tables first."""
    names = list(dict.fromkeys((weapons[1][0], weapons[0][0], FISTS[0])))
    return tuple(names), tuple(names.index(row[0][1][1]) for row in rows)


class Maker:
    """The original loaders once, then the files of any number of pairs."""

    def __init__(self):
        started = time.time()
        self.world = PK.load_world(OriginalFightWeapons)
        o = self.world.o
        self.settings = o.load_hit_settings()
        self.world.delays = o.load_settings()
        o.load_tactics()
        self.seconds = time.time() - started

    def prepare_pair(self, player_items, where, player_perks=(), start=None, ptr=4):
        return prepare_pair(self.world, self.settings, player_items, where, player_perks, start, ptr)


def prepare_pair(world, settings, player_items, where, player_perks=(), start=None, ptr=4):
    """The files of one battle.

    player_items: names of list.xml, the last one of a slot wins (PLAYER_ITEMS first for the body of a new player)
    where: (zone, battle, fight[, number of the Warrior]) of stages.xml
    player_perks: PK.MOVE_PERKS the player owns; start: {name: number} of the attributes of the player, None for level 1
    """
    import sf2_fight_battles_assets as BA
    from sf2_fight_ai_oracle import TABULAR_TYPE
    from sf2_fight_rules import read_rules
    from sf2_fight_tactics import read_tactics
    started, o = time.time(), world.o
    mine, theirs = worn([*PLAYER_ITEMS, *player_items]), B.items(where)
    missing = [f'{who}: {slot} {row[slot].get("Name")}' for who, row in (('player', mine), ('opponent', theirs)) for slot in ('Ranged', 'Magic')
               if slot in row and not row[slot].get('Name').startswith('No')]
    weapons, rows = battle_loadouts(mine, theirs, player_perks)
    o.retable(weapons)
    pack = PK.Pack(world, rows[0], ptr, more=rows[1:], unarmed=BARE)
    turns = PK.directions(world, pack)
    attributes = [(k if isinstance(k, bytes) else k.encode(), v) for k, v in (dict(start).items() if start else H.starting_attributes())]
    team = B.team(where, attributes)
    files = dict(pack=pack.data, turns=turns, hits=H.compile_hits(world, pack, settings, team, [w[1] for w in weapons]),
                 player=compile_model_scene(models(mine)), opponent=compile_model_scene(models(theirs)))
    with BA.fighting(where):
        rules, tactic = read_rules(o), read_tactics(world, pack)
    names, numbers = tables_of(weapons, rows)
    if o.read_tactic(tactic['name'])['type'] == TABULAR_TYPE:
        files['tables'], _ = TT.compile_tables(world, pack, tactic['name'], names, numbers)
    text = lambda row: {slot: item.get('Name') for slot, item in row.items()}
    manifest = dict(
        where='/'.join(map(str, where)), items=dict(player=text(mine), opponent=text(theirs)), loadouts=dict(player=0, opponent=1, unarmed=BARE),
        weapons=[dict(subtype=w[0].decode(), name=w[1].decode(), damage=w[2]) for w in weapons],
        files={k: dict(bytes=len(v), sha256=sha256(v), crc32=zlib.crc32(v)) for k, v in files.items()},
        moves=len(pack.chosen[0]), animations=len(pack.writer.clip_of), rules=rules, tactic=tactic, perks=B.perks(where),
        sources=dict(player=[p.relative_to(ROOT).as_posix() for p in models(mine)], opponent=[p.relative_to(ROOT).as_posix() for p in models(theirs)],
                     tables=[p for p in o.table_paths if p.endswith('.atf')]),
        not_ported=missing, seconds=round(time.time() - started, 2))
    return dict(files=files, manifest=manifest, team=team)


# ------------------------------------------------------------ one pack for the whole act
# Weapons the shop of act 1 sells or the game gives there, one item for each SubType (an upgrade or another item of the same SubType
# opens the same Moves; no Lock asks for the name of these).
ACT1_PLAYER = ('Fists', 'WEAPON_KNIVES', 'WEAPON_KNUCKLES', 'WEAPON_SAI', 'WEAPON_STEEL_BATONS', 'WEAPON_NINJA_SWORD', 'WEAPON_MACHETE',
               'WEAPON_SUPER_KUSARIGAMA', 'WEAPON_NUNCHAKU')
ACT1_ZONES = ('ZONE_1', 'Punchbag')


def opponent_weapons(zones=ACT1_ZONES):
    """Names of the weapons of every Warrior with items of its own, and of every Warrior a Group of these fights can give."""
    root = ET.parse(B.STAGES).getroot()
    templates = {t.get('Name'): t for t in root.iter('Template')}
    groups = {g.get('Name'): g.findall('Warrior') for g in root.iter('WarriorGroup')}
    out, todo, done = {}, [], set()
    for zone in zones:
        todo += root.find(f"./Zones/Zone[@Name='{zone}']").iter('Warrior')
    while todo:
        row = todo.pop(0)
        for g in row.iter('Group'):
            if g.get('Name') not in done:
                done.add(g.get('Name'))
                todo += groups[g.get('Name')]
        weapon = None
        while row is not None and weapon is None:
            weapon = next((i for i in reversed(row.findall('Items/*')) if i.get('Name') in catalogue() and
                           catalogue()[i.get('Name')].get('Type') == 'Weapon'), None)
            row = templates.get(row.get('Template'))
        if weapon is not None:
            out[weapon.get('Name')] = catalogue()[weapon.get('Name')].get('SubType')
    return out


BOMB = 'PERK_ITEM_SPECIAL_TIME_BOMB'         # opens the Trigger BombStart of its owner, which makes the player Bomb of these two items
BOMB_ITEMS = ('SkeletonMagic', 'LIGHTNING')


# Perks whose owner makes players of his own in a fight, by a Trigger or by a Move they open: the beginning of the name -> [(skeleton, item, clothes..)].
CENTURION = 'ARMOR_CENTURION', 'HELM_CRESCENT'
MAKERS = {BOMB: [BOMB_ITEMS], 'PERK_EARTHQUAKE': [('SkeletonMagic', 'MAGIC_BUTCHER_EARTHQUAKE')], 'PERK_HERMITSTORM': [('SkeletonMagic', 'HERMIT_STORM')],
          'PERK_MINE': [('SkeletonMissile', 'MAGIC_MINE')],
          'PERK_ASSISTANTS': [('Skeleton', name, *CENTURION) for name in ('WEAPON_NODACHI', 'WEAPON_BG_NAGINATA', 'WEAPON_BG_YARI', 'WEAPON_BG_GLAIVE')]}
# Kinds of weapons whose own Moves do: ShogunSuperSlash and ShogunDoubleSlash throw the short blade, which is a skeleton and nothing else.
BLADE = 'SkeletonShogunWakidzashi'
# Of act 7: the bullets of the tonfa guns and of the rifle (three of one Move), the arrow, the earthquake of the power fists, the flame of the batons.
MAKING_WEAPONS = {'ShogunKatana': [(BLADE, BLADE)], 'TonfaGuns': [('SkeletonMissile', 'SkeletonTonfa')], 'Rifle': [('SkeletonMissile', 'SkeletonTonfa')],
                  'Glaivebow': [('SkeletonMissile', 'GlaivebowArrow')], 'PowerFists': [('SkeletonMagic', 'POWER_FISTS_EARTHQAKE')],
                  'FireBatons': [('SkeletonMagic', 'SkeletonMagic')]}
# What is thrown and makes a second player beside itself, by a name of its own: the picture of the saw, the bullet of the blaster.
MAKING_RANGED = {'CircularSaw': [('SkeletonMissile', 'SkeletonCircularSaw')], 'Blaster': [('SkeletonMissile', 'BlasterBullet')]}


def made_by(perks, weapon=None):
    """[(skeleton, item, clothes..)] that a fighter with these perks and this SubType of a weapon needs among his children."""
    names = [p.decode() if isinstance(p, bytes) else p for p in perks]
    return [*MAKING_WEAPONS.get(weapon, ()), *(kit for start, kits in MAKERS.items() if any(n.startswith(start) for n in names) for kit in kits)]


def is_assistant(row):
    """A loadout of child_loadout for one of the four of PERK_ASSISTANTS."""
    called = {name.encode() for _, name, *_ in MAKERS['PERK_ASSISTANTS']}
    return any(kind == b'Weapon' and name in called for kind, _, name in row[0])


def without_bomb(name):
    """The name of a loadout without its bomb perks: they open a Trigger and no Move, so the tables of the Tactics are the same."""
    return '+'.join(p for p in name.split('+') if not p.startswith(BOMB))


MANY = ()                                   # SubTypes the port cannot throw yet: none
THROWN = ('Shuriken', 'Kunai')              # SubTypes compared with the original (tools/verify-fight-children.py)


def opponent_kits(wanted, stages=None):
    """[(weapon, ranged item or None, perks)] of the opponents of these fights that hold more than a weapon: a ranged weapon of THROWN, or
    perks of their Warriors that a Lock asks for (PERK_INVISIBILITY opens InvisibilityCloakPlayer). Every row of a Group is asked."""
    stages, locks, out = stages or AN.NativeStages(wanted), lock_perks(), {}
    common = {p.decode() for p in PK.MOVE_PERKS}
    group_sizes = {g.get('Name'): len(g.findall('Warrior')) for g in AN.cached_stages_root(B.STAGES).iter('WarriorGroup')}
    for where in stages.warriors:
        random_rows = [g for g in stages.groups_of(where) if g.get('Random')]
        count = max([group_sizes[r['Name']] for r in random_rows if r['Name'] in group_sizes] or [1])
        for row in range(count) if random_rows else (None,):
            for info in stages.opponents(where, row):
                items = {slot: catalogue()[name] for slot, name in stages.read(info)['items'].items()}
                if 'Weapon' not in items or 'Skeleton' not in items:
                    continue
                item, perks = ranged(items), extra_perks(warrior_perks(stages, where, row), locks, common)
                if item is not None and item.get('SubType') not in THROWN:
                    item = None
                if item is not None or perks:
                    weapon = held(items)
                    out.setdefault((weapon[0], item.get('SubType') if item is not None else None, perks), (weapon, item, perks))
    return list(out.values())


def extra_perks(names, locks=None, common=None):
    """Those of a Warrior's perks that open Moves or Triggers and are not in PK.MOVE_PERKS."""
    locks = lock_perks() if locks is None else locks
    common = {p.decode() for p in PK.MOVE_PERKS} if common is None else common
    return tuple(p.encode() for p in sorted((set(names) & locks) - common))


def named_in_locks():
    """Names of items that a Lock of moves.xml asks for."""
    return {i.get('Name') for l in ET.parse(PK.SOURCE).getroot().iter('Locks') for i in l.iter('Item') if i.get('Name')}


def child_key(item, asked=()):
    return f'child/{item.get("SubType")}' + (f'/{item.get("Name")}' if item.get('Name') in asked else '')


def act_loadouts(player=ACT1_PLAYER, zones=ACT1_ZONES, kits=None):
    """[(name, loadout)]: 'player/SubType/n' with the first n perks of PK.MOVE_PERKS, 'opponent/SubType' (with '/ITEM' for an item
    some Lock names); then the same number of them with 'bare/' before the name, what a shock leaves of each."""
    rows, asked = {}, named_in_locks()
    for name in player:
        weapon = held({'Weapon': catalogue()[name]})
        for n in range(len(PK.MOVE_PERKS) + 1):
            rows[f'player/{weapon[0].decode()}/{n}'] = loadout(weapon, PK.MOVE_PERKS[:n])
    for name, sub in sorted(opponent_weapons(zones).items(), key=lambda r: (r[1], r[0])):
        key = f'opponent/{sub}' + (f'/{name}' if name in asked else '')
        rows.setdefault(key, loadout(held({'Weapon': catalogue()[name]}), PK.OPPONENT_PERKS))
    rows['opponent/PunchingBag'] = BAG
    # Behind all of these: who throws or has perks of its own (kits of opponent_kits), then what is thrown, 'child/Shuriken'.
    thrown = {}
    for weapon, item, perks in opponent_kits(act_fights(zones)) if kits is None else kits:
        rows[fighter_key('opponent', weapon, asked, item, perks)] = with_ranged(loadout(weapon, PK.OPPONENT_PERKS + perks), item)
        if item is not None:
            thrown.setdefault(child_key(item, asked), child_loadout(item))
        for bones, name, *_ in made_by(perks):
            thrown.setdefault(child_key(catalogue()[name], asked), child_loadout(catalogue()[name], bones))
    for sub in dict.fromkeys(key.split('/')[1].split('+')[0] for key in rows):
        for bones, name, *_ in made_by((), sub):
            thrown.setdefault(child_key(catalogue()[name], asked), child_loadout(catalogue()[name], bones))
    rows.update(thrown)
    # Shop try-on animations (moves.xml: ShopArmor, ShopHelm, Shop*SuperSlash, Screen locks 1/3/2).
    # Their Screen != 10 (Fight), so no fight loadout selects them and fight digests stay unchanged.
    rows['shop/Armor'] = shop_loadout(FISTS, 1)
    rows['shop/Helm'] = shop_loadout(FISTS, 3)
    for name in player:
        weapon = held({'Weapon': catalogue()[name]})
        if weapon[0] != b'Fists':
            rows[f'shop/{weapon[0].decode()}'] = shop_loadout(weapon, 2)
    whole = {*thrown, 'opponent/PunchingBag'}                   # nothing to lose: the bare twin is the same
    bare = lambda row: ((*loadout(FISTS)[0], *(i for i in row[0] if i[0] == b'Ranged')), *loadout(FISTS, row[2])[1:])
    return list(rows.items()) + [('bare/' + k, row if k in whole else bare(row)) for k, row in rows.items()]


def prepare_act(world, ptr=4, rows=None):
    """(Pack, SFDR bytes, manifest) of every loadout of the act in one SFMV; Sf2FightPack.unarmed is the number of armed ones."""
    started = time.time()
    rows = rows or act_loadouts()
    armed = len(rows) // 2
    require(len(rows) <= 255 and all(rows[n + armed][0] == 'bare/' + rows[n][0] for n in range(armed)), 'numbers of the loadouts')
    seen, plain = {}, PK.select

    def once(w, row):                       # the unarmed ones repeat
        if row not in seen:
            seen[row] = AN.native_select(w, row)
        return seen[row]
    PK.select = once
    try:
        pack = PK.Pack(world, rows[0][1], ptr, more=tuple(row for _, row in rows[1:]), unarmed=armed)
    finally:
        PK.select = plain
    turns = PK.directions(world, pack)
    weights = [struct.unpack('<f', bytes(world.o.uc.mem_read(world.moves[k]['arm'] + 0xa0, 4)))[0] for k in pack.chosen[0]]     # as sf2_fight_style_assets.py
    manifest = dict(pack.manifest(world), loadouts={name: n for n, (name, _) in enumerate(rows[:armed])}, unarmed=armed,
                    loadout_moves={name: len(seen[row][0]) for name, row in rows[:armed]}, move_weights=weights,
                    shop_moves=shop_moves(world, rows[:armed], seen),
                    turns=dict(bytes=len(turns), sha256=sha256(turns)), seconds=round(time.time() - started, 1))
    return pack, turns, manifest


# ------------------------------------------------------------ battles on the pack of the act
RANGED_RULES = {'NoBulletsReplenishment': 'ranged: bullets do not come back between rounds', 'RechargeMagicEachRound': 'magic: a full charge each round'}
SILENT_RULES = {'Description'}              # a text of the map
# What an <Attributes> of the Rules may name: totals of a fighter, every one a row of the SFHT (0x4a4ad738). One with a Round is not in it.
RULE_ATTRIBUTES = {'DamageFactor', 'MagicDamage', 'RangedDamage', 'BodyDefense', 'HeadDefense', 'Lifesteal', 'MagicPainRecharge', 'MagicDamageRecharge'}


def battle_rules(where):
    """(DamageFactor rows of the player and of the opponent, SetTactic or None, what is not ported)."""
    _, battle, fight = B.elements(where)
    out, tactic, missing = {'Player': [], 'Bot': []}, None, []
    for source in (battle, fight):
        for r in source.findall('Rules/*'):
            if r.get('Eclipse') == '1' or r.tag in SILENT_RULES or (r.get('Round') and r.tag in ('Attributes', 'Perk')):    # engine/src/battle_rules.c; sf2_warrior_perks.py
                continue
            if r.tag == 'Attributes' and r.get('ApplyTo') in out and set(r.attrib) <= {'ApplyTo', *RULE_ATTRIBUTES}:
                out[r.get('ApplyTo')] += [(k.encode(), float(v)) for k, v in r.attrib.items() if k != 'ApplyTo']
            elif r.tag == 'SetTactic':
                tactic = r.get('Name')
            elif r.tag in RANGED_RULES:
                missing.append(RANGED_RULES[r.tag])
            else:
                missing.append(f'rule {r.tag} ' + ' '.join(f'{k}={v}' for k, v in r.attrib.items()) + (f' ({len(r)} rows)' if len(r) else ''))
    return out, tactic, list(dict.fromkeys(m.strip() for m in missing))


_PERK_INDEX_CACHE = {}


def warrior_perks(stages, where, row):
    """Names of the perks of a Warrior, of the rows its Groups give and of all their Templates."""
    key = str(B.STAGES)
    idx = _PERK_INDEX_CACHE.get(key)
    if idx is None:
        root = AN.cached_stages_root(B.STAGES)
        idx = (
            {t.get('Name'): t for t in root.iter('Template')},
            {g.get('Name'): g.findall('Warrior') for g in root.iter('WarriorGroup')},
        )
        _PERK_INDEX_CACHE[key] = idx
    templates, groups = idx
    element, names = stages.elements[stages.warriors[where]], []
    todo = [element] + [groups[g.get('Name')][(row or 0) % len(groups[g.get('Name')])] for g in element.findall('Groups/Group')]
    while todo:
        e = todo.pop()
        names += [p.get('Name') for p in e.findall('Perks/Perk')]
        if e.get('Template') in templates:
            todo.append(templates[e.get('Template')])
    return sorted(set(names))


class Battles:
    """Files of the fights of stages.xml on one pack of the act. Use one object for all of them: equal files are one file."""

    def __init__(self, maker, pack, loadout_numbers, fights, need_models=True):
        self.maker, self.pack, self.numbers, self.files = maker, pack, loadout_numbers, {}
        self.stages, self.asked, self.need_models = AN.NativeStages(fights), named_in_locks(), need_models
        self._group_sizes = {g.get('Name'): len(g.findall('Warrior')) for g in AN.cached_stages_root(B.STAGES).iter('WarriorGroup')}
        self._lock_perks = lock_perks()
        self._common_perks = {p.decode() for p in PK.MOVE_PERKS}
        self.prepared, self.made_tables = {}, {}

    def keep(self, folder, data, suffix):
        name = f'{folder}/{sha256(data)[:12]}.{suffix}'
        self.files[name] = data
        return dict(file=name, bytes=len(data), crc32=zlib.crc32(data), sha256=sha256(data))

    def prepare_battle(self, where, start=None):
        """Everything of one fight but the player: its opponents in their order, each with every variant a Random group can give.

        start: the attributes of the player written into the SFHT, level 1 without items by default. The file has a row for every
        attribute, so that sf2_fight_session_set_attributes can put the numbers of the real player there."""
        import sf2_fight_battles_assets as BA
        import sf2_fight_tactics as TA
        from sf2_fight_ai_oracle import TABULAR_TYPE
        from sf2_fight_rules import read_rules
        o, world = self.maker.world.o, self.maker.world
        where = tuple(where[:3])
        factors, forced, missing = battle_rules(where)
        warriors = [w for w in self.stages.warriors if w[:3] == where]
        if not warriors:
            missing.append('no Warrior in this fight: its opponents come from another place')
            return dict(where='/'.join(where), status='missing', not_ported=missing, fight_not_ported=missing, opponents=[])
        with BA.fighting(where):
            kept = o.heap                   # the XML readers of the rules take memory that nobody gives back
            rules = read_rules(o)
            o.heap = kept
        level_one, names = dict(start or H.starting_attributes()), [n.encode() for _, n in self.stages.keys]
        player = [(n, level_one.get(n, 0)) for n in names]
        player = [(n, int(v + sum(f for k, f in factors['Player'] if k == n))) for n, v in player]
        out = []
        for where_w in warriors:
            element = self.stages.elements[self.stages.warriors[where_w]]
            stop = [f'{k}="{element.get(k)}": a target that does not fight' for k in ('NotAI', 'NotAnimation') if element.get(k) == '1']
            random_rows = [g for g in self.stages.groups_of(where_w) if g.get('Random')]
            count = max([self._group_sizes[r['Name']] for r in random_rows if r['Name'] in self._group_sizes] or [1])
            slots = {}
            for row in range(count) if random_rows else (None,):
                for k, info in enumerate(self.stages.opponents(where_w, row)):
                    slots.setdefault(k, []).append((row, self.stages.read(info)))
            for k, variants in slots.items():
                tactic = forced or element.get('Tactic')
                entry = dict(tactic=tactic, no_doubles=any(g.get('NoDoubles') == '1' for g in random_rows), variants=[])
                for row, got in variants:
                    entry['variants'].append(self.opponent(where_w, row, got, player, factors['Bot'], rules, stop, tactic))
                out.append(entry)
        wanted = {v['tactic_number'] for e in out for v in e['variants'] if v['tactic_number'] is not None}
        tactics = {}
        for name, cheat in sorted(wanted):
            kept = TA.warrior
            TA.warrior = lambda: (name, cheat)
            try:
                t = TA.read_tactics(world, self.pack)
                tactics[f'{name}/{cheat}'] = dict(t, tabular=o.read_tactic(name)['type'] == TABULAR_TYPE)
            except RuntimeError as error:
                tactics[f'{name}/{cheat}'] = None
                missing.append(f'Tactic {name}: {error}')
            finally:
                TA.warrior = kept
        for e in out:
            for v in e['variants']:
                v['tactic'] = None if v['tactic_number'] is None else '{}/{}'.format(*v.pop('tactic_number'))
        parts = list(dict.fromkeys(missing + [m for e in out for v in e['variants'] for m in v['not_ported']]))
        playable = all(any(v['playable'] for v in e['variants']) and (e['variants'][0]['tactic'] is None or tactics[e['variants'][0]['tactic']]) for e in out)
        return dict(where='/'.join(where), status='ready' if playable and not parts else 'playable' if playable else 'missing', not_ported=parts, fight_not_ported=missing, rules=rules,
                    rounds=rules['rounds'], player_rules=[[k.decode(), v] for k, v in factors['Player']], opponents=out, tactics=tactics)

    def tables(self, variant, tactic):
        """None, or (key, bytes) of the SFTT of the opponent's weapon and of the Fists a shock leaves it."""
        if not tactic or not tactic['tabular'] or 'weapon' not in variant:
            return None
        sub = variant['weapon']['subtype'].encode()
        key = f'{tactic["name"].lower()}_{sub.decode().lower()}'
        if key not in self.made_tables:
            weapon = held({'Weapon': catalogue()[variant['weapon']['name']]})
            self.maker.world.o.retable((FISTS, weapon))
            names = tuple(dict.fromkeys((sub, b'Fists')))
            self.made_tables[key], _ = TT.compile_tables(self.maker.world, self.pack, tactic['name'], names, bare_from=len(self.numbers))
        return key, self.made_tables[key]

    def opponent(self, where, row, got, player, factors, rules, stop, tactic):
        worn_items = {slot: catalogue()[name] for slot, name in got['items'].items()}
        missing = list(stop)
        for slot in ('Ranged', 'Magic'):
            name = got['items'].get(slot, 'No')
            sub = None if name.startswith('No') else catalogue()[name].get('SubType')
            if sub and sub not in THROWN and f'{slot.lower()}/{sub}' not in self.numbers:
                missing.append(f'{slot.lower()} part: {name}')
        perks = warrior_perks(self.stages, where, row)
        from sf2_fight_triggers import ACT_1, OF_WARRIORS
        item, own = ranged(worn_items), extra_perks(perks, self._lock_perks, self._common_perks)
        others = [i for i in (item, magic(worn_items)) if i is not None and i.get('SubType') not in THROWN and f'{i.get("Type").lower()}/{i.get("SubType")}' in self.numbers]
        item = item if item is not None and item.get('SubType') in THROWN else None
        known = {p.decode() for p in (*PK.MOVE_PERKS, *own)} | {'PERK_BEGINNER', *ACT_1, *OF_WARRIORS}
        missing += [f'perk {p}' for p in perks if p not in known]
        row_out = dict(row=row, items=got['items'], first_name=got['first_name'], avatar=got['avatar'], perks=['PERK_BEGINNER'] if 'PERK_BEGINNER' in perks else [],
                       tactic_number=None, playable=False, not_ported=missing)
        bag = 'Weapon' not in worn_items and 'Skeleton' in worn_items and worn_items['Skeleton'].get('SubType') == 'SkeletonPunchingBag'
        if not bag and ('Weapon' not in worn_items or 'Skeleton' not in worn_items):
            missing.append('no weapon or no skeleton')
            return row_out
        if bag:                             # NotAI and NotAnimation are what it is; a Tactic stands in the file and nobody asks it
            row_out['not_ported'] = missing = [m for m in missing if m not in stop]
            stop, tactic = [], tactic or 'Standard'
        weapon = FISTS if bag else held(worn_items)
        key = 'opponent/PunchingBag' if bag else fighter_key('opponent', weapon, self.asked, item, own)
        if key not in self.numbers:
            missing.append(f'the pack has no Moves of {key}')
            return row_out
        attributes = [(n, int(v + sum(f for k, f in factors if k == n))) for n, v in got['attributes']]
        team = [(1, player, []), (0, attributes, got['align'])]
        # Always with the part about the weapon of a shock: the player may hold one.
        hits = H.compile_hits(self.maker.world, self.pack, self.maker.settings, team, [b'the weapon of the player', weapon[1]])
        row_out.update(playable=not stop, loadout=self.numbers[key], loadout_name=key, weapon=dict(subtype=weapon[0].decode(), name=weapon[1].decode()),
                       hits=self.keep('hits', hits, 'sfht'),
                       tables=f'{weapon[0].decode().lower()}', tactic_number=(tactic, got['cheat']) if tactic else None,
                       attributes=[[k.decode(), v] for k, v in attributes], align=len(got['align']))
        if self.need_models:
            row_out['model'] = self.keep('model', compile_model_scene(models(worn_items)), 'sfm')
        # Sf2FightChildSpec: item, loadout, model
        made = [(item, 'Ranged', MISSILE)] if item is not None else []
        made += [(catalogue()[name], name, bones, *clothes) for bones, name, *clothes in made_by(own, weapon[0].decode())]
        if others:                          # the console adds these rows to the loadout of the opponent
            row_out['more'] = [f'{i.get("Type").lower()}/{i.get("SubType")}' for i in others]
            made += [(i, i.get('Type'), BONES[i.get('Type')]) for i in others]
            made += [(catalogue()[name], name, bones) for i in others for bones, name in MAKING_RANGED.get(i.get('SubType'), ())]
        for what, called, bones, *clothes in made:
            name = child_key(what, self.asked)
            c_entry = dict(name=what.get('Name'), item=called, skeleton=bones, clothes=clothes, loadout=self.numbers[name], loadout_name=name)
            if self.need_models:
                c_entry['model'] = self.keep('model', compile_model_scene(child_models(what, bones, *clothes)), 'sfm')
            row_out.setdefault('children', []).append(c_entry)
        return row_out


def act_tables(world, pack, manifest, tactic_name, opponent_subtype, loadout_name=None, player=ACT1_PLAYER, details=None):
    """SFTT of an opponent with this weapon against every weapon of the player, on the pack of the act.

    Every pair is loaded by itself, as the original does it for a fight. The file keeps one table of each Move the player can play
    with any weapon. Checked: all pairs that have a table for a Move have the same one, and a Move that the player can play with the
    weapon of a pair has a table in the file only if that pair has it. Answers are kept for the opponent's loadout and its bare twin."""
    o, sub = world.o, opponent_subtype.encode() if isinstance(opponent_subtype, str) else opponent_subtype
    arms = [world.moves[k]['arm'] for k in pack.chosen[0]]
    names, armed = manifest['loadouts'], manifest['unarmed']
    key = loadout_name or next(k for k in names if without_bomb(k).split('/')[:2] == ['opponent', sub.decode()])
    if key not in names:                                        # only the twin with a bomb is in the pack
        key = next(k for k in names if without_bomb(k) == key)
    moves = lambda n: {world.moves[k]['arm'] for k in loadout_moves(world, pack, n)}
    own = held({'Weapon': next(i for i in catalogue().values() if i.get('Type') == 'Weapon' and (i.get('SubType') or '').encode() == sub)})
    mine = tuple(dict.fromkeys((sub, b'Fists')))
    atf_cache = AN.shared_atf_cache()
    builder = AN.NativeTables(o, arms, tactic_name, mine, (), armed, atf_cache=atf_cache)
    builder.answers = moves(names[key]) | moves(names[key] + armed)
    given, same, missing, loads = {}, {}, set(), []
    for name in player:
        weapon = held({'Weapon': catalogue()[name]})
        builder.set_pair(weapon[0], own[0])
        if details is not None:
            loads.append(dict(
                player=weapon[0].decode(),
                files=[p.rsplit('/', 1)[-1] for p, _, _ in atf_cache.pair_paths(weapon[0], own[0]) if atf_cache.get_file(p) is not None],
            ))
        top = max(int(k.rsplit('/', 1)[1]) for k in names if k.startswith(f'player/{weapon[0].decode()}/'))
        number = names[f'player/{weapon[0].decode()}/{top}']
        plays = moves(number) | moves(number + armed)
        for arm in arms:
            if arm not in plays:
                continue
            for kind in TT.KINDS:
                for w in mine:
                    place, groups = (arm, kind, w), builder.groups_of(arm, kind, w)
                    if not groups:
                        missing.add(place)
                        continue
                    content = builder.content(groups[0])
                    require(same.setdefault(place, content) == content, f'{sub.decode()} against {weapon[0].decode()}: another {kind} table of {builder.name(arm)}')
                    if place not in given:
                        given[place] = builder.write_set(groups[0], kind)
    lost = sorted({builder.name(a).decode() + ' ' + k for a, k, _ in missing & set(given)})
    require(not lost, f'{sub.decode()}: a table only against some weapons that can play the Move: {lost[:6]}')
    builder.given, builder.asked = given, None
    data = builder.build(struct.unpack_from('<I', pack.data, 28)[0])
    if details is not None:
        details.update(tables=len(given), sizes=builder.sizes, loads=loads)
    return data


def loadout_moves(world, pack, number):
    """Numbers of the corpus of the Moves a loadout of the pack gives."""
    cache = pack.__dict__.setdefault('moves_of', {})
    row = pack.loadouts[number]
    if row not in cache:
        cache[row] = AN.native_select(world, row)[0]
    return cache[row]


_battles = {}


def prepare_battle(world, settings, pack, manifest, where, number=0):
    """One Warrior of a fight for the application, after one prepare_act; number counts the opponents that come one after another.

    hits: SFHT bytes; loadout: a name of manifest['loadouts']; models: names [skeleton, weapon, armour, helm] of list.xml, '' for none;
    rules, tactic: read_rules, read_tactics (None for a target that does not fight); tables: None or (key, bytes), equal keys for equal
    bytes; perks: the Trigger perks the port runs; not_ported: words; enemies: how many opponents; avatar, first_name; variants: the
    other rows a Random group can give, each with row, loadout, models, avatar, first_name, hits. Opponent number n gets row n, so that
    number 0 is the first one and a group without repeats gives every row once."""
    from types import SimpleNamespace
    key = sha256(pack.data)
    if key not in _battles:
        _battles[key] = Battles(SimpleNamespace(world=world, settings=settings), pack, manifest['loadouts'], act_fights())
    made = _battles[key]
    name = tuple(where[:3])
    if name not in made.prepared:
        made.prepared[name] = made.prepare_battle(name)
    battle = made.prepared[name]
    require(number < len(battle['opponents']), f'{"/".join(name)}: {len(battle["opponents"])} opponents, no number {number}: {battle["not_ported"]}')
    rows = battle['opponents'][number]['variants']
    chosen = number % len(rows)

    def plain(v):
        worn_items = {slot: catalogue()[n] for slot, n in v['items'].items()}
        return dict(row=v['row'], hits=made.files[v['hits']['file']] if 'hits' in v else None, loadout=v.get('loadout_name'),
                    models=[worn_items[s].get('Model') or '' if s in worn_items else '' for s in MODEL_ORDER], avatar=v['avatar'], first_name=v['first_name'],
                    perks=v['perks'], not_ported=list(dict.fromkeys(v['not_ported'] + battle['fight_not_ported'])))
    mine = rows[chosen]
    tactic = battle['tactics'].get(mine['tactic']) if mine['tactic'] else None
    return dict(plain(mine), rules=battle['rules'], tactic=tactic, tables=made.tables(mine, tactic), enemies=len(battle['opponents']),
                variants=[plain(v) for n, v in enumerate(rows) if n != chosen], status=battle['status'])


def act_fights(zones=ACT1_ZONES):
    root = ET.parse(B.STAGES).getroot()
    return [(z, b.get('Name'), f.get('Name')) for z in zones for b in root.find(f"./Zones/Zone[@Name='{z}']").findall('Battle') for f in b.findall('Fight')]


def zone_report(at):
    """Every fight of act 1: its files under at/battles, the report at/zone1.json."""
    import json
    started, maker = time.time(), Maker()
    pack, _, manifest = prepare_act(maker.world)
    fights = act_fights()
    battles = Battles(maker, pack, manifest['loadouts'], fights)
    print(f'loaded {time.time() - started:.0f} s, {len(fights)} fights', flush=True)
    rows = {}
    for where in fights:
        name = '/'.join(where)
        rows[name] = battles.prepare_battle(where)
        print(name, rows[name]['status'], rows[name]['not_ported'][:4], flush=True)
    for name, data in battles.files.items():
        (at / 'battles' / name).parent.mkdir(parents=True, exist_ok=True)
        (at / 'battles' / name).write_bytes(data)
    total = {k: sum(r['status'] == k for r in rows.values()) for k in ('ready', 'playable', 'missing')}
    sizes = {k: [sum(n.startswith(k) for n in battles.files), sum(len(d) for n, d in battles.files.items() if n.startswith(k))] for k in ('model', 'hits')}
    report = dict(pack=dict(bytes=len(pack.data), sha256=sha256(pack.data)), total=total, files=sizes, seconds=round(time.time() - started), fights=rows,
                  items_not_in_list=battles.stages.unknown)
    (at / 'zone1.json').write_text(json.dumps(report, indent=1) + '\n')
    print(json.dumps(dict(total=total, files=sizes, seconds=report['seconds'], items_not_in_list=battles.stages.unknown)))


def main():
    """Sizes and time of the files of some battles: sf2_weapons.py ZONE_1/Tournament/2=WEAPON_KNIVES ..."""
    import json
    import sys
    if sys.argv[1:2] == ['zone']:
        zone_report(ROOT / (sys.argv[2] if len(sys.argv) > 2 else 'build/recovery/weapons'))
        return
    maker = Maker()
    print(f'loaders: {maker.seconds:.1f} s', flush=True)
    if sys.argv[1:2] == ['act']:
        pack, turns, out = prepare_act(maker.world)
        at = ROOT / (sys.argv[2] if len(sys.argv) > 2 else 'build/recovery/weapons')
        (at / 'act1.sfmv').write_bytes(pack.data)
        (at / 'act1.sfdr').write_bytes(turns)
        (at / 'act1.json').write_text(json.dumps(out, indent=2) + '\n')
        print(json.dumps({k: out[k] for k in ('bytes', 'sha256', 'animation_files', 'animation_bytes', 'relocations', 'unarmed', 'loadouts', 'loadout_moves', 'seconds')}), len(out['moves']))
        return
    for word in sys.argv[1:]:
        place, _, weapon = word.partition('=')
        where = tuple(place.split('/'))
        out = maker.prepare_pair([weapon] if weapon else [], where[:3] + tuple(int(n) for n in where[3:]))['manifest']
        print(place, json.dumps(dict(weapons=[w['name'] for w in out['weapons']], moves=out['moves'], bytes={k: v['bytes'] for k, v in out['files'].items()},
                                     not_ported=out['not_ported'], seconds=out['seconds'])), flush=True)


if __name__ == '__main__':
    main()
