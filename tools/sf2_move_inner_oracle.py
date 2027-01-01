"""Genuine ARM oracle for the AI-independent pieces of the inner Move
selector 0x4a4872c0.

Unchanged original code, no callee stubs:

  0x4a46ccc4  exclusion test: 0 when the Move is in the vector Move +4..+8
  0x4a46b980  first Keys condition of a Conditions vector (kind 4 through
              __dynamic_cast 0x4a791850, Operator kind 8 recursion into
              +0x18); called on the genuine parser's vectors
  0x4a45c494  Keys vtable +0x20: flag ? 0x4a44c658(this+0x14, other) : 1,
              then Not (byte +0xc)
  0x4a4872c0  from its entry to its return: copy 0x4a4852d0, phase 1
              (in-place compaction with 0x4a46ccc4), resize 0x4a487240,
              phase 2 over MoveInfo +0x1c..+0x20 (empty Tactics only), then
              0x4a485b80 (Move vector growth, 0x4a495f5c brain = model
              +0x634, 0x4a442298: *(brain+0x14)+0x1e4 == 0 -> -1) -> NULL,
              frees and return

The work vector is observed (read only) at the entry of 0x4a485b80. A run
with an enemy present and a non-empty work vector stops (recorded) at the
entry of the AI state builder 0x4a44218c, which is not ported.

Fixtures: Moves (+4 exclusion vector, +0x94 MoveInfo with +0x10 / +0x1c
vectors), the candidate vector (0x18-byte records), the ModelObject
(+0x634 brain), the brain (+0x14 model) and that model (+0x1e4 enemy), the
MoveManager pointer (not read on this path), and an enemy ModelObject
(+0x620 parent 0, read by 0x4a495f6c before the AI state builder). Conditions are the genuine
parser's objects.
"""
import struct

from unicorn import UC_HOOK_CODE
from unicorn.arm_const import UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2

from sf2_move_conditions_numeric_oracle import OriginalMoveConditionsNumeric

INNER_BOUNDARIES = {
    'inner_selector': 0x4a4872c0, 'vector_copy': 0x4a4852d0, 'exclusion': 0x4a46ccc4,
    'vector_resize': 0x4a487240, 'brain_pick': 0x4a485b80, 'brain_getter': 0x4a495f5c,
    'brain_decide': 0x4a442298, 'enemy_getter': 0x4a495b08, 'keys_find': 0x4a46b980,
    'dynamic_cast': 0x4a791850, 'keys_compare': 0x4a45c494, 'keys_match': 0x4a44c658,
    'parent_getter': 0x4a495f6c,
}
AI_STATE = 0x4a44218c
REGION, REGION_SIZE = 0x30000000, 0x100000
CAND = 0x18


class Stop(Exception):
    def __init__(self, kind):
        super().__init__(kind)
        self.kind = kind


