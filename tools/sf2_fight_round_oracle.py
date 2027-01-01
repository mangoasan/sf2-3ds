"""Genuine ARM oracle for the rounds of a fight.

Everything of sf2_fight_hit_oracle, and the Fight update 0x4a4165f4 now runs
from its entry to its return, so these run unchanged and whole inside it:
  0x4a4162c4  end of a round: death or time, winner, results, next round or end
  0x4a409f04, 0x4a408b9c, 0x4a415f98, 0x4a40ba9c   its tail calls
  0x4a409e4c  round stage: Fight +0x134, models +0x154/+0x210, event 1
  0x4a40b66c, 0x4a495a3c   both fighters moved to the camera
  0x4a40c948, 0x4a49b4f0, 0x4a49b424, 0x4a493b30, 0x4a409154, 0x4a49722c
              the fighters of the next round, read again from their XML files
  0x4a40a0e4, 0x4a409dbc, 0x4a494c9c   slow motion
  0x4a3fe5e4, 0x4a406854, 0x4a2547c0, 0x4a254224   the round timer
the Fight listeners of a model, registered before the MoveManager as 0x4a40a448
does: 0x4a407f34 (0), 0x4a40a1d0 (1), 0x4a40e964 (2), 0x4a40ebe4 (3),
0x4a40eff8 (4); and the labels "ROUND n" and "FIGHT":
  0x4a199260 -> 0x4a199230 -> 0x4a3fe134 -> 0x4a416204 -> stage 1, or
  0x4a40a010 -> stage 2 with the key pressed during the stances.

Order of one picture, from 0x4a416f4c (slot 0x15c, draw) and 0x4a0296dc (a
node draws itself, then its children): Fight update, camera target
0x4a4959c8, frame counter +0x224, label timer.

Adapters and boundaries:
  - 0x4a1e5d10 opens a model file: the bytes go through the genuine pugixml
    reader 0x4a23a0cc;
  - functions that only draw or keep statistics return at once (SCREEN);
  - labels 0x4a400268, 0x4a3fe6dc, 0x4a3feb88, 0x4a3fe704 write their state, start the genuine
    timer with the number of frames measured in their own code, and draw nothing;
  - 0x4a414e54 returns at once: it puts on the same equipment again and reads
    the rules of the battle, there are none;
  - slot 0x24 of ModelInfo (attributes computed again) returns at once.
Fixtures: battle (Rounds, RoundTime, HealthRecovery through the original
setters), screen, round panel, label, an empty rules object.
"""
import struct

from unicorn import UC_HOOK_CODE
from unicorn.arm_const import (UC_ARM_REG_FPSCR, UC_ARM_REG_LR, UC_ARM_REG_PC, UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2,
                               UC_ARM_REG_R3, UC_ARM_REG_R4, UC_ARM_REG_SP)

from sf2_fight_cycle_oracle import FIGHT_GLOBAL, FIGHT_UPDATE
from sf2_fight_hit_oracle import OriginalFightHit, bits, f32  # noqa: F401
from sf2_move_manager_update_oracle import MEMBER, MODEL_VTABLE
from sf2_move_points_oracle import MODELS_DIR

UI_AREA, FILES_AREA = 0x6e000000, 0x70000000
SCREEN, PANEL, LABEL, RULES, BATTLE, INFO_VTABLE, STUBS, BUTTON = (
    UI_AREA + k for k in (0x0, 0x400, 0x800, 0xc00, 0x1000, 0x1400, 0x1800, 0x1c00))
