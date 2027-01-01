"""Genuine ARM oracle for 0x4a46a62c: the Conditions of a Move evaluated for
a ModelObject.

Unchanged original code from the entry of 0x4a46a62c to its return, no
callee stubs:

  0x4a458b7c / 0x4a458b84  Player getter / restore (+0x10)
  vtable +0x18 0x4a458b38 -> 0x4a496700  Player -> ModelObject (1 itself,
              2 +0x1e4, 3 +0x620, 4 last of +0x274..+0x278, else log + 0)
  0x4a495f80  ModelConditions = model + 0x2a4; link ctx+0x7c / event+4
  vtable +0x1c 0x4a458a38  Player := 1
  vtable +0xc 0x4a458a88 -> vtable +8 (the predicates of the earlier
              Move-Condition oracles) on the resolved model's context
  Operator: __dynamic_cast 0x4a791850, 0x4a45d404 -> 0x4a45d328 on the
              CALLER model's context, then Not

Fixtures: up to four ModelObjects (+0x1e4 enemy, +0x620 parent, child
vector +0x274..+0x278) whose embedded ModelConditions at +0x2a4 are written
by the typed context writers of the earlier oracles (each model with its own
string, mod, KeyInfo and name areas), and a 0x20-byte event object.
Conditions are the genuine parser's objects; their bytes must be unchanged
after every call (Player restored).
"""
import struct

from unicorn import UC_HOOK_CODE

import sf2_move_conditions_oracle as MCO
import sf2_move_conditions_name_oracle as MNO
import sf2_move_transition_oracle as MTO
from sf2_move_conditions_numeric_oracle import OriginalMoveConditionsNumeric

MTO.DIAGNOSTIC_RETURNS.setdefault(0x4a496730, 'player_unknown')
MODEL_BOUNDARIES = {
    'model_conditions': 0x4a46a62c, 'player_get': 0x4a458b7c, 'player_restore': 0x4a458b84,
    'player_model': 0x4a458b38, 'model_by_player': 0x4a496700, 'model_conditions_ctx': 0x4a495f80,
    'player_set': 0x4a458a38, 'model_predicate': 0x4a458a88, 'operator_model': 0x4a45d404,
    'operator_children': 0x4a45d328, 'dynamic_cast': 0x4a791850,
}
MODELS, MODEL_STRIDE = 0x31000000, 0x10000
EVENT = 0x31100000
SLOTS = ('self', 'enemy', 'parent', 'child')


