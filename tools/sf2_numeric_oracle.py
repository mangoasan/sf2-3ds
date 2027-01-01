"""Actual numeric RPN and query execution in the original ARM image."""
import struct

from unicorn import UC_HOOK_CODE
from unicorn.arm_const import UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_PC, UC_ARM_REG_LR
from sf2_perk_assets import OriginalPerks
from sf2_attack_assets import guest_string


class OriginalNumeric(OriginalPerks):
    def __init__(self):
        super().__init__()
        # _calloc_r, required by genuine newlib dtoa used by ostream. This is
        # an allocation adapter, never a free/realloc adapter.
        self.uc.hook_add(UC_HOOK_CODE, self.calloc, begin=0x4a7910ac, end=0x4a7910ac)
        self.uc.mem_write(0x4a8f02a4, bytes(4))
        self.call(0x4a77537c)
        self.string(0x10008000, '')
        self.call(0x4a21732c, 0x10008100, 0x10008000)
        self.environment()
        self.checkpoint()
        self.saved_memory.append((0x10008000, bytes(self.uc.mem_read(0x10008000, 0x1000))))

    def calloc(self, uc, address, size, context):
        count = uc.reg_read(UC_ARM_REG_R1) * uc.reg_read(UC_ARM_REG_R2)
        if count > 0x100000:
            raise RuntimeError('numeric calloc limit exceeded')
        result = self.heap
        self.heap = (self.heap + max(1, count) + 15) & ~15
        if self.heap > 0x22000000:
            raise RuntimeError('numeric calloc arena exhausted')
        uc.mem_write(result, bytes(count))
        self.allocations.append(count)
        uc.reg_write(UC_ARM_REG_R0, result)
        uc.reg_write(UC_ARM_REG_PC, uc.reg_read(UC_ARM_REG_LR))

    def string(self, holder, text):
        self.uc.mem_write(0x10018000, text.encode() + b'\0')
        self.call(0x4a003a98, holder, 0x10018000, 0)

    def number(self, expression):
        self.string(0x10008000, expression)
        valid = self.call(0x4a214614, 0x10008100, 0x10008000)
        error = self.call(0x4a210b8c, 0x10008100)
        if not valid or error:
            raise ValueError(f'original RPN parse failed {expression!r}: {valid}/{error}')
        lo = self.call(0x4a210508, 0x10008100)
        hi = self.uc.reg_read(UC_ARM_REG_R1)
        return struct.pack('<II', lo, hi)

    def operation(self, address, arguments):
        self.uc.mem_write(0x10010000, struct.pack(f'<{len(arguments)}d', *arguments))
        self.uc.mem_write(0x10008000, struct.pack('<3I', 0x10010000,
            0x10010000 + len(arguments) * 8, 0x10010000 + len(arguments) * 8))
        lo = self.call(address, 0x10008100, 0x10008000)
        hi = self.uc.reg_read(UC_ARM_REG_R1)
        return struct.pack('<II', lo, hi)

    def rpn_signature(self):
        from sf2_numeric_assets import OPS
        start, end = self.read32(0x1000812c), self.read32(0x10008130)
        result = []
        for p in range(start, end, 0x40):
            if self.read32(p + 0x18) == 0:
                result.append((0, bytes(self.uc.mem_read(p + 0x10, 8))))
            else:
                result.append((OPS[guest_string(self, p)], b''))
        return result

    def comparison(self, left, right, code):
        # Same double -> float narrowing as the caller 4a209958.
        def f32(value):
            try: return struct.pack('<f', value)
            except OverflowError: return struct.pack('<I', 0x7f800000 if value > 0 else 0xff800000)
        self.uc.mem_write(0x10010000, f32(left) + f32(right))
        return self.call(0x4a209258, 0x10010000, 0x10010004, code)

    def aspect(self, argument, settings):
        # Genuine argument conversion, pow, and fixed-7 formatter. Observe raw
        # binary32 only at the formatter entry; do not replace its body.
        self.string(0x10008308, argument)
        self.uc.mem_write(0x10008400, struct.pack('<I', 0x10008300))
        self.uc.mem_write(0x10008550, struct.pack('<2I', 0x10008400, 0x10008404))
        self.uc.mem_write(0x10008600, struct.pack('<3I', *settings))
        self.uc.mem_write(0x4a90cc30, struct.pack('<I', 0x10008600))
        self.string(0x10008700, 'unchanged')
        observed = []
        hook = self.uc.hook_add(UC_HOOK_CODE,
            lambda uc, a, n, c: observed.append(uc.reg_read(UC_ARM_REG_R1)),
            begin=0x4a155aa4, end=0x4a155aa4)
        try:
            self.call(0x4a6dcae0, 0, 0, 0x10008500, 0, 0x10008700)
        finally:
            self.uc.hook_del(hook)
        if len(observed) != 1:
            raise RuntimeError(f'Aspect formatter count: {observed}')
        return observed[0], guest_string(self, 0x10008700)

    def player(self, actors, me, enemy_argument, property_name):
        base = 0x10040000
        # Float masked-number uses its own key/guard, independent of Item's
        # int masked numbers. Execute both original setter AND getter.
        self.uc.mem_write(0x4a8fbe38, struct.pack('<I', 1))
        self.uc.mem_write(0x4a8fbe30, struct.pack('<2I', 0x12345678, 0))
        for i, values in enumerate(actors):
            parent, enemy, health, pain, gain, combo, magic, charge, converter, aspect, shock, disarm, player = values
            obj = base + i * 0x1000
            info = obj + 0x800
            self.uc.mem_write(obj, bytes(0x1000))
            def word(offset, value): self.uc.mem_write(obj + offset, struct.pack('<I', value))
            word(0x1f4, info)
            word(0x620, 0 if parent == 0xffffffff else base + parent * 0x1000)
            word(0x1e4, 0 if enemy == 0xffffffff else base + enemy * 0x1000)
            word(0x670, pain); word(0x254, gain); word(0x698, combo)
            word(0x6f0, magic); word(0x6ec, charge); word(0x6ac, converter); word(0x6b0, aspect)
            self.uc.mem_write(obj + 0x216, bytes([shock & 255]))
            self.uc.mem_write(obj + 0x660, bytes([disarm & 255]))
            self.uc.mem_write(info + 0x8d, bytes([player & 255]))
            self.call(0x4a27ca8c, info + 0x1a8, health)
        self.string(0x10008538, property_name)
        self.string(0x10008520, 'PlayerParameter')
        self.string(0x10008700, 'Enemy' if enemy_argument else 'Me')
        actor = 0 if me == 0xffffffff else base + me * 0x1000
        self.uc.mem_write(0x100089e8, struct.pack('<I', actor))
        self.uc.mem_write(0x10008800, struct.pack('<3I', 0, 0x10008500, 0x10008700))
        self.call(0x4a6e0360, 0x10008900, 0x10008800)
        return guest_string(self, 0x10008700)
