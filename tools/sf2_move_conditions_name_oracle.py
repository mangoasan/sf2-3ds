"""Genuine ARM oracle for Move Conditions Name and Player.

Extends sf2_move_conditions_oracle (RoundStage / ModExists / Keys and the
transition kinds) with two more kinds of factory 0x4a465374:

  0x4a462434  Name (kind 0x11, ctor 0x4a4624d8, vtable 0x4a8d1058): the
              Value string (+0x14..+0x18, as_string("")) against the
              ModelConditions string +0x5c..+0x60: memcmp 0x4a7a8dc0 over the
              shorter length, then equal lengths; then Not
  0x4a463218  Player (kind 6, ctor 0x4a463294, vtable 0x4a8d1100): byte
              +0x14 = (Number as_int(1) == 1) against ModelConditions byte
              +0xa9; then Not

The context gains the +0x5c string (begin/end/capacity, owned bytes) and
byte +0xa9; everything else follows the base oracles. No original function
is replaced.
"""
import struct

from unicorn import UC_HOOK_CODE

import sf2_move_conditions_oracle as base
from sf2_move_conditions_oracle import OriginalMoveConditions

VT_NAME, VT_PLAYER = 0x4a8d1058, 0x4a8d1100
NAME_BOUNDARIES = {'name': 0x4a462434, 'name_ctor': 0x4a4624d8, 'player': 0x4a463218, 'player_ctor': 0x4a463294}
NAME_DATA = 0x10048000


class OriginalMoveConditionsName(OriginalMoveConditions):
    def __init__(self):
        super().__init__()
        self.name_hits = dict.fromkeys(NAME_BOUNDARIES, 0)
        for name, address in NAME_BOUNDARIES.items():
            self.uc.hook_add(UC_HOOK_CODE, self._count_name, user_data=name, begin=address, end=address)
        self.name_code = self._name_code()

    def _name_code(self):
        return bytes(self.uc.mem_read(0x4a462434, 0x4a462494 - 0x4a462434)) + \
            bytes(self.uc.mem_read(0x4a463218, 0x4a46323c - 0x4a463218))

    def _count_name(self, uc, address, size, name):
        self.name_hits[name] += 1
        if name in ('name', 'player') and self.tracing:
            self.counts['predicates'] += 1

    def read_condition(self, pointer):
        vt = self.read32(pointer)
        if vt not in (VT_NAME, VT_PLAYER):
            return super().read_condition(pointer)
        raw = bytes(self.uc.mem_read(pointer, 0x20))
        out = dict(kind=self.read32(pointer + 8), negate=raw[0xc], player=self.read32(pointer + 0x10), type=0,
                   name=b'', has_name=0, no_animation=0, physics=0, children=[], address=pointer)
        if vt == VT_NAME:
            out['name'] = self.cpp_string(self.read32(pointer + 0x14), self.read32(pointer + 0x18))
        else:
            out['type'] = raw[0x14]
        return out

    def put_context(self, ctx):
        super().put_context(ctx)
        text = ctx.get('model_name', b'')
        self.uc.mem_write(NAME_DATA, b'\xa5' * 0x100)
        self.uc.mem_write(NAME_DATA, text + b'\0')
        self.uc.mem_write(self.CTX + 0x5c, struct.pack('<3I', NAME_DATA, NAME_DATA + len(text),
                                                       NAME_DATA + len(text) + 1))
        self.uc.mem_write(self.CTX + 0xa9, bytes([ctx.get('player_one', 0)]))

    def _guard(self, extra=()):
        return super()._guard(extra) + [bytes(self.uc.mem_read(NAME_DATA, 0x100))]

    def _run(self, address, *args):
        if self._name_code() != self.name_code:
            raise RuntimeError('original code modified')
        return super()._run(address, *args)


# The base read_condition consults SUPPORTED_VT before dispatching; Name and
# Player are intercepted above, so the base tuple stays unchanged for the
# move-conditions report.
assert VT_NAME not in base.SUPPORTED_VT and VT_PLAYER not in base.SUPPORTED_VT
