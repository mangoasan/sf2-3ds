"""Real Perk SetCooldown, MovesMaps, model reset/install and Fight listener.

No parser, expression, lookup, notification, listener or action is intercepted.
Already constructed actor/Fight indicator fields and registrations are fixtures.
"""
import struct
from unicorn import UC_HOOK_MEM_WRITE, UC_HOOK_CODE
from unicorn.arm_const import UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2
from sf2_setvariable_oracle import OriginalSetVariable
from sf2_attack_assets import guest_string

# Exact order Punch/Kick/Ranged/RaidCharge. Do not infer these from enum stride.
SLOTS = ((0x722, 0x740, 0x730), (0x723, 0x74c, 0x754),
         (0x721, 0x734, 0x73c), (0x724, 0x758, 0x760))
INDICATORS = (0x12c, 0x128, 0x130, 0x138)


class OriginalSetCooldown(OriginalSetVariable):
    def build_actions(self, *args, **kwargs):
        rows = super().build_actions(*args, **kwargs)
        for row, p in zip(rows, self.actions[-len(rows):] if rows else []):
            if row['kind'] == 19:
                if self.read32(p) != 0x4a8edca8 or self.read32(self.read32(p)+8) != 0x4a6e91b8:
                    raise RuntimeError('Unexpected real SetCooldown vtable/parser')
                row.update(cooldown_frames=self.read32(p+0x44), cooldown_button=guest_string(self, p+0x48))
        return rows

    def button_map(self):
        rows = []
        def walk(p):
            if p:
                walk(self.read32(p+8)); rows.append([guest_string(self,p+16),self.read32(p+28)]); walk(self.read32(p+12))
        walk(self.read32(self.read32(0x4a904d74)+4))
        if len(rows) != self.read32(0x4a904d78):
            raise RuntimeError('MovesMaps button count differs')
        return rows

    def setup_cooldown(self, actors, indicators, listeners):
        self.cooldown_addresses = {}; self.cooldown_listeners = []
        for actor, slots in enumerate(actors):
            p = 0x10040000+0x1000*actor
            self.call(0x4a2024c4,p)
            for i,(offsets,values) in enumerate(zip(SLOTS,slots)):
                for off,key,value in zip(offsets,('active','elapsed','frames'),values):
                    self.uc.mem_write(p+off,bytes([value&255]) if key=='active' else struct.pack('<I',value))
                    self.cooldown_addresses[p+off] = ['actor',actor,i,key]
        self.cooldown_indicator_pointers = []
        for listener,values in enumerate(indicators):
            base = 0x10300000+0x10000*listener
            self.uc.mem_write(base,bytes(0x5000))
            self.put(base+0x13c,base+0x1000)
            pointers = []
            for i,(off,row) in enumerate(zip(INDICATORS,values)):
                pointer = base+0x2000+i*0x400; pointers.append(pointer)
                self.put(base+0x1000+0x2e8+off,pointer)
                for off,key,value in zip((0x1b8,0x1d4,0x1d0),('current','rate','target'),row):
                    self.put(pointer+off,value)
                    self.cooldown_addresses[pointer+off] = ['indicator',listener,i,key]
            self.cooldown_indicator_pointers.append(pointers)
        # The real observer collects all members of event 12. Negative this
        # adjustment is the same one used by real Fight registration 40a448.
        for actor,listener in listeners:
            member=0x10059000;base=0x10300000+0x10000*listener
            self.uc.mem_write(member,struct.pack('<3I',base+0x114,0x4a4076ac,0xfffffdd8))
            self.call(0x4a2025c4,0x10040000+0x1000*actor,12,member)
            self.cooldown_listeners.append([actor,listener])

    def cooldown_snapshot(self):
        actors=[]
        for actor in range(2):
            p=0x10040000+0x1000*actor
            actors.append([[self.uc.mem_read(p+active,1)[0],self.read32(p+elapsed),self.read32(p+frames)] for active,elapsed,frames in SLOTS])
        indicators=[[[self.read32(p+off) for off in (0x1b8,0x1d4,0x1d0)] for p in pointers] for pointers in self.cooldown_indicator_pointers]
        return [actors,indicators,self.button_map()]

    def trace_cooldown(self):
        self.cooldown_writes=[];self.cooldown_notifications=[]
        def write(uc,access,address,size,value,context):
            key=self.cooldown_addresses.get(address)
            if key is not None:self.cooldown_writes.append(key+[value])
        def notification(uc,pc,size,context):
            actor=(uc.reg_read(UC_ARM_REG_R0)-0x10040000)//0x1000
            if actor in (0,1) and uc.reg_read(UC_ARM_REG_R1)==12:
                payload=list(struct.unpack('<4I',uc.mem_read(uc.reg_read(UC_ARM_REG_R2),16)))
                self.cooldown_notifications.append([actor,payload,self.cooldown_snapshot()[:2]])
        return [self.uc.hook_add(UC_HOOK_MEM_WRITE,write,begin=0x10040000,end=0x10350000),
                self.uc.hook_add(UC_HOOK_CODE,notification,begin=0x4a202560,end=0x4a202560)]
