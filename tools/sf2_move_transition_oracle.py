"""Genuine ARM oracle for Move transitions 0x4a483b00 and their Conditions.

Unchanged original code, no predicate or callee stubs:

  0x4a47a7e0  <Transitions> parser (0x4a47fe68 record ctor, 0x4a47a3e4
              Conditions list, 0x4a47fea4 copy into record +0x8)
  0x4a465374  Move-Condition factory (enum 0x4a474dd0 over the map filled by
              the original initializer 0x4a477940), constructors 0x4a45999c
              CurrentAnimation / 0x4a45b4f4 CurrentInterval / 0x4a45d088
              Operator (children 0x4a465254), base parse 0x4a458ab0 with
              Player 0x4a704424
  0x4a483b00  transition selection over *(move+0x94)+0x40..+0x44
  0x4a47ffe0  Conditions list, virtual +8 of every condition
  0x4a45973c / 0x4a45b390 / 0x4a45cfb4  the three predicates
  0x4a494ab8  deferred-Move setter with 0x4a46c1fc and 0x4a44f3e0

Fixtures: the four std::map headers of the enum initializer (as in
sf2_input_keys_oracle), the ModelConditions context (+0x8 interval vector,
+0x14 Move names, +0x20/+0x2c/+0x38/+0x44 animation names, +0xac..+0xae
physics bytes), live Interval objects owning +0xc/+0x10/+0x18 only, the
ModelObject (+0x630 and the setter's fields), the Move (+0x94, +0xd8),
the MoveInfo transitions vector (+0x40..+0x48; the records themselves are
the genuine parser's), and a ModelAnimation +0xdc -> node vector +0x1c whose
nodes own position +0xc / previous +0x18. new/delete use the bounded arena
of OriginalLoader (fill 0xa5, no reuse). Log 0x4a1d5570 is recorded and
skipped only from the listed return addresses (no game state); any other
diagnostic or error path fails.
"""
import struct
import xml.etree.ElementTree as ET

from unicorn import UC_HOOK_CODE
from unicorn.arm_const import UC_ARM_REG_LR, UC_ARM_REG_PC, UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R5, \
    UC_ARM_REG_FPSCR

from sf2_input_keys_oracle import OriginalInputKeys

VT_ANIMATION, VT_INTERVAL, VT_OPERATOR = 0x4a8d0df0, 0x4a8d0f08, 0x4a8d0fb0
VT_ROUND_STAGE, VT_MOD_EXISTS = 0x4a8d1138, 0x4a8d0fe8
PREDICATE_OF = {VT_ANIMATION: 0x4a45973c, VT_INTERVAL: 0x4a45b390, VT_OPERATOR: 0x4a45cfb4,
                VT_ROUND_STAGE: 0x4a4634fc, VT_MOD_EXISTS: 0x4a461cc0}
TRANSITION_BOUNDARIES = {
    'transitions_parser': 0x4a47a7e0, 'transition_ctor': 0x4a47fe68, 'conditions_parser': 0x4a47a3e4,
    'transition_conditions_copy': 0x4a47fea4, 'condition_factory': 0x4a465374,
    'condition_enum': 0x4a474dd0, 'operator_children': 0x4a465254, 'condition_base_parse': 0x4a458ab0,
    'player_type': 0x4a704424, 'animation_ctor': 0x4a45999c, 'interval_ctor': 0x4a45b4f4,
    'operator_ctor': 0x4a45d088, 'transition_select': 0x4a483b00, 'conditions_eval': 0x4a47ffe0,
    'current_animation': 0x4a45973c, 'current_interval': 0x4a45b390, 'operator': 0x4a45cfb4,
    'setter': 0x4a494ab8, 'velocity_getter': 0x4a46c1fc, 'node_shift': 0x4a44f3e0,
}
DIAGNOSTIC_RETURNS = {0x4a459784: 'animation_wrong_type', 0x4a459958: 'animation_wrong_type',
                      0x4a7044f0: 'player_unknown'}
