#!/usr/bin/env python3
"""The fights of the game as files, all from one pack of Moves with every weapon of the act.

moves/act.sfmv, act.sfdr   Moves, animations, turns (tools/sf2_weapons.py, prepare_act)
moves/act.sf2 (TREE)       numbers of the loadouts, StyleFactor of every Move, rules of the brains
battle/<id>.sf2 (BTTL)     the first opponent of a fight; <id>.e2.v1.sf2: the second one, <id>.e1.v3.sf2: another Warrior a Group can give
hits/<sum>.sfht            attributes and hits of one opponent against the player
tactic/<n>.sftt            tables of a Tactic of Type Tabular, shared by the fights with the same ones
location/, music/          as tools/sf2_battle_files.py writes them, once for all of their fights
model/<name>.sf2 (PART)    every model of list.xml a fighter can wear
A fight that is not in the port yet is named in the report with the reason; the others are not held up by it.
"""
import json
import multiprocessing
import os
import shutil
import sys
import tempfile
import time
import xml.etree.ElementTree as ET
from pathlib import Path
if str(Path(__file__).resolve().parent) not in sys.path:
    sys.path.insert(0, str(Path(__file__).resolve().parent))

import sf2_battle_files as BF
import sf2_battles as B
import sf2_data_files as D
import sf2_fight_battles_assets as A
import sf2_fight_scene_assets as scene
import sf2_model_parts
import sf2_move_effects
import sf2_struct_files as S
import sf2_warrior_perks
import sf2_weapons as W
from sf2_fight_rules import header_lines as rules_lines
from sf2_fight_tactics import tactic_lines
from sf2_recovery import ROOT, sha256

DOJO, DISCIPLE, BAG = ('Punchbag', 'Training', '2'), ('Punchbag', 'Bosses', '1'), ('Punchbag', 'Training', '1')
ZONES = ('ZONE_1',)
WORN = ('Skeleton', 'Weapon', 'Armor', 'Helm')


def fights(zones=ZONES):
    """Every fight of the zones that the map of a single player can open."""
    root = ET.parse(B.STAGES).getroot()
    rows = [DOJO, DISCIPLE, BAG]
    for zone in zones:
        for battle in root.find(f"./Zones/Zone[@Name='{zone}']").findall('Battle'):
            rows += [(zone, battle.get('Name'), f.get('Name')) for f in battle.findall('Fight')]
    return rows


def rewards(where):
    """(money, PrizeBase or -1) of a defeat and of a victory; the dojo has none."""
    _, _, fight = B.elements(where)
    rows = [(int(r.get('Money', '0')), float(r.get('PrizeBase', '-1'))) for r in fight.findall('Rewards/Reward')][:2]
    return (rows + [(0, -1.0)] * 2)[:2]


def _build_one_location(args):
    name, where, out_str = args
    out = Path(out_str)
    try:
        with A.fighting(where), tempfile.TemporaryDirectory(prefix='sf2-place-') as folder:
            d = Path(folder)
            for sub in ('romfs/fight', 'source', 'romfs/location'):
                (d / sub).mkdir(parents=True)
            scene.prepare(d)
            text = (d / 'source/generated_scene_assets.h').read_text()
            if 'kEmitterTexture' not in text:
                text += '\nconstexpr HudTextureSpec kEmitterTexture{};\n'
            data = S.picture('SceneSpec', BF.scene(S.Tables(text, None, BF.PERKS), name, d / 'romfs', {}))
            (out / 'romfs/location').mkdir(parents=True, exist_ok=True)
            for path in (d / 'romfs/location').iterdir():
                shutil.copyfile(path, out / 'romfs/location' / path.name)
        D.write(out / f'romfs/location/{name}.sf2', 'LOCA', BF.VERSION, data)
        return name, len(data)
    except Exception:
        return name, None


