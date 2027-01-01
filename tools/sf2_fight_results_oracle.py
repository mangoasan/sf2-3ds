"""Genuine ARM runtime for the results of a fight.

  prize    4a3f8fe8 over a score object made by 4a3fa618
  dialog   EndFightDialog 4a367ab8 from entry to return: gradient, label, rows, button
  frames   onEnter (slot 0x148) and the update 4a0236b4 of the original action manager,
           which runs the whole animation: rows slide in, numbers count, the button appears

Service boundary: the one of sf2_fight_hud_oracle, plus the device call 4a000fa4 (does
nothing) and _calloc_r 4a7910ac (arena) that the original number formatting needs.

Fixtures: RewardsPrize of internalSettings.xml at 4a90cb94; the account object of
4a27b924 holds +0x304 = 0 (digits, as 4a292218 sets it) and +0x308 = gold.png; the atlas
name 4a90c4fc is that of its static constructor; the result structure (4a70543c) holds the
outcome and the score, without items or immunities; time is 1/60 s a frame.
"""
import struct
import xml.etree.ElementTree as ElementTree

from unicorn.arm_const import UC_ARM_REG_PC

from sf2_fight_hud_oracle import OBJECTS, POSITION, SCRATCH, SETTINGS, OriginalFightHud, bits, f32

WIN, LOSS, TIMEOUT = 1, 0, 3                    # 4a7054d4, 4a7054e8
SCORE = dict(perfect=0x0c, style=0x10, first=0x18, combo=0x24, shock=0x28)
GOLD = dict(total=0x30, perfect=0x40, first=0x48, combo=0x50, shock=0x60, style=0x68, prize=0x78)
STYLES = ('Turtle', 'Hard', 'Brutal', 'Agressive', 'Crazy', 'Fantastic')
LABEL_VTABLE, FONT_VTABLE = 0x4a8b1a48, 0x4a8b1200


def factors():
    """RewardsPrize: Perfect, FirstStrike, ComboCount, HeadShot, DefaultPrizeBaseFactor, Shock and the six styles."""
    row = next(ElementTree.parse(SETTINGS).getroot().iter('RewardsPrize'))
    value = lambda name: float(row.find(name).get('Value'))
    return ([value(n) for n in ('Perfect', 'FirstStrike', 'ComboCount', 'HeadShot', 'DefaultPrizeBaseFactor', 'Shock')],
            [value(f'Styles/{n}') for n in STYLES])


