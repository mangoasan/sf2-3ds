"""Genuine ARM oracle for Move Conditions Health and PhysicsFrameNumber.

Extends sf2_move_conditions_round_oracle with two float kinds of factory
0x4a465374:

  0x4a45b0a4  Health (kind 7, ctor 0x4a45b150, vtable 0x4a8d0ed0): ratio =
              ModelConditions float +0x9c / float +0xa0 (vdiv), outside when
              vcmpe LT Min (+0x14, unordered too) or HI Max (+0x18, unordered
              too); Min / Max as_float(0.0); then Not
  0x4a462f30  PhysicsFrameNumber (kind 0xb, ctor 0x4a46300c, vtable
              0x4a8d10c8): frame = (float) ModelConditions +0xb0; a bound
              equal to -1.0f is skipped, Min HI / Max LT (unordered too) is
              outside; Min / Max as_float(-1.0); then Not

Floats are carried as binary32 bits (NaN payloads included). FPSCR is 0
(round to nearest, no flush to zero). No original function is replaced.
"""
import struct

from unicorn import UC_HOOK_CODE

from sf2_move_conditions_round_oracle import OriginalMoveConditionsRound

VT_HEALTH, VT_PHYSICS_FRAME = 0x4a8d0ed0, 0x4a8d10c8
NUMERIC_BOUNDARIES = {'health': 0x4a45b0a4, 'health_ctor': 0x4a45b150, 'physics_frame': 0x4a462f30,
                      'physics_frame_ctor': 0x4a46300c, 'as_float': 0x4a2382dc}


class OriginalMoveConditionsNumeric(OriginalMoveConditionsRound):
    def __init__(self):
        super().__init__()
        self.numeric_hits = dict.fromkeys(NUMERIC_BOUNDARIES, 0)
        for name, address in NUMERIC_BOUNDARIES.items():
            self.uc.hook_add(UC_HOOK_CODE, self._count_numeric, user_data=name, begin=address, end=address)
        self.numeric_code = self._numeric_code()

    def _numeric_code(self):
        return bytes(self.uc.mem_read(0x4a45b0a4, 0x4a45b0f8 - 0x4a45b0a4)) + \
            bytes(self.uc.mem_read(0x4a462f30, 0x4a462fc0 - 0x4a462f30))

    def _count_numeric(self, uc, address, size, name):
        self.numeric_hits[name] += 1
        if name in ('health', 'physics_frame') and self.tracing:
            self.counts['predicates'] += 1

    def read_condition(self, pointer):
        vt = self.read32(pointer)
        if vt not in (VT_HEALTH, VT_PHYSICS_FRAME):
            return super().read_condition(pointer)
        raw = bytes(self.uc.mem_read(pointer, 0x1c))
        out = dict(kind=self.read32(pointer + 8), negate=raw[0xc], player=self.read32(pointer + 0x10), type=0,
                   name=b'', has_name=0, no_animation=0, physics=0, children=[], address=pointer)
        out['min_bits'], out['max_bits'] = struct.unpack_from('<2I', raw, 0x14)
        return out

    def put_context(self, ctx):
        super().put_context(ctx)
        self.uc.mem_write(self.CTX + 0x9c, struct.pack('<2I', ctx.get('health_bits', 0),
                                                       ctx.get('max_health_bits', 0x3f800000)))
        self.uc.mem_write(self.CTX + 0xb0, struct.pack('<i', ctx.get('physics_frame', 0)))

    def _run(self, address, *args):
        if self._numeric_code() != self.numeric_code:
            raise RuntimeError('original code modified')
        return super()._run(address, *args)
