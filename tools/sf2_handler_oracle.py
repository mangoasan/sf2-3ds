"""Real Coord/Position/MovesMaps and remaining dispatcher bodies.

Scene node fields use current poses with real interned names; lookup and
Position virtual dispatch are never sinks. UTC is the sole service adapter.
"""
import struct
from unicorn import UC_HOOK_CODE
from unicorn.arm_const import UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_PC, UC_ARM_REG_LR
from sf2_context_oracle import OriginalContext


class OriginalHandlers(OriginalContext):
    def __init__(self):
        super().__init__()
        # Genuine full enum initializer, with constructed std::map headers.
        for i,g in enumerate((0x4a904d68,0x4a904d74,0x4a904d80)):
            h=self.call(0x4a78f3e8,0x28)
            self.uc.mem_write(h,struct.pack('<4I',0,0,h,h))
            self.uc.mem_write(g,struct.pack('<3I',h,0,h))
        self.call(0x4a477940)
        self.checkpoint()
        self.uc.hook_add(UC_HOOK_CODE,self.utc,begin=0x4a000560,end=0x4a000560)
        self.diagnostics=[]

    def error(self,uc,address,size,context):
        # Observable diagnostics with normal return, restricted to known
        # query error callers. Allocation/parser errors still fail the test.
        lr=uc.reg_read(UC_ARM_REG_LR)
        if address in (0x4a1d5570,0x4a1d54f4) and (0x4a6deaf8<=lr<0x4a6dede0 or 0x4a482a80<=lr<0x4a483200):
            self.diagnostics.append((address,lr))
            uc.reg_write(UC_ARM_REG_PC,lr)
            return
        return super().error(uc,address,size,context)

    def utc(self,uc,address,size,context):
        self.utc_calls+=1
        uc.reg_write(UC_ARM_REG_R0,self.fields['utc'] & 0xffffffff)
        uc.reg_write(UC_ARM_REG_R1,self.fields['utc'] >> 32)
        uc.reg_write(UC_ARM_REG_PC,uc.reg_read(UC_ARM_REG_LR))

    def actors(self,actors,me,settings):
        super().actors(actors,me,settings)
        self.setup_handler_fields()

    def setup_handler_fields(self):
        f=self.fields
        def word(p,v):self.uc.mem_write(p,struct.pack('<I',v & 0xffffffff))
        def actor(i):return 0x10040000+i*0x1000
        self.node_pointers=[]
        for i,row in enumerate(f['actors']):
            pointers=[]
            for name,bits in row['nodes']:
                p=self.call(0x4a78f3e8,0x48)
                self.uc.mem_write(p,bytes(0x48))
                self.uc.mem_write(0x10018000,name.encode()+b'\0')
                intern=self.call(0x4a1f57d8,0x4a8fbaa4,0x10018000)
                word(p+0x24,intern);self.uc.mem_write(p+0xc,struct.pack('<3I',*bits))
                pointers.append(p)
            self.node_pointers.append(pointers)
            storage=self.call(0x4a78f3e8,(len(pointers)+1)*4)
            self.uc.mem_write(storage,struct.pack('<'+str(len(pointers)+1)+'I',*pointers,0))
            sc=actor(i)+0x3f8
            self.uc.mem_write(sc,bytes(0x100))
            self.uc.mem_write(sc+0x1c,struct.pack('<3I',storage,storage+4*len(pointers),storage+4*len(pointers)))
            if row['cached_node']!=0xffffffff:
                word(sc,pointers[row['cached_node']])
                self.uc.mem_write(0x10018000,row['cached_name'].encode()+b'\0')
                cache=self.call(0x4a78f3e8,len(row['cached_name'])+1)
                self.uc.mem_write(cache,row['cached_name'].encode()+b'\0');word(sc+0xec,cache)
            self.uc.mem_write(sc+0xa0,struct.pack('<3I',*row['center']))
            self.string(actor(i)+0x248,row['style'])
        for i,row in enumerate(f['actors']):
            state=actor(i)+0x2a4
            for j,(off,pivot_off) in enumerate(((0x118,0x6c),(0x12c,0x74),(0x104,0x70))):
                rec=row['positions'][j]
                self.uc.mem_write(state+off,struct.pack('<4I',*rec['wall']))
                word(state+off+16,actor(rec['scene_actor'])+0x3f8)
                p=0 if rec['pivot_node']==0xffffffff else self.node_pointers[rec['pivot_actor']][rec['pivot_node']]
                word(state+pivot_off,p)
            for off,v in zip((0x84,0x90,0x94),row['facing']):word(state+off,v)
            word(state+0x8c,row['wall_offset_facing'])
            self.uc.mem_write(state+0xab,bytes([row.get('child_position',0)]))
        # Real Player singleton accessor and both account level getter paths.
        account=0x10060000;profile=0x10061000;info=0x10062000
        self.uc.mem_write(account,bytes(0xca8));self.uc.mem_write(profile,bytes(0x400));self.uc.mem_write(info,bytes(0x200))
        word(0x4a8fbd9c,account);word(account+0xb1c,profile)
        self.uc.mem_write(profile+0x38c,bytes([f['override']]))
        word(profile+0x390,f['override_level']);word(profile+0x170,info if f['info_present'] else 0)
        masked=(f['info_level'] & 0xffffffff)^self.read32(0x4a8fbbf0)
        signed=masked if masked<0x80000000 else masked-0x100000000
        check=int.from_bytes(struct.pack('<I',(signed>>3)&0xffffffff),'big')
        self.uc.mem_write(info+0x1a0,struct.pack('<2I',masked,check))
        settings_obj=0x10063000;vector=0x10064000
        self.uc.mem_write(settings_obj,bytes(0x24));word(0x4a90c5e0,settings_obj)
        entries=[]
        for e in f['entries']:
            entry=self.call(0x4a78f3e8,20);self.uc.mem_write(entry,struct.pack('<5I',*(v&0xffffffff for v in e)));entries.append(entry)
        self.uc.mem_write(vector,struct.pack('<'+str(len(entries)+1)+'I',*entries,0))
        self.uc.mem_write(settings_obj+0x14,struct.pack('<3I',vector,vector+4*len(entries),vector+4*len(entries)))
        self.map_size_before=self.read32(0x4a904d84)

    def handlers(self,expression,actors,extras,context,fields,**kw):
        self.fields=fields;self.utc_calls=0;self.diagnostics=[]
        result=self.query_context(expression,actors,extras,context,**kw)
        inserted=self.read32(0x4a904d84)-self.map_size_before
        return (*result,self.utc_calls,inserted)

    def random_integer(self,seed,lo,hi):
        self.uc.mem_write(0x10038000,struct.pack('<I',seed))
        value=self.call(0x4a20f008,0x10038000,lo,hi)
        return value,self.read32(0x10038000)
