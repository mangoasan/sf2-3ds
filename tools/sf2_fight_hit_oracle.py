"""Genuine ARM oracle for the consequences of a hit.

Everything of sf2_fight_enemy_oracle with the cut at 0x4a499d68 removed, so
these run unchanged and whole inside the Fight update:
  0x4a499d68 / 0x4a499740   record of the hit, block, critical hit, damage
                            0x4a4984f8, shock 0x4a498000, combo, trackers
  0x4a40fab0                HP, magic charge, HitEffect request, events 6 and 7
  0x4a4950d4, 0x4a4a0bd0    the start of a fall and the push of a falling body
  0x4a45aeb8                a Hit inside the Conditions of a Move or Trigger
and before the fights
  0x4a6c5a74                static objects of the settings module
  0x4a6a8028                the whole internalSettings.xml

Adapters: library services only (guards 0x4a79343c/0x4a793744, atexit,
realloc, free variants, ios_base::Init); the sections of internalSettings that
configure the device (Log, Internet, SocialSettings, FrameRate of the
display, QualityOptions) are skipped; s3eTimerGetUTC returns self.clock.

Boundaries: 0x4a40a31c (a HitEffect is shown) records its arguments and
returns; 0x4a41d4f4 / 0x4a41c034 (the on-screen controls of the announcement
of a critical or head hit) answer that there are none.

Fixtures: ModelInfo fields a fight reads (attributes through the original
setter 0x4a252938, align rules, health through 0x4a27ca8c), the weapon Fists
as the whole item catalogue, a battle of type 1, no statistics, no rules, no
Account options.
"""
import struct
import xml.etree.ElementTree as ET

from unicorn import UC_HOOK_CODE
from unicorn.arm_const import (UC_ARM_REG_LR, UC_ARM_REG_PC, UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3,
                               UC_ARM_REG_SP)

from sf2_fight_enemy_oracle import OriginalFightEnemy
from sf2_recovery import INPUT

SETTINGS = INPUT / 'unpacked/files/assets/internalSettings.xml'
XML_AREA, GAME_AREA = 0x6a000000, 0x6c000000
GAME, ACCOUNT, ITEM, CATALOGUE, SINGLETON = (GAME_AREA + k for k in (0x2000, 0x3000, 0x4000, 0x5000, 0))
HIT, HIT_RECORD, FIGHT_HIT, EFFECT = 0x4a499d68, 0x4a499740, 0x4a40fab0, 0x4a40a31c
SETTINGS_LOADER, SETTINGS_STATICS = 0x4a6a8028, 0x4a6c5a74
SKIPPED_SECTIONS = {'Log': 0x4a6b0ec0, 'Internet': 0x4a681b00, 'SocialSettings': 0x4a68376c, 'FrameRate': 0x4a1c7328,
                    'QualityOptions': 0x4a6a7880}
