"""SetModFrames real parser/runtime, start accounting and ordered writes.

Uses the indexed Fight projection from the expiration oracle. No expression,
action, account lookup, queue append, timer or delivery is intercepted.
"""
from unicorn import UC_HOOK_CODE
from unicorn.arm_const import UC_ARM_REG_PC, UC_ARM_REG_LR, UC_ARM_REG_CPSR, UC_ARM_REG_R6, UC_ARM_REG_R8, UC_ARM_REG_R9
from sf2_expiration_oracle import OriginalExpiration
from sf2_attack_assets import guest_string


class OriginalSetModFrames(OriginalExpiration):
    def error(self, uc, address, size, context):
        lr = uc.reg_read(UC_ARM_REG_LR)
        if address == 0x4a1d5570 and lr == 0x4a6fd530:
            self.diagnostics.append((address, lr))  # no-Fight diagnostic only
            uc.reg_write(UC_ARM_REG_PC, lr)
            return
        return super().error(uc, address, size, context)

    def setup_usage(self, fields, flag, result, time, fight):
        for p in self.account_entries.values():
            self.put(p+16, flag & 255)
        # Explicit current player-result chain; real 3feb80 resolves it.
        self.uc.mem_write(0x100f0000, bytes(0x1000))
        self.put(0x10030138, 0x100f0000)
        self.put(0x100f012c, 0x100f0200)
        self.put(0x100f0340, 0x100f0400 if result else 0)
        self.put(0x100f0570, 0x100f0600)
        self.use_result = 0x100f0728
        self.put(self.use_result+0xa0, 0x100f0900)
        self.put(self.use_result+0xac, 64)
        self.put(0x10030228, time)
        self.put(0x4a902364, 0x10030000 if fight else 0)
        self.set_calls = self.start_calls = 0

    def usage_snapshot(self):
        table = 0x4a90d6e8
        starts = []
        for bucket in range(self.read32(table+4), self.read32(table+8), 4):
            p = self.read32(bucket)
            while p:
                starts.append([guest_string(self, p+4), self.read32(p+16)])
                p = self.read32(p)
        uses = []
        for i in range(self.read32(self.use_result+0xa4)):
            p = self.read32(self.read32(self.use_result+0xa0)+4*i)
            uses.append([self.read32(p+0x18), self.read32(p+0x1c)])
            if self.read32(p+0x10) != 3:
                raise RuntimeError('Unexpected real perk-use command fields')
        return [sorted(starts), uses]

    def trace_frame_writes(self):
        self.frame_writes = []
        # Observe 4a6ff070/4a6ff074 and 4a6ff100/4a6ff104 (streq r6,[sb,#0x14];
        # streq r8,[sb,#0x10]) directly at the 2 streq pairs instead of a global
        # 4 GB memory-write hook.
        def write(uc, pc, size, context):
            if not (self.reg32_read(UC_ARM_REG_CPSR) & 0x40000000):
                return
            p = self.reg32_read(UC_ARM_REG_R9)
            if p not in self.records:
                self.records[p] = self.next_id
                self.next_id += 1
            rec_id = self.records[p]
            self.frame_writes.append([rec_id, 20, self.reg32_read(UC_ARM_REG_R6)])
            self.frame_writes.append([rec_id, 16, self.reg32_read(UC_ARM_REG_R8)])
        return [self.uc.hook_add(UC_HOOK_CODE, write, begin=pc, end=pc)
                for pc in (0x4a6ff070, 0x4a6ff100)]
