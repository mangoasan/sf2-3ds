#!/usr/bin/env python3
"""One pack of Moves for every act that is in the game: the fights of all its zones, every weapon a player of these acts can hold.

The pack of act 1 (tools/sf2_act_files.py, moves/act.*) stays as it is and serves act 1 with its own weapons; everything else comes from
here (docs/ACT2_PLAN.md):

moves/all/act.sfmv         the Moves without their animations; act.sfdr, act.sf2, shown.sf2, warriors.sf2 as those of act 1
moves/all/act.sfcl         the animations and which loadout plays which of them: a fight loads only those of its two fighters
battle/all/<id>.sf2, tactic/all/<tactic>_<weapon>.sftt, hits/<sum>.sfht
moves/packs.sf2 (TREE)     which pack has which zone and which weapons of the player; the first one that has both is taken

The console copies the four loadouts of a fight to the numbers 0..3 (sf2_fight_pack_pair), so that the file may hold more than 255, and
the tables of the Tactics say "unarmed from number 2 on".

    sf2_packs.py FOLDER [ZONE/BATTLE/FIGHT ...]     the folder sf2_act_files.py has filled; without fights all of ZONES
    sf2_packs.py --tables N/M                       only fills build/act-tables with every M-th table (several processes)
"""
import ast
import hashlib
import json
import multiprocessing
import os
import re
import struct
import sys
import time
import zlib
import xml.etree.ElementTree as ET
from pathlib import Path
if str(Path(__file__).resolve().parent) not in sys.path:
    sys.path.insert(0, str(Path(__file__).resolve().parent))

import sf2_act_files as F
import sf2_atf_native as AN
import sf2_battle_files as BF
import sf2_battles as B
import sf2_data_files as D
import sf2_fight_pack as PK
import sf2_fight_tactic_tables as TT
import sf2_model_parts
import sf2_move_effects
import sf2_roots
import sf2_struct_files as S
import sf2_warrior_perks
import sf2_weapons as W
from sf2_recovery import INPUT, ROOT, sha256
from sf2_stages_oracle import OriginalStages

ZONES = sf2_roots.PLAYED
PERKS = INPUT / 'unpacked/files/assets/perks.xml'
FOLDER = 'all/'
CLIPS, VERSION = 0x4c434653, 1              # SFCL
require = PK.require


# Rules of a battle the program runs itself from the tree of stages.xml (engine/src/battle_rules.c, sf2_fight_player_equip, sf2_warrior_perks.py).
PORTED_RULES = ('HotGround', 'Ringout', 'Regeneration', 'NoButton', 'NoAnimation', 'RequireItem', 'LoseFall', 'Lifesteal', 'WinStyle', 'WinCombo', 'TimeOutWin', 'Points',
                'Invulnerability', 'NoHealthBar', 'Darkness', 'ChangeFight', 'RandomRule', 'ComplexRule', 'Resistance', 'CurrencyCost', 'WinShock', 'DamageFactor', 'InvertJoystick', 'RandomArea')
# NoBulletsReplenishment (kind 0x14 of 0x4a4beb80) does nothing in the original either: every switch over the kinds has an empty branch for it, no
# reader of the kind (0x4a4bda54) asks for 0x14, and the only counters of bullets are those of magic and of the charges of a raid (0x4a4970fc).
EMPTY_RULES = ('ranged: bullets do not come back between rounds',)
# RechargeMagicEachRound: engine/src/battle_rules.c gives the charge at the start of every round.
# The two fights of the dojo: <NoPerks> (Arena::create gives nobody a perk in training) and the things of the disciple (Assets::draw_pupil).
DONE_RULES = (*EMPTY_RULES, 'magic: a full charge each round', 'rule NoPerks Name=EndStanceClear', *(f'rule RandomAquiredItem Type={t} ApplyTo=Bot' for t in ('Weapon', 'Ranged', 'Magic')))


def still_missing(row):
    """not_ported of sf2_weapons.Battles.prepare_battle without what the program does by now. The words are its own: "rule TAG A=B ..."."""
    out = []
    for text in row:
        if text in DONE_RULES:
            continue
        word = text.split()
        if word[0] == 'rule' and (word[1] in PORTED_RULES or (word[1] == 'RemoveInterval' and 'Type=Block' in word) or
                                  word[1] == 'EquipItem' or (word[1] == 'Perk' and ('ApplyTo=Bot' in word or 'ApplyTo=Player' in word))):
            continue
        out.append(text)
    return out