KEPT = ((0x4a90cddc, 0x60), (0x4a90cca0, 0x14), (0x4a90c1a0, 12))      # load_settings() clears them
HIT_BOUNDARIES = dict(
    hit=HIT, record=HIT_RECORD, hit_name=0x4a4708b0, source_frame=0x4a494bc0, combo_active=0x4a48a650, combo_add=0x4a48a5fc,
    combo_tick=0x4a48a58c, chance=0x4a494e44, roll=0x4a6ad6c4, damage=0x4a4984f8, block_factor=0x4a498234,
    critical_factor=0x4a4982ec, rating=0x4a6b7258, difference=0x4a6b6a5c, power=0x4a79ec00, health=0x4a6d540c, shock=0x4a498000,
    clock=0x4a20f120, unit=0x4a20ee98, fight_hit=FIGHT_HIT, effect_request=0x4a497348, drop_interval=0x4a44e518,
    change_health=0x4a6d541c, lifesteal=0x4a40a34c, charge=0x4a4983a4, pain=0x4a6b0a50, dealt=0x4a6b0b48, magic=0x4a496e1c,
    tracker_damage=0x4a4a04a4, tracker_hits=0x4a4a09d4, nested_hit=0x4a45aeb8, nested_match=0x4a467aa4, fall=0x4a4950d4,
    loosen=0x4a49d830, push=0x4a4a0bd0, reset_animation=0x4a44eeac, effect=0x4a496444, perk_events=0x4a700814,
    settings=SETTINGS_LOADER,
)
HIT_RANGES = (
    (0x4a499740, 0x4a499e34), (0x4a40fab0, 0x4a410030), (0x4a4984f8, 0x4a498ae0), (0x4a498000, 0x4a4984f8), (0x4a494e44, 0x4a494e98),
    (0x4a48a54c, 0x4a48a660), (0x4a4a04a4, 0x4a4a0598), (0x4a4a09d4, 0x4a4a09f8), (0x4a4a0bd0, 0x4a4a0dc8), (0x4a4950d4, 0x4a495138),
    (0x4a44eeac, 0x4a44ef48), (0x4a45aeb8, 0x4a45aee0), (0x4a467aa4, 0x4a467cc0), (0x4a496e1c, 0x4a496f28), (0x4a6ad6c4, 0x4a6ad6f0),
    (0x4a20ee98, 0x4a20ef08), (0x4a20f090, 0x4a20f148), (0x4a7a1338, 0x4a7a1a00), (0x4a6b7258, 0x4a6b72a0), (0x4a6b6a5c, 0x4a6b7258),
)
f32 = lambda word: struct.unpack('<f', struct.pack('<I', word))[0]
bits = lambda value: struct.unpack('<I', struct.pack('<f', value))[0]


