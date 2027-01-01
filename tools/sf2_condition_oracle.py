"""Actual Conditions factory, persistent expressions, predicates and registries.

No predicate, expression, getter, matcher, RTTI or registry lookup is a sink.
Current actor/playback/equipment fields are explicit fixtures.
"""
import struct
import xml.etree.ElementTree as ET
from sf2_trigger_oracle import OriginalTrigger, VTABLES, portable_node
from sf2_attack_assets import guest_string
from sf2_handler_oracle import OriginalHandlers

TAGS = {'Random':11,'Style':12,'Combo':13,'CurrentAnimation':14,
        'CurrentInterval':15,'Health':16,'Item':17,'Round':18,'Bullets':19,
        'MagicCharge':20,'Pain':21,'PerkStart':22,
        'Equal':23,'Greater':23,'GreaterEqual':23,'Less':23,'LessEqual':23}
RANGES = (13,14,16,19,20,21)
VT = {0x4a8edfa8:11,0x4a8edf78:12,0x4a8edf60:13,0x4a8edf48:14,
      0x4a8edeb8:15,0x4a8edf30:16,0x4a8edea0:17,0x4a8edf90:18,
      0x4a8edf00:19,0x4a8edee8:20,0x4a8edf18:21,0x4a8ede70:22,0x4a8edfc0:23}

