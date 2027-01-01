"""Genuine ARM oracle for ModelAnimation::play FUN_4a4511a4.

The unchanged original function runs on the pose-loop fixture (real
multi-file ModelScene Shadow/Kenji, real Subject with observers on
channels 0..4, real IntervalAnimation/Attack/Action objects) after the
genuine pose loop 0x4a44f800 has advanced the previous Move:

  4a4511a4  NULL Move -> return 0
  4a4511c8  +0x40 priority check (diagnostic 0x4a1d5570 only)
  4a451678  +0x7f: channel 3 for every active interval, +0x2c = +0x28
  4a45121c  start frame (resume: old Move +0x99, +0x6c, +0x60)
  4a451260  working container cleared (element destructors), +0x124
  4a451290  sign byte -> +0x54; +0x20, +0x60/+0x64 (clamp), +0x7d
  4a451528  empty source animation -> +0x50 = 0, return 0
  4a451348  0x4a46f764, 0x4a49d830, 0x4a48c444 x +0xc4, pivot +0x58/+0x5c
  4a4513dc  0x4a44d258 mirror, 0x4a44d520 align, +0x7e,
            0x4a44de08 or two copies of working frame 2
  4a4513fc  +0x118 resized to +0xc4 (0x4a4507b4 / element release)
  4a451468  counters, +0xa4/+0xb0/+0xbc, 0x4a44d034, channel 0, +0x40 = 0

Fixtures (written before entry, never replaced by hooks): the Move objects
(0x4a46ab60 loads the animation; +0x64/+0x74/+0x78/+0x94 MoveInfo/+0x98/
+0x99/+0xa4/+0xc4/+0xc8/+0xd8/+0xe4/+0xf0/+0xf1/+0x150/+0x168 are written
as the XML loader / finalizer 0x4a46b5a0 would), MoveInfo align fields as in
the verified 0x4a44d520 oracle, ModelAnimation +0x24/+0x40/+0x58/+0x5c/
+0x7e/+0x80/+0x84/+0x88/+0x90/+0x98/+0xcc/+0x118 and the Enemy (+0x48) /
Parent (+0x44) ModelAnimations owning only the fields 0x4a44d520 reads.
Diagnostic calls 0x4a1d5570 / 0x4a1d54f4 from the listed return addresses
are recorded and skipped (logging has no game state); any other diagnostic
or error path fails the oracle.
"""
import struct

from unicorn import UC_HOOK_CODE
from unicorn.arm_const import UC_ARM_REG_LR, UC_ARM_REG_PC, UC_ARM_REG_R0, UC_ARM_REG_R1

from sf2_pose_loop_oracle import OriginalPoseLoopOracle

PLAY = 0x4a4511a4
PLAY_RANGE = (0x4a4511a4, 0x4a4518c4)
PLAY_BOUNDARIES = {
    'play': PLAY,
    'priority_getter': 0x4a46be80,
    'looped_getter': 0x4a46c46c,
    'animation_getter': 0x4a46cd14,
    'working_frames': 0x4a46f764,
    'node_flags_restore': 0x4a49d830,
    'node_flags_clear': 0x4a48c444,
    'node_count_getter': 0x4a46a780,
    'mirror': 0x4a44d258,
    'align': 0x4a44d520,
    'seed_history': 0x4a44de08,
    'curve_resize': 0x4a4507b4,
    'keep_velocity_getter': 0x4a46c22c,
    'velocity_getter': 0x4a46c1fc,
    'acceleration_getter': 0x4a46c214,
    'target_offset': 0x4a44d034,
    'subject_notify': 0x4a202560,
    'frame_copy': 0x4a7a8e80,
}
DIAGNOSTICS = {
    0x4a451210: 'priority_conflict',
    0x4a4518a0: 'sign_value',
    0x4a45153c: 'empty_animation',
    0x4a451724: 'pivot_none',
    0x4a44d318: 'mirror_nodes_not_found',
}
FOREIGN_PRIORITY = 0x1004ff00