class Places:
    """Locations and music, once each."""

    def __init__(self, destination):
        self.out, self.scenes, self.songs = Path(destination), {}, {}

    def prebuild_locations(self, wanted, jobs=1):
        """Pre-build unique arena locations in parallel across CPU cores (bit-exact)."""
        todo = {}
        for where in wanted:
            try:
                name = BF.attribute_of(where, 'Location')
            except Exception:
                continue
            if name and name not in self.scenes and name not in todo:
                if (self.out / f'romfs/location/{name}.sf2').exists():
                    continue
                todo[name] = where
        if jobs > 1 and len(todo) > 1:
            workers = min(jobs, len(todo))
            print(f'building {len(todo)} arena locations in parallel across {workers} workers...', flush=True)
            with multiprocessing.get_context('spawn').Pool(workers) as pool:
                for name, size in pool.map(_build_one_location, [(n, w, str(self.out)) for n, w in todo.items()]):
                    if size is not None:
                        self.scenes[name] = size

    def location(self, where):
        name = BF.attribute_of(where, 'Location')
        if name not in self.scenes:
            with A.fighting(where), tempfile.TemporaryDirectory(prefix='sf2-place-') as folder:
                d = Path(folder)
                for sub in ('romfs/fight', 'source', 'romfs/location'):
                    (d / sub).mkdir(parents=True)
                scene.prepare(d)
                text = (d / 'source/generated_scene_assets.h').read_text()
                if 'kEmitterTexture' not in text:
                    text += '\nconstexpr HudTextureSpec kEmitterTexture{};\n'
                data = S.picture('SceneSpec', BF.scene(S.Tables(text, None, BF.PERKS), name, d / 'romfs', {}))
                (self.out / 'romfs/location').mkdir(parents=True, exist_ok=True)
                for path in (d / 'romfs/location').iterdir():
                    shutil.copyfile(path, self.out / 'romfs/location' / path.name)
            D.write(self.out / f'romfs/location/{name}.sf2', 'LOCA', BF.VERSION, data)
            self.scenes[name] = len(data)
        return f'romfs:/location/{name}.sf2'

    def music(self, where):
        track = BF.attribute_of(where, 'Music') or 'menu'
        target = self.out / f'romfs/music/{track}.sf2'
        if track not in self.songs and not target.exists():
            import sf2_film_assets
            target.parent.mkdir(parents=True, exist_ok=True)
            sf2_film_assets.song(target, track)
        self.songs[track] = target.stat().st_size
        return f'romfs:/music/{track}.sf2'


def file_name(name, enemy, variant):
    return name if enemy == variant == 1 else f'{name}.e{enemy}.v{variant}'


_TACTIC_TABLE_CACHE = {}
_RULES_TABLE_CACHE = {}


def battle_spec(where, row, tactic, one, files, counts, places):
    """BattleSpec of fighter/source/battle_data.h for one variant of one opponent."""
    t_key = (tactic['name'], tactic['cheat'])
    ktactic = _TACTIC_TABLE_CACHE.get(t_key)
    if ktactic is None:
        ktactic = S.Tables('\n'.join(tactic_lines(tactic)), None, BF.PERKS)['kTactic']
        _TACTIC_TABLE_CACHE[t_key] = ktactic
    r_info = row['rules']
    r_key = (where, r_info['rounds'], r_info['seconds'], r_info['recovery'], r_info['location'], r_info['ring'])
    krules = _RULES_TABLE_CACHE.get(r_key)
    if krules is None:
        with A.fighting(where):
            tr = S.Tables('\n'.join(rules_lines(r_info)), None, BF.PERKS)
        krules = (tr['kRules'], tr['kArenaLeft'], tr['kArenaRight'])
        _RULES_TABLE_CACHE[r_key] = krules
    perks = 0
    for name in one['perks']:
        perks |= BF.PERKS['SF2_FIGHT_' + name]
    models = [W.catalogue()[one['items'][slot]].get('Model') if slot in one['items'] else None for slot in WORN]
    faces = ['avatar_hero', one['avatar']]
    return faces, models, dict(
        title=' '.join(where), hits=files['hits'], opponent=['', None, 0, 0], location=places.location(where), faces=[f'romfs:/ui/face/{f}.sf2' for f in faces],
        names=['NAME_SHADOW', one['first_name']], rewards=[list(r) for r in rewards(where)], rules=[krules[0]], left=krules[1], right=krules[2],
        cheat=tactic['cheat'], tactic=[ktactic], tables=files['tables'], perks=perks, music=places.music(where), enemies=counts[0], variants=counts[1],
        loadout=one['loadout_name'], models=[m or None for m in models],
        player_rules=[[[k, len(k)], v] for k, v in row['player_rules']] or None, player_rule_count=len(row['player_rules']))


