#!/usr/bin/env python3
"""The Ascension (engine/src/ascension.c, docs/ASCENSION_PLAN.md).

Against the original ARM code, whole and unchanged: 0x4a4c07a8, the rule Resistance at the beginning of a round (the rules are given to it as
memory, its dynamic_cast, the two fighters and the account are answered by the check; the power is its own), 0x4a2837d4, money of a slot,
0x4a3840e0, the price of a spin, and 0x4a28a7fc, adding resistance (without its writing of the save). Against stages.xml, read by another parser: the slots of every wheel and level.
The draw itself and the run are read in the code, not run here. ASan and UBSan."""
import hashlib
import random
import struct
import subprocess
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path

from unicorn import UC_HOOK_CODE
from unicorn.arm_const import UC_ARM_REG_LR, UC_ARM_REG_PC, UC_ARM_REG_R0, UC_ARM_REG_R1

import sf2_data_files as D
import sf2_game_files as G
from sf2_item_data_assets import OriginalItemData
from sf2_recovery import INPUT, ROOT

ROUND, MONEY, PRICE, ADD = 0x4a4c07a8, 0x4a2837d4, 0x4a3840e0, 0x4a28a7fc
SAVE = 0x4a23875c, 0x4a238800, 0x4a238424, 0x4a2384cc, 0x4a202560                   # the XML of the save and the notice of the change
AT, ACCOUNT, RULE, OWNER, ROW = 0x10060000, 0x10061000, 0x10062000, 0x10063000, 0x10064000


class Original(OriginalItemData):
    def __init__(self):
        super().__init__()
        self.environment()
        self.factors, self.base = [], 0
        for address, body in ((0x4a791850, lambda a, b: a), (0x4a4c014c, lambda a, b: 0), (0x4a40b52c, lambda a, b: b), (0x4a27b924, lambda a, b: ACCOUNT),
                              (0x4a4bc974, lambda a, b: a + 0x58), (0x4a496a88, self.factor), (0x4a266ed4, lambda a, b: 0), (0x4a28580c, lambda a, b: 1),
                              (0x4a6ae744, lambda a, b: 0), (0x4a6b1128, lambda a, b: OWNER), (0x4a6af174, lambda a, b: OWNER + 0x40),
                              *((at, lambda a, b: 0) for at in SAVE)):
            self.uc.hook_add(UC_HOOK_CODE, self.answer, body, begin=address, end=address)
        self.uc.hook_add(UC_HOOK_CODE, self.money_base, begin=0x4a7064a0, end=0x4a7064a0)

    def leave(self):
        self.uc.reg_write(UC_ARM_REG_PC, self.uc.reg_read(UC_ARM_REG_LR))

    def answer(self, uc, address, size, body):
        uc.reg_write(UC_ARM_REG_R0, body(uc.reg_read(UC_ARM_REG_R0), uc.reg_read(UC_ARM_REG_R1)) or 0)
        self.leave()

    def factor(self, model, value):
        self.factors.append((model, value))

    def money_base(self, uc, address, size, _):
        uc.reg_write(UC_ARM_REG_R0, self.base & 0xffffffff)
        uc.reg_write(UC_ARM_REG_R1, self.base >> 32)
        self.leave()

    def words(self, at, *values):
        self.uc.mem_write(at, b''.join(struct.pack('<I', v & 0xffffffff) for v in values))

    def resistance(self, has):
        """The one row of <Resistances> of the account."""
        self.uc.mem_write(ROW, bytes(0x100))
        self.uc.mem_write(ROW + 0x80, b'Resistance_2\0')
        self.words(ROW, 1000, ROW + 0x80, ROW + 0x8c, ROW + 0x90)      # definition: MaxValue, name
        self.words(ROW + 0x40, ROW, 0, 0)
        self.call(0x4a254224, ROW + 0x44, has)
        self.words(ACCOUNT + 0x214, ROW + 0x40, ROW + 0x4c, ROW + 0x4c)

    def round(self, asked, has, doubling):
        self.resistance(has)
        self.uc.mem_write(AT, bytes(0x100))
        self.uc.mem_write(RULE, bytes(0x100))
        self.uc.mem_write(OWNER, bytes(0x100))
        self.uc.mem_write(OWNER + 0x40, struct.pack('<f', doubling))
        self.words(RULE + 0x58, ROW + 0x80, ROW + 0x8c)
        self.words(RULE + 0x64, asked)
        self.words(OWNER + 0x80, RULE, 0)
        self.words(AT + 0xb4, OWNER + 0x80, OWNER + 0x84)
        self.factors = []
        self.call(ROUND, AT, 0)
        found = dict(self.factors)
        assert set(found) == {1, 2} and len(self.factors) == 2
        return '%08x %08x' % (found[1], found[2])

    def money(self, base, times):
        self.uc.mem_write(AT, bytes(0x40))
        self.uc.mem_write(AT + 10, b'\1')
        self.uc.mem_write(AT + 0x18, struct.pack('<d', times))
        self.base = base
        self.call(MONEY, AT)
        return str(struct.unpack('<q', self.uc.mem_read(AT + 0x10, 8))[0])

    def price(self, spins, prices):
        self.words(OWNER + 0x100, *prices)
        self.words(OWNER, OWNER + 0x100, OWNER + 0x100 + 4 * len(prices))
        return str(self.call(PRICE, AT, spins))

    def add(self, has, by):
        self.resistance(has)
        self.words(ACCOUNT, ACCOUNT + 0x800)
        self.words(ACCOUNT + 0x80c, SAVE[-1])
        self.call(ADD, ACCOUNT, ROW, by)
        return str(self.call(0x4a2547c0, ROW + 0x44))


