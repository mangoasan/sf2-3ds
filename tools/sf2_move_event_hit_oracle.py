"""Genuine Hit/Strike matcher, including RTTI and frame/Attack-part getters.

Real constructors create IntervalAnimation (even type 4) and Attack. Only
the live part vector and the two models' current fields are typed fixtures.
No returned values or predicates are supplied. Missing-part calls stop at
the uninitialized-static guard entry; no replacement return is injected.
"""
import struct

from unicorn import UC_HOOK_CODE

from sf2_move_event_oracle import OriginalMoveEvents, REGION, EVENT

HIT_BOUNDARIES = {
    'event_matcher': 0x4a488368, 'hit_matcher': 0x4a48449c, 'dynamic_cast': 0x4a791850,
    'attack_ctor': 0x4a47042c, 'interval_ctor': 0x4a47005c, 'model_frame': 0x4a494bc0,
    'physics_active': 0x4a49f934, 'physics_frame': 0x4a49f91c, 'animation_move': 0x4a44efd8,
    'attack_part': 0x4a4708b0, 'memcmp': 0x4a7a8dc0,
}
SOURCE, TARGET, VISUAL, ANIMATION = [REGION + n for n in (0x4000, 0x5000, 0x6000, 0x6100)]
ATTACK, BASE, PARTS, VECTOR, NAMES = [REGION + n for n in (0x7000, 0x7200, 0x8000, 0x8800, 0x9000)]


class OriginalMoveEventHit(OriginalMoveEvents):
    def __init__(self):
        super().__init__()
        self.hit_counts = dict.fromkeys(HIT_BOUNDARIES, 0)
        for name, address in HIT_BOUNDARIES.items():
            self.uc.hook_add(UC_HOOK_CODE, self._count_hit, user_data=name, begin=address, end=address)
        self.call(0x4a47042c, ATTACK)
        self.call(0x4a47005c, BASE, 4)  # same +0x18 type, different RTTI
        self.hit_code = self._hit_code()
        self.guard_reached = False
        self.uc.hook_add(UC_HOOK_CODE, self._stop_guard, begin=0x4a470930, end=0x4a470930)

    def _count_hit(self, uc, address, size, name):
        self.hit_counts[name] += 1

    def _stop_guard(self, uc, address, size, data):
        self.guard_reached = True
        uc.emu_stop()

    def _hit_code(self):
        ranges = ((0x4a48449c, 0x4a484604), (0x4a494bc0, 0x4a494c18),
                  (0x4a4708b0, 0x4a4709ec), (0x4a49f91c, 0x4a49f93c),
                  (0x4a44efd8, 0x4a44efe0))
        return b''.join(bytes(self.uc.mem_read(lo, hi-lo)) for lo, hi in ranges)

    def match_hit(self, spec, event_type, h):
        self.uc.mem_write(SOURCE, b'\x5a' * 0x700)
        self.uc.mem_write(TARGET, b'\x5a' * 0x700)
        self.uc.mem_write(SOURCE + 0x215, bytes([h['critical'], h['shock']]))
        self.uc.mem_write(TARGET + 0x628, struct.pack('<I', VISUAL))
        self.uc.mem_write(TARGET + 0x630, struct.pack('<I', ANIMATION))
        self.uc.mem_write(VISUAL, b'\x5a' * 0x100)
        self.uc.mem_write(VISUAL + 0x24, bytes([h['physics_active']]))
        self.uc.mem_write(VISUAL + 0x34, struct.pack('<i', h['physics_frame']))
        self.uc.mem_write(ANIMATION, b'\x5a' * 0x100)
        self.uc.mem_write(ANIMATION + 0x20, struct.pack('<I', h['animation_move']))
        self.uc.mem_write(ANIMATION + 0x60, struct.pack('<i', h['animation_start']))
        self.uc.mem_write(ANIMATION + 0x6c, struct.pack('<I', h['animation_counter']))
        self.uc.mem_write(PARTS, b'\x5a' * 0x2000)
        pointers, cursor = [], NAMES
        for i, (name, first, last) in enumerate(h['parts']):
            p = PARTS + i * 0x20
            pointers.append(p)
            self.uc.mem_write(cursor, name + b'\0')
            self.uc.mem_write(p, struct.pack('<3I2i', cursor, cursor+len(name), cursor+len(name)+1, first, last))
            cursor += len(name) + 1
        self.uc.mem_write(VECTOR, struct.pack(f'<{len(pointers)+1}I', *pointers, 0))
        self.uc.mem_write(ATTACK + 0x6c, struct.pack('<3I', VECTOR, VECTOR+4*len(pointers), VECTOR+4*len(pointers)))
        payload = {0: 0, 1: BASE, 2: ATTACK}[h['class_kind']]
        self.uc.mem_write(EVENT, struct.pack('<5I', SOURCE, TARGET, payload, 0x5a5a5a5a, event_type))
        extra = ((spec['address'], 0x40), (EVENT, 0x20), (SOURCE, 0x3200), (PARTS, 0x2000))
        guard = self._guard(extra)
        if self._hit_code() != self.hit_code or self._event_code() != self.event_code:
            raise RuntimeError('original code modified')
        self.guard_reached = False
        try:
            value = self._run(0x4a488368, 0x5a5a5a58, spec['address'], 0x5a5a5a5c, EVENT)
        except RuntimeError:
            if not self.guard_reached:
                raise
            value = None
        if self._guard(extra) != guard:
            raise RuntimeError('hit matcher modified borrowed state')
        return None if self.guard_reached else value