class OriginalMoveInner(OriginalMoveConditionsNumeric):
    MOVES = REGION                    # + j * 0x100
    INFOS = REGION + 0x10000          # + j * 0x200
    LISTS = REGION + 0x30000          # exclusion arrays
    CANDS = REGION + 0x40000
    MODEL = REGION + 0x50000
    BRAIN = REGION + 0x52000
    BRAIN_MODEL = REGION + 0x53000
    MANAGER = REGION + 0x55000
    VEC = REGION + 0x56000
    ENEMY = REGION + 0x58000
    MAX_MOVES = 0x100

    def __init__(self):
        super().__init__()
        self.uc.mem_map(REGION, REGION_SIZE)
        self.inner_hits = dict.fromkeys(INNER_BOUNDARIES, 0)
        for name, address in INNER_BOUNDARIES.items():
            self.uc.hook_add(UC_HOOK_CODE, self._count_inner, user_data=name, begin=address, end=address)
        self.uc.hook_add(UC_HOOK_CODE, self._on_pick, begin=0x4a485b80, end=0x4a485b80)
        self.uc.hook_add(UC_HOOK_CODE, self._on_ai, begin=AI_STATE, end=AI_STATE)
        self.inner_code = self._inner_code()
        self.inner_heap = None
        self.observed = None

    def _inner_code(self):
        ranges = ((0x4a4872c0, 0x4a487ab4), (0x4a46ccc4, 0x4a46cd14), (0x4a46b980, 0x4a46ba64),
                  (0x4a45c494, 0x4a45c4c8), (0x4a485b80, 0x4a485d74), (0x4a442298, 0x4a4422f0),
                  (0x4a495f5c, 0x4a495f64), (0x4a495b08, 0x4a495b10), (0x4a495f6c, 0x4a495f80))
        return b''.join(bytes(self.uc.mem_read(lo, hi - lo)) for lo, hi in ranges)

    def _count_inner(self, uc, address, size, name):
        if self.tracing:
            self.inner_hits[name] += 1

    def _on_pick(self, uc, address, size, user_data):
        if not self.tracing:
            return
        vec = uc.reg_read(UC_ARM_REG_R2)
        begin, end = self.read32(vec), self.read32(vec + 4)
        if (end - begin) % CAND:
            raise RuntimeError('work vector is not a candidate vector')
        self.observed = [bytes(uc.mem_read(begin + k * CAND, CAND)) for k in range((end - begin) // CAND)]

    def _on_ai(self, uc, address, size, user_data):
        if self.tracing:
            raise Stop('ai')

    def _run(self, address, *args):
        if self._inner_code() != self.inner_code:
            raise RuntimeError('original code modified')
        return super()._run(address, *args)

    # ------------------------------------------------------------ direct calls
    def exclusion_allows(self, items, other):
        """0x4a46ccc4(&vector, other) on a vector of Move pointers."""
        array = self.LISTS
        if items:
            self.uc.mem_write(array, struct.pack(f'<{len(items)}I', *items))
        end = array + 4 * len(items)
        self.uc.mem_write(self.VEC, struct.pack('<3I', array, end, end))
        before = bytes(self.uc.mem_read(REGION, REGION_SIZE))
        value = self._run(0x4a46ccc4, self.VEC, other)
        if bytes(self.uc.mem_read(REGION, REGION_SIZE)) != before:
            raise RuntimeError('0x4a46ccc4 wrote memory')
        return value

    def keys_find(self, vector):
        """0x4a46b980(vector) on a genuine Conditions vector (begin, end)."""
        heap = self.heap
        value = self._run(0x4a46b980, vector)
        self.heap = heap
        return value

    def keys_compare(self, condition, other, flag):
        """vtable +0x20 of a genuine Keys condition."""
        slot = self.read32(self.read32(condition) + 0x20)
        if slot != 0x4a45c494:
            raise RuntimeError(f'Keys vtable +0x20 is {slot:#x}')
        before = bytes(self.uc.mem_read(condition, 0x9c)) + bytes(self.uc.mem_read(other, 0x40))
        value = self._run(slot, condition, other, flag)
        if bytes(self.uc.mem_read(condition, 0x9c)) + bytes(self.uc.mem_read(other, 0x40)) != before:
            raise RuntimeError('0x4a45c494 mutated its inputs')
        return value

    # ------------------------------------------------------------ whole function
    def move_address(self, j):
        return self.MOVES + j * 0x100

    def put_moves(self, moves):
        """moves: [dict(exclusions=[j...] or raw addresses, tactics=n)]; returns addresses."""
        if len(moves) > self.MAX_MOVES:
            raise RuntimeError('too many fixture Moves')
        self.uc.mem_write(REGION, b'\x5a' * 0x40000)
        cursor = self.LISTS
        for j, m in enumerate(moves):
            move, info = self.move_address(j), self.INFOS + j * 0x200
            items = [self.move_address(x) if x < self.MAX_MOVES else x for x in m['exclusions']]
            begin = cursor
            if items:
                self.uc.mem_write(begin, struct.pack(f'<{len(items)}I', *items))
            cursor += max(4 * len(items), 4)
            self.uc.mem_write(move + 4, struct.pack('<3I', begin, begin + 4 * len(items), begin + 4 * len(items)))
            self.uc.mem_write(move + 0x94, struct.pack('<I', info))
            tactics = info + 0x180     # never dereferenced on the empty path
            self.uc.mem_write(info + 0x10, struct.pack('<2I', info + 0x1a0, info + 0x1a0))
            self.uc.mem_write(info + 0x1c, struct.pack('<2I', tactics, tactics + 4 * m.get('tactics', 0)))
        return [self.move_address(j) for j in range(len(moves))]

    def run_inner(self, moves, candidates, enemy):
        """candidates: [(move index, sign, byte8, chained, context, word10, word14)]; enemy: bool."""
        if self.inner_heap is None:
            self.inner_heap = self.heap
        self.heap = self.inner_heap
        addresses = self.put_moves(moves)
        raw = b''.join(struct.pack('<2I2BH3I', addresses[j], sign, b8, ch, 0x5a5a, ctx, w10, w14)
                       for j, sign, b8, ch, ctx, w10, w14 in candidates)
        self.uc.mem_write(self.CANDS, raw)
        self.uc.mem_write(self.VEC, struct.pack('<3I', self.CANDS, self.CANDS + len(raw), self.CANDS + len(raw)))
        self.uc.mem_write(self.MODEL, b'\x5a' * 0x800)
        self.uc.mem_write(self.MODEL + 0x634, struct.pack('<I', self.BRAIN))
        self.uc.mem_write(self.BRAIN, b'\x5a' * 0x100)
        self.uc.mem_write(self.BRAIN + 0x14, struct.pack('<I', self.BRAIN_MODEL))
        self.uc.mem_write(self.BRAIN_MODEL, b'\x5a' * 0x800)
        self.uc.mem_write(self.BRAIN_MODEL + 0x1e4, struct.pack('<I', self.ENEMY if enemy else 0))
        self.uc.mem_write(self.ENEMY, b'\x5a' * 0x800)
        self.uc.mem_write(self.ENEMY + 0x620, struct.pack('<I', 0))   # 0x4a495f6c: no parent
        self.uc.mem_write(self.MANAGER, b'\x5a' * 0x100)
        guard = bytes(self.uc.mem_read(REGION, REGION_SIZE))
        self.observed = None
        hits = dict(self.inner_hits)
        stop = None
        try:
            self._run(0x4a4872c0, self.MANAGER, self.MODEL, self.VEC)
        except Stop as s:
            stop = s.kind
        if stop is None and bytes(self.uc.mem_read(REGION, REGION_SIZE)) != guard:
            raise RuntimeError('0x4a4872c0 wrote fixture memory on the idle path')
        calls = {k: self.inner_hits[k] - hits[k] for k in self.inner_hits}
        by_record = {r: i for i, r in enumerate(raw[k * CAND:(k + 1) * CAND] for k in range(len(candidates)))}
        observed = None
        if self.observed is not None:
            observed = []
            for record in self.observed:
                if record not in by_record:
                    raise RuntimeError('work vector holds an unknown record')
                observed.append(by_record[record])
        return dict(stop=stop, observed=observed, calls=calls)
