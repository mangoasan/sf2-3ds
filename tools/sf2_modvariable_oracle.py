"""Real ModVariable parser, float conversion, map writes and expiration.

Extends the indexed Fight/SetModFrames fixtures. No Value expression, getter,
std::map lookup/insertion, action body, expiration or delivery is intercepted.
"""
from unicorn import UC_HOOK_CODE
from unicorn.arm_const import UC_ARM_REG_R7
from sf2_setmodframes_oracle import OriginalSetModFrames
from sf2_attack_assets import guest_string


class OriginalModVariable(OriginalSetModFrames):
    def setup_fight(self, *args, **kwargs):
        super().setup_fight(*args, **kwargs)
        # Stable, spare-capacity vectors match the caller-owned C buffers.
        # A response append that reallocates the active vector invalidates
        # the original sweep's captured iterator; that unsafe heap walk is
        # outside this bounded manager projection, not a runtime PASS.
        for state in self.states:
            for offset in (16, 28):
                p = self.call(0x4a78f3e8, 128*4)
                for field, value in enumerate((p, p, p+128*4)):
                    self.put(state+offset+4*field, value)

    def build_actions(self, *args, **kwargs):
        rows = super().build_actions(*args, **kwargs)
        for row, p in zip(rows, self.actions[-len(rows):] if rows else []):
            if row['kind'] == 17:
                if self.read32(p) != 0x4a8edd68 or self.read32(self.read32(p)+8) != 0x4a6e7990:
                    raise RuntimeError('Unexpected real ModVariable vtable/parser')
                row['attributes'] = [['Value', self.program_sources[p+0x44]]]
        return rows

    def variable_snapshot(self):
        maps = []
        for actor in range(2):
            values = []
            header = self.read32(0x100402f4+actor*0x1000)
            def walk(p):
                if not p:
                    return
                walk(self.read32(p+8))
                values.append([guest_string(self, p+16), self.read32(p+28)])
                walk(self.read32(p+12))
            walk(self.read32(header+4))
            if len(values) != self.read32(0x100402f8+actor*0x1000):
                raise RuntimeError('Real variable map count differs')
            maps.append(values)
        return maps

    def snapshot_fight(self):
        return super().snapshot_fight()+[self.variable_snapshot()]

    def trace_variable_writes(self):
        self.variable_writes = []
        def write(uc, pc, size, context):
            # Observe immediately AFTER 4a6fe150 (vstr s16, [r7, #0x1c]) without
            # a global memory-write hook over the entire 4 GB address space.
            address = self.reg32_read(UC_ARM_REG_R7) + 28
            value = self.read32(address)
            key = guest_string(self, address - 12)
            for actor in range(2):
                header = self.read32(0x100402f4 + actor * 0x1000)
                def contains(p):
                    return p and (p + 28 == address or contains(self.read32(p + 8)) or contains(self.read32(p + 12)))
                if contains(self.read32(header + 4)):
                    self.variable_writes.append([actor, key, value])
                    return
            raise RuntimeError('ModVariable wrote outside target variable maps')
        return self.uc.hook_add(UC_HOOK_CODE, write, begin=0x4a6fe154, end=0x4a6fe154)
