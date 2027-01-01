"""Genuine kind-8 AddMagicCharge parser, 4a496d3c/4a496e1c runtime and Fight listener.

Game/libc bodies execute unchanged ARM. Hooks observe parser defaults, embedded
Value interpreter runs, magic charge/bullet writes, Wrong magic count diagnostics,
notification 12 payloads and real 4a4076ac Magic indicator writes; none supplies answers.
"""
import struct
from unicorn import UC_HOOK_CODE, UC_HOOK_MEM_WRITE
from unicorn.arm_const import UC_ARM_REG_LR, UC_ARM_REG_PC, UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2
from sf2_sethit_oracle import OriginalSetHit

MAGIC_INDICATOR_OFF = 0x134


class OriginalAddMagicCharge(OriginalSetHit):
    def error(self, uc, address, size, context):
        lr = uc.reg_read(UC_ARM_REG_LR)
        if address == 0x4a1d5570 and lr == 0x4a496e7c:
            # 4a496e78: diagnostic log("Wrong magic count %d", r1) when (uint32)(count+1) > 1.
            self.magic_diagnostics.append([address, lr, uc.reg_read(UC_ARM_REG_R1)])
            uc.reg_write(UC_ARM_REG_PC, lr)
            return
        return super().error(uc, address, size, context)

    def trace_program_runs(self):
        self.program_runs = []
        programs = {}
        for index, p in enumerate(self.actions):
            base = self.read32(p + 24)
            kind = self.read32(p + 16)
            if base:
                programs[base] = [index, 'Frames']
            if kind == 8:
                programs[p + 0x44] = [index, 'Value']
            if kind == 9:
                damage = self.read32(p + 0x54)
                if damage:
                    programs[damage] = [index, 'Damage']
            if kind == 10:
                programs[p + 0x50] = [index, 'SetFrames']
            if kind in (17, 18):
                programs[p + 0x44] = [index, 'Value']
            if kind == 18:
                programs[p + 0xf8] = [index, 'MinValue']
                programs[p + 0x1ac] = [index, 'MaxValue']

        def observe(uc, pc, size, context):
            role = programs.get(uc.reg_read(UC_ARM_REG_R0))
            if role is not None:
                self.program_runs.append(role)

        return self.uc.hook_add(UC_HOOK_CODE, observe, begin=0x4a20e7dc, end=0x4a20e7dc)

    def build_actions(self, *args, **kwargs):
        defaults = []

        def observe(uc, pc, size, context):
            p = uc.reg_read(UC_ARM_REG_R0)
            defaults.append([
                self.read32(p + 0x10),
                self.uc.mem_read(p + 0x34, 1)[0],
                self.read32(p + 0x18),
                self.read32(p + 0x44),
            ])

        hook = self.uc.hook_add(UC_HOOK_CODE, observe, begin=0x4a6e8e44, end=0x4a6e8e44)
        try:
            rows = super().build_actions(*args, **kwargs)
        finally:
            self.uc.hook_del(hook)
        for row, p in zip(rows, self.actions[-len(rows):] if rows else []):
            if row['kind'] == 8:
                if self.read32(p) != 0x4a8edd20 or self.read32(self.read32(p) + 8) != 0x4a6e8e44:
                    raise RuntimeError('Kind 8 vtable/parser changed')
                if self.uc.mem_read(p + 0x34, 1)[0] != 0:
                    raise RuntimeError('Kind 8 retained byte changed')
                row['attributes'] = [['Value', self.program_sources[p + 0x44]]]
        count = sum(row['kind'] == 8 for row in rows)
        if len(defaults) != count:
            raise RuntimeError(f'Kind 8 parser entry count mismatch: {len(defaults)} != {count}')
        for d in defaults:
            if d[:3] != [0, 0, 0] or d[3] == 0:
                raise RuntimeError(f'Kind 8 pre-parser defaults changed: {d}')
        return rows

    def setup_magic(self, actors, indicators, listeners, reuse_cooldown=False):
        """Bind actor +0x620/+0x6ec/+0x6f0 and real Fight 4a4076ac Magic indicators (+0x134)."""
        self.magic_diagnostics = []
        self.magic_addresses = {}
        self.magic_indicator_pointers = []
        self.magic_listeners = []
        for actor, (parent, charge, bullet) in enumerate(actors):
            p = 0x10040000 + 0x1000 * actor
            if not reuse_cooldown:
                self.call(0x4a2024c4, p)
            self.put(p + 0x620, 0 if parent == 0xffffffff else 0x10040000 + 0x1000 * parent)
            self.put(p + 0x6ec, charge & 0xffffffff)
            self.put(p + 0x6f0, bullet & 0xffffffff)
            self.magic_addresses[p + 0x6ec] = ['actor', actor, 'charge']
            self.magic_addresses[p + 0x6f0] = ['actor', actor, 'magic_bullet']
        for listener, row in enumerate(indicators):
            base = 0x10300000 + 0x10000 * listener
            if not reuse_cooldown:
                self.uc.mem_write(base, bytes(0x5000))
                self.put(base + 0x13c, base + 0x1000)
            pointer = base + 0x3000  # 5th slot after 4 cooldown indicators (0x2000..0x2c00)
            self.put(base + 0x1000 + 0x2e8 + MAGIC_INDICATOR_OFF, pointer)
            for off, key, value in zip((0x1b8, 0x1d4, 0x1d0), ('current', 'rate', 'target'), row):
                self.put(pointer + off, value & 0xffffffff)
                self.magic_addresses[pointer + off] = ['indicator', listener, key]
            self.magic_indicator_pointers.append(pointer)
        if not reuse_cooldown:
            for actor, listener in listeners:
                member = 0x10059000
                base = 0x10300000 + 0x10000 * listener
                self.uc.mem_write(member, struct.pack('<3I', base + 0x114, 0x4a4076ac, 0xfffffdd8))
                self.call(0x4a2025c4, 0x10040000 + 0x1000 * actor, 12, member)
                self.magic_listeners.append([actor, listener])
        else:
            self.magic_listeners = [list(x) for x in listeners]

    def magic_snapshot(self):
        actors = []
        for actor in range(2):
            p = 0x10040000 + 0x1000 * actor
            parent = self.read32(p + 0x620)
            actors.append([
                (parent - 0x10040000) // 0x1000 if parent else 0xffffffff,
                self.read32(p + 0x6ec),
                self.read32(p + 0x6f0),
            ])
        indicators = [
            [self.read32(ptr + off) for off in (0x1b8, 0x1d4, 0x1d0)]
            for ptr in self.magic_indicator_pointers
        ]
        return [actors, indicators]

    def trace_magic(self):
        self.magic_writes = []
        self.magic_notifications = []
        self.magic_diagnostics = []

        def write(uc, access, address, size, value, context):
            key = self.magic_addresses.get(address)
            if key is not None:
                if size != 4:
                    raise RuntimeError(f'Unexpected original Magic write size={size} key={key}')
                self.magic_writes.append(key + [value & 0xffffffff])

        def notification(uc, pc, size, context):
            actor = (uc.reg_read(UC_ARM_REG_R0) - 0x10040000) // 0x1000
            if actor in (0, 1) and uc.reg_read(UC_ARM_REG_R1) == 12:
                payload = list(struct.unpack('<4I', uc.mem_read(uc.reg_read(UC_ARM_REG_R2), 16)))
                if payload[0] == 16:
                    self.magic_notifications.append([actor, payload, self.magic_snapshot()])

        return [
            self.uc.hook_add(UC_HOOK_MEM_WRITE, write, begin=0x10040000, end=0x10350000),
            self.uc.hook_add(UC_HOOK_CODE, notification, begin=0x4a202560, end=0x4a202560),
        ]
