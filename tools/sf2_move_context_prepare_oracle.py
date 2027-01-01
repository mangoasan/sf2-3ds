"""4853d0 from its real entry to return, Fight=NULL, enemy=NULL.

Base ModelObject vtable, real controller constructor/publish, encoded health
setter/getter and all other callees execute unchanged. Model/attribute/
animation/physics/item fields and relation vectors are explicit fixtures.
No getter, virtual method or Subject is replaced. The inherited bounded
allocator adapter is not a lifecycle/memory-budget proof.
"""
import struct
from unicorn import UC_HOOK_CODE, UC_HOOK_MEM_WRITE
from sf2_move_context_animation_oracle import OriginalMoveContextAnimation, BASE, META, BOUNDARIES as NAMES

BOUNDARIES = dict(NAMES, prepare=0x4a4853d0, fight=0x4a40b268, enemy=0x4a495b08,
    relations=0x4a496700, sign=0x4a44efb0, publish_model=0x4a495bb0,
    publish=0x4a48cda0, intervals_model=0x4a495ba8, intervals=0x4a44efd0,
    player=0x4a495b88, base_virtual=0x4a494070, physics_model=0x4a495af0,
    physics_frame=0x4a49f91c, health=0x4a6d540c, decode=0x4a27cd54,
    ranged=0x4a497390, magic_count=0x4a496e14, raid_count=0x4a49704c,
    animation_model=0x4a495ae8, frame=0x4a44ed7c)


