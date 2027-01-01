"""Genuine Perk Action payloads and bounded modifier manager execution.

Factories, parsers, interpreters, attribute containers, manager dispatch,
clear/undo/removal and namespaces execute as original ARM. Actor/Fight/account
fields are fixtures; no modifier or query answer is a sink.
"""
import struct
import copy
import xml.etree.ElementTree as ET
from unicorn import UC_HOOK_CODE
from unicorn.arm_const import UC_ARM_REG_R0,UC_ARM_REG_R1
from sf2_condition_oracle import OriginalConditions
from sf2_attack_assets import guest_string

VTABLES={'ModAttributes':0x4a8edcf0,'ModFlag':0x4a8edbe8,'ClearMods':0x4a8edbd0,'SetModFrames':0x4a8edd08}

class OriginalModifiers(OriginalConditions):
    def __init__(self):
        super().__init__()
        root=ET.Element('Research');root.append(copy.deepcopy(self.definitions))
        doc=self.parse_document(ET.tostring(root),0x10021000)
        research=self.child(doc,'Research')
        self.setup_metadata(self.read32(self.child(research,'Attributes')))
        self.checkpoint()
    def build_actions(self,xml,append=False,parent=0x10070000,trigger=0x10071000,document=0x10022000):
        if not append:self.rewind();self.program_sources={};self.actions=[]
        if parent!=0x10070000:self.call(0x4a6dbcc0,parent)
        def observe(uc,a,n,c):self.program_sources[uc.reg_read(UC_ARM_REG_R0)]=guest_string(self,uc.reg_read(UC_ARM_REG_R1))
        hook=self.uc.hook_add(UC_HOOK_CODE,observe,begin=0x4a20c18c,end=0x4a20c18c)
        try:
            self.string(parent+0x60,'OwnerPerk');self.put(parent+0x20,77)
            doc=self.parse_document(ET.tostring(xml),document);self.trigger=trigger
            self.call(0x4a6f8d88,self.trigger);self.put(self.trigger,parent)
            self.call(0x4a6f93d4,self.trigger,self.read32(self.child(doc,'Trigger')))
        finally:self.uc.hook_del(hook)
        actions=[self.read32(p) for p in range(self.read32(self.trigger+40),self.read32(self.trigger+44),4)];self.actions+=actions
        self.nodes=[]
        rows=[]
        for p in actions:
            kind=self.read32(p+16);frame=self.read32(p+24)
            row=dict(kind=kind,player=self.read32(p+8),retained=self.uc.mem_read(p+52,1)[0],name=guest_string(self,p+28),tag=guest_string(self,p+40),namespace=guest_string(self,p+56),frames=self.program_sources.get(frame,''),attributes=[])
            if kind==3:
                for q in range(self.read32(p+68),self.read32(p+72),4):
                    value=self.read32(q);row['attributes'].append([guest_string(self,value),self.program_sources[value+12]])
            if kind==4:row['clear_name']=guest_string(self,p+68);row['clear_namespace']=guest_string(self,p+80)
            if kind==10:
                row['set_frames']=self.program_sources[p+80]
                row['set_name']=guest_string(self,p+68);row['set_namespace']=guest_string(self,p+256)
            rows.append(row)
        return rows
    def put(self,p,v):self.uc.mem_write(p,struct.pack('<I',v&0xffffffff))
    def setup_modifiers(self,actors,fields,aspects=(),range_bits=0x3f800000,per_level=0,fight=0):
        fields=copy.deepcopy(fields);fields['namespaces']=[]
        self.setup_conditions(actors,0,[],fields)
        self.uc.mem_write(0x10018000,b'\0')
        self.put(0x4a8efe94,self.call(0x4a1f57d8,0x4a8fbaa4,0x10018000))
        for i in range(2):self.put(0x10040000+i*0x1000+0x800+0x1d8,0x4a8fbaa4)
        # Explicit current Aspect mapping. Real lookups and nonlinear getters
        # execute; an absent Aspects section is not a fabricated mapping.
        a=0x100b0000
        for i,(name,alias,limit) in enumerate(aspects):
            for j,s in enumerate((name,alias)):
                self.uc.mem_write(0x10018000,s.encode()+b'\0')
                self.put(a+12*i+4*j,self.call(0x4a1f57d8,0x4a8fbaa4,0x10018000))
            self.put(a+12*i+8,limit)
        for off,v in enumerate((a,a+12*len(aspects),a+12*len(aspects))):self.put(0x4a90cc24+off*4,v)
        self.put(0x4a90cc34,range_bits);self.put(0x4a90cc38,per_level)
        self.put(0x4a902364,0x10030000 if fight else 0) # Only expiration requires absent Fight.
        self.uc.mem_write(0x4a90cc70,b'\0') # runtime diagnostic logging disabled
        self.state=0x100c0000;self.uc.mem_write(self.state,bytes(0x40));self.put(self.state,0x100c0080);self.put(0x100c0080,0x10070000)
        self.records={};self.next_id=0
    def trace_queries(self):
        self.query_trace=[]
        def observe(uc,a,n,c):
            args=uc.reg_read(UC_ARM_REG_R1);node=self.read32(args+4)
            start,end=self.read32(node+80),self.read32(node+84)
            self.query_trace.append([guest_string(self,node+32),guest_string(self,node+56),
                [guest_string(self,self.read32(p)+8) for p in range(start,end,4)],guest_string(self,self.read32(args+8))])
        return self.uc.hook_add(UC_HOOK_CODE,observe,begin=0x4a6e0360,end=0x4a6e0360)
    def apply(self,indices,incoming=0,source=0):
        h=self.trace_queries()
        try:return self._apply(indices,incoming,source)
        finally:self.uc.hook_del(h)
    def _apply(self,indices,incoming=0,source=0):
        # Explicit adapter for the temporary record builder in 700298/6ff9f0.
        # Incoming/source identities are supplied; target getter, Frames and
        # the full 6ff11c dispatch execute as original ARM, not the full callers.
        start=0x100c1000
        self.trace=[];self.active=False
        for i,index in enumerate(indices):
            p=start+56*i;data=self.actions[index]
            self.uc.mem_write(p,bytes(56));self.put(p+4,0x10040000+source*0x1000)
            self.put(p+8,self.call(0x4a6e415c,data,0x10040000+incoming*0x1000));self.put(p+12,data)
            frame=self.read32(data+24)
            if frame:self.put(p+20,self.call(0x4a6fb5d0,self.call(0x4a20e7dc,frame)))
        self.uc.mem_write(0x100c0800,struct.pack('<3I',start,start+56*len(indices),start+56*len(indices)))
        self.call(0x4a6ff11c,self.state,0x100c0800)
        self.identify_records()
        return self.snapshot_modifiers()
    def tick(self):
        h=self.trace_queries()
        try:self.call(0x4a7010d8,self.state,0)
        finally:self.uc.hook_del(h)
        return self.snapshot_modifiers()
    def undo(self,index=0):
        rec=self.read32(self.read32(self.state+16)+4*index);h=self.trace_queries()
        try:self.call(0x4a6fcc1c,self.state,rec,1)
        finally:self.uc.hook_del(h)
        return self.snapshot_modifiers()
    def update_variable(self,name,value):
        for i in range(2):
            header=self.read32(0x10040000+i*0x1000+0x2f4)
            def walk(p):
                if not p:return
                walk(self.read32(p+8))
                if guest_string(self,p+16)==name:self.put(p+28,value)
                walk(self.read32(p+12))
            walk(self.read32(header+4))
    def identify_records(self):
        # Stable IDs for observed real retained allocations, including the
        # namespace references deliberately left behind without Fight.
        for q in range(self.read32(self.state+16),self.read32(self.state+20),4):
            p=self.read32(q)
            if p not in self.records:self.records[p]=self.next_id;self.next_id+=1
    def snapshot_modifiers(self):
        self.identify_records()
        def record(p):
            if p not in self.records:self.records[p]=self.next_id;self.next_id+=1
            data=self.read32(p+12)
            return [self.records[p],self.actions.index(data),self.uc.mem_read(p,1)[0],
                (self.read32(p+4)-0x10040000)//0x1000,
                (self.read32(p+8)-0x10040000)//0x1000 if self.read32(p+8) else 0xffffffff,
                self.read32(p+16),self.read32(p+20)]
        active=[record(self.read32(p)) for p in range(self.read32(self.state+16),self.read32(self.state+20),4)]
        names=[guest_string(self,self.read32(p)) for p in range(self.read32(self.state+28),self.read32(self.state+32),4)]
        namespaces=[]
        def walk(p):
            if not p:return
            walk(self.read32(p+8));slot=p+28
            namespaces.append([guest_string(self,p+16),[record(self.read32(q)) for q in range(self.read32(slot),self.read32(slot+4),4)]])
            walk(self.read32(p+12))
        walk(self.read32(self.read32(0x4a90d6fc)+4))
        attributes=[];damage=[]
        empty=self.read32(0x4a8efe94)
        for i in range(2):
            obj=0x10040000+i*0x1000;info=self.read32(obj+500);values=[]
            for q in range(self.read32(info+0x1dc),self.read32(info+0x1e0),4):
                b=self.read32(q)
                for p in range(b,b+128,8):
                    if self.read32(p)!=empty:values.append([guest_string(self,self.read32(p)),self.read32(p+4)])
            attributes.append(sorted(values));damage.append([self.read32(p) for p in range(self.read32(obj+0x1d0),self.read32(obj+0x1d4),4)])
        return [active,names,sorted(namespaces),attributes,damage]