def slots(stages):
    out = []
    zone = next(z for z in stages.iter('Zone') if z.get('Name') == 'ZONE_2')
    battle = next(b for b in zone.findall('Battle') if b.get('Type') == 'ASCENSION')
    for number, fight in enumerate(battle.findall('Fight'), 1):
        wheel = fight.findall('Rewards/Reward')[1].find('Lottery')
        for level in range(1, 53):
            rows = []
            for c in wheel:
                rows += [c] if c.tag == 'Slot' else c.findall('Slot') if int(c.get('Min') or -1) <= level <= int(c.get('Max') or 1 << 30) else []
            out.append((number, level, [id(r) for r in rows], [id(e) for e in wheel.iter()]))
    return out


def main():
    settings = ET.parse(INPUT / 'unpacked/files/assets/internalSettings.xml').getroot()
    prices = [int(p.get('Value')) for p in settings.find('.//LotteryRerollPrices')]
    doubling = 500.0
    dice = random.Random(9)
    root = D.load_xml(G.TABLES / 'stages.xml')
    o = Original()
    rows, want = [], []
    for fight in range(1, 6):
        for has in sorted({0, 1, 45, 249, 250, 251, 499, 500, 749, 750, 999, 1000, *(45 * k for k in range(23)), *(dice.randrange(1001) for _ in range(20))}):
            rows.append(f'R {fight} {has}')
            want.append(o.round(250 * (fight - 1), has, doubling))
    for base in (0, 1, 7, 9, 10, 11, 12, 13, 99, 100, 101, 127, 128, 999, 1000, 1024, 1250, 12499, 12500, 99999, 100000, 1234567, *(dice.randrange(1, 60000) for _ in range(150))):
        for times in (1.0, 0.1, 0.25, 0.5, 1.5, 3.0):
            rows.append(f'M {base} {times}')
            want.append(o.money(base, times))
    for spins in range(20):
        rows.append(f'P {spins}')
        want.append(o.price(spins, prices))
    for has, by in ((0, 45), (0, -5), (45, 45), (990, 45), (1000, 45), (955, 45), (20, -45), *((dice.randrange(1001), dice.randrange(-300, 300)) for _ in range(100))):
        rows.append(f'A {has} {by}')
        want.append(o.add(has, by))
    with tempfile.TemporaryDirectory(prefix='sf2-ascension-') as d:
        d = Path(d)
        G.forge_file(d / 'forge.sf2')
        for name, source in (('items', 'list'), ('progress', 'CharacterProgress'), ('stages', 'stages'), ('user', 'usersDefault')):
            D.write_tree(d / f'{name}.sf2', D.load_xml(G.TABLES / f'{source}.xml'))
        subprocess.run(['clang', '-std=c11', '-g', '-O1', '-Wall', '-Wextra', '-Werror', '-ffp-contract=off', '-fsanitize=address,undefined', '-fno-sanitize-recover=all', '-I', ROOT / 'engine/include',
                        ROOT / 'engine/tests/test_ascension.c', *(ROOT / f'engine/src/{n}.c' for n in ('ascension', 'forge', 'account', 'quest', 'data_tree', *EXTRA)), '-lm', '-o', d / 't'], check=True)
        run = subprocess.run([d / 't', d], input='\n'.join(rows) + '\n', capture_output=True, text=True)
    lines = run.stdout.splitlines()
    if run.returncode or run.stderr:
        raise SystemExit(f'exit {run.returncode}\n' + '\n'.join(l for l in lines if l.startswith('line'))[:3000] + f'\n{run.stderr[-2500:]}')
    wrong = [(r, w, g) for r, w, g in zip(rows, want, lines) if w != g]
    if wrong:
        raise SystemExit(f'{len(wrong)} of {len(rows)} answers differ from the original: {wrong[:12]}')
    found = [l.split()[1:] for l in lines if l.startswith('slots ')]
    expected = slots(root)
    assert len(found) == len(expected) == 260
    for (number, level, mine, order), got in zip(expected, found):
        at = {e: i for i, e in enumerate(order)}
        if [number, level, *(at[i] for i in mine)] != [int(v) for v in got]:
            raise SystemExit(f'slots of fight {number}, level {level}: {got[2:]}, {[at[i] for i in mine]} expected')
    assert prices == [5 * (k + 1) for k in range(len(prices))]
    print(f'{len(rows)} answers equal to the original, {len(found)} lists of slots; {lines[-1]}; result {hashlib.sha256(run.stdout.encode()).hexdigest()}')


EXTRA = ()

if __name__ == '__main__':
    main()
