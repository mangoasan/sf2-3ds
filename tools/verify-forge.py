#!/usr/bin/env python3
"""The forge (engine/src/forge.c, docs/FORGE.md).

Against the original ARM code: 0x4a280adc, how much of a forge currency a reward gives, whole and unchanged; only its two draws (0x4a20ef08) are
answered by the check and 0x4a20f120, which seeds them, is left out. Every <Currency> of stages.xml with an ExpectedValue and chosen edges.
Against forge.xml, read by another parser: prices, choices, the Aspect and what an enchantment does to the account; the choice itself
(0x4a698a10) is read in the code, it is not run here. ASan and UBSan."""
import hashlib
import math
import random
import struct
import subprocess
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path

from unicorn import UC_HOOK_CODE
from unicorn.arm_const import UC_ARM_REG_LR, UC_ARM_REG_PC, UC_ARM_REG_R0

import sf2_data_files as D
import sf2_game_files as G
from sf2_item_data_assets import OriginalItemData
from sf2_recovery import ROOT

AMOUNT, DRAW, SEED, AT = 0x4a280adc, 0x4a20ef08, 0x4a20f120, 0x10060000


class Original(OriginalItemData):
    def __init__(self):
        super().__init__()
        self.draws = []
        self.uc.hook_add(UC_HOOK_CODE, self.draw, begin=DRAW, end=DRAW)
        self.uc.hook_add(UC_HOOK_CODE, self.leave, begin=SEED, end=SEED)

    def leave(self, uc, address, size, context):
        uc.reg_write(UC_ARM_REG_PC, uc.reg_read(UC_ARM_REG_LR))

    def draw(self, uc, address, size, context):
        uc.reg_write(UC_ARM_REG_R0, struct.unpack('<I', struct.pack('<f', self.draws.pop(0)))[0])
        self.leave(uc, address, size, context)

    def amount(self, expected, deviation, decay, first, second):
        self.draws = [first, second]
        self.uc.mem_write(AT, bytes(0x40))
        self.uc.mem_write(AT + 0x18, struct.pack('<fIfff', expected, 0, deviation, decay, 0.0))
        return struct.unpack('<i', struct.pack('<I', self.call(AMOUNT, AT)))[0]


def cases():
    dice = random.Random(280)
    stages = ET.parse(G.TABLES / 'stages.xml').getroot()
    kinds = sorted({tuple(float(c.get(k) or 0) for k in ('ExpectedValue', 'DeviationCoefficient', 'DecayCoefficient'))
                    for c in stages.iter('Currency') if c.get('Name', '').startswith('ForgeMaterial') and c.get('ExpectedValue')})
    kinds += [(e, d, q) for e in (0.0, 0.2, 1.0, 4.99, 37.5, 1234.5) for d in (0.0, 0.25, 0.9) for q in (0.0, 0.1, 0.5, 1.0, 1.5)]
    out = []
    for k in kinds:
        out += [(*k, dice.random(), dice.random()) for _ in range(6)]
        out += [(*k, a, b) for a, b in ((0.0, 0.0), (0.0, 0.999), (0.999, 0.0), (0.999, 0.999))]
    return [tuple(struct.unpack('<5f', struct.pack('<5f', *c))) for c in out], len(kinds)


def main():
    o = Original()
    rows, kinds = cases()
    want = []
    for c in rows:
        want.append(o.amount(*c))
    with tempfile.TemporaryDirectory(prefix='sf2-forge-') as d:
        d = Path(d)
        G.forge_file(d / 'forge.sf2')
        D.write_tree(d / 'items.sf2', D.load_xml(G.TABLES / 'list.xml'))
        D.write_tree(d / 'progress.sf2', D.load_xml(G.TABLES / 'CharacterProgress.xml'))
        D.write_tree(d / 'stages.sf2', D.load_xml(G.TABLES / 'stages.xml'))
        D.write_tree(d / 'user.sf2', D.load_xml(G.TABLES / 'usersDefault.xml'))
        subprocess.run(['clang', '-std=c11', '-g', '-O1', '-Wall', '-Wextra', '-Werror', '-ffp-contract=off', '-fsanitize=address,undefined', '-fno-sanitize-recover=all', '-I', ROOT / 'engine/include',
                        ROOT / 'engine/tests/test_forge.c', *(ROOT / f'engine/src/{n}.c' for n in ('forge', 'account', 'data_tree')), '-lm', '-o', d / 't'], check=True)
        run = subprocess.run([d / 't', d], input=''.join('%s %s %s %s %s\n' % tuple(float(v).hex() for v in c) for c in rows), capture_output=True, text=True)
    if run.returncode or run.stderr:
        raise SystemExit(f'exit {run.returncode}\n{run.stdout[-1500:]}\n{run.stderr[-2000:]}')
    lines = run.stdout.splitlines()
    got = [int(v) for v in lines[:len(rows)]]
    bad = [(c, w, g) for c, w, g in zip(rows, want, got) if w != g]
    if bad:
        raise SystemExit(f'{len(bad)} of {len(rows)} amounts differ from the original: {bad[:5]}')
    # Prices and choices of every recipe, Type and level, against the XML.
    forge = ET.parse(G.TABLES / 'forge.xml').getroot()
    expected = []
    for recipe in forge.findall('Recipe'):
        for type_ in ('Weapon', 'Armor', 'Helm', 'Ranged', 'Magic'):
            names = [p.get('Name') for v in recipe.findall('Variation') if all(i.get('Type') == type_ for i in v.findall('Conditions/Item'))
                     for p in v.findall('Enchantments/Perk') if '_SET_' not in p.get('Name')]
            expected.append(' '.join([recipe.get('Name'), type_, *names]))
            key = next(i.get('Prices') for i in recipe.findall('Items/Item') if i.get('Type') == type_)
            prices = next(p for p in recipe.findall('Prices') if p.get('Name') == key)
            for level in range(1, 54):
                p = next(p for p in prices if (int(p.get('Level')) == level if p.get('Level') else int(p.get('MinLevel') or 0) <= level <= int(p.get('MaxLevel') or 99)))
                expected.append(' '.join(str(int(p.get(f'ForgeMaterial{i}') or 0)) for i in (1, 2, 3)))
    rest = lines[len(rows):]
    if rest[:len(expected)] != expected:
        n = next(i for i, (a, b) in enumerate(zip(rest, expected)) if a != b)
        raise SystemExit(f'line {n}: {rest[n]!r}, expected {expected[n]!r}')
    print('\n'.join(rest[len(expected):]))
    if not rest[-1].startswith('PASS'):
        raise SystemExit(1)
    print(f'PASS forge: {len(rows)} amounts of {kinds} currencies equal 0x4a280adc, {len(expected)} rows of forge.xml; result {hashlib.sha256(run.stdout.encode()).hexdigest()}')


if __name__ == '__main__':
    main()
