"""Genuine ARM oracle for two fighters that see each other.

Everything of sf2_fight_cycle_oracle and, unchanged and whole:
  0x4a49a1c4  the enemy relation of one model: vector +0x200, +0x1e4, +0x150,
              ModelAnimation +0x44/+0x48
  0x4a409260  search for hits inside the Fight update: 0x4a494ca4 and
              0x4a48aa64 (capsules of the edges), 0x4a49a06c / 0x4a499e34,
              0x4a48a188 and 0x4a21c0dc
  0x4a21c0dc, 0x4a21c038, 0x4a21cc0c  also called directly on given capsules

Boundary: 0x4a499d68, what a hit does to the target. Its arguments and the
record *(attacker+0x62c) are read at the call and the function returns at
once, so damage, reactions, the combo timer and Hit/Strike events are absent
from both sides. Everything up to that call and after its return is original.

Fixtures beyond the cycle oracle: the frame counter Fight +0x224 is advanced
as 0x4a416ba0 does after 0x4a4165f4; attributes +0xd8 (the item whose name
0x4a442b3c gives the AI) is 0; no AI (attributes +0x8e = 0).
"""
import struct

from unicorn import UC_HOOK_CODE
from unicorn.arm_const import (UC_ARM_REG_FPSCR, UC_ARM_REG_LR, UC_ARM_REG_PC, UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2,
                               UC_ARM_REG_R7, UC_ARM_REG_R8, UC_ARM_REG_R9, UC_ARM_REG_R11)

from sf2_fight_cycle_oracle import OriginalFightCycle

LINK, HIT_BODY, TOUCHED = 0x4a49a1c4, 0x4a499d68, 0x4a499f18
CAPSULES, LINE, BETWEEN = 0x4a21c0dc, 0x4a21c038, 0x4a21cc0c
ENEMY_BOUNDARIES = dict(
    link=LINK, link_animation=0x4a44ed54, enemy=0x4a495b08, direction=0x4a46b334, direction_point=0x4a481fbc,
    point=0x4a482df8, names=0x4a485020, mods=0x4a6fda74, enemy_model=0x4a496700, align=0x4a44d520,
    tracker_fold=0x4a49fd08, tracker_count=0x4a4a0598, hits=0x4a409260, capsules=0x4a494ca4, capsule=0x4a48aa64,
    hit_test=0x4a49a06c, hit_test_body=0x4a499e34, live_interval=0x4a44e79c, hit_edges=0x4a44e86c, hit_search=0x4a48a188,
    touch=CAPSULES, line=LINE, between=BETWEEN, hit_body=HIT_BODY,
)
ENEMY_RANGES = (
    (0x4a49a1c4, 0x4a49a410), (0x4a44ed54, 0x4a44ed64), (0x4a46b334, 0x4a46b3c0), (0x4a4853d0, 0x4a4857b8),
    (0x4a4884f0, 0x4a488a00), (0x4a488a00, 0x4a488d00), (0x4a494548, 0x4a494630), (0x4a4944b0, 0x4a494548),
    (0x4a494194, 0x4a494294), (0x4a4964bc, 0x4a4965b0), (0x4a409260, 0x4a409370), (0x4a494ca4, 0x4a494d20),
    (0x4a499e34, 0x4a49a0d8), (0x4a48a188, 0x4a48a3a4), (0x4a48aa64, 0x4a48aaf8), (0x4a21be4c, 0x4a21bffc),
    (0x4a21c038, 0x4a21c898), (0x4a21cc0c, 0x4a21cc6c), (0x4a44e6c0, 0x4a44e79c), (0x4a44e79c, 0x4a44e86c),
)


