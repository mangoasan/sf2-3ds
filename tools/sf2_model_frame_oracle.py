"""Unchanged pose-gated frame block of ModelObject::update 0x4a49b21c.

Internal range 0x4a49b2f8..0x4a49b308 with its out-of-line arms
0x4a49b380..0x4a49b3c4 and 0x4a49b410..0x4a49b420:

  4a49b2f8: if *(*(model+0x1f4)+0x108):
  4a49b380:     4a44f800(*(model+0x630))                  pose loop
  4a49b388:     if *(*(model+0x1f4)+0x8f): 4a48d124(model+0x4fc)
  4a49b398:     if !4a44ef48(+0x630) && 4a49f934(*(model+0x628)):
  4a49b3b8:         4a44f1cc(+0x630)                      physics frame
  4a49b308: (stop) root search +0x620, 4a48a58c, ... channel 4, 4a4955b8

The oracle enters at 4a49b2f8 with r4 = ModelObject as the only live-in
(other general registers and LR poisoned, SP a real stack for callees) and
stops at 4a49b308. Everything before (+0x218 transition, +0x65c, +0x670,
4a49567c) and after is NOT executed. ModelAnimation is the genuine pose loop
fixture of sf2_pose_loop_oracle (real ModelScene, Intervals, Actions,
Subject channels 1-4); the controller at +0x4fc is built by the genuine
constructor 4a48dcc0 and fed by genuine press/release 4a48d354/4a48c9d4.
The +0x1f4 settings object and the +0x628 visual object are fixtures that
own only the three gate bytes read by the block. Hooks observe calls; the
optional channel-4 gate flip is an explicit observer side effect mirrored by
the portable observer.
"""
import struct

from unicorn import UC_HOOK_CODE, UcError
from unicorn.arm_const import (
    UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3, UC_ARM_REG_R4,
    UC_ARM_REG_R5, UC_ARM_REG_R6, UC_ARM_REG_R7, UC_ARM_REG_R8, UC_ARM_REG_R9,
    UC_ARM_REG_R10, UC_ARM_REG_R11, UC_ARM_REG_R12, UC_ARM_REG_LR, UC_ARM_REG_SP,
    UC_ARM_REG_PC, UC_ARM_REG_FPSCR,
)

from sf2_pose_loop_oracle import OriginalPoseLoopOracle, POSE_BOUNDARIES
from sf2_input_keys_oracle import OriginalInputKeys
from sf2_input_history_oracle import OriginalInputHistory

ENTRY, TERMINAL, MEMBER = 0x4a49b2f8, 0x4a49b308, 0x4a49b21c
BLOCK_RANGES = ((0x4a49b2f8, 0x4a49b308), (0x4a49b380, 0x4a49b3c4), (0x4a49b410, 0x4a49b420))
CALLS = {
    0x4a44f800: 'pose', 0x4a48d124: 'tick', 0x4a44ef48: 'playing',
    0x4a49f934: 'physics_query', 0x4a44f1cc: 'physics_frame',
}
CONTROLLER_BOUNDARIES = {
    'controller_constructor': 0x4a48dcc0, 'button_storage': 0x4a48d954,
    'press': 0x4a48d354, 'release': 0x4a48c9d4, 'tick': 0x4a48d124,
    'playing_query': 0x4a44ef48, 'physics_query': 0x4a49f934,
}
SETTINGS_POSE, SETTINGS_ACCEPT, VISUAL_PHYSICS = 0x108, 0x8f, 0x24
CONTROLLER_OFFSET, CONTROLLER_SIZE = 0x4fc, 0xbc


def in_block(address):
    return any(lo <= address < hi for lo, hi in BLOCK_RANGES)


