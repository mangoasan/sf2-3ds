"""Genuine ARM oracle for Move Conditions RoundStage, ModExists and Keys.

Extends sf2_move_transition_oracle: the <Conditions> element of every Move
of the expanded moves.xml is parsed by the genuine Conditions parser
0x4a47a3e4 / factory 0x4a465374 (routed through the genuine record parser
0x4a47a7e0 of a wrapper <Transition>), and the predicates are called through
the vtables of the genuine objects:

  0x4a4634fc  RoundStage (kind 1): ModelConditions +0xa4 selects the literal
              StartStance (1) / Fight (2) / EndStance (3) / TryOn (7)
  0x4a461cc0  ModExists (kind 0x14): mod vectors +0xc8 (Me) / +0xd4 (Enemy),
              copied by 0x4a45dba4 (Both: 0x4a45f29c appends Enemy), Perk
              +0x20 then Name +0x14 against the mod strings +0x0 / +0xc
  0x4a45c438  Keys (kind 4): current KeyInfo *(ModelConditions+0x0) byte
              +0x40 or direction +0x84 > 0 picks the direct set +0x14, else
              the mirrored set +0x58; byte +0xa8 nonzero runs the matcher
              0x4a44c658 (else 1); then Not

Fixtures: the ModelConditions context of sf2_move_transition_oracle plus
+0xa4 and the two mod vectors (0x24-byte mods owning three strings at
+0x0 / +0xc / +0x18), plus the current KeyInfo (+0x0 pointer, three
key vectors, +0x3c, gate byte +0x40), +0x84 and +0xa8. Parse-time logs of conditions of other kinds are
recorded; during evaluation only the CurrentAnimation wrong-type log is
skipped.
"""
import struct

from unicorn import UC_HOOK_CODE
from unicorn.arm_const import UC_ARM_REG_LR, UC_ARM_REG_PC

from sf2_move_transition_oracle import OriginalMoveTransition, DIAGNOSTIC_RETURNS, VT_ANIMATION, VT_INTERVAL, \
    VT_OPERATOR, VT_ROUND_STAGE, VT_MOD_EXISTS

VT_KEYS = 0x4a8d0f78
SUPPORTED_VT = (VT_ANIMATION, VT_INTERVAL, VT_OPERATOR, VT_ROUND_STAGE, VT_MOD_EXISTS, VT_KEYS)
CONDITION_BOUNDARIES = {'round_stage': 0x4a4634fc, 'mod_exists': 0x4a461cc0, 'mod_vector_copy': 0x4a45dba4,
                        'mod_vector_append': 0x4a45f29c, 'round_stage_ctor': 0x4a463624,
                        'mod_exists_ctor': 0x4a45d630, 'memcmp': 0x4a7a8dc0,
                        'keys': 0x4a45c438, 'keys_match': 0x4a44c658, 'keys_list_match': 0x4a44c4fc}
MODS = 0x10046000
KEYINFO, KEYDATA = 0x10047000, 0x10047100


