"""Genuine ARM oracle for the deferred-Move path of ModelObject::update.

Unchanged original code from the function entry 0x4a49b21c to 0x4a49b308:

  4a49b228  +0x218 != 0 -> 4a4950d4 ...                 (stop: not ported)
  4a49b3c4  0x4a494c18(model):
  4a494c20      +0x708 == 0 -> return 0
  4a494c34      0x4a49f934(+0x628) ? 0x4a49f924(+0x628)  (byte +0x24, word +0x34)
  4a494c60      blx vtable+0xc = 0x4a4940bc(model, +0x708, +0x70c, byte +0x714, [sp] +0x718):
  4a4940d8          *(+0x1f4)+0x108 == 0 or 0x4a49f934 -> return 0
  4a494100          r2 == 0 -> 0x4a44efb0(+0x630)         (sxtb +0x54)
  4a494124          0x4a48a3b0(+0x62c)                    (word +0x24 = 0)
  4a49414c          0x4a1d54f4 "Play: %s (%s)"            (log, recorded and skipped)
  4a494170          0x4a4511a4(+0x630, move, sign, move+0x9c ^ 1, resume, frame)
  4a494c64      r0 == 0 -> return 1; else clear +0x708..+0x718 and return r0
  4a49b3cc  r0 == 0 && byte +0x6f8 && *(0x4a44efd8(+0x630))+0x99
                -> 4a4a0bd0 ...                          (stop: not ported)
  4a49b284  prelude + pose-gated block (sf2_model_frame_prelude_oracle)
  4a49b308  (stop)

The ModelObject is the pose-loop fixture's observer object; its word +0 is
the genuine ModelObject vtable 0x4a8d1680, so the virtual call executes the
real 0x4a4940bc. ModelAnimation +0x630 is the genuine pose-loop fixture with
channel 0 registered (play oracle); Moves are loaded by 0x4a46ab60 with the
typed Move/MoveInfo fixtures of sf2_model_animation_play_oracle plus byte
+0x9c. Fixtures owned by the caller (written before entry, never replaced
by hooks): ModelObject +0x218/+0x708..+0x718/+0x6f8 and the prelude fields,
the settings object +0x1f4 (+0x108, +0x8f, +0x8d read by the log selector),
the visual object +0x628 (+0x24, +0x34, +0x10/+0x14) and the member object
+0x62c (+0x24). The oracle enters with r0 = ModelObject, other registers and
LR poisoned and a real stack.
"""
import struct

from unicorn import UC_HOOK_CODE, UcError
from unicorn.arm_const import (
    UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3, UC_ARM_REG_R4,
    UC_ARM_REG_R5, UC_ARM_REG_R6, UC_ARM_REG_R7, UC_ARM_REG_R8, UC_ARM_REG_R9,
    UC_ARM_REG_R10, UC_ARM_REG_R11, UC_ARM_REG_R12, UC_ARM_REG_LR, UC_ARM_REG_SP,
    UC_ARM_REG_PC, UC_ARM_REG_FPSCR,
)

from sf2_model_animation_play_oracle import OriginalModelAnimationPlay, PLAY_RANGE
from sf2_model_frame_oracle import CONTROLLER_OFFSET, CONTROLLER_SIZE, SETTINGS_ACCEPT, VISUAL_PHYSICS
from sf2_model_frame_prelude_oracle import (OriginalModelFramePrelude, CORE_RANGES, IDLE_START, TERMINAL,
                                            FRAME_TIME_GUARD, M_KEY_LATCH, MODEL_WRITES as PRELUDE_WRITES,
                                            V_BOUND_MIN, V_BOUND_MAX)