def moves_tree(manifest, tactic):
    root = ET.Element('Moves', dict(Checksum=str(tactic['pack_checksum']), Node=tactic['node'], Threshold=repr(float(tactic['threshold']))))
    for a, b in tactic['equivalents']:
        ET.SubElement(root, 'Equivalent', dict(A=str(a), B=str(b)))
    for name, number in manifest['loadouts'].items():
        ET.SubElement(root, 'Loadout', dict(Name=name, Number=str(number)))
    for name, weight in zip(manifest['moves'], manifest['move_weights']):
        ET.SubElement(root, 'Move', dict(Name=name, Style=repr(float(weight))))
    for kind, move in sorted(manifest.get('shop_moves', {}).items()):
        ET.SubElement(root, 'Shop', dict(Name=kind, Move=move))
    return root


def tables_key(tactic, one):
    """One SFTT file for a Tactic and the weapon of the opponent; another one for who has more Moves than its weapon gives."""
    name = W.without_bomb(one['loadout_name'])
    return (tactic['name'], one['weapon']['subtype']) + ((name,) if '+' in name else ())


def _act_jobs():
    return max(1, int(os.environ.get('SF2_JOBS') or min(8, max(1, (os.cpu_count() or 4) - 1))))


def _table_cache_path(pack, manifest, *key):
    own = [ROOT / 'tools' / name for name in ('sf2_weapons.py', 'sf2_fight_tactic_tables.py', 'sf2_fight_weapons_oracle.py', 'sf2_fight_tactic_table_oracle.py')]
    mark = sha256(b''.join([pack.data, json.dumps([key, manifest['loadouts']]).encode(), *(p.read_bytes() for p in own)]))
    return ROOT / f'build/act-tables/{mark[:24]}.sftt'


def tables_file(world, pack, manifest, *key):
    """The loaders of the original need minutes for the tables: what they gave for the same pack and the same tools is kept in build/."""
    kept = _table_cache_path(pack, manifest, *key)
    if not kept.exists():
        started = time.time()
        data = W.act_tables(world, pack, manifest, *key)
        kept.parent.mkdir(parents=True, exist_ok=True)
        part = kept.with_suffix(f'.{os.getpid()}')
        part.write_bytes(data)
        part.replace(kept)                                      # two builds at once never see half a file
        print(f'act1 tables {" ".join(map(str, key))}: {len(data)} bytes, {time.time() - started:.0f} s', flush=True)
    return kept.read_bytes()


def _act1_select_chunk(chunk):
    import sf2_fight_pack as PK
    world = W.Maker().world
    return [(row, PK.select(world, row)) for row in chunk]


def _act1_tables_worker(args):
    seen_map, rows, keys_list = args
    import sf2_fight_pack as PK
    maker = W.Maker()
    plain = PK.select
    PK.select = lambda w, row: seen_map[row] if row in seen_map else plain(w, row)
    try:
        pack, _, manifest = W.prepare_act(maker.world, rows=rows)
    finally:
        PK.select = plain
    for key in keys_list:
        tables_file(maker.world, pack, manifest, *key)
    return len(keys_list)


def named_tactics(world, pack, more=()):
    """TACS: the Tactics a Perk (or a rule of a contest: more) may give in a fight, without tables: those belong to the weapon and are the same for every Tactic."""
    import sf2_fight_tactics as TA
    rows, kept = [], TA.warrior
    for name in dict.fromkeys((*sf2_warrior_perks.tactics(), *more)):
        TA.warrior = lambda: (name, 0)
        try:
            rows.append(dict(name=name, tactic=[S.Tables('\n'.join(tactic_lines(TA.read_tactics(world, pack))), None, BF.PERKS)['kTactic']]))
        finally:
            TA.warrior = kept
    return S.picture('TacticTable', dict(rows=rows or None, count=len(rows)))


