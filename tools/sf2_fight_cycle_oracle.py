"""Genuine ARM oracle for the fight cycle: input, model frames, MoveManager.

Everything of sf2_move_sound_oracle (the whole moves.xml loaded by the
original loader, genuine ModelScenes, sets, registration, observers, sounds),
and on each fighter the objects 0x4a497d80 builds, by their own constructors:
  0x4a49f374 physics +0x628      0x4a4a0bc4 +0x624      0x4a44ce20 ModelAnimation +0x630
  0x4a48a124 +0x62c              0x4a24d090 +0x5b8      0x4a48a54c combo +0x690
  listeners of ModelController 0/1 and ModelAnimation 0..4 (0x4a2025c4)

Then, unchanged and whole:
  0x4a49b21c  ModelObject update, entry to return: pending Move, play,
              prelude, pose loop, controller, physics, center of mass,
              MacroNodes, EveryFrame, 0x4a4955b8
  0x4a4165f4  Fight update from its entry to the return of 0x4a489fa0, with
              the MoveManager embedded at Fight+0x140 and the PerkManager at
              +0x1c0
  0x4a6b9ad8  TacticsSettings <Random> from the original tacticSettings.xml

Fixtures: the memory of ModelObject, its attributes and Fight (only words the
code reads), node rest positions, ring edges, internalSettings words
(Gravitation, FrictionForce, IterativeProcess), the zero frame time static.
Adapters: those of the imported oracles; the logs of 0x4a4940bc/0x4a4511a4 are
counted and skipped. Not part
of this oracle: an enemy (+0x1e4 stays 0), so hits, AI and HitEffect.
"""
import struct
from collections import Counter
import xml.etree.ElementTree as ET

from unicorn import UC_HOOK_CODE
from unicorn.arm_const import UC_ARM_REG_FPSCR, UC_ARM_REG_LR, UC_ARM_REG_PC, UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_SP

from sf2_model_animation_play_oracle import DIAGNOSTICS
from sf2_move_context_manager_oracle import MANAGER
from sf2_move_manager_update_oracle import CHANNELS, LISTENERS, MEMBER
from sf2_move_sound_oracle import OriginalMoveSound
from sf2_recovery import INPUT

FIGHT = MANAGER - 0x140                     # MoveManager +0x140, PerkManager +0x1c0
FIGHT_GLOBAL = 0x4a902364
CYCLE, CYCLE_SIZE = 0x64000000, 0x4000000   # allocations of one world's frames
FRAME_TIME = 0x4a90cddc                     # guard, then the settings object
DELAYS = 0x4a90cb50                         # guard, then TacticsSettings <Random>
HEAL_NAME = 0x4a90cca0                      # guard and the attribute name 0x4a4955b8 looks up
TACTICS = INPUT / 'unpacked/files/assets/tacticSettings.xml'
UPDATE, FIGHT_UPDATE, AFTER_MANAGER = 0x4a49b21c, 0x4a4165f4, 0x4a41670c
PLAY_LOG = 0x4a494150
ANIMATION_LISTENERS = {0: 0x4a494548, 1: 0x4a4944b0, 2: 0x4a4940a0, 3: 0x4a494194, 4: 0x4a49446c}
CONTROLLER_LISTENERS = {0: 0x4a494078, 1: 0x4a49408c}