UPDATE_ENTRY = 0x4a49b21c
TRANSITION_STOP = 0x4a4950d4
PRELUDE_START = 0x4a49b284
LATCH_STOP = 0x4a4a0bd0
MODEL_VTABLE = 0x4a8d1680
HEAD_RANGES = ((0x4a49b21c, 0x4a49b234), (0x4a49b3c4, 0x4a49b410))
PATH_RANGES = (
    (0x4a494c18, 0x4a494c9c),   # 0x4a494c18 with its out-of-line 0x4a49f924 arm
    (0x4a4940bc, 0x4a494194),   # 0x4a4940bc with literals
    (0x4a49f924, 0x4a49f93c),   # 0x4a49f924 / 0x4a49f934
    (0x4a44efb0, 0x4a44efbc),   # 0x4a44efb0
    (0x4a48a3b0, 0x4a48a3bc),   # 0x4a48a3b0
    (0x4a44efd8, 0x4a44efe0),   # 0x4a44efd8
    (MODEL_VTABLE + 0xc, MODEL_VTABLE + 0x10),
)
UPDATE_RANGES = HEAD_RANGES + PATH_RANGES + CORE_RANGES + (PLAY_RANGE,)
UPDATE_BOUNDARIES = {
    'update_entry': UPDATE_ENTRY, 'pending_play': 0x4a494c18, 'model_play_virtual': 0x4a4940bc,
    'physics_clear': 0x4a49f924, 'sign_getter': 0x4a44efb0, 'member_clear': 0x4a48a3b0,
    'current_move_getter': 0x4a44efd8, 'animation_play': 0x4a4511a4, 'frame_prelude': 0x4a49b284,
}
# (callee, return address) -> trace name
CALL_SITES = {
    (0x4a494c18, 0x4a49b3c8): 'pending',
    (0x4a49f924, 0x4a494c98): 'physics_clear',
    (0x4a4940bc, 0x4a494c64): 'virtual',
    (0x4a44efb0, 0x4a49411c): 'default_sign',
    (0x4a48a3b0, 0x4a494128): 'member_clear',
    (0x4a4511a4, 0x4a494174): 'play',
    (0x4a44efd8, 0x4a49b3e4): 'current_move',
}
PLAY_LOG_RETURN = 0x4a494150
M_TRANSITION, M_PENDING, M_VTABLE = 0x218, 0x708, 0x0
SETTINGS_PLAYER = 0x8d
VISUAL_WORD_34 = 0x34
MEMBER_WORD_24 = 0x24
MODEL_WRITES = tuple(range(M_PENDING, M_PENDING + 20)) + PRELUDE_WRITES


