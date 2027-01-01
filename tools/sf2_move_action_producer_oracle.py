"""Genuine 0x4a488a00 -> Trigger vt+0x18 (0x4a480d7c) -> 0x4a485ab8.

Reuses genuine model-owned preparation, Events/Conditions parsers and
matchers. Trigger constructors execute; their Events/Conditions vectors are
concrete borrowed fixture graphs, with payload Actions outside this enqueue
boundary. No getter, predicate, matcher, vector or successful reply is stubbed.
"""
import struct
from unicorn import UC_HOOK_CODE
from sf2_move_candidate_producer_oracle import OriginalMoveCandidateProducer
from sf2_move_context_manager_oracle import MANAGER

BOUNDARIES = dict(
    manager_prepare=0x4a486d88, embedded_context=0x4a495f80, prepare=0x4a4853d0,
    trigger_ctor=0x4a481004, producer=0x4a488a00, trigger_conditions=0x4a480d7c,
    queue_push=0x4a485ab8, event_matcher=0x4a488368, parent=0x4a495f64,
    player_model=0x4a496700, animation_matcher=0x4a487fcc,
    hit_matcher=0x4a48449c, interval_matcher=0x4a4843ac, mod_matcher=0x4a484604,
    operator_model=0x4a45d404, player_get=0x4a458b7c, player_restore=0x4a458b84,
    player_set=0x4a458a38, hit_type=0x4a03fc48,
)


class OriginalMoveActionProducer(OriginalMoveCandidateProducer):
    def __init__(self):
        super().__init__()
        self.action_hits = dict.fromkeys(BOUNDARIES, 0)
        for name, address in BOUNDARIES.items():
            self.uc.hook_add(UC_HOOK_CODE, self._count_action, user_data=name, begin=address, end=address)
        self.uc.hook_add(UC_HOOK_CODE, self._observe_conditions, begin=0x4a480d7c, end=0x4a480d7c)
        self.action_code = self.action_bytes()

    def _count_action(self, uc, address, size, name):
        if self.tracing or name == 'trigger_ctor':
            self.action_hits[name] += 1

    def action_bytes(self):
        return self.prod_code_bytes() + b''.join(bytes(self.uc.mem_read(a, b-a)) for a,b in (
            (0x4a488a00, 0x4a488e0c), (0x4a480d7c, 0x4a480f6c),
            (0x4a485ab8, 0x4a485b80), (0x4a481004, 0x4a4810d0)))

    def build_trigger(self, spec_ptrs, cond_record):
        tr = self.alloc_prod(bytes(0x20))
        self.call(0x4a481004, tr)
        info = self.read32(tr + 4)
        self.prod_vec(info + 4, spec_ptrs)
        if cond_record is not None:
            self.uc.mem_write(info + 0x10, bytes(self.uc.mem_read(cond_record + 8, 12)))
        if self.read32(self.read32(tr) + 0x18) != 0x4a480d7c:
            raise RuntimeError('Trigger genuine vtable changed')
        return tr

    def reset_queue(self):
        self.uc.mem_write(MANAGER + 0x70, bytes(12))

    def read_queue(self):
        begin, end = struct.unpack('<2I', self.uc.mem_read(MANAGER + 0x70, 8))
        return [struct.unpack('<2I', self.uc.mem_read(self.read32(p), 8)) for p in range(begin, end, 4)]

    def run_actions(self, model_index, model_idx, trigger_ptrs, event_addr):
        if self.action_bytes() != self.action_code:
            raise RuntimeError('Actions producer code modified')
        vec = self.alloc_prod(bytes(12))
        self.prod_vec(vec, trigger_ptrs)
        self.cond_observations = []
        self.guard_reached = False
        try:
            self._run(0x4a488a00, MANAGER, event_addr, self.obj(model_idx), vec, model_index)
        except RuntimeError:
            if not self.guard_reached:
                raise
        return self.guard_reached
