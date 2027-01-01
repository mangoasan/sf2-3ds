"""Unchanged Fight notification-12 member, HUD routing and indicator ARM bodies.

Subject constructor/attach/dedup/detach/notify and ARM EABI member invocation
execute genuinely. Only allocator services are adapted by OriginalLoader.
Fight/HUD/indicator fields and the registered member list are explicit fixtures;
no Fight/Cocos2d constructor, model producer, GUI or generic C observer registry
is claimed. There are no expression/getter/notification/renderer stubs.
"""
import struct
from unicorn import UC_HOOK_CODE, UC_HOOK_MEM_WRITE
from unicorn.arm_const import UC_ARM_REG_R0
from sf2_recovery import OriginalLoader, INPUT

BOUNDARIES = {
    0x4a2024c4: 'subject_ctor', 0x4a2025c4: 'attach', 0x4a202508: 'detach',
    0x4a202560: 'notify', 0x4a202330: 'member_invoke',
    0x4a4076ac: 'fight_listener', 0x4a419bb4: 'hud_getter',
    0x4a418080: 'button_router', 0x4a1643c8: 'indicator_update',
}
HUD_OFFSETS = (0x12c, 0x128, 0x130, 0x134, 0x138)


class OriginalFightCooldown(OriginalLoader):
    SUBJECT = 0x10010000
    MESSAGE = 0x10012000
    MEMBER = 0x10012100
    INDICATORS = 0x10100000
    INDICATOR_SIZE = 0x400
    FIELD_OFFSETS = (0x1b8, 0x1d4, 0x1d0)

    def __init__(self):
        super().__init__(INPUT / 'ShadowFight2.elf')
        self.counts = {name: 0 for name in BOUNDARIES.values()}
        self.writes = []
        self.members = []
        self.recording = False
        self.entered = []
        for address in BOUNDARIES:
            self.uc.hook_add(UC_HOOK_CODE, self.observe, begin=address, end=address)
        self.call(0x4a2024c4, self.SUBJECT)
        self.fights = [0x10020000, 0x10030000]
        for listener, fight in enumerate(self.fights):
            container = fight + 0x1000
            self.put(fight + 0x13c, container)
            for slot, offset in enumerate(HUD_OFFSETS):
                self.put(container + 0x2e8 + offset, self.pointer(listener * 5 + slot))
        # Strictly bounded to the ten indicator objects, never a global hook.
        self.uc.hook_add(UC_HOOK_MEM_WRITE, self.observe_write,
            begin=self.INDICATORS, end=self.INDICATORS + 10 * self.INDICATOR_SIZE - 1)

    def put(self, address, value):
        self.uc.mem_write(address, struct.pack('<I', value & 0xffffffff))

    def pointer(self, row):
        return self.INDICATORS + row * self.INDICATOR_SIZE

    def observe(self, uc, address, size, context):
        self.counts[BOUNDARIES[address]] += 1
        if self.recording and address == 0x4a4076ac:
            fight = self.reg32_read(UC_ARM_REG_R0)
            if fight not in self.fights:
                raise RuntimeError(f'Wrong ARM EABI this-adjustment: {fight:#x}')
            self.entered.append(self.fights.index(fight))

    def observe_write(self, uc, access, address, size, value, context):
        if not self.recording:
            return
        row, offset = divmod(address - self.INDICATORS, self.INDICATOR_SIZE)
        if offset not in (0x1d4, 0x1d0) or size != 4:
            raise RuntimeError(f'Unexpected indicator write {address:#x}/{size}')
        self.writes.append([row, 'rate' if offset == 0x1d4 else 'target', value])

    def attach(self, listener):
        self.uc.mem_write(self.MEMBER, struct.pack('<3I',
            self.fights[listener] + 0x114, 0x4a4076ac, 0xfffffdd8))
        self.call(0x4a2025c4, self.SUBJECT, 12, self.MEMBER)
        if listener not in self.members:
            self.members.append(listener)

    def detach(self, listener):
        self.uc.mem_write(self.MEMBER, struct.pack('<3I',
            self.fights[listener] + 0x114, 0x4a4076ac, 0xfffffdd8))
        self.call(0x4a202508, self.SUBJECT, 12, self.MEMBER)
        if listener in self.members:
            self.members.remove(listener)

    def reset(self, rows):
        self.initial = []
        for row, values in enumerate(rows):
            raw = bytearray(b'\xa5' * self.INDICATOR_SIZE)
            for offset, value in zip(self.FIELD_OFFSETS, values):
                struct.pack_into('<I', raw, offset, value)
            self.uc.mem_write(self.pointer(row), bytes(raw))
            self.initial.append(raw)

    def run(self, message, direct=None, channel=12):
        self.writes = []
        self.entered = []
        raw = struct.pack('<4I', *message)
        self.uc.mem_write(self.MESSAGE, raw)
        self.recording = True
        try:
            if direct is None:
                self.call(0x4a202560, self.SUBJECT, channel, self.MESSAGE)
            else:
                self.call(0x4a4076ac, self.fights[direct], self.MESSAGE)
        finally:
            self.recording = False
        if bytes(self.uc.mem_read(self.MESSAGE, 16)) != raw:
            raise RuntimeError('Notification payload changed')
        rows = []
        for row in range(10):
            raw = bytearray(self.uc.mem_read(self.pointer(row), self.INDICATOR_SIZE))
            rows.append([struct.unpack_from('<I', raw, offset)[0] for offset in self.FIELD_OFFSETS])
            for offset in (0x1d4, 0x1d0):
                raw[offset:offset+4] = self.initial[row][offset:offset+4]
            if raw != self.initial[row]:
                raise RuntimeError('Original indicator canary/current changed')
        return rows, self.writes, self.entered