class OriginalModelUpdatePlay(OriginalModelAnimationPlay, OriginalModelFramePrelude):
    MEMBER = 0x10061600
    MEMBER_SIZE = 0x40

    def __init__(self):
        super().__init__()
        self.update_code = b''.join(bytes(self.uc.mem_read(lo, hi - lo)) for lo, hi in UPDATE_RANGES)
        self.update_hits = dict.fromkeys(UPDATE_BOUNDARIES, 0)
        self.update_hits.update(transition_stop=0, latch_stop=0, idle_stop=0, update_terminal=0,
                                pending_terminal=0, direct_virtual=0)
        for name, address in UPDATE_BOUNDARIES.items():
            self.uc.hook_add(UC_HOOK_CODE, self._count_update, user_data=name, begin=address, end=address)
        for callee in {c for c, _ in CALL_SITES}:
            self.uc.hook_add(UC_HOOK_CODE, self._observe_path, begin=callee, end=callee)
        self.uc.hook_add(UC_HOOK_CODE, self._observe_pending_return, begin=0x4a49b3c8, end=0x4a49b3c8)
        self.path_trace = []
        self.play_args = None
        self.pending_return = None

    def _observe_pending_return(self, uc, address, size, user_data):
        if self.tracing:
            self.pending_return = self.reg32_read(UC_ARM_REG_R0)

    def _count_update(self, uc, address, size, name):
        self.update_hits[name] += 1

    def _observe_path(self, uc, address, size, user_data):
        if not self.tracing:
            return
        lr = self.reg32_read(UC_ARM_REG_LR)
        name = CALL_SITES.get((address, lr))
        if name is None:
            return
        r0 = self.reg32_read(UC_ARM_REG_R0)
        expected = dict(pending=self.MODEL, physics_clear=self.VISUAL, virtual=self.MODEL,
                        default_sign=self.PB_ADDR, member_clear=self.MEMBER, play=self.PB_ADDR,
                        current_move=self.PB_ADDR)[name]
        if r0 != expected:
            raise RuntimeError(f'Unexpected argument {r0:#x} for {name}')
        if name == 'play':
            sp = self.reg32_read(UC_ARM_REG_SP)
            resume, frame = struct.unpack('<2I', self.uc.mem_read(sp, 8))
            self.play_args = (self.reg32_read(UC_ARM_REG_R1), self.reg32_read(UC_ARM_REG_R2),
                              self.reg32_read(UC_ARM_REG_R3), resume, frame)
        self.path_trace.append(name)

    def error(self, uc, address, size, context):
        if address == 0x4a1d54f4 and uc.reg_read(UC_ARM_REG_LR) == PLAY_LOG_RETURN:
            if not self.tracing:
                raise RuntimeError('Play log outside a traced call')
            self.diagnostics.append('play_log')
            self.path_trace.append('play_log')
            uc.reg_write(UC_ARM_REG_PC, PLAY_LOG_RETURN)
            return
        super().error(uc, address, size, context)

    def prepare_update(self):
        """ModelObject fixtures beyond prepare_model/prepare_prelude; must follow them."""
        self.uc.mem_write(self.MODEL + M_VTABLE, struct.pack('<I', MODEL_VTABLE))
        self.uc.mem_write(self.MEMBER, b'\x3c' * self.MEMBER_SIZE)
        self.uc.mem_write(self.MODEL + 0x62c, struct.pack('<I', self.MEMBER))
        self.uc.mem_write(self.MODEL + M_TRANSITION, bytes(12))
        self.set_pending(0, 0, 0, 0, -1)

    def set_pending(self, move, sign, word_710, resume, frame):
        self.uc.mem_write(self.MODEL + M_PENDING, struct.pack('<3IBxxxi', move, sign, word_710, resume, frame))

    def set_members(self, visual_word_34, member_word_24):
        self.uc.mem_write(self.VISUAL + VISUAL_WORD_34, struct.pack('<I', visual_word_34))
        self.uc.mem_write(self.MEMBER + MEMBER_WORD_24, struct.pack('<I', member_word_24))

    def set_transition(self, move):
        self.uc.mem_write(self.MODEL + M_TRANSITION, struct.pack('<I', move))

    def set_player_byte(self, value):
        self.uc.mem_write(self.SETTINGS + SETTINGS_PLAYER, bytes([value]))

    def pending_state(self):
        move, sign, word_710, resume, frame = struct.unpack(
            '<3IB3xi', self.uc.mem_read(self.MODEL + M_PENDING, 20))
        return [self.move_ids.get(move, move), sign, word_710, resume, frame]

    def members_state(self):
        return [self.read32(self.VISUAL + VISUAL_WORD_34), self.read32(self.MEMBER + MEMBER_WORD_24)]

    def _check_code(self):
        current = b''.join(bytes(self.uc.mem_read(lo, hi - lo)) for lo, hi in UPDATE_RANGES)
        if current != self.update_code:
            raise RuntimeError('Update path code modified')
        if self.read32(MODEL_VTABLE + 0xc) != 0x4a4940bc or self.read32(self.MODEL) != MODEL_VTABLE:
            raise RuntimeError('ModelObject vtable fixture broken')

    def _enter(self, stop):
        self._check_code()
        poison = 0xdead0000 | (self.update_hits['update_entry'] & 0xffff)
        for reg in (UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3, UC_ARM_REG_R4, UC_ARM_REG_R5,
                    UC_ARM_REG_R6, UC_ARM_REG_R7, UC_ARM_REG_R8, UC_ARM_REG_R9, UC_ARM_REG_R10,
                    UC_ARM_REG_R11, UC_ARM_REG_R12, UC_ARM_REG_LR):
            self.reg32_write(reg, poison)
        self.reg32_write(UC_ARM_REG_R0, self.MODEL)
        self.reg32_write(UC_ARM_REG_SP, self.STACK)
        self.reg32_write(UC_ARM_REG_FPSCR, 0)
        self.trace, self.prelude_trace, self.path_trace, self.notifications = [], [], [], []
        self.diagnostics, self.play_args, self.pending_return, self.tracing = [], None, None, True
        # Unicorn embeds the `until` exit when a block is translated: a block
        # cached under another stop address would run past this one.
        self.uc.ctl_flush_tb()
        try:
            self.uc.emu_start(UPDATE_ENTRY, stop, count=200_000_000)
        except UcError as error:
            raise RuntimeError(f'ModelObject update faulted: {error}')
        finally:
            self.tracing = False
        if self.reg32_read(UC_ARM_REG_PC) != stop:
            raise RuntimeError(f'ModelObject update did not reach {stop:#x}')

    def _fixture_bytes(self):
        return (bytearray(self.uc.mem_read(self.MODEL, self.MODEL_SIZE)),
                bytearray(self.uc.mem_read(self.SETTINGS, 0x200)),
                bytearray(self.uc.mem_read(self.VISUAL, 0x80)),
                bytearray(self.uc.mem_read(self.MEMBER, self.MEMBER_SIZE)),
                bytes(self.uc.mem_read(self.PB_ADDR, 0x130)))

    def probe_stop(self, kind):
        """+0x218 (0x4a4950d4) or the +0x6f8 physics arm (0x4a4a0bd0): no fixture write before."""
        stop, lr, r0 = dict(transition=(TRANSITION_STOP, 0x4a49b248, self.MODEL),
                            latch=(LATCH_STOP, 0x4a49b404, self.read32(self.MODEL + 0x624)))[kind]
        before = self._fixture_bytes()
        self.events.clear()
        self._enter(stop)
        if self.reg32_read(UC_ARM_REG_LR) != lr or self.reg32_read(UC_ARM_REG_R0) != r0:
            raise RuntimeError(f'{kind} stop reached with an unexpected call frame')
        if self._fixture_bytes() != before or self.events or self.diagnostics:
            raise RuntimeError(f'Writes or notifications before the {kind} stop')
        self.update_hits[kind + '_stop'] += 1
        return list(self.path_trace)

    def probe_idle_after_play(self):
        """Zero idle countdown: the genuine code plays the deferred Move first and then
        reaches 0x4a49aff0. The state is left as the original made it (the caller
        ends the scenario)."""
        self.events.clear()
        self._enter(IDLE_START)
        if self.reg32_read(UC_ARM_REG_R0) != self.MODEL or self.reg32_read(UC_ARM_REG_LR) != 0x4a49b2b0:
            raise RuntimeError('4a49aff0 reached with an unexpected call frame')
        self.update_hits['idle_stop'] += 1
        return list(self.path_trace)

    def run_update(self, factor, interval_map, rearm_count=0, flip=(0, 0)):
        self.events.clear()
        self.action_executions.clear()
        self.rearm_remaining = rearm_count
        self.flip, self.flipped = flip, False
        self.uc.mem_write(0x4a8f414c, struct.pack('<I', factor))
        model_before, settings_before, visual_before, member_before, _ = self._fixture_bytes()
        time_before = bytes(self.uc.mem_read(FRAME_TIME_GUARD, 0x40))
        self._enter(TERMINAL)
        if self.reg32_read(UC_ARM_REG_R4) != self.MODEL or self.reg32_read(UC_ARM_REG_SP) != self.STACK - 0x18:
            raise RuntimeError('ModelObject live-in or stack frame clobbered')
        self.update_hits['update_terminal'] += 1
        model_after, settings_after, visual_after, member_after, _ = self._fixture_bytes()
        lo, hi = CONTROLLER_OFFSET, CONTROLLER_OFFSET + CONTROLLER_SIZE
        model_after[lo:hi] = model_before[lo:hi]
        for offset in MODEL_WRITES:
            model_after[offset] = model_before[offset]
        if model_after != model_before:
            raise RuntimeError('Update wrote ModelObject fields outside the expected set')
        settings_after[SETTINGS_ACCEPT] = settings_before[SETTINGS_ACCEPT]
        visual_after[VISUAL_PHYSICS] = visual_before[VISUAL_PHYSICS]
        visual_after[VISUAL_WORD_34:VISUAL_WORD_34 + 4] = visual_before[VISUAL_WORD_34:VISUAL_WORD_34 + 4]
        visual_after[V_BOUND_MIN:V_BOUND_MAX + 4] = visual_before[V_BOUND_MIN:V_BOUND_MAX + 4]
        member_after[MEMBER_WORD_24:MEMBER_WORD_24 + 4] = member_before[MEMBER_WORD_24:MEMBER_WORD_24 + 4]
        if settings_after != settings_before or visual_after != visual_before or member_after != member_before:
            raise RuntimeError('Update wrote settings/visual/member fixture fields')
        if bytes(self.uc.mem_read(FRAME_TIME_GUARD, 0x40)) != time_before:
            raise RuntimeError('Frame-time static written')
        return self._observed(interval_map)

    def run_pending_only(self, interval_map):
        """0x4a49b21c entry up to the prelude 0x4a49b284 (the 0x4a494c18 part only)."""
        self.events.clear()
        self.action_executions.clear()
        model_before, settings_before, visual_before, member_before, _ = self._fixture_bytes()
        self._enter(PRELUDE_START)
        if self.reg32_read(UC_ARM_REG_R4) != self.MODEL or self.reg32_read(UC_ARM_REG_SP) != self.STACK - 0x18:
            raise RuntimeError('ModelObject live-in or stack frame clobbered')
        self.update_hits['pending_terminal'] += 1
        model_after, settings_after, visual_after, member_after, _ = self._fixture_bytes()
        model_after[M_PENDING:M_PENDING + 20] = model_before[M_PENDING:M_PENDING + 20]
        visual_after[VISUAL_PHYSICS] = visual_before[VISUAL_PHYSICS]
        visual_after[VISUAL_WORD_34:VISUAL_WORD_34 + 4] = visual_before[VISUAL_WORD_34:VISUAL_WORD_34 + 4]
        member_after[MEMBER_WORD_24:MEMBER_WORD_24 + 4] = member_before[MEMBER_WORD_24:MEMBER_WORD_24 + 4]
        if (model_after != model_before or settings_after != settings_before or visual_after != visual_before or
                member_after != member_before):
            raise RuntimeError('0x4a494c18 wrote fixture fields outside the expected set')
        return self._observed(interval_map)

    def run_virtual(self, move, sign, resume, frame, interval_map):
        """The virtual 0x4a4940bc called directly (as 0x4a4a1138 does)."""
        self._check_code()
        self.events.clear()
        self.action_executions.clear()
        self.trace, self.prelude_trace, self.path_trace, self.notifications = [], [], [], []
        self.diagnostics, self.play_args, self.tracing = [], None, True
        try:
            ret = self.call(0x4a4940bc, self.MODEL, move, sign & 0xffffffff, resume & 0xffffffff,
                            frame & 0xffffffff)
        finally:
            self.tracing = False
        self.update_hits['direct_virtual'] += 1
        out = self._observed(interval_map)
        out['returned'] = ret
        return out

    def _observed(self, interval_map):
        out = self.state(interval_map)
        out.update(path_trace=list(self.path_trace), trace=list(self.trace),
                   prelude_trace=list(self.prelude_trace), prelude=self.prelude_state(),
                   pending=self.pending_state(), members=self.members_state(), gates=self.gates(),
                   controller=self.snapshot(), notifications=list(self.notifications),
                   diagnostics=list(self.diagnostics), play_args=self.play_args, flipped=self.flipped,
                   pending_return=self.pending_return)
        return out
