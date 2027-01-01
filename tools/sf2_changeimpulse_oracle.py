"""Real ChangeImpulse parser and full dispatch/setter, with shared delivery.

Float getters, strtod, base Frames, target selection and model writes execute
as original ARM. Hooks observe instructions only; no expression/getter sinks.
"""
import struct
from unicorn import UC_HOOK_CODE, UC_HOOK_MEM_WRITE
from unicorn.arm_const import UC_ARM_REG_LR
from sf2_setcooldown_oracle import OriginalSetCooldown


class OriginalChangeImpulse(OriginalSetCooldown):
    def build_actions(self, *args, **kwargs):
        calls=[]
        def getter(uc,pc,size,context):
            if 0x4a6e944c<=uc.reg_read(UC_ARM_REG_LR)<0x4a6e94f4:
                calls.append(pc)
        h=self.uc.hook_add(UC_HOOK_CODE,getter,begin=0x4a2382dc,end=0x4a2382dc)
        try:
            rows=super().build_actions(*args, **kwargs)
        finally:
            self.uc.hook_del(h)
        for row,p in zip(rows,self.actions[-len(rows):] if rows else []):
            if row['kind']==20:
                if self.read32(p)!=0x4a8edc48 or self.read32(self.read32(p)+8)!=0x4a6e944c:
                    raise RuntimeError('Unexpected real ChangeImpulse vtable/parser')
                row['impulse_bits']=[self.read32(p+offset) for offset in (0x44,0x48,0x4c)]
        if len(calls)!=3*sum(row['kind']==20 for row in rows):
            raise RuntimeError('ChangeImpulse did not call all three real float getters')
        self.impulse_parser_getters=len(calls)
        return rows

    def setup_impulse(self,rows):
        for actor,row in enumerate(rows):
            self.uc.mem_write(0x10040764+actor*0x1000,struct.pack('<3I',*row))

    def impulse_snapshot(self):
        return [list(struct.unpack('<3I',self.uc.mem_read(0x10040764+actor*0x1000,12))) for actor in range(2)]

    def trace_impulse(self):
        self.impulse_writes=[]
        def write(uc,access,address,size,value,context):
            for actor in range(2):
                offset=address-(0x10040764+actor*0x1000)
                if offset in (0,4,8):
                    if size!=4:raise RuntimeError('Original impulse setter write width changed')
                    self.impulse_writes.append([actor,offset//4,value]);return
        return self.uc.hook_add(UC_HOOK_MEM_WRITE,write,begin=0x10040764,end=0x1004176f)