EFFECT, STOP_EFFECT, SHAKE_SCREEN = 1, 2, 5              # SF2_MOVE_ACTION_*


def shown_tree(pack, world):
    """moves/shown.sf2: which picture a HitEffect Action of this pack shows. The numbers of the Actions belong to the pack."""
    from sf2_fight_sparks_assets import HIT_EFFECT, file_name
    root = ET.Element('Shown')
    for n, a in enumerate(pack.writer.action_ids):
        if world.actions[a]['method'] == HIT_EFFECT:
            ET.SubElement(root, 'Flash', dict(Id=str(n), Clip=file_name(world.o, world.actions[a]['address'])))
    if not len(root):
        raise AssertionError('no Move of the act shows a hit')
    # The Actions of a Trigger are told by their number: it is no Move that is played. StopEffect of a Move too, for its Name.
    owners = {a: world.triggers[k]['name'].decode() for k in pack.chosen[1] for a in world.triggers[k]['action_ids']}
    for n, a in enumerate(pack.writer.action_ids):
        method, at = world.actions[a]['method'], world.actions[a]['address']
        if method == STOP_EFFECT:
            ET.SubElement(root, 'Stop', dict(Id=str(n), Name=file_name(world.o, at)))
        elif a in owners and method in (EFFECT, SHAKE_SCREEN):
            ET.SubElement(root, 'Call', dict(Id=str(n), Trigger=owners[a], Name=file_name(world.o, at) if method == EFFECT else ''))
    return root


def item_models(thrown=()):
    """Models of everything that can be worn, and of what the opponents throw."""
    return set(thrown) | {i.get('Model') for i in ET.parse(B.ITEMS).getroot().iter('Item') if i.get('Type') in WORN and i.get('Model')}


def sound_names(pack, world):
    return sorted({n.decode() if isinstance(n, bytes) else n for a in pack.writer.action_ids if 'sound' in world.actions[a] for n in world.actions[a]['sound']['names']})