PARSE, LEAVE = STUBS, STUBS + 0x40
SECRET = 0x4a8fbbf0                     # key of the obfuscated integers, guard at +8
LABEL_VTABLE, FACTOR, SLOW = 0x4a8b3660, 0x4a8f414c, 0x4a8f416c
MODEL_FILE = 0x4a1e5d10
FIGHT_LISTENERS = {0: 0x4a407f34, 1: 0x4a40a1d0, 2: 0x4a40e964, 3: 0x4a40ebe4, 4: 0x4a40eff8}
LABELS = {0x4a400268: 2, 0x4a3fe6dc: 5, 0x4a3feb88: 9, 0x4a3fe704: 7}      # -> state +0x144; 6 is PERFECT
# The call of the option 0x4a6ae140 that chooses the frames, then 0x4a199330.
LABEL_TAILS = {2: 0x4a400870, 5: 0x4a3ffd40, 6: 0x4a3ffb90, 7: 0x4a3ffb90, 9: 0x4a3ffe6c}
SCREEN_CALLS = {
    'stage 2 controls': 0x4a418ac4, 'stage 3 controls': 0x4a418af4, 'panel bars': 0x4a3fe654, 'panel running': 0x4a3feba0,
    'bar value': 0x4a401f94, 'rage shown': 0x4a24d3e8, 'rage untouched': 0x4a24d3d0, 'statistics of a side': 0x4a3feb80,
    'round statistics': 0x4a6adbfc, 'score time': 0x4a3f2a3c, 'score health': 0x4a3f28fc, 'score perfect': 0x4a3f20c4,
    'score rest': 0x4a3f27f4, 'panel wins': 0x4a40605c, 'results': 0x4a40b8ec, 'after the fight': 0x4a40cab4, 'profile': 0x4a677470,
    'profile round': 0x4a67a084, 'sounds stop': 0x4a22e068, 'location': 0x4a3f0fb4, 'camera reset': 0x4a4ab55c,
    'effects off': 0x4a40b578, 'label sprites': 0x4a3ff6b4, 'bars reset': 0x4a403bcc, 'bar tick': 0x4a403ca4, 'bar end': 0x4a401e54,
    'equipment': 0x4a414e54, 'location shown': 0x4a3f0db8, 'frame rate': 0x4a51c080, 'frame rate value': 0x4a51ba04,
    'controls': 0x4a419bb4, 'controls tick': 0x4a4180e8, 'log': 0x4a1d5660, 'timer text': 0x4a1845fc, 'battle list': 0x4a2a1cd8,
}
ROUND_BOUNDARIES = dict(
    stage=0x4a409e4c, stage_controls=0x4a40a010, round_check=0x4a4162c4, round_over=0x4a409f04, winner=0x4a4090c0, results=0x4a408b9c,
    next_round=0x4a415f98, round_won=0x4a40ba9c, clear_models=0x4a40c948, reset_model=0x4a49b4f0, reset_state=0x4a49b424,
    reload_nodes=0x4a49d614, reload_node=0x4a493b30, merge_files=0x4a4937dc, move_to=0x4a49c81c, reset_flags=0x4a409154,
    tactic_memory=0x4a49ff54, round_number=0x4a49722c, clear_events=0x4a484a9c, recenter=0x4a40b66c, move_model=0x4a495a3c,
    move_frames=0x4a44dc80, move_curves=0x4a44dd3c, slow=0x4a40a0e4, slow_hit=0x4a40fe34, slow_speed=0x4a494c9c, slow_start=0x4a407f34, slow_end=0x4a40a1d0,
    animation_start=0x4a40e964, animation_end=0x4a40ebe4, step_frame=0x4a40eff8, timer=0x4a406854, time_up=0x4a3fea70,
    label_tick=0x4a199260, label_end=0x4a199230, label_screen=0x4a3fe134, label_fight=0x4a416204, enable=0x4a495138,
    pending_key=0x4a495860, effect_shown=0x4a497384, camera_target=0x4a4959c8, perks_off=0x4a701338, score=0x4a3f13ac,
)
ROUND_RANGES = (
    (0x4a4165f4, 0x4a416acc), (0x4a415f98, 0x4a4165f4), (0x4a409e4c, 0x4a40a1d0), (0x4a40a1d0, 0x4a40a2ac), (0x4a407f34, 0x4a408088),
    (0x4a408b9c, 0x4a408db0), (0x4a4090c0, 0x4a409260), (0x4a40b66c, 0x4a40b784), (0x4a40ba9c, 0x4a40bb74), (0x4a40c948, 0x4a40cab4),
    (0x4a40e964, 0x4a40efd8), (0x4a40eff8, 0x4a40f1fc), (0x4a49b424, 0x4a49b538), (0x4a495a3c, 0x4a495aa4), (0x4a494c9c, 0x4a494ca4),
    (0x4a49722c, 0x4a49726c), (0x4a49ff54, 0x4a4a0284), (0x4a493b30, 0x4a493e00), (0x4a44dc80, 0x4a44de08), (0x4a406854, 0x4a406910),
    (0x4a199230, 0x4a19929c), (0x4a3fe134, 0x4a3fe158),
)


