"""Genuine ARM oracle for the outer Move selector 0x4a487ac0.

Unchanged original code from the entry of 0x4a487ac0 to its return, no
callee or predicate stubs:

  0x4a487ac0  per candidate list: chained (+9) copy, best priority Move+0x68
              (floor 0x88ca6c00), top vector growth (0x4a78c7c8 / 0x4a7a9480),
              random index, out_of_range check, then
  0x4a20ef80  random generator (0x4a20f450 LCG twice, 0x4a20f480) on the
              state object 0x4a8faea0 (GOT word 0x4a8efdd8)
  0x4a483b00  transition entry -> 0x4a47ffe0 / predicates -> 0x4a494ab8 ->
              0x4a46c1fc / 0x4a44f3e0 (as in sf2_move_transition_oracle)
  0x4a494b54  physical-Move setter -> 0x4a46b32c
  then ModelObject +0x22c = Move+0x5c and +0x228 = candidate+0x10.

Stops (recorded, the run ends there): 0x4a4872c0 (inner selector, reached
for a list holding a chained candidate) and 0x4a76ea18 (std::out_of_range
"vector" of the top vector). 0x4a483b90 (debug log) must not run: its gate
byte 0x4a90cc6b is the shipped bss zero.

Fixtures: the MoveManager (+0x3c context array, +0x20 counter), the models
vector and ModelObjects (+0x630 animation with its node vector), the Moves
(+0x5c, +0x68, +0x94, +0x99, +0xd8) and MoveInfo transition vectors (the
records are the genuine parser's), the candidate vectors, and the
ModelConditions contexts (typed, as in sf2_move_transition_oracle).
"""
import struct

from unicorn import UC_HOOK_CODE
from unicorn.arm_const import UC_ARM_REG_LR, UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3, \
    UC_ARM_REG_R4, UC_ARM_REG_R5, UC_ARM_REG_FPSCR

from sf2_move_transition_oracle import OriginalMoveTransition, SETTER_WRITES, SELECT_TEST_RETURN, SELECT_MATCH, \
    SHIFT_RETURN

RNG_STATE = 0x4a8faea0
RNG_GOT = 0x4a8efdd8
DEBUG_FLAG = 0x4a90cc6b
SELECT_BOUNDARIES = {
    'outer_selector': 0x4a487ac0, 'random_scaled': 0x4a20ef80, 'random_lcg': 0x4a20f450,
    'random_scale': 0x4a20f480, 'transition_select': 0x4a483b00, 'conditions_eval': 0x4a47ffe0,
    'current_animation': 0x4a45973c, 'current_interval': 0x4a45b390, 'operator': 0x4a45cfb4,
    'setter': 0x4a494ab8, 'velocity_getter': 0x4a46c1fc, 'node_shift': 0x4a44f3e0,
    'physical_setter': 0x4a494b54, 'move_ref_a8': 0x4a46b32c, 'memmove': 0x4a7a9480,
    'push_candidate': 0x4a485f74, 'inner_selector': 0x4a4872c0, 'out_of_range': 0x4a76ea18,
}
RANDOM_CALL = 0x4a487cf4      # bl 0x4a20ef80: r1 = top.size()
RANDOM_RETURN = 0x4a487cf8    # after bl 0x4a20ef80: r0 = index
CHOSEN = 0x4a487d1c           # after ldr r4, [top, r4, lsl #2]: r4 = candidate
PHYSICAL_RETURN = 0x4a487ee0
PHYSICAL_WRITES = tuple(range(0x218, 0x220)) + (0x220,) + tuple(range(0x228, 0x230))
CAND = 0x18


class Stop(Exception):
    def __init__(self, kind, detail=None):
        super().__init__(kind)
        self.kind = kind
        self.detail = detail