class OriginalMoveContextPrepare(OriginalMoveContextAnimation):
    def __init__(self):
        super().__init__()
        self.full_hits = dict.fromkeys(BOUNDARIES, 0)
        for name, address in BOUNDARIES.items():
            self.uc.hook_add(UC_HOOK_CODE, self._full_count, user_data=name, begin=address, end=address)
        self.uc.hook_add(UC_HOOK_MEM_WRITE, self._full_store, begin=self.CTX, end=self.CTX + 0x15f)
        self.full_record = False
        self.full_code = self.code_bytes()

    def code_bytes(self):
        return b''.join(bytes(self.uc.mem_read(a, n)) for a, n in
            ((0x4a4853d0, 1120), (0x4a27cd54, 332), (0x4a495bb0, 12),
             (0x4a48cda0, 912), (0x4a494070, 8))) + self._prepare_code()

    def _full_count(self, uc, address, size, name):
        if self.tracing:
            self.full_hits[name] += 1
            if self.full_record:
                self.timeline.append(('call', name))

    def _full_store(self, uc, access, address, size, value, _):
        if self.full_record:
            self.timeline.append(('store', address - self.CTX, size))

    def put32(self, p, v):
        self.uc.mem_write(p, struct.pack('<I', v & 0xffffffff))

    @staticmethod
    def obj(i):
        return BASE + i * 0x4000

    def initialize_models(self, ctx, key=0x12345678):
        self.put_context(ctx)
        self.uc.mem_write(BASE, b'\x5a' * 0x20000)
        self.put32(0x4a902364, 0)
        self.put32(0x4a8fbe38, 1)
        self.put32(0x4a8fbe30, key)
        self.put32(0x4a8fbe34, 0)
        self.call(0x4a48dcc0, BASE + 0x4fc)
        for off, orient in ((0x24, 0), (0x68, 255)):
            self.uc.mem_write(BASE + 0x4fc + off + 0x24, struct.pack('<6I', *range(11 + off, 17 + off)))
            self.uc.mem_write(BASE + 0x4fc + off + 0x40, bytes([orient]))

    def update_models(self, rows, parent, children):
        """Keep the destination and input history alive across updates."""
        self.cursor = BASE + 0x14000
        def take(data):
            p = self.cursor
            self.uc.mem_write(p, data)
            self.cursor = (p + max(4, len(data)) + 3) & ~3
            if self.cursor > BASE + 0x20000:
                raise RuntimeError('model fixture storage exhausted')
            return p
        def vector(address, texts):
            strings = []
            for t in texts:
                p = take(t + b'\0')
                strings.append(struct.pack('<3I', p, p + len(t), p + len(t) + 1))
            raw = b''.join(strings); p = take(raw)
            self.uc.mem_write(address, struct.pack('<3I', p, p + len(raw), p + len(raw)))
        encoded = []
        for i, row in enumerate(rows):
            obj = self.obj(i); attr, anim, phys, move = (obj + k for k in (0x1000, 0x2000, 0x3000, 0x3400))
            self.put32(obj, 0x4a8d1680)
            self.put32(obj + 0x1e4, 0)
            self.put32(obj + 0x1f4, attr)
            self.put32(obj + 0x620, self.obj(parent) if i == 0 and parent is not None else 0)
            self.put32(obj + 0x628, phys); self.put32(obj + 0x630, anim)
            self.put32(obj + 0x260, row['words'][0]); self.put32(obj + 0x264, row['words'][1])
            self.put32(obj + 0x188, row['remaining_bits'])
            self.put32(obj + 0x210, row['stage'])
            self.uc.mem_write(obj + 0x214, bytes([row['check']]))
            self.put32(obj + 0x6f0, row['bullets'][0]); self.put32(obj + 0x6f4, row['bullets'][1])
            self.put32(attr + 0xfc, row['max_bits']); self.put32(attr + 0x100, row['end'])
            self.uc.mem_write(attr + 0x104, bytes([row['won'], row['over']]))
            self.uc.mem_write(attr + 0x8d, bytes([row['player']]))
            self.call(0x4a27ca8c, attr + 0x1a8, row['health_bits'])
            encoded.append(bytes(self.uc.mem_read(attr + 0x1a8, 8)))
            item = obj + 0x3800 if row['ranged'] is not None else 0
            self.put32(attr + 0xe4, item)
            if item:
                text = row['ranged']; p = take(text + b'\0')
                self.uc.mem_write(item + 0x7c, struct.pack('<3I', p, p + len(text), p + len(text) + 1))
            self.uc.mem_write(anim + 0x50, bytes([row['latch']]))
            self.uc.mem_write(anim + 0x54, bytes([row['sign'] & 255]))
            self.put32(anim + 0x5c, row['frame'])
            self.uc.mem_write(phys + 0x24, bytes([row['active']]))
            self.put32(phys + 0x34, row['physics_frame'])
            vector(phys + 0x28, row['physics_names'])
            self.put32(anim + 0x20, move if row['move_names'] is not None else 0)
            if row['move_names'] is not None: vector(move + 0xa8, row['move_names'])
            objects = []
            for text, kind in row['intervals']:
                p = take(bytes(32)); name = take(text + b'\0')
                self.uc.mem_write(p + 0xc, struct.pack('<2I', name, name + len(text)))
                self.put32(p + 0x18, kind); objects.append(p)
            raw = struct.pack('<' + 'I' * len(objects), *objects); p = take(raw)
            self.uc.mem_write(anim + 8, struct.pack('<3I', p, p + len(raw), p + len(raw)))
        raw = struct.pack('<' + 'I' * len(children), *(self.obj(i) for i in children)); p = take(raw)
        self.uc.mem_write(BASE + 0x274, struct.pack('<3I', p, p + len(raw), p + len(raw)))
        return encoded

    def input_step(self, operation, key=0):
        self.call(dict(press=0x4a48d354, release=0x4a48c9d4, tick=0x4a48d124)[operation], BASE + 0x4fc, key)

    def published(self):
        p = BASE + 0x564
        return self.read_info(p) + [list(struct.unpack('<6I', self.uc.mem_read(p + 0x24, 24))),
                                    self.uc.mem_read(p + 0x40, 1)[0]]

    def prepare_full(self):
        if self.code_bytes() != self.full_code: raise RuntimeError('original preparation code modified')
        before = bytes(self.uc.mem_read(self.CTX, self.CTX_SIZE))
        sources = bytes(self.uc.mem_read(BASE, 0x20000))
        self.timeline = []; self.full_record = True
        try: self._run(0x4a4853d0, 0x5a5a5a58, self.CTX, BASE)
        finally: self.full_record = False
        after = bytes(self.uc.mem_read(self.CTX, self.CTX_SIZE))
        # Exact success-path write sites (names may be retained).
        allowed = set(range(0, 4)) | set(range(8, 20)) | set(range(0x6c, 0x7c))
        allowed |= set(range(0x80, 0x84)) | set(range(0x8c, 0xc8)) | set(range(0xf8, 0x104))
        for slot in range(4):
            allowed |= set(range(0x20 + slot * 12, 0x2c + slot * 12))
            allowed |= {META[slot] + off + k for off in (0, 8, 16) for k in range(4)}
        if any(a != b and k not in allowed for k, (a, b) in enumerate(zip(before, after))):
            raise RuntimeError('preparation changed an unwritten field')
        final = bytes(self.uc.mem_read(BASE, 0x20000))
        if sources[:0x564] != final[:0x564] or sources[0x5a4:] != final[0x5a4:]:
            raise RuntimeError('preparation changed model fields outside published KeyInfo')
        return after, self.timeline
