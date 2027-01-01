"""Genuine ARM oracle for no-enemy outer event dispatch 0x4a489afc.

Executes unchanged ARM:
  0x4a486d88 (model-owned context preparation, Fight=NULL and active Fight) ->
  0x4a489afc (clear/resize out_candidates via 0x4a489058, events outer /
              models inner, clear model+0x228/+0x22c,
              Move bucket getter 0x4a495c5c -> Move producer 0x4a4884f0,
              Trigger bucket getter 0x4a495d7c -> Actions producer 0x4a488a00).

No getter, matcher, predicate, bucket switch, vector op or successful reply
is stubbed. Pre-indexed buckets and Trigger/Move/model fixtures are explicit
input boundaries; upstream registration/Locks and Action execution remain open.
"""
import struct
from unicorn import UC_HOOK_CODE
from unicorn.arm_const import UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3
from sf2_move_action_producer_oracle import OriginalMoveActionProducer
from sf2_move_context_manager_oracle import MANAGER

BUCKET_OFFSETS = {
    1: 0x0c, 2: 0x18, 3: 0x24,
    9: 0x30, 10: 0x3c, 11: 0x48, 12: 0x54,
    6: 0x60, 7: 0x6c,
    13: 0x78, 14: 0x84, 15: 0x90,
}

BOUNDARIES = dict(
    outer_dispatch=0x4a489afc,
    candidates_fill_insert=0x4a489058,
    move_bucket_getter=0x4a495c5c,
    trigger_bucket_getter=0x4a495d7c,
    manager_prepare=0x4a486d88,
    embedded_context=0x4a495f80,
    prepare=0x4a4853d0,
    move_producer=0x4a4884f0,
    candidate_push=0x4a485f74,
    move_names_getter=0x4a46b32c,
    move_names_copy=0x4a410f08,
    move_conditions=0x4a46a62c,
    action_producer=0x4a488a00,
    trigger_ctor=0x4a481004,
    trigger_conditions=0x4a480d7c,
    queue_push=0x4a485ab8,
    event_matcher=0x4a488368,
    anim_matcher=0x4a487fcc,
    hit_matcher=0x4a48449c,
    interval_matcher=0x4a4843ac,
    mod_expires_matcher=0x4a484604,
    parent_getter=0x4a495f64,
    player_model=0x4a496700,
    operator_model=0x4a45d404,
    hit_type_assign=0x4a03fc48,
)


def bucket_offset(event_type):
    return BUCKET_OFFSETS.get(event_type & 0xffffffff, 0x00)


