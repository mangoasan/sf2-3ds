#!/usr/bin/env python3
"""Nothing the player can get in the played acts is missing in a build: verify-item-files.py [FOLDER WITH romfs]

What he can get: everything the shop shows him (engine/src/shop.c: Price or BonusPrice, no ShopHide, the PackLabel of a played zone), what the fights
are won for, what the quests of these zones give, what the rules of a fight put on him, and what a new player wears. For each: the rows of its Moves in
the pack of every played zone (with none to six perks that open Moves), its model, its picture in the shop. A thing without them does not stop the
game (Assets::undress takes it off and writes sdmc:/3ds/sf2/log.txt), but the player goes without it: here it is an error. The files are read back from
the build as the console reads them; no fight is played."""
import json
import re
import struct
import sys
from collections import Counter
from pathlib import Path

import sf2_data_files as D
import sf2_packed_files as P
import sf2_packs as K
import sf2_roots
from sf2_game_files import TABLES
from sf2_recovery import ROOT, sha256

KINDS = ('Weapon', 'Armor', 'Helm', 'Ranged', 'Magic')
PERKS = 7                                       # rows player/<SubType>/0..6


def plain(romfs, name):
    """The bytes of a file as fighter/source/data_file.h sees them: a link is followed once, SF2Z unpacked, the head SF2D cut off."""
    data = (romfs / name).read_bytes()
    if data[:4] == b'SF2L': data = (romfs / data[4:].decode()).read_bytes()
    if data[:4] == b'SF2Z': data = P.unpack(data)
    return data[32:] if data[:4] == b'SF2D' else data


def tree(romfs, name):
    """[(tag, attributes)] of a TREE file."""
    data = plain(romfs, name)
    nodes, attributes, _ = struct.unpack_from('<3I', data)
    rows = [struct.unpack_from('<5I', data, 12 + 20 * i) for i in range(nodes + 1)]
    at = 12 + 20 * (nodes + 1)
    words = at + 8 * attributes
    text = lambda offset: data[words + offset:data.index(b'\0', words + offset)].decode()
    pairs = [struct.unpack_from('<2I', data, at + 8 * i) for i in range(attributes)]
    return [(text(row[0]), {text(k): text(v) for k, v in pairs[row[2]:rows[i + 1][2]]}) for i, row in enumerate(rows[:-1])]


def names_of_atlas(romfs, name):
    data = plain(romfs, name)
    sheets, pictures, size, _ = struct.unpack_from('<4I', data)
    table = 16 + 16 * sheets
    words = data[table + 40 * pictures:table + 40 * pictures + size]
    return {words[n:words.index(b'\0', n)].decode() for n in (struct.unpack_from('<I', data, table + 40 * i)[0] for i in range(pictures))}


def obtainable(items, romfs):
    """{name: where from}"""
    zones, out = sf2_roots.PLAYED, {}
    for name, i in items.items():
        if i.get('ShopHide') != '1' and (i.get('Price') or i.get('BonusPrice')) and (i.get('PackLabel') or i.get('GroupID') or zones[0]) in sf2_roots.labels(zones): out[name] = 'shop'
    quests = {path.stem: tree(romfs, f'game/{path.name}') for path in sorted((romfs / 'game').glob('*.sf2')) if path.name == 'quests.sf2' or path.name.startswith('zone_')}
    told = '\n'.join(v for rows in quests.values() for _, a in rows for v in a.values())
    for zone in zones:
        for battle in K.battles_of(zone):
            if battle.get('Type') == 'HIDDEN' and not re.search(rf'(^|\W){battle.get("Name")}(\W|$)', told, re.M): continue      # a holiday: no quest of the build opens it
            where = f'{zone}|{battle.get("Name")}'
            for i in (i for r in battle.iter('Reward') for i in r.iter('Item')):
                out.setdefault(i.get('Name'), 'reward ' + where)
            for i in battle.iter('EquipItem'):
                if i.get('ApplyTo') != 'Bot': out.setdefault(i.get('Name'), 'rule ' + where)
    for file, rows in quests.items():                           # those of the holidays are not among them (sf2_game_files.py)
        if (zone := re.match(r'zone_(\d)', file)) and f'ZONE_{zone.group(1)}' not in zones: continue      # the next zone has its map and its first words, no fights yet
        for tag, a in rows:
            if tag in ('GiveItem', 'EquipItem'): out.setdefault(a.get('Name') or a.get('Item'), f'quest {file}')
    for name in ('Fists', 'Body', 'Head', 'NoRanged', 'NoMagic', 'Skeleton'): out.setdefault(name, 'a new player')
    return {n: w for n, w in out.items() if n in items}


def main():
    build = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / 'build/recovery/day'
    romfs = build / 'romfs'
    items = {i.get('Name'): i for i in D.load_xml(TABLES / 'list.xml').iter('Item')}
    packs, folder = {}, None
    for tag, a in tree(romfs, 'moves/packs.sf2'):
        if tag == 'Pack': folder = packs.setdefault(a.get('Folder', ''), dict(Zone=set(), Weapon=set(), Ranged=set(), Magic=set()))
        elif folder is not None and tag in folder: folder[tag].add(a['Name'])
    rows = {name: {a['Name'] for tag, a in tree(romfs, f'moves/{name}act.sf2') if tag == 'Loadout'} for name in packs}
    models = {p.stem.lower() for p in (romfs / 'model').glob('*.sf2')}
    pictures = {p.stem: names_of_atlas(romfs, f'ui/{p.name}') for p in (romfs / 'ui').glob('shop_items_*.sf2')}
    got, wrong, seen = obtainable(items, romfs), [], Counter()
    for name, where in sorted(got.items()):
        item, bad = items[name], []
        kind, sub, model = item.get('Type'), item.get('SubType') or '', item.get('Model') or ''
        if kind not in (*KINDS, 'Skeleton'): continue
        seen[kind] += 1
        if model and model.lower() not in models: bad.append(f'no model {model}')
        for zone in ('Punchbag', *sf2_roots.PLAYED):
            pack = next((f for f, p in packs.items() if zone in p['Zone'] and (kind not in ('Weapon', 'Ranged', 'Magic') or not sub or sub in p[kind])), None)
            if pack is None: bad.append(f'{zone}: no pack has {sub}'); continue
            if kind == 'Weapon': bad += [f'{zone}: no Moves player/{sub}/{n}' for n in range(PERKS) if f'player/{sub}/{n}' not in rows[pack]]
            elif kind in ('Ranged', 'Magic') and sub: bad += [f'{zone}: no Moves {row}' for row in (f'{kind.lower()}/{sub}', f'child/{sub}') if row not in rows[pack]]
        # What is worn for one fight only (a rule) never lies in the shop.
        if item.get('Image') and not where.startswith('rule') and not any(item.get('Image') in there for sheet, there in pictures.items() if sheet.endswith(kind)):
            bad.append(f'no picture {item.get("Image")}')
        wrong += [f'{name} ({where}): {b}' for b in dict.fromkeys(bad)]
    report = dict(status='pass' if not wrong else 'FAIL', build=str(build), items=dict(seen), packs={k or 'act 1': len(v) for k, v in rows.items()}, models=len(models), wrong=wrong,
                  result_sha256=sha256(json.dumps([sorted(got), wrong]).encode()))
    (ROOT / 'build/recovery/item-files.json').write_text(json.dumps(report, indent=1, ensure_ascii=False) + '\n')
    print(json.dumps({k: v for k, v in report.items() if k != 'wrong'}))
    print('\n'.join(wrong))
    return bool(wrong)


if __name__ == '__main__':
    sys.exit(main())