class OriginalModelFrame(OriginalPoseLoopOracle):
    # The block's ModelObject is the channel-4 observer registered by the pose
    # loop fixture (this = CONTEXT_ADDR, observer base +0x114).
    MODEL = OriginalPoseLoopOracle.CONTEXT_ADDR
    SETTINGS = 0x10061000
    VISUAL = 0x10061400
    MODEL_SIZE = 0x800
    CONTROL = MODEL + CONTROLLER_OFFSET

    # Controller snapshot helpers reused unchanged from the history oracle.
    read_info = OriginalInputKeys.read_info
    frame = OriginalInputHistory.frame
    snapshot = OriginalInputHistory.snapshot
    configure = OriginalInputHistory.configure

    def __init__(self):
        super().__init__()
        self.block = b''.join(bytes(self.uc.mem_read(lo, hi - lo)) for lo, hi in BLOCK_RANGES)
        self.frame_hits = dict.fromkeys(CONTROLLER_BOUNDARIES, 0)
        self.frame_hits.update(model_frame_block=0, block_terminal=0)
        for name, address in CONTROLLER_BOUNDARIES.items():
            self.uc.hook_add(UC_HOOK_CODE, self._count, user_data=name, begin=address, end=address)
        for address in CALLS:
            self.uc.hook_add(UC_HOOK_CODE, self._observe_call, begin=address, end=address)
        self.uc.hook_add(UC_HOOK_CODE, self._observe_notify, begin=0x4a202560, end=0x4a202560)
        self.tracing = False
        self.trace = []
        self.notifications = []
        self.flip = (0, 0)
        self.flipped = False

    def _count(self, uc, address, size, name):
        self.frame_hits[name] += 1

    def _observe_notify(self, uc, address, size, user_data):
        if self.reg32_read(UC_ARM_REG_R0) == self.CONTROL:
            if self.reg32_read(UC_ARM_REG_R2) != self.CONTROL + 0x24:
                raise RuntimeError('Unexpected controller notification payload')
            self.notifications.append([self.reg32_read(UC_ARM_REG_R1), self.frame(0x24)])

    def _observe_call(self, uc, address, size, user_data):
        if not self.tracing or not in_block(self.reg32_read(UC_ARM_REG_LR) - 4):
            return
        expected = dict(pose=self.PB_ADDR, tick=self.CONTROL, playing=self.PB_ADDR,
                        physics_query=self.VISUAL, physics_frame=self.PB_ADDR)[CALLS[address]]
        if self.reg32_read(UC_ARM_REG_R0) != expected:
            raise RuntimeError(f'Unexpected argument for {CALLS[address]}')
        self.trace.append(CALLS[address])

    def _on_model_actions(self, uc, address, size, ctx):
        super()._on_model_actions(uc, address, size, ctx)
        if self.tracing and not self.flipped and any(self.flip):
            self.flipped = True
            accept, physics = self.flip
            if accept:
                b = uc.mem_read(self.SETTINGS + SETTINGS_ACCEPT, 1)[0]
                uc.mem_write(self.SETTINGS + SETTINGS_ACCEPT, bytes([b ^ accept]))
            if physics:
                b = uc.mem_read(self.VISUAL + VISUAL_PHYSICS, 1)[0]
                uc.mem_write(self.VISUAL + VISUAL_PHYSICS, bytes([b ^ physics]))

    def prepare_model(self):
        """Fixture ModelObject around the genuine animation and controller.

        Must run after begin_pose_loop (which may rewind the arena)."""
        self.uc.mem_write(self.MODEL, b'\x3c' * self.MODEL_SIZE)
        self.uc.mem_write(self.SETTINGS, b'\x3c' * 0x200)
        self.uc.mem_write(self.VISUAL, b'\x3c' * 0x80)
        self.uc.mem_write(self.MODEL + 0x1f4, struct.pack('<I', self.SETTINGS))
        self.uc.mem_write(self.MODEL + 0x628, struct.pack('<I', self.VISUAL))
        self.uc.mem_write(self.MODEL + 0x630, struct.pack('<I', self.PB_ADDR))
        self.uc.mem_write(self.CONTROL, b'\xa5' * CONTROLLER_SIZE)
        self.call(0x4a48dcc0, self.CONTROL)
        self.ended_pulse = 0

    def set_gates(self, pose, accept, physics):
        self.uc.mem_write(self.SETTINGS + SETTINGS_POSE, bytes([pose]))
        self.uc.mem_write(self.SETTINGS + SETTINGS_ACCEPT, bytes([accept]))
        self.uc.mem_write(self.VISUAL + VISUAL_PHYSICS, bytes([physics]))

    def gates(self):
        return [self.uc.mem_read(self.SETTINGS + SETTINGS_POSE, 1)[0],
                self.uc.mem_read(self.SETTINGS + SETTINGS_ACCEPT, 1)[0],
                self.uc.mem_read(self.VISUAL + VISUAL_PHYSICS, 1)[0]]

    def controller_event(self, operation, key):
        entry = dict(press=0x4a48d354, release=0x4a48c9d4)[operation]
        self.notifications = []
        self.call(entry, self.CONTROL, key)
        return list(self.notifications)

    def run_block(self, factor, wall_cfg, suppressed, rearm_count=0, flip=(0, 0)):
        current = b''.join(bytes(self.uc.mem_read(lo, hi - lo)) for lo, hi in BLOCK_RANGES)
        if current != self.block:
            raise RuntimeError('Block code modified')
        self.events.clear()
        self.action_executions.clear()
        self.rearm_remaining = rearm_count
        self.flip, self.flipped = flip, False
        self.uc.mem_write(0x4a8f414c, struct.pack('<I', factor))
        model_before = bytearray(self.uc.mem_read(self.MODEL, self.MODEL_SIZE))
        settings_before = bytearray(self.uc.mem_read(self.SETTINGS, 0x200))
        visual_before = bytearray(self.uc.mem_read(self.VISUAL, 0x80))
        poison = 0xf00d0000 | (self.frame_hits['model_frame_block'] & 0xffff)
        for reg in (UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3, UC_ARM_REG_R5,
                    UC_ARM_REG_R6, UC_ARM_REG_R7, UC_ARM_REG_R8, UC_ARM_REG_R9, UC_ARM_REG_R10,
                    UC_ARM_REG_R11, UC_ARM_REG_R12, UC_ARM_REG_LR):
            self.reg32_write(reg, poison)
        self.reg32_write(UC_ARM_REG_R4, self.MODEL)
        self.reg32_write(UC_ARM_REG_SP, self.STACK)
        self.reg32_write(UC_ARM_REG_FPSCR, 0)
        self.trace, self.tracing, self.notifications = [], True, []
        self.frame_hits['model_frame_block'] += 1
        try:
            self.uc.emu_start(ENTRY, TERMINAL, count=100_000_000)
        except UcError as error:
            raise RuntimeError(f'Model frame block faulted: {error}')
        finally:
            self.tracing = False
        if self.reg32_read(UC_ARM_REG_PC) != TERMINAL:
            raise RuntimeError('Model frame block did not reach 4a49b308')
        if self.reg32_read(UC_ARM_REG_R4) != self.MODEL or self.reg32_read(UC_ARM_REG_SP) != self.STACK:
            raise RuntimeError('ModelObject live-in or stack clobbered')
        self.frame_hits['block_terminal'] += 1
        model_after = bytearray(self.uc.mem_read(self.MODEL, self.MODEL_SIZE))
        lo, hi = CONTROLLER_OFFSET, CONTROLLER_OFFSET + CONTROLLER_SIZE
        model_after[lo:hi] = model_before[lo:hi]
        if model_after != model_before:
            raise RuntimeError('Block wrote ModelObject fields outside the controller')
        settings_after = bytearray(self.uc.mem_read(self.SETTINGS, 0x200))
        visual_after = bytearray(self.uc.mem_read(self.VISUAL, 0x80))
        settings_after[SETTINGS_ACCEPT] = settings_before[SETTINGS_ACCEPT]
        visual_after[VISUAL_PHYSICS] = visual_before[VISUAL_PHYSICS]
        if settings_after != settings_before or visual_after != visual_before:
            raise RuntimeError('Block wrote settings/visual fixture fields')
        loop = self._snapshot(wall_cfg, suppressed)
        # Word 29 of the portable loop is not a guest field: the pose-loop
        # fixture synthesizes it as "channel 1 fired during this call". When
        # neither 4a44f800 nor 4a44f1cc ran, the previous pulse is retained.
        if not {'pose', 'physics_frame'} & set(self.trace):
            raw = bytearray(loop['loop_bytes'])
            raw[116:120] = struct.pack('<I', self.ended_pulse)
            loop['loop_bytes'] = bytes(raw)
        self.ended_pulse = struct.unpack_from('<I', loop['loop_bytes'], 116)[0]
        return dict(trace=list(self.trace), loop=loop, controller=self.snapshot(),
                    gates=self.gates(), flipped=self.flipped, notifications=list(self.notifications))
