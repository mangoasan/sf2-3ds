"""Genuine ARM oracle for the health bar of one fighter (one section).

Runs unchanged, from entry to return:
  0x4a157168  a progress child is placed: anchor (1, 0.5), position, skew 4a1576e4
  0x4a157740  offset of the bar (the HUD 0x4a4011a8 gives -3)
  0x4a3fd520, 0x4a3fd8a8   reset of health and trail with 0 frames (0x4a403bcc)
  0x4a3fddf0  update of the bar, slot 0x288 of its vtable 0x4a8cd960, with
              0x4a3fd1a8 / 0x4a3fd534, the fighter getters 0x4a6d540c / 0x4a6d556c /
              0x4a6d557c through the real ObfuscatedFloat / ObfuscatedInt decoders,
              LifeBarMin 0x4a67e1a4, time factor 0x4a6ad284, 0x4a155854, real
              child setters (slots 0x30, 0x5c -> 0x4c, 0x6c, 0x90) and atanf in 0x4a1576e4
  0x4a02855c  node-to-parent transform of each child, with the real tanf
No instruction patch, no getter or predicate substitution, no graphics stubs.

Fixtures: the bar object as its constructor 0x4a3fd8bc and the HUD 0x4a4011a8
leave it (vtable, type 1, two progress records Hit then Full, content width 282 of
HealthBar_Empty.png, length 275, angle 25 and its tangent computed by the real
tanf 0x4a79dd08), the two children with the original sprite vtable 0x4a8a2370
and the 1 x 22 size of their frames, a fighter object holding health and two
zero raid counts, LifeBarMin 0.01 from internalSettings.xml, key values of the
obfuscated numbers. The constructor itself is not run (texture service 0x4a1870c4).
"""
import struct

from sf2_recovery import OriginalLoader, INPUT

BAR_VTABLE, SPRITE_VTABLE = 0x4a8cd960, 0x4a8a2370
UPDATE, RESET_MAIN, RESET_TRAIL, PLACE, OFFSET, TRANSFORM = (
    0x4a3fddf0, 0x4a3fd520, 0x4a3fd8a8, 0x4a157168, 0x4a157740, 0x4a02855c)
TANF, LIFEBAR_MIN, FACTOR = 0x4a79dd08, 0x4a90bebc, 0x4a8f414c
FLOAT_KEY, FLOAT_GUARD, INT_KEY = 0x4a8fbe30, 0x4a8fbe38, 0x4a8fbbf0
SET_FLOAT, SET_INT = 0x4a27ca8c, 0x4a254224
BAR, CHILDREN, RECORDS, VECTOR, FIGHTER, OUT = (0x10010000, 0x10011000, 0x10013000,
                                               0x10013100, 0x10014000, 0x10015000)
WIDTH, LENGTH, ANGLE, HEIGHT = 282.0, 275.0, 25.0, 22.0
# Ranges that must stay byte-identical: the functions above and their callees.
RANGES = ((0x4a3fd1a8, 0x4a3fd8bc), (0x4a3fddf0, 0x4a3fdfc8), (0x4a157168, 0x4a1572cc),
          (0x4a1576e4, 0x4a157750), (0x4a02855c, 0x4a028800), (0x4a0277bc, 0x4a0279a0))


def bits(f):
    return struct.unpack('<I', struct.pack('<f', f))[0]


def f32(u):
    return struct.unpack('<f', struct.pack('<I', u & 0xffffffff))[0]