class OriginalMoveModelConditions(OriginalMoveConditionsNumeric):
    def __init__(self):
        super().__init__()
        self.uc.mem_map(MODELS, 0x200000)
        self.model_hits = dict.fromkeys(MODEL_BOUNDARIES, 0)
        for name, address in MODEL_BOUNDARIES.items():
            self.uc.hook_add(UC_HOOK_CODE, self._count_model, user_data=name, begin=address, end=address)
        self.model_code = self._model_code()

    def _model_code(self):
        ranges = ((0x4a46a62c, 0x4a46a76c), (0x4a496700, 0x4a496760), (0x4a45d328, 0x4a45d424),
                  (0x4a458a88, 0x4a458ab0), (0x4a458a34, 0x4a458a40), (0x4a458b38, 0x4a458b44),
                  (0x4a458b7c, 0x4a458b8c), (0x4a495f80, 0x4a495f88))
        return b''.join(bytes(self.uc.mem_read(lo, hi - lo)) for lo, hi in ranges)

    def _count_model(self, uc, address, size, name):
        if self.tracing:
            self.model_hits[name] += 1

    @staticmethod
    def model_address(k):
        return MODELS + k * MODEL_STRIDE

    def put_models(self, contexts, links):
        """contexts: {slot: ctx}; links: {slot: [slots]} for enemy/parent/child of 'self' (and 'enemy')."""
        saved = (MCO.MODS, MCO.KEYINFO, MCO.KEYDATA, MNO.NAME_DATA)
        try:
            for k, slot in enumerate(SLOTS):
                base = self.model_address(k)
                self.uc.mem_write(base, b'\x5a' * 0x1000)
                if slot not in contexts:
                    continue
                self.CTX, self.CTX_DATA = base + 0x2a4, base + 0x2000
                MCO.MODS, MCO.KEYINFO, MCO.KEYDATA = base + 0xa000, base + 0xc000, base + 0xc100
                MNO.NAME_DATA = base + 0xd000
                self.put_context(contexts[slot])
        finally:
            MCO.MODS, MCO.KEYINFO, MCO.KEYDATA, MNO.NAME_DATA = saved
            del self.CTX, self.CTX_DATA
        for k, slot in enumerate(SLOTS):
            base = self.model_address(k)
            rel = links.get(slot, {})
            address = lambda s: self.model_address(SLOTS.index(s)) if s else 0
            self.uc.mem_write(base + 0x1e4, struct.pack('<I', address(rel.get('enemy'))))
            self.uc.mem_write(base + 0x620, struct.pack('<I', address(rel.get('parent'))))
            children = rel.get('children', [])
            array = base + 0xe000
            if children:
                self.uc.mem_write(array, struct.pack(f'<{len(children)}I', *[address(c) for c in children]))
            self.uc.mem_write(base + 0x274, struct.pack('<3I', array, array + 4 * len(children),
                                                        array + 4 * len(children)))
        self.uc.mem_write(EVENT, b'\x5a' * 0x20)

    def eval_model(self, vector, conditions, event):
        """0x4a46a62c(move, model 'self', vector, event or 0) on a genuine Conditions vector (begin, end)."""
        begin, end = self.read32(vector), self.read32(vector + 4)
        objects = [(p, bytes(self.uc.mem_read(p, 0x28))) for p in self._all(conditions)]
        before = [bytes(self.uc.mem_read(self.model_address(k), MODEL_STRIDE)) for k in range(len(SLOTS))]
        value = self._run(0x4a46a62c, 0x5a5a5a58, self.model_address(0), vector, EVENT if event else 0)
        for p, raw in objects:
            if bytes(self.uc.mem_read(p, 0x28)) != raw:
                raise RuntimeError('0x4a46a62c left a condition modified')
        if (self.read32(vector), self.read32(vector + 4)) != (begin, end):
            raise RuntimeError('0x4a46a62c modified the Conditions vector')
        links = {}
        for k, slot in enumerate(SLOTS):
            after = bytes(self.uc.mem_read(self.model_address(k), MODEL_STRIDE))
            lo, hi = 0x2a4 + 0x7c, 0x2a4 + 0x80
            if after[:lo] + after[hi:] != before[k][:lo] + before[k][hi:]:
                raise RuntimeError(f'0x4a46a62c wrote model {slot} outside ModelConditions +0x7c')
            links[slot] = struct.unpack_from('<I', after, 0x2a4 + 0x7c)[0]
        back = self.read32(EVENT + 4)
        event_model = None
        for k, slot in enumerate(SLOTS):
            if back == self.model_address(k) + 0x2a4:
                event_model = slot
        if bytes(self.uc.mem_read(EVENT, 4)) + bytes(self.uc.mem_read(EVENT + 8, 0x18)) != b'\x5a' * 0x1c:
            raise RuntimeError('0x4a46a62c wrote the event outside +4')
        if not event and back != 0x5a5a5a5a:
            raise RuntimeError('event written without an event')
        return dict(value=value, predicates=self.counts['predicates'],
                    diagnostics=self.diagnostics.count('animation_wrong_type'),
                    player_logs=self.diagnostics.count('player_unknown'), links=links, event_model=event_model)

    def _all(self, conditions):
        for c in conditions:
            yield c['address']
            yield from self._all(c['children'])
