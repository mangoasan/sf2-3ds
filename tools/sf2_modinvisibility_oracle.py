"""Genuine kind-15 ModInvisibility parser, 4a6fb1b8/4a700c34/4a40b17c/4a4a8b0c and real CCSprite::setVisible.

Game/libc/Cocos2d bodies execute unchanged ARM. Hooks observe parser defaults,
4a40b17c/4a4a8b0c/4a10335c calls and ordered writes to entry+0x4 and real
CCSprite (vtable 0x4a8b2af0) +0xdc/+0x111/+0x110; none supplies answers.
"""
import struct
from unicorn import UC_HOOK_CODE, UC_HOOK_MEM_WRITE
from unicorn.arm_const import UC_ARM_REG_R0
from sf2_addbullets_oracle import OriginalAddBullets

CCSPRITE_VTABLE = 0x4a8b2af0
VIS_BASE = 0x10360000


class OriginalModInvisibility(OriginalAddBullets):
    def build_actions(self, *args, **kwargs):
        defaults = []

        def observe(uc, pc, size, context):
            p = uc.reg_read(UC_ARM_REG_R0)
            defaults.append([
                self.read32(p + 0x10),
                self.uc.mem_read(p + 0x34, 1)[0],
                self.read32(p + 0x18),
            ])

        hook = self.uc.hook_add(UC_HOOK_CODE, observe, begin=0x4a6e7474, end=0x4a6e7474)
        try:
            rows = super().build_actions(*args, **kwargs)
        finally:
            self.uc.hook_del(hook)
        for row, p in zip(rows, self.actions[-len(rows):] if rows else []):
            if row['kind'] == 15:
                vt = self.read32(p)
                if vt != 0x4a8edb70 or self.read32(vt) != 0x4a6e2fbc or self.read32(vt + 4) != 0x4a6e34f0 or self.read32(vt + 8) != 0x4a6e7474:
                    raise RuntimeError(f'Kind 15 vtable/dtors/parser changed: {vt:#x}')
                if self.uc.mem_read(p + 0x34, 1)[0] != 1:
                    raise RuntimeError('Kind 15 retained byte changed')
        count = sum(row['kind'] == 15 for row in rows)
        if len(defaults) != count:
            raise RuntimeError(f'Kind 15 parser entry count mismatch: {len(defaults)} != {count}')
        for d in defaults:
            if d != [0, 1, 0]:
                raise RuntimeError(f'Kind 15 pre-parser defaults changed: {d}')
        return rows

    def setup_visibility(self, entries):
        """Build Fight+0x3d8 -> View -> SkeletonRenderer(+0x254) -> entries -> parts -> real CCSprite(0x4a8b2af0).

        Each entry is (actor_index_or_0xffffffff, visible_byte, [part, ...]).
        Each part is [(visible, batch_node, dirty, recursive_dirty), ...] of length 3
        in exact original 4a4a8b0c order (+0x138, +0x140, +0x13c).
        """
        self.uc.mem_write(VIS_BASE, bytes(0x18000))
        view = VIS_BASE
        renderer = view + 0x254  # 4a4ab314(view) -> 4a4a6f14(view+0x12c) -> view+0x12c+0x128
        self.put(0x10030000 + 0x3d8, view)  # 4a3f0fb4(fight + 0x28c) reads *(fight + 0x3d8)

        cursor = VIS_BASE + 0x1000
        self.vis_addresses = {}
        self.vis_entries = []

        entry_vec = cursor
        cursor += max(len(entries), 1) * 4
        cursor = (cursor + 15) & ~15

        entry_ptrs = []
        for e_idx, (actor, vis_byte, parts) in enumerate(entries):
            ep = cursor
            cursor += 0x40
            key = (0x10040000 + 0x1000 * actor + 0x3f8) if actor != 0xffffffff else (0x1037e000 + 0x10 * e_idx)
            self.put(ep, key)
            self.uc.mem_write(ep + 4, bytes([vis_byte & 255]))
            self.vis_addresses[ep + 4] = ['entry', e_idx, 'visible']

            part_vec = cursor
            cursor += max(len(parts), 1) * 4
            cursor = (cursor + 15) & ~15
            part_ptrs = []
            part_records = []
            for p_idx, sprites in enumerate(parts):
                pp = cursor
                cursor += 0x160
                sprite_addrs = []
                for s_idx, (s_vis, s_batch, s_dirty, s_rec) in enumerate(sprites):
                    sp = cursor
                    cursor += 0x200
                    self.put(sp, CCSPRITE_VTABLE)
                    self.uc.mem_write(sp + 0xdc, bytes([s_vis & 255]))
                    self.put(sp + 0x10c, 0x1037f000 if s_batch else 0)
                    self.uc.mem_write(sp + 0x110, bytes([s_dirty & 255]))
                    self.uc.mem_write(sp + 0x111, bytes([s_rec & 255]))
                    self.uc.mem_write(sp + 0x112, b'\x00')  # m_bHasChildren = 0
                    self.vis_addresses[sp + 0xdc] = ['sprite', e_idx, p_idx, s_idx, 'visible']
                    self.vis_addresses[sp + 0x110] = ['sprite', e_idx, p_idx, s_idx, 'dirty']
                    self.vis_addresses[sp + 0x111] = ['sprite', e_idx, p_idx, s_idx, 'recursive_dirty']
                    sprite_addrs.append(sp)
                # Exact 4a4a8b0c slot offsets: [0]=+0x138, [1]=+0x140, [2]=+0x13c
                self.put(pp + 0x138, sprite_addrs[0])
                self.put(pp + 0x140, sprite_addrs[1])
                self.put(pp + 0x13c, sprite_addrs[2])
                part_ptrs.append(pp)
                part_records.append(sprite_addrs)
            for idx, pp in enumerate(part_ptrs):
                self.put(part_vec + 4 * idx, pp)
            self.put(ep + 8, part_vec)
            self.put(ep + 12, part_vec + 4 * len(part_ptrs))
            self.put(ep + 16, part_vec + 4 * len(part_ptrs))
            entry_ptrs.append(ep)
            self.vis_entries.append((actor, ep, part_records))
        for idx, ep in enumerate(entry_ptrs):
            self.put(entry_vec + 4 * idx, ep)
        self.put(renderer + 0x128, entry_vec)
        self.put(renderer + 0x12c, entry_vec + 4 * len(entry_ptrs))
        self.put(renderer + 0x130, entry_vec + 4 * len(entry_ptrs))
        if cursor >= VIS_BASE + 0x18000:
            raise RuntimeError('Visibility fixture overflow')

    def visibility_snapshot(self):
        out = []
        for actor, ep, part_records in self.vis_entries:
            e_vis = self.uc.mem_read(ep + 4, 1)[0]
            parts = []
            for sprite_addrs in part_records:
                row = []
                for sp in sprite_addrs:
                    row.append([
                        self.uc.mem_read(sp + 0xdc, 1)[0],
                        int(self.read32(sp + 0x10c) != 0),
                        self.uc.mem_read(sp + 0x110, 1)[0],
                        self.uc.mem_read(sp + 0x111, 1)[0],
                    ])
                parts.append(row)
            out.append([actor, e_vis, parts])
        return out

    def trace_visibility(self):
        self.vis_writes = []
        self.vis_setvisible_calls = 0

        def write(uc, access, address, size, value, context):
            key = self.vis_addresses.get(address)
            if key is not None:
                if size != 1:
                    raise RuntimeError(f'Unexpected original visibility write size={size} key={key}')
                self.vis_writes.append(key + [value & 255])

        def call_sv(uc, pc, size, context):
            self.vis_setvisible_calls += 1

        return [
            self.uc.hook_add(UC_HOOK_MEM_WRITE, write, begin=VIS_BASE, end=VIS_BASE + 0x18000 - 1),
            self.uc.hook_add(UC_HOOK_CODE, call_sv, begin=0x4a10335c, end=0x4a10335c),
        ]
