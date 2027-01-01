"""Genuine ARM oracle for the deferred-Move setter of ModelObject.

Unchanged original code from the function entry 0x4a494ab8 to its return:

  4a494ac4  str  r1, [model, #0x708]          Move
  4a494ad0  strb r3, [model, #0x714]          resume byte
  4a494ad8  str  r2, [model, #0x70c]          sign word
  4a494adc  str  [sp], [model, #0x718]        frame
  4a494ae0  0x4a46c1fc(&v, move)              v = Move +0xd8 (0x4a21ca78 / 0x4a21bd3c / 0x4a030aac)
  4a494af4  0x4a21ca5c(&zero, 0, 0, 0)
  4a494b20  vcmpe |v.x - 0| + |v.y - 0|, #1e-6 (literal 0x358637bd); bmi -> return
  4a494b38  v.x = (float)(int32)sign * v.x
  4a494b44  0x4a44f3e0(+0x630, &v): node vector *(+0x630+0xdc)+0x1c,
              0x4a48c488 previous (+0x18) = position (+0xc),
              0x4a21cc6c position + v, 0x4a48c478 position = sum

It extends the update oracle so that the same genuine fixture (real
ModelScene Shadow/Kenji, real Moves from 0x4a46ab60, real vtable 0x4a8d1680,
real controller) is first given the deferred Move by the setter and then
updated from 0x4a49b21c. No function is replaced by a stub; Move +0xd8 is a
typed fixture written by write_move (as for 0x4a4511a4).
"""
import struct

from unicorn import UC_HOOK_CODE, UcError
from unicorn.arm_const import (
    UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3, UC_ARM_REG_R4, UC_ARM_REG_R5,
    UC_ARM_REG_R6, UC_ARM_REG_R7, UC_ARM_REG_R8, UC_ARM_REG_R9, UC_ARM_REG_R10, UC_ARM_REG_R11,
    UC_ARM_REG_R12, UC_ARM_REG_LR, UC_ARM_REG_SP, UC_ARM_REG_PC, UC_ARM_REG_FPSCR,
)

from sf2_model_update_play_oracle import OriginalModelUpdatePlay, M_PENDING

SETTER = 0x4a494ab8
SETTER_RANGES = (
    (0x4a494ab8, 0x4a494b54),   # setter with its literal 0x358637bd
    (0x4a46c1fc, 0x4a46c214),   # 0x4a46c1fc
    (0x4a21ca5c, 0x4a21caa0),   # 0x4a21ca5c / 0x4a21ca78
    (0x4a21bd3c, 0x4a21bd50),   # 0x4a21bd3c
    (0x4a030aac, 0x4a030ab8),   # 0x4a030aac
    (0x4a44f3e0, 0x4a44f454),   # 0x4a44f3e0
    (0x4a49d7f0, 0x4a49d7f8),   # 0x4a49d7f0
    (0x4a48c3b4, 0x4a48c3bc),   # 0x4a48c3b4
    (0x4a48c478, 0x4a48c498),   # 0x4a48c478 / 0x4a48c488
    (0x4a21cae0, 0x4a21cafc),   # 0x4a21cae0
    (0x4a21cc6c, 0x4a21ccb8),   # 0x4a21cc6c
)
SETTER_BOUNDARIES = {
    'setter_entry': SETTER, 'velocity_getter': 0x4a46c1fc, 'vec3_zero': 0x4a21ca5c,
    'node_shift': 0x4a44f3e0, 'node_previous': 0x4a48c488, 'vec3_add': 0x4a21cc6c, 'node_store': 0x4a48c478,
}
SHIFT_RETURN = 0x4a494b48
# Bytes of the ModelObject the setter writes: +0x708..+0x70f, +0x714, +0x718..+0x71b.
SETTER_WRITES = tuple(range(M_PENDING, M_PENDING + 8)) + (M_PENDING + 12,) + tuple(range(M_PENDING + 16, M_PENDING + 20))
NODE_SPAN = 0x30