CYCLE_BOUNDARIES = dict(
    animation_ctor=0x4a44ce20, physics_ctor=0x4a49f374, member_ctor=0x4a48a124, combo_ctor=0x4a48a54c, tracker_ctor=0x4a49fb14,
    setter=0x4a494ab8, update=UPDATE, pending_play=0x4a494c18, play_virtual=0x4a4940bc, play=0x4a4511a4,
    working_frames=0x4a46f764, mirror=0x4a44d258, align=0x4a44d520, seed_history=0x4a44de08, bounds=0x4a49567c,
    pose_update=0x4a44f800, curve=0x4a44dfa4, step=0x4a44f5a0, walls=0x4a44e874, intervals=0x4a44e40c,
    attack_edges=0x4a44e17c, frame_actions=0x4a44eff8, event_actions=0x4a44f244, controller_tick=0x4a48d124,
    controller_press=0x4a48d354, controller_release=0x4a48c9d4, listen_press=0x4a494078, listen_release=0x4a49408c,
    listen_play=0x4a494548, listen_end=0x4a4944b0, listen_interval_start=0x4a4940a0, listen_interval_end=0x4a494194,
    listen_actions=0x4a49446c, member_word_20=0x4a48a3a4, tracker_fold=0x4a49fd08, tracker_count=0x4a4a0598,
    tracker_find=0x4a4a0284, delay_settings=0x4a6aef10, delay_parse=0x4a6b9ad8, delay_interval=0x4a6af3f0,
    delay_draw=0x4a6af47c, random_range=0x4a20f008, combo_tick=0x4a48a58c, physics_step=0x4a49f8e8,
    physics_verlet=0x4a49f410, physics_solver=0x4a49f6b0, mass_center=0x4a49c714, macro_nodes=0x4a49d624,
    rage_tick=0x4a24d180, fades=0x4a497588, regeneration=0x4a4955b8, observer_notify=0x4a202560,
    fight_update=FIGHT_UPDATE, perk_update=0x4a7011a0, hits=0x4a409260, hit_figures=0x4a494ca4, hit_test=0x4a49a06c,
    ai=0x4a4954dc, contexts=0x4a486d88, manager_update=0x4a489fa0, selection=0x4a487ac0, transition=0x4a483b00,
)
CYCLE_RANGES = (
    (0x4a49b21c, 0x4a49b424), (0x4a494c18, 0x4a494c9c), (0x4a4940bc, 0x4a494194), (0x4a4511a4, 0x4a4518c4),
    (0x4a494078, 0x4a4940bc), (0x4a494548, 0x4a494630), (0x4a4944b0, 0x4a494548), (0x4a494194, 0x4a494294),
    (0x4a49446c, 0x4a4944b0), (0x4a4a0598, 0x4a4a0680), (0x4a6af3f0, 0x4a6af47c), (0x4a6af47c, 0x4a6af550),
    (0x4a20f008, 0x4a20f098), (0x4a48a58c, 0x4a48a5fc), (0x4a49f8e8, 0x4a49f91c), (0x4a49c714, 0x4a49c81c),
    (0x4a49d624, 0x4a49d7e0), (0x4a4955b8, 0x4a49567c), (0x4a4165f4, 0x4a41670c), (0x4a409260, 0x4a409350),
)