def prepare(destination, wanted=None):
    """Writes the files and act.json beside romfs: what was made, the portraits and the sounds that are needed, the list of the fights."""
    started = time.time()
    destination = Path(destination)
    romfs = destination / 'romfs'
    for folder in ('moves', 'battle', 'hits', 'tactic', 'model'):
        (romfs / folder).mkdir(parents=True, exist_ok=True)
    maker = W.Maker()
    rows = W.act_loadouts()
    pack, turns, manifest = W.prepare_act(maker.world, rows=rows)
    print(f'act1 pack: {len(pack.data)} bytes, {len(manifest["moves"])} moves, {len(manifest["loadouts"])} loadouts, {time.time() - started:.0f} s', flush=True)
    (romfs / 'moves/act.sfmv').write_bytes(pack.data)
    (romfs / 'moves/act.sfdr').write_bytes(turns)
    places, done, skipped, kept, faces, tactics, first = Places(destination), {}, {}, {}, set(), {}, None
    listing = []
    wanted = wanted or fights()
    places.prebuild_locations(wanted, _act_jobs())
    battles = W.Battles(maker, pack, manifest['loadouts'], wanted, need_models=False)

    for where in wanted:
        name, title = 'dojo' if where == DOJO else 'bag' if where == BAG else '_'.join(where), '/'.join(where)
        try:
            row = battles.prepare_battle(where)
            if row['status'] == 'missing':
                raise RuntimeError('; '.join(row['not_ported']) or 'missing')
            for k, entry in enumerate(row['opponents'], 1):
                fit = [v for v in entry['variants'] if v['playable'] and v['tactic'] and row['tactics'][v['tactic']]]
                for n, one in enumerate(fit, 1):
                    tactic, own = row['tactics'][one['tactic']], file_name(name, k, n)
                    tables = [None, 0]
                    if tactic['tabular'] and where not in (DOJO, BAG):  # nobody thinks in the dojo
                        key = tables_key(tactic, one)
                        if key not in tactics:
                            path = f'tactic/{"_".join(map(str, key)).replace("/", "_").replace("+", "-")}.sftt'.lower()
                            (romfs / path).write_bytes(tables_file(maker.world, pack, manifest, *key))
                            tactics[key] = path
                        tables = [f'romfs:/{tactics[key]}', (romfs / tactics[key]).stat().st_size]
                    data = battles.files[one['hits']['file']]
                    (romfs / one['hits']['file']).write_bytes(data)
                    mine, models, spec = battle_spec(where, row, tactic, one, dict(hits=[f'romfs:/{one["hits"]["file"]}', len(data)], tables=tables),
                                                     (len(row['opponents']), len(fit)), places)
                    faces |= set(mine)
                    blob = D.write(romfs / f'battle/{own}.sf2', 'BTTL', BF.VERSION, S.picture('BattleSpec', spec))
                    rules = {r: tactic[r] for r in ('pack_checksum', 'node', 'threshold', 'equivalents')}
                    if first not in (None, rules):
                        raise AssertionError(f'{own}: other rules of the brains')
                    first = rules
                    done[own] = dict(where=title, bytes=len(blob), hits=one['hits']['sha256'], loadout=one['loadout_name'], models=models, tactic=one['tactic'], tables=tables[0],
                                     perks=one['perks'], not_ported=one['not_ported'])
                    if 'more' in one:
                        done[own]['more'] = one['more']
                    if 'children' in one:                       # Sf2FightChildSpec: its loadout and the models of its skeleton and of the item
                        done[own]['children'] = [dict(item=c['item'], loadout=c['loadout_name'], models=[W.catalogue()[name].get('Model') for name in (c['skeleton'], c['name']) if W.catalogue()[name].get('Model')])
                                                 for c in one['children']]
        except (RuntimeError, ValueError, KeyError, AttributeError) as e:
            skipped[title] = f'{type(e).__name__}: {e}'[:300]
            print('left out:', title, skipped[title], flush=True)
            continue
        kept[title] = row['not_ported']
        listing.append(dict(Id=name, Zone=where[0], Battle=where[1], Fight=where[2], Enemies=str(len(row['opponents']))))
    if first is None:
        raise RuntimeError(f'no fight at all: {skipped}')
    D.write_tree(romfs / 'moves/act.sf2', moves_tree(manifest, first))
    D.write_tree(romfs / 'moves/shown.sf2', shown_tree(pack, maker.world))
    D.write(romfs / 'tactic/named.sf2', 'TACS', BF.VERSION, named_tactics(maker.world, pack))
    D.write_tree(romfs / 'moves/warriors.sf2', sf2_warrior_perks.tree(done))
    sizes, missing = sf2_model_parts.prepare(destination, item_models({m for row in done.values() for c in row.get('children', ()) for m in c['models']}))
    record = dict(pack=dict(bytes=len(pack.data), sha256=sha256(pack.data), moves=len(manifest['moves']), loadouts=len(manifest['loadouts'])), battles=done, skipped=skipped, not_ported=kept,
                  tactics={v: (romfs / v).stat().st_size for v in tactics.values()}, locations=places.scenes, music=places.songs, models=len(sizes), model_bytes=sum(sizes.values()),
                  models_missing=missing, faces=sorted(faces), sounds=sound_names(pack, maker.world), listing=listing)
    record['effects'] = sf2_move_effects.prepare(destination, manifest['moves'])
    record['files'] = sorted(p.relative_to(destination).as_posix() for folder in ('moves', 'battle', 'hits', 'tactic', 'model', 'location', 'music')
                             for p in (romfs / folder).glob('*') if folder != 'battle' or not p.name.startswith('test_')) + \
        [f'romfs/fight/effect_{name}.rgba8' for name in record['effects']['clips']]
    (destination / 'act.json').write_text(json.dumps(record, indent=1) + '\n')
    return record


if __name__ == '__main__':
    r = prepare(sys.argv[1], [tuple(w.split('/')) for w in sys.argv[2:]] or None)
    print(f'{len(r["battles"])} files of fights, {len(r["skipped"])} fights left out, {r["models"]} models')
    for name, why in r['skipped'].items():
        print(name, why)
