"""Execute actual Trigger parser/factories, predicates and the caller.

The runtime subset is explicit. No predicate body is intercepted. Actor fields
and manager lookup results are fixtures; action application is a boundary sink.
"""
import struct
import xml.etree.ElementTree as ET
from unicorn import UC_HOOK_CODE
from unicorn.arm_const import UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3, UC_ARM_REG_PC, UC_ARM_REG_LR
from sf2_numeric_oracle import OriginalNumeric
from sf2_attack_assets import guest_string

STAGES = {'StartStance': 1, 'Fight': 2, 'EndStance': 3}
EVENTS = {'RoundStageStart': 1, 'EveryFrame': 2, 'Style': 3, 'Combo': 4,
          'MagicCharged': 8, 'AreaEnter': 12, 'AreaExit': 13}
VTABLES = {0x4a8ee0b0: 1, 0x4a8ee0c8: 1, 0x4a8ee0e0: 1,
           0x4a8ee0f8: 1, 0x4a8ee128: 2, 0x4a8ee110: 3,
           0x4a8ede40: 4, 0x4a8ede58: 5, 0x4a8ede88: 6, 0x4a8eded0: 7}

def number(text):
    import re
    match = re.match(r'\s*([+-]?\d+)', text)
    return int(match[1]) & 0xffffffff if match else 0

def supported(node, events=False):
    if events:
        return node.tag in EVENTS and (node.tag != 'EveryFrame' or node.get('Step','0').strip() in ('','0'))
    if node.tag == 'Operator': return all(supported(n) for n in node)
    return node.tag in ('InTheArea', 'RoundStage') or (node.tag == 'ModExists' and not node.get('Namespace',''))

def portable_node(n, events=False):
    player = n.get('Player','')
    player = 1 if player in ('','Me') else 2 if player == 'Enemy' else 0
    inv = int(0 < (number(n.get('Not','0')) ^ 0x80000000) - 0x80000000)
    kind = (2 if n.tag == 'RoundStageStart' else 3 if n.tag == 'EveryFrame' else 1) if events else {
        'InTheArea':4,'RoundStage':5,'ModExists':6,'Operator':7}[n.tag]
    value = EVENTS[n.tag] if events else STAGES.get(n.get('Name',''),0) if kind==5 else {'Or':1,'And':2}.get(n.get('Type',''),0) if kind==7 else 0
    parameter = STAGES.get(n.get('Name',''),0) if kind==2 else number(n.get('Step','0')) if kind==3 else 0
    return dict(kind=kind,invert=inv,player=player,value=value,parameter=parameter,selected=0xffffffff,
                name=n.get('Name','') if kind==6 else '',children=[portable_node(c) for c in n] if kind==7 else [])

