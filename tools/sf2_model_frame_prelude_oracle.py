"""Unchanged frame prelude + pose-gated block of ModelObject::update 0x4a49b21c.

Internal range 0x4a49b284..0x4a49b308 (out-of-line arms 0x4a49b378..0x4a49b380,
0x4a49b380..0x4a49b3c4 and 0x4a49b410..0x4a49b420):

  4a49b284: model+0x6f8 = 0; if !model+0x4dc && (int)model+0x65c >= 0:
  4a49b2a4:     if model+0x65c == 0: 4a49aff0(model)      (stop: not ported)
  4a49b2b4:     model+0x65c -= 1
  4a49b2bc: model+0x670 = max-clamped(model+0x670 - *(4a6b1db0()+4))
  4a49b2f0: 4a49567c(model)  -> 4a49f934, node x scan, b 4a49f404(visual, lo, hi)
  4a49b2f8: pose-gated block (sf2_model_frame_oracle)
  4a49b308: (stop)

The oracle enters at 4a49b284 with r4 = ModelObject as the only live-in
(other general registers and LR poisoned, SP a real stack) and stops at
4a49b308; a state that would call 4a49aff0 stops at its entry instead.
Fixtures (all written before entry, never replaced by hooks):
  * ModelObject +0x4dc, +0x6f8, +0x65c, +0x670, +0x260, +0x264;
  * the node vector of the ModelScene embedded at +0x3f8 (+0x414/+0x418)
    aliases the node vector of the genuine pose-loop ModelScene (the same
    nodes the pose loop writes);
  * the function-local static of 4a6b1db0 is marked constructed (guard word
    0x4a90cddc bit 0) and its word +4 holds the frame time; the getter itself
    runs unchanged;
  * the visual object (+0x628) owns the physics byte +0x24 and the bounds
    +0x10/+0x14 written by the genuine 4a49f404.
"""
import struct

from unicorn import UC_HOOK_CODE, UcError
from unicorn.arm_const import (
    UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3, UC_ARM_REG_R4,
    UC_ARM_REG_R5, UC_ARM_REG_R6, UC_ARM_REG_R7, UC_ARM_REG_R8, UC_ARM_REG_R9,
    UC_ARM_REG_R10, UC_ARM_REG_R11, UC_ARM_REG_R12, UC_ARM_REG_LR, UC_ARM_REG_SP,
    UC_ARM_REG_PC, UC_ARM_REG_FPSCR,
)

from sf2_model_frame_oracle import (OriginalModelFrame, BLOCK_RANGES as POSE_RANGES, TERMINAL,
                                    CONTROLLER_OFFSET, CONTROLLER_SIZE, SETTINGS_ACCEPT, VISUAL_PHYSICS)

PRELUDE_ENTRY = 0x4a49b284
IDLE_START = 0x4a49aff0
# The third range is the 0.0f literal loaded by 4a49b378.
PRELUDE_RANGES = ((0x4a49b284, 0x4a49b2f8), (0x4a49b378, 0x4a49b380), (0x4a49b420, 0x4a49b424))
BOUNDS_RANGE = (0x4a49567c, 0x4a495730)
CORE_RANGES = PRELUDE_RANGES + (BOUNDS_RANGE,) + POSE_RANGES + ((0x4a6b1db0, 0x4a6b1dd8),
                                                                     (0x4a49f404, 0x4a49f410))
PRELUDE_BOUNDARIES = {
    'frame_prelude': PRELUDE_ENTRY, 'frame_time': 0x4a6b1db0, 'part_bounds': 0x4a49567c,
    'scene_nodes': 0x4a49d7f0, 'node_position': 0x4a48c3b4, 'visual_bounds': 0x4a49f404,
    'pose_block': 0x4a49b2f8,
}
FRAME_TIME_GUARD, FRAME_TIME_OBJECT = 0x4a90cddc, 0x4a90cde0
M_IDLE_ANIM, M_KEY_LATCH, M_COUNTDOWN, M_FADE = 0x4dc, 0x6f8, 0x65c, 0x670
M_LIMIT_MIN, M_LIMIT_MAX, M_NODES = 0x260, 0x264, 0x3f8 + 0x1c
V_BOUND_MIN, V_BOUND_MAX = 0x10, 0x14
MODEL_WRITES = (M_KEY_LATCH, M_COUNTDOWN, M_COUNTDOWN + 1, M_COUNTDOWN + 2, M_COUNTDOWN + 3,
                M_FADE, M_FADE + 1, M_FADE + 2, M_FADE + 3)