class OriginalFightRound(OriginalFightHit):
    def __init__(self):
        self.shown, self.called, self.files, self.round_on, self.over = [], [], {}, False, 0
        super().__init__()
        uc = self.uc
        uc.mem_map(UI_AREA, 0x10000)
        uc.mem_map(FILES_AREA, 0x200000)
        self.file_cursor = FILES_AREA
        # push {r4, lr}; sub sp, #8; [sp] = 0x74, [sp, #4] = 0; blx 0x4a23a0cc; add sp, #8; pop {r4, pc}
        uc.mem_write(PARSE, struct.pack('<11I', 0xe92d4010, 0xe24dd008, 0xe3a04074, 0xe58d4000, 0xe3a04000, 0xe58d4004, 0xe59fc008,
                                        0xe12fff3c, 0xe28dd008, 0xe8bd8010, 0x4a23a0cc))
        uc.mem_write(LEAVE, struct.pack('<I', 0xe12fff1e))
        uc.mem_write(BUTTON, struct.pack('<I', BUTTON + 4) + struct.pack('<I', LEAVE) * 0xf0)     # the pause button
        self.round_hits = dict.fromkeys(ROUND_BOUNDARIES, 0)
        hook = lambda address, body: uc.hook_add(UC_HOOK_CODE, lambda uc, a, s, _: body(uc, a), begin=address, end=address)
        for name, address in ROUND_BOUNDARIES.items():
            uc.hook_add(UC_HOOK_CODE, self._count_round, user_data=name, begin=address, end=address)
        for name, address in SCREEN_CALLS.items():
            uc.hook_add(UC_HOOK_CODE, self._screen, user_data=name, begin=address, end=address)
        for address in LABELS:
            hook(address, self._label)
        hook(0x4a4061dc, self._timer_text)
        hook(MODEL_FILE, self._model_file)
        self.round_code = self.round_bytes()
        self.label_frames = {}

    def round_bytes(self):
        return b''.join(bytes(self.uc.mem_read(a, b - a)) for a, b in ROUND_RANGES)

    def _count_round(self, uc, address, size, name):
        self.round_hits[name] += 1

    # ------------------------------------------------------------ adapters
    def _screen(self, uc, address, size, name):
        if not self.round_on:
            return
        self.called.append((name, uc.reg_read(UC_ARM_REG_R1), uc.reg_read(UC_ARM_REG_R2)))
        self.over += name == 'results'
        self._return(uc, 0)

    def _timer_text(self, uc, address):
        self.put32(uc.reg_read(UC_ARM_REG_R0), 0)
        self._return(uc)

    def _label(self, uc, address):
        """r0: the label for 0x4a400268, the screen for the others."""
        if not self.round_on:
            return
        state, value = LABELS[address], uc.reg_read(UC_ARM_REG_R1)
        if address == 0x4a3fe704:
            state = 6 if value else 7
        self.shown.append((state, value if state == 2 else 0))
        self.put32(LABEL + 0x144, state)
        self.put32(LABEL + 0x128, self.label_frames[state])
        self.put32(LABEL + 0x12c, 0)
        uc.mem_write(LABEL + 0xdc, b'\1')
        self._return(uc)

    def _model_file(self, uc, address):
        """(document, path) -> the genuine reader on the bytes of that file."""
        name = self._path(uc.reg_read(UC_ARM_REG_R1))
        at, size = self.files[name]
        for register, value in ((UC_ARM_REG_R1, uc.reg_read(UC_ARM_REG_R0)), (UC_ARM_REG_R0, self.RESULT), (UC_ARM_REG_R2, at),
                                (UC_ARM_REG_R3, size), (UC_ARM_REG_PC, PARSE)):
            uc.reg_write(register, value)

    def _path(self, pointer):
        raw = bytes(self.uc.mem_read(pointer, 200))
        return raw[:raw.index(b'\0')].decode()

    def add_files(self, names):
        for name in names:
            path = f'assets/models/{name}'
            if path not in self.files:
                data = (MODELS_DIR / name).read_bytes()
                self.uc.mem_write(self.file_cursor, data)
                self.files[path] = self.file_cursor, len(data)
                self.file_cursor += len(data) + 64 & ~63
        if self.file_cursor > FILES_AREA + 0x200000:
            raise RuntimeError('model files do not fit')

    def measure_labels(self):
        """Frames of each label, from the branch on the option 0x4a6ae140 that
        ends its own function; the option is the shipped 0."""
        if self.uc.mem_read(0x4a90ca40, 1)[0]:
            raise RuntimeError('the short labels are on')
        got = []
        stop = self.uc.hook_add(UC_HOOK_CODE, lambda uc, a, s, _: (got.append(uc.reg_read(UC_ARM_REG_R1)), uc.emu_stop()),
                                begin=0x4a199330, end=0x4a199330)
        for state, begin in LABEL_TAILS.items():
            self.reg32_write(UC_ARM_REG_R4, LABEL)
            self.reg32_write(UC_ARM_REG_SP, self.STACK)
            self.reg32_write(UC_ARM_REG_LR, self.STOP)
            self.uc.emu_start(begin, self.STOP, count=200)
            self.label_frames[state] = got.pop()
        self.uc.hook_del(stop)
        return dict(self.label_frames)

    # ------------------------------------------------------------ fixtures
    def listen(self, subject, channel, owner, function):
        """0x4a2025c4 with a member of an object whose CCNode part is at -0x114."""
        self.uc.mem_write(MEMBER, struct.pack('<3I', owner + 0x114, function, 0xfffffdd8))
        self.in_cycle_arena(0x4a2025c4, subject, channel, MEMBER)

    def register_fight(self, i):
        """0x4a40a448 for the channels of the Moves; before 0x4a485848."""
        for channel, function in FIGHT_LISTENERS.items():
            self.listen(self.obj(i), channel, self.fight, function)

    def arm_round(self, rounds, seconds, recovery, starts):
        uc, fight = self.uc, self.fight
        uc.mem_write(UI_AREA, bytes(0x1800))
        uc.mem_write(SECRET, struct.pack('<2I', 0x2c9d5a10, 0))
        self.put32(SECRET + 8, 1)
        self.put32(INFO_VTABLE + 0x24, LEAVE)
        for address in (SCREEN, LABEL):
            self.in_cycle_arena(0x4a2024c4, address + 0x114)
        self.put32(LABEL, LABEL_VTABLE)
        self.put32(SCREEN + 0x128, LABEL)
        self.put32(SCREEN + 0x12c, PANEL)
        self.put32(PANEL + 0x13c, fight + 0x26c)
        self.put32(PANEL + 0x14c, BUTTON)
        self.listen(LABEL + 0x114, 0, SCREEN, 0x4a3fe134)
        self.listen(SCREEN + 0x114, 0, fight, 0x4a416204)
        self.put32(BATTLE + 0x140, 1)
        for setter, value in ((0x4a2a153c, rounds), (0x4a2a1640, seconds), (0x4a2a1cb0, bits(recovery))):
            self.in_cycle_arena(setter, BATTLE, value)
        uc.mem_write(fight + 0x26c, struct.pack('<4IB', 0, self.in_cycle_arena(0x4a2a1544, BATTLE), 0, self.in_cycle_arena(0x4a2a1534, BATTLE), 0))
        self.in_cycle_arena(0x4a254224, PANEL + 0x128, 0)
        self.in_cycle_arena(0x4a254224, PANEL + 0x130, 0)
        for offset, value in ((0x22c, BATTLE), (0x138, SCREEN), (0x13c, 0), (0x1bc, RULES), (0x4f0, 0), (0x500, self.obj(0) + 0x1000),
                              (0x504, self.obj(1) + 0x1000), (0x6f8, self.obj(0)), (0x6fc, self.obj(1)), (0x700, 0), (0x134, 0),
                              (0x210, 0), (0x750, 0), (0x754, 0), (0x828, 0), (0x810, 0), (0x814, 0)):
            self.put32(fight + offset, value)
        enemies = self.fixture(struct.pack('<2I', self.obj(1) + 0x1000, 0))
        uc.mem_write(fight + 0x4f4, struct.pack('<3I', enemies, enemies + 4, enemies + 4))
        for offset in (0x240, 0x24c):
            uc.mem_write(fight + offset, bytes(12))
        for offset in (0x27c, 0x4b8, 0x4e9, 0x4ea, 0x4eb, 0x4ec, 0x4ee, 0x788, 0x798, 0x799, 0x79a, 0x79b, 0x79c, 0x80e, 0x818, 0x819, 0x82c,
                       0x82d, 0x82e, 0x82f, 0x830, 0x86c, 0x86d, 0x86e):
            uc.mem_write(fight + offset, b'\0')
        uc.mem_write(fight + 0x838, b'\1')
        self.put32(FACTOR, 1)
        for i, start in enumerate(starts):
            obj, info = self.obj(i), self.obj(i) + 0x1000
            self.put32(info, INFO_VTABLE)
            uc.mem_write(info + 0xa0, struct.pack('<3f', *start))
            uc.mem_write(info + 0x100, struct.pack('<I2B', 0, 0, 0))
            uc.mem_write(info + 0x10b, b'\0\0')
            self.put32(info + 0x110, 0)
            uc.mem_write(info + 0x160, bytes(12))
            self.put32(obj, MODEL_VTABLE)
            for offset in (0x164, 0x168, 0x16c, 0x234, 0x240, 0x244, 0x254, 0x258, 0x274, 0x278, 0x27c, 0x61c, 0x620, 0x670, 0x680):
                self.put32(obj + offset, 0)
            self.put32(obj + 0x210, 0)
            uc.mem_write(obj + 0x20c, b'\0\0')
            uc.mem_write(obj + 0x662, b'\0')
            uc.mem_write(obj + 0x674, b'\0')
            uc.mem_write(obj + 0x67c, b'\1')
            uc.mem_write(obj + 0x6d0, b'\0')
            uc.mem_write(obj + 0x778, b'\1')            # shown to the location before
            self.empty_map(obj + 0x2a4 + 0x50)
            for names in (0x20, 0x2c, 0x38, 0x44):      # 0x4a49b8d8: no Move yet
                uc.mem_write(obj + 0x2a4 + names, bytes(12))
            word = self.fixture(bytes(8))
            uc.mem_write(obj + 0x248, struct.pack('<3I', word, word, word + 8))
        # 0x4a6fc1fc for each fighter: an entry of the PerkManager without Perks.
        entries = [self.fixture(struct.pack('<I', self.obj(i)) + bytes(0xc0)) for i in range(2)]
        table = self.fixture(struct.pack('<3I', *entries, 0))
        uc.mem_write(self.manager + 0x1c, struct.pack('<3I', table, table + 8, table + 8) + bytes(12))
        self.round_on, self.over = True, 0

    def stop_round(self):
        self.round_on = False
        self.put32(FACTOR, 1)

    def reset_models(self, count=2):
        """0x4a49b4f0 of each fighter: the pose of the files at its place."""
        for i in range(count):
            self.in_cycle_arena(0x4a49b4f0, self.obj(i))

    def follow(self):
        """The point 0x4a3f0938 gives the camera: between both centers of mass."""
        self.in_cycle_arena(0x4a4959c8, self.fight + 0x28c + 0x174 + 0xc, self.obj(0) + 0x3f8, self.obj(1) + 0x3f8)

    def next_round(self):
        self.put32(FIGHT_GLOBAL, self.fight)
        self.in_cycle_arena(0x4a415f98, self.fight)

    # ------------------------------------------------------------ runs
    def begin_frame(self):
        super().begin_frame()
        self.shown, self.called = [], []

    def fight_frame(self):
        if not self.round_on:
            return super().fight_frame()
        if any(now != then for now, then in ((self.round_bytes(), self.round_code), (self.hit_bytes(), self.hit_code),
                                             (self.enemy_bytes(), self.enemy_code), (self.cycle_bytes(), self.cycle_code),
                                             (self.update_bytes(), self.update_code))):
            raise RuntimeError('original code modified')
        self.put32(FIGHT_GLOBAL, self.fight)
        self.arena = self.cycle_arena
        for register, value in ((UC_ARM_REG_R0, self.fight), (UC_ARM_REG_LR, self.STOP), (UC_ARM_REG_SP, self.STACK), (UC_ARM_REG_FPSCR, 0)):
            self.reg32_write(register, value)
        self.uc.ctl_flush_tb()
        self.tracing = self.updating = True
        try:
            self.uc.emu_start(FIGHT_UPDATE, self.STOP, count=400_000_000)
        finally:
            self.cycle_arena, self.arena, self.tracing, self.updating = self.arena, None, False, False
        if self.reg32_read(UC_ARM_REG_PC) != self.STOP:
            raise RuntimeError('the Fight update did not return')
        self.follow()
        if self.uc.mem_read(LABEL + 0xdc, 1)[0]:
            self.in_cycle_arena(0x4a199260, LABEL)

    # ------------------------------------------------------------ state
    def secret(self, address):
        return self.read32(address) ^ self.read32(SECRET)

    def round_state(self):
        uc, fight = self.uc, self.fight
        byte = lambda address: uc.mem_read(address, 1)[0]
        sides = []
        for i in range(2):
            obj, info = self.obj(i), self.obj(i) + 0x1000
            sides.append(dict(wins=self.read32(info + 0x110), won=byte(info + 0x104), over=byte(info + 0x105), end=self.read32(info + 0x100),
                              stage=self.read32(obj + 0x210), enabled=byte(obj + 0x20c), pending_key=self.read32(obj + 0x25c),
                              slow_left=byte(obj + 0x67c), ended=byte(obj + 0x230)))
        return dict(stage=self.read32(fight + 0x134), number=self.read32(fight + 0x274), running=byte(fight + 0x27c), ended=byte(fight + 0x4ea),
                    scored=byte(fight + 0x799), over=byte(fight + 0x4e9), announced=byte(fight + 0x82c), recovered=byte(fight + 0x82e),
                    slow=byte(fight + 0x82d), slow_next=byte(fight + 0x830), reason=self.read32(fight + 0x754), factor=self.read32(FACTOR),
                    played=self.read32(fight + 0x228), blood=byte(fight + 0x284),
                    ticks=self.secret(PANEL + 0x128), seconds=self.secret(PANEL + 0x130), clock=byte(PANEL + 0x158),
                    label=(self.read32(LABEL + 0x144), self.read32(LABEL + 0x128), self.read32(LABEL + 0x12c), byte(LABEL + 0xdc)),
                    center=bytes(uc.mem_read(fight + 0x28c + 0x174 + 0xc, 12)), sides=sides)
