"""Genuine kind-13 Provoke parser (4a6e64a4) and 4a7013e4 -> 4a6fb29c -> 4a6f8fd4 -> 4a700298 runtime.

Game/libc bodies execute unchanged ARM. Hooks observe parser defaults,
4a7013e4/4a700298 entries and dynamic PerkState allocations in Fight+0x1dc;
none supplies answers.
"""
import struct
from unicorn import UC_HOOK_CODE
from unicorn.arm_const import UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3
from sf2_attack_assets import guest_string
from sf2_settactic_oracle import OriginalSetTactic

PROVOKE_BASE = 0x103a0000


class OriginalProvoke(OriginalSetTactic):
    def build_actions(self, *args, **kwargs):
        defaults = []

        def observe(uc, pc, size, context):
            p = uc.reg_read(UC_ARM_REG_R0)
            s_begin = self.read32(p + 0x44)
            s_end = self.read32(p + 0x48)
            s_cap = self.read32(p + 0x4c)
            s_first = self.uc.mem_read(s_begin, 1)[0] if s_begin else 0xff
            defaults.append([
                self.read32(p + 0x10),
                self.uc.mem_read(p + 0x34, 1)[0],
                self.read32(p + 0x18),
                int(s_begin != 0 and s_begin == s_end and (s_cap - s_begin) == 8 and s_first == 0),
            ])

        hook = self.uc.hook_add(UC_HOOK_CODE, observe, begin=0x4a6e64a4, end=0x4a6e64a4)
        try:
            rows = super().build_actions(*args, **kwargs)
        finally:
            self.uc.hook_del(hook)
        for row, p in zip(rows, self.actions[-len(rows):] if rows else []):
            if row['kind'] == 13:
                vt = self.read32(p)
                if vt != 0x4a8edba0 or self.read32(vt) != 0x4a6e35e8 or self.read32(vt + 4) != 0x4a6e3c18 or self.read32(vt + 8) != 0x4a6e64a4:
                    raise RuntimeError(f'Kind 13 vtable/dtors/parser changed: {vt:#x}')
                if self.uc.mem_read(p + 0x34, 1)[0] != 0:
                    raise RuntimeError('Kind 13 retained byte changed')
                trig_ptr = self.read32(p + 0x14)
                if trig_ptr != self.trigger:
                    raise RuntimeError(f'Kind 13 +0x14 trigger pointer mismatch: {trig_ptr:#x} != {self.trigger:#x}')
                row['provoke_trigger'] = guest_string(self, p + 0x44)
        count = sum(row['kind'] == 13 for row in rows)
        if len(defaults) != count:
            raise RuntimeError(f'Kind 13 parser entry count mismatch: {len(defaults)} != {count}')
        for d in defaults:
            if d != [0, 0, 0, 1]:
                raise RuntimeError(f'Kind 13 pre-parser defaults changed: {d}')
        return rows

    def setup_provoke(self, blocks, registered_actors=None, perk_trigger_indices=None):
        """Populate Perk+0xcc..+0xd4 trigger vectors and optional extra Fight ActorEntries.

        perk_trigger_indices: optional list of block indices to place into each
        Perk's +0xcc trigger vector (defaults to all block indices in order).
        registered_actors: optional list of actor indices that must have an
        ActorEntry in Fight+0x1dc..+0x1e4 (defaults to owners already in blocks).
        """
        self.uc.mem_write(PROVOKE_BASE, bytes(0x20000))
        cursor = PROVOKE_BASE

        def alloc(size):
            nonlocal cursor
            p = cursor
            cursor = (cursor + size + 15) & ~15
            self.uc.mem_write(p, bytes(size))
            return p

        indices = list(range(len(blocks))) if perk_trigger_indices is None else list(perk_trigger_indices)
        by_parent = {}
        for idx in indices:
            parent = self.parents[idx]
            by_parent.setdefault(parent, []).append(self.triggers[idx])

        for parent in set(self.parents):
            trigs = by_parent.get(parent, [])
            if trigs:
                # Extra trailing zero slot for 4a701484 pre-increment read past end.
                buf = alloc(4 * (len(trigs) + 1))
                for k, tp in enumerate(trigs):
                    self.put(buf + 4 * k, tp)
                self.put(buf + 4 * len(trigs), 0)
                self.put(parent + 0xcc, buf)
                self.put(parent + 0xd0, buf + 4 * len(trigs))
                self.put(parent + 0xd4, buf + 4 * (len(trigs) + 1))
            else:
                self.put(parent + 0xcc, 0)
                self.put(parent + 0xd0, 0)
                self.put(parent + 0xd4, 0)

        # Ensure requested ActorEntries exist in Fight+0x1dc..+0x1e4 (manager+28..+36).
        if registered_actors is not None:
            existing_owners = [
                (self.read32(ae) - 0x10040000) // 0x1000
                for ae in self.actor_entries
            ]
            for actor in registered_actors:
                if actor not in existing_owners:
                    ae = alloc(0xc4)
                    self.put(ae, 0x10040000 + actor * 0x1000)
                    self.actor_entries.append(ae)
                    existing_owners.append(actor)
            vec = alloc(4 * (len(self.actor_entries) + 1))
            for k, ae in enumerate(self.actor_entries):
                self.put(vec + 4 * k, ae)
            self.put(vec + 4 * len(self.actor_entries), 0)
            self.put(self.manager + 28, vec)
            self.put(self.manager + 32, vec + 4 * len(self.actor_entries))
            self.put(self.manager + 36, vec + 4 * (len(self.actor_entries) + 1))

        self.initial_states_set = set(self.states)
        self.trigger_ptr_to_index = {tp: i for i, tp in enumerate(self.triggers)}
        return [
            (self.read32(ae) - 0x10040000) // 0x1000
            for ae in self.actor_entries
        ]

    def extra_states_snapshot(self):
        """Snapshot any PerkState dynamically allocated by 4a700298 (not in initial self.states)."""
        out = []
        primary = self.state
        for ae in self.actor_entries:
            owner = (self.read32(ae) - 0x10040000) // 0x1000
            begin = self.read32(ae + 4)
            end = self.read32(ae + 8)
            for q in range(begin, end, 4):
                st = self.read32(q)
                if st in self.initial_states_set:
                    continue
                pair = self.read32(st)
                parent = self.read32(pair)
                identity = (parent - 0x10070000) // 0x2000 + 1
                enabled = self.uc.mem_read(pair + 4, 1)[0]
                self.state = st
                snap = self.snapshot_modifiers()
                old_names = [
                    guest_string(self, self.read32(p))
                    for p in range(self.read32(st + 40), self.read32(st + 44), 4)
                ]
                pending = (self.read32(st + 8) - self.read32(st + 4)) // 56
                out.append([owner, identity, enabled, snap[0], snap[1], old_names, pending])
        self.state = primary
        return sorted(out, key=lambda row: (row[0], row[1]))

    def trace_provoke(self):
        self.provoke_calls = 0
        self.provoke_execs = []
        self.provoke_cond_calls = 0
        in_provoke = [0]

        def on_enter(uc, pc, size, context):
            self.provoke_calls += 1
            in_provoke[0] += 1

        def on_exit(uc, pc, size, context):
            if in_provoke[0] > 0:
                in_provoke[0] -= 1

        def on_cond(uc, pc, size, context):
            if in_provoke[0] > 0:
                self.provoke_cond_calls += 1

        def on_exec(uc, pc, size, context):
            target_ptr = uc.reg_read(UC_ARM_REG_R2)
            trig_ptr = uc.reg_read(UC_ARM_REG_R3)
            target = (target_ptr - 0x10040000) // 0x1000 if target_ptr else 0xffffffff
            tidx = self.trigger_ptr_to_index.get(trig_ptr, -1)
            self.provoke_execs.append([target, tidx])

        return [
            self.uc.hook_add(UC_HOOK_CODE, on_enter, begin=0x4a7013e4, end=0x4a7013e4),
            self.uc.hook_add(UC_HOOK_CODE, on_exit, begin=0x4a701590, end=0x4a701590),
            self.uc.hook_add(UC_HOOK_CODE, on_cond, begin=0x4a6f8fd4, end=0x4a6f8fd4),
            self.uc.hook_add(UC_HOOK_CODE, on_exec, begin=0x4a700298, end=0x4a700298),
        ]
