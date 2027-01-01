"""Unchanged round-start input block of the Fight member 4a40a010.

4a40a010 (absent from the Ghidra export, recovered by disassembly) runs:
    4a409e4c(fight, 2)  mode switch + per-model +0x154/+0x210, 4a700814, 4a4863b8
    4a3fe73c(fight+0x138)
  > 4a40a028: for model in vector +0x234: 4a495138(model, 1)
  >           4a4bfec8(*(fight+0x1bc), 1)            ; byte +0x12c = 1
  >           for model in vector +0x234:
  >               if model+0x25c != -1: 4a495860(model, &model+0x25c); model+0x25c = -1
  > 4a40a0b4: +0x86d tail -> 4a409b08(fight, 0, 0)
This oracle enters the genuine code at the internal address 4a40a028 with r6 =
Fight as the only live-in (other general registers and LR poisoned, SP a real
stack for the callees) and stops exactly at 4a40a0b4, before the tail. The
mode switch, 4a3fe73c and the tail are NOT executed. All callees (4a495138 ->
48c91c, 4a4bfec8, 4a495860 -> 48d354 -> Subject 4a202560, 4a6ae0f0) are the
original code; hooks only observe.
"""
import struct
from unicorn import UC_HOOK_CODE, UcError
from unicorn.arm_const import (UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3, UC_ARM_REG_R4,
    UC_ARM_REG_R5, UC_ARM_REG_R6, UC_ARM_REG_R7, UC_ARM_REG_R8, UC_ARM_REG_R9, UC_ARM_REG_R10,
    UC_ARM_REG_R11, UC_ARM_REG_R12, UC_ARM_REG_LR, UC_ARM_REG_SP, UC_ARM_REG_PC, UC_ARM_REG_FPSCR)
from sf2_input_dispatch_oracle import OriginalInputDispatch

ENTRY, TERMINAL, MEMBER = 0x4a40a028, 0x4a40a0b4, 0x4a40a010
CONTROLS_SETTER, CONTROLS_OFFSET = 0x4a4bfec8, 0x12c
BLOCK_WORDS = TERMINAL - ENTRY  # block bytes must stay unchanged during runs


class OriginalRoundStart(OriginalInputDispatch):
    CONTROLS = 0x1006f000

    def __init__(self):
        super().__init__()
        self.round_hits = dict(round_start_block=0, controls_setter=0, block_terminal=0)
        self.tracing = False
        self.uc.hook_add(UC_HOOK_CODE, self.observe_enable, begin=0x4a495138, end=0x4a495138)
        self.uc.hook_add(UC_HOOK_CODE, self.observe_controls, begin=CONTROLS_SETTER, end=CONTROLS_SETTER)
        self.block = bytes(self.uc.mem_read(ENTRY, BLOCK_WORDS))

    def observe_enable(self, uc, address, size, user_data):
        if self.tracing:
            obj = uc.reg_read(UC_ARM_REG_R0)
            index, rem = divmod(obj-self.OBJECTS, self.STRIDE)
            self.trace.append(['enable', index if rem == 0 and 0 <= index < self.object_count else None,
                               uc.reg_read(UC_ARM_REG_R1)])

    def observe_controls(self, uc, address, size, user_data):
        if self.tracing:
            self.round_hits['controls_setter'] += 1
            if uc.reg_read(UC_ARM_REG_R0) not in (self.CONTROLS, 0): raise RuntimeError('Unexpected +0x1bc object')
            self.trace.append(['controls', uc.reg_read(UC_ARM_REG_R1) & 0xff])

    def configure_controls(self, present, byte):
        self.uc.mem_write(self.CONTROLS, b'\x3c'*0x200)
        self.uc.mem_write(self.CONTROLS+CONTROLS_OFFSET, bytes([byte]))
        self.uc.mem_write(self.FIGHT+0x1bc, struct.pack('<I', self.CONTROLS if present else 0))

    def controls(self):
        return self.uc.mem_read(self.CONTROLS+CONTROLS_OFFSET, 1)[0]

    def set_mode(self, mode):
        # Fixture store standing in for the unported 4a409e4c(fight, mode) write.
        self.uc.mem_write(self.FIGHT+0x134, struct.pack('<i', mode))

    def round_start(self):
        if bytes(self.uc.mem_read(ENTRY, BLOCK_WORDS)) != self.block: raise RuntimeError('Block code modified')
        fight_before = bytes(self.uc.mem_read(self.FIGHT, 0x900))
        controls_before = bytearray(self.uc.mem_read(self.CONTROLS, 0x200))
        poison = 0xf00d0000 | (self.round_hits['round_start_block'] & 0xffff)
        for reg in (UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3, UC_ARM_REG_R4, UC_ARM_REG_R5,
                    UC_ARM_REG_R7, UC_ARM_REG_R8, UC_ARM_REG_R9, UC_ARM_REG_R10, UC_ARM_REG_R11, UC_ARM_REG_R12,
                    UC_ARM_REG_LR):
            self.reg32_write(reg, poison)
        self.reg32_write(UC_ARM_REG_R6, self.FIGHT)
        self.reg32_write(UC_ARM_REG_SP, self.STACK)
        self.reg32_write(UC_ARM_REG_FPSCR, 0)
        self.trace, self.tracing = [], True
        self.round_hits['round_start_block'] += 1
        try:
            self.uc.emu_start(ENTRY, TERMINAL, count=2_000_000)
        except UcError as error:
            return 'fault', str(error)
        finally:
            self.tracing = False
        if self.reg32_read(UC_ARM_REG_PC) != TERMINAL: raise RuntimeError('Round-start block did not reach 4a40a0b4')
        if self.reg32_read(UC_ARM_REG_R6) != self.FIGHT: raise RuntimeError('Fight live-in clobbered')
        self.round_hits['block_terminal'] += 1
        if bytes(self.uc.mem_read(self.FIGHT, 0x900)) != fight_before: raise RuntimeError('Block wrote Fight fields')
        after = bytearray(self.uc.mem_read(self.CONTROLS, 0x200))
        after[CONTROLS_OFFSET] = controls_before[CONTROLS_OFFSET]
        if after != controls_before: raise RuntimeError('Block wrote other +0x1bc object fields')
        return 'ok', self.trace
