"""Execute the timer phase of the unchanged original 4a3f0938.

Stop at 4a3f0a2c BEFORE executing any camera instruction. This is a basic-block
closure, not a successful return from the complete function. Visibility/blood
pending flags are zero, effect-end channel 2 has no registrations. Subject and
channel-1 pause-end listeners execute genuinely; no instruction is patched.
"""
import struct
from unicorn import UC_HOOK_CODE, UC_HOOK_MEM_WRITE
from unicorn.arm_const import (UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2,
    UC_ARM_REG_SP, UC_ARM_REG_LR, UC_ARM_REG_PC)
from sf2_fight_pause_end_oracle import OriginalFightPauseEnd, BOUNDARIES as PAUSE_BOUNDARIES

PHASE_BOUNDARIES = {
    0x4a3f0938: 'scene_update_entry', 0x4a3f09d4: 'timer_gate_open',
    0x4a3f0c7c: 'pause_expired', 0x4a3f0c5c: 'effect_expired',
    0x4a3f09f8: 'pause_decrement', 0x4a3f0c0c: 'effect_decrement',
    0x4a3f0a20: 'zoom_decrement', 0x4a3f0a2c: 'camera_boundary_stop',
}
# Pause-start is outside this phase. Constructor/registration counts are
# retained, but its entry is not required by the timer report.
BOUNDARIES = {a:n for a,n in PAUSE_BOUNDARIES.items() if n != 'fight_pause_start'} | PHASE_BOUNDARIES
FIELDS = {0x49c:'pause_active', 0x4a0:'pause_remaining', 0x4a4:'effect_active',
    0x4a8:'effect_remaining', 0x4ac:'effect_total', 0x4b0:'zoom_active',
    0x4b4:'zoom_remaining'}


class OriginalSceneTimers(OriginalFightPauseEnd):
    def __init__(self):
        super().__init__()
        self.counts.update({n:0 for n in PHASE_BOUNDARIES.values()})
        for address in PHASE_BOUNDARIES:
            self.uc.hook_add(UC_HOOK_CODE, self.observe, begin=address, end=address)
        for address in (0x4a3f09bc, 0x4a3f0cb0):
            self.uc.hook_add(UC_HOOK_CODE, self.forbidden, begin=address, end=address)
        for fight in self.FIGHTS:
            self.uc.hook_add(UC_HOOK_MEM_WRITE, self.observe_write,
                begin=fight+0x49c, end=fight+0x4b7)

    def forbidden(self, uc, address, size, context):
        raise RuntimeError(f'Outside zero-pending-flags fixture: {address:#x}')

    def observe(self, uc, address, size, context):
        if address in PHASE_BOUNDARIES:
            self.counts[PHASE_BOUNDARIES[address]] += 1
            if address == 0x4a3f0a2c:
                uc.emu_stop()  # terminal boundary, no fake return/camera result
            return
        super().observe(uc, address, size, context)
        if self.recording and address == 0x4a202560:
            subject = self.reg32_read(UC_ARM_REG_R0)
            scene = self.FIGHTS.index(subject-0x3a0)
            channel = self.reg32_read(UC_ARM_REG_R1)
            if channel not in (1, 2) or self.reg32_read(UC_ARM_REG_R2) != 0:
                raise RuntimeError('Timer notification channel/NULL argument mismatch')
            self.writes.append([scene, 'notify', channel])

    def observe_write(self, uc, access, address, size, value, context):
        for i, fight in enumerate(self.FIGHTS):
            if fight+0x49c <= address <= fight+0x4b7:
                if self.recording:
                    off = address-fight
                    if off not in FIELDS or size != (1 if off == 0x4b0 else 4):
                        raise RuntimeError(f'Unexpected timer write {address:#x}/{size}')
                    self.writes.append([i, FIELDS[off], value])
                return
        super().observe_write(uc, access, address, size, value, context)

    def reset_timers(self, rows, **configuration):
        self.reset(**configuration)
        self.timer_configuration = rows
        for fight, row, initial in zip(self.FIGHTS, rows, self.initial):
            # Pre-timer visibility and post-pause blood graphics are excluded.
            for off, value, size in [(0x498,0,1), (0x3d4,0,1),
                (0x4b8,row[5],1), (0x4b0,row[6],1), (0x4b4,row[7],4)]:
                raw = value.to_bytes(size,'little')
                self.uc.mem_write(fight+off, raw); initial[off:off+size] = raw
            for off, value in zip(range(0x49c,0x4b0,4), row[:5]):
                self.put(fight+off,value); struct.pack_into('<I',initial,off,value)

    def rows(self):
        return [[*(self.read32(f+off) for off in range(0x49c,0x4b0,4)),
            self.uc.mem_read(f+0x4b8,1)[0], self.uc.mem_read(f+0x4b0,1)[0],
            self.read32(f+0x4b4)] for f in self.FIGHTS]

    def step(self, scene):
        self.writes, self.entered, self.trace = [], [], []
        self.expected_pause, self.recording = 0, True
        self.reg32_write(UC_ARM_REG_R0, self.FIGHTS[scene]+0x28c)
        self.reg32_write(UC_ARM_REG_SP, self.STACK)
        self.reg32_write(UC_ARM_REG_LR, self.STOP)
        try:
            self.uc.emu_start(0x4a3f0938, self.STOP, count=2_000_000)
        finally:
            self.recording = False
        pc = self.reg32_read(UC_ARM_REG_PC)
        expected_pc = 0x4a3f0a2c if self.rows()[scene][5] else self.STOP
        if pc != expected_pc:
            raise RuntimeError(f'Timer phase did not reach its terminal boundary: {pc:#x}')
        for f, initial in zip(self.FIGHTS,self.initial):
            raw = bytearray(self.uc.mem_read(f,0x900))
            for off,size in [(0x286,1),(0x49c,20),(0x4b0,1),(0x4b4,4)]:
                raw[off:off+size] = initial[off:off+size]
            if raw != initial: raise RuntimeError('Unrelated original Fight/scene/Subject changed')
        for bar,initial in zip(self.BARS,self.initial_bars):
            raw = bytearray(self.uc.mem_read(bar,0x240)); raw[0x218] = initial[0x218]
            if raw != initial: raise RuntimeError('Unrelated original bar changed')
        for address,initial in self.inputs:
            if bytes(self.uc.mem_read(address,len(initial))) != initial:
                raise RuntimeError('Borrowed original HUD inputs changed')
        return self.rows(), [self.uc.mem_read(f+0x286,1)[0] for f in self.FIGHTS], [
            self.uc.mem_read(b+0x218,1)[0] for b in self.BARS]