def drawn_perks(where):
    """Perks of a <RandomRule> that change between the rounds of one fight (the final battle of ZONE_6): the console gives those of the first round
    (sf2_battle_rules_perks). The fights of the Ascension have one round."""
    if where[0] == 'Punchbag':
        return []
    battle = next(b for b in battles_of(where[0]) if b.get('Name') == where[1])
    fight = next(f for f in battle.findall('Fight') if f.get('Name') == where[2])
    count = sum(1 for e in (battle, fight) for r in e.findall('Rules/RandomRule') if r.get('Refresh') == 'EachRound' and int(fight.get('Rounds', '1')) > 1 for p in r.iter('Perk'))
    return [f'{count} perks of a rule that is drawn anew for every round'] if count else []


def drawn_tactics(zones=ZONES):
    """Tactics that a drawn rule gives the opponent (<SetTactic> inside of a RandomRule or a ComplexRule): the fight asks tactic/named.sf2 for them."""
    return sorted({t.get('Name') for z in zones for b in battles_of(z) for f in b.findall('Fight') for kind in ('RandomRule', 'ComplexRule', 'Resistance', 'CurrencyCost') for r in f.findall(f'Rules/{kind}')
                   for t in r.iter('SetTactic')})


def stages():
    return AN.cached_stages_root(B.STAGES)


def battles_of(zone):
    return [b for b in stages().find(f"./Zones/Zone[@Name='{zone}']").findall('Battle')]


def fights(zones=ZONES):
    return [F.DOJO, F.DISCIPLE, F.BAG] + [(z, b.get('Name'), f.get('Name')) for z in zones for b in battles_of(z) for f in b.findall('Fight')]


def player_weapons(zones=ZONES):
    """One item of every kind of weapon the player of these acts can hold: what the shop sells (docs/SHOP_LAYOUT.md), what the quests of the
    zones give (an item of the zone they speak of), what the <EquipItem> rules of their fights give him, what their fights are won for (the weapon
    of a boss in the eclipse: Claws, HermitSwords, ButcherKnives; without its rows the dojo stops). The kinds of act 1 come first, in their order."""
    items, told, given = W.catalogue(), set(), set()
    labels = sf2_roots.labels(zones)
    for zone in zones:
        story = INPUT / f'unpacked/files/assets/quest_extensions/{zone.lower()}/story.xml'
        told |= set(re.findall(r'WEAPON_\w+', story.read_text()))
        given |= {e.get('Name') for b in battles_of(zone) for e in b.iter('EquipItem')}
    out = {items[n].get('SubType'): n for n in W.ACT1_PLAYER}
    for name, i in items.items():
        if i.get('Type') != 'Weapon' or not i.get('SubType'):
            continue
        sold = i.get('ShopHide') != '1' and (i.get('Price') or i.get('BonusPrice')) and (i.get('PackLabel') or i.get('GroupID') or zones[0]) in labels
        if sold or name in given or (name in told and i.get('PackLabel') in labels):
            out.setdefault(i.get('SubType'), name)
    prizes = won(zones)
    for name, i in items.items():                           # the last ones: the numbers of the others stay
        if name in prizes and i.get('Type') == 'Weapon' and i.get('SubType'):
            out.setdefault(i.get('SubType'), name)
    return tuple(out.values())


def won(zones):
    """Names of the things a <Reward> of these fights gives, the wheel of the Ascension (<Lottery>) with them."""
    return {i.get('Name') for z in zones for b in battles_of(z) for r in b.iter('Reward') for i in r.iter('Item')}


def set_perks(zones=ZONES):
    """The perks of a whole <ItemSet> whose things these fights give (PerkType="Combo"), if a <Lock> of moves.xml asks for them."""
    here = won(zones)
    sets = {s.get('Name') for s in ET.parse(B.ITEMS).getroot().iter('ItemSet') if {i.get('Name') for i in s.iter('Item')} <= here}
    perks = [p.get('Name') for p in ET.parse(PERKS).getroot().iter('Perk') if p.get('PerkType') == 'Combo' and p.get('ItemSet') in sets]
    return [p for p in perks if p in W.lock_perks()]


