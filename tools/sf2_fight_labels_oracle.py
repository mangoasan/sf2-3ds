"""Real ARM label prefixes to the atlas call, and a bounded ROUND layout slice.
No instruction patch, expression/predicate/getter substitution or graphics stubs.
Prefix starts at each function entry with empty previous label sprites. Ends
BEFORE 4a1870c4 (texture service); ROUND stops before creating its font.
Geometry enters 4a4007e8 with live borrowed CCNode/font nodes, ends 4a400844.
Real content-size/scale getters, measured font-width getter and position setters
run via their original vtables. It does not load/measure the original font.
"""
import struct
from unicorn import UC_HOOK_CODE
from unicorn.arm_const import (UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2,
    UC_ARM_REG_R4, UC_ARM_REG_R5, UC_ARM_REG_S16, UC_ARM_REG_SP, UC_ARM_REG_LR, UC_ARM_REG_PC)
from sf2_recovery import OriginalLoader, INPUT

PREFIXES = ((2,0x4a400268,False,0), (5,0x4a3fe6dc,True,0),
            (6,0x4a3ffa3c,False,1), (7,0x4a3ffa3c,False,0), (9,0x4a3feb88,True,0))
RANGES = ((0x4a400268,0x4a4009f0), (0x4a3fe6dc,0x4a3fe704),
          (0x4a3ffa3c,0x4a3ffc2c), (0x4a3feb88,0x4a3feba0), (0x4a4007e8,0x4a400844))

def bits(f): return struct.unpack('<I',struct.pack('<f',f))[0]

class OriginalFightLabels(OriginalLoader):
    def __init__(self):
        super().__init__(INPUT/'ShadowFight2.elf')
        self.uc.hook_add(UC_HOOK_CODE,lambda u,a,s,c:u.emu_stop(),begin=0x4a1870c4,end=0x4a1870c4)
        self.code=self.bytes()
    def bytes(self):
        return b''.join(bytes(self.uc.mem_read(a,b-a)) for a,b in RANGES)
    def start(self,at,end):
        self.reg32_write(UC_ARM_REG_SP,self.STACK)
        self.reg32_write(UC_ARM_REG_LR,self.STOP)
        self.uc.emu_start(at,end,count=200000)
        if self.reg32_read(UC_ARM_REG_PC)!=end: raise RuntimeError('Original boundary not reached')
        if self.bytes()!=self.code: raise RuntimeError('Original code changed')
    def prefix(self,row):
        kind,at,screen,argument=row
        self.heap=0x20000000
        self.uc.mem_write(self.OBJECT,bytes(0x2000))
        self.uc.mem_write(self.OBJECT,struct.pack('<I',0x4a8cdf28))
        self.uc.mem_write(self.OBJECT+0x1128,struct.pack('<I',self.OBJECT))
        self.reg32_write(UC_ARM_REG_R0,self.OBJECT+0x1000 if screen else self.OBJECT)
        self.reg32_write(UC_ARM_REG_R1,argument)
        self.reg32_write(UC_ARM_REG_R2,0)
        self.start(at,0x4a1870c4)
        p=self.reg32_read(UC_ARM_REG_R1)
        begin,end=struct.unpack('<2I',self.uc.mem_read(p,8))
        return self.read32(self.OBJECT+0x144),bytes(self.uc.mem_read(begin,end-begin)).decode()
    def placement(self,word,number):
        root,sprite,text,font=(self.OBJECT+k for k in (0,0x400,0x800,0xc00))
        self.uc.mem_write(root,bytes(0x1200))
        for a in (sprite,text,font):self.uc.mem_write(a,struct.pack('<I',0x4a8a2370))
        self.uc.mem_write(root+0x16c,struct.pack('<I',sprite))
        self.uc.mem_write(text+0x128,struct.pack('<I',font))
        self.uc.mem_write(sprite+0x48,struct.pack('<f',word))
        self.uc.mem_write(font+0x48,struct.pack('<f',number))
        self.uc.mem_write(font+0x1c,struct.pack('<f',1.0))
        self.reg32_write(UC_ARM_REG_R4,root); self.reg32_write(UC_ARM_REG_R5,text)
        self.reg32_write(UC_ARM_REG_S16,bits(22.0))
        self.start(0x4a4007e8,0x4a400844)
        return [self.read32(sprite+0x28),self.read32(text+0x28)]