class OriginalModelPendingSet(OriginalModelUpdatePlay):
    def __init__(self):
        super().__init__()
        self.setter_code = b''.join(bytes(self.uc.mem_read(lo, hi - lo)) for lo, hi in SETTER_RANGES)
        self.setter_hits = dict.fromkeys(SETTER_BOUNDARIES, 0)
        self.setter_hits['setter_return'] = 0
        for name, address in SETTER_BOUNDARIES.items():
            self.uc.hook_add(UC_HOOK_CODE, self._count_setter, user_data=name, begin=address, end=address)
        self.uc.hook_add(UC_HOOK_CODE, self._observe_shift, begin=0x4a44f3e0, end=0x4a44f3e0)
        self.setter_tracing = False
        self.shift_call = None

    def _count_setter(self, uc, address, size, name):
        if self.setter_tracing:
            self.setter_hits[name] += 1

    def _observe_shift(self, uc, address, size, user_data):
        if not self.setter_tracing:
            return
        if self.reg32_read(UC_ARM_REG_LR) != SHIFT_RETURN:
            raise RuntimeError('0x4a44f3e0 reached from an unexpected call site')
        if self.shift_call is not None:
            raise RuntimeError('0x4a44f3e0 called twice')
        r0, r1 = self.reg32_read(UC_ARM_REG_R0), self.reg32_read(UC_ARM_REG_R1)
        if r0 != self.PB_ADDR:
            raise RuntimeError(f'0x4a44f3e0 got {r0:#x}, not ModelObject +0x630')
        self.shift_call = bytes(self.uc.mem_read(r1, 12))

    def _check_setter_code(self):
        current = b''.join(bytes(self.uc.mem_read(lo, hi - lo)) for lo, hi in SETTER_RANGES)
        if current != self.setter_code:
            raise RuntimeError('Setter code modified')
        if self.read32(0x4a494b50) != 0x358637bd:
            raise RuntimeError('Setter literal 1e-6 modified')
        if self.read32(self.MODEL + 0x630) != self.PB_ADDR:
            raise RuntimeError('ModelObject +0x630 fixture broken')
        scene = self.read32(self.PB_ADDR + 0xdc)
        begin, end = struct.unpack('<2I', self.uc.mem_read(scene + 0x1c, 8))
        if list(struct.unpack(f'<{(end - begin) // 4}I', self.uc.mem_read(begin, end - begin))) != \
                self.model_node_addrs:
            raise RuntimeError('ModelScene node vector differs from the fixture nodes')

    def _setter_snapshot(self):
        return (bytearray(self.uc.mem_read(self.MODEL, self.MODEL_SIZE)),
                bytes(self.uc.mem_read(self.SETTINGS, 0x200)), bytes(self.uc.mem_read(self.VISUAL, 0x80)),
                bytes(self.uc.mem_read(self.MEMBER, self.MEMBER_SIZE)), bytes(self.uc.mem_read(self.PB_ADDR, 0x130)),
                [bytearray(self.uc.mem_read(a, NODE_SPAN)) for a in self.model_node_addrs])

    def run_setter(self, move, sign, resume, frame):
        """0x4a494ab8(ModelObject, move, sign, resume, [sp] frame) from its entry to its return."""
        self._check_setter_code()
        model_b, settings_b, visual_b, member_b, pb_b, nodes_b = self._setter_snapshot()
        poison = 0xbeef0000 | (self.setter_hits['setter_entry'] & 0xffff)
        for reg in (UC_ARM_REG_R4, UC_ARM_REG_R5, UC_ARM_REG_R6, UC_ARM_REG_R7, UC_ARM_REG_R8, UC_ARM_REG_R9,
                    UC_ARM_REG_R10, UC_ARM_REG_R11, UC_ARM_REG_R12):
            self.reg32_write(reg, poison)
        for reg, value in ((UC_ARM_REG_R0, self.MODEL), (UC_ARM_REG_R1, move), (UC_ARM_REG_R2, sign),
                           (UC_ARM_REG_R3, resume)):
            self.reg32_write(reg, value & 0xffffffff)
        self.uc.mem_write(self.STACK, struct.pack('<I', frame & 0xffffffff))
        self.reg32_write(UC_ARM_REG_SP, self.STACK)
        self.reg32_write(UC_ARM_REG_LR, self.STOP)
        self.reg32_write(UC_ARM_REG_FPSCR, 0)
        self.shift_call = None
        self.events.clear()
        self.diagnostics = []
        self.setter_tracing = True
        self.uc.ctl_flush_tb()
        try:
            self.uc.emu_start(SETTER, self.STOP, count=2_000_000)
        except UcError as error:
            raise RuntimeError(f'Setter faulted: {error}')
        finally:
            self.setter_tracing = False
        if self.reg32_read(UC_ARM_REG_PC) != self.STOP or self.reg32_read(UC_ARM_REG_SP) != self.STACK:
            raise RuntimeError('Setter did not return with a balanced stack')
        for reg in (UC_ARM_REG_R4, UC_ARM_REG_R5, UC_ARM_REG_R6, UC_ARM_REG_R7, UC_ARM_REG_R8, UC_ARM_REG_R9,
                    UC_ARM_REG_R10, UC_ARM_REG_R11):
            if self.reg32_read(reg) != poison:
                raise RuntimeError('Setter clobbered a callee-saved register')
        self.setter_hits['setter_return'] += 1
        model_a, settings_a, visual_a, member_a, pb_a, nodes_a = self._setter_snapshot()
        for offset in SETTER_WRITES:
            model_a[offset] = model_b[offset]
        if model_a != model_b:
            raise RuntimeError('Setter wrote ModelObject bytes outside +0x708..+0x71b (minus +0x710/+0x715..)')
        if (settings_a, visual_a, member_a, pb_a) != (settings_b, visual_b, member_b, pb_b):
            raise RuntimeError('Setter wrote settings/visual/member/ModelAnimation fixture bytes')
        changed = 0
        for before, after in zip(nodes_b, nodes_a):
            if before != after:
                changed += 1
            after[0xc:0x24] = before[0xc:0x24]
            if before != after:
                raise RuntimeError('Setter wrote node bytes outside position/previous')
        if self.events or self.diagnostics:
            raise RuntimeError('Setter notified observers or logged')
        if self.shift_call is None and changed:
            raise RuntimeError('Nodes changed without 0x4a44f3e0')
        return dict(pending=self.pending_state(), shift=self.shift_call,
                    nodes=b''.join(bytes(self.uc.mem_read(a + 0xc, 24)) for a in self.model_node_addrs))