class OriginalModelAnimationPlay(OriginalPoseLoopOracle):
    NEW_MOVE = 0x1004a000
    NEW_INFO = 0x1004a200
    NEW_IV_PTRS = 0x1004a400
    NEW_ACT_PTRS = 0x1004a800
    STRINGS = 0x1004ac00
    ENEMY_PB = 0x1004b000
    ACTOR_MODELS = {'enemy': 0x1004b200, 'parent': 0x1004e000}
    ACTOR_PTRS = {'enemy': 0x1004b400, 'parent': 0x1004e200}
    ACTOR_NODES = {'enemy': 0x1004c000, 'parent': 0x1004f000}
    STUB_CH0 = 0x10049040

    def __init__(self):
        super().__init__()
        self.uc.mem_write(self.STUB_CH0, b'\x1e\xff\x2f\xe1' * 4)  # real ARM `bx lr`
        self.uc.hook_add(UC_HOOK_CODE, self._on_ch0, begin=self.STUB_CH0, end=self.STUB_CH0)
        self.play_hits = dict.fromkeys(PLAY_BOUNDARIES, 0)
        for name, address in PLAY_BOUNDARIES.items():
            self.uc.hook_add(UC_HOOK_CODE, self._count_play, user_data=name, begin=address, end=address)
        self.play_code = bytes(self.uc.mem_read(PLAY_RANGE[0], PLAY_RANGE[1] - PLAY_RANGE[0]))
        self.diagnostics = []
        self.move_ids = {0: 0}
        self.string_cursor = self.STRINGS

    def _count_play(self, uc, address, size, name):
        self.play_hits[name] += 1

    def error(self, uc, address, size, context):
        lr = uc.reg_read(UC_ARM_REG_LR)
        if address in (0x4a1d5570, 0x4a1d54f4) and lr in DIAGNOSTICS:
            expected = 0x4a1d54f4 if DIAGNOSTICS[lr] == 'pivot_none' else 0x4a1d5570
            if address != expected:
                raise RuntimeError(f'diagnostic {DIAGNOSTICS[lr]} through {address:#x}')
            self.diagnostics.append(DIAGNOSTICS[lr])
            uc.reg_write(UC_ARM_REG_PC, lr)
            return
        raise RuntimeError(f'original error path {address:#x}, LR={lr:#x}')

    def _on_ch0(self, uc, address, size, ctx):
        if uc.reg_read(UC_ARM_REG_R0) != self.CONTEXT_ADDR:
            raise RuntimeError('ch0 bad this pointer')
        self.events.append((
            0, self.move_ids[uc.reg_read(UC_ARM_REG_R1)], (),
            uc.mem_read(self.PB_ADDR + 0x50, 1)[0],
            uc.mem_read(self.PB_ADDR + 0x51, 1)[0],
            uc.mem_read(self.PB_ADDR + 0x52, 1)[0],
        ))

    def register_ch0(self):
        """Channel 0 thunk on the genuine Subject (0x4a2025c4), after begin_pose_loop."""
        self.uc.mem_write(self.MEMBER_ADDR, struct.pack('<3I', self.CONTEXT_ADDR + 0x114, self.STUB_CH0, 0xfffffdd8))
        self.call(0x4a2025c4, self.PB_ADDR, 0, self.MEMBER_ADDR)

    def _cpp_string(self, text):
        raw = text.encode() + b'\0'
        address = self.string_cursor
        self.uc.mem_write(address, raw)
        self.string_cursor = (address + len(raw) + 3) & ~3
        return struct.pack('<3I', address, address + len(raw) - 1, address + len(raw))

    def node_names(self):
        names = []
        for node in self.model_node_addrs:
            header = self.read32(node + 0x24)
            begin, end = self.read32(header), self.read32(header + 4)
            names.append(bytes(self.uc.mem_read(begin, end - begin)).decode())
        return names

    def scene_pairs(self):
        begin, end = struct.unpack('<2I', self.uc.mem_read(self.SCENE_ADDR + 0x7c, 8))
        return [struct.unpack('<2I', self.uc.mem_read(p, 8)) for p in range(begin, end, 8)]

    def write_move(self, address, info, fields, align, names):
        """Fill Move fields that 0x4a4511a4 and its callees read (animation already loaded)."""
        m = address
        self.uc.mem_write(m + 0x64, struct.pack('<H', fields['mid']))
        self.uc.mem_write(m + 0x68, struct.pack('<I', fields.get('priority', 0)))
        self.uc.mem_write(m + 0x7c, struct.pack('<I', 0))
        self.uc.mem_write(m + 0x74, struct.pack('<I', fields['first']))
        self.uc.mem_write(m + 0x78, bytes([fields['end'] & 0xff]))
        self.uc.mem_write(m + 0x94, struct.pack('<I', info))
        self.uc.mem_write(m + 0x98, bytes([fields['no_wall'] & 1, fields['physics'] & 1]))
        self.uc.mem_write(m + 0xa4, bytes([fields['inherit'] & 1]))
        self.uc.mem_write(m + 0x144, bytes(4))
        frames = self.read32(m + 0x16c)
        points = 0
        if self.read32(frames + 4) != self.read32(frames + 8):  # finalizer: points of frame 0
            f0 = self.read32(frames + 4)
            points = (self.read32(f0 + 8) - self.read32(f0 + 4)) // 12
        self.uc.mem_write(m + 0xc4, struct.pack('<I', points))
        self.uc.mem_write(m + 0xc8, struct.pack('<I', fields.get('priority_ref', 0)))
        self.uc.mem_write(m + 0xd8, struct.pack('<6f', *fields['velocity'], *fields['acceleration']))
        self.uc.mem_write(m + 0xf0, bytes([fields['keep_velocity'] & 1, fields['looped'] & 1]))
        anchor = fields['anchor']
        if anchor is None:
            self.uc.mem_write(m + 0x150, bytes(12))
            self.uc.mem_write(m + 0x168, b'\x01')
        else:
            self.uc.mem_write(m + 0x150, self._cpp_string(anchor))
            self.uc.mem_write(m + 0x168, b'\x00')
        raw = bytearray(self.uc.mem_read(info, 0xc0))
        for offset, key in ((0x68, 'source_type'), (0x6c, 'target_type'), (0x70, 'source_node'),
                            (0x74, 'source_mirror_node'), (0x78, 'target_node'), (0x7c, 'target_mirror_node'),
                            (0xac, 'source_player'), (0xb0, 'target_player')):
            struct.pack_into('<I', raw, offset, align[key])
        raw[0x84:0x87] = bytes(int(bool(align['axis_mask'] & bit)) for bit in (1, 2, 4))
        struct.pack_into('<2f', raw, 0xb4, align['shift_x'], align['shift_y'])
        raw[0x88:0x94] = self._cpp_string('Back' if align['source_wall_back'] else 'Front')
        raw[0x94:0xa0] = self._cpp_string('Back' if align['target_wall_back'] else 'Front')
        if align['shift_model_node'] != 0xffffffff:
            raw[0xa0:0xac] = self._cpp_string(names[align['shift_model_node']])
        else:
            raw[0xa0:0xac] = bytes(12)
        self.uc.mem_write(info, bytes(raw))

    def load_new_move(self, anim_bytes, iv_elements, act_elements):
        """Genuine 0x4a46ab60 + real Interval/Action objects for a second Move."""
        m = self.NEW_MOVE
        self.uc.mem_write(m, bytes(0x170))
        self.uc.mem_write(self.INPUT_ADDRESS, anim_bytes)
        self.call(0x4a46ab60, m, self.INPUT_ADDRESS, len(anim_bytes))
        self.uc.mem_write(self.NEW_INFO, bytes(0xc0))
        iv_addrs = self._parse_intervals_real(iv_elements)
        act_addrs = self._parse_actions_real(act_elements)
        if iv_addrs:
            self.uc.mem_write(self.NEW_IV_PTRS, struct.pack(f'<{len(iv_addrs)}I', *iv_addrs))
            end = self.NEW_IV_PTRS + 4 * len(iv_addrs)
            self.uc.mem_write(self.NEW_INFO + 0x28, struct.pack('<3I', self.NEW_IV_PTRS, end, end))
        if act_addrs:
            self.uc.mem_write(self.NEW_ACT_PTRS, struct.pack(f'<{len(act_addrs) + 1}I', *act_addrs, 0))
            end = self.NEW_ACT_PTRS + 4 * len(act_addrs)
            self.uc.mem_write(self.NEW_INFO + 0x4c, struct.pack('<3I', self.NEW_ACT_PTRS, end, end))
        return m

    def install_actor(self, slot, positions, previous, pivot, mirrored, alignment, walls, parent_shift=0.0):
        """Enemy/Parent ModelAnimation with only the fields 0x4a44d520 (and 0x4a44e874) read."""
        pb = self.ENEMY_PB if slot == 'enemy' else self.PARENT_PB_ADDR
        model, ptrs, base = self.ACTOR_MODELS[slot], self.ACTOR_PTRS[slot], self.ACTOR_NODES[slot]
        count = len(positions)
        nodes = []
        self.uc.mem_write(model, bytes(0x100))
        for i in range(count):
            node = base + i * 0x44
            block = bytearray(0x44)
            block[0xc:0x18] = struct.pack('<3f', *positions[i])
            block[0x18:0x24] = struct.pack('<3f', *previous[i])
            struct.pack_into('<I', block, 0x2c, i)
            self.uc.mem_write(node, bytes(block))
            nodes.append(node)
        self.uc.mem_write(ptrs, struct.pack(f'<{count}I', *nodes))
        self.uc.mem_write(model + 0x1c, struct.pack('<3I', ptrs, ptrs + 4 * count, ptrs + 4 * count))
        self.uc.mem_write(pb, bytes(0x130))
        self.uc.mem_write(pb + 0xdc, struct.pack('<I', model))
        self.uc.mem_write(pb + 0x58, struct.pack('<I', pivot if pivot != 0xffffffff else 0))
        self.uc.mem_write(pb + 0x5c, struct.pack('<I', nodes[pivot] if pivot != 0xffffffff else 0))
        self.uc.mem_write(pb + 0x7c, bytes([mirrored]))
        self.uc.mem_write(pb + 0x94, struct.pack('<f', parent_shift))
        self.uc.mem_write(pb + 0x98, struct.pack('<3f', *alignment))
        self.uc.mem_write(pb + 0xe0, struct.pack('<2f', *walls))
        self.uc.mem_write(self.PB_ADDR + (0x48 if slot == 'enemy' else 0x44), struct.pack('<I', pb))

    def remove_actor(self, slot):
        self.uc.mem_write(self.PB_ADDR + (0x48 if slot == 'enemy' else 0x44), bytes(4))

    def set_curve_count(self, count, samples=0):
        """+0x118 fixture: count element vectors; element storage of `samples` points."""
        base = self._alloc_guest(max(1, count) * 12)
        for i in range(count):
            if samples:
                data = self._alloc_guest(samples * 12)
                self.uc.mem_write(data, bytes(samples * 12))
                self.uc.mem_write(base + 12 * i, struct.pack('<3I', data, data + samples * 12, data + samples * 12))
            else:
                self.uc.mem_write(base + 12 * i, bytes(12))
        self.uc.mem_write(self.PB_ADDR + 0x118, struct.pack('<3I', base, base + 12 * count, base + 12 * count))

    def play(self, move, sign, seed, resume, frame):
        current = bytes(self.uc.mem_read(PLAY_RANGE[0], PLAY_RANGE[1] - PLAY_RANGE[0]))
        if current != self.play_code:
            raise RuntimeError('play code modified')
        self.events.clear()
        self.action_executions.clear()
        self.diagnostics = []
        result = self.call(PLAY, self.PB_ADDR, move, sign & 0xffffffff, seed & 0xffffffff,
                           resume & 0xff, frame & 0xffffffff)
        return result

    def state(self, interval_map):
        """ModelAnimation in the portable Sf2ModelAnimation shape plus working/nodes."""
        pb = self.PB_ADDR
        move = self.read32(pb + 0x20)
        step = bytes(self.uc.mem_read(pb + 0xa4, 40)) + bytes(self.uc.mem_read(pb + 0x124, 8)) + \
            bytes(self.uc.mem_read(pb + 0x53, 1)) + bytes(3)
        fields = [self.read32(pb + off) for off in (0x60, 0x64, 0x68, 0x6c, 0x70, 0x74, 0x78, 0x8c)]
        spans_begin, spans_end = self.read32(pb + 0x118), self.read32(pb + 0x11c)
        curve_count = (spans_end - spans_begin) // 12
        fields.append((self.read32(spans_begin + 4) - self.read32(spans_begin)) // 12 if curve_count else 0)
        fields += [
            struct.unpack('<H', self.uc.mem_read(move + 0x64, 2))[0],
            self.uc.mem_read(pb + 0x7d, 1)[0],
            self.uc.mem_read(move + 0x99, 1)[0],
            self.uc.mem_read(pb + 0x7f, 1)[0],
            self.uc.mem_read(pb + 0x50, 1)[0],
            self.uc.mem_read(pb + 0x51, 1)[0],
            self.uc.mem_read(pb + 0x52, 1)[0],
            int(any(e[0] == 1 for e in self.events)),
        ]
        parent = self.read32(pb + 0x44)
        wall = struct.pack(
            '<3i2I4f', struct.unpack('<b', self.uc.mem_read(pb + 0x54, 1))[0],
            *struct.unpack('<2i', self.uc.mem_read(pb + 0xd0, 8)),
            self.uc.mem_read(move + 0x98, 1)[0], int(bool(self.uc.mem_read(move + 0xa4, 1)[0] and parent)),
            *struct.unpack('<2f', self.uc.mem_read(pb + 0xe0, 8)),
            struct.unpack('<f', self.uc.mem_read(parent + 0x94, 4))[0] if parent else 0.0,
            struct.unpack('<f', self.uc.mem_read(pb + 0x94, 4))[0])

        def read_vec(off, mapper):
            b, e = struct.unpack('<2I', self.uc.mem_read(pb + off, 8))
            return [mapper[self.read32(p)] for p in range(b, e, 4)]

        active = read_vec(0x08, interval_map)
        ending = read_vec(0x14, interval_map)
        attacking = read_vec(0x28, self.edge_addr_to_idx)
        supp = self.suppressed + [0] * (8 - len(self.suppressed))
        tail = struct.pack('<5I8I', self.uc.mem_read(pb + 0x7c, 1)[0], len(active), len(ending), len(attacking),
                           len(self.suppressed), *supp)
        loop = step + struct.pack('<17I', *fields) + wall + tail
        node_index = {addr: i for i, addr in enumerate(self.model_node_addrs)}
        pivot_ptr = self.read32(pb + 0x5c)
        extras = struct.pack(
            '<5I', self.move_ids[move], self.move_ids[self.read32(pb + 0x24)],
            self.move_ids[self.read32(pb + 0x40)], self.read32(pb + 0x58),
            node_index[pivot_ptr] if pivot_ptr else 0xffffffff) + \
            bytes(self.uc.mem_read(pb + 0x98, 12)) + bytes(self.uc.mem_read(pb + 0x80, 12)) + \
            bytes(self.uc.mem_read(pb + 0xcc, 4)) + struct.pack('<I', curve_count) + \
            bytes([self.uc.mem_read(pb + 0x7e, 1)[0], self.uc.mem_read(pb + 0x90, 1)[0]]) + bytes(2)
        views_begin, views_end = self.read32(pb + 0xec), self.read32(pb + 0xf0)
        frames = (views_end - views_begin) // 12
        per = 0
        points = b''
        if frames:
            first_begin = self.read32(views_begin + 4)
            per = (self.read32(views_begin + 8) - first_begin) // 12
            for i in range(frames):
                b, e = self.read32(views_begin + 12 * i + 4), self.read32(views_begin + 12 * i + 8)
                if b != first_begin + i * per * 12 or e - b != per * 12:
                    raise RuntimeError('working views are not contiguous')
            points = bytes(self.uc.mem_read(first_begin, frames * per * 12))
        nodes = b''.join(bytes(self.uc.mem_read(n + 0x0c, 24)) + bytes(self.uc.mem_read(n + 0x38, 12))
                         for n in self.model_node_addrs)
        return {'loop': loop, 'animation': loop + extras, 'frames': frames, 'per': per, 'points': points,
                'nodes': nodes, 'active': active, 'ending': ending, 'attacking': attacking,
                'events': list(self.events), 'move': move}
