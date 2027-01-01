"""Actual string parser/evaluator, with observable query boundaries."""
import struct

from unicorn import UC_HOOK_CODE
from unicorn.arm_const import UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_PC, UC_ARM_REG_LR, UC_ARM_REG_D0
from sf2_numeric_oracle import OriginalNumeric
from sf2_attack_assets import guest_string


class OriginalStrings(OriginalNumeric):
    def actors(self, actors, me, settings):
        base = 0x10040000
        self.uc.mem_write(0x4a8fbe38, struct.pack('<I', 1))
        self.uc.mem_write(0x4a8fbe30, struct.pack('<2I', 0x12345678, 0))
        for i, row in enumerate(actors):
            parent, enemy, health, pain, gain, combo, magic, charge, converter, aspect, shock, disarm, player = row
            obj = base + i * 0x1000
            info = obj + 0x800
            self.uc.mem_write(obj, bytes(0x1000))
            def word(offset, value): self.uc.mem_write(obj + offset, struct.pack('<I', value))
            word(0x1f4, info)
            word(0x620, 0 if parent == 0xffffffff else base + parent * 0x1000)
            word(0x1e4, 0 if enemy == 0xffffffff else base + enemy * 0x1000)
            for offset, value in ((0x670,pain),(0x254,gain),(0x698,combo),(0x6f0,magic),
                                  (0x6ec,charge),(0x6ac,converter),(0x6b0,aspect)):
                word(offset,value)
            self.uc.mem_write(obj+0x216,bytes([shock & 255]))
            self.uc.mem_write(obj+0x660,bytes([disarm & 255]))
            self.uc.mem_write(info+0x8d,bytes([player & 255]))
            self.call(0x4a27ca8c,info+0x1a8,health)
        self.uc.mem_write(0x10008900,bytes(0x100))
        self.uc.mem_write(0x100089e8,struct.pack('<I',0 if me==0xffffffff else base+me*0x1000))
        self.uc.mem_write(0x10008600,struct.pack('<3I',*settings))
        self.uc.mem_write(0x4a90cc30,struct.pack('<I',0x10008600))

    def evaluate(self, expression, actors=(), me=0xffffffff, settings=(0x3f800000,0x40000000,0),
                 real_handlers=False, variables=()):
        self.rewind()
        self.actors(actors,me,settings)
        self.string(0x10008200,expression)
        self.call(0x4a208c78,0x10009000)
        self.call(0x4a20c18c,0x10009000,0x10008200)
        # Interpreter variables use exact keys, including '_'; genuine lookup.
        pointers=[]
        for i,(name,value) in enumerate(variables):
            pair=0x10020000+i*24
            self.string(pair,name);self.string(pair+12,value);pointers.append(pair)
        if pointers:
            self.uc.mem_write(0x10021000,struct.pack(f'<{len(pointers)}I',*pointers))
            self.uc.mem_write(0x10009014,struct.pack('<3I',0x10021000,0x10021000+4*len(pointers),
                                                  0x10021000+4*len(pointers)))
        self.uc.mem_write(0x10009200,struct.pack('<3I',0x10008900,
            0x4a6e0360 if real_handlers else 0x10009600,0))
        self.uc.mem_write(0x10009010,struct.pack('<I',0x10009200))
        trace=[]
        def query(uc,address,size,context):
            args=uc.reg_read(UC_ARM_REG_R1)
            node=self.read32(args+4)
            start,end=self.read32(node+0x50),self.read32(node+0x54)
            trace.append([guest_string(self,node+0x20),guest_string(self,node+0x38),
                [guest_string(self,self.read32(p)+8) for p in range(start,end,4)],
                guest_string(self,self.read32(args+8))])
            if not real_handlers:
                uc.reg_write(UC_ARM_REG_PC,uc.reg_read(UC_ARM_REG_LR))
        address=0x4a6e0360 if real_handlers else 0x10009600
        hook=self.uc.hook_add(UC_HOOK_CODE,query,begin=address,end=address)
        try:
            result=guest_string(self,self.call(0x4a20e7dc,0x10009000))
        finally:self.uc.hook_del(hook)
        return result,trace

    def format(self, value, precision=-1):
        self.rewind()
        if precision < 0:
            # Unlike the softfp RPN evaluator, this formatter takes double d0
            # and a hidden C++ result in r0. Confirmed by VMOV r2,r3,d0.
            self.uc.reg_write(UC_ARM_REG_D0,int.from_bytes(struct.pack('<d',value),'little'))
            self.call(0x4a20a604,0x10008700)
        else:
            bits=struct.unpack('<I',struct.pack('<f',value))[0]
            self.call(0x4a155aa4,0x10008700,bits,0,precision,0x20,1)
        return guest_string(self,0x10008700)
