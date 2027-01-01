"""Genuine ARM oracle for no-enemy Move candidate producer 0x4a4884f0.

Builds on OriginalMoveContextManager (0x4a486d88 -> 0x4a486b88 -> 0x4a495f80
-> 0x4a4853d0 with Fight=NULL and active-Fight PerkManager). Events and
Conditions are parsed by the genuine 0x4a47a2ac and 0x4a47a7e0/0x4a465374
parsers; Attack/IntervalAnimation objects for Hit/Strike use genuine
constructors 0x4a47042c / 0x4a47005c.

No getter, matcher, predicate, copy or vector operation is stubbed or given
injected answers. Missing Hit Attack parts stop at the unverified static
guard 0x4a470930. Model objects, Move structs and dispatched events are
concrete typed fixtures; full ModelObject/Move lifecycle and Enemy paths
(0x4a46b334 / 0x4a488984 enemy health) remain open.
"""
import struct
from unicorn import UC_HOOK_CODE
from unicorn.arm_const import UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3

import sf2_move_transition_oracle as MTO
import sf2_move_conditions_oracle as MCO
import sf2_move_conditions_name_oracle as MNO
import sf2_move_conditions_round_oracle as MRO
import sf2_move_conditions_numeric_oracle as MNU
from sf2_move_context_manager_oracle import OriginalMoveContextManager, BOUNDARIES as MANAGER_BOUNDARIES, MANAGER

MTO.DIAGNOSTIC_RETURNS.setdefault(0x4a496730, 'player_unknown')

PRODUCER = 0x37000000
PRODUCER_SIZE = 0x80000
ATTACK = PRODUCER + 0x100
BASE_INTERVAL = PRODUCER + 0x300
EVENT_OBJ = PRODUCER + 0x500
CAND_OUTER = PRODUCER + 0x600
CAND_VECS = PRODUCER + 0x700
PROD_ARENA = PRODUCER + 0x1000

BOUNDARIES = dict(
    MANAGER_BOUNDARIES,
    producer=0x4a4884f0,
    candidate_push=0x4a485f74,
    move_names_getter=0x4a46b32c,
    move_names_copy=0x4a410f08,
    event_matcher=0x4a488368,
    anim_matcher=0x4a487fcc,
    hit_matcher=0x4a48449c,
    interval_matcher=0x4a4843ac,
    mod_expires_matcher=0x4a484604,
    model_conditions=0x4a46a62c,
    model_by_player=0x4a496700,
    parent_getter=0x4a495f64,
    enemy_getter=0x4a495b08,
    chained_attr_8e=0x4a495aa4,
    hit_type_assign=0x4a03fc48,
    hit_type_append=0x4a005194,
    dynamic_cast=0x4a791850,
    attack_ctor=0x4a47042c,
    interval_ctor=0x4a47005c,
    model_frame=0x4a494bc0,
    attack_part=0x4a4708b0,
    operator_model=0x4a45d404,
)