class OriginalFightResults(OriginalFightHud):
    RANGES = ((0x4a3f8fe8, 0x4a3f9224), (0x4a3662b4, 0x4a36d000), (0x4a6b1228, 0x4a6b1290), (0x4a0236b4, 0x4a0237e0))

    def __init__(self):
        super().__init__()
        self.device_calls = 0
        self.hook(0x4a000fa4, self._device)
        self.hook(0x4a7910ac, self._calloc)
        self.factors, self.styles = factors()

    def _device(self):
        self.device_calls += 1
        self.leave(0)

    def _calloc(self):
        size = self.reg(1) * self.reg(2)
        at = self.arena(size)
        self.uc.mem_write(at, bytes(max(size, 1)))
        self.leave(at)

    def begin(self):
        super().begin()
        account, owner, styles = OBJECTS + 0x9000, OBJECTS + 0xa000, OBJECTS + 0xb000
        self.put(0x4a8fbd9c, owner)
        self.put(owner + 0xb1c, account)
        self.put(account + 0x304, 0)
        self.string(account + 0x308, b'gold.png')
        self.string(0x4a90c4fc, b'textures/buttons/pieces/batchButtonsPieces')
        self.put(0x4a90cb90, 1)
        self.put(styles, *map(bits, self.styles))
        self.put(0x4a90cb94 + 8, *map(bits, self.factors), styles, styles + 4 * len(self.styles), styles + 4 * len(self.styles))

    def score(self, **counts):
        at = self.arena(0xc0)
        self.run(0x4a3fa618, at)
        for name, value in counts.items():
            self.put(at + SCORE[name], value)
        if 'style' in counts:
            # 4a3f9bac asks 4a3f9aa4 for the word of the style and keeps it as the name of the score
            self.run(0x4a3f9aa4, SCRATCH + 0x900, at)
            self.run(0x4a2242bc, SCRATCH + 0x910, SCRATCH + 0x900, 0)
            self.put(at, *self.words(SCRATCH + 0x910, 3))
        return at

    def prize(self, score, money, base):
        """4a3f8fe8 with the arguments of 4a7091b4: base of the bonuses, 0 and the money of the Reward."""
        pair = lambda v: struct.unpack('<2I', struct.pack('<q', v))
        perfect, first, combo, head, _, shock = map(bits, self.factors)
        self.run(0x4a3f8fe8, score, 0, *pair(base), *pair(money), *pair(0), perfect, first, head, combo, shock, 0x4a90cb94 + 0x20)
        return self.gold(score)

    def denominate(self, digits):
        """The digits <Denomination> has taken off the coins: what 0x4a6b1228 divides by."""
        self.put(OBJECTS + 0x9000 + 0x304, digits)              # the field alone: its setter 0x4a285fb0 also marks the save, which is not here
        if self.run(0x4a285fc8, self.run(0x4a27b924)) != digits:
            raise RuntimeError('the account keeps another number of digits')

    def reward(self, score, money, prize_base=-1.0, battle_base=-1.0):
        """The caller 4a7091b4 of one Reward (Money, PrizeBase or -1): it chooses the base itself."""
        at, result = OBJECTS + 0xd000, OBJECTS + 0xe000
        self.put(at, *[0] * 64)
        for offset, value in ((8, money), (0x18, 0)):
            low, high = struct.unpack('<2I', struct.pack('<q', value))
            self.run(0x4a2540e8, at + offset, 0, low, high)
        self.run(0x4a27ca8c, at + 0x28, 0)
        self.run(0x4a27ca8c, at + 0x30, bits(prize_base))
        self.run(0x4a70543c, result)
        self.run(0x4a7091b4, result, at, bits(battle_base), score, 0, 1)
        return self.gold(score)

    def gold(self, score):
        return {k: struct.unpack('<q', self.uc.mem_read(score + o, 8))[0] for k, o in GOLD.items()}

    def dialog(self, score, outcome):
        result = OBJECTS + 0xc000
        self.run(0x4a70543c, result)
        self.put(result, outcome)
        self.put(result + 0x58, score)
        at = self.arena(0x2e0)
        self.run(0x4a367ab8, at, result)
        self.slot(at, 0x148)                    # onEnter: the actions run from now on
        return at

    def frame(self, dialog):
        self.run(0x4a0236b4, self.read32(dialog + 0xd4), bits(1 / 60))

    def label_text(self, node):
        for child in self.children(node):
            if self.read32(child) == FONT_VTABLE:
                return self.text(self.read32(child + 0x120)).encode('latin1').decode('utf-8')
        return None

    def rows(self, dialog):
        """(label, number, coin) nodes of every row in the order of the dialog."""
        first, last = self.words(dialog + 0x298, 2)
        return [tuple(self.words(at, 3)) for at in range(first, last, 0x48)]

    def row_state(self, row):
        """visible, x, y of the label; visible, text of the number; visible, x of the coin (bits)."""
        label, number, coin = row
        return (self.visible(label), *self.words(label + POSITION, 2), self.visible(number), self.label_text(number),
                self.visible(coin), self.read32(coin + POSITION))


def main():
    o = OriginalFightResults()
    o.begin()
    score = o.score(perfect=1, first=2, combo=6, shock=1)
    print(o.prize(score, 70, 1))
    dialog = o.dialog(score, WIN)
    for frame in range(275):
        o.frame(dialog)
    for row in o.rows(dialog):
        print(o.label_text(row[0]), [f32(v) if i in (1, 2, 6) else v for i, v in enumerate(o.row_state(row))])


if __name__ == '__main__':
    main()
