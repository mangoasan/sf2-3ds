"""Real 486d88 / 486b88 / embedded 495f80 / 4853d0, no enemy.

Source models and manager records are typed fixtures. All getters, queries,
copies, destructors, input publish and predicates execute genuine ARM.
Allocator adapter is inherited; no full C++ lifecycle/failure proof.
"""
import struct
from unicorn import UC_HOOK_CODE, UC_HOOK_MEM_WRITE
from unicorn.arm_const import UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3
from sf2_move_context_fight_oracle import OriginalMoveContextFight, BOUNDARIES as FIGHT, BASE, REGION

BOUNDARIES = dict(FIGHT, manager_prepare=0x4a486d88, context_resize=0x4a486b88,
                  embedded_context=0x4a495f80)
MANAGER = 0x35000000
DATA = 0x35010000
SOURCE = 0x36000000


class OriginalMoveContextManager(OriginalMoveContextFight):
    def __init__(self):
        super().__init__()
        self.uc.mem_map(MANAGER, 0x40000)
        self.uc.mem_map(SOURCE, 0x100000)
        self.caller_hits = dict.fromkeys(BOUNDARIES, 0)
        self.record_caller = False
        for name,address in BOUNDARIES.items():
            self.uc.hook_add(UC_HOOK_CODE,self._caller_call,user_data=name,begin=address,end=address)
        self.uc.hook_add(UC_HOOK_MEM_WRITE,self._caller_store,begin=BASE,end=BASE+0x10000-1)
        self.uc.hook_add(UC_HOOK_MEM_WRITE,self._caller_store,begin=MANAGER,end=MANAGER+0x100-1)
        self.uc.hook_add(UC_HOOK_CODE,self._resized,begin=0x4a486dc4,end=0x4a486dc4)
        self.caller_code = self.caller_bytes()

    def caller_bytes(self):
        return self.mod_code_bytes()+bytes(self.uc.mem_read(0x4a486b88,0x284))+bytes(self.uc.mem_read(0x4a495f80,8))

    def _caller_call(self,uc,address,size,name):
        if self.tracing or name=='manager_ctor':self.caller_hits[name]+=1
        if self.record_caller:
            if name=='context_resize':
                if self.read32(MANAGER+0x3c)!=self.read32(MANAGER+0x40) or self.read32(uc.reg_read(UC_ARM_REG_R3))!=0:raise RuntimeError('resize must insert NULL after end reset')
            if name=='prepare':
                count=(self.read32(MANAGER+0x28)-self.read32(MANAGER+0x24))//4
                p=self.read32(MANAGER+0x3c)
                self.slot_snapshots.append(list(struct.unpack('<'+'I'*count,uc.mem_read(p,count*4))))
            self.events.append(('call',name,*(uc.reg_read(r) for r in (UC_ARM_REG_R0,UC_ARM_REG_R1,UC_ARM_REG_R2))))

    def _resized(self,uc,address,size,_):
        if self.record_caller:
            p,end=self.read32(MANAGER+0x3c),self.read32(MANAGER+0x40)
            if any(uc.mem_read(p,end-p)):raise RuntimeError('resized context slots are not NULL')

    def _caller_store(self,uc,access,address,size,value,_):
        if self.record_caller:self.events.append(('store',address,size,value))

    def initialize(self,initial,key,reserve):
        self.initialize_fight(initial,key)
        self.uc.mem_write(MANAGER,bytes(0x40000))
        self.source_cursor=SOURCE
        for i in range(4):
            self.CTX=self.obj(i)+0x2a4; self.CTX_DATA=DATA+i*0x8000
            self.put_context(initial)
            for offset in (0xc8,0xd4,0xe0,0xec):
                p=self.take(bytes(36))
                for k,t in enumerate((b'old-perk',b'old-action',b'old-third')):self.string(p+12*k,t)
                self.uc.mem_write(self.CTX+offset,struct.pack('<3I',p,p+36,p+36))
            self.call(0x4a48dcc0,self.obj(i)+0x4fc)
            for off,orient in ((0x24,i),(0x68,255-i)):
                p=self.obj(i)+0x4fc+off
                self.uc.mem_write(p+0x24,struct.pack('<6I',*range(11+off,17+off)))
                self.uc.mem_write(p+0x40,bytes([orient]))
        p=MANAGER+0x200 if reserve else 0
        self.uc.mem_write(MANAGER+0x3c,struct.pack('<3I',p,p,p+reserve*4))

    def source(self,data):
        p=self.source_cursor;self.source_cursor=(p+max(4,len(data))+3)&~3
        if self.source_cursor>SOURCE+0x100000:raise RuntimeError('source arena exhausted')
        self.uc.mem_write(p,bytes(data));return p

    def source_vector(self,address,values):
        raw=struct.pack('<'+'I'*len(values),*values);p=self.source(raw)
        self.uc.mem_write(address,struct.pack('<3I',p,p+len(raw),p+len(raw)))

    def update_sources(self,rows,parents,children):
        encoded=[]
        for i,r in enumerate(rows):
            obj=self.obj(i);attr,anim,phys,move=(obj+k for k in (0x1000,0x2000,0x3000,0x3400))
            for off,v in ((0,0x4a8d1680),(0x1e4,0),(0x1f4,attr),(0x620,self.obj(parents[i]) if parents[i] is not None else 0),(0x628,phys),(0x630,anim),(0x260,r['words'][0]),(0x264,r['words'][1]),(0x188,r['remaining_bits']),(0x210,r['stage']),(0x6f0,r['bullets'][0]),(0x6f4,r['bullets'][1])):self.put32(obj+off,v)
            self.uc.mem_write(obj+0x214,bytes([r['check']]))
            self.put32(attr+0xfc,r['max_bits']);self.put32(attr+0x100,r['end'])
            self.uc.mem_write(attr+0x104,bytes([r['won'],r['over']]));self.uc.mem_write(attr+0x8d,bytes([r['player']]))
            self.call(0x4a27ca8c,attr+0x1a8,r['health_bits']);encoded.append(bytes(self.uc.mem_read(attr+0x1a8,8)))
            def string(t):
                p=self.source(t+b'\0');return struct.pack('<3I',p,p+len(t),p+len(t)+1)
            def names(address,texts):
                raw=b''.join(string(t) for t in texts);p=self.source(raw)
                self.uc.mem_write(address,struct.pack('<3I',p,p+len(raw),p+len(raw)))
            item=obj+0x3800 if r['ranged'] is not None else 0
            self.put32(attr+0xe4,item)
            if item:self.uc.mem_write(item+0x7c,string(r['ranged']))
            self.uc.mem_write(anim+0x50,bytes([r['latch']]));self.uc.mem_write(anim+0x54,bytes([r['sign']&255]));self.put32(anim+0x5c,r['frame'])
            self.uc.mem_write(phys+0x24,bytes([r['active']]));self.put32(phys+0x34,r['physics_frame']);names(phys+0x28,r['physics_names'])
            self.put32(anim+0x20,move if r['move_names'] is not None else 0)
            if r['move_names'] is not None:names(move+0xa8,r['move_names'])
            intervals=[]
            for t,kind in r['intervals']:
                p=self.source(bytes(32));self.uc.mem_write(p+0xc,string(t));self.put32(p+0x18,kind);intervals.append(p)
            self.source_vector(anim+8,intervals)
            self.source_vector(obj+0x274,[self.obj(c) for c in children[i]])
        return encoded

    def run_manager(self,order,active):
        self.source_vector(MANAGER+0x24,[self.obj(i) for i in order])
        self.put32(0x4a902364,self.fight if active else 0)
        if self.caller_bytes()!=self.caller_code:raise RuntimeError('caller/preparer code modified')
        before=bytes(self.uc.mem_read(BASE,0x10000))
        graph=bytes(self.uc.mem_read(REGION+0x4000,0x3c000))
        sources=bytes(self.uc.mem_read(SOURCE,self.source_cursor-SOURCE))
        self.events=[];self.slot_snapshots=[];self.record_caller=True
        try:self._run(0x4a486d88,MANAGER)
        finally:self.record_caller=False
        if sources!=bytes(self.uc.mem_read(SOURCE,self.source_cursor-SOURCE)) or graph!=bytes(self.uc.mem_read(REGION+0x4000,0x3c000)):raise RuntimeError('borrowed sources changed')
        after=bytes(self.uc.mem_read(BASE,0x10000))
        for i in range(4):
            allowed=set(range(i*0x4000+0x2a4,i*0x4000+0x404))|set(range(i*0x4000+0x564,i*0x4000+0x5a4)) if i in order else set()
            if any(a!=b and k+i*0x4000 not in allowed for k,(a,b) in enumerate(zip(before[i*0x4000:(i+1)*0x4000],after[i*0x4000:(i+1)*0x4000]))):raise RuntimeError('write outside owned context/published input')
        begin,end,cap=(self.read32(MANAGER+o) for o in (0x3c,0x40,0x44))
        return list(struct.unpack('<'+'I'*((end-begin)//4),self.uc.mem_read(begin,end-begin))) if end>begin else [],(cap-begin)//4,self.events
