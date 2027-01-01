"""Fight-present expiration with real 700814/6ff9f0/700238/7001b4.

Already indexed actor/Perk registrations and an empty observer list are explicit
fixtures. No manager lookup, predicate, queue, action or retirement is a sink.
"""
import struct
from sf2_modifier_oracle import OriginalModifiers
from sf2_attack_assets import guest_string
from unicorn import UC_HOOK_CODE
from unicorn.arm_const import UC_ARM_REG_R0,UC_ARM_REG_R1,UC_ARM_REG_R2

class OriginalExpiration(OriginalModifiers):
    def build_fight(self,blocks):
        self.triggers=[];self.parents=[];self.ranges=[];rows=[]
        for i,(xml,owner,identity,enabled,mask) in enumerate(blocks):
            parent=0x10070000+0x2000*(identity-1);trigger=0x100e0000+0x100*i
            start=len(rows)
            rows+=self.build_actions(xml,append=bool(i),parent=parent,trigger=trigger,document=0x10022000+0x100*i)
            self.triggers.append(trigger);self.parents.append(parent);self.ranges.append((start,len(rows)))
        self.trigger=self.triggers[0];return rows
    def setup_fight(self,blocks,actors,fields,initial=None):
        self.setup_modifiers(actors,fields,fight=1)
        manager=0x100301c0;self.manager=manager
        self.uc.mem_write(manager,bytes(0x34));self.call(0x4a2024c4,manager)
        self.call(0x4a40e614,manager+8,1)
        self.states=[];self.state_keys=[];self.associations={};self.actor_entries=[]
        cursor=0x100d0000
        def alloc(size):
            nonlocal cursor
            p=cursor;cursor=(cursor+size+15)&~15;self.uc.mem_write(p,bytes(size));return p
        def vector(p,values):
            data=alloc(4*(len(values)+1))
            for i,v in enumerate(values):self.put(data+4*i,v)
            for i,v in enumerate((data,data+4*len(values),data+4*(len(values)+1))):self.put(p+4*i,v)
        for i,(_,owner,identity,enabled,mask) in enumerate(blocks):
            key=(owner,identity)
            if key not in self.state_keys:
                state=self.state if not self.states else alloc(0x40)
                pair=alloc(8);self.put(pair,self.parents[i]);self.put(pair+4,enabled);self.put(state,pair)
                self.states.append(state);self.state_keys.append(key);self.associations[key]=pair
            self.put(self.parents[i]+0xe8,0x10040000+owner*0x1000)
        for owner in dict.fromkeys(b[1] for b in blocks):
            actor=alloc(0xc4);self.actor_entries.append(actor);self.put(actor,0x10040000+owner*0x1000)
            ids=[i for i,key in enumerate(self.state_keys) if key[0]==owner]
            vector(actor+4,[self.states[i] for i in ids]);vector(actor+16,[self.associations[self.state_keys[i]] for i in ids])
            vector(actor+0xa0,[self.triggers[i] for i,b in enumerate(blocks) if b[1]==owner and b[4]&(1<<11)])
        vector(manager+28,self.actor_entries)
        if initial is not None:
            self.string(0x10057000,'ModExpires');slot=self.call(0x4a40e7c4,manager+8,0x10057000)
            self.string(0x10058000,initial);self.put(slot,0x10058000)
        self.delivery_trace=[];self.boundary_counts={hex(a):0 for a in (0x4a700c34,0x4a6feb64,0x4a700814,0x4a6fb330,0x4a6fb29c,0x4a6ff9f0,0x4a700238,0x4a7001b4)}
    def observe_delivery(self):
        def hook(uc,a,n,c):
            self.boundary_counts[hex(a)]+=1
            if a==0x4a700814:
                self.delivery_trace.append([(uc.reg_read(UC_ARM_REG_R1)-0x10040000)//0x1000 if uc.reg_read(UC_ARM_REG_R1) else 0xffffffff,uc.reg_read(UC_ARM_REG_R2),self.event_snapshot()])
        return [self.uc.hook_add(UC_HOOK_CODE,hook,begin=int(a,16),end=int(a,16)) for a in self.boundary_counts]
    def execute(self,op,indices=(),incoming=0,source=0):
        hooks=self.observe_delivery();h=self.trace_queries();self.delivery_trace=[]
        try:
            if op=='apply':self._apply(indices,incoming,source)
            elif op=='tick':self.call(0x4a7010d8,self.state,0)
            elif op=='sweep':self.call(0x4a6ff11c,self.state,0x100c0800) # empty temporary vector
            else:raise ValueError(op)
        finally:
            self.uc.hook_del(h)
            for h in hooks:self.uc.hook_del(h)
        return self.snapshot_fight()
    def event_snapshot(self):
        ns=self.manager+8;rows=[]
        # Hash nodes use next pointer at +0, key string +4, value +16.
        for bucket in range(self.read32(ns+4),self.read32(ns+8),4):
            node=self.read32(bucket)
            while node:
                key=guest_string(self,node+4);value=self.read32(node+16)
                if key=='ParentPerk':v=['perk',(value-0x10070000)//0x2000+1 if value in self.parents else 0]
                else:v=['text',guest_string(self,value)] if value else ['none']
                rows.append([key,v]);node=self.read32(node)
        return sorted(rows)
    def snapshot_fight(self):
        base=self.snapshot_modifiers();states=[]
        primary=self.state
        for state in self.states:
            self.state=state;snap=self.snapshot_modifiers()
            states.append([snap[0],snap[1],[guest_string(self,self.read32(p)) for p in range(self.read32(state+40),self.read32(state+44),4)],
                (self.read32(state+8)-self.read32(state+4))//56])
        self.state=primary
        retired=[]
        for q in range(self.read32(0x100301e8),self.read32(0x100301ec),4):
            p=self.read32(q)
            if p not in self.records:self.records[p]=self.next_id;self.next_id+=1
            retired.append([self.records[p],self.actions.index(self.read32(p+12)),self.uc.mem_read(p,1)[0],
                (self.read32(p+4)-0x10040000)//0x1000 if self.read32(p+4) else 0xffffffff,
                (self.read32(p+8)-0x10040000)//0x1000 if self.read32(p+8) else 0xffffffff,self.read32(p+16),self.read32(p+20)])
        return [base,states,self.event_snapshot(),retired,[[(p-0x10070000)//0x2000+1,(self.read32(p+0xe8)-0x10040000)//0x1000] for p in dict.fromkeys(self.parents)]]