class OriginalFightHit(OriginalFightEnemy):
    def __init__(self):
        self.effects, self.clock, self.maps, self.kept, self.strong = [], 0, {}, None, 0
        super().__init__()
        self.hit_hits = dict.fromkeys(HIT_BOUNDARIES, 0)
        for name, address in HIT_BOUNDARIES.items():
            self.uc.hook_add(UC_HOOK_CODE, self._count_hit, user_data=name, begin=address, end=address)
        hook = lambda address, body: self.uc.hook_add(UC_HOOK_CODE, lambda uc, a, s, _: body(uc), begin=address, end=address)
        hook(EFFECT, self._effect)
        for address in (0x4a41d4f4, 0x4a41c034, 0x4a791698):
            hook(address, lambda uc: self._return(uc, 0))
        for address in (0x4a775590, 0x4a771bb0, *SKIPPED_SECTIONS.values()):
            hook(address, self._return)
        hook(0x4a79343c, lambda uc: self._return(uc, uc.mem_read(uc.reg_read(UC_ARM_REG_R0), 1)[0] & 1 ^ 1))
        hook(0x4a793744, self._release)
        hook(0x4a78c88c, self._realloc)
        for address in (0x4a78ac90, 0x4a78f404):
            self.uc.hook_add(UC_HOOK_CODE, self.free, begin=address, end=address)
        hook(0x4a000560, self._utc)
        self.hit_code = self.hit_bytes()

    def hit_bytes(self):
        return b''.join(bytes(self.uc.mem_read(a, b - a)) for a, b in HIT_RANGES)

    def _count_hit(self, uc, address, size, name):
        self.hit_hits[name] += 1

    # ------------------------------------------------------------ adapters
    def _return(self, uc, value=None):
        if value is not None:
            uc.reg_write(UC_ARM_REG_R0, value)
        uc.reg_write(UC_ARM_REG_PC, uc.reg_read(UC_ARM_REG_LR))

    def _release(self, uc):
        uc.mem_write(uc.reg_read(UC_ARM_REG_R0), b'\1')
        self._return(uc)

    def _realloc(self, uc):
        old, size = uc.reg_read(UC_ARM_REG_R0), uc.reg_read(UC_ARM_REG_R1)
        data = bytes(uc.mem_read(old, size)) if old else b''
        uc.reg_write(UC_ARM_REG_R0, size)
        self.allocate(uc, 0, 0, None)
        if data:
            uc.mem_write(uc.reg_read(UC_ARM_REG_R0), data)

    def _utc(self, uc):
        uc.reg_write(UC_ARM_REG_R1, 0x18c)
        self._return(uc, self.clock)

    def _effect(self, uc):
        at = [uc.reg_read(r) for r in (UC_ARM_REG_R1, UC_ARM_REG_R2)]
        name, scale = struct.unpack('<2I', uc.mem_read(uc.reg_read(UC_ARM_REG_SP), 8))
        self.effects.append((b''.join(bytes(uc.mem_read(p, 12)) for p in at), uc.reg_read(UC_ARM_REG_R3), self.text(name), scale))
        self._return(uc)

    def _hit_body(self, uc, address, size, _):
        last = self.touches[-1]
        if (uc.reg_read(UC_ARM_REG_R0), uc.reg_read(UC_ARM_REG_R1), uc.reg_read(UC_ARM_REG_R2)) != (
                last['attacker'], last['target'], last['attack']) or last['ignored']:
            raise RuntimeError('0x4a499d68 without its touch')
        last['hit'] = True

    def error(self, uc, address, size, context):
        """0x4a498750 only logs a damage outside 0..100000 and returns it."""
        if address == 0x4a1d5570 and uc.reg_read(UC_ARM_REG_LR) == 0x4a498754:
            self.strong += 1
            self._return(uc)
            return
        super().error(uc, address, size, context)

    def _stop_guard(self, uc, address, size, _):
        """0x4a470930: an Attack without a Hit window (throws) has the static empty name."""

    def _refused(self, uc, address, size, name):
        if name != 'HitEffect':             # its body runs up to 0x4a40a31c
            super()._refused(uc, address, size, name)

    def begin_frame(self):
        super().begin_frame()
        self.effects = []

    def fight_frame(self):
        if self.hit_bytes() != self.hit_code:
            raise RuntimeError('original code modified')
        super().fight_frame()

    # ------------------------------------------------------------ settings
    def persistent(self, calls):
        """Runs calls() with allocations that survive the worlds."""
        self.arena = self.run_arena
        try:
            return calls()
        finally:
            self.run_arena, self.arena = self.arena, None

    def load_hit_settings(self):
        """internalSettings.xml through 0x4a6a8028, after the static objects."""
        uc = self.uc
        uc.mem_map(XML_AREA, 0x40000)
        uc.mem_map(GAME_AREA, 0x10000)
        self.put32(0x4a907af4, SINGLETON)
        self.put32(0x4a8fbd9c, GAME)
        self.put32(GAME + 0xb1c, ACCOUNT)
        self.put32(0x4a909af4, 1)
        for guard in (0x4a90cddc, 0x4a90cca0):
            self.put32(guard, 0)
        uc.mem_write(0x4a90d1d0, bytes(12))
        data = ET.tostring(ET.fromstring(SETTINGS.read_bytes()), encoding='utf-8')
        uc.mem_write(XML_AREA, data + b'\0')
        self.call(0x4a239ad8, self.DOC)
        self.call(0x4a23a0cc, self.RESULT, self.DOC, XML_AREA, len(data), 0x74, 0)
        if self.read32(self.RESULT):
            raise RuntimeError('internalSettings.xml failed')

        def run():
            self.call(0x4a00425c, 0x4a90d1fc)
            self.call(0x4a00425c, ACCOUNT + 0x26c)
            self.call(SETTINGS_STATICS)
            uc.mem_write(self.NAME, b'Settings\0')
            self.put32(self.HOLDER, self.call(0x4a2387a4, self.DOC, self.NAME))
            self.call(SETTINGS_LOADER, self.HOLDER)
        self.persistent(run)
        self.kept = [(a, bytes(uc.mem_read(a, n))) for a, n in KEPT]
        weapon = self.text(0x4a90ce0c)
        uc.mem_write(ITEM, bytes(0x100))
        uc.mem_write(ITEM + 0x80, weapon + b'\0')
        uc.mem_write(ITEM + 0x4c, struct.pack('<3I', ITEM + 0x80, ITEM + 0x80 + len(weapon), ITEM + 0x81 + len(weapon)))
        self.put32(CATALOGUE, ITEM)
        uc.mem_write(GAME + 0x1c4, struct.pack('<3I', CATALOGUE, CATALOGUE + 4, CATALOGUE + 4))
        return self.read_hit_settings()

    def read_hit_settings(self):
        """The settings in the order of the SFHT file."""
        number = lambda a: f32(self.read32(a))
        pair = lambda a: (self.text(a), self.read32(a + 12))
        vector = lambda a, n: range(self.read32(a), self.read32(a + 4), n)
        formulas = []
        for p in self.words(0x4a90cc94):
            formulas.append((self.text(p), self.read32(p + 0xc), self.read32(p + 0x10), self.read32(p + 0x14), self.text(p + 0x18)))
        return dict(
            coefficients=[(self.text(0x4a90cd14), self.read32(0x4a90cc10)), pair(0x4a90cccc), pair(0x4a90cce0),
                          (self.text(0x4a90cd70), self.read32(0x4a90cd6c)), pair(0x4a90ccb8),
                          (self.text(0x4a90cdec), self.read32(0x4a90cde8)), (self.text(0x4a90cdfc), self.read32(0x4a90cdf8))],
            shock_threshold=number(0x4a90cde0), frame_reduction=number(0x4a90cde4), loosening_delay=self.read32(0x4a90ce08),
            damage_factor_max=self.read32(0x4a8f4170), block_defense=self.text(0x4a90cd24), default_defense=self.text(0x4a90ccf4),
            combo=(self.read32(0x4a90cb04), self.read32(0x4a90cb00)), counter_punches=self.read32(0x4a90caf4),
            doubling_range=self.read32(0x4a90c9c8), shock_weapon=self.text(0x4a90ce0c),
            targets=[pair(p) for p in vector(0x4a90cee4, 16)], formulas=formulas,
            charges=[(*pair(p), self.text(p + 16)) for p in vector(self.read32(0x4a8efea0), 28)])

    # ------------------------------------------------------------ fighters
    def attributes(self, values):
        """One attribute container per set of values, filled by 0x4a252938."""
        key = tuple(values)
        if key not in self.maps:
            def run():
                at = self.call(0x4a78f3e8, 0x20)
                self.call(0x4a2522e4, at)
                for name, value in values:
                    text, word = self.call(0x4a78f3e8, 16), self.call(0x4a78f3e8, 64)
                    self.call(0x4a00425c, text)
                    self.uc.mem_write(word, name + b'\0')
                    self.call(0x4a03fc48, text, word)
                    self.uc.mem_write(word, struct.pack('<i', value))
                    self.call(0x4a252938, at, text, word, 0)
                return at
            self.maps[key] = self.persistent(run)
        return bytes(self.uc.mem_read(self.maps[key], 16))

    def empty_map(self, at):
        node = self.fixture(bytes(0x20))
        self.uc.mem_write(node, struct.pack('<4I', 0, 0, node, node))
        self.uc.mem_write(at, struct.pack('<2I', node, 0))

    def arm_fight(self):
        """Fight fields of 0x4a40fab0: battle type 1, no statistics, no rules."""
        uc, fight = self.uc, self.fight
        for address, data in self.kept:
            uc.mem_write(address, data)
        battle, statistics, inner = (self.fixture(bytes(0x200)) for _ in range(3))
        self.put32(battle + 0x140, 1)
        self.put32(statistics + 300, inner)
        self.put32(fight + 0x22c, battle)
        self.put32(fight + 0x138, statistics)
        self.put32(fight + 0x1bc, 0)
        uc.mem_write(fight + 0x284, b'\0')
        uc.mem_write(fight + 0x82d, b'\0\0\0')
        self.empty_map(fight + 0x758 + 0x1c)
        self.in_cycle_arena(0x4a2024c4, fight + 0x28c + 0x114)
        self.put32(0x4a8f3f20, self.read32(0x4a8f3f20) & 0xffff00ff)

    def arm_fighter(self, i, attributes, rules, health=1.0):
        """The fields 0x4a49b8d8 and the ModelInfo give a hit."""
        uc, obj, info = self.uc, self.obj(i), self.obj(i) + 0x1000
        uc.mem_write(obj + 0x158, bytes(0x94 - 0xc))
        for offset in (0x158, 0x1ac):
            self.in_cycle_arena(0x4a00425c, obj + offset)
        self.empty_map(obj + 0x6fc)
        for offset, value in ((0x678, 1.0), (0x6ac, 1.0), (0x764, 1.0), (0x768, 1.0), (0x76c, 1.0), (0x770, 1.0), (0x774, 0.0)):
            self.put32(obj + offset, bits(value))
        for offset in (0x1f8, 0x215, 0x234, 0x68c, 0x6b4, 0x6b8, 0x6bc, 0x6c0, 0x6c4, 0x6c8, 0x6cc, 0x6d0, 0x6ec, 0x6f0):
            uc.mem_write(obj + offset, bytes(4 if offset != 0x215 else 2))
        uc.mem_write(obj + 0x638 + 0x1c, bytes(8))
        uc.mem_write(info + 0x1d8, self.attributes(attributes))
        table = self.fixture(b''.join(struct.pack('<2IiI', *r) for r in rules)) if rules else 0
        uc.mem_write(info + 0x30, struct.pack('<3I', *[table + n * 16 * bool(table) for n in (0, len(rules), len(rules))]))
        uc.mem_write(info + 0x106, b'\0\1')
        uc.mem_write(info + 0x10a, b'\1')
        self.put32(info + 0xd8, ITEM)
        self.put32(info + 0xfc, bits(1.0))
        self.set_health(i, health)

    def set_health(self, i, value):
        self.in_cycle_arena(0x4a27ca8c, self.obj(i) + 0x1000 + 0x1a8, bits(value))

    def health(self, i):
        return self.in_cycle_arena(0x4a27cd54, self.obj(i) + 0x1000 + 0x1a8)

    def live_state(self, i):
        """The combo timer is compared by hit_state."""
        return dict(super().live_state(i), combo=bytes(0x11))

    def hit_state(self, i):
        """Every field a hit changes outside the cycle; edges and Moves are guest addresses."""
        obj = self.obj(i)
        raw = bytes(self.uc.mem_read(obj + 0x14c, 0x94))
        word = lambda offset: struct.unpack_from('<I', raw, offset - 0x14c)[0]
        row = None
        if word(0x1cc):
            row = dict(point=raw[0x24:0x30], nearest=raw[0x30:0x3c], impulse=raw[0x3c:0x48], target_edge=word(0x194),
                       attacking_edge=word(0x198), move=word(0x19c), base=word(0x1a0), damage=word(0x1a4), total=word(0x1a8),
                       defense=self.text(obj + 0x1ac), name=self.text(obj + 0x158), from_player=word(0x1b8), combo=word(0x1dc),
                       flags=raw[0x1c0 - 0x14c:0x1c7 - 0x14c])
        info = obj + 0x1000
        byte = lambda address: self.uc.mem_read(address, 1)[0]
        effect = bytes(self.uc.mem_read(obj + 0x6b4, 0x1c)) + struct.pack('<I', byte(obj + 0x6d0))
        combo = struct.unpack('<4IB', self.uc.mem_read(obj + 0x698, 0x11))
        return dict(
            record=row, effect=effect, combo=combo, received=self.read32(obj + 0x234), combo_received=self.read32(obj + 0x68c),
            landed=self.read32(obj + 0x638 + 0x1c), criticals=self.read32(obj + 0x638 + 0x20), magic=self.read32(obj + 0x6ec),
            charged=self.read32(obj + 0x6f0), health=self.health(i), words=bytes(self.uc.mem_read(info + 0x1a8, 8)),
            combo_time=self.read32(obj + 0x1f8), loosening=byte(obj + 0x660), shocked=byte(obj + 0x661), dead=byte(info + 0x106),
            untouched=byte(info + 0x107), unhurt=byte(info + 0x10a), critical=byte(obj + 0x215), shock=byte(obj + 0x216),
            physics_names=self.texts(obj + 0x3028))
