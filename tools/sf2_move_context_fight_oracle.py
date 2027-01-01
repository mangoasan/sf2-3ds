"""Active Fight/no Enemy: unchanged 4853d0 and PerkManager queries/copies.

The manager constructor is real. Its registered entries, states, records,
Perk/Action strings and model graph are concrete typed fixtures, not final
description lists. Modifier creation/retirement lifecycle is not replayed.
No getter, query, copy, destructor or Subject receives an injected return.
"""
import struct
from unicorn import UC_HOOK_CODE
from unicorn.arm_const import UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2
from sf2_move_context_prepare_oracle import OriginalMoveContextPrepare, BASE, BOUNDARIES as PREPARE

REGION = 0x34000000
BOUNDARIES = dict(PREPARE, manager_ctor=0x4a701660, active=0x4a6fda74,
    retired=0x4a6fc408, descriptions_copy=0x4a45dba4,
    descriptions_destroy=0x4a44a620, mod_exists=0x4a461cc0)


class OriginalMoveContextFight(OriginalMoveContextPrepare):
    def __init__(self):
        super().__init__()
        self.uc.mem_map(REGION, 0x40000)
        self.fight = REGION
        self.manager = self.fight + 0x1c0
        self.mod_hits = dict.fromkeys(BOUNDARIES, 0)
        self.mod_calls = []
        for name, address in BOUNDARIES.items():
            self.uc.hook_add(UC_HOOK_CODE, self._mod_count, user_data=name, begin=address, end=address)
        self.mod_code = self.mod_code_bytes()

    def mod_code_bytes(self):
        return self.code_bytes() + b''.join(bytes(self.uc.mem_read(a,b-a)) for a,b in
            ((0x4a6fda74,0x4a6fde00),(0x4a6fc408,0x4a6fc690),
             (0x4a45dba4,0x4a45ece0),(0x4a44a620,0x4a44a698)))

    def _mod_count(self, uc, address, size, name):
        if self.tracing or name == 'manager_ctor':
            self.mod_hits[name] += 1
            if self.full_record:
                self.mod_calls.append((name, *(uc.reg_read(r) for r in
                    (UC_ARM_REG_R0,UC_ARM_REG_R1,UC_ARM_REG_R2))))

    def take(self, data):
        p = self.cursor_mod
        self.cursor_mod = (p + max(4,len(data)) + 3) & ~3
        if self.cursor_mod >= REGION + 0x40000: raise RuntimeError('manager fixture exhausted')
        self.uc.mem_write(p,bytes(data)); return p

    def vector(self, address, pointers):
        raw = struct.pack('<'+'I'*len(pointers),*pointers); p = self.take(raw)
        self.uc.mem_write(address,struct.pack('<3I',p,p+len(raw),p+len(raw)))

    def string(self, address, text):
        p = self.take(text+b'\0')
        self.uc.mem_write(address,struct.pack('<3I',p,p+len(text),p+len(text)+1))

    def initialize_fight(self, ctx, key):
        self.initialize_models(ctx,key)
        self.uc.mem_write(REGION,bytes(0x40000))
        self.call(0x4a701660,self.manager)
        self.put32(0x4a902364,self.fight)
        self.cursor_mod = REGION + 0x1000
        # Valid owning-style vectors start nonempty, including both Enemy
        # vectors, to exercise the original destruction/clear path.
        for offset in (0xc8,0xd4,0xe0,0xec):
            p = self.take(bytes(36))
            for k,text in enumerate((b'old-perk',b'old-action',b'old-third')):
                self.string(p+12*k,text)
            self.uc.mem_write(self.CTX+offset,struct.pack('<3I',p,p+36,p+36))

    def update_manager(self, groups, retired):
        # Source graphs can change; destination vectors remain alive.
        self.cursor_mod = REGION + 0x4000
        def record(row):
            perk,name,tag,target = row
            parent = self.take(bytes(0x100)); self.string(parent+0x60,perk)
            action = self.take(bytes(0x80)); self.string(action+0x1c,name)
            self.string(action+0x28,tag); self.put32(action+0xc,parent)
            rec = self.take(bytes(24)); self.put32(rec+8,self.obj(target) if target is not None else 0)
            self.put32(rec+12,action)
            return rec,parent
        actors=[]
        for group in groups:
            states=[]
            for rows in group:
                records=[]; parent=0
                for row in rows:
                    rec,parent=record(row);records.append(rec)
                pair=self.take(struct.pack('<2I',parent,0))
                state=self.take(bytes(0x34));self.put32(state,pair)
                self.vector(state+0x10,records);states.append(state)
            entry=self.take(bytes(0xc4));self.vector(entry+4,states);actors.append(entry)
        self.vector(self.manager+0x1c,actors)
        self.vector(self.manager+0x28,[record(row)[0] for row in retired])

    def descriptions(self, offset):
        p = self.CTX+offset; begin,end=self.read32(p),self.read32(p+4)
        if end<begin or (end-begin)%36:raise RuntimeError('invalid triple vector')
        return [[self.cpp_string(self.read32(p+k),self.read32(p+k+4)) for k in (0,12,24)]
            for p in range(begin,end,36)]

    def prepare_fight(self):
        if self.mod_code_bytes()!=self.mod_code:raise RuntimeError('original Fight preparation code modified')
        before=bytes(self.uc.mem_read(self.CTX,self.CTX_SIZE))
        sources=bytes(self.uc.mem_read(BASE,0x20000))
        manager=bytes(self.uc.mem_read(REGION,0x40000))
        self.timeline=[];self.mod_calls=[];self.full_record=True
        try:self._run(0x4a4853d0,0x5a5a5a58,self.CTX,BASE)
        finally:self.full_record=False
        after=bytes(self.uc.mem_read(self.CTX,self.CTX_SIZE))
        # Same written fields as detached, plus the four mod vectors.
        allowed=set(range(0,4))|set(range(8,20))|set(range(0x6c,0x7c))
        allowed|=set(range(0x80,0x84))|set(range(0x8c,0x154))
        for slot in range(4):allowed|=set(range(0x20+slot*12,0x2c+slot*12))
        # Metadata +4/+c are never written, nor unrelated bytes/gaps.
        from sf2_move_context_animation_oracle import META
        allowed-=set(range(0x104,0x154))
        for off in META:
            for k in (0,8,16):allowed|=set(range(off+k,off+k+4))
        if any(a!=b and i not in allowed for i,(a,b) in enumerate(zip(before,after))):
            raise RuntimeError('unexpected context write')
        final=bytes(self.uc.mem_read(BASE,0x20000))
        if sources[:0x564]!=final[:0x564] or sources[0x5a4:]!=final[0x5a4:]:
            raise RuntimeError('model changed outside published KeyInfo')
        final_manager=bytes(self.uc.mem_read(REGION,0x40000))
        if manager[:0x1000]!=final_manager[:0x1000] or manager[0x4000:]!=final_manager[0x4000:]:
            raise RuntimeError('manager source graph mutated')
        return after,self.timeline,self.mod_calls
