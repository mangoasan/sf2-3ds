"""Genuine PerkManager lifecycle, trigger indexing, forced caller, and Fight observer oracle.

Executes unchanged original ARM for:
- Constructor 0x4a701660 (vtable 0x4a8ee280, 193-bucket hash table) and destructor 0x4a6fd5fc
- Actor/Perk registration & 13-bucket trigger indexing:
  0x4a6fc1fc (addActor), 0x4a6fc05c (addPerk), 0x4a6da8b4 (indexPerkTriggers),
  0x4a6fb330 (getEventBucket), 0x4a6faf58 (removeActor), 0x4a6fb000 (clearActors),
  0x4a6fc3c4 (resetActors), 0x4a6fb3e4 (enableAllPerks)
- Subject observer attach/detach/notify & real Fight ModExpires listener:
  0x4a2025c4, 0x4a202508, 0x4a202560, 0x4a6fd0a8, 0x4a407634, 0x4a4863b8, 0x4a485d74
- Complete 0x4a700814 delivery (normal codes 1..13 + out-of-range, use_namespace 0/1,
  forced caller param_5 != NULL, 0x4a6ff9f0, 0x4a700298, 0x4a700238, 0x4a7001b4)
- Frame update 0x4a7011a0 (0x4a6fb054 + 0x4a7010d8), end-frame cleanup 0x4a6fd048 (0x4a6fcf84),
  disablePerks 0x4a4076a4 -> 0x4a701208, resetAll 0x4a701338 (0x4a6fbef8),
  active/retired modifier descriptions 0x4a6fda74 / 0x4a6fc408.

No manager method, observer, predicate, action or destructor is stubbed or intercepted
(only the established graphical Cocos2d PNG/font boundary 0x4a3f7a20 from ModIcon).
"""
import struct
import xml.etree.ElementTree as ET
from unicorn import UC_HOOK_CODE
from unicorn.arm_const import UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2
from sf2_attack_assets import guest_string
from sf2_modicon_oracle import OriginalModIcon

MANAGER_BASE = 0x103e0000
MANAGER_SIZE = 0x40000
ALT_FIGHT = 0x103e8000
EVENT_NAMES = {
    'RoundStageStart': 1, 'EveryFrame': 2, 'Style': 3, 'Combo': 4,
    'HitPreCrit': 5, 'HitPostCrit': 6, 'PostHit': 7, 'MagicCharged': 8,
    'AnimationStart': 9, 'AnimationEnd': 10, 'ModExpires': 11,
    'AreaEnter': 12, 'AreaExit': 13,
}