def sold(zones, slot):
    """One item of every kind of the slot Ranged or Magic that the shop sells in these acts, then those only a fight gives (RootStun)."""
    out, given = {}, won(zones)
    for i in W.catalogue().values():
        if i.get('Type') == slot and i.get('SubType') and i.get('SubType') not in W.MANY and i.get('ShopHide') != '1' and (i.get('Price') or i.get('BonusPrice')) and \
                (i.get('PackLabel') or i.get('GroupID') or zones[0]) in sf2_roots.labels(zones):
            out.setdefault(i.get('SubType'), i)
    for i in W.catalogue().values():
        if i.get('Name') in given and i.get('Type') == slot and i.get('SubType') and i.get('SubType') not in W.MANY:
            out.setdefault(i.get('SubType'), i)
    return list(out.values())


def player_ranged(zones=ZONES):
    return sold(zones, 'Ranged')


PIECES = 7


def ask_a_piece(where):
    """The kits and the things of a run of fights: sf2_weapons.opponent_kits and held_by_opponents (sharing one NativeStages)."""
    stages = AN.NativeStages(where)
    return W.opponent_kits(where, stages=stages), held_by_opponents(where, stages=stages)


def asked_at_once(zones):
    """Both of all fights via NativeStages (sub-second, exact parity with OriginalStages)."""
    wanted = fights(zones)
    stages = AN.NativeStages(wanted)
    return W.opponent_kits(wanted, stages=stages), held_by_opponents(wanted, stages=stages)


def held_by_opponents(wanted, stages=None):
    """One item of every kind the opponents of these fights have: their magic, and what they throw beyond W.THROWN (those are in the loadouts)."""
    stages, out = stages or AN.NativeStages(wanted), {}
    sizes = {g.get('Name'): len(g.findall('Warrior')) for g in AN.cached_stages_root(B.STAGES).iter('WarriorGroup')}
    for where in stages.warriors:
        random_rows = [g for g in stages.groups_of(where) if g.get('Random')]
        for row in range(max(sizes[g['Name']] for g in random_rows)) if random_rows else (None,):
            for info in stages.opponents(where, row):
                items = {slot: W.catalogue()[name] for slot, name in stages.read(info)['items'].items()}
                for item in (W.magic(items), W.ranged(items)):
                    if item is not None and item.get('SubType') not in (*W.THROWN, *W.MANY):
                        out.setdefault((item.get('Type'), item.get('SubType')), item)
    return [out[k] for k in sorted(out)]


def loadouts(player, zones=ZONES):
    """sf2_weapons.act_loadouts for the fights that are made, and 'ranged/Kunai', 'magic/FireBall': Fists, every perk and that item. The console
    adds the item of such a row to the loadout of a fighter (sf2_fight_pack_choose_more): no row for every weapon with every ranged one."""
    kits, held = asked_at_once(zones)
    rows = W.act_loadouts(player, (*zones, 'Punchbag'), kits)
    half, asked = len(rows) // 2, W.named_in_locks()
    armed, bare = dict(rows[:half]), dict(rows[half:])
    for item in (*player_ranged(zones), *sold(zones, 'Magic'), *held):
        key, child = f'{item.get("Type").lower()}/{item.get("SubType")}', W.child_key(item, asked)
        armed[key] = bare['bare/' + key] = W.with_ranged(W.loadout(W.FISTS, PK.MOVE_PERKS), item)
        if child not in armed:
            armed[child] = bare['bare/' + child] = W.child_loadout(item)
        for bones, name in W.MAKING_RANGED.get(item.get('SubType'), ()):
            second = W.child_key(W.catalogue()[name], asked)
            if second not in armed:
                armed[second] = bare['bare/' + second] = W.child_loadout(W.catalogue()[name], bones)
    # A perk of a whole set: the Moves and Triggers of its owner, and those of who fights against him (<Perk Player="Enemy">). The console gives the
    # perk to the two loadouts of a fight (sf2_fight_pack_choose_perk).
    for perk in set_perks(zones):
        for key, row in ((f'set/{perk}', W.loadout(W.FISTS, PK.MOVE_PERKS + (perk.encode(),))), (f'set/{perk}/against', W.loadout(W.FISTS, PK.MOVE_PERKS, (perk.encode(),)))):
            armed[key] = bare['bare/' + key] = row
    return list(armed.items()) + [('bare/' + k, bare['bare/' + k]) for k in armed]