class OriginalModelFramePrelude(OriginalModelFrame):
    def __init__(self):
        super().__init__()
        self.core_code = b''.join(bytes(self.uc.mem_read(lo, hi - lo)) for lo, hi in CORE_RANGES)
        self.prelude_hits = dict.fromkeys(PRELUDE_BOUNDARIES, 0)
        self.prelude_hits.update(idle_start_stop=0, core_terminal=0)
        for name, address in PRELUDE_BOUNDARIES.items():
            self.uc.hook_add(UC_HOOK_CODE, self._count_prelude, user_data=name, begin=address, end=address)
        self.uc.hook_add(UC_HOOK_CODE, self._observe_time, begin=0x4a6b1db0, end=0x4a6b1db0)
        self.uc.hook_add(UC_HOOK_CODE, self._observe_bounds_query, begin=0x4a49f934, end=0x4a49f934)
        self.uc.hook_add(UC_HOOK_CODE, self._observe_bounds_write, begin=0x4a49f404, end=0x4a49f404)
        self.prelude_trace = []

    def _count_prelude(self, uc, address, size, name):
        self.prelude_hits[name] += 1

    def _observe_time(self, uc, address, size, user_data):
        if self.tracing:
            lr = self.reg32_read(UC_ARM_REG_LR)
            if lr not in (0x4a49b2c8, 0x4a49b2e4):
                raise RuntimeError(f'Unexpected frame-time caller {lr:#x}')
            self.prelude_trace.append('frame_time')

    def _observe_bounds_query(self, uc, address, size, user_data):
        if self.tracing and self.reg32_read(UC_ARM_REG_LR) == 0x4a495690:
            if self.reg32_read(UC_ARM_REG_R0) != self.VISUAL:
                raise RuntimeError('Unexpected 4a49567c physics query argument')
            self.prelude_trace.append('bounds_query')

    def _observe_bounds_write(self, uc, address, size, user_data):
        if self.tracing:
            if self.reg32_read(UC_ARM_REG_R0) != self.VISUAL or self.reg32_read(UC_ARM_REG_LR) != 0x4a49b2f8:
                raise RuntimeError('Unexpected 4a49f404 call')
            self.prelude_trace.append('bounds_write')

    def prepare_prelude(self):
        """Fixtures beyond prepare_model; must follow it."""
        n_begin, n_end = struct.unpack('<2I', self.uc.mem_read(self.SCENE_ADDR + 0x1c, 8))
        self.uc.mem_write(self.MODEL + M_NODES, struct.pack('<2I', n_begin, n_end))
        self.uc.mem_write(FRAME_TIME_GUARD, struct.pack('<I', 1))

    def set_prelude(self, idle_animation, key_latch, countdown, fade_bits, limit_min_bits, limit_max_bits,
                    bound_min_bits, bound_max_bits, frame_time_bits):
        m, v = self.MODEL, self.VISUAL
        self.uc.mem_write(m + M_IDLE_ANIM, bytes([idle_animation]))
        self.uc.mem_write(m + M_KEY_LATCH, bytes([key_latch]))
        self.uc.mem_write(m + M_COUNTDOWN, struct.pack('<i', countdown))
        self.uc.mem_write(m + M_FADE, struct.pack('<I', fade_bits))
        self.uc.mem_write(m + M_LIMIT_MIN, struct.pack('<2I', limit_min_bits, limit_max_bits))
        self.uc.mem_write(v + V_BOUND_MIN, struct.pack('<2I', bound_min_bits, bound_max_bits))
        self.uc.mem_write(FRAME_TIME_OBJECT + 4, struct.pack('<I', frame_time_bits))

    def prelude_state(self):
        m, v = self.MODEL, self.VISUAL
        countdown, = struct.unpack('<i', self.uc.mem_read(m + M_COUNTDOWN, 4))
        fade, = struct.unpack('<I', self.uc.mem_read(m + M_FADE, 4))
        lo, hi = struct.unpack('<2I', self.uc.mem_read(m + M_LIMIT_MIN, 8))
        bmin, bmax = struct.unpack('<2I', self.uc.mem_read(v + V_BOUND_MIN, 8))
        return [countdown, fade, lo, hi, bmin, bmax, self.uc.mem_read(m + M_IDLE_ANIM, 1)[0],
                self.uc.mem_read(m + M_KEY_LATCH, 1)[0]]

    def node_x(self):
        n_begin, n_end = struct.unpack('<2I', self.uc.mem_read(self.MODEL + M_NODES, 8))
        return [bytes(self.uc.mem_read(self.read32(p) + 0x0c, 4)) for p in range(n_begin, n_end, 4)]

    def _enter(self, stop):
        current = b''.join(bytes(self.uc.mem_read(lo, hi - lo)) for lo, hi in CORE_RANGES)
        if current != self.core_code:
            raise RuntimeError('Core code modified')
        poison = 0xfeed0000 | (self.prelude_hits['frame_prelude'] & 0xffff)
        for reg in (UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3, UC_ARM_REG_R5,
                    UC_ARM_REG_R6, UC_ARM_REG_R7, UC_ARM_REG_R8, UC_ARM_REG_R9, UC_ARM_REG_R10,
                    UC_ARM_REG_R11, UC_ARM_REG_R12, UC_ARM_REG_LR):
            self.reg32_write(reg, poison)
        self.reg32_write(UC_ARM_REG_R4, self.MODEL)
        self.reg32_write(UC_ARM_REG_SP, self.STACK)
        self.reg32_write(UC_ARM_REG_FPSCR, 0)
        self.trace, self.prelude_trace, self.notifications, self.tracing = [], [], [], True
        try:
            self.uc.emu_start(PRELUDE_ENTRY, stop, count=100_000_000)
        except UcError as error:
            raise RuntimeError(f'Model frame core faulted: {error}')
        finally:
            self.tracing = False
        if self.reg32_read(UC_ARM_REG_PC) != stop:
            raise RuntimeError(f'Model frame core did not reach {stop:#x}')
        if self.reg32_read(UC_ARM_REG_R4) != self.MODEL:
            raise RuntimeError('ModelObject live-in clobbered')

    def probe_idle_start(self):
        """A zero countdown with +0x4dc clear: the genuine code reaches 4a49aff0.

        Returns the ModelObject writes made before the stop; the caller's state
        is restored afterwards so it stays aligned with the portable refusal."""
        model_before = bytes(self.uc.mem_read(self.MODEL, self.MODEL_SIZE))
        visual_before = bytes(self.uc.mem_read(self.VISUAL, 0x80))
        self._enter(IDLE_START)
        if self.reg32_read(UC_ARM_REG_R0) != self.MODEL or self.reg32_read(UC_ARM_REG_LR) != 0x4a49b2b0:
            raise RuntimeError('4a49aff0 reached with an unexpected call frame')
        if self.trace or self.prelude_trace:
            raise RuntimeError('Calls before 4a49aff0')
        model_after = bytes(self.uc.mem_read(self.MODEL, self.MODEL_SIZE))
        writes = {i: model_after[i] for i in range(self.MODEL_SIZE) if model_after[i] != model_before[i]}
        if bytes(self.uc.mem_read(self.VISUAL, 0x80)) != visual_before:
            raise RuntimeError('Visual object written before 4a49aff0')
        self.uc.mem_write(self.MODEL, model_before)
        self.prelude_hits['idle_start_stop'] += 1
        return writes

    def run_core(self, factor, wall_cfg, suppressed, rearm_count=0, flip=(0, 0)):
        self.events.clear()
        self.action_executions.clear()
        self.rearm_remaining = rearm_count
        self.flip, self.flipped = flip, False
        self.uc.mem_write(0x4a8f414c, struct.pack('<I', factor))
        model_before = bytearray(self.uc.mem_read(self.MODEL, self.MODEL_SIZE))
        settings_before = bytearray(self.uc.mem_read(self.SETTINGS, 0x200))
        visual_before = bytearray(self.uc.mem_read(self.VISUAL, 0x80))
        time_before = bytes(self.uc.mem_read(FRAME_TIME_GUARD, 0x40))
        self._enter(TERMINAL)
        if self.reg32_read(UC_ARM_REG_SP) != self.STACK:
            raise RuntimeError('Stack pointer clobbered')
        self.prelude_hits['core_terminal'] += 1
        model_after = bytearray(self.uc.mem_read(self.MODEL, self.MODEL_SIZE))
        lo, hi = CONTROLLER_OFFSET, CONTROLLER_OFFSET + CONTROLLER_SIZE
        model_after[lo:hi] = model_before[lo:hi]
        for offset in MODEL_WRITES:
            model_after[offset] = model_before[offset]
        if model_after != model_before:
            raise RuntimeError('Core wrote ModelObject fields outside +0x6f8/+0x65c/+0x670/controller')
        settings_after = bytearray(self.uc.mem_read(self.SETTINGS, 0x200))
        visual_after = bytearray(self.uc.mem_read(self.VISUAL, 0x80))
        settings_after[SETTINGS_ACCEPT] = settings_before[SETTINGS_ACCEPT]
        visual_after[VISUAL_PHYSICS] = visual_before[VISUAL_PHYSICS]
        visual_after[V_BOUND_MIN:V_BOUND_MAX + 4] = visual_before[V_BOUND_MIN:V_BOUND_MAX + 4]
        if settings_after != settings_before or visual_after != visual_before:
            raise RuntimeError('Core wrote settings/visual fixture fields')
        if bytes(self.uc.mem_read(FRAME_TIME_GUARD, 0x40)) != time_before:
            raise RuntimeError('Frame-time static written')
        loop = self._snapshot(wall_cfg, suppressed)
        if not {'pose', 'physics_frame'} & set(self.trace):
            raw = bytearray(loop['loop_bytes'])
            raw[116:120] = struct.pack('<I', self.ended_pulse)
            loop['loop_bytes'] = bytes(raw)
        self.ended_pulse = struct.unpack_from('<I', loop['loop_bytes'], 116)[0]
        return dict(trace=list(self.trace), prelude_trace=list(self.prelude_trace), prelude=self.prelude_state(),
                    loop=loop, controller=self.snapshot(), gates=self.gates(), flipped=self.flipped,
                    notifications=list(self.notifications))