class OriginalMoveSelect(OriginalMoveTransition):
    MANAGER = 0x10060000
    CTX_ARRAY = 0x10060100
    MODELS_VEC = 0x10060200
    MODELS_ARRAY = 0x10060300
    OUTER_VEC = 0x10060400
    OUTER_ARRAY = 0x10060500
    INNER = 0x10061000
    INNER_LIMIT = 0x10068000
    CONTEXTS = 0x10070000       # + k * 0x8000: object, data at +0x1000
    MAX_CONTEXTS = 4
    MODELS = 0x10090000         # + m * 0x2000
    MAX_MODELS = 4
    MOVES = 0x100a0000          # + j * 0x400
    MAX_MOVES = 64

    def __init__(self):
        super().__init__()
        if self.read32(RNG_GOT) != RNG_STATE:
            raise RuntimeError('random-state GOT word changed')
        if bytes(self.uc.mem_read(DEBUG_FLAG, 1)) != b'\0':
            raise RuntimeError('debug log gate 0x4a90cc6b is not the bss zero')
        self.select_hits = dict.fromkeys(SELECT_BOUNDARIES, 0)
        for name, address in SELECT_BOUNDARIES.items():
            self.uc.hook_add(UC_HOOK_CODE, self._count_select, user_data=name, begin=address, end=address)
        for address, handler in ((RANDOM_CALL, self._on_top), (RANDOM_RETURN, self._on_random), (CHOSEN, self._on_chosen),
                                 (0x4a483b00, self._on_transition), (0x4a4872c0, self._on_inner),
                                 (0x4a76ea18, self._on_throw), (0x4a483b90, self._on_debug),
                                 (0x4a494b54, self._on_physical)):
            self.uc.hook_add(UC_HOOK_CODE, handler, begin=address, end=address)
        self.events = []
        self.select_code = bytes(self.uc.mem_read(0x4a487ac0, 0x4a487f98 - 0x4a487ac0)) + \
            bytes(self.uc.mem_read(0x4a20ef80, 0x4a20f008 - 0x4a20ef80)) + \
            bytes(self.uc.mem_read(0x4a20f450, 0x4a20f488 - 0x4a20f450)) + \
            bytes(self.uc.mem_read(0x4a494b54, 0x4a494b78 - 0x4a494b54)) + \
            bytes(self.uc.mem_read(0x4a46b32c, 8))
        self.select_heap = None

    # ------------------------------------------------------------ hooks
    def _count_select(self, uc, address, size, name):
        if self.tracing:
            self.select_hits[name] += 1

    def _count(self, uc, address, size, name):
        self.transition_hits[name] += 1
        if name in ('current_animation', 'current_interval', 'operator') and self.tracing and self.events:
            self.events[-1]['predicates'] += 1

    def _on_test(self, uc, address, size, user_data):
        if self.tracing and uc.reg_read(UC_ARM_REG_LR) == SELECT_TEST_RETURN:
            self.events[-1]['tests'] += 1

    def _on_match(self, uc, address, size, user_data):
        if self.tracing:
            self.events[-1]['match'] = uc.reg_read(UC_ARM_REG_R5)

    def _on_shift(self, uc, address, size, user_data):
        if not self.tracing:
            return
        event = self.events[-1] if self.events else None
        if uc.reg_read(UC_ARM_REG_LR) != SHIFT_RETURN or event is None or event.get('shift') is not None:
            raise RuntimeError('0x4a44f3e0 reached unexpectedly')
        if uc.reg_read(UC_ARM_REG_R0) != self.read32(event['model'] + 0x630):
            raise RuntimeError('0x4a44f3e0 did not receive ModelObject +0x630')
        event['shift'] = bytes(uc.mem_read(uc.reg_read(UC_ARM_REG_R1), 12))

    def _on_top(self, uc, address, size, user_data):
        if self.tracing:
            self.events.append(dict(kind='top', count=uc.reg_read(UC_ARM_REG_R1),
                                    state=self.read32(uc.reg_read(UC_ARM_REG_R0))))

    def random_direct(self, seed, n):
        """0x4a20ef80(&state, n) and 0x4a20f450 on the state object itself."""
        self.uc.mem_write(RNG_STATE, struct.pack('<I', seed))
        self.reg32_write(UC_ARM_REG_FPSCR, 0)
        value = self.call(0x4a20ef80, RNG_STATE, n)
        after = self.read32(RNG_STATE)
        self.uc.mem_write(RNG_STATE, struct.pack('<I', seed))
        step = self.call(0x4a20f450, RNG_STATE)
        return value, after, step, self.read32(RNG_STATE)

    def _on_random(self, uc, address, size, user_data):
        if self.tracing:
            self.events.append(dict(kind='random', value=uc.reg_read(UC_ARM_REG_R0)))

    def _on_chosen(self, uc, address, size, user_data):
        if self.tracing:
            self.events.append(dict(kind='chosen', candidate=uc.reg_read(UC_ARM_REG_R4)))

    def _on_transition(self, uc, address, size, user_data):
        if self.tracing:
            self.events.append(dict(kind='transition', model=uc.reg_read(UC_ARM_REG_R0),
                                    context=uc.reg_read(UC_ARM_REG_R1), move=uc.reg_read(UC_ARM_REG_R2),
                                    sign=uc.reg_read(UC_ARM_REG_R3), tests=0, predicates=0, match=None,
                                    shift=None))

    def _on_physical(self, uc, address, size, user_data):
        if self.tracing:
            self.events.append(dict(kind='physical', model=uc.reg_read(UC_ARM_REG_R0),
                                    move=uc.reg_read(UC_ARM_REG_R1), byte=uc.reg_read(UC_ARM_REG_R2)))

    def _on_inner(self, uc, address, size, user_data):
        if not self.tracing:
            return
        vec = uc.reg_read(UC_ARM_REG_R2)
        begin, end = self.read32(vec), self.read32(vec + 4)
        raise Stop('chained', dict(model=uc.reg_read(UC_ARM_REG_R1), manager=uc.reg_read(UC_ARM_REG_R0),
                                   candidates=bytes(uc.mem_read(begin, end - begin))))

    def _on_throw(self, uc, address, size, user_data):
        if self.tracing:
            raise Stop('out_of_range')

    def _on_debug(self, uc, address, size, user_data):
        raise RuntimeError('debug log 0x4a483b90 reached')

    # ------------------------------------------------------------ fixtures
    def context_address(self, k):
        return self.CONTEXTS + k * 0x8000

    def put_contexts(self, contexts):
        if len(contexts) > self.MAX_CONTEXTS:
            raise RuntimeError('too many contexts')
        saved = (self.CTX, self.CTX_DATA, self.CTX_DATA_SIZE)
        try:
            for k, ctx in enumerate(contexts):
                self.CTX = self.context_address(k)
                self.CTX_DATA = self.CTX + 0x1000
                self.CTX_DATA_SIZE = 0x7000
                self.put_context(ctx)
        finally:
            self.CTX, self.CTX_DATA, self.CTX_DATA_SIZE = saved
        self.uc.mem_write(self.CTX_ARRAY, b''.join(struct.pack('<I', self.context_address(k))
                                                   for k in range(len(contexts))))
        self.uc.mem_write(self.MANAGER, b'\x4d' * 0x100)
        self.uc.mem_write(self.MANAGER + 0x3c, struct.pack('<I', self.CTX_ARRAY))
        self.uc.mem_write(self.MANAGER + 0x20, struct.pack('<I', 0x1234))
        self.context_count = len(contexts)

    def move_address(self, j):
        return self.MOVES + j * 0x400

    def put_moves(self, moves):
        """moves: dict(records, priority, word_5c, physical, velocity_bits)."""
        if len(moves) > self.MAX_MOVES:
            raise RuntimeError('too many Moves')
        for j, move in enumerate(moves):
            base = self.move_address(j)
            info = base + 0x200
            vector = base + 0x2c0
            pointers = [r['address'] for r in move['records']]
            if len(pointers) > 0x50:
                raise RuntimeError('too many records')
            self.uc.mem_write(base, b'\x6b' * 0x170)
            self.uc.mem_write(base + 0x5c, struct.pack('<I', move['word_5c']))
            self.uc.mem_write(base + 0x68, struct.pack('<i', move['priority']))
            self.uc.mem_write(base + 0x94, struct.pack('<I', info))
            self.uc.mem_write(base + 0x99, bytes([move['physical']]))
            self.uc.mem_write(base + 0xd8, struct.pack('<3I', *move['velocity_bits']))
            self.uc.mem_write(info, b'\x6c' * 0xc0)
            end = vector + 4 * len(pointers)
            if pointers:
                self.uc.mem_write(vector, struct.pack(f'<{len(pointers)}I', *pointers))
            self.uc.mem_write(info + 0x40, struct.pack('<3I', vector, end, end))
        self.move_count = len(moves)

    def model_address(self, m):
        return self.MODELS + m * 0x2000

    def put_models(self, models):
        """models: dict(nodes=[(position bits, previous bits)], pending=(5 values), state=bytes 0x18 at +0x218)."""
        if len(models) > self.MAX_MODELS:
            raise RuntimeError('too many models')
        self.node_addresses = []
        for m, model in enumerate(models):
            base = self.model_address(m)
            animation, node_vec, nodes = base + 0x800, base + 0xa00, base + 0xc00
            self.uc.mem_write(base, b'\x5a' * 0x800)
            self.uc.mem_write(base + 0x630, struct.pack('<I', animation))
            p = model['pending']
            self.uc.mem_write(base + 0x708, struct.pack('<3IB3xi', p[0], p[1], p[2], p[3], p[4]))
            self.uc.mem_write(base + 0x218, model['state'])
            self.uc.mem_write(animation, b'\x3c' * 0x130)
            self.uc.mem_write(animation + 0xdc, struct.pack('<I', animation + 0x100 - 0x1c))
            addresses = [nodes + i * 0x40 for i in range(len(model['nodes']))]
            end = node_vec + 4 * len(addresses)
            if addresses:
                self.uc.mem_write(node_vec, struct.pack(f'<{len(addresses)}I', *addresses))
            self.uc.mem_write(animation + 0x100, struct.pack('<3I', node_vec, end, end))
            for address, (position, previous) in zip(addresses, model['nodes']):
                self.uc.mem_write(address, b'\x77' * 0x40)
                self.uc.mem_write(address + 0xc, struct.pack('<6I', *position, *previous))
            self.node_addresses.append(addresses)
        self.uc.mem_write(self.MODELS_ARRAY, b''.join(struct.pack('<I', self.model_address(m))
                                                      for m in range(len(models))))
        end = self.MODELS_ARRAY + 4 * len(models)
        self.uc.mem_write(self.MODELS_VEC, struct.pack('<3I', self.MODELS_ARRAY, end, end))
        self.model_count = len(models)

    def put_lists(self, lists):
        """lists: [[dict(move, sign, byte_8, chained, context, word_10, word_14)]]."""
        cursor = self.INNER
        outer = b''
        self.candidate_addresses = []
        for items in lists:
            raw = b''.join(struct.pack('<IIBB2xIII', self.move_address(c['move']), c['sign'] & 0xffffffff,
                                       c['byte_8'], c['chained'], c['context'], c['word_10'], c['word_14'])
                           for c in items)
            begin = cursor
            if raw:
                self.uc.mem_write(begin, raw)
            cursor = (cursor + len(raw) + 15) & ~15
            if cursor > self.INNER_LIMIT:
                raise RuntimeError('candidate area exhausted')
            outer += struct.pack('<3I', begin, begin + len(raw), begin + len(raw))
            self.candidate_addresses.append([begin + i * CAND for i in range(len(items))])
        if outer:
            self.uc.mem_write(self.OUTER_ARRAY, outer)
        end = self.OUTER_ARRAY + len(outer)
        self.uc.mem_write(self.OUTER_VEC, struct.pack('<3I', self.OUTER_ARRAY, end, end))
        self.list_extent = (self.INNER, cursor)

    # ------------------------------------------------------------ run
    def _fixed(self):
        regions = [(self.MANAGER, 0x200), (self.MODELS_VEC, 12), (self.MODELS_ARRAY, 4 * self.model_count),
                   (self.OUTER_VEC, 12), (self.OUTER_ARRAY, 0x200),
                   (self.list_extent[0], self.list_extent[1] - self.list_extent[0])]
        regions += [(self.context_address(k), 0x8000) for k in range(self.context_count)]
        regions += [(self.move_address(j), 0x400) for j in range(self.move_count)]
        return [bytes(self.uc.mem_read(a, n)) if n else b'' for a, n in regions]

    def run(self, seed, record_pointers):
        """0x4a487ac0(manager, &models, &candidates) from entry to return."""
        if self.select_heap is None:
            self.select_heap = self.heap
        self.heap = self.select_heap
        if self._code() != self.code or bytes(self.uc.mem_read(0x4a487ac0, 0x4a487f98 - 0x4a487ac0)) + \
                bytes(self.uc.mem_read(0x4a20ef80, 0x4a20f008 - 0x4a20ef80)) + \
                bytes(self.uc.mem_read(0x4a20f450, 0x4a20f488 - 0x4a20f450)) + \
                bytes(self.uc.mem_read(0x4a494b54, 0x4a494b78 - 0x4a494b54)) + \
                bytes(self.uc.mem_read(0x4a46b32c, 8)) != self.select_code:
            raise RuntimeError('original code modified')
        self.uc.mem_write(RNG_STATE, struct.pack('<I', seed))
        fixed = self._fixed()
        records = [(p, bytes(self.uc.mem_read(p, 0x14))) for p in record_pointers]
        models_before = [bytearray(self.uc.mem_read(self.model_address(m), 0x800)) for m in range(self.model_count)]
        nodes_before = [[bytearray(self.uc.mem_read(a, 0x40)) for a in addrs] for addrs in self.node_addresses]
        self.events = []
        self.diagnostics = []
        self.reg32_write(UC_ARM_REG_FPSCR, 0)
        self.uc.ctl_flush_tb()
        self.tracing = True
        stop = None
        try:
            self.call(0x4a487ac0, self.MANAGER, self.MODELS_VEC, self.OUTER_VEC)
        except Stop as s:
            stop = s
        finally:
            self.tracing = False
        if self._fixed() != fixed or any(bytes(self.uc.mem_read(p, 0x14)) != raw for p, raw in records):
            raise RuntimeError('0x4a487ac0 mutated manager/vectors/candidates/Moves/records/contexts')
        allowed = set(SETTER_WRITES) | set(PHYSICAL_WRITES)
        models = []
        for m in range(self.model_count):
            after = bytearray(self.uc.mem_read(self.model_address(m), 0x800))
            snapshot = bytes(after)
            for offset in allowed:
                after[offset] = models_before[m][offset]
            if after != models_before[m]:
                raise RuntimeError(f'model {m}: bytes outside the selector fields written')
            nodes = []
            for address, before in zip(self.node_addresses[m], nodes_before[m]):
                node = bytearray(self.uc.mem_read(address, 0x40))
                nodes.append(bytes(node[0xc:0x24]))
                node[0xc:0x24] = before[0xc:0x24]
                if node != before:
                    raise RuntimeError('node bytes outside position/previous written')
            models.append(dict(raw=snapshot, nodes=nodes))
        if set(self.diagnostics) - {'animation_wrong_type'}:
            raise RuntimeError(f'unexpected log {self.diagnostics}')
        return dict(stop=stop.kind if stop else None, stop_detail=stop.detail if stop else None,
                    seed_after=self.read32(RNG_STATE), events=list(self.events), models=models,
                    diagnostics=list(self.diagnostics))