def kept_loadouts(player):
    """loadouts() of all ZONES, kept in build/act-loadouts: asking the original for every row of every Group takes minutes, and every process of
    --tables asks the same. The name of the file is made of all it comes from: the tables of the game and every module this program has loaded."""
    sources = [B.STAGES, B.ITEMS, PERKS, B.STAGES.parent / 'animations/moves.xml', *sorted({Path(m.__file__).resolve() for m in list(sys.modules.values()) if (getattr(m, '__file__', None) or '').startswith(str(ROOT / 'tools'))} | {Path(__file__).resolve()})]
    mark = sha256(b''.join([json.dumps([player, ZONES]).encode(), *(hashlib.sha256(p.read_bytes()).digest() for p in sources)]))
    kept = ROOT / f'build/act-loadouts/{mark[:24]}.py'
    if kept.exists():
        return ast.literal_eval(kept.read_text())
    rows = loadouts(player)
    text = repr(rows)
    require(ast.literal_eval(text) == rows, 'a loadout is not plain data')
    kept.parent.mkdir(parents=True, exist_ok=True)
    part = kept.with_suffix(f'.{os.getpid()}')
    part.write_text(text)
    part.replace(kept)
    return rows


class Thin(PK.Writer):
    """The animations stay outside: clips[n] is the file of animation number n, its place in the image is empty."""
    def put_files(self, moves):
        tables = super().put_files(moves)
        self.clips, self.tail = [data for _, data in self.tail], []
        return tables


def _jobs():
    return max(1, int(os.environ.get('SF2_JOBS') or min(8, max(1, (os.cpu_count() or 4) - 1))))


def _select_chunk(chunk):
    """Worker: run PK.select(world, row) over a slice of unique loadouts in parallel (returns pure int lists)."""
    world = W.Maker().world
    return [(row, PK.select(world, row)) for row in chunk]


def _tables_worker(args):
    """Worker: pre-fill build/act-tables/<mark>.sftt for a slice of (tactic, subtype) keys in parallel."""
    keys, player, rows = args
    maker = W.Maker()
    # Reuse cached selections from main process via a tiny lookup or quick pack build:
    # We pass the already-selected pack.data + chosen + loadouts metadata? Even simpler:
    # pass precomputed `seen_map` so prepare_pack inside worker takes ~1 second instead of 18 minutes!
    seen_map, keys_list = keys
    pack, _, manifest = prepare_pack(maker.world, rows, preselected=seen_map)
    for tactic, subtype in keys_list:
        tables_file(maker.world, pack, manifest, player, tactic, subtype)
    return len(keys_list)


def prepare_pack(world, rows, preselected=None):
    """As sf2_weapons.prepare_act, for any number of loadouts and without the animations inside."""
    started, armed, seen, select, writer = time.time(), len(rows) // 2, dict(preselected or ()), PK.select, PK.Writer
    require(all(rows[n + armed][0] == 'bare/' + rows[n][0] for n in range(armed)), 'numbers of the loadouts')

    def once(w, row):
        if row not in seen:
            seen[row] = AN.native_select(w, row)
        return seen[row]
    PK.select, PK.Writer = once, Thin
    try:
        pack = PK.Pack(world, rows[0][1], 4, more=tuple(row for _, row in rows[1:]), unarmed=armed)
    finally:
        PK.select, PK.Writer = select, writer
    turns = PK.directions(world, pack)
    weights = [struct.unpack('<f', bytes(world.o.uc.mem_read(world.moves[k]['arm'] + 0xa0, 4)))[0] for k in pack.chosen[0]]
    manifest = dict(pack.manifest(world), loadouts={name: n for n, (name, _) in enumerate(rows[:armed])}, unarmed=armed, move_weights=weights,
                    loadout_moves={name: len(seen[row][0]) for name, row in rows[:armed]}, shop_moves=W.shop_moves(world, rows[:armed], seen),
                    seconds=round(time.time() - started, 1))
    manifest['_seen'] = seen
    return pack, turns, manifest