class OriginalMoveConditions(OriginalMoveTransition):
    CTX_SIZE = 0xe0

    def __init__(self):
        self.parsing = False
        self.parse_logs = []
        super().__init__()
        self.condition_hits = dict.fromkeys(CONDITION_BOUNDARIES, 0)
        for name, address in CONDITION_BOUNDARIES.items():
            self.uc.hook_add(UC_HOOK_CODE, self._count_condition, user_data=name, begin=address, end=address)
        self.condition_code = bytes(self.uc.mem_read(0x4a4634fc, 0x4a463624 - 0x4a4634fc)) + \
            bytes(self.uc.mem_read(0x4a461cc0, 0x4a461fd0 - 0x4a461cc0)) + \
            bytes(self.uc.mem_read(0x4a45c438, 0x4a45c494 - 0x4a45c438))

    def _count_condition(self, uc, address, size, name):
        self.condition_hits[name] += 1
        if name in ('round_stage', 'mod_exists', 'keys') and self.tracing:
            self.counts['predicates'] += 1

    def error(self, uc, address, size, context):
        lr = uc.reg_read(UC_ARM_REG_LR)
        if address == 0x4a1d5570 and self.parsing and lr not in DIAGNOSTIC_RETURNS:
            self.parse_logs.append(lr)
            uc.reg_write(UC_ARM_REG_PC, lr)
            return
        return super().error(uc, address, size, context)

    def parse_conditions(self, elements):
        self.parsing = True
        try:
            return self.parse_all(elements)
        finally:
            self.parsing = False

    def read_condition(self, pointer):
        vt = self.read32(pointer)
        if vt not in SUPPORTED_VT:
            return dict(kind=self.read32(pointer + 8), unsupported=True, vtable=vt, children=[], address=pointer)
        if vt == VT_KEYS:
            raw = bytes(self.uc.mem_read(pointer, 0x14))
            return dict(kind=self.read32(pointer + 8), negate=raw[0xc], player=self.read32(pointer + 0x10), type=0,
                        name=b'', has_name=0, no_animation=0, physics=0, children=[],
                        keys=[self.read_keyinfo(pointer + 0x14), self.read_keyinfo(pointer + 0x58)], address=pointer)
        return super().read_condition(pointer)

    def read_keyinfo(self, address):
        lists = []
        for off in (0, 12, 24):
            begin, end = self.read32(address + off), self.read32(address + off + 4)
            if end < begin or (end - begin) % 4:
                raise RuntimeError('invalid original key vector')
            lists.append(list(struct.unpack(f'<{(end - begin) // 4}I', self.uc.mem_read(begin, end - begin))))
        return lists + [self.read32(address + 0x3c)]

    def put_context(self, ctx):
        super().put_context(ctx)
        self.uc.mem_write(self.CTX + 0xa4, struct.pack('<i', ctx.get('round_stage', 0)))
        self.uc.mem_write(MODS, b'\xa5' * 0x2000)
        cursor = [MODS]

        def take(n):
            address = cursor[0]
            cursor[0] = (address + n + 3) & ~3
            if cursor[0] > MODS + 0x2000:
                raise RuntimeError('mod data exhausted')
            return address

        def string(text):
            address = take(len(text) + 1)
            self.uc.mem_write(address, text + b'\0')
            return struct.pack('<3I', address, address + len(text), address + len(text) + 1)

        self.uc.mem_write(KEYINFO, b'\xa5' * 0x800)
        keys = ctx.get('keys')
        if keys is not None:
            for index, values in enumerate(keys[:3]):
                begin = KEYDATA + index * 0x100
                if values:
                    self.uc.mem_write(begin, struct.pack(f'<{len(values)}I', *values))
                self.uc.mem_write(KEYINFO + index * 12, struct.pack('<3I', begin, begin + 4 * len(values),
                                                                    begin + 4 * len(values)))
            self.uc.mem_write(KEYINFO + 0x3c, struct.pack('<IB', keys[3], ctx.get('keys_orientation', 0)))
            self.uc.mem_write(self.CTX, struct.pack('<I', KEYINFO))
        self.uc.mem_write(self.CTX + 0x84, struct.pack('<i', ctx.get('direction', 0)))
        self.uc.mem_write(self.CTX + 0xa8, bytes([ctx.get('keys_check', 0)]))
        for field, mods in zip((0xc8, 0xd4), ctx.get('mods', ([], []))):
            rows = b''.join(string(perk) + string(name) + string(b'') for perk, name in mods)
            begin = take(max(len(rows), 4))
            if rows:
                self.uc.mem_write(begin, rows)
            self.uc.mem_write(self.CTX + field, struct.pack('<3I', begin, begin + len(rows), begin + len(rows)))

    def _guard(self, extra=()):
        return super()._guard(extra) + [bytes(self.uc.mem_read(MODS, 0x2000)), bytes(self.uc.mem_read(KEYINFO, 0x800))]

    def _run(self, address, *args):
        if bytes(self.uc.mem_read(0x4a4634fc, 0x4a463624 - 0x4a4634fc)) + \
                bytes(self.uc.mem_read(0x4a461cc0, 0x4a461fd0 - 0x4a461cc0)) + \
                bytes(self.uc.mem_read(0x4a45c438, 0x4a45c494 - 0x4a45c438)) != self.condition_code:
            raise RuntimeError('original code modified')
        mark = self.heap
        try:
            return super()._run(address, *args)
        finally:
            self.heap = mark
