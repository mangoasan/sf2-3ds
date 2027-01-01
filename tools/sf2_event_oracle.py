"""Remaining Perk Events with genuine namespace hash lookup/insertion.

Only current actor/Move fields and namespace payload values are fixtures.
The original factories, parsers, predicates, hash table, animation matcher,
signed remainder and Trigger destructor execute unmodified.
"""
import struct
from sf2_trigger_oracle import OriginalTrigger, VTABLES, EVENTS, number, portable_node
from sf2_attack_assets import guest_string

EVENT_CODES = dict(EVENTS, HitPreCrit=5, HitPostCrit=6, PostHit=7,
                   AnimationStart=9, AnimationEnd=10, ModExpires=11)
KINDS = {'AnimationStart':8, 'AnimationEnd':8, 'HitPreCrit':9,
         'HitPostCrit':9, 'PostHit':9, 'ModExpires':10}
NS_KINDS = {'StepFrame':1, 'Animation':5, 'Defense':2, 'Critical':3,
            'Shock':3, 'Block':3, 'Damage':4, 'ModExpires':2, 'ParentPerk':6}

def bits(value):
    # The original XML float reader canonicalizes textual nan to -qNaN.
    if isinstance(value,str) and value.lower()=='nan':return 0xffc00000
    return struct.unpack('<I',struct.pack('<f',float(value)))[0]

def event_node(n):
    if n.tag in EVENTS:
        d=portable_node(n,True)
    else:
        d=dict(kind=KINDS[n.tag],invert=int(0<number(n.get('Not','0'))<0x80000000),
               player=1 if n.get('Player','') in ('','Me') else 2 if n.get('Player')=='Enemy' else 0,
               value=EVENT_CODES[n.tag],parameter=0,selected=0xffffffff,
               name=n.get('Defense' if KINDS[n.tag]==9 else 'Name',''),children=[])
    if d['kind']>=8:
        d['filter']=dict(namespace_name=n.get('Namespace','') if d['kind']==10 else '',
            animation=n.get('Animation','') if d['kind']==9 else '',
            block=number(n.get('Block','-1')),critical=number(n.get('Critical','-1')),
            shock=number(n.get('Shock','-1')),damage_min_bits=bits(n.get('DamageMin','-1')),
            damage_max_bits=bits(n.get('DamageMax','-1')),parent_perk=1)
    return d

class OriginalEvents(OriginalTrigger):
    vtables=dict(VTABLES, **{})
    vtables.update({0x4a8ee140:9,0x4a8ee1b8:9,0x4a8ee1a0:9,
                    0x4a8ee158:8,0x4a8ee188:8,0x4a8ee170:10})
    def observe(self, uc, address, size, context):
        # HitPreCrit/HitPostCrit are tail branches to the same genuine body.
        if address not in (0x4a6f28dc,0x4a6f28e0):
            super().observe(uc,address,size,context)
    def filters(self):
        result=[]
        for p,k in self.nodes:
            if k>=8:
                result.append(dict(namespace_name=guest_string(self,p+36) if k==10 else '',
                    animation=guest_string(self,p+36) if k==9 else '',
                    **{name:self.read32(p+offset) if k==9 else default for name,offset,default in
                       [('block',48,0xffffffff),('critical',52,0xffffffff),('shock',56,0xffffffff),
                        ('damage_min_bits',60,0xbf800000),('damage_max_bits',64,0xbf800000)]},parent_perk=1))
        return result
    def setup_event(self, actors, me, event, mods, payload):
        super().setup(actors,me,event,mods)
        self.string(0x10050010,payload.get('namespace_name',''))
        self.ns=0x10052000
        self.uc.mem_write(self.ns,bytes(24))
        # Real bucket allocation, later real lookup/insert (not a lookup sink).
        self.call(0x4a40e614,self.ns,1)
        self.values={}
        cursor=0x10080000
        for key,kind,word,text,animation in payload['entries']:
            self.string(0x10055000,key)
            slot=self.call(0x4a40e7c4,self.ns,0x10055000)
            value=word
            if kind in (2,3,4):
                value=cursor;cursor+=32
                if kind==2:self.string(value,text)
                else:self.uc.mem_write(value,struct.pack('<I',word))
            elif kind==5:
                value=0
                if animation is not None:
                    value=cursor;cursor+=0x200
                    self.uc.mem_write(value,bytes(0xb4))
                    self.string(value+0x7c,animation[0])
                    start=cursor;cursor+=12*len(animation[1])
                    for i,name in enumerate(animation[1]):self.string(start+12*i,name)
                    self.uc.mem_write(value+0xa8,struct.pack('<3I',start,cursor,cursor))
            elif kind==6:value=0x10070000 if word==1 else 0x10070100 if word else 0
            self.uc.mem_write(slot,struct.pack('<I',value))
            self.values[key]=[key,kind,word,text,animation]
    def namespace_snapshot(self):
        result=[]
        for bucket in range(self.read32(self.ns+4),self.read32(self.ns+8),4):
            p=self.read32(bucket)
            while p:
                key=guest_string(self,p+4);value=self.read32(p+16)
                if key in self.values:
                    record=self.values[key]
                    # Compare actual values as well as key/count mutations.
                    kind=record[1]
                    if kind in (0,1) and value!=record[2]:raise RuntimeError('Namespace word changed')
                    if kind==2 and guest_string(self,value)!=record[3]:raise RuntimeError('Namespace text changed')
                    if kind in (3,4) and self.read32(value)!=record[2]:raise RuntimeError('Namespace payload changed')
                    if kind==5:
                        animation=None if not value else [guest_string(self,value+0x7c),
                            [guest_string(self,q) for q in range(self.read32(value+0xa8),self.read32(value+0xac),12)]]
                        if animation!=record[4]:raise RuntimeError('Namespace animation changed')
                    if kind==6 and value!=(0x10070000 if record[2]==1 else 0x10070100 if record[2] else 0):
                        raise RuntimeError('Namespace Perk identity changed')
                    result.append(record)
                else:
                    if value:raise RuntimeError('Inserted namespace value is not null')
                    result.append([key,0,0,'',None])
                p=self.read32(p)
        if len(result)!=self.read32(self.ns+16):raise RuntimeError('Namespace count differs')
        return sorted(result)