class OriginalMoveEventDispatch(OriginalMoveActionProducer):
    def __init__(self):
        super().__init__()
        self.dispatch_hits = dict.fromkeys(BOUNDARIES, 0)
        self.dispatch_trace = []
        for name, address in BOUNDARIES.items():
            self.uc.hook_add(UC_HOOK_CODE, self._count_dispatch, user_data=name, begin=address, end=address)
        self.uc.hook_add(UC_HOOK_CODE, self._trace_branch, user_data='move', begin=0x4a4884f0, end=0x4a4884f0)
        self.uc.hook_add(UC_HOOK_CODE, self._trace_branch, user_data='action', begin=0x4a488a00, end=0x4a488a00)
        self.dispatch_code = self.dispatch_bytes()

    def _count_dispatch(self, uc, address, size, name):
        if self.tracing or name == 'trigger_ctor':
            self.dispatch_hits[name] += 1

    def _trace_branch(self, uc, address, size, kind):
        if not self.tracing:
            return
        ev = uc.reg_read(UC_ARM_REG_R1)
        model = uc.reg_read(UC_ARM_REG_R2)
        bucket = uc.reg_read(UC_ARM_REG_R3)
        w228 = self.read32(model + 0x228)
        w22c = self.read32(model + 0x22c)
        ev_type = self.read32(ev + 0x10)
        self.dispatch_trace.append((kind, ev, ev_type, model, bucket, w228, w22c))

    def dispatch_bytes(self):
        return self.action_bytes() + b''.join(bytes(self.uc.mem_read(a, b - a)) for a, b in (
            (0x4a489afc, 0x4a489d18),
            (0x4a495c5c, 0x4a495d08),
            (0x4a495d7c, 0x4a495e28),
        ))

    def clear_model_buckets(self, model_idx):
        m = self.obj(model_idx)
        self.uc.mem_write(m + 0x08, bytes(13 * 12))
        self.uc.mem_write(m + 0xb0, bytes(13 * 12))

    def set_model_move_bucket(self, model_idx, event_type, move_ptrs):
        off = bucket_offset(event_type)
        self.prod_vec(self.obj(model_idx) + 0x08 + off, move_ptrs)

    def set_model_trigger_bucket(self, model_idx, event_type, trigger_ptrs):
        off = bucket_offset(event_type)
        self.prod_vec(self.obj(model_idx) + 0xb0 + off, trigger_ptrs)

    def build_event_alloc(self, ev_type, source_idx, target_idx, chained=0, stage=0,
                          interval=None, hit=None, expired_name=None):
        """Allocate a distinct Event object in producer arena so multiple events coexist."""
        ev = self.alloc_prod(bytes(0x20))
        self.put32(ev + 0x00, 0 if source_idx is None else self.obj(source_idx))
        self.put32(ev + 0x04, 0 if target_idx is None else self.obj(target_idx))
        self.uc.mem_write(ev + 0x0c, bytes([chained & 0xff]))
        self.put32(ev + 0x10, ev_type & 0xffffffff)
        if ev_type == 1:
            self.put32(ev + 0x08, stage & 0xffffffff)
        elif ev_type in (11, 12) and interval is not None:
            name, itype = interval
            iv = self.alloc_prod(bytes(0x20))
            self.uc.mem_write(iv + 0x0c, self.prod_string(name))
            self.put32(iv + 0x18, itype & 0xffffffff)
            self.put32(ev + 0x08, iv)
        elif ev_type in (6, 7) and hit is not None:
            if hit['class_kind'] == 2:
                atk = self.alloc_prod(bytes(0x200))
                self.call(0x4a47042c, atk)
                part_ptrs = []
                for pname, start_f, end_f in hit['parts']:
                    part = self.alloc_prod(bytes(0x20))
                    self.uc.mem_write(part, self.prod_string(pname) + struct.pack('<2i', start_f, end_f))
                    part_ptrs.append(part)
                self.prod_vec(atk + 0x6c, part_ptrs)
                self.put32(ev + 0x08, atk)
            elif hit['class_kind'] == 1:
                iv = self.alloc_prod(bytes(0x200))
                self.call(0x4a47005c, iv, 4)
                self.put32(ev + 0x08, iv)
            else:
                self.put32(ev + 0x08, 0)
        elif ev_type == 15 and expired_name is not None:
            s = self.alloc_prod(self.prod_string(expired_name))
            self.put32(ev + 0x08, s)
        return ev

    def reset_candidates_table(self):
        self.uc.mem_write(MANAGER + 0x58, bytes(12))

    def read_candidates_table(self):
        begin, end = struct.unpack('<2I', self.uc.mem_read(MANAGER + 0x58, 8))
        out = []
        for slot in range(begin, end, 12):
            cb, ce = struct.unpack('<2I', self.uc.mem_read(slot, 8))
            items = []
            for p in range(cb, ce, 0x18):
                mv, sign, b8, ch, r0, r1, cidx, w10, w14 = struct.unpack(
                    '<IiBBBBIII', self.uc.mem_read(p, 0x18))
                items.append((mv, sign, b8, ch, cidx, w10, w14))
            out.append(items)
        return out

    def run_dispatch(self, event_addrs):
        if self.dispatch_bytes() != self.dispatch_code:
            raise RuntimeError('Event dispatch code modified')
        self.prod_vec(MANAGER + 0x08, event_addrs)
        self.cond_observations = []
        self.dispatch_trace = []
        self.guard_reached = False
        try:
            self._run(0x4a489afc, MANAGER, MANAGER + 0x24, MANAGER + 0x58)
        except RuntimeError:
            if not self.guard_reached:
                raise
        return self.guard_reached
