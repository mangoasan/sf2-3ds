"""Genuine kind-14 Lifesteal parser (4a6e6710) and 4a6fb13c -> 4a40ab44 -> 4a6d541c/4a6d54b8 runtime.

Game/libc bodies execute unchanged ARM. Hooks observe parser defaults, pugixml
as_float(0.0f) calls, 4a6fb13c/4a40ab44 entries and real ObfuscatedFloat health
and ModelInfo+0x106 death writes; none supplies answers.
"""
import struct
from unicorn import UC_HOOK_CODE
from unicorn.arm_const import UC_ARM_REG_LR, UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R4
from sf2_provoke_oracle import OriginalProvoke


class OriginalLifesteal(OriginalProvoke):
    def build_actions(self, *args, **kwargs):
        defaults = []
        float_calls = []

        def observe(uc, pc, size, context):
            if pc == 0x4a6e6710:
                p = uc.reg_read(UC_ARM_REG_R0)
                defaults.append([
                    self.read32(p + 0x10),
                    self.uc.mem_read(p + 0x34, 1)[0],
                    self.read32(p + 0x18),
                    self.read32(p + 0x44),
                ])
            elif 0x4a6e6710 <= uc.reg_read(UC_ARM_REG_LR) < 0x4a6e6760:
                float_calls.append(uc.reg_read(UC_ARM_REG_R1))

        hooks = [
            self.uc.hook_add(UC_HOOK_CODE, observe, begin=pc, end=pc)
            for pc in (0x4a6e6710, 0x4a2382dc)
        ]
        try:
            rows = super().build_actions(*args, **kwargs)
        finally:
            for h in hooks:
                self.uc.hook_del(h)
        for row, p in zip(rows, self.actions[-len(rows):] if rows else []):
            if row['kind'] == 14:
                vt = self.read32(p)
                if (
                    vt != 0x4a8edbb8
                    or self.read32(vt) != 0x4a6e2ed4
                    or self.read32(vt + 4) != 0x4a6e3208
                    or self.read32(vt + 8) != 0x4a6e6710
                ):
                    raise RuntimeError(f'Kind 14 vtable/dtors/parser changed: {vt:#x}')
                if self.uc.mem_read(p + 0x34, 1)[0] != 0:
                    raise RuntimeError('Kind 14 retained byte changed')
                row['lifesteal_damage_part_bits'] = self.read32(p + 0x44)
        count = sum(row['kind'] == 14 for row in rows)
        if len(defaults) != count:
            raise RuntimeError(f'Kind 14 parser entry count mismatch: {len(defaults)} != {count}')
        if defaults != [[0, 0, 0, 0]] * count:
            raise RuntimeError(f'Kind 14 pre-parser defaults changed: {defaults}')
        if float_calls != [0] * count:
            raise RuntimeError(f'Kind 14 as_float(0.0f) calls changed: {float_calls}')
        self.lifesteal_parser_getters = len(float_calls)
        return rows

    def setup_health(self, health_rows, fight_type=1):
        """Bind ObfuscatedFloat key, Fight+0x22c->+0x140 fight_type, and actor health/converter/Hit+0x58."""
        self.uc.mem_write(0x4a8fbe38, struct.pack('<I', 1))
        self.uc.mem_write(0x4a8fbe30, struct.pack('<2I', 0x12345678, 0))
        fight = 0x10030000
        info_ptr = self.read32(fight + 0x22c)
        if not info_ptr:
            info_ptr = fight + 0x300
            self.put(fight + 0x22c, info_ptr)
        self.put(info_ptr + 0x140, fight_type & 0xffffffff)
        for i, row in enumerate(health_rows):
            health_bits, max_health_bits, is_dead, conv_bits, hit_player = row
            base = 0x10040000 + i * 0x1000
            info = self.read32(base + 0x1f4)
            if not info:
                info = base + 0x800
                self.put(base + 0x1f4, info)
            self.call(0x4a27ca8c, info + 0x1a8, health_bits & 0xffffffff)
            self.put(info + 0xfc, max_health_bits & 0xffffffff)
            self.uc.mem_write(info + 0x106, bytes([is_dead & 255]))
            self.put(base + 0x6ac, conv_bits & 0xffffffff)
            hp_ptr = 0 if hit_player == 0xffffffff else 0x10040000 + hit_player * 0x1000
            self.put(base + 0x1c8, hp_ptr)

    def health_snapshot(self, count=2):
        out = []
        for i in range(count):
            base = 0x10040000 + i * 0x1000
            info = self.read32(base + 0x1f4)
            hp_bits = self.call(0x4a27cd54, info + 0x1a8)
            max_bits = self.read32(info + 0xfc)
            is_dead = self.uc.mem_read(info + 0x106, 1)[0]
            conv_bits = self.read32(base + 0x6ac)
            hp_ptr = self.read32(base + 0x1c8)
            hit_player = 0xffffffff if hp_ptr == 0 else (hp_ptr - 0x10040000) // 0x1000
            out.append([hp_bits, max_bits, is_dead, conv_bits, hit_player])
        return out

    def trace_lifesteal(self):
        self.lifesteal_calls = 0
        self.addhealth_calls = []
        self.health_writes = []

        def on_body(uc, pc, size, context):
            self.lifesteal_calls += 1

        def on_addhealth(uc, pc, size, context):
            target_ptr = uc.reg_read(UC_ARM_REG_R1)
            target = 0xffffffff if target_ptr == 0 else (target_ptr - 0x10040000) // 0x1000
            self.addhealth_calls.append([target, uc.reg_read(UC_ARM_REG_R2)])

        def on_set_hp(uc, pc, size, context):
            lr = uc.reg_read(UC_ARM_REG_LR)
            if 0x4a6d541c <= lr < 0x4a6d5480:
                slot = uc.reg_read(UC_ARM_REG_R0)
                actor = (slot - 0x10040000) // 0x1000
                self.health_writes.append(['health', actor, uc.reg_read(UC_ARM_REG_R1)])

        def on_dead_check(uc, pc, size, context):
            if uc.reg_read(UC_ARM_REG_R0) != 0:
                target_ptr = uc.reg_read(UC_ARM_REG_R4)
                actor = (target_ptr - 0x10040000) // 0x1000
                self.health_writes.append(['is_dead', actor, 1])

        return [
            self.uc.hook_add(UC_HOOK_CODE, on_body, begin=0x4a6fb13c, end=0x4a6fb13c),
            self.uc.hook_add(UC_HOOK_CODE, on_addhealth, begin=0x4a40ab44, end=0x4a40ab44),
            self.uc.hook_add(UC_HOOK_CODE, on_set_hp, begin=0x4a27ca8c, end=0x4a27ca8c),
            self.uc.hook_add(UC_HOOK_CODE, on_dead_check, begin=0x4a40ab74, end=0x4a40ab74),
        ]
