"""Complete 0x4a485020 with genuine getters/copy and downstream event matcher.

ModelObject/ModelAnimation/physics/Move fields are borrowed typed fixtures;
all called ARM code is unchanged. This is not 0x4a4853d0 or 0x4a4884f0.
new/delete retain the existing bounded, non-reusing allocator adapter.
"""
import struct

from unicorn import UC_HOOK_CODE, UC_HOOK_MEM_WRITE

from sf2_move_event_animation_oracle import OriginalMoveEventAnimation, EVENT, EVENT_MODEL

BASE = 0x33000000
META = (0x118, 0x12c, 0x104, 0x140)  # Me, Enemy, Parent, Child
BOUNDARIES = {
    'prepare_names': 0x4a485020, 'model_physics': 0x4a495bbc,
    'physics_active': 0x4a49f934, 'physics_names': 0x4a495bc4,
    'model_move': 0x4a495ba0, 'animation_move': 0x4a44efd8,
    'move_names': 0x4a46b32c, 'data_reference': 0x4a495ad8,
    'word_260': 0x4a495f4c, 'word_264': 0x4a495f54, 'names_copy': 0x4a410f08,
    'event_matcher': 0x4a488368, 'animation_matcher': 0x4a487fcc,
    'names_intersect': 0x4a484ab0,
}


class OriginalMoveContextAnimation(OriginalMoveEventAnimation):
    CTX_SIZE = 0x160

    def __init__(self):
        super().__init__()
        self.uc.mem_map(BASE, 0x20000)
        self.prepare_hits = dict.fromkeys(BOUNDARIES, 0)
        for name, address in BOUNDARIES.items():
            self.uc.hook_add(UC_HOOK_CODE, self._count_prepare, user_data=name, begin=address, end=address)
        self.uc.hook_add(UC_HOOK_MEM_WRITE, self._write_data, begin=self.CTX, end=self.CTX + self.CTX_SIZE - 1)
        self.prepare_code = self._prepare_code()
        self.record_data = False

    def _count_prepare(self, uc, address, size, name):
        if self.tracing:
            self.prepare_hits[name] += 1

    def _prepare_code(self):
        ranges = [(0x4a485020, 0x4a4852d0), (0x4a495bbc, 0x4a495bcc),
                  (0x4a495ba0, 0x4a495ba8), (0x4a49f934, 0x4a49f93c),
                  (0x4a44efd8, 0x4a44efe0), (0x4a46b32c, 0x4a46b334),
                  (0x4a495ad8, 0x4a495ae0), (0x4a495f4c, 0x4a495f5c)]
        return b''.join(bytes(self.uc.mem_read(lo, hi - lo)) for lo, hi in ranges)

    def _write_data(self, uc, access, address, size, value, _):
        if self.record_data and self.data_address <= address < self.data_address + 20:
            self.data_writes.append((address - self.data_address, size, value))

    def names(self, slot):
        field = self.CTX + 0x20 + slot * 12
        begin, end = self.read32(field), self.read32(field + 4)
        if end < begin or (end - begin) % 12:
            raise RuntimeError('bad prepared string vector')
        return [self.cpp_string(self.read32(p), self.read32(p + 4)) for p in range(begin, end, 12)]

    def prepare(self, slot, model):
        """Leave context in place between calls. model None is genuine NULL.
        Ignored physics/Move vectors are poison rather than fabricated lists.
        """
        self.uc.mem_write(BASE, b'\x5a' * 0x20000)
        obj, phys, anim, move = BASE, BASE + 0x1000, BASE + 0x2000, BASE + 0x3000
        cursor = [BASE + 0x4000]

        def vector(address, names):
            rows = []
            for text in names:
                p = cursor[0]
                self.uc.mem_write(p, text + b'\0')
                cursor[0] = (p + len(text) + 4) & ~3
                rows.append(struct.pack('<3I', p, p + len(text), p + len(text) + 1))
            data = b''.join(rows)
            p = cursor[0]
            self.uc.mem_write(p, data)
            cursor[0] += max(len(data), 4)
            self.uc.mem_write(address, struct.pack('<3I', p, p + len(data), p + len(data)))

        if model is not None:
            self.uc.mem_write(obj + 0x628, struct.pack('<3I', phys, 0x5a5a5a5a, anim))
            self.uc.mem_write(phys + 0x24, bytes([model['active']]))
            if model['active']:
                vector(phys + 0x28, model['physics_names'])
            else:
                self.uc.mem_write(anim + 0x20, struct.pack('<I', move if model['move_names'] is not None else 0))
                if model['move_names'] is not None:
                    vector(move + 0xa8, model['move_names'])
            self.uc.mem_write(obj + 0x260, struct.pack('<2I', *model['words']))
        before_source = bytes(self.uc.mem_read(BASE, 0x20000))
        before_ctx = bytes(self.uc.mem_read(self.CTX, self.CTX_SIZE))
        self.data_address = self.CTX + META[slot]
        before_data = bytes(self.uc.mem_read(self.data_address, 20))
        if self._prepare_code() != self.prepare_code:
            raise RuntimeError('original preparation code changed')
        self.data_writes = []
        self.record_data = True
        try:
            self._run(0x4a485020, self.CTX + 0x20 + slot * 12, self.data_address, obj if model else 0)
        finally:
            self.record_data = False
        if bytes(self.uc.mem_read(BASE, 0x20000)) != before_source:
            raise RuntimeError('borrowed model/physics/Move modified')
        after_ctx = bytes(self.uc.mem_read(self.CTX, self.CTX_SIZE))
        allowed = set(range(0x20 + slot * 12, 0x20 + (slot + 1) * 12))
        allowed.update(META[slot] + off + k for off in (0, 8, 16) for k in range(4))
        if any(a != b and k not in allowed for k, (a, b) in enumerate(zip(before_ctx, after_ctx))):
            raise RuntimeError('context write outside selected names and data fields')
        if model is None and after_ctx != before_ctx:
            raise RuntimeError('NULL model wrote context')
        data = bytes(self.uc.mem_read(self.data_address, 20))
        if data[4:8] + data[12:16] != before_data[4:8] + before_data[12:16]:
            raise RuntimeError('reserved data words overwritten')
        writes = [(offset, size) for offset, size, _ in self.data_writes]
        if writes != ([(16, 4), (0, 4), (8, 4)] if model else []):
            raise RuntimeError(f'data store order: {writes}')
        return dict(names=self.names(slot), data=struct.unpack('<5I', data), writes=writes)

    def match_prepared(self, spec, parent):
        if self._animation_code() != self.animation_code or self._event_code() != self.event_code:
            raise RuntimeError('original event matcher code changed')
        self.uc.mem_write(EVENT_MODEL, b'\x5a' * 0x700)
        self.uc.mem_write(EVENT_MODEL + 0x620, struct.pack('<I', parent))
        self.uc.mem_write(EVENT, struct.pack('<5I', EVENT_MODEL, 0x5a5a5a5a, 0, 0, spec['type']))
        before = self._guard(((spec['address'], 0x40), (EVENT, 0x20), (EVENT_MODEL, 0x700)))
        names = [self.names(k) for k in range(4)]
        value = self._run(0x4a488368, 0x5a5a5a58, spec['address'], self.CTX, EVENT)
        if before != self._guard(((spec['address'], 0x40), (EVENT, 0x20), (EVENT_MODEL, 0x700))):
            raise RuntimeError('matcher modified prepared context or inputs')
        if names != [self.names(k) for k in range(4)]:
            raise RuntimeError('matcher modified prepared names')
        return value
