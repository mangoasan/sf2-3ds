"""Genuine ARM oracle for the no-enemy MoveManager update 0x4a489fa0.

The original runs from the entry of 0x4a489fa0 to its return: 0x4a486d88,
0x4a489d18, dispatch 0x4a489afc, event Actions 0x4a44f244 through the real
observer 0x4a202560/0x4a202330 and the real model listener 0x4a49446c, pool
release, Trigger delivery 0x4a497304, selection 0x4a487ac0 (with 0x4a4872c0),
pending rotation 0x4a484ef0 and the counter. Events are posted by the real
0x4a4863b8 on a manager built by the real constructor 0x4a485ec4; Actions are
built by the real factory 0x4a4582ac from source XML; observers by the real
0x4a2024c4/0x4a2025c4.

Fixtures: model memory, pre-indexed buckets, Move/MoveInfo/Trigger shells
around genuinely parsed Events/Conditions/Transitions/Actions, the brain word
+0x634, and the bodies of the final model listeners (channels 5/7/8/9/14/
15/17), which only record. A listener may tail-call the genuine 0x4a4863b8
to post an event reentrantly. operator new/delete are the inherited bounded
allocator adapter (0x4a78ac98 only records the freed queue record). No predicate, getter, matcher, draw or Action
body is replaced.
"""
import copy
import struct
import xml.etree.ElementTree as ET

from unicorn import UC_HOOK_CODE
from unicorn.arm_const import UC_ARM_REG_LR, UC_ARM_REG_PC, UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, \
    UC_ARM_REG_R3, UC_ARM_REG_R4

import sf2_move_transition_oracle as MTO
from sf2_move_event_dispatch_oracle import OriginalMoveEventDispatch, BOUNDARIES as DISPATCH_BOUNDARIES
from sf2_move_context_manager_oracle import MANAGER
from sf2_move_candidate_producer_oracle import PRODUCER

MTO.DIAGNOSTIC_RETURNS.setdefault(0x4a4965a4, 'delete_player')

RNG_STATE = 0x4a8faea0
MODEL_VTABLE = 0x4a8d1680
CHANNELS = (5, 7, 8, 9, 14, 15, 17)
LISTENERS = PRODUCER + 0xa00       # + 4 * channel: final listener bodies
MEMBER = PRODUCER + 0x880
PAYLOAD = PRODUCER + 0x8a0
REENTRANT_PAYLOAD = PRODUCER + 0x8c0

# Action bodies that must never run inside an accepted update.
REFUSED_BODIES = {
    0x4a4970fc: 'AddBullets', 0x4a49a410: 'CreatePlayer', 0x4a49661c: 'RandomSound', 0x4a4987c4: 'SetCooldown',
    0x4a4965b0: 'Sound', 0x4a496604: 'StopSound',
}

BOUNDARIES = dict(
    DISPATCH_BOUNDARIES,
    manager_ctor=0x4a485ec4, update=0x4a489fa0, update_body=0x4a489d18, event_post=0x4a4863b8,
    pool_get=0x4a485d74, event_ctor=0x4a44c0a8, animation_getter=0x4a495ae8, event_actions=0x4a44f244,
    action_event_match=0x4a452668, observer_ctor=0x4a2024c4, observer_register=0x4a2025c4,
    observer_notify=0x4a202560, observer_invoke=0x4a202330, model_action_listener=0x4a49446c,
    trigger_delivery=0x4a497304, action_factory=0x4a4582ac, delete_apply=0x4a4964bc, effect_apply=0x4a496658,
    stop_effect_apply=0x4a496684, stop_follow_effect_apply=0x4a4966b0, try_on_end_apply=0x4a4966dc,
    shake_screen_apply=0x4a4966e8, zoom_effect_apply=0x4a4966f4, action_link=0x4a4526a8, tracker_fold=0x4a49fd08,
    current_move_getter=0x4a44efd8, debug_flags=0x4a6b0eac, outer_selector=0x4a487ac0, random_scaled=0x4a20ef80,
    inner_selector=0x4a4872c0, exclusion=0x4a46ccc4, inner_choose=0x4a485b80, brain_choose=0x4a442298,
    transition_select=0x4a483b00, deferred_setter=0x4a494ab8, node_shift=0x4a44f3e0, physical_setter=0x4a494b54,
    pending_assign=0x4a484ef0,
)
SETUP = ('manager_ctor', 'observer_ctor', 'observer_register', 'action_factory', 'trigger_ctor', 'event_post',
         'pool_get', 'event_ctor')


