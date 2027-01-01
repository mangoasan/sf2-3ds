"""Genuine ARM oracle for the sound Actions inside whole updates and frames.

Everything of sf2_move_points_oracle (the whole moves.xml loaded by the
original loader, real ModelScenes, sets, registration, observers, updates),
and then, unchanged:
  0x4a455f44 -> 0x4a4965b0  Sound        0x4a4547c4 -> 0x4a49661c  RandomSound
  0x4a45765c -> 0x4a496604  StopSound    0x4a455fa8 / 0x4a4548dc   Voice
  0x4a454930 -> 0x4a20ef80  name drawn from the generator of the selector
  0x4a44eff8  frame Actions of the current Move: gate, predicate 0x4a452640,
              temporary vector, Subject channel 4, listener 0x4a49446c
  0x4a44f244, 0x4a497304    event Actions and Trigger Actions

Boundary: the audio calls 0x4a2302e8(name, looped, volume) and
0x4a22e110(name). They record their arguments and return; file name, channel
list and the s3eSound mixer behind them are not executed. Adapters and other
fixtures are those of the imported oracle. The Voice string of each model
(attributes +0xc0) is a typed fixture: the original copies it from the Voice
attribute of a Warrior or Template.
"""
import struct
import xml.etree.ElementTree as ET

from unicorn import UC_HOOK_CODE
from unicorn.arm_const import UC_ARM_REG_LR, UC_ARM_REG_PC, UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2

from sf2_move_manager_update_oracle import RNG_STATE
from sf2_move_points_oracle import OriginalMovePoints

PLAY_SOUND, STOP_SOUND = 0x4a2302e8, 0x4a22e110
EMPTY_LOG = 0x4a454974          # return address of the empty RandomSound log
SOUND, RANDOM_SOUND, STOP = 12, 10, 13
PORTED_BODIES = {'Sound', 'RandomSound', 'StopSound'}
SOUND_BOUNDARIES = dict(
    sound=0x4a455f44, sound_apply=0x4a4965b0, sound_voice=0x4a455fa8, sound_name=0x4a455ffc, sound_looped=0x4a456004,
    sound_volume=0x4a45600c, random_sound=0x4a4547c4, random_sound_apply=0x4a49661c, random_sound_voice=0x4a4548dc,
    random_sound_name=0x4a454930, random_scaled=0x4a20ef80, random_next=0x4a20f450, stop_sound=0x4a45765c,
    stop_sound_apply=0x4a496604, stop_sound_name=0x4a4576b0, frame_actions=0x4a44eff8, frame_match=0x4a452640,
    event_actions=0x4a44f244, event_match=0x4a452668, observer_notify=0x4a202560, observer_invoke=0x4a202330,
    action_listener=0x4a49446c, trigger_delivery=0x4a497304, update=0x4a489fa0, play_sound=PLAY_SOUND, stop_call=STOP_SOUND,
)
SOUND_RANGES = ((0x4a4965b0, 0x4a496658), (0x4a455f44, 0x4a455f54), (0x4a455fa8, 0x4a456014), (0x4a4547c4, 0x4a4547d4),
                (0x4a4548dc, 0x4a4549a0), (0x4a45765c, 0x4a45766c), (0x4a4576b0, 0x4a4576b8), (0x4a20ef80, 0x4a20f008),
                (0x4a20f450, 0x4a20f480), (0x4a44eff8, 0x4a44f1cc), (0x4a452640, 0x4a452690))


