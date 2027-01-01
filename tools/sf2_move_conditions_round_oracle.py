"""Genuine ARM oracle for Move Conditions RoundResult and Bullets.

Extends sf2_move_conditions_name_oracle with two more kinds of factory
0x4a465374:

  0x4a463a78  RoundResult (kind 0xc, ctor 0x4a463b6c, vtable 0x4a8d1170):
              Name (+0x14: Victory 1, Defeat 2, else 0) and Type (+0x18:
              Timeout 1, Ringout 2, else 0) against ModelConditions byte
              +0xb8 (round over), byte +0xb9 (won) and +0x80 (Type holds only
              for 2..5); under Not the raw bytes +0xb8 / +0xb9 can be returned
  0x4a459248  Bullets (kind 0xe, ctor 0x4a459320, vtable 0x4a8d0db8): count
              +0xfc (MagicBullet) / +0x100 (RaidChargeBullet) against Min
              +0x18 / Max +0x1c (signed); the ctor zeroes Min when the byte
              0x4a90ca34 (0x4a6ae0f0 +0x84, bss) is set: asserted 0 here

The context region grows to 0x108 bytes for +0xfc / +0x100. No original
function is replaced.
"""
import struct

from unicorn import UC_HOOK_CODE

from sf2_move_conditions_name_oracle import OriginalMoveConditionsName

VT_ROUND_RESULT, VT_BULLETS = 0x4a8d1170, 0x4a8d0db8
ROUND_BOUNDARIES = {'round_result': 0x4a463a78, 'round_result_ctor': 0x4a463b6c, 'bullets': 0x4a459248,
                    'bullets_ctor': 0x4a459320, 'bullets_flag': 0x4a6ae0f0}
BULLETS_FLAG = 0x4a90ca34


class OriginalMoveConditionsRound(OriginalMoveConditionsName):
    CTX_SIZE = 0x108

    def __init__(self):
        super().__init__()
        self.round_hits = dict.fromkeys(ROUND_BOUNDARIES, 0)
        for name, address in ROUND_BOUNDARIES.items():
            self.uc.hook_add(UC_HOOK_CODE, self._count_round, user_data=name, begin=address, end=address)
        self.round_code = self._round_code()

    def _round_code(self):
        return bytes(self.uc.mem_read(0x4a463a78, 0x4a463b14 - 0x4a463a78)) + \
            bytes(self.uc.mem_read(0x4a459248, 0x4a4592c8 - 0x4a459248))

    def _count_round(self, uc, address, size, name):
        self.round_hits[name] += 1
        if name in ('round_result', 'bullets') and self.tracing:
            self.counts['predicates'] += 1

    def parse_conditions(self, elements):
        if self.uc.mem_read(BULLETS_FLAG, 1)[0] != 0:
            raise RuntimeError('Bullets Min flag 0x4a90ca34 is set')
        return super().parse_conditions(elements)

    def read_condition(self, pointer):
        vt = self.read32(pointer)
        if vt not in (VT_ROUND_RESULT, VT_BULLETS):
            return super().read_condition(pointer)
        raw = bytes(self.uc.mem_read(pointer, 0x20))
        out = dict(kind=self.read32(pointer + 8), negate=raw[0xc], player=self.read32(pointer + 0x10),
                   type=self.read32(pointer + 0x14), name=b'', has_name=0, no_animation=0, physics=0, children=[],
                   address=pointer)
        if vt == VT_ROUND_RESULT:
            out['round_type'] = self.read32(pointer + 0x18)
        else:
            out['range_min'], out['range_max'] = struct.unpack_from('<2i', raw, 0x18)
        return out

    def put_context(self, ctx):
        super().put_context(ctx)
        self.uc.mem_write(self.CTX + 0x80, struct.pack('<i', ctx.get('round_end', 0)))
        self.uc.mem_write(self.CTX + 0xb8, bytes([ctx.get('round_over', 0), ctx.get('round_won', 0)]))
        self.uc.mem_write(self.CTX + 0xfc, struct.pack('<2i', *ctx.get('bullets', (0, 0))))

    def _run(self, address, *args):
        if self._round_code() != self.round_code:
            raise RuntimeError('original code modified')
        return super()._run(address, *args)