class OriginalFightBar(OriginalLoader):
    def __init__(self):
        super().__init__(INPUT / 'ShadowFight2.elf')
        self.code = self.bytes()
        self.tangent = None

    def bytes(self):
        return b''.join(bytes(self.uc.mem_read(a, b - a)) for a, b in RANGES)

    def put(self, address, *words):
        self.uc.mem_write(address, struct.pack(f'<{len(words)}I', *(w & 0xffffffff for w in words)))

    def run(self, address, *args):
        result = self.call(address, *args)
        if self.bytes() != self.code:
            raise RuntimeError('original code changed')
        return result

    def child(self, index):
        return CHILDREN + index * 0x400

    def build(self, state):
        """The bar before its first reset; state is the C init (dict of fields)."""
        self.heap = 0x20000000
        self.uc.mem_write(BAR, bytes(0x6000))
        self.put(FLOAT_GUARD, 1)
        self.put(FLOAT_KEY, 0x12345678, 0)
        self.put(INT_KEY, 0x2c9d5a10, 0)
        self.put(INT_KEY + 8, 1)
        self.put(LIFEBAR_MIN, bits(0.01))
        self.put(FACTOR, 1)
        self.run(SET_INT, FIGHTER + 0x1b0, 0)
        self.run(SET_INT, FIGHTER + 0x1b8, 0)
        self.health(state['target'])
        # 4a157a4c: vmul.f32 of the angle by the float 0.017453292, then tanf.
        self.tangent = self.run(TANF, bits(f32(bits(ANGLE * f32(bits(0.017453292))))))
        self.put(BAR, BAR_VTABLE)
        self.put(BAR + 0x128, 1)
        for i in range(2):
            child = self.child(i)
            self.put(child, SPRITE_VTABLE)
            self.put(child + 0x1c, bits(1.0), bits(1.0))          # scale X, Y
            self.put(child + 0x48, bits(1.0), bits(HEIGHT))       # frame size
            self.uc.mem_write(child + 0xdc, b'\x01')
            self.put(RECORDS + i * 0x24, child)
            self.put(VECTOR + i * 4, RECORDS + i * 0x24)
        self.put(BAR + 0x138, VECTOR, VECTOR + 8, VECTOR + 8)
        self.put(BAR + 0x48, bits(state['width']))
        self.put(BAR + 0x160, bits(state['length']), bits(0.0), bits(ANGLE), self.tangent)
        self.put(BAR + 0x170, FIGHTER)
        for i in range(2):                                         # 4a157468 -> 4a1572cc
            self.run(PLACE, BAR, self.child(i))
        self.run(OFFSET, BAR, bits(state['offset']))
        self.put(BAR + 0x178, bits(state['delay']))
        self.put(BAR + 0x180, bits(state['per_bar']), bits(state['target']), bits(state['shown']),
                 state['frames'], bits(state['trail_target']), bits(state['trail_shown']),
                 state['trail_frames'])

    def health(self, value):
        self.run(SET_FLOAT, FIGHTER + 0x1a8, bits(value))

    def reset(self, value):
        self.run(RESET_MAIN, BAR, bits(value), 0)
        self.run(RESET_TRAIL, BAR, bits(value), 0)

    def update(self, value, factor, frozen):
        self.health(value)
        self.put(FACTOR, factor)
        self.uc.mem_write(BAR + 0x17c, bytes([frozen]))
        self.run(UPDATE, BAR)

    def state(self):
        """Words in the order of Sf2FightBar (pads included)."""
        r = self.read32
        words = [r(BAR + 0x144), r(BAR + 0x48), r(BAR + 0x160), r(BAR + 0x164), r(BAR + 0x178),
                 self.uc.mem_read(BAR + 0x17c, 1)[0]]
        words += [r(BAR + k) for k in range(0x180, 0x19c, 4)]
        for i in range(2):
            c = self.child(i)
            words += [r(c + 0x1c), r(c + 0x28), self.uc.mem_read(c + 0xdc, 1)[0]]
        return words

    def child_extra(self, index):
        """Position Y, skew X and anchor in points, untouched by the C state."""
        c = self.child(index)
        return [self.read32(c + k) for k in (0x2c, 0x30, 0x34, 0x38, 0x3c, 0x20)]

    def transform(self, index):
        self.uc.mem_write(OUT, bytes(24))
        self.run(TRANSFORM, OUT, self.child(index))
        return [f32(w) for w in struct.unpack('<6I', self.uc.mem_read(OUT, 24))]