class RefusedBody(Exception):
    pass


class OriginalMoveManagerUpdate(OriginalMoveEventDispatch):
    def __init__(self):
        super().__init__()
        self.update_hits = dict.fromkeys(BOUNDARIES, 0)
        self.updating = False
        self.reset_trace()
        hook = lambda handler, address, data=None: self.uc.hook_add(UC_HOOK_CODE, handler, user_data=data,
                                                                    begin=address, end=address)
        for name, address in BOUNDARIES.items():
            hook(self._count_update, address, name)
        for channel in CHANNELS:
            hook(self._listener, LISTENERS + 4 * channel, channel)
        for address, name in REFUSED_BODIES.items():
            hook(self._refused, address, name)
        hook(self._delete, 0x4a78ac98)
        hook(self._on_phase, 0x4a44f244, 'event_actions')
        hook(self._on_phase, 0x4a497304, 'trigger')
        hook(self._on_phase, 0x4a489afc, 'dispatch')
        hook(self._on_phase, 0x4a487ac0, 'select')
        hook(self._on_phase, 0x4a484ef0, 'rotate')
        hook(self._on_top, 0x4a487cf4)
        hook(self._on_random, 0x4a487cf8)
        hook(self._on_chosen, 0x4a487d1c)
        hook(self._on_inner, 0x4a4872c0)
        hook(self._on_inner_choose, 0x4a485b80)
        hook(self._on_transition, 0x4a483b00)
        hook(self._on_physical, 0x4a494b54)
        hook(self._on_debug, 0x4a483b90)
        hook(self._on_debug, 0x4a483c54)
        if self.uc.mem_read(0x4a90cc68, 8) != bytes(8):
            raise RuntimeError('debug gates are not the shipped bss zeros')
        self.update_code = self.update_bytes()

    def update_bytes(self):
        return self.dispatch_bytes() + b''.join(bytes(self.uc.mem_read(a, b - a)) for a, b in (
            (0x4a489d18, 0x4a489fb4), (0x4a4863b8, 0x4a486570), (0x4a485d74, 0x4a485ec4),
            (0x4a44f244, 0x4a44f3e0), (0x4a452640, 0x4a4526b0), (0x4a49446c, 0x4a4944b0),
            (0x4a497304, 0x4a497348), (0x4a4964bc, 0x4a4965ac), (0x4a496658, 0x4a496700),
            (0x4a49fd08, 0x4a49ff44), (0x4a202330, 0x4a2023cc), (0x4a202560, 0x4a2025b8),
            (0x4a487ac0, 0x4a487f98), (0x4a4872c0, 0x4a487ac0), (0x4a485b80, 0x4a485c20),
            (0x4a442298, 0x4a4422c0), (0x4a46ccc4, 0x4a46cd04), (0x4a20ef80, 0x4a20f008),
            (0x4a484ef0, 0x4a485080)))

    # ------------------------------------------------------------ hooks
    def reset_trace(self):
        self.notes = []
        self.phases = []
        self.picks = []
        self.deleted = []
        self.reentrant = {}

    def _count_update(self, uc, address, size, name):
        if self.updating or name in SETUP:
            self.update_hits[name] += 1

    def _delete(self, uc, address, size, _):
        # operator delete, the pair of the inherited bounded operator new.
        self.deleted.append(uc.reg_read(UC_ARM_REG_R0))
        uc.reg_write(UC_ARM_REG_PC, uc.reg_read(UC_ARM_REG_LR))

    def _refused(self, uc, address, size, name):
        raise RefusedBody(name)

    def _on_debug(self, uc, address, size, _):
        raise RuntimeError(f'debug log reached {address:#x}')

    def _on_phase(self, uc, address, size, name):
        if self.updating:
            self.phases.append((name, uc.reg_read(UC_ARM_REG_R0), uc.reg_read(UC_ARM_REG_R1)))

    def _listener(self, uc, address, size, channel):
        model, payload = uc.reg_read(UC_ARM_REG_R0), uc.reg_read(UC_ARM_REG_R1)
        self.notes.append((channel, model, payload))
        self.phases.append(('note', channel, model))
        action = self.reentrant.get(channel)
        if action == 'drop_child':
            begin, end = struct.unpack('<2I', uc.mem_read(model + 0x274, 8))
            if end > begin:
                self.put32(model + 0x278, end - 4)
        elif action is not None:
            code, data = action
            uc.mem_write(REENTRANT_PAYLOAD, struct.pack('<3I', model, 0, data))
            for register, value in ((UC_ARM_REG_R0, MANAGER), (UC_ARM_REG_R1, code),
                                    (UC_ARM_REG_R2, REENTRANT_PAYLOAD), (UC_ARM_REG_R3, 0)):
                uc.reg_write(register, value)
            uc.reg_write(UC_ARM_REG_PC, 0x4a4863b8)     # genuine tail call, LR unchanged
            return
        uc.reg_write(UC_ARM_REG_PC, uc.reg_read(UC_ARM_REG_LR))

    def _on_shift(self, uc, address, size, _):
        # The inherited hook knows one fixture model; here any of the four.
        if self.tracing and uc.reg_read(UC_ARM_REG_R0) != self.read32(self.picks[-1]['model'] + 0x630):
            raise RuntimeError('0x4a44f3e0 did not receive the selected model +0x630')

    def _on_top(self, uc, address, size, _):
        self.picks.append(dict(top=uc.reg_read(UC_ARM_REG_R1), applied='none'))

    def _on_random(self, uc, address, size, _):
        self.picks[-1]['random'] = uc.reg_read(UC_ARM_REG_R0)

    def _on_chosen(self, uc, address, size, _):
        self.picks[-1]['candidate'] = uc.reg_read(UC_ARM_REG_R4)

    def _on_inner(self, uc, address, size, _):
        vec = uc.reg_read(UC_ARM_REG_R2)
        begin, end = struct.unpack('<2I', uc.mem_read(vec, 8))
        self.picks[-1].update(applied='inner', model=uc.reg_read(UC_ARM_REG_R1), inner=(end - begin) // 0x18)

    def _on_inner_choose(self, uc, address, size, _):
        begin, end = struct.unpack('<2I', uc.mem_read(uc.reg_read(UC_ARM_REG_R2), 8))
        self.picks[-1]['kept'] = (end - begin) // 0x18

    def _on_transition(self, uc, address, size, _):
        self.picks[-1].update(applied='transition', model=uc.reg_read(UC_ARM_REG_R0),
                              context=uc.reg_read(UC_ARM_REG_R1), move=uc.reg_read(UC_ARM_REG_R2),
                              sign=uc.reg_read(UC_ARM_REG_R3))

    def _on_physical(self, uc, address, size, _):
        self.picks[-1].update(applied='physical', model=uc.reg_read(UC_ARM_REG_R0), move=uc.reg_read(UC_ARM_REG_R1))

    # ------------------------------------------------------------ genuine parsing
    def parse_actions(self, elements):
        """0x4a4582ac on every child of each <Actions>; whole lists, in order.

        Returns [[(tag, pointer)]]. CreatePlayer needs the item catalogue, so
        a list holding it is rejected as a whole by the caller."""
        root_element = ET.Element('Set')
        root_element.extend(copy.deepcopy(e) for e in elements)
        data = ET.tostring(root_element, encoding='utf-8')
        self.uc.mem_write(self.INPUT_ADDRESS, data)
        self.call(0x4a239ad8, self.DOC)
        self.call(0x4a23a0cc, self.RESULT, self.DOC, self.INPUT_ADDRESS, len(data), 0x74, 0)
        if self.read32(self.RESULT):
            raise RuntimeError('Actions XML failed')
        self.uc.mem_write(self.NAME, b'Set\0')
        self.uc.mem_write(self.HOLDER, struct.pack('<I', self.call(0x4a2387a4, self.DOC, self.NAME)))
        node = self.call(0x4a238970, self.HOLDER)
        out = []
        for element in elements:
            self.put32(self.HOLDER + 4, node)
            child = self.call(0x4a238970, self.HOLDER + 4)
            row = []
            for source in element:
                self.put32(self.HOLDER + 8, child)
                pointer = self.call(0x4a4582ac, self.HOLDER + 8)
                if not pointer:
                    raise RuntimeError(f'0x4a4582ac refused {source.tag}')
                row.append((source.tag, pointer))
                child = self.call(0x4a2388b8, self.HOLDER + 8)
            if child:
                raise RuntimeError('Actions child walk has extra nodes')
            out.append(row)
            node = self.call(0x4a2388b8, self.HOLDER + 4)
        if node:
            raise RuntimeError('Actions list walk has extra nodes')
        return out

    def read_action(self, pointer):
        return dict(address=pointer, player=self.read32(pointer + 4), kind=self.read32(pointer + 0x14),
                    value=self.read32(pointer + 0x18), execute=self.read32(self.read32(pointer) + 8))

    # ------------------------------------------------------------ fixtures
    def build_update_move(self, d):
        """Move shell: +4 exclusions, +0x5c/+0x68/+0x99/+0xd8, MoveInfo vectors."""
        info = self.alloc_prod(bytes(0xc0))
        self.prod_vec(info + 4, d['spec_ptrs'])
        if d['cond_rec'] is not None:
            self.uc.mem_write(info + 0x10, bytes(self.uc.mem_read(d['cond_rec'] + 8, 12)))
        if d['tactics_rec'] is not None:
            self.uc.mem_write(info + 0x1c, bytes(self.uc.mem_read(d['tactics_rec'] + 8, 12)))
        self.prod_vec(info + 0x40, d['transition_ptrs'])
        self.prod_vec(info + 0x4c, d['action_ptrs'])
        self.put32(info + 0x80, d['word_80'])
        move = self.alloc_prod(bytes(0x180))
        self.put32(move + 0x5c, d['word_5c'])
        self.uc.mem_write(move + 0x68, struct.pack('<i', d['priority']))
        self.put32(move + 0x94, info)
        self.uc.mem_write(move + 0x99, bytes([d['physical']]))
        self.uc.mem_write(move + 0xd8, struct.pack('<3I', *d['velocity_bits']))
        names = b''.join(self.prod_string(t) for t in d['names'])
        p = self.alloc_prod(names) if names else 0
        self.uc.mem_write(move + 0xa8, struct.pack('<3I', p, p + len(names), p + len(names)))
        return move

    def set_exclusions(self, move, others):
        self.prod_vec(move + 4, others)

    def build_update_trigger(self, d):
        trigger = self.build_trigger(d['spec_ptrs'], d['cond_rec'])
        self.prod_vec(self.read32(trigger + 4) + 0x28, d['action_ptrs'])
        return trigger

    def setup_manager(self, order, seed, counter):
        self.call(0x4a485ec4, MANAGER)
        self.prod_vec(MANAGER + 0x24, [self.obj(i) for i in order])
        self.put32(MANAGER + 0x20, counter)
        self.put32(RNG_STATE, seed)

    def setup_model(self, i, model, other, trackers):
        obj = self.obj(i)
        anim = obj + 0x2000
        for target in (obj, anim):
            self.call(0x4a2024c4, target)
        self.put32(obj, MODEL_VTABLE)
        self.uc.mem_write(MEMBER, struct.pack('<3I', obj, 0x4a49446c, 0))
        self.call(0x4a2025c4, anim, 4, MEMBER)
        for channel in CHANNELS:
            self.uc.mem_write(MEMBER, struct.pack('<3I', obj, LISTENERS + 4 * channel, 0))
            self.call(0x4a2025c4, obj, channel, MEMBER)
        brain = self.alloc_prod(bytes(0x20))
        self.put32(brain + 0x14, obj)
        self.put32(obj + 0x634, brain)
        self.put32(obj + 0x150, 0 if other is None else self.obj(other))
        self.put32(obj + 0x224, 0x22402240)
        p = model['pending']
        self.uc.mem_write(obj + 0x708, struct.pack('<3IB3xi', p[0], p[1], p[2], p[3], p[4]))
        self.uc.mem_write(obj + 0x218, model['state'])
        head = self.alloc_prod(bytes(12))
        nodes = [self.alloc_prod(b'\x77' * 0xc + struct.pack('<6I', *a, *b) + b'\x77' * 0x1c) for a, b in model['nodes']]
        self.prod_vec(head, nodes)
        self.put32(anim + 0xdc, head - 0x1c)
        self.node_table[i] = nodes
        self.uc.mem_write(obj + 0x638, bytes(0x1c))
        if trackers is not None:
            raw = b''.join(trackers['rows'])
            begin = self.alloc_prod(bytes(0x1c * max(trackers['capacity'], 1)))
            self.uc.mem_write(begin, raw)
            self.uc.mem_write(obj + 0x638 + 0x10, struct.pack('<3I', begin, begin + len(raw),
                                                             begin + 0x1c * trackers['capacity']))

    # ------------------------------------------------------------ run
    def post(self, code, first, second, data, chained):
        self.uc.mem_write(PAYLOAD, struct.pack('<3I', first, second, data))
        self._run(0x4a4863b8, MANAGER, code, PAYLOAD, chained)

    def update(self, active):
        if self.update_bytes() != self.update_code:
            raise RuntimeError('update code modified')
        self.put32(0x4a902364, self.fight if active else 0)
        self.cond_observations = []
        self.dispatch_trace = []
        self.notes, self.phases, self.picks, self.deleted = [], [], [], []
        before = [bytes(self.uc.mem_read(self.obj(i), 0x4000)) for i in range(4)]
        self.updating = True
        try:
            self._run(0x4a489fa0, MANAGER)
        finally:
            self.updating = False
        allowed = set(range(0x2a4, 0x404)) | set(range(0x564, 0x5a4)) | set(range(0x218, 0x230)) | \
            set(range(0x708, 0x71c)) | set(range(0x648, 0x654)) | set(range(0x278, 0x27c))
        for i in range(4):
            after = bytes(self.uc.mem_read(self.obj(i), 0x4000))
            extra = [k for k, (a, b) in enumerate(zip(before[i], after)) if a != b and k not in allowed]
            if extra:
                raise RuntimeError(f'model {i} written outside the known fields: {[hex(k) for k in extra[:8]]}')
        if self.read32(MANAGER + 0x30) != self.read32(MANAGER + 0x34):
            raise RuntimeError('newborn vector is not empty')

    # ------------------------------------------------------------ state
    def vec(self, address, width=4):
        begin, end = struct.unpack('<2I', self.uc.mem_read(address, 8))
        if end < begin or (end - begin) % width:
            raise RuntimeError(f'corrupt vector {address:#x}')
        return [bytes(self.uc.mem_read(p, width)) for p in range(begin, end, width)]

    def words(self, address):
        return [struct.unpack('<I', x)[0] for x in self.vec(address)]

    def pool(self):
        """[(event pointer, used)] of the records at +0x4c."""
        return [(struct.unpack_from('<I', r)[0], r[4]) for r in self.vec(MANAGER + 0x4c, 8)]

    def event(self, pointer):
        raw = bytes(self.uc.mem_read(pointer, 0x14))
        source, target, data, code = struct.unpack('<3I4xI', raw)
        return dict(source=source, target=target, data=data, chained=raw[0xc], type=code)

    def tracker(self, i):
        address = self.obj(i) + 0x648
        capacity = (self.read32(address + 8) - self.read32(address)) // 0x1c
        return self.vec(address, 0x1c), capacity

    def fold_direct(self, rows, capacity, kind, move):
        """0x4a49fd08 on a standalone tracker object."""
        base = self.alloc_prod(bytes(0x1c))
        begin = self.alloc_prod(bytes(0x1c * max(capacity, 1)))
        raw = b''.join(rows)
        self.uc.mem_write(begin, raw)
        address = base + (4 if kind else 0x10)
        self.uc.mem_write(address, struct.pack('<3I', begin, begin + len(raw), begin + 0x1c * capacity))
        self._run(0x4a49fd08, base, kind, move)
        return self.vec(address, 0x1c), (self.read32(address + 8) - self.read32(address)) // 0x1c

    def model_state(self, i):
        obj = self.obj(i)
        raw = bytes(self.uc.mem_read(obj + 0x218, 0x18))
        p = bytes(self.uc.mem_read(obj + 0x708, 0x14))
        return dict(
            pending=struct.unpack_from('<3I', p) + struct.unpack_from('<i', p, 0x10) + (p[0xc],),
            state=struct.unpack_from('<2I', raw) + struct.unpack_from('<2I', raw, 0x10) + (raw[8],),
            word_224=struct.unpack_from('<I', raw, 0xc)[0],
            nodes=[bytes(self.uc.mem_read(a + 0xc, 24)) for a in self.node_table[i]])
