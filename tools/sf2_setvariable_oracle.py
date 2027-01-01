"""Real SetVariable parser, independent trees, clamp, map writes and delivery.

Extends the stable indexed Fight fixtures. No expression, float conversion,
clamp, target getter, map operation, action, timer or delivery is intercepted.
"""
from unicorn import UC_HOOK_CODE
from unicorn.arm_const import UC_ARM_REG_R0, UC_ARM_REG_R7
from sf2_modvariable_oracle import OriginalModVariable
from sf2_attack_assets import guest_string


class OriginalSetVariable(OriginalModVariable):
    def build_actions(self, *args, **kwargs):
        rows = super().build_actions(*args, **kwargs)
        for row, p in zip(rows, self.actions[-len(rows):] if rows else []):
            if row['kind'] != 18:
                continue
            if self.read32(p) != 0x4a8edd50 or self.read32(self.read32(p)+8) != 0x4a6e7b34:
                raise RuntimeError('Unexpected real SetVariable vtable/parser')
            row['attributes'] = [[name, self.program_sources[p+offset]] for name, offset in
                                 (('Value', 0x44), ('MinValue', 0xf8), ('MaxValue', 0x1ac))]
            row['bound_flags'] = self.uc.mem_read(p+0xf4, 1)[0] | (self.uc.mem_read(p+0x1a8, 1)[0] << 1)
        return rows

    def trace_program_runs(self):
        self.program_runs = []
        programs = {}
        for index, p in enumerate(self.actions):
            base = self.read32(p+24)
            if base:
                programs[base] = [index, 'Frames']
            if self.read32(p+16) in (17, 18):
                programs[p+0x44] = [index, 'Value']
            if self.read32(p+16) == 18:
                programs[p+0xf8] = [index, 'MinValue']
                programs[p+0x1ac] = [index, 'MaxValue']
        def observe(uc, address, size, context):
            role = programs.get(uc.reg_read(UC_ARM_REG_R0))
            if role is not None:
                self.program_runs.append(role)
        return self.uc.hook_add(UC_HOOK_CODE, observe, begin=0x4a20e7dc, end=0x4a20e7dc)

    def trace_variable_writes(self):
        self.variable_writes = []
        def write(uc, pc, size, context):
            # Observe immediately AFTER each real VSTR, without a global
            # memory hook on every interpreter/libc scratch write.
            address = uc.reg_read(UC_ARM_REG_R7)+28
            value = self.read32(address)
            key = guest_string(self, address-12)
            for actor in range(2):
                header = self.read32(0x100402f4+actor*0x1000)
                def contains(p):
                    return p and (p+28 == address or contains(self.read32(p+8)) or contains(self.read32(p+12)))
                if contains(self.read32(header+4)):
                    self.variable_writes.append([actor, key, value])
                    return
            raise RuntimeError('Variable action wrote outside target maps')
        return [self.uc.hook_add(UC_HOOK_CODE, write, begin=pc, end=pc)
                for pc in (0x4a6fdf94, 0x4a6fe154)]
