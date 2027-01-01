"""Real kind-22 parser, setter, statistics and retained expiration.

All game/libc bodies execute unchanged ARM. Hooks only observe calls/writes;
the existing indexed manager and nested delivery fixtures stay live.
"""
from unicorn import UC_HOOK_CODE, UC_HOOK_MEM_WRITE
from unicorn.arm_const import UC_ARM_REG_LR, UC_ARM_REG_R0
from sf2_hiteffectscale_oracle import OriginalHitEffectScale


class OriginalAdditionalDamage(OriginalHitEffectScale):
    def build_actions(self, *args, **kwargs):
        calls=[];defaults=[]
        def observe(uc,pc,size,context):
            if pc==0x4a6e7ae0:
                p=uc.reg_read(UC_ARM_REG_R0)
                defaults.append([self.read32(p+0x44),self.uc.mem_read(p+0x34,1)[0]])
            elif 0x4a6e7ae0<=uc.reg_read(UC_ARM_REG_LR)<0x4a6e7b34:
                calls.append(pc)
        hooks=[self.uc.hook_add(UC_HOOK_CODE,observe,begin=pc,end=pc)
            for pc in (0x4a6e7ae0,0x4a2382dc)]
        try:
            rows=super().build_actions(*args, **kwargs)
        finally:
            for h in hooks:self.uc.hook_del(h)
        for row,p in zip(rows,self.actions[-len(rows):] if rows else []):
            if row['kind']==22:
                if self.read32(p)!=0x4a8edc90 or self.read32(self.read32(p)+8)!=0x4a6e7ae0:
                    raise RuntimeError('Unexpected real ChangeAdditionalDamageValue vtable/parser')
                row['additional_damage_bits']=self.read32(p+0x44)
        count=sum(row['kind']==22 for row in rows)
        if len(calls)!=count or defaults!=[[0,1]]*count:
            raise RuntimeError('Kind 22 factory defaults or real float getter changed')
        self.damage_parser_getters=len(calls)
        return rows

    def setup_damage(self,rows):
        for actor,row in enumerate(rows):self.put(0x10040774+actor*0x1000,row)

    def damage_snapshot(self):
        return [self.read32(0x10040774+actor*0x1000) for actor in range(2)]

    def setup_statistics(self,rows):
        for actor,row in enumerate(rows):
            p=self.call(0x4a78f3e8,max(4,4*len(row)))
            for i,value in enumerate(row):self.put(p+4*i,value)
            for offset,value in ((0x1d0,p),(0x1d4,p+4*len(row)),(0x1d8,p+4*len(row))):
                self.put(0x10040000+actor*0x1000+offset,value)

    def trace_damage(self):
        self.damage_writes=[]
        def write(uc,access,address,size,value,context):
            if address in (0x10040774,0x10041774):
                if size!=4:raise RuntimeError('Original additional damage write width changed')
                self.damage_writes.append([(address-0x10040774)//0x1000,value])
        return self.uc.hook_add(UC_HOOK_MEM_WRITE,write,begin=0x10040774,end=0x10041777)
