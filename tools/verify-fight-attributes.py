#!/usr/bin/env python3
"""The attributes of the player at run time against the original ARM code.

The original: 0x4a6d7548 makes a ModelInfo, 0x4a258770 the items of list.xml in its places, 0x4a2587ec / 0x4a2549f0 the upgrade of
each, 0x4a6d51ec its level, 0x4a6d559c the totals with StartingAttributes (0x4a6ae3e8) and LevelAttributeGain (0x4a6ae350),
0x4a4ad378 the DamageFactor rules of the battle. The port: sf2_fight_player_attributes on native C (ASan, UBSan) and on ARM11 softfp and
hardfp, there on an opened SFHT of the act. Compared: every attribute of internalSettings.xml.
"""
import argparse
import json
import os
import random
import struct
import subprocess
import xml.etree.ElementTree as ET
from collections import Counter

import sf2_battles as B
import sf2_stages_oracle as S
from sf2_fight_hits import PROGRESS
from sf2_recovery import ROOT, sha256, temp_path

require = B.require
BOUNDARIES = dict(info=0x4a6d7548, item=0x4a258770, upgrade_row=0x4a2587ec, upgrade=0x4a2549f0, level=0x4a6d51ec, totals=0x4a6d559c, start=0x4a6ae3e8, gain=0x4a6ae350,
                  rule=0x4a4ad378)
START, GAIN = 0x4a90ca48, 0x4a90c9b8        # the containers; their guards are 4 bytes before
WEARABLE = ('Weapon', 'Armor', 'Helm', 'Ranged', 'Magic')


class OriginalPlayer(S.OriginalStages):
    def __init__(self):
        super().__init__([('Punchbag', 'Bosses', '1')])
        root = ET.parse(PROGRESS).getroot()
        for at, tag in ((START, 'StartingAttributes'), (GAIN, 'LevelAttributeGain')):
            self.put(at - 4, 1)
            self.call(0x4a2522e4, at)
            for name, value in root.find(f'.//{tag}').attrib.items():
                self.uc.mem_write(S.WORK + 0x400, name.encode() + b'\0')
                self.put(S.WORK + 0x3f0, S.WORK + 0x400, S.WORK + 0x400 + len(name), S.WORK + 0x401 + len(name))
                self.uc.mem_write(S.WORK + 0x3e0, struct.pack('<i', int(value)))
                self.call(0x4a252938, at, S.WORK + 0x3f0, S.WORK + 0x3e0, 0)
        self.mark = self.top

    def document(self, element):
        data = ET.tostring(element, encoding='utf-8')
        self.uc.mem_write(S.XML, data)
        self.call(0x4a239ad8, S.DOC + 0x400)
        self.call(0x4a23a0cc, S.RESULT, S.DOC + 0x400, S.XML, len(data), 0x74, 0)
        require(not self.o32(S.RESULT), 'the item was not read')
        self.put(S.WORK + 0x3d0, self.child(self.o32(S.DOC + 0x400), element.tag))
        return S.WORK + 0x3d0

    def totals(self, items, level, rules):
        """items: [(Item element, its Upgrade element or None)]."""
        self.top = self.mark
        info = S.RECORDS + 0x1c0000
        self.uc.mem_write(info, bytes(0x400))
        self.call(0x4a6d7548, info)
        for n, (item, upgrade) in enumerate(items):
            record = S.RECORDS + 0x1c1000 + 0x400 * n
            self.uc.mem_write(record, b'\xa5' * 0x400)
            self.call(0x4a258770, record, self.o32(self.document(item)), 0x10009080, 0x10009080)
            if upgrade is not None:
                row = record + 0x300
                self.call(0x4a2587ec, row, self.document(upgrade), 0x10009080)
                self.call(0x4a2549f0, record, row)
            self.put(info + S.SLOTS[item.get('Type')], record)
        self.call(0x4a6d51ec, info, level)
        self.call(0x4a6d559c, info)
        for name, number in rules:
            self.call(0x4a4ad378, B.rule(self, 1, name.encode(), number), B.fight(self, info, info))
        return [v for _, v in self.read(info)['attributes']]


def plain(item, upgrade, names):
    """The numbers of a worn item as 0x4a2549f0 leaves them: those of the upgrade where it names them, the item's own elsewhere."""
    row = dict(upgrade.attrib) if upgrade is not None else {}
    return [int(row.get(n, item.get(n, 0))) for n in names]