class OriginalMoveCandidateProducer(OriginalMoveContextManager):
    def __init__(self):
        super().__init__()
        self.uc.mem_map(PRODUCER, PRODUCER_SIZE)
        self.prod_hits = dict.fromkeys(BOUNDARIES, 0)
        self.cond_observations = []
        self.guard_reached = False
        for name, address in BOUNDARIES.items():
            self.uc.hook_add(UC_HOOK_CODE, self._prod_count, user_data=name, begin=address, end=address)
        self.uc.hook_add(UC_HOOK_CODE, self._observe_conditions, begin=0x4a46a62c, end=0x4a46a62c)
        self.uc.hook_add(UC_HOOK_CODE, self._stop_guard, begin=0x4a470930, end=0x4a470930)
        # Construct genuine Attack and IntervalAnimation(4) instances once.
        self.uc.mem_write(ATTACK, bytes(0x200))
        self.uc.mem_write(BASE_INTERVAL, bytes(0x200))
        self.call(0x4a47042c, ATTACK)
        self.call(0x4a47005c, BASE_INTERVAL, 4)
        self.prod_code = self.prod_code_bytes()
        self.prod_cursor = PROD_ARENA

    def prod_code_bytes(self):
        ranges = (
            (0x4a4884f0, 0x4a488a00),
            (0x4a485f74, 0x4a486040),
            (0x4a46a62c, 0x4a46a76c),
            (0x4a488368, 0x4a4884f0),
            (0x4a48449c, 0x4a484604),
            (0x4a484604, 0x4a484660),
        )
        return self.caller_bytes() + b''.join(bytes(self.uc.mem_read(lo, hi - lo)) for lo, hi in ranges)

    def _prod_count(self, uc, address, size, name):
        if self.tracing or name in ('manager_ctor', 'attack_ctor', 'interval_ctor'):
            self.prod_hits[name] += 1

    def _observe_conditions(self, uc, address, size, _):
        if self.tracing:
            move = uc.reg_read(UC_ARM_REG_R0)
            model = uc.reg_read(UC_ARM_REG_R1)
            spec = uc.reg_read(UC_ARM_REG_R3)
            ctx = model + 0x2a4
            keys_check = self.uc.mem_read(ctx + 0xa8, 1)[0]
            type_name = self.cpp_string(self.read32(spec + 0x1c), self.read32(spec + 0x20))
            direction = struct.unpack('<i', self.uc.mem_read(ctx + 0x84, 4))[0]
            word_88 = self.read32(ctx + 0x88)
            self.cond_observations.append({
                'move': move,
                'model': model,
                'spec': spec,
                'keys_check': keys_check,
                'spec_type_name': type_name,
                'direction': direction,
                'word_88': word_88,
            })

    def _stop_guard(self, uc, address, size, _):
        self.guard_reached = True
        uc.emu_stop()

    def alloc_prod(self, data):
        p = self.prod_cursor
        self.prod_cursor = (p + max(4, len(data)) + 3) & ~3
        if self.prod_cursor > PRODUCER + PRODUCER_SIZE:
            raise RuntimeError('producer arena exhausted')
        self.uc.mem_write(p, bytes(data))
        return p

    def prod_string(self, text):
        p = self.alloc_prod(text + b'\0')
        return struct.pack('<3I', p, p + len(text), p + len(text) + 1)

    def prod_vec(self, address, words):
        raw = struct.pack('<' + 'I' * len(words), *words) if words else b''
        p = self.alloc_prod(raw) if raw else 0
        self.uc.mem_write(address, struct.pack('<3I', p, p + len(raw), p + len(raw)))
        return p

    def reset_producer_arena(self, model_count):
        self.prod_cursor = PROD_ARENA
        self.uc.mem_write(CAND_VECS, bytes(12 * max(4, model_count)))
        self.uc.mem_write(CAND_OUTER, struct.pack('<3I', CAND_VECS, CAND_VECS + 12 * model_count, CAND_VECS + 12 * model_count))

    def build_move(self, spec_ptrs, cond_record_ptr, names, word_5c, word_80):
        info = self.alloc_prod(bytes(0x90))
        self.prod_vec(info + 4, spec_ptrs)
        if cond_record_ptr is not None:
            # Copy the genuine Conditions vector (begin, end, cap) from parsed Transition record +8
            cvec = bytes(self.uc.mem_read(cond_record_ptr + 8, 12))
            self.uc.mem_write(info + 0x10, cvec)
        self.put32(info + 0x80, word_80)
        move = self.alloc_prod(bytes(0xc0))
        self.put32(move + 0x5c, word_5c)
        self.put32(move + 0x94, info)
        raw_names = b''.join(self.prod_string(t) for t in names)
        p_names = self.alloc_prod(raw_names) if raw_names else 0
        self.uc.mem_write(move + 0xa8, struct.pack('<3I', p_names, p_names + len(raw_names), p_names + len(raw_names)))
        return move

    def set_model_hit_flags(self, idx, critical, shock, block, attr_8e=0, attr_109=0):
        obj = self.obj(idx)
        attr = obj + 0x1000
        self.uc.mem_write(obj + 0x215, bytes([critical & 0xff, shock & 0xff]))
        self.uc.mem_write(obj + 0x1c2, bytes([block & 0xff]))
        self.uc.mem_write(attr + 0x8e, bytes([attr_8e & 0xff]))
        self.uc.mem_write(attr + 0x109, bytes([attr_109 & 0xff]))

    def set_model_hit_target_anim(self, idx, physics_active, physics_frame, anim_move, anim_start, anim_counter):
        obj = self.obj(idx)
        phys = obj + 0x3000
        anim = obj + 0x2000
        self.uc.mem_write(phys + 0x24, bytes([physics_active & 0xff]))
        self.put32(phys + 0x34, physics_frame & 0xffffffff)
        self.put32(anim + 0x20, anim_move & 0xffffffff)
        self.put32(anim + 0x60, anim_start & 0xffffffff)
        self.put32(anim + 0x6c, anim_counter & 0xffffffff)

    def build_event(self, ev_type, source_idx, target_idx, chained=0, stage=0,
                    interval=None, hit=None, expired_name=None):
        src = self.obj(source_idx) if source_idx is not None else 0
        dst = self.obj(target_idx) if target_idx is not None else 0
        payload = 0
        if ev_type == 1:
            payload = stage & 0xffffffff
        elif ev_type in (11, 12) and interval is not None:
            name_bytes, itype = interval
            iv = self.alloc_prod(bytes(32))
            self.uc.mem_write(iv + 0xc, self.prod_string(name_bytes))
            self.put32(iv + 0x18, itype)
            payload = iv
        elif ev_type in (6, 7) and hit is not None:
            ck = hit['class_kind']
            if ck == 1:
                payload = BASE_INTERVAL
            elif ck == 2:
                parts = []
                for pname, first, last in hit['parts']:
                    p = self.alloc_prod(bytes(0x20))
                    self.uc.mem_write(p, self.prod_string(pname) + struct.pack('<2i', first, last))
                    parts.append(p)
                self.prod_vec(ATTACK + 0x6c, parts)
                payload = ATTACK
        elif ev_type == 15 and expired_name is not None:
            s = self.alloc_prod(self.prod_string(expired_name))
            payload = s
        self.uc.mem_write(EVENT_OBJ, struct.pack('<3IB3xI', src, dst, payload, chained & 0xff, ev_type))
        return EVENT_OBJ

    def read_candidates(self, model_index):
        vec_addr = CAND_VECS + model_index * 12
        begin, end = struct.unpack('<2I', self.uc.mem_read(vec_addr, 8))
        if end < begin or (end - begin) % 0x18 != 0:
            raise RuntimeError('corrupt candidate vector')
        out = []
        for p in range(begin, end, 0x18):
            mv, sign, b8, chained, ctx_idx, ev_type, spec_ptr = struct.unpack('<IiBB2xIII', self.uc.mem_read(p, 0x18))
            out.append({
                'move': mv,
                'sign': sign,
                'byte_8': b8,
                'chained': chained,
                'context': ctx_idx,
                'word_10': ev_type,
                'word_14': spec_ptr,
            })
        return out

    def read_condition(self, pointer):
        vt = self.read32(pointer)
        if vt in (MNU.VT_HEALTH, MNU.VT_PHYSICS_FRAME):
            raw = bytes(self.uc.mem_read(pointer, 0x1c))
            out = dict(kind=self.read32(pointer + 8), negate=raw[0xc], player=self.read32(pointer + 0x10), type=0,
                       name=b'', has_name=0, no_animation=0, physics=0, children=[], address=pointer)
            out['min_bits'], out['max_bits'] = struct.unpack_from('<2I', raw, 0x14)
            return out
        if vt in (MRO.VT_ROUND_RESULT, MRO.VT_BULLETS):
            raw = bytes(self.uc.mem_read(pointer, 0x20))
            out = dict(kind=self.read32(pointer + 8), negate=raw[0xc], player=self.read32(pointer + 0x10),
                       type=self.read32(pointer + 0x14), name=b'', has_name=0, no_animation=0, physics=0, children=[],
                       address=pointer)
            if vt == MRO.VT_ROUND_RESULT:
                out['round_type'] = self.read32(pointer + 0x18)
            else:
                out['range_min'], out['range_max'] = struct.unpack_from('<2i', raw, 0x18)
            return out
        if vt in (MNO.VT_NAME, MNO.VT_PLAYER):
            raw = bytes(self.uc.mem_read(pointer, 0x20))
            out = dict(kind=self.read32(pointer + 8), negate=raw[0xc], player=self.read32(pointer + 0x10), type=0,
                       name=b'', has_name=0, no_animation=0, physics=0, children=[], address=pointer)
            if vt == MNO.VT_NAME:
                out['name'] = self.cpp_string(self.read32(pointer + 0x14), self.read32(pointer + 0x18))
            else:
                out['type'] = raw[0x14]
            return out
        if vt == MCO.VT_KEYS:
            raw = bytes(self.uc.mem_read(pointer, 0x14))
            return dict(kind=self.read32(pointer + 8), negate=raw[0xc], player=self.read32(pointer + 0x10), type=0,
                        name=b'', has_name=0, no_animation=0, physics=0, children=[],
                        keys=[self.read_info(pointer + 0x14), self.read_info(pointer + 0x58)], address=pointer)
        if vt in MCO.SUPPORTED_VT:
            return super().read_condition(pointer)
        return dict(kind=self.read32(pointer + 8), unsupported=True, vtable=vt,
                    negate=0, player=1, type=0, name=b'', has_name=0, no_animation=0, physics=0,
                    children=[], address=pointer)

    def run_producer(self, model_index, model_idx, move_ptrs, event_addr):
        if self.prod_code_bytes() != self.prod_code:
            raise RuntimeError('producer code modified')
        moves_vec = self.alloc_prod(bytes(12))
        self.prod_vec(moves_vec, move_ptrs)
        self.cond_observations = []
        self.guard_reached = False
        try:
            self._run(0x4a4884f0, MANAGER, event_addr, self.obj(model_idx), moves_vec, model_index, CAND_OUTER)
        except RuntimeError:
            if not self.guard_reached:
                raise
        return self.guard_reached