def clips_file(world, pack):
    """SFCL: magic, version, checksum of the pack, clips, loadouts, bytes of a row of bits; (offset, bytes) of every clip; a row of bits for
    every loadout: the clips its Moves play; the clips, those of the most loadouts first."""
    clips = pack.writer.clips
    number = {data: n for n, data in enumerate(clips)}
    of_move = {k: number[world.full_move(k)['animation']] for k in pack.chosen[0]}
    width, rows, users = (len(clips) + 31) // 32 * 4, [], [0] * len(clips)
    for n in range(len(pack.loadouts)):
        # A warrior the Shogun calls holds the Moves of his weapon as well, but only those of his own are ever played (tools/verify-fight-assistants.py).
        # An opponent may hold the same weapon (WEAPON_BG_GLAIVE, WEAPON_BG_YARI, WEAPON_BG_NAGINATA); he has perks, a warrior who is called has none.
        called = W.is_assistant(pack.loadouts[n]) and not any(pack.loadouts[n][2:])
        mine = {of_move[k] for k in W.loadout_moves(world, pack, n) if not called or world.moves[k]['name'].startswith(b'Assistant')}
        require(mine or not called, 'a warrior without Moves')
        bits = bytearray(width)
        for c in mine:
            bits[c // 8] |= 1 << c % 8
            users[c] += 1
        rows.append(bytes(bits))
    at = 24 + 8 * len(clips) + width * len(rows)
    places, body = [None] * len(clips), bytearray()
    for c in sorted(range(len(clips)), key=lambda c: (-users[c], c)):
        body += bytes(-(at + len(body)) % 8)
        places[c] = struct.pack('<2I', at + len(body), len(clips[c]))
        body += clips[c]
    return struct.pack('<6I', CLIPS, VERSION, struct.unpack_from('<I', pack.data, 28)[0], len(clips), len(rows), width) + b''.join(places) + b''.join(rows) + bytes(body)


GAPS = 0x53504147                           # GAPS
TABLES_VERSION = b'pair_tables 3'           # a new one for every change of what pair_tables writes: it is a part of the name of a kept table


def pair_tables(world, pack, manifest, tactic, subtype, player):
    """SFTT of an opponent with this weapon against every weapon of the player: sf2_weapons.act_tables for a pack where two weapons share
    Moves. Every pair is loaded by itself, and all pairs that have a table for a Move must have the same one, as there. But a pair of which
    the original has no file (Batons against BattleHammers) has no table for a Move that another weapon brings here, and its opponent then
    has no answer from one. Such places stand behind the tables, for each weapon of the player: char name[24], a count, the offsets in the file
    of the numbers (uint16) that are 0 for it; the last two words of the file are GAPS and where this begins."""
    o, sub = world.o, subtype.encode()
    arms, names, armed = [world.moves[k]['arm'] for k in pack.chosen[0]], manifest['loadouts'], manifest['unarmed']
    moves = lambda n: {world.moves[k]['arm'] for k in W.loadout_moves(world, pack, n)}
    # Every opponent with this weapon, also one who throws or has perks of his own: the brain asks for nothing its fighter does not own
    # (0x4a444f44), so that one file serves them all.
    keys = [names[k] for k in names if k.startswith('opponent/') and k.split('/')[1].split('+')[0] == subtype]
    # What the player can throw, and the missiles themselves: the opponent dodges by the table of their Moves (0x4a447ac0).
    throws = set().union(*(moves(n) for k, n in names.items() if k.startswith(('ranged/', 'magic/', 'child/'))))
    own = W.held({'Weapon': next(i for i in W.catalogue().values() if i.get('Type') == 'Weapon' and i.get('SubType') == subtype)})
    mine = tuple(dict.fromkeys((sub, b'Fists')))
    builder = AN.NativeTables(o, arms, tactic, mine, (), armed, atf_cache=AN.shared_atf_cache())
    builder.answers = throws.union(*(moves(n) | moves(n + armed) for n in keys))
    given, same, missing = {}, {}, {}
    for name in player:
        weapon = W.held({'Weapon': W.catalogue()[name]})
        builder.set_pair(weapon[0], own[0])
        kind_of = weapon[0].decode()
        number = names[f'player/{kind_of}/{len(PK.MOVE_PERKS)}']
        plays = moves(number) | moves(number + armed) | throws
        for arm in arms:
            if arm not in plays:
                continue
            for kind in TT.KINDS:
                for w in mine:
                    place, groups = (arm, kind, w), builder.groups_of(arm, kind, w)
                    if not groups:
                        missing.setdefault(kind_of, set()).add(place)
                        continue
                    content = builder.content(groups[0])
                    require(same.setdefault(place, content) == content, f'{subtype} against {kind_of}: another {kind} table of {builder.name(arm)}')
                    if place not in given:
                        given[place] = builder.write_set(groups[0], kind)
    builder.given, builder.asked = given, None
    data = bytearray(builder.build(struct.unpack_from('<I', pack.data, 28)[0]))
    # Who fights with Fists has one kind of tables, armed or not: the file then names no second weapon and no number where it begins.
    require(struct.unpack_from('<I', data, 124)[0] == (0x80000000 | armed if len(mine) > 1 else 0), 'the last word of the header')
    if len(mine) > 1:
        struct.pack_into('<I', data, 124, 0x80000000 | W.BARE)
    at, sets, rows, kinds = len(data), struct.unpack_from('<I', data, 120)[0], bytearray(), list(TT.KINDS)
    for kind_of, places in sorted(missing.items()):
        offsets = set()
        for arm, kind, w in places & set(given):
            n, k = arms.index(arm), kinds.index(kind)
            offsets.add(HEADER_MOVES + 44 * n + 36 + 2 * k if w == mine[0] else sets + 6 * n + 2 * k)
            if kind == 'dodge' and len(mine) > 1:       # one table for both weapons
                offsets.add(sets + 6 * n + 2 * k)
        require(all(struct.unpack_from('<H', data, a)[0] for a in offsets), 'a gap without a table')
        if offsets:
            rows += kind_of.encode().ljust(24, b'\0') + struct.pack(f'<I{len(offsets)}I', len(offsets), *sorted(offsets))
    data += rows + struct.pack('<2I', GAPS, at)
    struct.pack_into('<2I', data, 8, len(data), zlib.crc32(data[TT.HEADER:]))
    return bytes(data), {k: len(v & set(given)) for k, v in missing.items() if v & set(given)}


HEADER_MOVES = TT.HEADER                    # the records of the Moves are the first section


def _table_cache_path(pack, manifest, player, tactic, subtype):
    own = [ROOT / 'tools' / name for name in ('sf2_weapons.py', 'sf2_fight_tactic_tables.py', 'sf2_fight_weapons_oracle.py', 'sf2_fight_tactic_table_oracle.py')]
    mark = sha256(b''.join([pack.data, TABLES_VERSION, json.dumps([tactic, subtype, manifest['loadouts'], player]).encode(), *(p.read_bytes() for p in own)]))
    return ROOT / f'build/act-tables/{mark[:24]}.sftt'


def tables_file(world, pack, manifest, player, tactic, subtype):
    """The tables of sf2_weapons.act_tables, kept in build/act-tables as sf2_act_files.py does. Loadouts of the console: 2 and 3 are unarmed."""
    kept = _table_cache_path(pack, manifest, player, tactic, subtype)
    if not kept.exists():
        kept.parent.mkdir(parents=True, exist_ok=True)
        started = time.time()
        data, gaps = pair_tables(world, pack, manifest, tactic, subtype, player)
        part = kept.with_suffix(f'.{os.getpid()}')
        part.write_bytes(data)
        part.replace(kept)
        print(f'tables {tactic} {subtype}: {len(data)} bytes, {time.time() - started:.0f} s, gaps {gaps}', flush=True)
    return kept.read_bytes()


def all_tables(zones=ZONES):
    """(Tactic, SubType) of every opponent with a Tactic that may be Tabular: for --tables; prepare() asks only for what its fights name."""
    root = stages()
    ranged = {t.get('Template') for t in root.iter('Warrior') if t.get('Tactic') == 'Lynx_Ranged'}
    subs = list(dict.fromkeys(W.opponent_weapons((*zones, 'Punchbag')).values()))
    own = {'Lynx': 'Claws', 'Hermit_Swords': 'HermitSwords'}
    return [('Standard', s) for s in subs] + [('Lynx_Ranged', s) for k, s in own.items() if any(k in (r or '') for r in ranged) and s in subs]


def packs_tree(player):
    """The order is the order of choice."""
    items, root = W.catalogue(), ET.Element('Packs')
    for folder, zones, weapons in (('', F.ZONES, W.ACT1_PLAYER), (FOLDER, ZONES, player)):
        one = ET.SubElement(root, 'Pack', Folder=folder)
        for zone in ('Punchbag', *zones):
            ET.SubElement(one, 'Zone', Name=zone)
        for name in weapons:
            ET.SubElement(one, 'Weapon', Name=items[name].get('SubType'))
        for item in (*player_ranged(), *sold(ZONES, 'Magic')) if folder else ():
            ET.SubElement(one, item.get('Type'), Name=item.get('SubType'))
    return root


def prepare(destination, wanted=None):
    """Writes the files beside those of act 1 and puts the fights of the new zones into act.json. With wanted only these fights: those that an earlier
    run has made with the same pack stay."""
    destination, started = Path(destination), time.time()
    romfs = destination / 'romfs'
    for folder in ('moves', 'battle', 'tactic'):
        (romfs / folder / FOLDER).mkdir(parents=True, exist_ok=True)
    (romfs / 'hits').mkdir(exist_ok=True)
    maker, player = W.Maker(), player_weapons()
    rows = kept_loadouts(player)
    pack, turns, manifest = prepare_pack(maker.world, rows)
    seen_map = manifest.pop('_seen', {})
    moves = romfs / 'moves' / FOLDER
    (moves / 'act.sfmv').write_bytes(pack.data)
    (moves / 'act.sfdr').write_bytes(turns)
    (moves / 'act.sfcl').write_bytes(clips_file(maker.world, pack))
    print(f'pack: {len(pack.data)} bytes, {len(manifest["moves"])} moves, {len(manifest["loadouts"])} loadouts, {time.time() - started:.0f} s', flush=True)
    places, done, skipped, kept, faces, tactics, first, listing = F.Places(destination), {}, {}, {}, set(), {}, None, []
    wanted = wanted or sorted(fights(), key=lambda w: -ZONES.index(w[0]) if w[0] in ZONES else -len(ZONES))     # the newest zone first; the order of fights() is in the pack
    places.prebuild_locations(wanted, _jobs())
    battles = W.Battles(maker, pack, manifest['loadouts'], wanted, need_models=False)

    written = []
    for where in wanted:
        name, title = 'dojo' if where == F.DOJO else 'bag' if where == F.BAG else '_'.join(where), '/'.join(where)
        try:
            row = battles.prepare_battle(where)
            if row['status'] == 'missing':
                raise RuntimeError('; '.join(row['not_ported']) or 'missing')
            files = {}
            for k, entry in enumerate(row['opponents'], 1):
                fit = [v for v in entry['variants'] if v['playable'] and v['tactic'] and row['tactics'][v['tactic']]]
                for n, one in enumerate(fit, 1):
                    tactic, own, tables = row['tactics'][one['tactic']], F.file_name(name, k, n), [None, 0]
                    if tactic['tabular'] and where not in (F.DOJO, F.BAG):
                        key = F.tables_key(tactic, one)[:2]
                        if key not in tactics:
                            path = f'tactic/{FOLDER}{"_".join(map(str, key))}.sftt'.lower()
                            (romfs / path).write_bytes(tables_file(maker.world, pack, manifest, player, *key))
                            tactics[key] = path
                        tables = [f'romfs:/{tactics[key]}', (romfs / tactics[key]).stat().st_size]
                    hits = one['hits']['file']
                    (romfs / hits).write_bytes(battles.files[hits])
                    mine, models, spec = F.battle_spec(where, row, tactic, one, dict(hits=[f'romfs:/{hits}', len(battles.files[hits])], tables=tables), (len(row['opponents']), len(fit)), places)
                    faces |= set(mine)
                    files[own] = S.picture('BattleSpec', spec)
                    rules = {r: tactic[r] for r in ('pack_checksum', 'node', 'threshold', 'equivalents')}
                    require(first in (None, rules), f'{own}: other rules of the brains')
                    first = rules
                    written.append(hits)
                    done[own] = dict(where=title, loadout=one['loadout_name'], models=models, tactic=one['tactic'], tables=tables[0], perks=one['perks'], not_ported=one['not_ported'])
                    if 'more' in one:
                        done[own]['more'] = one['more']
                    if 'children' in one:                       # Sf2FightChildSpec: its loadout and the models of its skeleton and of the item
                        done[own]['children'] = [dict(item=c['item'], loadout=c['loadout_name'], models=[W.catalogue()[n].get('Model') for n in dict.fromkeys((c['skeleton'], c['name'], *c['clothes'])) if W.catalogue()[n].get('Model')])
                                                 for c in one['children']]
        except (RuntimeError, ValueError, KeyError, AttributeError, FileNotFoundError) as e:
            skipped[title] = f'{type(e).__name__}: {e}'[:300]
            print('left out:', title, skipped[title], flush=True)
            continue
        for own, data in files.items():
            D.write(romfs / f'battle/{FOLDER}{own}.sf2', 'BTTL', BF.VERSION, data)
        kept[title] = still_missing(row['not_ported']) + drawn_perks(where)
        if where[0] not in (*F.ZONES, 'Punchbag'):
            listing.append(dict(Id=name, Zone=where[0], Battle=where[1], Fight=where[2], Enemies=str(len(row['opponents']))))
    require(first is not None, f'no fight at all: {skipped}')
    record = json.loads((destination / 'act.json').read_text())
    before = record.get('all', {})
    if before.get('pack', {}).get('sha256') == sha256(pack.data):
        titles = {'/'.join(w) for w in wanted}
        done = {**{k: v for k, v in before['battles'].items() if v['where'] not in titles}, **done}
        skipped = {**{k: v for k, v in before['skipped'].items() if k not in titles}, **skipped}
        kept = {**{k: v for k, v in before['not_ported'].items() if k not in titles}, **kept}
        tactics = {**{v: v for v in before['tactics']}, **tactics}
        places.scenes, places.songs = {**before['locations'], **places.scenes}, {**before['music'], **places.songs}
        made = {r['Id'] for r in listing}
        listing = [r for r in record['listing'] if r['Zone'] not in (*F.ZONES, 'Punchbag') and r['Id'] not in made and f'{r["Zone"]}/{r["Battle"]}/{r["Fight"]}' not in titles] + listing
    D.write_tree(moves / 'act.sf2', F.moves_tree(manifest, first))
    D.write_tree(moves / 'shown.sf2', F.shown_tree(pack, maker.world))
    D.write_tree(moves / 'warriors.sf2', sf2_warrior_perks.tree(done))
    D.write(romfs / f'tactic/{FOLDER}named.sf2', 'TACS', BF.VERSION, F.named_tactics(maker.world, pack, drawn_tactics()))
    D.write_tree(romfs / 'moves/packs.sf2', packs_tree(player))
    flying = {m for row in done.values() for c in row.get('children', ()) for m in c['models']} | {W.catalogue()[n].get('Model') for n in W.BONES.values()}
    flying |= {i.get('Model') for i in W.catalogue().values() if i.get('Type') in W.BONES and i.get('Model') and f'{i.get("Type").lower()}/{i.get("SubType")}' in manifest['loadouts']}
    (romfs / 'model').mkdir(exist_ok=True)
    sizes, lost = sf2_model_parts.prepare(destination, flying)
    print('models of thrown things:', len(sizes), 'without a file:', lost, flush=True)
    mine = dict(pack=dict(bytes=len(pack.data), sha256=sha256(pack.data), moves=len(manifest['moves']), loadouts=len(manifest['loadouts']), clips=(moves / 'act.sfcl').stat().st_size),
                player=list(player), battles=done, skipped=skipped, not_ported=kept, tactics={v: (romfs / v).stat().st_size for v in tactics.values()},
                locations=places.scenes, music=places.songs, seconds=round(time.time() - started))
    record['all'] = mine
    record['listing'] = [r for r in record['listing'] if r['Zone'] in (*F.ZONES, 'Punchbag')] + listing
    record['faces'] = sorted(set(record['faces']) | faces)
    record['sounds'] = sorted(set(record['sounds']) | set(F.sound_names(pack, maker.world)))
    record['effects'] = sf2_move_effects.prepare(destination, manifest['moves'])       # one file for both packs: this one has the Moves of act 1 too
    made = {f'romfs/fight/effect_{name}.rgba8' for name in record['effects']['clips']} | {f'romfs/{w}' for w in written} | {'romfs/moves/packs.sf2'} | {f'romfs/model/{n}.sf2' for n in sizes}
    made |= {p.relative_to(destination).as_posix() for folder in (f'moves/{FOLDER}', f'battle/{FOLDER}', f'tactic/{FOLDER}', 'location', 'music') for p in (romfs / folder).glob('*') if p.is_file()}
    record['files'] = sorted(set(record['files']) | made)
    (destination / 'act.json').write_text(json.dumps(record, indent=1) + '\n')
    return mine


if __name__ == '__main__':
    if sys.argv[1] == '--tables':
        n, m = map(int, sys.argv[2].split('/'))
        maker, player = W.Maker(), player_weapons()
        pack, _, manifest = prepare_pack(maker.world, kept_loadouts(player))
        print(f'pack {len(pack.data)} bytes, checksum {struct.unpack_from("<I", pack.data, 28)[0]:#x}', player, flush=True)
        for key in all_tables()[n::m]:
            tables_file(maker.world, pack, manifest, player, *key)
    else:
        r = prepare(sys.argv[1], [tuple(w.split('/')) for w in sys.argv[2:]] or None)
        print(f'{len(r["battles"])} files of fights, {len(r["skipped"])} fights left out, {r["seconds"]} s')
