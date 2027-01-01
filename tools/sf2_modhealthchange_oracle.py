"""Genuine kind-12 ModHealthChange parser (4a6e7420), retained apply, 4a7010d8 tick -> 4a40ab44 and 4a700c34 expiration.

Game/libc bodies execute unchanged ARM. Hooks observe parser defaults, pugixml
as_float(0.0f) calls, 4a701160..4a701188 tick dispatch and real ObfuscatedFloat
health / ModelInfo+0x106 death writes; none supplies answers.
"""
from unicorn import UC_HOOK_CODE
from unicorn.arm_const import UC_ARM_REG_LR, UC_ARM_REG_R0, UC_ARM_REG_R1
from sf2_lifesteal_oracle import OriginalLifesteal


class OriginalModHealthChange(OriginalLifesteal):
    def build_actions(self, *args, **kwargs):
        defaults = []
        float_calls = []

        def observe(uc, pc, size, context):
            if pc == 0x4a6e7420:
                p = uc.reg_read(UC_ARM_REG_R0)
                defaults.append([
                    self.read32(p + 0x10),
                    self.uc.mem_read(p + 0x34, 1)[0],
                    self.read32(p + 0x18),
                    self.read32(p + 0x44),
                ])
            elif 0x4a6e7420 <= uc.reg_read(UC_ARM_REG_LR) < 0x4a6e7470:
                float_calls.append(uc.reg_read(UC_ARM_REG_R1))

        hooks = [
            self.uc.hook_add(UC_HOOK_CODE, observe, begin=pc, end=pc)
            for pc in (0x4a6e7420, 0x4a2382dc)
        ]
        try:
            rows = super().build_actions(*args, **kwargs)
        finally:
            for h in hooks:
                self.uc.hook_del(h)
        for row, p in zip(rows, self.actions[-len(rows):] if rows else []):
            if row['kind'] == 12:
                vt = self.read32(p)
                if (
                    vt != 0x4a8edb58
                    or self.read32(vt) != 0x4a6e3030
                    or self.read32(vt + 4) != 0x4a6e356c
                    or self.read32(vt + 8) != 0x4a6e7420
                ):
                    raise RuntimeError(f'Kind 12 vtable/dtors/parser changed: {vt:#x}')
                if self.uc.mem_read(p + 0x34, 1)[0] != 1:
                    raise RuntimeError('Kind 12 retained byte changed')
                row['health_change_bits'] = self.read32(p + 0x44)
        count = sum(row['kind'] == 12 for row in rows)
        if len(defaults) != count:
            raise RuntimeError(f'Kind 12 parser entry count mismatch: {len(defaults)} != {count}')
        if defaults != [[0, 1, 0, 0]] * count:
            raise RuntimeError(f'Kind 12 pre-parser defaults changed: {defaults}')
        if float_calls != [0] * count:
            raise RuntimeError(f'Kind 12 as_float(0.0f) calls changed: {float_calls}')
        self.health_change_parser_getters = len(float_calls)
        return rows

    def trace_modhealthchange(self):
        hooks = self.trace_lifesteal()
        self.mhc_tick_hits = 0

        def on_tick_mhc(uc, pc, size, context):
            self.mhc_tick_hits += 1

        # 0x4a701170 is the exact kind==12 branch inside 0x4a7010d8 timer tick
        hooks.append(self.uc.hook_add(UC_HOOK_CODE, on_tick_mhc, begin=0x4a701170, end=0x4a701170))
        return hooks