class OriginalPerkManager(OriginalModIcon):
    def __init__(self):
        super().__init__()
        self.uc.mem_write(MANAGER_BASE, bytes(MANAGER_SIZE))
        self.checkpoint()

    def build_perks(self, perk_specs):
        """Construct real Perk objects (0x4a6dbcc0) and parsed Triggers (0x4a6f8d88/0x4a6f93d4).

        perk_specs: list of dicts with keys:
          identity (1-based int), name, perk_id, icon_dir, default_icon,
          triggers: list of (xml_element, trigger_name)
        Returns list of action payload rows across all triggers in order.
        """
        self.rewind()
        self.program_sources = {}
        self.actions = []
        self.triggers = []
        self.trigger_meta = {}  # trigger_addr -> (perk_identity, trigger_index_in_perk)
        self.parents = []
        self.parent_by_id = {}
        self.perk_triggers = {}
        self.ranges = []
        rows = []
        trig_cursor = 0
        doc_cursor = 0
        vec_cursor = MANAGER_BASE + 0x10000

        def alloc_vec(values):
            nonlocal vec_cursor
            buf = vec_cursor
            vec_cursor = (vec_cursor + max(len(values), 1) * 4 + 15) & ~15
            for idx, val in enumerate(values):
                self.put(buf + 4 * idx, val)
            return buf, buf + 4 * len(values), buf + 4 * max(len(values), 1)

        for spec in perk_specs:
            identity = spec['identity']
            parent = 0x10070000 + 0x2000 * (identity - 1)
            if parent == 0x10070000:
                self.uc.mem_write(parent, bytes(0x200))
                self.call(0x4a6dbcc0, parent)
            else:
                self.call(0x4a6dbcc0, parent)
            self.string(parent + 0x60, spec['name'])
            self.put(parent + 0x20, spec.get('perk_id', 70 + identity))
            self.string(parent + 0x3c, spec.get('icon_dir', 'image/skills/'))
            self.string(parent + 0x48, spec.get('default_icon', 'image/skills/default.png'))
            self.parent_by_id[identity] = parent
            tlist = []
            for local_ti, (xml, tname) in enumerate(spec['triggers']):
                trigger = 0x100e0000 + 0x100 * trig_cursor
                doc = 0x10022000 + 0x100 * doc_cursor
                trig_cursor += 1
                doc_cursor += 1
                start = len(rows)
                rows += self.build_actions(
                    xml, append=True, parent=parent, trigger=trigger, document=doc,
                )
                # Re-assert parent name/id/icon paths because build_actions writes OwnerPerk/77
                self.string(parent + 0x60, spec['name'])
                self.put(parent + 0x20, spec.get('perk_id', 70 + identity))
                self.string(parent + 0x3c, spec.get('icon_dir', 'image/skills/'))
                self.string(parent + 0x48, spec.get('default_icon', 'image/skills/default.png'))
                self.triggers.append(trigger)
                self.parents.append(parent)
                self.trigger_meta[trigger] = (identity, local_ti)
                self.ranges.append((start, len(rows)))
                tlist.append(trigger)
            vb, ve, vc = alloc_vec(tlist)
            self.put(parent + 0xcc, vb)
            self.put(parent + 0xd0, ve)
            self.put(parent + 0xd4, vc)
            self.perk_triggers[identity] = tlist
        self.vec_cursor = vec_cursor
        self.trigger = self.triggers[0] if self.triggers else 0
        return rows

    def _alloc_mgr(self, size):
        p = self.vec_cursor
        self.vec_cursor = (self.vec_cursor + size + 15) & ~15
        if self.vec_cursor >= MANAGER_BASE + MANAGER_SIZE:
            raise RuntimeError('MANAGER_BASE scratch overflow')
        self.uc.mem_write(p, bytes(size))
        return p

    def setup_manager(self, actors, fields, actor_ids=None, fight_present=1):
        """Construct a genuine PerkManager at Fight+0x1c0 via 0x4a701660 and wire actors/Fight queues."""
        self.setup_modifiers(actors, fields, fight=fight_present)
        # Setup condition actor fields (stage, area, etc.) on ModelObject +0x210/+0x662/+0x1f4
        for i, row in enumerate(fields['actors']):
            obj = 0x10040000 + i * 0x1000
            self.put(obj + 0x210, actors[i][1])
            self.uc.mem_write(obj + 0x662, bytes([actors[i][2] & 255]))
            aid = actor_ids[i] if actor_ids is not None else (1000 + i)
            self.put(obj + 0x14c, obj)
            self.put(obj + 0x150, aid)
            self.put(obj + 0x154, 0)
        for pid, ptr in self.parent_by_id.items():
            self.put(ptr + 0xe8, 0x10040000)
        # Zero primary Fight+0x140..0x1b0 and secondary Fight+0x140..0x1b0 combat event queues
        self.uc.mem_write(0x10030140, bytes(0x70))
        self.uc.mem_write(ALT_FIGHT, bytes(0x280))
        self.manager = 0x100301c0
        self.uc.mem_write(self.manager, bytes(0x34))
        # Genuine PerkManager constructor 0x4a701660
        ret = self.call(0x4a701660, self.manager)
        if ret != self.manager:
            raise RuntimeError(f'0x4a701660 returned {ret:#x} != {self.manager:#x}')
        vt = self.read32(self.manager)
        if vt != 0x4a8ee280:
            raise RuntimeError(f'PerkManager vtable mismatch: {vt:#x}')
        buckets = (self.read32(self.manager + 0x10) - self.read32(self.manager + 0x0c)) // 4
        if buckets != 193:
            raise RuntimeError(f'PerkManager initial bucket count {buckets} != 193')
        self.ctor_buckets = buckets
        self.fight_queues = [0x10030000, ALT_FIGHT]
        self.obs_records = {}
        self.boundary_counts = {
            hex(a): 0 for a in (
                0x4a701660, 0x4a6fd5fc, 0x4a6fc1fc, 0x4a6fc05c, 0x4a6da8b4,
                0x4a6fb330, 0x4a6faf58, 0x4a6fb000, 0x4a6fc3c4, 0x4a6fb3e4,
                0x4a2025c4, 0x4a202508, 0x4a202560, 0x4a6fd0a8, 0x4a407634,
                0x4a4863b8, 0x4a485d74, 0x4a700814, 0x4a6ff9f0, 0x4a700298,
                0x4a700238, 0x4a7001b4, 0x4a7011a0, 0x4a6fd048, 0x4a6fcf84,
                0x4a4076a4, 0x4a701208, 0x4a701338, 0x4a6fbef8, 0x4a6fda74,
                0x4a6fc408, 0x4a700c34,
            )
        }
        self.boundary_counts[hex(0x4a701660)] = 1

    def _with_hooks(self, fn):
        def observe(uc, addr, size, ctx):
            self.boundary_counts[hex(addr)] += 1

        hooks = [self.uc.hook_add(UC_HOOK_CODE, observe, begin=int(a, 16), end=int(a, 16))
                 for a in self.boundary_counts]
        qh = self.trace_queries()
        try:
            return fn()
        finally:
            self.uc.hook_del(qh)
            for h in hooks:
                self.uc.hook_del(h)

    def set_actor_perks(self, actor, perk_identities):
        """Populate actor->ModelInfo (+0x1f4) perks vector (+0x160..+0x168)."""
        obj = 0x10040000 + actor * 0x1000
        info = self.read32(obj + 0x1f4)
        n = len(perk_identities)
        buf = self._alloc_mgr(max(n, 1) * 4)
        for idx, pid in enumerate(perk_identities):
            self.put(buf + 4 * idx, self.parent_by_id[pid] if pid else 0)
        self.put(info + 0x160, buf)
        self.put(info + 0x164, buf + 4 * n)
        self.put(info + 0x168, buf + 4 * max(n, 1))

    def add_actor(self, actor, perk_identities):
        self.set_actor_perks(actor, perk_identities)
        obj = 0x10040000 + actor * 0x1000
        return self._with_hooks(lambda: self.call(0x4a6fc1fc, self.manager, obj))

    def remove_actor(self, actor):
        obj = 0x10040000 + actor * 0x1000
        return self._with_hooks(lambda: self.call(0x4a6faf58, self.manager, obj))

    def clear_actors(self):
        return self._with_hooks(lambda: self.call(0x4a6fb000, self.manager))

    def reset_actors(self, actor_perk_pairs):
        n = len(actor_perk_pairs)
        buf = self._alloc_mgr(max(n, 1) * 4)
        for idx, (actor, pids) in enumerate(actor_perk_pairs):
            self.set_actor_perks(actor, pids)
            self.put(buf + 4 * idx, 0x10040000 + actor * 0x1000)
        vec = self._alloc_mgr(12)
        self.put(vec, buf)
        self.put(vec + 4, buf + 4 * n)
        self.put(vec + 8, buf + 4 * max(n, 1))
        return self._with_hooks(lambda: self.call(0x4a6fc3c4, self.manager, vec))

    def enable_all(self):
        return self._with_hooks(lambda: self.call(0x4a6fb3e4, self.manager))

    def observer_attach(self, queue_idx=0):
        """Attach real Fight ModExpires listener 0x4a407634 (ARM EABI adj 0xfffffdd8 >> 1 = -0x114) via 0x4a2025c4."""
        fight_addr = self.fight_queues[queue_idx]
        delegate = self._alloc_mgr(12)
        self.put(delegate, fight_addr + 0x114)
        self.put(delegate + 4, 0x4a407634)
        self.put(delegate + 8, 0xfffffdd8)
        return self._with_hooks(lambda: self.call(0x4a2025c4, self.manager, 0xb, delegate))

    def observer_detach(self, queue_idx=0):
        fight_addr = self.fight_queues[queue_idx]
        delegate = self._alloc_mgr(12)
        self.put(delegate, fight_addr + 0x114)
        self.put(delegate + 4, 0x4a407634)
        self.put(delegate + 8, 0xfffffdd8)
        return self._with_hooks(lambda: self.call(0x4a202508, self.manager, 0xb, delegate))

    def release_fight_queue_slot(self, queue_idx, pool_index):
        """Mark a Fight+0x188 pool slot as free (in_use = 0) to verify 0x4a485d74 reuse."""
        fight_addr = self.fight_queues[queue_idx]
        begin = self.read32(fight_addr + 0x18c)
        self.uc.mem_write(begin + 8 * pool_index + 4, bytes([0]))

    def set_event_namespace_text(self, key, value):
        ks = self._alloc_mgr(12)
        self.string(ks, key)
        slot = self.call(0x4a40e7c4, self.manager + 8, ks)
        if value is None:
            self.put(slot, 0)
        else:
            vs = self._alloc_mgr(12)
            self.string(vs, value)
            self.put(slot, vs)

    def set_event_namespace_word(self, key, value):
        ks = self._alloc_mgr(12)
        self.string(ks, key)
        slot = self.call(0x4a40e7c4, self.manager + 8, ks)
        vp = self._alloc_mgr(4)
        self.put(vp, value & 0xffffffff)
        self.put(slot, vp)

    def set_event_namespace_perk(self, key, perk_identity):
        ks = self._alloc_mgr(12)
        self.string(ks, key)
        slot = self.call(0x4a40e7c4, self.manager + 8, ks)
        self.put(slot, self.parent_by_id[perk_identity] if perk_identity else 0)

    def set_event_namespace_byte(self, key, value):
        ks = self._alloc_mgr(12)
        self.string(ks, key)
        slot = self.call(0x4a40e7c4, self.manager + 8, ks)
        vp = self._alloc_mgr(4)
        self.uc.mem_write(vp, bytes([value & 255]))
        self.put(slot, vp)

    def set_event_namespace_float(self, key, bits):
        self.set_event_namespace_word(key, bits)

    def set_event_namespace_animation(self, key, name, templates=()):
        ks = self._alloc_mgr(12)
        self.string(ks, key)
        slot = self.call(0x4a40e7c4, self.manager + 8, ks)
        anim = self._alloc_mgr(0xb4)
        self.string(anim + 0x7c, name)
        tbuf = self._alloc_mgr(max(len(templates), 1) * 12)
        for i, t in enumerate(templates):
            self.string(tbuf + 12 * i, t)
        self.put(anim + 0xa8, tbuf)
        self.put(anim + 0xac, tbuf + 12 * len(templates))
        self.put(anim + 0xb0, tbuf + 12 * max(len(templates), 1))
        self.put(slot, anim)

    def deliver(self, emitter, code, use_namespace=1, forced_trigger=None):
        em_ptr = 0 if emitter == 0xffffffff else 0x10040000 + emitter * 0x1000
        ft_ptr = 0 if forced_trigger is None else forced_trigger
        return self._with_hooks(
            lambda: self.call(0x4a700814, self.manager, em_ptr, code, use_namespace, ft_ptr)
        )

    def update(self):
        return self._with_hooks(lambda: self.call(0x4a7011a0, self.manager))

    def end_frame(self):
        return self._with_hooks(lambda: self.call(0x4a6fd048, self.manager))

    def disable_perks(self, actor, perk_identities):
        obj = 0x10040000 + actor * 0x1000
        n = len(perk_identities)
        buf = self._alloc_mgr(max(n, 1) * 4)
        for i, pid in enumerate(perk_identities):
            self.put(buf + 4 * i, self.parent_by_id[pid] if pid else 0)
        payload = self._alloc_mgr(16)
        self.put(payload, obj)
        self.put(payload + 4, buf)
        self.put(payload + 8, buf + 4 * n)
        self.put(payload + 12, buf + 4 * max(n, 1))
        # Call real Fight observer thunk 0x4a4076a4 -> 0x4a701208
        return self._with_hooks(lambda: self.call(0x4a4076a4, 0x10030000, payload))

    def reset_all(self):
        return self._with_hooks(lambda: self.call(0x4a701338, self.manager))

    def destroy_manager(self):
        return self._with_hooks(lambda: self.call(0x4a6fd5fc, self.manager))

    def query_descriptions(self, fn_addr, actor):
        obj = 0x10040000 + actor * 0x1000
        out = self._alloc_mgr(12)
        self._with_hooks(lambda: self.call(fn_addr, out, self.manager, obj))
        rows = []
        b, e = self.read32(out), self.read32(out + 4)
        for p in range(b, e, 0x24):
            rows.append([guest_string(self, p), guest_string(self, p + 12), guest_string(self, p + 24)])
        return rows

    def active_descriptions(self, actor):
        return self.query_descriptions(0x4a6fda74, actor)

    def retired_descriptions(self, actor):
        return self.query_descriptions(0x4a6fc408, actor)

    def index_snapshot(self):
        """Read all registered ActorEntrys, Perk assocs, and all 13 buckets via 0x4a6fb330."""
        out = []
        ab, ae = self.read32(self.manager + 0x1c), self.read32(self.manager + 0x20)
        for p in range(ab, ae, 4):
            entry = self.read32(p)
            actor = (self.read32(entry) - 0x10040000) // 0x1000
            assocs = []
            pb, pe = self.read32(entry + 0x10), self.read32(entry + 0x14)
            for q in range(pb, pe, 4):
                pair = self.read32(q)
                pid = (self.read32(pair) - 0x10070000) // 0x2000 + 1
                en = self.uc.mem_read(pair + 4, 1)[0]
                assocs.append([pid, en])
            # Verify out-of-range codes 0 and 14 return NULL from 0x4a6fb330
            if self.call(0x4a6fb330, entry, 0) != 0 or self.call(0x4a6fb330, entry, 14) != 0:
                raise RuntimeError('0x4a6fb330 returned non-NULL for out-of-range code')
            buckets = []
            for code in range(1, 14):
                bptr = self.call(0x4a6fb330, entry, code)
                tb, te = self.read32(bptr), self.read32(bptr + 4)
                buckets.append([list(self.trigger_meta[self.read32(r)]) for r in range(tb, te, 4)])
            out.append([actor, assocs, buckets])
        return out

    def queue_snapshot(self, queue_idx, actor_count):
        fight_addr = self.fight_queues[queue_idx]
        pool_b, pool_e = self.read32(fight_addr + 0x18c), self.read32(fight_addr + 0x190)
        pool_items = []
        ptr_to_idx = {}
        for idx, slot in enumerate(range(pool_b, pool_e, 8)):
            item = self.read32(slot)
            in_use = self.uc.mem_read(slot + 4, 1)[0]
            ptr_to_idx[item] = idx
            act_ptr = self.read32(item)
            actor = (act_ptr - 0x10040000) // 0x1000 if act_ptr else 0xffffffff
            actor_id = self.read32(item + 4)
            data_ptr = self.read32(item + 8)
            data_present = int(data_ptr != 0)
            data_text = guest_string(self, data_ptr) if data_ptr else ''
            flag = self.uc.mem_read(item + 12, 1)[0]
            code = self.read32(item + 16)
            pool_items.append([in_use, actor, actor_id, data_present, data_text, flag, code])
        qb, qe = self.read32(fight_addr + 0x148), self.read32(fight_addr + 0x14c)
        q_indices = [ptr_to_idx[self.read32(p)] for p in range(qb, qe, 4)]
        last_exp = []
        for i in range(actor_count):
            obj = 0x10040000 + i * 0x1000
            dp = self.read32(obj + 0x154)
            last_exp.append([int(dp != 0), guest_string(self, dp) if dp else ''])
        return [pool_items, q_indices, last_exp]

    def event_snapshot_full(self):
        ns = self.manager + 8
        rows = []
        for bucket in range(self.read32(ns + 4), self.read32(ns + 8), 4):
            node = self.read32(bucket)
            while node:
                key = guest_string(self, node + 4)
                val = self.read32(node + 16)
                if val == 0:
                    v = ['none']
                elif key == 'ParentPerk':
                    v = ['perk', (val - 0x10070000) // 0x2000 + 1 if val in self.parent_by_id.values() else 0]
                elif key == 'StepFrame':
                    v = ['word', self.read32(val)]
                elif key in ('Critical', 'Shock', 'Block'):
                    v = ['byte', self.uc.mem_read(val, 1)[0]]
                elif key == 'Damage':
                    v = ['float', self.read32(val)]
                elif key == 'Animation':
                    v = ['anim', guest_string(self, val + 0x7c)]
                else:
                    v = ['text', guest_string(self, val)]
                rows.append([key, v])
                node = self.read32(node)
        return sorted(rows)

    def manager_snapshot(self, actor_count):
        """Full state snapshot across registered actors, PerkStates, attributes, variables, namespaces, queues, and retired."""
        # Actors + PerkStates
        actors_out = []
        ab, ae = self.read32(self.manager + 0x1c), self.read32(self.manager + 0x20)
        for p in range(ab, ae, 4):
            entry = self.read32(p)
            actor = (self.read32(entry) - 0x10040000) // 0x1000
            assocs = []
            pb, pe = self.read32(entry + 0x10), self.read32(entry + 0x14)
            for q in range(pb, pe, 4):
                pair = self.read32(q)
                pid = (self.read32(pair) - 0x10070000) // 0x2000 + 1
                assocs.append([pid, self.uc.mem_read(pair + 4, 1)[0]])
            states = []
            sb, se = self.read32(entry + 4), self.read32(entry + 8)
            for q in range(sb, se, 4):
                st = self.read32(q)
                pair = self.read32(st)
                pid = (self.read32(pair) - 0x10070000) // 0x2000 + 1
                act_recs = []
                rb, re = self.read32(st + 0x10), self.read32(st + 0x14)
                for r in range(rb, re, 4):
                    rec = self.read32(r)
                    if rec not in self.records:
                        self.records[rec] = self.next_id
                        self.next_id += 1
                    act_recs.append([
                        self.records[rec],
                        self.actions.index(self.read32(rec + 12)),
                        self.uc.mem_read(rec, 1)[0],
                        (self.read32(rec + 4) - 0x10040000) // 0x1000 if self.read32(rec + 4) else 0xffffffff,
                        (self.read32(rec + 8) - 0x10040000) // 0x1000 if self.read32(rec + 8) else 0xffffffff,
                        self.read32(rec + 16),
                        self.read32(rec + 20),
                    ])
                old_names = [
                    guest_string(self, self.read32(r))
                    for r in range(self.read32(st + 40), self.read32(st + 44), 4)
                ]
                pending_count = (self.read32(st + 8) - self.read32(st + 4)) // 56
                states.append([pid, act_recs, old_names, pending_count])
            actors_out.append([actor, assocs, states])
        # Actor attributes + damage_perks (real interned hash table at info+0x1dc..+0x1e0)
        actor_attrs = []
        empty = self.read32(0x4a8efe94)
        for i in range(actor_count):
            obj = 0x10040000 + i * 0x1000
            info = self.read32(obj + 500)
            vals = []
            for q in range(self.read32(info + 0x1dc), self.read32(info + 0x1e0), 4):
                b = self.read32(q)
                for p in range(b, b + 128, 8):
                    if self.read32(p) != empty:
                        vals.append([guest_string(self, self.read32(p)), self.read32(p + 4)])
            dmg = [self.read32(p) for p in range(self.read32(obj + 0x1d0), self.read32(obj + 0x1d4), 4)]
            actor_attrs.append([sorted(vals), dmg])
        # Global modifier namespaces (0x4a90d6fc)
        namespaces = []
        head = self.read32(0x4a90d6fc)
        node = self.read32(head + 8)
        while node != head:
            recs = []
            for r in range(self.read32(node + 28), self.read32(node + 32), 4):
                rec = self.read32(r)
                if rec not in self.records:
                    self.records[rec] = self.next_id
                    self.next_id += 1
                recs.append(self.records[rec])
            namespaces.append([guest_string(self, node + 16), recs])
            node = self.call(0x4a76eac4, node)
        # Retired records (manager+0x28)
        retired = []
        for q in range(self.read32(self.manager + 0x28), self.read32(self.manager + 0x2c), 4):
            rec = self.read32(q)
            if rec not in self.records:
                self.records[rec] = self.next_id
                self.next_id += 1
            retired.append([
                self.records[rec],
                self.actions.index(self.read32(rec + 12)),
                self.uc.mem_read(rec, 1)[0],
                (self.read32(rec + 4) - 0x10040000) // 0x1000 if self.read32(rec + 4) else 0xffffffff,
                (self.read32(rec + 8) - 0x10040000) // 0x1000 if self.read32(rec + 8) else 0xffffffff,
                self.read32(rec + 16),
                self.read32(rec + 20),
            ])
        parents = [
            [pid, (self.read32(ptr + 0xe8) - 0x10040000) // 0x1000 if self.read32(ptr + 0xe8) else 0xffffffff]
            for pid, ptr in sorted(self.parent_by_id.items())
        ]
        # PerkStart cache (0x4a90d6e8)
        starts = []
        sb, se = self.read32(0x4a90d6ec), self.read32(0x4a90d6f0)
        for bucket in range(sb, se, 4):
            n = self.read32(bucket)
            while n:
                starts.append([guest_string(self, n + 4), self.read32(n + 16)])
                n = self.read32(n)
        starts.sort()
        return [
            actors_out,
            actor_attrs,
            namespaces,
            self.event_snapshot_full(),
            retired,
            parents,
            starts,
            self.queue_snapshot(0, actor_count),
            self.queue_snapshot(1, actor_count),
            self.variable_snapshot(),
            self.health_snapshot(actor_count),
        ]
