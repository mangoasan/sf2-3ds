"""Original ChangeHitEffectScale parser, setter and removal reset.

All game and libc bodies execute unchanged ARM. Hooks observe parser/getter
calls and raw model writes; existing nested delivery fixtures remain live.
"""
from unicorn import UC_HOOK_CODE, UC_HOOK_MEM_WRITE
from unicorn.arm_const import UC_ARM_REG_LR
from sf2_changeimpulse_oracle import OriginalChangeImpulse


class OriginalHitEffectScale(OriginalChangeImpulse):
    def build_actions(self, *args, **kwargs):
        calls=[]
        def getter(uc,pc,size,context):
            if 0x4a6e94f4<=uc.reg_read(UC_ARM_REG_LR)<0x4a6e9544:
                calls.append(pc)
        h=self.uc.hook_add(UC_HOOK_CODE,getter,begin=0x4a2382dc,end=0x4a2382dc)
        try:
            rows=super().build_actions(*args, **kwargs)
        finally:
            self.uc.hook_del(h)
        for row,p in zip(rows,self.actions[-len(rows):] if rows else []):
            if row['kind']==21:
                if self.read32(p)!=0x4a8edc78 or self.read32(self.read32(p)+8)!=0x4a6e94f4:
                    raise RuntimeError('Unexpected real ChangeHitEffectScale vtable/parser')
                row['hit_effect_scale_bits']=self.read32(p+0x44)
        if len(calls)!=sum(row['kind']==21 for row in rows):
            raise RuntimeError('ChangeHitEffectScale did not call its real float getter')
        self.scale_parser_getters=len(calls)
        return rows

    def setup_scale(self,rows):
        for actor,row in enumerate(rows):
            self.put(0x10040770+actor*0x1000,row)

    def scale_snapshot(self):
        return [self.read32(0x10040770+actor*0x1000) for actor in range(2)]

    def trace_scale(self):
        self.scale_writes=[]
        def write(uc,access,address,size,value,context):
            if address in (0x10040770,0x10041770):
                if size!=4:raise RuntimeError('Original Scale write width changed')
                self.scale_writes.append([(address-0x10040770)//0x1000,value])
        return self.uc.hook_add(UC_HOOK_MEM_WRITE,write,begin=0x10040770,end=0x10041773)
