"""Genuine kind-16 SetTactic parser, real tacticSettings.xml loader (4a440fe4/4a42e3ac/4a43760c) and 4a6fb4d0/4a49721c/4a443294/4a42dcf4/4a435898 runtime.

Game/libc bodies execute unchanged ARM. Hooks observe parser defaults,
4a49721c/4a42dcf4 calls and ordered writes to Computer+0x6c (via ModelObject+0x634);
none supplies answers.
"""
import struct
from unicorn import UC_HOOK_CODE, UC_HOOK_MEM_WRITE
from unicorn.arm_const import UC_ARM_REG_R0
from sf2_attack_assets import guest_string
from sf2_modinvisibility_oracle import OriginalModInvisibility

TACTIC_BASE = 0x10380000
TACTIC_AI_BASE = 0x10380000
TACTIC_CUSTOM_BASE = 0x10381000
TACTIC_SENTINEL_BASE = 0x1039e000


class OriginalSetTactic(OriginalModInvisibility):
    def __init__(self, tactic_xml_bytes=None):
        super().__init__()
        self.real_tactic_vec = (0, 0, 0)
        self.real_tactic_ptrs = []
        self.real_tactic_names = []
        if tactic_xml_bytes is not None:
            self._load_real_tactics(tactic_xml_bytes)
            self.checkpoint()

    def _load_real_tactics(self, xml_bytes):
        for addr in (0x4a902b18, 0x4a902b1c, 0x4a902b20, 0x4a902b24):
            self.put(addr, 0)
        doc = self.parse_document(xml_bytes, 0x10028000)
        # Real template expansion (4a440fe4) + TacticsSettings loader (4a42e3ac -> 4a43760c).
        self.call(0x4a440fe4, doc)
        root = self.child(doc, 'TacticsSettings')
        tactics_node = self.child(root, 'Tactics')
        self.call(0x4a42e3ac, tactics_node)
        begin = self.read32(0x4a902b18)
        end = self.read32(0x4a902b1c)
        cap = self.read32(0x4a902b20)
        count = (end - begin) // 4
        if count != 13 or self.read32(0x4a902b24) != 0:
            raise RuntimeError(f'Real tacticSettings.xml count/fallback changed: {count}/{self.read32(0x4a902b24):#x}')
        ptrs = [self.read32(begin + 4 * i) for i in range(count)]
        # Verify real 4a435898 (Tactic::getName) returns tactic + 8 for every loaded Tactic.
        names = []
        for p in ptrs:
            name_ptr = self.call(0x4a435898, p)
            if name_ptr != p + 8:
                raise RuntimeError(f'4a435898 offset changed: {name_ptr:#x} != {p + 8:#x}')
            names.append(guest_string(self, name_ptr))
        self.real_tactic_vec = (begin, end, cap)
        self.real_tactic_ptrs = ptrs
        self.real_tactic_names = names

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

        hook = self.uc.hook_add(UC_HOOK_CODE, observe, begin=0x4a6e6238, end=0x4a6e6238)
        try:
            rows = super().build_actions(*args, **kwargs)
        finally:
            self.uc.hook_del(hook)
        for row, p in zip(rows, self.actions[-len(rows):] if rows else []):
            if row['kind'] == 16:
                vt = self.read32(p)
                if vt != 0x4a8edb88 or self.read32(vt) != 0x4a6e3680 or self.read32(vt + 4) != 0x4a6e3ad8 or self.read32(vt + 8) != 0x4a6e6238:
                    raise RuntimeError(f'Kind 16 vtable/dtors/parser changed: {vt:#x}')
                if self.uc.mem_read(p + 0x34, 1)[0] != 0:
                    raise RuntimeError('Kind 16 retained byte changed')
                tactic_name = guest_string(self, p + 0x44)
                if tactic_name != row['name']:
                    raise RuntimeError(f'Kind 16 +0x44 name {tactic_name!r} != base +0x1c name {row["name"]!r}')
        count = sum(row['kind'] == 16 for row in rows)
        if len(defaults) != count:
            raise RuntimeError(f'Kind 16 parser entry count mismatch: {len(defaults)} != {count}')
        for d in defaults:
            if d != [0, 0, 0, 1]:
                raise RuntimeError(f'Kind 16 pre-parser defaults changed: {d}')
        return rows

    def setup_tactics(self, mode='real', initial_handles=(901, 902), custom_entries=None, fallback_handle=0):
        """Bind ModelObject+0x634 -> Computer(+0x6c) and global tactics vector 4a902b18..4a902b24.

        Returns list of (name, handle) entries for synchronizing the C Sf2PerkTactics fixture.
        """
        self.uc.mem_write(TACTIC_BASE, bytes(0x20000))
        self.tactic_ptr_to_handle = {0: 0}
        self.tactic_handle_to_ptr = {0: 0}
        sentinel_cursor = TACTIC_SENTINEL_BASE

        def ensure_handle(handle):
            nonlocal sentinel_cursor
            if handle not in self.tactic_handle_to_ptr:
                ptr = sentinel_cursor
                sentinel_cursor += 0x20
                self.tactic_handle_to_ptr[handle] = ptr
                self.tactic_ptr_to_handle[ptr] = handle
            return self.tactic_handle_to_ptr[handle]

        entries = []
        if mode == 'real':
            if not self.real_tactic_ptrs:
                raise RuntimeError('Real tactics not loaded')
            begin, end, cap = self.real_tactic_vec
            self.put(0x4a902b18, begin)
            self.put(0x4a902b1c, end)
            self.put(0x4a902b20, cap)
            for idx, (ptr, name) in enumerate(zip(self.real_tactic_ptrs, self.real_tactic_names)):
                handle = idx + 1
                self.tactic_ptr_to_handle[ptr] = handle
                self.tactic_handle_to_ptr[handle] = ptr
                entries.append((name, handle))
        elif mode == 'custom':
            custom_entries = list(custom_entries or [])
            cursor = TACTIC_CUSTOM_BASE
            vec_addr = cursor
            # Allocate extra 4 bytes after vector end for 4a42dd44 pre-increment read.
            cursor += (len(custom_entries) + 2) * 4
            cursor = (cursor + 15) & ~15
            ptrs = []
            for name, handle in custom_entries:
                if handle == 0:
                    raise RuntimeError('Custom ARM tactic object pointer cannot be NULL; test handle=0 directly in C')
                tp = cursor
                cursor += 0x40
                raw = name.encode()
                sp = cursor
                cursor += max(len(raw) + 1, 8)
                cursor = (cursor + 15) & ~15
                self.uc.mem_write(sp, raw + b'\x00')
                self.put(tp + 8, sp)
                self.put(tp + 12, sp + len(raw))
                self.put(tp + 16, sp + max(len(raw) + 1, 8))
                self.tactic_ptr_to_handle[tp] = handle
                self.tactic_handle_to_ptr[handle] = tp
                ptrs.append(tp)
                entries.append((name, handle))
            for idx, tp in enumerate(ptrs):
                self.put(vec_addr + 4 * idx, tp)
            self.put(vec_addr + 4 * len(ptrs), 0)
            self.put(0x4a902b18, vec_addr if ptrs else 0)
            self.put(0x4a902b1c, (vec_addr + 4 * len(ptrs)) if ptrs else 0)
            self.put(0x4a902b20, (vec_addr + 4 * len(ptrs)) if ptrs else 0)
        else:
            raise RuntimeError(f'Unknown tactic setup mode: {mode}')

        fb_ptr = ensure_handle(fallback_handle) if fallback_handle else 0
        self.put(0x4a902b24, fb_ptr)

        self.tactic_ai_addrs = []
        self.tactic_write_addrs = {}
        for actor, init_h in enumerate(initial_handles):
            ai = TACTIC_AI_BASE + 0x200 * actor
            self.put(0x10040000 + 0x1000 * actor + 0x634, ai)
            self.put(ai + 0x6c, ensure_handle(init_h))
            self.tactic_ai_addrs.append(ai)
            self.tactic_write_addrs[ai + 0x6c] = actor
        return entries

    def tactics_snapshot(self):
        out = []
        for ai in self.tactic_ai_addrs:
            ptr = self.read32(ai + 0x6c)
            if ptr not in self.tactic_ptr_to_handle:
                raise RuntimeError(f'Unexpected tactic pointer in Computer+0x6c: {ptr:#x}')
            out.append(self.tactic_ptr_to_handle[ptr])
        return out

    def trace_tactics(self):
        self.tactic_writes = []
        self.tactic_lookup_calls = 0

        def write(uc, access, address, size, value, context):
            actor = self.tactic_write_addrs.get(address)
            if actor is not None:
                if size != 4:
                    raise RuntimeError(f'Unexpected original tactic write size={size} actor={actor}')
                if value not in self.tactic_ptr_to_handle:
                    raise RuntimeError(f'Unexpected tactic pointer written: {value:#x}')
                self.tactic_writes.append([actor, self.tactic_ptr_to_handle[value]])

        def lookup(uc, pc, size, context):
            self.tactic_lookup_calls += 1

        return [
            self.uc.hook_add(UC_HOOK_MEM_WRITE, write, begin=TACTIC_AI_BASE, end=TACTIC_AI_BASE + 0x400 - 1),
            self.uc.hook_add(UC_HOOK_CODE, lookup, begin=0x4a42dcf4, end=0x4a42dcf4),
        ]