class OriginalFightEnemy(OriginalFightCycle):
    def __init__(self):
        self.touches, self.enemy_hits = [], dict.fromkeys(ENEMY_BOUNDARIES, 0)
        super().__init__()
        for name, address in ENEMY_BOUNDARIES.items():
            self.uc.hook_add(UC_HOOK_CODE, self._count_enemy, user_data=name, begin=address, end=address)
        self.uc.hook_add(UC_HOOK_CODE, self._touched, begin=TOUCHED, end=TOUCHED)
        self.uc.hook_add(UC_HOOK_CODE, self._hit_body, begin=HIT_BODY, end=HIT_BODY)
        self.enemy_code = self.enemy_bytes()

    def enemy_bytes(self):
        return b''.join(bytes(self.uc.mem_read(a, b - a)) for a, b in ENEMY_RANGES)

    def _count_enemy(self, uc, address, size, name):
        self.enemy_hits[name] += 1

    def _touched(self, uc, address, size, _):
        """After 0x4a48a188 found a touch: r9 attacker, r7 target, r8 Attack, r11 touched before."""
        if not uc.reg_read(UC_ARM_REG_R0):
            raise RuntimeError('0x4a499f18 without a touch')
        attacker = uc.reg_read(UC_ARM_REG_R9)
        member = self.read32(attacker + 0x62c)
        self.touches.append(dict(attacker=attacker, target=uc.reg_read(UC_ARM_REG_R7), attack=uc.reg_read(UC_ARM_REG_R8),
                                 ignored=uc.reg_read(UC_ARM_REG_R11), hit=False, edges=struct.unpack('<2I', uc.mem_read(member, 8)),
                                 place=bytes(uc.mem_read(member + 8, 24)), spent=self.read32(member + 0x20)))

    def _hit_body(self, uc, address, size, _):
        last = self.touches[-1]
        arguments = tuple(uc.reg_read(r) for r in (UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2))
        if arguments != (last['attacker'], last['target'], last['attack']) or last['ignored']:
            raise RuntimeError('0x4a499d68 without its touch')
        last['hit'] = True
        uc.reg_write(UC_ARM_REG_PC, uc.reg_read(UC_ARM_REG_LR))

    def begin_frame(self):
        super().begin_frame()
        self.touches = []

    def fight_frame(self):
        if self.enemy_bytes() != self.enemy_code:
            raise RuntimeError('original code modified')
        super().fight_frame()

    def link(self, i, j):
        """0x4a49a1c4(model, enemy)."""
        obj = self.obj(i)
        self.uc.mem_write(self.obj(j) + 0x274, bytes(8))        # no children
        self.put32(self.obj(j) + 0x1000 + 0xd8, 0)
        self.in_cycle_arena(LINK, obj, self.obj(j))
        if (self.read32(obj + 0x1e4), self.read32(obj + 0x150), self.read32(obj + 0x2048)) != (
                self.obj(j), self.obj(j), self.obj(j) + 0x2000):
            raise RuntimeError('the relation is not set')

    def enemy_tracker(self, i):
        """The list +0x638 +0x4 and the capacity of its vector."""
        address = self.obj(i) + 0x63c
        return self.vec(address, 0x1c), (self.read32(address + 8) - self.read32(address)) // 0x1c

    # ------------------------------------------------------------ direct calls
    def capsule(self, at, a, b, margins, radius):
        """The words +0x68.. +0x74.. +0x10.. +0x54 of a capsule at the fixture at, through the originals."""
        p, q, out = at + 0x100, at + 0x110, at + 0x120
        self.uc.mem_write(p, struct.pack('<3f', *a))
        self.uc.mem_write(q, struct.pack('<3f', *b))
        bits = lambda x: struct.unpack('<I', struct.pack('<f', x))[0]
        single = lambda x: struct.unpack('<f', struct.pack('<f', x))[0]
        for target, t in ((0x68, margins[0]), (0x74, 1.0 - single(margins[1]))):    # 4a48aac8
            self.call(BETWEEN, out, p, q, bits(t))
            self.uc.mem_write(at + target, bytes(self.uc.mem_read(out, 12)))
        self.call(LINE, at + 0x68, at + 0x74, at + 0x10)
        self.uc.mem_write(at + 0x54, struct.pack('<f', radius))
        return bytes(self.uc.mem_read(at + 0x68, 24)) + bytes(self.uc.mem_read(at + 0x10, 12)) + bytes(self.uc.mem_read(at + 0x54, 4))

    def touch(self, one, two, out):
        """0x4a21c0dc with its ten arguments; (answer, point and nearest)."""
        self.uc.mem_write(out, bytes(24))
        self.reg32_write(UC_ARM_REG_FPSCR, 0)
        answer = self.call(CAPSULES, one + 0x68, one + 0x74, one + 0x54, two + 0x68, two + 0x74, two + 0x54, out, out + 12,
                           one + 0x10, two + 0x10)
        return answer, bytes(self.uc.mem_read(out, 24))