def files_of_the_act():
    """(SFMV of the act, SFHT of one of its fights), made here: no other check leaves them behind."""
    import sf2_weapons as W
    maker, where = W.Maker(), ('ZONE_1', 'Tournament', '1')
    pack, _, manifest = W.prepare_act(maker.world)
    battles = W.Battles(maker, pack, manifest['loadouts'], [where])
    battles.prepare_battle(where)
    return pack.data, next(data for name, data in sorted(battles.files.items()) if name.startswith('hits'))


def arm_totals(elf, cases, names, files):
    import importlib.util
    spec = importlib.util.spec_from_file_location('fight_weapons', ROOT / 'tools/verify-fight-weapons.py')
    V = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(V)
    m = V.T.ArmMachine(elf)
    V.patient(m)
    v = V.K.Vault(m)
    pack, hits = files
    put = lambda data: (lambda p: (m.write(p, data), p)[1])(v.alloc(len(data)))
    image, file, slot, size, out = put(pack), put(hits), v.alloc(16), v.alloc(16), v.alloc(4096)
    require(m.call('sf2_fight_pack_open', 'ppp', slot, image, len(pack)) == 0, 'the pack of the act')
    top = struct.unpack('<I', m.read(slot, 4))[0]
    require(m.call('sf2_fight_hits_size', 'pup', file, len(hits), size) == 0, 'the hits')
    n = struct.unpack('<I', m.read(size, 4))[0]
    require(m.call('sf2_fight_hits_open', 'ppppupu', out, top, image, file, len(hits), v.alloc(n), n) == 0, 'the hits do not open')
    raw = struct.unpack('<1024I', m.read(out, 4096))
    rows = next(raw[k + 1] for k in range(1000) if raw[k] == 1 and raw[k + 2] == len(names) and raw[k + 1] % 4 == 0 and raw[k + 1] > 0x1000000)
    text = {name: put(name.encode()) for name in names}
    order = []
    for k in range(len(names)):
        p, length, _ = struct.unpack('<2Ii', m.read(rows + 12 * k, 12))
        order.append(bytes(m.read(p, length)).decode())
    require(sorted(order) == sorted(names), 'the file has a row for every attribute')
    listed = lambda values: put(b''.join(struct.pack('<2Ii', text[n], len(n), v) for n, v in zip(names, values)))
    got, base = [], v.cursor
    for start, gain, level, items, rules in cases:
        v.cursor = base
        lists = put(b''.join(struct.pack('<2I', listed(i), len(names)) for i in items) or bytes(4))
        rule = put(b''.join(struct.pack('<2If', text[n], len(n), x) for n, x in rules) or bytes(4))
        numbers = put(struct.pack('<4Ii4I', listed(start), len(names), listed(gain), len(names), level, lists, len(items), rule, len(rules)))
        require(m.call('sf2_fight_player_attributes', 'pup', out, 0, numbers) == 0, 'refused')
        values = {name: struct.unpack('<i', m.read(rows + 12 * k + 8, 4))[0] for k, name in enumerate(order)}
        got.append([values[n] for n in names])
    return got


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--engine')
    ap.add_argument('--cases', type=int, default=400)
    ap.add_argument('--report-name', default='fight-attributes-validation.json')
    args = ap.parse_args()
    o = OriginalPlayer()
    names = [n for _, n in o.keys]
    progress, catalogue = ET.parse(PROGRESS).getroot(), ET.parse(B.ITEMS).getroot()
    numbers = lambda tag: [int(progress.find(f'.//{tag}').get(n, 0)) for n in names]
    start, gain = numbers('StartingAttributes'), numbers('LevelAttributeGain')
    upgrades = {u.get('Name'): u.findall('Upgrade') for u in catalogue.iter('Upgrades') if u.get('Name')}
    by_slot = {s: [i for i in catalogue.iter('Item') if i.get('Type') == s and i.get('Name')] for s in WEARABLE}
    plain_item = lambda i: ET.Element(i.tag, dict(i.attrib))
    rng, cases, want, described, seen = random.Random(0x4a6d559c), [], [], [], Counter()
    for k in range(args.cases):
        worn = []
        for slot in WEARABLE:
            if k and rng.random() < .85:
                item = rng.choice(by_slot[slot])
                rows = next((upgrades.get(u.get('Template')) or u.findall('Upgrade') for u in item.findall('Upgrades')), None) or []
                upgrade = rng.choice(rows) if rows and rng.random() < .7 else None
                worn.append((plain_item(item), ET.Element('Upgrade', dict(upgrade.attrib)) if upgrade is not None else None))
                seen[slot] += 1
                seen['upgraded'] += upgrade is not None
                kept = [n for n in names if upgrade is not None and int(item.get(n, 0)) and n not in upgrade.attrib]
                seen['attributes an upgrade does not name'] += bool(kept)
                if kept and len(described) < 6:
                    described.append(f'{item.get("Name")} upgrade {upgrade.get("UpgradeLevel")}: keeps {kept}')
        level = 1 if not k else rng.choice((1, 2, 3, 5, 9, 14, 30, 52))
        rules = [('DamageFactor', rng.choice((4000.0, -4219.0, 2000.0, -1000.0, 0.5, -0.75))) for _ in range(rng.choice((0, 1, 1, 2)))]
        want.append(o.totals(worn, level, rules))
        cases.append((start, gain, level, [plain(i, u, names) for i, u in worn], rules))
        seen['levels above 1'] += level > 1
    path, binary = temp_path('fight-attributes.txt'), temp_path('test-fight-attributes')
    path.write_text(''.join(f'case {len(names)} {level} {len(items)} {len(rules)}\n' + ''.join(
        ' '.join([n, str(s), str(g), *[str(i[k]) for i in items]]) + '\n' for k, (n, s, g) in enumerate(zip(names, a, b))) +
        ''.join(f'{n} {v!r}\n' for n, v in rules) for a, b, level, items, rules in cases))
    root = ROOT / (args.engine or 'engine')
    subprocess.run([os.environ.get('CC', 'clang'), '-std=c11', '-O2', '-Wall', '-Wextra', '-Werror', '-Wconversion', '-ffp-contract=off', '-fno-fast-math', '-g',
                    '-fsanitize=address,undefined', '-I', str(root / 'include'), *map(str, sorted((root / 'src').glob('*.c'))),
                    str(ROOT / 'engine/tests/test_fight_attributes.c'), '-lm', '-o', str(binary)], check=True)
    out = subprocess.run([str(binary), str(path)], check=True, stdout=subprocess.PIPE, text=True).stdout
    machines = {'native, ASan and UBSan': [[int(v) for v in line.split()] for line in out.splitlines()]}
    folder = root / 'out' if args.engine else ROOT / 'build/recovery/armv6k'
    files = files_of_the_act()
    for abi, elf in (('softfp', 'sf2-animation-armv6k.elf'), ('hardfp', 'sf2-engine-hardfp.elf')):
        machines[abi] = arm_totals(folder / elf, cases, names, files)
    for name, got in machines.items():
        require(len(got) == len(want), f'{name}: {len(got)} cases')
        for k, (a, b) in enumerate(zip(got, want)):
            require(a == b, f'{name}: case {k}, level {cases[k][2]}: ' + str({n: (x, y) for n, x, y in zip(names, a, b) if x != y}))
        print(f'{name}: {len(got)} players, {len(got) * len(names)} totals equal', flush=True)
    report = dict(status='pass', step='fight-attributes', cases=len(want), totals=len(want) * len(names), machines=list(machines), seen=dict(seen), examples=described,
                  level_one_without_items=dict(zip(names, want[0])), result_sha256=sha256(json.dumps(want).encode()),
                  original_arm_boundaries={k: hex(v) for k, v in BOUNDARIES.items()},
                  implementation_sha256=dict({p: sha256((ROOT / p).read_bytes()) for p in ('engine/tests/test_fight_attributes.c', 'tools/verify-fight-attributes.py',
                                                                                          'tools/sf2_stages_oracle.py')},
                                             **{(root / 'src/fight_attributes.c').relative_to(ROOT).as_posix(): sha256((root / 'src/fight_attributes.c').read_bytes())}),
                  limitations=['StartingAttributes and LevelAttributeGain are put into their containers with the original setter, not by the loader 0x4a6a5f64',
                               'Perks and enchantments of an item are not given: their attributes are not in the totals here',
                               'The level is a given number; 0x4a28fe44 gives ModelInfo the level of the account'])
    (ROOT / 'build/recovery' / args.report_name).write_text(json.dumps(report, indent=2) + '\n')
    print(json.dumps({k: report[k] for k in ('cases', 'totals', 'seen', 'examples', 'result_sha256')}))


if __name__ == '__main__':
    main()
