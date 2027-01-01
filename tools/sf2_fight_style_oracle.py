"""Genuine ARM runtime for the style bars inside the whole HUD of sf2_fight_hud_oracle.

Hits are whole 4a405e40, frames whole 4a3fe5e4 (timer, both health bars, style bars), rounds
whole 4a403bcc. Added fixtures: StyleLevels of internalSettings.xml (StylePerHit, DecreaseSpeed,
Penalty, multipliers), the time factor 0x4a8f414c, and Move objects that hold only what is
read here, the StyleFactor +0xa0.
"""
import xml.etree.ElementTree as ElementTree

from sf2_fight_hud_oracle import OBJECTS, POSITION, SCALE, SETTINGS, STYLES, OriginalFightHud, bits, f32, styles

FACTOR = 0x4a8f414c
LEVELS = 6


class OriginalFightStyle(OriginalFightHud):
    RANGES = ((0x4a4012f4, 0x4a401be0), (0x4a401c64, 0x4a401e4c), (0x4a401fe8, 0x4a4022f0), (0x4a4023f4, 0x4a402984),
              (0x4a402ad4, 0x4a402d7c), (0x4a403bcc, 0x4a403d6c), (0x4a155800, 0x4a157c00))

    def begin(self, factor=1):
        super().begin()
        row = next(ElementTree.parse(SETTINGS).getroot().iter('StyleLevels'))
        self.rules = [float(row.get(k)) for k in ('StylePerHit', 'DecreaseSpeed', 'Penalty')]
        self.multipliers = [float(r['StyleMultiplier']) for r in styles()]
        self.put(STYLES, *map(bits, self.rules))
        for record, value in zip(self.words(self.read32(STYLES + 0xc), LEVELS), self.multipliers):
            self.put(record + 0xc, bits(value))
        self.put(FACTOR, factor)
        self.moves = OBJECTS + 0x18000

    def fight(self):
        """The HUD of a running fight: both panels reset by 4a403bcc, the clock started by 4a3fe73c."""
        self.hud, self.owner = self.screen(99), OBJECTS + 0xe800
        self.put(self.owner + 0x12c, self.hud)
        self.panels = self.words(self.hud + 0x140, 2)
        self.round()
        self.run(0x4a3fe73c, self.owner)
        return self.hud

    def round(self):
        for panel in self.panels:
            self.run(0x4a403bcc, panel)

    def move(self, number, weight):
        at = self.moves + 0x100 * number
        self.put(at + 0xa0, bits(weight))
        return at

    def hit(self, striker, number, weight, blocked=0):
        """4a405e40 of one hit without shock, critical, first strike or head hit."""
        self.run(0x4a405e40, self.hud, self.move(number, weight), 0, 1 - striker, 0, 0, 0, blocked, 0)

    def frame(self):
        self.run(0x4a3fe5e4, self.owner)

    def state(self, side):
        """level, best, style of the score, bits of the six values, (position, scale) bits of the six columns."""
        panel = self.panels[side]
        bar = self.read32(panel + 0x154)
        columns = [c for k, c in enumerate(self.children(bar)) if k != 1]
        return (self.read32(panel + 0x158), self.read32(panel + 0x15c), self.read32(self.read32(panel + 0x170) + 0x138),
                [self.slot(bar, 0x264, k) for k in range(LEVELS)],
                [(self.read32(c + POSITION), self.read32(c + SCALE)) for c in columns])