class OriginalMoveSound(OriginalMovePoints):
    def __init__(self):
        self.sounds, self.empty_logs = [], 0
        super().__init__()
        self.sound_hits = dict.fromkeys(SOUND_BOUNDARIES, 0)
        for name, address in SOUND_BOUNDARIES.items():
            self.uc.hook_add(UC_HOOK_CODE, self._count_sound, user_data=name, begin=address, end=address)
        # HitEffect returns at once while the model has no hit point (+0x6d0); it
        # is not ported, so reaching it ends the original run.
        self.uc.hook_add(UC_HOOK_CODE, self._refused, user_data='HitEffect', begin=0x4a496444, end=0x4a496444)
        for address in (PLAY_SOUND, STOP_SOUND):
            self.uc.hook_add(UC_HOOK_CODE, self._audio, begin=address, end=address)
        self.sound_code = self.sound_bytes()

    def sound_bytes(self):
        return b''.join(bytes(self.uc.mem_read(a, b - a)) for a, b in SOUND_RANGES)

    def _count_sound(self, uc, address, size, name):
        self.sound_hits[name] += 1

    def _refused(self, uc, address, size, name):
        if name not in PORTED_BODIES:
            super()._refused(uc, address, size, name)

    def reset_trace(self):
        super().reset_trace()
        self.sounds = []

    def _audio(self, uc, address, size, _):
        name = self.c_name(uc.reg_read(UC_ARM_REG_R0))
        row = ('play', name, uc.reg_read(UC_ARM_REG_R1), uc.reg_read(UC_ARM_REG_R2)) if address == PLAY_SOUND else \
            ('stop', name, 0, 0)
        self.sounds.append(row)
        self.notes.append(row)          # one sequence with the final model listeners
        uc.reg_write(UC_ARM_REG_R0, 0x5a5a5a5a)
        uc.reg_write(UC_ARM_REG_PC, uc.reg_read(UC_ARM_REG_LR))

    def c_name(self, pointer):
        data = bytearray()
        while (byte := self.uc.mem_read(pointer + len(data), 1)[0]):
            data.append(byte)
        return bytes(data)

    def error(self, uc, address, size, context):
        if address == 0x4a1d5570 and uc.reg_read(UC_ARM_REG_LR) == EMPTY_LOG:
            self.empty_logs += 1
            uc.reg_write(UC_ARM_REG_PC, EMPTY_LOG)
            return
        super().error(uc, address, size, context)

    # ------------------------------------------------------------ views
    def read_sound(self, pointer):
        """Payload of one real Sound, RandomSound or StopSound object."""
        kind = self.read32(pointer + 0xc)
        if kind == 3:
            return dict(voice=b'', any_voice=0, names=[self.text(pointer + 0x1c)], volume=0, looped=0)
        out = dict(any_voice=self.uc.mem_read(pointer + 0x28, 1)[0], voice=self.text(pointer + 0x2c), volume=0, looped=0)
        if kind == 2:
            out.update(names=[self.text(pointer + 0x1c)], volume=self.read32(pointer + 0x3c),
                       looped=self.uc.mem_read(pointer + 0x38, 1)[0])
        elif kind == 4:
            out['names'] = self.texts(pointer + 0x1c)
        else:
            raise RuntimeError(f'not a sound Action: type {kind}')
        return out

    # ------------------------------------------------------------ fixtures
    def build_actions(self, text):
        """Fixture Actions through the real parser and factory, in the arena
        that is never reused."""
        self.arena = self.run_arena
        try:
            return [p for _, p in self.parse_actions([ET.fromstring(f'<Actions>{text}</Actions>')])[0]]
        finally:
            self.run_arena, self.arena = self.arena, None

    def set_voice(self, i, voice):
        self.uc.mem_write(self.read32(self.obj(i) + 0x1f4) + 0xc0, self.fixture_string(voice))

    # ------------------------------------------------------------ runs
    def traced(self, seed, address, *args):
        """One genuine call with a fresh trace; returns the generator state."""
        if self.sound_bytes() != self.sound_code:
            raise RuntimeError('sound code modified')
        self.notes, self.sounds = [], []
        self.put32(RNG_STATE, seed)
        self._run(address, *args)
        return self.read32(RNG_STATE)

    def run_frame(self, i, seed, move, first, working, physics, changed=1, boundary=1):
        """0x4a44eff8 on ModelAnimation of model i."""
        anim = self.obj(i) + 0x2000
        self.put32(anim + 0x20, move)
        self.put32(anim + 0x60, first)
        self.put32(anim + 0x6c, working)
        if self.uc.mem_read(move + 0x99, 1)[0] != physics:
            raise RuntimeError('physics byte of the Move')
        self.uc.mem_write(anim + 0x52, bytes([changed, boundary]))
        state = self.traced(seed, 0x4a44eff8, anim)
        return state, self.uc.mem_read(anim + 0x52, 1)[0]
