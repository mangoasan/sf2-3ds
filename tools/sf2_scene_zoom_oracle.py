"""Unchanged zoom tail 4a3f0b88; stop BEFORE either original epilogue.

This is an internal block entry, not a call to the complete scene update.
Only r4 (scene) is live in. No preceding camera call is skipped or faked;
no constructors, getters, notifications, allocators or math are intercepted.
"""
import struct
from unicorn import UC_HOOK_CODE, UC_HOOK_MEM_WRITE
from unicorn.arm_const import (UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2,
    UC_ARM_REG_R3, UC_ARM_REG_R4, UC_ARM_REG_R5, UC_ARM_REG_R6, UC_ARM_REG_R7,
    UC_ARM_REG_R8, UC_ARM_REG_R9, UC_ARM_REG_R10, UC_ARM_REG_R11, UC_ARM_REG_R12,
    UC_ARM_REG_SP, UC_ARM_REG_LR, UC_ARM_REG_PC, UC_ARM_REG_CPSR, UC_ARM_REG_FPSCR)
from sf2_recovery import INPUT, ArmMachine

ENTRY = 0x4a3f0b88
TERMINALS = (0x4a3f09a8, 0x4a3f0be4)
BOUNDARIES = {
    ENTRY:'tail_entry', 0x4a3f0b94:'active_inputs',
    0x4a3f0bb4:'fixed_conversion', 0x4a3f0bbc:'divide',
    0x4a3f0bc4:'rising', 0x4a3f0bd4:'upper_clamp',
    0x4a3f0bd8:'rising_store', 0x4a3f0c14:'falling',
    0x4a3f0c24:'lower_clamp', 0x4a3f0c28:'falling_store',
    0x4a3f0be0:'counter_store', TERMINALS[0]:'inactive_terminal',
    TERMINALS[1]:'active_terminal',
}


class OriginalSceneZoom(ArmMachine):
    SCENE = 0x10020000

    def __init__(self):
        # No OriginalLoader services are needed by this self-contained block.
        super().__init__(INPUT/'ShadowFight2.elf')
        self.counts = dict.fromkeys(BOUNDARIES.values(),0)
        self.branches = dict.fromkeys(('upper_clamped','upper_unclamped',
            'lower_clamped','lower_unclamped'),0)
        self.recording = False
        for address in BOUNDARIES:
            self.uc.hook_add(UC_HOOK_CODE,self.observe,begin=address,end=address)
        self.uc.hook_add(UC_HOOK_MEM_WRITE,self.observe_write,
            begin=self.SCENE,end=self.SCENE+0x25f)

    def observe(self, uc, address, size, context):
        name = BOUNDARIES[address]
        self.counts[name] += 1
        self.trace.append(name)
        if address in TERMINALS: uc.emu_stop()
        if name in ('upper_clamp','lower_clamp'):
            flags = self.reg32_read(UC_ARM_REG_CPSR)
            n,z,v = bool(flags & (1<<31)),bool(flags & (1<<30)),bool(flags & (1<<28))
            taken = n if name=='upper_clamp' else (not z and n==v)
            self.branches[('upper' if name=='upper_clamp' else 'lower')+
                ('_clamped' if taken else '_unclamped')] += 1

    def observe_write(self, uc, access, address, size, value, context):
        if not self.recording: return
        if size!=4 or address-self.SCENE not in (0x158,0x160):
            raise RuntimeError(f'Unexpected zoom tail write {address:#x}/{size}')
        self.writes.append([(address-self.SCENE-0x154)//4,value])

    def reset(self, words, active):
        raw = bytearray(b'\xa5'*0x260)
        struct.pack_into('<5I',raw,0x154,*words)
        raw[0x224] = active
        self.uc.mem_write(self.SCENE,bytes(raw))

    def update(self, changes):
        for slot,value in changes.items():
            if slot==5: self.uc.mem_write(self.SCENE+0x224,bytes([value]))
            else: self.uc.mem_write(self.SCENE+0x154+slot*4,struct.pack('<I',value))

    def step(self):
        initial = bytes(self.uc.mem_read(self.SCENE,0x260))
        active = initial[0x224]
        self.writes,self.trace,self.recording = [],[],True
        # Every other register is deliberately unusable/variable. In particular
        # no synthetic saved-register frame is built: stop before the epilogue.
        poison = 0xf0000000 | ((self.counts['tail_entry']*0x101)&0xfffff)
        for reg in (UC_ARM_REG_R0,UC_ARM_REG_R1,UC_ARM_REG_R2,UC_ARM_REG_R3,
                UC_ARM_REG_R5,UC_ARM_REG_R6,UC_ARM_REG_R7,UC_ARM_REG_R8,
                UC_ARM_REG_R9,UC_ARM_REG_R10,UC_ARM_REG_R11,UC_ARM_REG_R12,
                UC_ARM_REG_SP,UC_ARM_REG_LR): self.reg32_write(reg,poison)
        self.reg32_write(UC_ARM_REG_R4,self.SCENE)
        self.reg32_write(UC_ARM_REG_FPSCR,0)
        try: self.uc.emu_start(ENTRY,self.STOP,count=1000)
        finally: self.recording = False
        if self.reg32_read(UC_ARM_REG_PC)!=TERMINALS[bool(active)]:
            raise RuntimeError('Wrong original zoom terminal')
        if active:
            path = 'rising' if 'rising' in self.trace else 'falling'
            clamp = 'upper_clamp' if path=='rising' else 'lower_clamp'
            expected = ['tail_entry','active_inputs','fixed_conversion','divide',
                path,clamp,path+'_store','counter_store','active_terminal']
        else: expected = ['tail_entry','inactive_terminal']
        if self.trace!=expected: raise RuntimeError(f'Unexpected zoom trace: {self.trace}')
        raw = bytearray(self.uc.mem_read(self.SCENE,0x260))
        result = list(struct.unpack_from('<5I',raw,0x154))+[raw[0x224]]
        for offset in (0x158,0x160): raw[offset:offset+4] = initial[offset:offset+4]
        if raw!=initial: raise RuntimeError('Unrelated original scene fields changed')
        if len(self.writes)!=(2 if active else 0): raise RuntimeError('Wrong original store count')
        return result
