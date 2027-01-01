"""Repeated evaluation of the same original parsed interpreter tree."""
import struct
from unicorn import UC_HOOK_CODE
from unicorn.arm_const import UC_ARM_REG_R1, UC_ARM_REG_PC, UC_ARM_REG_LR
from sf2_string_oracle import OriginalStrings
from sf2_attack_assets import guest_string


class OriginalPersistent(OriginalStrings):
    def begin(self,expression):
        self.rewind();self.actors((),0xffffffff,(0x3f800000,0x40000000,0))
        self.string(0x10008200,expression)
        self.call(0x4a208c78,0x10009000)
        self.call(0x4a20c18c,0x10009000,0x10008200)
        self.uc.mem_write(0x10009200,struct.pack('<3I',0x10008900,0x10009600,0))
        self.uc.mem_write(0x10009010,struct.pack('<I',0x10009200))

    def step(self,variables):
        pointers=[]
        for i,(name,value) in enumerate(variables):
            pair=0x10022000+i*24
            self.string(pair,name);self.string(pair+12,value);pointers.append(pair)
        if pointers:self.uc.mem_write(0x10024000,struct.pack(f'<{len(pointers)}I',*pointers))
        self.uc.mem_write(0x10009014,struct.pack('<3I',0x10024000,0x10024000+4*len(pointers),0x10024000+4*len(pointers)))
        trace=[]
        def query(uc,address,size,context):
            args=uc.reg_read(UC_ARM_REG_R1);node=self.read32(args+4)
            start,end=self.read32(node+0x50),self.read32(node+0x54)
            trace.append([guest_string(self,node+0x20),guest_string(self,node+0x38),
                [guest_string(self,self.read32(p)+8) for p in range(start,end,4)],guest_string(self,self.read32(args+8))])
            uc.reg_write(UC_ARM_REG_PC,uc.reg_read(UC_ARM_REG_LR))
        hook=self.uc.hook_add(UC_HOOK_CODE,query,begin=0x10009600,end=0x10009600)
        try: result=guest_string(self,self.call(0x4a20e7dc,0x10009000))
        finally:self.uc.hook_del(hook)
        return result,trace