class OriginalFightCycle(OriginalMoveSound):
    def __init__(self):
        self.play_logs, self.order, self.ends = Counter(), [], []
        self.cycle_arena = (CYCLE, CYCLE + CYCLE_SIZE)
        super().__init__()
        self.uc.mem_map(MANAGER - 0x10000, 0x10000)
        self.uc.mem_map(CYCLE, CYCLE_SIZE)
        self.fight, self.manager = FIGHT, FIGHT + 0x1c0
        self.cycle_hits = dict.fromkeys(CYCLE_BOUNDARIES, 0)
        for name, address in CYCLE_BOUNDARIES.items():
            self.uc.hook_add(UC_HOOK_CODE, self._count_cycle, user_data=name, begin=address, end=address)
        self.cycle_code = self.cycle_bytes()

    def cycle_bytes(self):
        return b''.join(bytes(self.uc.mem_read(a, b - a)) for a, b in CYCLE_RANGES)

    def _count_cycle(self, uc, address, size, name):
        self.cycle_hits[name] += 1
        if name in ('update', 'hits', 'hit_test', 'contexts', 'ai', 'manager_update', 'perk_update'):
            self.order.append((name, uc.reg_read(UC_ARM_REG_R0)))
        elif name == 'listen_end':
            self.ends.append(uc.reg_read(UC_ARM_REG_R0))

    # ------------------------------------------------------------ adapters
    def error(self, uc, address, size, context):
        lr = uc.reg_read(UC_ARM_REG_LR)
        if address in (0x4a1d54f4, 0x4a1d5570) and (lr == PLAY_LOG or lr in DIAGNOSTICS):
            self.play_logs[DIAGNOSTICS.get(lr, 'play')] += 1
            uc.reg_write(UC_ARM_REG_PC, lr)
            return
        super().error(uc, address, size, context)

    def in_cycle_arena(self, address, *args):
        """One genuine call whose objects live until the next world."""
        if self.cycle_bytes() != self.cycle_code:
            raise RuntimeError('cycle code modified')
        self.arena = self.cycle_arena
        self.reg32_write(UC_ARM_REG_FPSCR, 0)
        self.uc.ctl_flush_tb()
        self.tracing = True
        try:
            return self.call(address, *args)
        finally:
            self.cycle_arena, self.arena, self.tracing = self.arena, None, False

    # ------------------------------------------------------------ fixtures
    def initialize(self, initial, key, reserve):
        super().initialize(initial, key, reserve)
        self.uc.mem_write(FIGHT, bytes(0x140))
        self.call(0x4a701660, self.manager)         # the inherited setup cleared it
        self.cycle_arena = (CYCLE, CYCLE + CYCLE_SIZE)

    def load_settings(self):
        """internalSettings words and the genuine <Random> table."""
        for address, raw in ((0x4a90c1a0, struct.pack('<f', 0.4)), (0x4a90c1a4, struct.pack('<i', 2)),
                             (0x4a90c1a8, struct.pack('<f', 0.2)), (FRAME_TIME, struct.pack('<I', 1)),
                             (FRAME_TIME + 4, bytes(0x40)), (HEAL_NAME, struct.pack('<4I', 1, 0, 0, 0)), (DELAYS, struct.pack('<I', 1) + bytes(0x1c))):
            self.uc.mem_write(address, raw)
        root = ET.fromstring(TACTICS.read_bytes())
        data = ET.tostring(root, encoding='utf-8')
        self.uc.mem_write(self.INPUT_ADDRESS, data)
        self.call(0x4a239ad8, self.DOC)
        self.call(0x4a23a0cc, self.RESULT, self.DOC, self.INPUT_ADDRESS, len(data), 0x74, 0)
        if self.read32(self.RESULT):
            raise RuntimeError('tacticSettings.xml failed')
        self.uc.mem_write(self.NAME, b'TacticsSettings\0Random\0')
        self.put32(self.HOLDER, self.call(0x4a2387a4, self.DOC, self.NAME))
        self.put32(self.HOLDER + 4, self.call(0x4a2387a4, self.HOLDER, self.NAME + 16))
        self.arena = self.run_arena
        try:
            self.call(0x4a6b9ad8, DELAYS + 4, self.HOLDER + 4)
        finally:
            self.run_arena, self.arena = self.arena, None
        return self.read_delays()

    def read_delays(self):
        """(interval names, [(Animation name, Min, Max)]) of 0x4a6aef10."""
        base = DELAYS + 4
        rows = [(self.text(p), self.read32(p + 0xc), self.read32(p + 0x10)) for p in self.words(base + 0xc)]
        return self.texts(base), rows

    def attach_live(self, i):
        """The live members of one ModelObject, in the order of 0x4a497d80."""
        obj, attributes = self.obj(i), self.obj(i) + 0x1000
        scene, anim, physics = obj + 0x3f8, obj + 0x2000, obj + 0x3000
        self.uc.mem_write(obj + 0x1f4, struct.pack('<I', attributes))
        self.uc.mem_write(attributes + 0x1d8, bytes(0x18))
        self.uc.mem_write(attributes + 0x8e, b'\0\1')           # no AI, controls accepted
        self.uc.mem_write(attributes + 0x105, b'\0')
        self.uc.mem_write(attributes + 0x108, b'\1')
        self.uc.mem_write(obj + 0x14c, struct.pack('<I', obj))   # 0x4a49b538
        self.uc.mem_write(obj + 0x154, bytes(4))
        self.uc.mem_write(obj + 0x200, bytes(0xc))
        self.uc.mem_write(obj + 0x218, bytes(12))
        self.uc.mem_write(obj + 0x230, b'\0')
        self.uc.mem_write(obj + 0x4dc, b'\0')
        self.uc.mem_write(obj + 0x654, bytes(0x690 - 0x654))
        self.put32(obj + 0x65c, -1)
        self.put32(obj + 0x664, -1)
        self.uc.mem_write(obj + 0x6f8, b'\0')
        self.uc.mem_write(obj + 0x708, struct.pack('<4Ii', 0, 0, 0, 0, -1))
        self.put32(obj + 0x71c, 0)
        self.uc.mem_write(obj + 0x720, bytes(5))
        self.uc.mem_write(anim, bytes(0x130))
        self.uc.mem_write(physics, bytes(0x38))
        self.call(0x4a49e944, scene, obj)
        self.call(0x4a49f374, physics, scene)
        self.call(0x4a4a0bc4, obj + 0x3040, scene)
        self.call(0x4a44ce20, anim, scene, attributes)
        self.call(0x4a48a124, obj + 0x3080, scene)
        self.call(0x4a24d090, obj + 0x5b8)
        self.in_cycle_arena(0x4a48a54c, obj + 0x690)
        self.in_cycle_arena(0x4a49fb14, obj + 0x638, obj)
        brain = self.fixture(bytes(0xf4))           # +0x14 owner, +0x6c no Tactic
        self.put32(brain + 0x14, obj)
        self.put32(obj + 0x634, brain)
        for offset, value in ((0x628, physics), (0x624, obj + 0x3040), (0x630, anim), (0x62c, obj + 0x3080)):
            self.put32(obj + offset, value)
        subjects = [(obj + 0x4fc, c, f) for c, f in CONTROLLER_LISTENERS.items()] + \
            [(anim, c, f) for c, f in ANIMATION_LISTENERS.items()]
        for subject, channel, function in subjects:
            self.uc.mem_write(MEMBER, struct.pack('<3I', obj, function, 0))
            self.in_cycle_arena(0x4a2025c4, subject, channel, MEMBER)

    def set_ring(self, i, left, right, margin_d0, margin_d4):
        self.in_cycle_arena(0x4a495164, self.obj(i), left, right, margin_d0, margin_d4)

    def set_pending(self, i, move, sign, resume=0, frame=-1):
        self.in_cycle_arena(0x4a494ab8, self.obj(i), move, sign, resume, frame)

    def setup_fight(self, models):
        """Fight words of 0x4a4165f4 before 0x4a489fa0."""
        self.uc.mem_write(FIGHT + 0x224, bytes(0x40))
        pointers = self.fixture(struct.pack(f'<{len(models) + 1}I', *[self.obj(i) for i in models], 0))
        self.uc.mem_write(FIGHT + 0x234, struct.pack('<3I', pointers, pointers + 4 * len(models), pointers + 4 * len(models)))
        self.uc.mem_write(FIGHT + 0x27c, b'\0')
        self.put32(FIGHT + 0x134, 2)
        self.put32(FIGHT + 0x500, self.obj(models[0]) + 0x1000)
        for offset in (0x79c, 0x819, 0x830, 0x86e):
            self.uc.mem_write(FIGHT + offset, b'\0')

    # ------------------------------------------------------------ runs
    def input(self, i, code, pressed):
        self.in_cycle_arena(0x4a48d354 if pressed else 0x4a48c9d4, self.obj(i) + 0x4fc, code)

    def begin_frame(self):
        self.notes, self.sounds, self.phases, self.picks, self.deleted = [], [], [], [], []
        self.cond_observations, self.dispatch_trace = [], []
        self.point_logs, self.fatal_logs, self.order, self.ends = [], [], [], []

    def model_frame(self, i, active):
        self.put32(FIGHT_GLOBAL, FIGHT if active else 0)
        self.in_cycle_arena(UPDATE, self.obj(i))

    def fight_frame(self):
        """0x4a4165f4 up to the instruction after its call of 0x4a489fa0."""
        self.put32(FIGHT_GLOBAL, FIGHT)
        if self.cycle_bytes() != self.cycle_code or self.update_bytes() != self.update_code:
            raise RuntimeError('original code modified')
        self.arena = self.cycle_arena
        for register, value in ((UC_ARM_REG_R0, FIGHT), (UC_ARM_REG_LR, 0xdeadbeec), (UC_ARM_REG_SP, self.STACK),
                                (UC_ARM_REG_FPSCR, 0)):
            self.reg32_write(register, value)
        self.uc.ctl_flush_tb()
        self.tracing = self.updating = True
        try:
            self.uc.emu_start(FIGHT_UPDATE, AFTER_MANAGER, count=400_000_000)
        finally:
            self.cycle_arena, self.arena, self.tracing, self.updating = self.arena, None, False, False
        if self.reg32_read(UC_ARM_REG_PC) != AFTER_MANAGER:
            raise RuntimeError('Fight update did not return from 0x4a489fa0')

    def manager_frame(self):
        """0x4a489fa0 alone, Fight = NULL."""
        self.put32(FIGHT_GLOBAL, 0)
        self.updating = True
        try:
            self.in_cycle_arena(0x4a489fa0, MANAGER)
        finally:
            self.updating = False

    # ------------------------------------------------------------ state
    def animation_image(self, i, move_id, lists, ended):
        """ModelAnimation in the 264-byte shape of Sf2ModelAnimation."""
        pb, uc = self.obj(i) + 0x2000, self.uc
        raw = bytes(uc.mem_read(pb, 0x130))
        word = lambda off: struct.unpack_from('<I', raw, off)[0]
        move = word(0x20)
        begin, end = word(0x118), word(0x11c)
        curves = (end - begin) // 12
        samples = (self.read32(begin + 4) - self.read32(begin)) // 12 if curves else 0
        half = struct.unpack('<H', uc.mem_read(move + 0x64, 2))[0] if move else 0
        flag = lambda off: uc.mem_read(move + off, 1)[0] if move else 0
        fields = [word(off) for off in (0x60, 0x64, 0x68, 0x6c, 0x70, 0x74, 0x78, 0x8c)] + \
            [samples, half, raw[0x7d], flag(0x99), raw[0x7f], raw[0x50], raw[0x51], raw[0x52], ended]
        wall = struct.pack('<i', struct.unpack_from('<b', raw, 0x54)[0]) + raw[0xd0:0xd8] + \
            struct.pack('<2I', flag(0x98), int(bool(flag(0xa4) and word(0x44)))) + raw[0xe0:0xe8] + bytes(4) + raw[0x94:0x98]
        pivot = word(0x5c)
        return raw[0xa4:0xcc] + raw[0x124:0x12c] + raw[0x53:0x54] + bytes(3) + struct.pack('<17I', *fields) + wall + \
            struct.pack('<13I', raw[0x7c], *map(len, lists), *[0] * 9) + \
            struct.pack('<5I', *[move_id(word(off)) for off in (0x20, 0x24, 0x40)], word(0x58),
                        self.node_index[pivot][1] if pivot else 0xffffffff) + \
            raw[0x98:0xa4] + raw[0x80:0x8c] + raw[0xcc:0xd0] + struct.pack('<I', curves) + bytes([raw[0x7e], raw[0x90], 0, 0])

    def controller(self, i):
        """The ModelController +0x4fc as verify-input-history reads it."""
        base = self.obj(i) + 0x4fc
        frame = lambda off: self.read_info(base + off) + [list(struct.unpack('<6I', self.uc.mem_read(base + off + 0x24, 24))),
                                                          self.uc.mem_read(base + off + 0x40, 1)[0]]
        held = [self.uc.mem_read(p + 8, 1)[0] for p in range(self.read32(base + 0xc), self.read32(base + 0x10), 12)]
        return dict(held=[k for k, v in enumerate(held) if v], current=frame(0x24), published=frame(0x68),
                    recent=self.words(base + 0xb0), clocks=[self.read32(base + 0x20), self.read32(base + 0xac)])

    def live_state(self, i):
        """Every field the cycle changes outside MoveManager, node identities
        and Move pointers left as guest addresses."""
        obj, anim, physics = self.obj(i), self.obj(i) + 0x2000, self.obj(i) + 0x3000
        raw = bytes(self.uc.mem_read(anim, 0x130))
        word = lambda off: struct.unpack_from('<I', raw, off)[0]
        points = b''
        begin, end = word(0xec), word(0xf0)
        frames = (end - begin) // 12
        if frames:
            rows = struct.unpack(f'<{3 * frames}I', self.uc.mem_read(begin, 12 * frames))
            points = b''.join(bytes(self.uc.mem_read(rows[3 * k + 1], rows[3 * k + 2] - rows[3 * k + 1])) for k in range(frames))
        return dict(
            move=word(0x20), frame=word(0x78), frames=frames, points=points,
            active=self.words(anim + 8), ending=self.words(anim + 0x14), edges=self.words(anim + 0x28),
            nodes=[bytes(self.uc.mem_read(p + 0xc, 24)) + bytes(self.uc.mem_read(p + 0x38, 12)) for p in self.nodes[i]],
            mass_center=bytes(self.uc.mem_read(obj + 0x3f8 + 0x94 + 0xc, 24)),
            physics=bytes(self.uc.mem_read(physics + 8, 0x10)) + bytes(self.uc.mem_read(physics + 0x24, 1)) +
            bytes(self.uc.mem_read(physics + 0x34, 4)),
            member=bytes(self.uc.mem_read(obj + 0x3080 + 0x20, 8)), countdown=self.read32(obj + 0x65c),
            delay=self.read32(obj + 0x664), fade=self.read32(obj + 0x670), latch=self.uc.mem_read(obj + 0x6f8, 1)[0],
            physical=self.uc.mem_read(obj + 0x230, 1)[0], payload=self.read32(obj + 0x154),
            combo=bytes(self.uc.mem_read(obj + 0x690 + 8, 0x11)), rage=bytes(self.uc.mem_read(obj + 0x5b8 + 0x34, 0x2c)),
            hits=self.read32(obj + 0x71c))