SELECT_TEST_RETURN = 0x4a483b58     # bl 0x4a47ffe0 inside 0x4a483b00
SELECT_MATCH = 0x4a483b60           # ldrb r3, [r5]: r5 is the matching record
SHIFT_RETURN = 0x4a494b48
NODE_SPAN = 0x30
SETTER_WRITES = tuple(range(0x708, 0x710)) + (0x714,) + tuple(range(0x718, 0x71c))


class OriginalMoveTransition(OriginalInputKeys):
    CTX = 0x10040000
    CTX_SIZE = 0xb0
    CTX_DATA = 0x10041000
    CTX_DATA_SIZE = 0x7000
    RECORDS_VEC = 0x10048000
    MODEL = 0x10050000
    MODEL_SIZE = 0x800
    MOVE = 0x10051000
    MOVE_INFO = 0x10052000
    ANIMATION = 0x10053000
    NODE_VEC = 0x10054000
    NODES = 0x10055000
    SELECT_VEC = 0x10057000
    DOC, RESULT, HOLDER, NAME = 0x10003000, 0x10004000, 0x10005000, 0x10007000

    def __init__(self):
        self.diagnostics = []
        self.tracing = False
        super().__init__()
        self.allocation_fill = 0xa5
        self.transition_hits = dict.fromkeys(TRANSITION_BOUNDARIES, 0)
        for name, address in TRANSITION_BOUNDARIES.items():
            self.uc.hook_add(UC_HOOK_CODE, self._count, user_data=name, begin=address, end=address)
        self.uc.hook_add(UC_HOOK_CODE, self._on_test, begin=0x4a47ffe0, end=0x4a47ffe0)
        self.uc.hook_add(UC_HOOK_CODE, self._on_match, begin=SELECT_MATCH, end=SELECT_MATCH)
        self.uc.hook_add(UC_HOOK_CODE, self._on_shift, begin=0x4a44f3e0, end=0x4a44f3e0)
        self.counts = dict(predicates=0, tests=0)
        self.match = None
        self.shift = None
        self.code = self._code()

    def _code(self):
        ranges = ((0x4a483b00, 0x4a483b90), (0x4a47ffe0, 0x4a480034), (0x4a45973c, 0x4a459990),
                  (0x4a45b390, 0x4a45b4b0), (0x4a45cfb4, 0x4a45d000), (0x4a494ab8, 0x4a494b54),
                  (0x4a44f3e0, 0x4a44f454))
        return b''.join(bytes(self.uc.mem_read(lo, hi - lo)) for lo, hi in ranges)

    # ------------------------------------------------------------ hooks
    def error(self, uc, address, size, context):
        lr = uc.reg_read(UC_ARM_REG_LR)
        if address == 0x4a1d5570 and lr in DIAGNOSTIC_RETURNS:
            self.diagnostics.append(DIAGNOSTIC_RETURNS[lr])
            uc.reg_write(UC_ARM_REG_PC, lr)
            return
        raise RuntimeError(f'original error path {address:#x}, LR={lr:#x}')

    def _count(self, uc, address, size, name):
        self.transition_hits[name] += 1
        if name in ('current_animation', 'current_interval', 'operator') and self.tracing:
            self.counts['predicates'] += 1

    def _on_test(self, uc, address, size, user_data):
        if self.tracing and uc.reg_read(UC_ARM_REG_LR) == SELECT_TEST_RETURN:
            self.counts['tests'] += 1

    def _on_match(self, uc, address, size, user_data):
        if self.tracing:
            self.match = uc.reg_read(UC_ARM_REG_R5)

    def _on_shift(self, uc, address, size, user_data):
        if not self.tracing:
            return
        if uc.reg_read(UC_ARM_REG_LR) != SHIFT_RETURN or self.shift is not None:
            raise RuntimeError('0x4a44f3e0 reached unexpectedly')
        if uc.reg_read(UC_ARM_REG_R0) != self.ANIMATION:
            raise RuntimeError('0x4a44f3e0 did not receive ModelObject +0x630')
        self.shift = bytes(uc.mem_read(uc.reg_read(UC_ARM_REG_R1), 12))

    # ------------------------------------------------------------ parsing
    def parse_all(self, elements):
        """Genuine 0x4a47a7e0 on every <Transitions> element. One pugixml
        document holds them all (children of <Set>, walked by the original
        first_child 0x4a238970 / next_sibling 0x4a2388b8); records persist,
        since the parser and the factory register every object in global
        vectors. Returns [(record pointers, diagnostics)] in input order."""
        root_element = ET.Element('Set')
        root_element.extend(elements)
        data = ET.tostring(root_element, encoding='utf-8')
        if len(data) > 0x700000:
            raise RuntimeError('Transitions XML too large for the input window')
        self.uc.mem_write(self.INPUT_ADDRESS, data)
        self.call(0x4a239ad8, self.DOC)
        self.call(0x4a23a0cc, self.RESULT, self.DOC, self.INPUT_ADDRESS, len(data), 0x74, 0)
        if self.read32(self.RESULT):
            raise RuntimeError('Transitions XML failed')
        self.uc.mem_write(self.NAME, b'Set\0')
        root = self.call(0x4a2387a4, self.DOC, self.NAME)
        self.uc.mem_write(self.HOLDER, struct.pack('<I', root))
        node = self.call(0x4a238970, self.HOLDER)
        out = []
        for element in elements:
            if not node:
                raise RuntimeError('pugixml child walk ended early')
            self.uc.mem_write(self.HOLDER + 4, struct.pack('<I', node))
            self.uc.mem_write(self.RECORDS_VEC, b'\xa5' * 12)
            self.diagnostics = []
            if self.call(0x4a47a7e0, self.RECORDS_VEC, self.HOLDER + 4) != self.RECORDS_VEC:
                raise RuntimeError('0x4a47a7e0 did not return its vector')
            begin, end = struct.unpack('<2I', self.uc.mem_read(self.RECORDS_VEC, 8))
            pointers = list(struct.unpack(f'<{(end - begin) // 4}I', self.uc.mem_read(begin, end - begin)))
            out.append((pointers, list(self.diagnostics)))
            node = self.call(0x4a2388b8, self.HOLDER + 4)
        if node:
            raise RuntimeError('pugixml child walk has extra nodes')
        return out

    def cpp_string(self, begin, end):
        if end < begin:
            raise RuntimeError('invalid original string')
        return bytes(self.uc.mem_read(begin, end - begin))

    def read_condition(self, pointer):
        vt = self.read32(pointer)
        raw = bytes(self.uc.mem_read(pointer, 0x28))
        out = dict(kind=self.read32(pointer + 8), negate=raw[0xc], player=self.read32(pointer + 0x10), type=0,
                   name=b'', has_name=0, no_animation=0, physics=0, children=[])
        if vt == VT_ANIMATION:
            string = self.read32(pointer + 0x14)
            if string:
                out['name'] = self.cpp_string(self.read32(string), self.read32(string + 4))
                out['has_name'] = 1
            out['no_animation'], out['physics'] = raw[0x18], raw[0x19]
        elif vt == VT_INTERVAL:
            out['type'] = self.read32(pointer + 0x14)
            out['name'] = self.cpp_string(self.read32(pointer + 0x1c), self.read32(pointer + 0x20))
        elif vt == VT_ROUND_STAGE:
            out['name'] = self.cpp_string(self.read32(pointer + 0x14), self.read32(pointer + 0x18))
        elif vt == VT_MOD_EXISTS:
            out['name'] = self.cpp_string(self.read32(pointer + 0x14), self.read32(pointer + 0x18))
            out['perk'] = self.cpp_string(self.read32(pointer + 0x20), self.read32(pointer + 0x24))
        elif vt == VT_OPERATOR:
            out['type'] = self.read32(pointer + 0x14)
            begin, end = self.read32(pointer + 0x18), self.read32(pointer + 0x1c)
            out['children'] = [self.read_condition(p) for p in
                               struct.unpack(f'<{(end - begin) // 4}I', self.uc.mem_read(begin, end - begin))]
        else:
            raise RuntimeError(f'unexpected Condition vtable {vt:#x}')
        out['address'] = pointer
        return out

    def read_record(self, pointer):
        raw = bytes(self.uc.mem_read(pointer, 0x14))
        frame = struct.unpack_from('<i', raw, 4)[0]
        begin, end = struct.unpack_from('<2I', raw, 8)
        conditions = [self.read_condition(p) for p in
                      struct.unpack(f'<{(end - begin) // 4}I', self.uc.mem_read(begin, end - begin))]
        return dict(frame_shift=raw[0], frame=frame, conditions=conditions, address=pointer)

    # ------------------------------------------------------------ context
    def put_context(self, ctx):
        """ctx: intervals (None = +0x8 NULL, or [(name, type)]), moves, animations[4], physics[3]."""
        self.uc.mem_write(self.CTX, b'\xa5' * self.CTX_SIZE)
        self.uc.mem_write(self.CTX_DATA, b'\xa5' * self.CTX_DATA_SIZE)
        cursor = [self.CTX_DATA]

        def take(n):
            address = cursor[0]
            cursor[0] = (address + n + 3) & ~3
            if cursor[0] > self.CTX_DATA + self.CTX_DATA_SIZE:
                raise RuntimeError('context data exhausted')
            return address

        def string(text):
            address = take(len(text) + 1)
            self.uc.mem_write(address, text + b'\0')
            return struct.pack('<3I', address, address + len(text), address + len(text) + 1)

        def string_vector(field, names):
            items = b''.join(string(n) for n in names)
            begin = take(max(len(items), 4))
            self.uc.mem_write(begin, items)
            self.uc.mem_write(self.CTX + field, struct.pack('<3I', begin, begin + len(items), begin + len(items)))

        if ctx['intervals'] is None:
            self.uc.mem_write(self.CTX + 8, struct.pack('<I', 0))
        else:
            objects = []
            for name, kind in ctx['intervals']:
                obj = take(0x20)
                text = string(name)
                self.uc.mem_write(obj + 0xc, text)
                self.uc.mem_write(obj + 0x18, struct.pack('<I', kind & 0xffffffff))
                objects.append(obj)
            vector = take(12)
            array = take(max(4 * len(objects), 4))
            if objects:
                self.uc.mem_write(array, struct.pack(f'<{len(objects)}I', *objects))
            end = array + 4 * len(objects)
            self.uc.mem_write(vector, struct.pack('<3I', array, end, end))
            self.uc.mem_write(self.CTX + 8, struct.pack('<I', vector))
        string_vector(0x14, ctx['moves'])
        for i, field in enumerate((0x20, 0x2c, 0x38, 0x44)):
            string_vector(field, ctx['animations'][i])
        self.uc.mem_write(self.CTX + 0xac, bytes(ctx['physics']))

    def _guard(self, extra=()):
        return [bytes(self.uc.mem_read(self.CTX, self.CTX_SIZE)),
                bytes(self.uc.mem_read(self.CTX_DATA, self.CTX_DATA_SIZE))] + \
               [bytes(self.uc.mem_read(a, n)) for a, n in extra]

    def _run(self, address, *args):
        self.counts = dict(predicates=0, tests=0)
        self.diagnostics = []
        self.match = None
        self.shift = None
        if self._code() != self.code:
            raise RuntimeError('original code modified')
        self.reg32_write(UC_ARM_REG_FPSCR, 0)
        self.uc.ctl_flush_tb()
        self.tracing = True
        try:
            return self.call(address, *args)
        finally:
            self.tracing = False

    def eval_condition(self, condition):
        """vtable +8 of one genuine condition object."""
        pointer = condition['address']
        before = self._guard(((pointer, 0x28),))
        value = self._run(self.read32(self.read32(pointer) + 8), pointer, self.CTX)
        if self._guard(((pointer, 0x28),)) != before:
            raise RuntimeError('predicate mutated its inputs')
        return dict(value=value, predicates=self.counts['predicates'],
                    diagnostics=self.diagnostics.count('animation_wrong_type'), log=list(self.diagnostics))

    def eval_record(self, record):
        """0x4a47ffe0 on one genuine record."""
        pointer = record['address']
        before = self._guard(((pointer, 0x14),))
        value = self._run(0x4a47ffe0, pointer, self.CTX)
        if self._guard(((pointer, 0x14),)) != before:
            raise RuntimeError('0x4a47ffe0 mutated its inputs')
        return dict(value=value, predicates=self.counts['predicates'],
                    diagnostics=self.diagnostics.count('animation_wrong_type'), log=list(self.diagnostics))

    # ------------------------------------------------------------ selection
    def prepare_model(self, nodes, pending):
        """ModelObject with +0x630 -> ModelAnimation +0xdc -> node vector +0x1c."""
        self.uc.mem_write(self.MODEL, b'\x5a' * self.MODEL_SIZE)
        self.uc.mem_write(self.MODEL + 0x630, struct.pack('<I', self.ANIMATION))
        self.uc.mem_write(self.MODEL + 0x708, struct.pack('<3IB3xi', pending[0], pending[1], pending[2],
                                                         pending[3], pending[4]))
        self.uc.mem_write(self.ANIMATION, b'\x3c' * 0x130)
        self.uc.mem_write(self.ANIMATION + 0xdc, struct.pack('<I', self.ANIMATION + 0x100 - 0x1c))
        addresses = [self.NODES + i * 0x40 for i in range(len(nodes))]
        end = self.NODE_VEC + 4 * len(addresses)
        if addresses:
            self.uc.mem_write(self.NODE_VEC, struct.pack(f'<{len(addresses)}I', *addresses))
        self.uc.mem_write(self.ANIMATION + 0x100, struct.pack('<3I', self.NODE_VEC, end, end))
        for address, (position, previous) in zip(addresses, nodes):
            self.uc.mem_write(address, b'\x77' * 0x40)
            self.uc.mem_write(address + 0xc, struct.pack('<6I', *position, *previous))
        self.node_addresses = addresses

    def select(self, records, velocity_bits, sign):
        """0x4a483b00(ModelObject, context, Move, sign) from its entry to its return."""
        pointers = [r['address'] for r in records]
        self.uc.mem_write(self.MOVE, b'\x6b' * 0x170)
        self.uc.mem_write(self.MOVE + 0x94, struct.pack('<I', self.MOVE_INFO))
        self.uc.mem_write(self.MOVE + 0xd8, struct.pack('<3I', *velocity_bits))
        self.uc.mem_write(self.MOVE_INFO, b'\x6c' * 0xc0)
        end = self.SELECT_VEC + 4 * len(pointers)
        if pointers:
            self.uc.mem_write(self.SELECT_VEC, struct.pack(f'<{len(pointers)}I', *pointers))
        self.uc.mem_write(self.MOVE_INFO + 0x40, struct.pack('<3I', self.SELECT_VEC, end, end))
        records_bytes = [(p, 0x14) for p in pointers]
        fixed = [(self.MOVE, 0x170), (self.MOVE_INFO, 0xc0), (self.ANIMATION, 0x130), (self.NODE_VEC, 0x100)]
        before = self._guard(fixed + records_bytes)
        model_before = bytearray(self.uc.mem_read(self.MODEL, self.MODEL_SIZE))
        nodes_before = [bytearray(self.uc.mem_read(a, 0x40)) for a in self.node_addresses]
        self._run(0x4a483b00, self.MODEL, self.CTX, self.MOVE, sign)
        if self._guard(fixed + records_bytes) != before:
            raise RuntimeError('0x4a483b00 mutated Move/MoveInfo/records/context')
        model_after = bytearray(self.uc.mem_read(self.MODEL, self.MODEL_SIZE))
        pending = bytes(model_after[0x708:0x71c])
        for offset in SETTER_WRITES:
            model_after[offset] = model_before[offset]
        if model_after != model_before:
            raise RuntimeError('0x4a483b00 wrote ModelObject bytes outside the setter fields')
        nodes = []
        for address, before_node in zip(self.node_addresses, nodes_before):
            after = bytearray(self.uc.mem_read(address, 0x40))
            nodes.append(bytes(after[0xc:0x24]))
            after[0xc:0x24] = before_node[0xc:0x24]
            if after != before_node:
                raise RuntimeError('node bytes outside position/previous written')
        if set(self.diagnostics) - {'animation_wrong_type'}:
            raise RuntimeError(f'unexpected log during selection {self.diagnostics}')
        index = pointers.index(self.match) if self.match is not None else None
        return dict(pending=pending, shift=self.shift, nodes=nodes, index=index, tests=self.counts['tests'],
                    predicates=self.counts['predicates'], diagnostics=len(self.diagnostics))