class OriginalConditions(OriginalTrigger, OriginalHandlers):
    vtables = dict(VTABLES, **{})
    vtables.update(VT)
    def build(self, xml):
        self.rewind()
        # PerkStart captures the parent Perk's name during construction.
        self.string(0x10070060,'OwnerPerk')
        doc=self.parse_document(ET.tostring(xml),0x10022000)
        self.trigger=0x10071000
        self.call(0x4a6f8d88,self.trigger)
        self.uc.mem_write(self.trigger,struct.pack('<I',0x10070000))
        self.call(0x4a6f93d4,self.trigger,self.read32(self.child(doc,'Trigger')))
        self.predicates={};self.nodes=[]
        def read(p):
            idx=len(self.nodes);self.predicates[p]=idx
            kind=self.vtables[self.read32(p)];self.nodes.append((p,kind))
            if kind==7:
                for q in range(self.read32(p+24),self.read32(p+28),4):read(self.read32(q))
        for q in range(self.read32(self.trigger+28),self.read32(self.trigger+32),4):read(self.read32(q))
        return self.payloads()
    def payloads(self):
        result=[]
        for p,k in self.nodes:
            row={'kind':k,'invert':self.uc.mem_read(p+4,1)[0],'player':self.read32(p+8)}
            if k in (5,7):row['value']=self.read32(p+20)
            if k in RANGES or k==12:
                o=32 if k==14 else 20
                row['bounds']=[self.read32(p+o),self.read32(p+o+4),*self.uc.mem_read(p+o+8,2)]
            if k in (6,14,15,17,22):row['name']=guest_string(self,p+20)
            if k in (6,15,17):row['type']=guest_string(self,p+32)
            if k==17:row['subtype']=guest_string(self,p+44)
            if k==19:row['type']=guest_string(self,p+384)
            result.append(row)
        return result
    def setup_conditions(self, actors, me, mods, fields):
        super().setup(actors,me,(99,0,0,actors[0][1],0),mods)
        for p,k in self.nodes:self.uc.mem_write(p+16,bytes(4))
        def put(p,value):self.uc.mem_write(p,struct.pack('<I',value))
        self.uc.mem_write(0x4a8fbe38,struct.pack('<I',1))
        self.uc.mem_write(0x4a8fbe30,struct.pack('<2I',0x12345678,0))
        cursor=0x10090000
        def alloc(size):
            nonlocal cursor
            p=cursor;cursor=(cursor+size+15)&~15;self.uc.mem_write(p,bytes(size));return p
        for i,row in enumerate(fields['actors']):
            p=0x10040000+i*0x1000;info=p+0x800
            # A real base ModelInfo object supplies valid RTTI for PerkStart.
            self.call(0x4a702be8 if row['player_info'] else 0x4a6d7548,info)
            put(p+0x1f4,info);put(p+0x620,0 if row['parent']==0xffffffff else 0x10040000+row['parent']*0x1000)
            for offset,key in [(0x670,'pain_bits'),(0x698,'combo'),(0x6f0,'magic_bullet'),(0x6f4,'raid_bullet'),
                               (0x6ec,'charge_bits'),(0x244,'style'),(0x680,'round')]:put(p+offset,row[key])
            self.uc.mem_write(info+0x8d,bytes([row['is_player']&255]))
            self.call(0x4a27ca8c,info+0x1a8,row['health_bits'])
            # PlayerInfo's real RTTI table, used only when explicitly requested.
            playback=alloc(0x100);put(p+0x630,playback)
            move=0
            if row['animation'] is not None:
                name,templates=row['animation'];move=alloc(0x180)
                self.string(move+0x7c,name)
                entries=alloc(12*len(templates))
                for j,name in enumerate(templates):self.string(entries+j*12,name)
                put(move+0xa8,entries);put(move+0xac,entries+12*len(templates))
            put(playback+0x20,move)
            # Getter 494b78 reads model state facing before playback source frame.
            state=alloc(0x200);put(p+0x628,state)
            self.uc.mem_write(state+0x24,bytes([1]));put(state+0x34,row['frame'])
            intervals=alloc(4*(len(row['intervals'])+1))
            for j,(name,kind) in enumerate(row['intervals']):
                entry=alloc(0x30);self.string(entry+12,name);put(entry+24,kind);put(intervals+j*4,entry)
            put(playback+8,intervals);put(playback+12,intervals+4*len(row['intervals']))
            # Genuine ModelInfo virtual enumerates slot POINTERS, dereferenced
            # by the actual Item predicate. Empty slot pointers are ignored.
            slots={'Skeleton':0xd4,'Weapon':0xd8,'Armor':0xdc,'Helm':0xe0,
                   'Ranged':0xe4,'Magic':0xe8,'RaidCharge':0x1e8,'RaidPotion':0x1ec}
            for name,kind,subtype in row['items']:
                item=alloc(0x100);self.string(item+0x4c,name);self.string(item+0x70,kind);self.string(item+0x7c,subtype)
                put(info+slots[subtype if kind=='RaidConsumable' else kind],item)
        put(0x100700e8,0x10040000+fields['owner']*0x1000)
        # The real manager map<string,vector<modifier*>>. Real lookup inserts
        # absent namespaces and actual 6fec2c traverses names from mod+0xc.
        sentinel=alloc(32);put(sentinel+8,sentinel);put(sentinel+12,sentinel)
        put(0x4a90d6fc,sentinel);put(0x4a90d700,0);self.namespace_slots={}
        for name,names in fields['namespaces']:
            self.string(0x10056000,name)
            slot=self.call(0x4a6fe8f8,0x4a90d6fc,0x10056000)
            values=alloc(4*(len(names)+1))
            for j,name in enumerate(names):
                mod=alloc(0x20);data=alloc(0x40);self.string(data+28,name);put(mod+12,data);put(values+j*4,mod)
            put(slot,values);put(slot+4,values+4*len(names));put(slot+8,values+4*len(names))
            self.namespace_slots[name]=slot
        # Current PerkStart hash registry. Actual predicate lookup traverses
        # fixture entries; misses below execute the real account load/insert.
        buckets=alloc(4);put(0x4a90d6ec,buckets);put(0x4a90d6f0,buckets+4)
        put(0x4a90d6f4,buckets+4);put(0x4a90d6f8,len(fields['starts']))
        self.start_entries={}
        for name,count in fields['starts']:
            entry=alloc(20);put(entry,self.read32(buckets));self.string(entry+4,name)
            put(entry+16,count);put(buckets,entry);self.start_entries[name]=entry
        # LCG global is addressed through the original random state's pointer.
        if 'queries' in fields:
            q=fields['queries']
            self.extras=q['extras'];self.context=q['context'];self.fields=q['handlers']
            self.fight_present=q['fight_present'];self.fight_type=q['fight_type']
            self.setup_query_fields();self.setup_context_fields();self.setup_handler_fields()
            # The Condition fixture has already constructed real ModelInfo and
            # populated playback/equipment. Query fixtures only add live fields.
            self.uc.mem_write(0x10008600,struct.pack('<3I',*q['settings']))
            put(0x4a90cc30,0x10008600)
            for i,values in enumerate(q['numbers']):
                p=0x10040000+i*0x1000
                for off,value in zip((0x254,0x6ac,0x6b0), (values[4],values[8],values[9])):put(p+off,value)
                self.uc.mem_write(p+0x216,bytes([values[10]&255]))
                self.uc.mem_write(p+0x660,bytes([values[11]&255]))
        put(self.random_address(),fields['random_state'])
        # A preinitialized account singleton: the actual accessor, hash lookup,
        # manager load/insert and rehash all execute. No account lookup sink.
        if 'account' in fields:
            put(0x4a909978,1)
            table=0x4a909984;buckets=alloc(4)
            put(table+4,buckets);put(table+8,buckets+4);put(table+12,buckets+4);put(table+16,len(fields['account']))
            self.account_entries={}
            for name,count in fields['account']:
                entry=alloc(24);put(entry,self.read32(buckets));self.string(entry+4,name)
                put(entry+20,count);put(buckets,entry);self.account_entries[name]=entry
        self.utc_calls=0

    def object_miss_names(self):
        known={'Nodes','Pivot','Wall','Floor','COM'};names=[]
        def walk(p):
            if not p:return
            walk(self.read32(p+8));name=guest_string(self,p+16)
            if name not in known:names.append(name)
            walk(self.read32(p+12))
        walk(self.read32(self.read32(0x4a904d80)+4))
        return names
    def random_address(self):
        # 6ea9b4 loads the same state pointer used by UniformFloatRandom.
        return self.read32(0x4a8efdd8)
    def run_conditions(self):
        from unicorn import UC_HOOK_CODE
        from unicorn.arm_const import UC_ARM_REG_R1
        self.query_trace=[];self.account_loads=0
        def observe(uc,address,size,context):
            args=uc.reg_read(UC_ARM_REG_R1);node=self.read32(args+4)
            start,end=self.read32(node+0x50),self.read32(node+0x54)
            self.query_trace.append([guest_string(self,node+0x20),guest_string(self,node+0x38),
                [guest_string(self,self.read32(p)+8) for p in range(start,end,4)],
                guest_string(self,self.read32(args+8))])
        hook=self.uc.hook_add(UC_HOOK_CODE,observe,begin=0x4a6e0360,end=0x4a6e0360)
        def loaded(*args):self.account_loads+=1
        ah=self.uc.hook_add(UC_HOOK_CODE,loaded,begin=0x4a5b1d68,end=0x4a5b1d68)
        try:return self.run(False)
        finally:self.uc.hook_del(hook);self.uc.hook_del(ah)

    def snapshot(self):
        # Inspect actual containers without lookup (inspection cannot insert).
        namespaces=[]
        def walk(p):
            if not p:return
            walk(self.read32(p+8))
            slot=p+28;names=[]
            for q in range(self.read32(slot),self.read32(slot+4),4):
                names.append(guest_string(self,self.read32(self.read32(q)+12)+28))
            namespaces.append([guest_string(self,p+16),names]);walk(self.read32(p+12))
        walk(self.read32(self.read32(0x4a90d6fc)+4))
        starts=[]
        for bucket in range(self.read32(0x4a90d6ec),self.read32(0x4a90d6f0),4):
            entry=self.read32(bucket)
            while entry:
                starts.append([guest_string(self,entry+4),self.read32(entry+16)]);entry=self.read32(entry)
        selected=[(self.read32(p+16)-0x10040000)//0x1000 if self.read32(p+16) else 0xffffffff for p,k in self.nodes]
        bounds=[[self.read32(p+(32 if k==14 else 20)),self.read32(p+(36 if k==14 else 24))]
                for p,k in self.nodes if k in RANGES or k==12]
        return [selected,bounds,self.read32(self.random_address()),sorted(namespaces),sorted(starts)]