class OriginalTrigger(OriginalNumeric):
    def __init__(self):
        super().__init__()
        self.call(0x4a6dbcc0, 0x10070000)
        self.trace=[]; self.active=False
        self.predicates={}
        self.vtables=getattr(self,'vtables',VTABLES)
        for v in self.vtables:
            a=self.read32(v+12)
            self.uc.hook_add(UC_HOOK_CODE,self.observe,begin=a,end=a)
        self.checkpoint()
    def observe(self, uc, address, size, context):
        if self.active:
            p=uc.reg_read(UC_ARM_REG_R0)
            self.trace.append([self.predicates[p],uc.reg_read(UC_ARM_REG_R2)])
    def build(self, xml):
        self.rewind()
        doc=self.parse_document(ET.tostring(xml),0x10022000)
        pointer=self.read32(self.child(doc,'Trigger'))
        self.trigger=0x10071000
        self.call(0x4a6f8d88,self.trigger)
        self.uc.mem_write(self.trigger,struct.pack('<I',0x10070000))
        self.call(0x4a6f93d4,self.trigger,pointer)
        self.predicates={};self.nodes=[]
        def read(p):
            idx=len(self.nodes);self.predicates[p]=idx
            kind=self.vtables[self.read32(p)];self.nodes.append((p,kind))
            kids=[]
            if kind==7:kids=[read(self.read32(q)) for q in range(self.read32(p+24),self.read32(p+28),4)]
            return [kind,self.uc.mem_read(p+4,1)[0],self.read32(p+8),self.read32(p+16) if kind<=3 or kind>=8 else self.read32(p+20) if kind in (5,7) else 0,
                    self.read32(p+24) if kind in (2,3) else 0,guest_string(self,p+20) if kind==6 else guest_string(self,p+24) if kind>=8 else '',kids]
        signature=[]
        for offset in (16,28):
            signature.append([read(self.read32(q)) for q in range(self.read32(self.trigger+offset),self.read32(self.trigger+offset+4),4)])
        return signature
    def setup(self, actors, me, event, mods):
        base=0x10040000
        for i,(enemy,stage,area) in enumerate(actors):
            p=base+i*0x1000
            self.uc.mem_write(p,bytes(0x800))
            self.uc.mem_write(p+0x1e4,struct.pack('<I',base+enemy*0x1000))
            self.uc.mem_write(p+0x210,struct.pack('<I',stage))
            self.uc.mem_write(p+0x662,bytes([area&255]))
        code,emitter,target,stage,namespace=event
        self.uc.mem_write(base+target*0x1000+0x210,struct.pack('<I',stage))
        self.uc.mem_write(0x10050000,struct.pack('<4I',code,0x10052000 if namespace else 0,base+emitter*0x1000,base+target*0x1000))
        names=[]
        for i,name in enumerate(mods):
            p=0x10054000+i*32;self.string(p,name);names.append(p)
        if names:self.uc.mem_write(0x10053000,struct.pack('<%dI'%len(names),*names))
        self.uc.mem_write(0x10051000,struct.pack('<3I',0x10053000,0x10053000+4*len(names),0x10053000+4*len(names)))
        self.actor=base+me*0x1000
        for p,k in self.nodes:
            if 4<=k<=7:self.uc.mem_write(p+16,struct.pack('<I',0))
    def run(self, events, seed=0x13579bdf):
        self.trace=[];self.active=True
        try:result=self.call(0x4a6f8f60 if events else 0x4a6f8fd4,self.trigger,0x10050000 if events else self.actor,seed if events else 0x10051000)
        finally:self.active=False
        # Real events ignore incoming r2 on this subset. Verify the register
        # chaining nevertheless at each invocation, using the genuine result.
        selected=[(self.read32(p+16)-0x10040000)//0x1000 if self.read32(p+16) else 0xffffffff for p,k in self.nodes if 4<=k<=7]
        return result,[i for i,r2 in self.trace],selected,list(self.trace)
    def caller(self, code, forced=False, enabled=True):
        """Real 700814. Explicit selected-candidate/prior-modifier fixtures.

        Manager caches/action application are outside this closure. Neither
        Trigger fold nor a predicate is skipped. Forced mode skips Events in
        the original and still runs Conditions.
        """
        u=self.uc
        # A manager with one actor record and one enabled perk association.
        u.mem_write(0x10060000,bytes(0x100))
        u.mem_write(0x1006001c,struct.pack('<2I',0x10060100,0x10060104))
        u.mem_write(0x10060100,struct.pack('<I',0x10060200))
        u.mem_write(0x10060200,struct.pack('<I',self.actor))
        u.mem_write(0x10060210,struct.pack('<2I',0x10060300,0x10060304))
        u.mem_write(0x10060300,struct.pack('<I',0x10060400))
        u.mem_write(0x10060400,struct.pack('<2I',0x10070000,int(enabled)))
        u.mem_write(0x10060500,struct.pack('<2I',0x10060600,0x10060604))
        u.mem_write(0x10060600,struct.pack('<I',self.trigger))
        u.mem_write(0x10060700,bytes(4))
        u.mem_write(0x1006081c,bytes(u.mem_read(0x10051000,12)))
        calls=[];self.trace=[]
        def boundary(uc,a,n,c):
            if a==0x4a6fb330:value=0x10060500
            elif a==0x4a6fb29c:value=0x10060800
            elif a==0x4a40e7c4:value=0x10060700
            else:
                calls.append(hex(a));value=1
            uc.reg_write(UC_ARM_REG_R0,value);uc.reg_write(UC_ARM_REG_PC,uc.reg_read(UC_ARM_REG_LR))
        hooks=[u.hook_add(UC_HOOK_CODE,boundary,begin=a,end=a) for a in
               (0x4a6fb330,0x4a6fb29c,0x4a40e7c4,0x4a6ff9f0,0x4a700298,0x4a700238)]
        # caller's event code is parameter 3; its source payload is parameter 2.
        self.active=True
        try:
            result=self.call(0x4a700814,0x10060000,self.actor,code,0,self.trigger if forced else 0)
        finally:
            self.active=False
            for h in hooks:u.hook_del(h)
        return result,calls,list(self.trace)
