#!/usr/bin/env python3
"""Condition bodies against genuine ARM factories/predicates and ARM11 C.

All 630 source records, including the 159 composed query records, execute
in one actor/Fight/Coord/Variable environment. PerkStart cache misses execute
real account access and insertion. No query/predicate answers are precomputed.
"""
import argparse
import ctypes as C
import hashlib
import importlib.util
import json
import struct
import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path
from sf2_recovery import ROOT, INPUT, sha256, temp_path
from sf2_condition_oracle import OriginalConditions, TAGS, RANGES
from sf2_trigger_oracle import portable_node, number
import sf2_condition_bindings as bindings
from unicorn import UC_HOOK_CODE
from unicorn.arm_const import UC_ARM_REG_R2

spec=importlib.util.spec_from_file_location('trigger_verify',ROOT/'tools/verify-perk-trigger.py')
shared=importlib.util.module_from_spec(spec);spec.loader.exec_module(shared)
Text=shared.Text;U=C.c_uint32
class Program(C.Structure):_fields_=[('root',C.c_void_p),('capacity',C.c_size_t),('depth',U)]
class Workspace(C.Structure):_fields_=[('scratch',C.c_void_p),('size',C.c_size_t),('capacity',C.c_size_t),('depth',U)]
class Data(C.Structure):_fields_=[('first',Program),('second',Program)]+[(k,U) for k in ('min_bits','max_bits','min_absent','max_absent')]+[(k,Text) for k in ('namespace_name','type','subtype')]
class Interval(C.Structure):_fields_=[('name',Text),('type',U)]
class Item(C.Structure):_fields_=[(k,Text) for k in ('name','type','subtype')]
KEYS=('parent','health_bits','pain_bits','combo','magic_bullet','raid_bullet','charge_bits','style','round','frame','is_player','player_info')
class Actor(C.Structure):_fields_=[(k,U) for k in KEYS]+[('animation',C.c_void_p),('intervals',C.c_void_p),('interval_count',C.c_size_t),('items',C.c_void_p),('item_count',C.c_size_t)]
class Namespace(C.Structure):_fields_=[('name',Text),('mods',C.c_void_p),('count',C.c_size_t)]
class Map(C.Structure):_fields_=[('entries',C.c_void_p),('count',C.c_size_t),('capacity',C.c_size_t)]
class Start(C.Structure):_fields_=[('name',Text),('count',U)]
class Runtime(C.Structure):_fields_=[('actors',C.c_void_p),('count',C.c_size_t),('owner',U),('random',C.c_void_p),('namespaces',C.c_void_p),('starts',C.c_void_p),('resolve',C.c_void_p),('resolve_context',C.c_void_p),('workspace',Workspace),('first',C.c_void_p),('second',C.c_void_p),('capacity',C.c_size_t),('numeric',C.c_void_p),('numeric_size',C.c_size_t),('account',C.c_void_p),('live_intervals',C.c_void_p),('live_magic',C.c_void_p),('live_health',C.c_void_p)]
class Account(C.Structure):_fields_=[('entries',C.c_void_p),('count',C.c_size_t)]
class Binding(C.Structure):_fields_=[('runtime',C.c_void_p),('actors',C.c_void_p),('handlers',C.c_void_p)]

def bits(f):return struct.unpack('<I',struct.pack('<f',float(f)))[0]
def node(n):
    if n.tag not in TAGS:
        d=portable_node(ET.Element(n.tag,n.attrib));d['children']=[node(c) for c in n if c.tag in TAGS or c.tag in ('Operator','InTheArea','RoundStage','ModExists')] if n.tag=='Operator' else []
    else:
        d=dict(kind=TAGS[n.tag],invert=int(0<number(n.get('Not','0'))<0x80000000),player=1 if n.get('Player','') in ('','Me') else 2 if n.get('Player')=='Enemy' else 0,
            value=0,parameter=0,selected=0xffffffff,name=n.get('Name','') if TAGS[n.tag] in (14,15,17) else 'OwnerPerk' if TAGS[n.tag]==22 else '',children=[])
    k=d['kind'];data=dict(min_bits=0,max_bits=0,min_absent=int('Min' not in n.attrib),max_absent=int('Max' not in n.attrib),namespace_name=n.get('Namespace','') if k==6 else '',type=n.get('Type','') if k in (15,17,19) else '',subtype=n.get('Subtype','') if k==17 else '',first='',second='')
    if k in RANGES:data.update(first=n.get('Min',''),second=n.get('Max',''))
    elif k==12:
        styles={'Turtle':0,'Hard':1,'Brutal':2,'Aggressive':3,'Crazy':4,'Fantastic':5}
        for name in ('Min','Max'):
            v=styles.get(n.get(name,''));data[name.lower()+'_bits']=bits(v) if v is not None else 0
            data[name.lower()+'_absent']=int(v is None)
    elif k==11:data['first']=n.get('Chance','')
    elif k==18:data['first']=n.get('Number','')
    elif k==23:data['first']='?Compare['+n.get('Value1','')+','+n.get('Value2','')+','+n.tag+']'
    elif k==15:d['value']={'Attack':4,'Block':5,'Invulnerable':6,'Invisible':7}.get(n.get('Type',''),0)
    if k>=11 or k==6:d['data']=data
    return d

class Portable(shared.Portable):
    def __init__(self,hard):
        super().__init__(hard)
        self.modules += [str(ROOT/'engine/src/perk_handlers.c'),str(ROOT/'engine/tests/perk_condition_bridge.c')]
        path=temp_path('libsf2-perk-conditions.so')
        subprocess.run(self.flags+['-O2','-fno-fast-math','-ffp-contract=off','-shared','-fPIC']+self.modules+['-lm','-o',str(path)],check=True)
        self.native=C.CDLL(str(path));self.native.sf2_perk_trigger_conditions.argtypes=[C.c_void_p,C.c_size_t,C.c_void_p,C.c_void_p]
        self.native.sf2_perk_string_compile.argtypes=[C.c_void_p,Text,C.c_void_p]
        self.native.sf2_perk_string_init.argtypes=[C.c_void_p,C.c_void_p]
        self.native.sf2_test_condition_resolve.argtypes=[C.c_void_p,U,C.c_void_p,C.c_void_p,C.c_size_t,C.c_void_p]
        self.callback_type=C.CFUNCTYPE(C.c_int,C.c_void_p,U,C.POINTER(bindings.c.strings.Query),C.c_void_p,C.c_size_t,C.POINTER(C.c_size_t))
    def alloc(self,raw):
        p=self.cursor;self.cursor=(p+max(len(raw),1)+15)&~15
        if self.cursor>0x10670000:raise RuntimeError('Condition fixture allocation limit')
        self.arm.uc.mem_write(p,raw);return p
    def text(self,s):
        raw=s.encode();b=C.create_string_buffer(raw);self.keep.append(b)
        return Text(C.addressof(b),len(raw)),[self.alloc(raw+b'\0'),len(raw)]
    def words(self,values):return self.alloc(struct.pack('<%dI'%len(values),*values))
    def begin(self,spec,append=False):
        if not append:self.keep=[];self.order=[];self.cursor=0x10400000;self.object_miss_names=[]
        self.spec=spec
        def build(spec):
            ns=(shared.Node*len(spec))();np=self.alloc(bytes(44*len(spec)));self.keep.append(ns)
            for i,d in enumerate(spec):
                n=ns[i];self.order.append((n,np+44*i,None,0))
                for k in ('kind','invert','player','value','parameter','selected'):setattr(n,k,d[k])
                n.name,tw=self.text(d['name']);kids,kp=build(d['children']) if d['children'] else (None,0)
                n.children=kids;n.count=len(d['children']);dp=0
                if 'data' in d:
                    data=Data();dd=d['data'];dw=[0]*6
                    for key in ('min_bits','max_bits','min_absent','max_absent'):setattr(data,key,dd[key]);dw.append(dd[key])
                    for key in ('namespace_name','type','subtype'):
                        text,words=self.text(dd[key]);setattr(data,key,text);dw+=words
                    dp=self.words(dw);self.keep.append(data);n.filter=C.addressof(data)
                    # Compile once, then run the same C/native and ARM trees.
                    if n.kind in RANGES or n.kind in (11,18,23):
                        for second in (0,1) if n.kind in RANGES else (0,):
                            text,words=self.text(dd['second' if second else 'first'])
                            storage=C.create_string_buffer(65536);self.keep.append(storage);sp=self.alloc(bytes(65536))
                            work=Workspace(C.addressof(storage),len(storage),1024,16)
                            wp=self.words([sp,65536,1024,16]);tp=self.words(words)
                            program=C.byref(data.second if second else data.first)
                            if n.kind not in RANGES or not dd['max_absent' if second else 'min_absent']:
                                status=self.native.sf2_perk_string_compile(program,text,C.byref(work))
                                other=self.arm.call(self.arm.symbols['sf2_perk_string_compile'],dp+12*second,*words,wp)
                            else:
                                status=self.native.sf2_perk_string_init(program,C.byref(work))
                                other=self.arm.call(self.arm.symbols['sf2_perk_string_init'],dp+12*second,wp)
                            if status or other:raise RuntimeError(f'Condition compile failed {dd}/{status}/{other}')
                    # Update the entry associated with this exact node.
                    index=next(j for j,v in enumerate(self.order) if v[1]==np+44*i)
                    self.order[index]=(n,np+44*i,data,dp)
                self.arm.uc.mem_write(np+44*i,struct.pack('<11I',n.kind,n.invert,n.player,n.value,n.parameter,n.selected,*tw,kp,n.count,dp))
            return ns,np
        self.nodes,self.np=build(spec);self.step_cursor=self.cursor
    def step(self,actors,me,mods,fields):
        self.cursor=self.step_cursor;self.step_keep=[];base_keep=len(self.keep)
        def keep(x):self.keep.append(x);return x
        a=self.arm
        aa=keep((shared.Actor*len(actors))(*(shared.Actor(*r) for r in actors)));ap=self.words([v for row in actors for v in row])
        rows=keep((Actor*len(actors))());rw=[]
        for i,row in enumerate(fields['actors']):
            ar=rows[i]
            for k in KEYS:setattr(ar,k,row[k])
            anp=0
            if row['animation'] is not None:
                name,templates=row['animation'];nt,nw=self.text(name);ts=keep((Text*len(templates))());tw=[]
                for j,name in enumerate(templates):ts[j],w=self.text(name);tw+=w
                tp=self.words(tw);an=keep(shared.Animation(nt,ts,len(ts)));ar.animation=C.addressof(an);anp=self.words(nw+[tp,len(ts)])
            intervals=keep((Interval*len(row['intervals']))());iw=[]
            for j,(name,kind) in enumerate(row['intervals']):intervals[j].name,w=self.text(name);intervals[j].type=kind;iw+=w+[kind]
            ip=self.words(iw);ar.intervals=C.addressof(intervals);ar.interval_count=len(intervals)
            items=keep((Item*len(row['items']))());iw=[]
            for j,values in enumerate(row['items']):
                for k,s in zip(('name','type','subtype'),values):t,w=self.text(s);setattr(items[j],k,t);iw+=w
            itp=self.words(iw);ar.items=C.addressof(items);ar.item_count=len(items)
            rw += [row[k] for k in KEYS]+[anp,ip,len(intervals),itp,len(items)]
        rp=self.words(rw)
        ns=keep((Namespace*(len(fields['namespaces'])+8))());nw=[]
        for i,(name,names) in enumerate(fields['namespaces']):
            ns[i].name,w=self.text(name);ts=keep((Text*len(names))());tw=[]
            for j,s in enumerate(names):ts[j],v=self.text(s);tw+=v
            mp=self.words(tw);ns[i].mods=C.addressof(ts);ns[i].count=len(names);nw+=w+[mp,len(names)]
        nw+=[0]*(4*(len(ns)-len(fields['namespaces'])));nep=self.words(nw)
        nsmap=keep(Map(C.addressof(ns),len(fields['namespaces']),len(ns)));nmp=self.words([nep,nsmap.count,nsmap.capacity])
        starts=keep((Start*(len(fields['starts'])+8))());sw=[]
        for i,(name,count) in enumerate(fields['starts']):starts[i].name,w=self.text(name);starts[i].count=count;sw+=w+[count]
        sw+=[0]*(3*(len(starts)-len(fields['starts'])));sep=self.words(sw)
        startmap=keep(Map(C.addressof(starts),len(fields['starts']),len(starts)));smp=self.words([sep,startmap.count,startmap.capacity])
        accountp=0;account=None
        if 'account' in fields:
            ar=keep((Start*len(fields['account']))());aw=[]
            for i,(name,count) in enumerate(fields['account']):ar[i].name,w=self.text(name);ar[i].count=count;aw+=w+[count]
            av=self.words(aw);account=keep(Account(C.addressof(ar),len(ar)));accountp=self.words([av,len(ar)])
        state=keep(U(fields['random_state']));stp=self.words([state.value])
        scratch=keep(C.create_string_buffer(262144));numeric=keep(C.create_string_buffer(65536))
        first=keep(C.create_string_buffer(8192));second=keep(C.create_string_buffer(8192))
        work=Workspace(C.addressof(scratch),len(scratch),1024,16)
        runtime=keep(Runtime(C.addressof(rows),len(rows),fields['owner'],C.addressof(state),C.addressof(nsmap),C.addressof(startmap),C.cast(self.native.sf2_test_condition_resolve,C.c_void_p).value,0,work,C.addressof(first),C.addressof(second),8192,C.addressof(numeric),len(numeric)))
        runtime.account=C.addressof(account) if account is not None else 0
        handlers=hp=0;extra=None
        if 'queries' in fields:
            handlers,hp,extra=bindings.bind(self,fields['queries'],fields['owner'],fields['random_state'])
        binding=keep(Binding(C.addressof(runtime),C.addressof(aa),C.addressof(handlers) if handlers else 0));runtime.resolve_context=C.addressof(binding)
        trace=[]
        def nt(t):return C.string_at(t.data,t.length).decode() if t.length else ''
        def resolve(opaque,owner,q,out,cap,length):
            v=q.contents;trace.append([nt(v.name),nt(v.property),[nt(v.arguments[i]) for i in range(v.count)],nt(v.value)])
            return self.native.sf2_test_condition_resolve(opaque,owner,q,out,cap,length)
        cb=keep(self.callback_type(resolve));runtime.resolve=C.cast(cb,C.c_void_p)

        # Scratch has fixed addresses outside compile-storage and fixture spans.
        bnp=self.words([0,ap,hp]);rrp=self.words([rp,len(rows),fields['owner'],stp,nmp,smp,self.arm.symbols['sf2_test_condition_resolve'],bnp,0x10680000,262144,1024,16,0x106c0000,0x106c2000,8192,0x106d0000,65536,accountp,0,0,0])
        a.uc.mem_write(bnp,struct.pack('<I',rrp))
        ms=keep((Text*len(mods))());mw=[]
        for i,name in enumerate(mods):ms[i],w=self.text(name);mw+=w
        mp=self.words(mw)
        cx=keep(shared.Context(aa,len(aa),me,None,ms,len(ms),None,C.addressof(runtime)))
        cp=self.words([ap,len(aa),me,0,mp,len(mods),0,rrp]);out=U(999);op=self.words([999])
        for n,p,d,dp in self.order:n.selected=0xffffffff;a.uc.mem_write(p+20,struct.pack('<I',0xffffffff))
        status=self.native.sf2_perk_trigger_conditions(self.nodes,len(self.nodes),C.byref(cx),C.byref(out))
        arm_trace=[];utc_calls=[]
        def at(p):return bytes(a.uc.mem_read(a.read32(p),a.read32(p+4))).decode() if a.read32(p+4) else ''
        def observe(uc,address,size,context):
            q=uc.reg_read(UC_ARM_REG_R2);p=a.read32(q+20)
            arm_trace.append([at(q+4),at(q+12),[at(p+8*i) for i in range(a.read32(q+24))],at(q+28)])
        hook=a.uc.hook_add(UC_HOOK_CODE,observe,begin=a.symbols['sf2_test_condition_resolve'],end=a.symbols['sf2_test_condition_resolve'])
        uh=a.uc.hook_add(UC_HOOK_CODE,lambda *args:utc_calls.append(1),begin=extra[3],end=extra[3]) if extra else None
        try:other=a.call(a.symbols['sf2_perk_trigger_conditions'],self.np,len(self.nodes),cp,op)
        finally:
            a.uc.hook_del(hook)
            if uh:a.uc.hook_del(uh)
        if trace!=arm_trace:raise RuntimeError(f'Condition query boundaries differ: {trace}/{arm_trace}')
        self.query_trace=trace;self.utc_calls=len(utc_calls)
        if extra:
            self.object_miss_names=[nt(C.cast(extra[0].names,C.POINTER(bindings.h.Text))[i]) for i in range(extra[0].count)]
        if extra and (extra[0].count!=a.read32(extra[1]+4) or extra[2][0]!=self.utc_calls):raise RuntimeError('Condition query state differs')

        def nt(t):return C.string_at(t.data,t.length).decode() if t.length else ''
        def at(p):return bytes(a.uc.mem_read(a.read32(p),a.read32(p+4))).decode() if a.read32(p+4) else ''
        snap=[[n.selected for n,p,d,dp in self.order],[[d.min_bits,d.max_bits] for n,p,d,dp in self.order if n.kind in RANGES or n.kind==12],state.value,
              sorted([[nt(ns[i].name),[nt(C.cast(ns[i].mods,C.POINTER(Text))[j]) for j in range(ns[i].count)]] for i in range(nsmap.count)]),
              sorted([[nt(starts[i].name),starts[i].count] for i in range(startmap.count)])]
        arm_snap=[[a.read32(p+20) for n,p,d,dp in self.order],[[a.read32(dp+24),a.read32(dp+28)] for n,p,d,dp in self.order if n.kind in RANGES or n.kind==12],a.read32(stp),
              sorted([[at(nep+16*i),[at(a.read32(nep+16*i+8)+8*j) for j in range(a.read32(nep+16*i+12))]] for i in range(a.read32(nmp+4))]),
              sorted([[at(sep+12*i),a.read32(sep+12*i+8)] for i in range(a.read32(smp+4))])]
        if status or other or out.value!=a.read32(op) or snap!=arm_snap:raise RuntimeError(f'Native/ARM Condition mismatch {status}/{other}: {out.value}/{a.read32(op)} {snap}/{arm_snap}')
        del self.keep[base_keep:]
        return out.value,snap

def fixture_fields(j):
    floats=[0,0x3f800000,0xbf800000,0x40000000,0x7fc12345,0x7f800000,0xff800000,0x80000000,0x3f000000]
    ints=[0,1,2,0xffffffff,0x80000000,0x7fffffff,165,255,3]
    rows=[]
    for i in range(2):
        row={k:0 for k in KEYS};row.update(parent=0xffffffff,health_bits=floats[(j+i)%len(floats)],pain_bits=floats[(j+i+2)%len(floats)],combo=ints[(j+i)%len(ints)],magic_bullet=ints[j%len(ints)],raid_bullet=ints[(j+1)%len(ints)],charge_bits=floats[(j+3)%len(floats)],style=ints[j%len(ints)],round=ints[j%len(ints)],frame=ints[j%len(ints)],is_player=[0,1,165,255][j%4],player_info=int(j%3==0),
            animation=['UpperCut',['Attack','Template','Duplicate','Duplicate']] if j%4!=3 else None,
            intervals=[['Alpha',4],['Beta',5]] if j%3 else [],items=[['Sword','Weapon','Sword'],['Helm','Helm','Hat']])
        row['items']=[['Sword' if kind=='Weapon' else 'Helm' if kind=='Helm' else '',kind,'Sword' if kind=='Weapon' else 'Hat' if kind=='Helm' else ''] for kind in ('Skeleton','Weapon','Ranged','Magic','Armor','Helm')]
        if row['player_info']:row['items'].append(['','RaidConsumable','RaidCharge'])
        rows.append(row)
    if j%5==1:rows[0]['parent']=1
    return dict(actors=rows,owner=j%2,random_state=[0,1,0x7fffffff,0x80000000,0xffffffff,0x12345678][j%6],namespaces=[['NS',['Icon','Duplicate','Duplicate'] if j%2 else ['Other']]],starts=[['OwnerPerk',ints[j%len(ints)]]])

def query_fields(j,fields,actors):
    """One simultaneous live actor/Fight/scene/Variable binding per step."""
    numbers=[];extras=[];poses=[]
    variables=('OverchargeOn','EffectChanceFactor','RegularDefenseBaseDamage','EffectHit','EffectsCount','RegularHit',
        'RegularAnimationBaseDamage','OldChanceFactor','MyCounter','EffectStep')
    for i,row in enumerate(fields['actors']):
        row.update(health_bits=bits([0,.2,.4,1,-.3,2][(j+i)%6]),pain_bits=bits(.1*(j+i)),is_player=[0,1,165,255][(j+i)%4])
        numbers.append((row['parent'],actors[i][0],row['health_bits'],row['pain_bits'],bits(.01*(j+1)),row['combo'],row['magic_bullet'],row['charge_bits'],
            bits([1,3,.3][(j+i)%3]),(j+i)*37,0,0,row['is_player']))
        extras.append(dict(info_present=1,attributes=[('EnchantmentResistance',((j+i)*13-40)&0xffffffff),('ShockHeadHitChance',j+i+1),
            ('BlockDamageFactor',(j*3+i)&0xffffffff),('CriticalDamage',(j-i)&0xffffffff)],
            variables=[(name,bits([.2,1,3,5][(j+i+k)%4])) for k,name in enumerate(variables)]))
        poses.append(dict(nodes=[('NPivot',[bits([10,200,390,-80,480][(j+i)%5]),bits(-2-i),bits(i)]),('NTop',[0,bits(-100),0])],
            cached_node=0xffffffff,cached_name='',center=[bits(20+i),bits(-30),0],style='Punch',
            positions=[dict(wall=[0,0,bits(400),0],scene_actor=k%2,pivot_actor=k%2,pivot_node=0) for k in range(3)],
            facing=[1 if j%2 else -1]*3,wall_offset_facing=-1))
    hit=dict(present=1,player=j%2,enemy=(j+1)%2,block=j%2,critical=int(j%3==0),shock=165,
        damage=bits([.1,.3,.7,1][j%4]),base_damage=bits([.02,.2,.4,1][j%4]),block_attribute=j*3,critical_attribute=j-1,
        block_scale=bits(.001),critical_scale=bits(.001),defense_attribute='HeadDefense',animations=['UpperCut','Attack','UpperCut'])
    fields['queries']=dict(numbers=numbers,extras=extras,settings=[bits(1),bits(2),bits(.001)],fight_present=1,fight_type=0x15 if j%2 else 1,
        context=dict(hit=hit,rounds=[j+1,60+j,99],seed=fields['random_state']),
        handlers=dict(actors=poses,utc=0x123456789abcdef0+j,override=1,info_present=1,override_level=19,info_level=27,entries=[(19,0,0,3,1)]))
    # Hit attribute getters address the currently selected Hit models.
    hit['block_attribute']=extras[hit['player']]['attributes'][2][1]
    hit['critical_attribute']=extras[hit['enemy']]['attributes'][3][1]
    return fields

def verify_start_loader(original,portable,names,digest):
    """All source Perk names, collisions/rehash, signed bits and cached reads.

    The original account singleton is already initialized; 5b9710/5b1d68,
    6fd13c and 53d838 execute without lookup/allocation-result sinks.
    """
    names=list(names)+['','OwnerPerk','ownerperk','OwnerPerk ','Absent','CollisionA','CollisionB']
    cache=[['Existing',0x80000000],['CollisionA',17]]
    account=[[name,[0,1,0xffffffff,0x80000000,0x7fffffff,165,255][i%7]] for i,name in enumerate(names) if name!='Absent']
    fields=fixture_fields(0);fields.update(starts=cache,account=account)
    original.build(ET.fromstring('<Trigger/>'));original.setup_conditions([(1,2,0),(0,2,0)],0,[],fields)
    portable.keep=[];portable.cursor=0x10400000
    rows=(Start*(len(cache)+len(names)+8))();portable.keep.append(rows);words=[]
    for i,(name,count) in enumerate(cache):rows[i].name,w=portable.text(name);rows[i].count=count;words+=w+[count]
    words += [0]*(3*(len(rows)-len(cache)));rp=portable.words(words)
    current=Map(C.addressof(rows),len(cache),len(rows));mp=portable.words([rp,len(cache),len(rows)])
    ar=(Start*len(account))();portable.keep.append(ar);aw=[]
    for i,(name,count) in enumerate(account):ar[i].name,w=portable.text(name);ar[i].count=count;aw+=w+[count]
    av=portable.words(aw);acct=Account(C.addressof(ar),len(ar));ap=portable.words([av,len(ar)])
    native=portable.native.sf2_perk_start_count;native.argtypes=[C.c_void_p,C.c_void_p,Text,C.c_void_p]
    a=portable.arm;calls=[];rehashes=0;total=0
    hook=original.uc.hook_add(UC_HOOK_CODE,lambda *args:calls.append(1),begin=0x4a5b1d68,end=0x4a5b1d68)
    def nt(t):return C.string_at(t.data,t.length).decode() if t.length else ''
    def at(p):return bytes(a.uc.mem_read(a.read32(p),a.read32(p+4))).decode() if a.read32(p+4) else ''
    try:
        for phase in range(2):
            if phase:
                # Changing the account cannot overwrite a previously cached
                # value. The second pass also runs with no account supplied C.
                for i,(name,count) in enumerate(account):
                    ar[i].count=count^0xffffffff;a.uc.mem_write(av+i*12+8,struct.pack('<I',ar[i].count))
                    original.uc.mem_write(original.account_entries[name]+20,struct.pack('<I',ar[i].count))
            for name in ['Existing']+names:
                before=(original.read32(0x4a90d6f0)-original.read32(0x4a90d6ec))//4
                original.string(0x10056000,name)
                original.call(0x4a6fd13c,0x10057000,0x10056000)
                expected=original.read32(original.read32(0x10057000)+16)
                rehashes+=int(before!=(original.read32(0x4a90d6f0)-original.read32(0x4a90d6ec))//4)
                t,w=portable.text(name);out=U(999);op=portable.words([999])
                status=native(C.byref(current),None if phase else C.byref(acct),t,C.byref(out))
                other=a.call(a.symbols['sf2_perk_start_count'],mp,0 if phase else ap,*w,op)
                snapshot=sorted([[nt(rows[i].name),rows[i].count] for i in range(current.count)])
                arm_snapshot=sorted([[at(rp+12*i),a.read32(rp+12*i+8)] for i in range(a.read32(mp+4))])
                if status or other or expected!=out.value or expected!=a.read32(op) or snapshot!=arm_snapshot or snapshot!=original.snapshot()[4]:
                    raise RuntimeError(f'PerkStart loader mismatch {name!r}/{phase}: {status}/{other}/{expected}/{out.value}')
                digest.update(json.dumps([name,phase,expected,snapshot]).encode());total+=1
        if len(calls)!=len(names)-1:raise RuntimeError(f'PerkStart account loads {len(calls)}/{len(names)-1}')
    finally:original.uc.hook_del(hook)
    original.call(0x4a6f8e18,original.trigger)
    return dict(start_loader_cases=total,start_loader_account_reads=len(calls),start_loader_rehashes=rehashes,
        start_loader_cached_after_account_change=True,start_loader_destructors=1)

def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--hard-float',action='store_true');parser.add_argument('--smoke',action='store_true');args=parser.parse_args()
    paths=[INPUT/'ShadowFight2.elf',INPUT/'unpacked/files/assets/perks.xml',INPUT/'unpacked/files/assets/internalSettings.xml'];hashes={p:sha256(p.read_bytes()) for p in paths}
    original=OriginalConditions();portable=Portable(args.hard_float);digest=hashlib.sha256()
    original.prepare(paths[1].read_bytes());original.load_cache()
    source_perk_names=[dict(record[1])['Name'] for record in original.loaded_xml.values()]
    def element(record):
        tag,attrs,kids=record;n=ET.Element(tag,dict(attrs))
        for c in kids:
            if c[0]!='#text':n.append(element(c))
        return n
    corpus=[];excluded=[];tags={}
    for triggers in original.loaded_triggers.values():
        for record in triggers:
            for n in element(record).findall('Conditions/*'):
                tags[n.tag]=tags.get(n.tag,0)+1
                if any('?' in v for c in n.iter() for v in c.attrib.values()):excluded.append(n)
                corpus.append(n)
    fixtures=[]
    for tag in ('Random','Style','Combo','CurrentAnimation','CurrentInterval','Health','Item','Round','Bullets','MagicCharge','Pain','PerkStart'):
        extra=' Chance="0.5"' if tag=='Random' else ''
        fixtures += [f'<{tag}{extra}/>',f'<{tag}{extra} Player="Enemy" Not="1"/>',f'<{tag}{extra} Player="Both" Not="1"/>']
    for tag in ('Combo','Health','Pain','MagicCharge','Bullets','CurrentAnimation'):
        for extra in ('Min="0" Max="2"','Min="1.9" Max="2.9"','Min="nan" Max="nan"','Min="inf" Max="-inf"','Min="-2147483648" Max="2147483648"','Min=""','Max="0"'):
            fixtures.append(f'<{tag} {extra} Name="Template" Type="MagicBullet"/>')
    fixtures += ['<Style Min="Hard" Max="Crazy"/>','<Style Min="1" Max="4"/>','<CurrentInterval Name="Alpha" Type="Block"/>','<CurrentInterval Name="Missing" Type="Block"/>','<Item Type="Weapon" Subtype="Sword" Name="Sword"/>','<Item Type="Weapon" Name="Helm"/>','<Bullets Type="RaidChargeBullet" Min="-1" Max="2"/>','<Round Number="1+1"/>','<Round Number="2.9"/>']
    fixtures += [f'<Round Number="{text}"/>' for text in ('2147483648','4294967295','-2147483649','-2147483648','-1','2suffix')]
    for op in ('Equal','Greater','GreaterEqual','Less','LessEqual'):
        fixtures += [f'<{op} Value1="16777217" Value2="16777216"/>',f'<{op} Value1="same" Value2="same" Player="Both"/>',f'<{op} Value1="1/3" Value2="0.333333"/>']
    for chance in ('0','1','0.5','-1','2','nan','inf','-inf','(0.5)','0.000001'):
        fixtures.append(f'<Random Chance="{chance}"/>')
    fixtures += ['<ModExists Name="Icon" Namespace="NS" Player="Both"/>','<ModExists Name="Icon" Namespace="Missing" Player="Enemy"/>',
        '<Health Player="Enemy" Min="?PlayerParameter[Me].Health"/>','<Random Chance="?UniformFloatRandom[]"/>','<GreaterEqual Value1="?Abs[-2]" Value2="2"/>']
    mixed=['<Operator Type="Or"><Random Chance="0"/><Random Chance="1"/></Operator><ModExists Name="Icon" Namespace="NS"/>',
        '<Operator Type="And"><InTheArea/><ModExists Name="Icon" Namespace="Missing"/></Operator><PerkStart/>',
        '<ModExists Name="Icon" Namespace="NS" Player="Both"/><Random Chance="0.5"/><ModExists Name="Icon"/>',
        '<CurrentAnimation Name="Missing"/><Random Chance="0.5"/>','<Health Min="0"/><Combo Min="1"/><Pain Max="1"/>',
        '<Random Chance="?UniformFloatRandom[]+?RandomAspect[-1,1]/100"/><Random Chance="?UniformFloatRandom[]"/>',
        '<Health Player="Enemy" Min="?PlayerParameter[Me].Health" Max="?PlayerParameter[Enemy].Health+1"/><Equal Value1="?Variable[EffectStep]" Value2="?Variable[EffectStep]"/>',
        '<GreaterEqual Value1="?Hit[].BaseDamage+?Variable[MyCounter]+?CoordX[Enemy,Nodes,NPivot]" Value2="?PlayerParameter[Me].Health"/>',
        '<GreaterEqual Value1="?RoundParameter[].Number+?Round[1.25,1,ceil]" Value2="0"/><Equal Value1="?Variable[Missing]" Value2="?Variable[Missing]"/>',
        '<GreaterEqual Value1="?CoordY[Me,UnknownObject]" Value2="0"/>']
    account_xml=['<PerkStart/><PerkStart/>','<PerkStart Not="1"/><PerkStart Not="1"/>',
        '<PerkStart/><Random Chance="?UniformFloatRandom[]"/><ModExists Name="Icon" Namespace="Missing"/>',
        '<Operator Type="Or"><PerkStart/><PerkStart Not="1"/></Operator><PerkStart/>']
    account_offset=len(corpus)+len(fixtures)+len(mixed)
    mixed+=account_xml
    lists=[ET.fromstring('<Trigger><Conditions>'+ET.tostring(n,encoding='unicode')+'</Conditions></Trigger>') for n in corpus]
    lists += [ET.fromstring('<Trigger><Conditions>'+s+'</Conditions></Trigger>') for s in fixtures+mixed]
    counts=dict(source_condition_records=len(corpus),source_query_records=len(excluded),deferred_query_records=0,query_boundaries=0,utc_reseeds=0,account_predicate_cases=0,account_reads=0,account_insertions=0,lists=0,evaluations=0,predicate_calls=0,r2_boundaries=0,namespace_insertions=0,destructors=0)
    indexed=list(enumerate(lists))
    if args.smoke:
        selected={next(i for i,t in indexed if key in ET.tostring(t,encoding='unicode')) for key in ('CoordX','EffectsCount','DamageConverter','Aspect*','OverchargeOn')}
        indexed=[(i,t) for i,t in indexed if i in selected or i>=len(lists)-9]
    for index,xml in indexed:
        ns=[node(n) for n in xml.find('Conditions')];actual=original.build(xml);portable.begin(ns)
        flat=[]
        def flatten(nodes):
            for d in nodes:flat.append(d);flatten(d['children'])
        flatten(ns)
        if len(actual)!=len(flat):raise RuntimeError(f'Condition factory count differs {actual}/{flat}')
        for row,d in zip(actual,flat):
            for key in ('kind','invert','player'):
                if row[key]!=d[key]:raise RuntimeError(f'Parser mismatch {key}/{row}/{d}')
            for key in ('name','type','subtype','value'):
                if key in row:
                    want=d['name'] if key=='name' else d['data']['namespace_name' if d['kind']==6 else key] if key in ('type','subtype') else d['value']
                    if row[key]!=want:raise RuntimeError(f'Condition payload mismatch {key}/{row}/{d}')
            if 'bounds' in row:
                want=[d['data'][k] for k in ('min_bits','max_bits','min_absent','max_absent')]
                if row['bounds']!=want:raise RuntimeError(f'Parsed bounds mismatch {row}/{want}')
        reached=set()
        for j in range(12):
            fields=fixture_fields(j);actors=[(1,2,[0,1,2,165,255][j%5]),(0,3,255)]
            mods=['Icon',''] if j%3 else ['Other'];me=j%2
            if '?' in ET.tostring(xml,encoding='unicode'):
                # Exercise all owner/incoming-actor pairs on the same tree;
                # Condition.Player still chooses its own predicate actor.
                fields['owner']=(j//2)%2
                query_fields(j,fields,actors)
            if index>=account_offset:
                fields['starts']=[['Other',7],['CollisionA',9]] if j%2 else []
                fields['account']=[['Other',-1&0xffffffff],['OwnerPerk',[0,1,0xffffffff,0x80000000,0x7fffffff,165][j%6]]] if j%3 else [['Other',1]]
                # Force a real player RTTI and owner path, independently of me.
                fields['actors'][fields['owner']].update(is_player=[1,165,255][j%3],player_info=1)
                if 'queries' in fields:
                    nums=fields['queries']['numbers'];owner=fields['owner']
                    nums[owner]=nums[owner][:-1]+(fields['actors'][owner]['is_player'],)

            original.setup_conditions(actors,me,mods,fields)
            try:expected,trace,selected,regs=original.run_conditions();snap=original.snapshot()
            except Exception as error:raise RuntimeError(f'Original Conditions #{index}/{j} {ET.tostring(xml)}') from error
            try:got,psnap=portable.step(actors,me,mods,fields)
            except Exception as error:raise RuntimeError(f'C Conditions #{index}/{j} {ET.tostring(xml)}') from error
            reached.update(trace)
            if 'queries' in fields:
                if original.map_sizes!=[original.read32(p+4) for p in original.map_locations]:raise RuntimeError('Condition Variable lookup inserted a value')
                if sorted(original.object_miss_names())!=sorted(portable.object_miss_names):raise RuntimeError('Original/C Object map keys differ')
            if original.query_trace!=portable.query_trace:raise RuntimeError(f'Original/C query trace differs #{index}/{j}: {original.query_trace}/{portable.query_trace}')
            if original.utc_calls!=portable.utc_calls:raise RuntimeError('Condition UTC calls differ')
            counts['query_boundaries']+=len(original.query_trace);counts['utc_reseeds']+=original.utc_calls
            if index>=account_offset:
                counts['account_predicate_cases']+=1;counts['account_reads']+=original.account_loads
                counts['account_insertions']+=len(snap[4])-len(fields['starts'])
                if original.account_loads!=len(snap[4])-len(fields['starts']):raise RuntimeError('Repeated PerkStart reloaded the account')
            if (expected,snap)!=(got,psnap):raise RuntimeError(f'Conditions #{index}/{j} {ET.tostring(xml)}: {(expected,snap)}/{(got,psnap)}')
            if any(r2!=0x10051000 for _,r2 in regs):raise RuntimeError(f'Condition r2 changed: {regs}')
            counts['evaluations']+=1;counts['predicate_calls']+=len(trace);counts['r2_boundaries']+=len(regs);counts['namespace_insertions']+=len(snap[3])-len(fields['namespaces'])
            digest.update(json.dumps([index,j,got,snap,trace,original.query_trace,original.utc_calls]).encode())
        query_nodes={i for i,d in enumerate(flat) if 'data' in d and any('?' in d['data'][k] for k in ('first','second'))}
        if query_nodes-reached:raise RuntimeError(f'Unexecuted composed predicate nodes #{index}: {query_nodes-reached}')
        original.call(0x4a6f8e18,original.trigger);counts['destructors']+=1;counts['lists']+=1
        if (index+1)%50==0:print(f'Conditions: {index+1}/{len(lists)}',flush=True)
    if args.smoke:print('PASS Conditions smoke',counts,flush=True);return
    counts.update(verify_start_loader(original,portable,source_perk_names,digest))
    portable.sanitizers()
    sanitizer=temp_path('test-perk-conditions-sanitize')
    subprocess.run(portable.flags+['-O1','-g','-fno-fast-math','-ffp-contract=off','-fsanitize=address,undefined','-fno-omit-frame-pointer']+portable.modules+[str(ROOT/'engine/tests/test_perk_conditions.c'),'-lm','-o',str(sanitizer)],check=True)
    subprocess.run([str(sanitizer)],check=True)
    files=['tools/verify-perk-conditions.py','tools/sf2_condition_oracle.py','tools/sf2_condition_bindings.py','tools/verify-perk-handlers.py','tools/verify-perk-context.py','tools/verify-perk-string.py','tools/verify_perk_runtime_native.py','tools/verify-perk-trigger.py','tools/sf2_trigger_oracle.py','engine/tests/perk_condition_bridge.c','engine/tests/test_perk_trigger.c','engine/tests/test_perk_conditions.c','engine/Makefile','tools/check-engine.py','tools/audit-engine-checkpoint.py']
    files += [str(Path(p).relative_to(ROOT)) for p in portable.modules]
    files += [str(p.relative_to(ROOT)) for p in (ROOT/'engine/include/sf2').glob('*.h')]
    files += [Path(m.__file__).relative_to(ROOT).as_posix() for m in list(sys.modules.values()) if getattr(m,'__file__',None) and Path(m.__file__).parent==ROOT/'tools']
    for p,h in hashes.items():
        if sha256(p.read_bytes())!=h:raise RuntimeError('Original resource changed')
    report=dict(status='passed',**counts,source_tags=tags,directed_fixtures=len(fixtures),mixed_lists=len(mixed),result_sha256=digest.hexdigest(),arm_float_abi='hardfp' if args.hard_float else 'softfp',armv6k_elf_sha256=sha256(portable.arm_path.read_bytes()),native_sanitizers='ASan + UBSan passed',
        source_hashes={p.relative_to(ROOT).as_posix():h for p,h in hashes.items()},implementation_sha256={p:sha256((ROOT/p).read_bytes()) for p in set(files)},
        original_execution=['real 4a6eb734 factory, parsers and all 17 Condition kinds, 4a6f8fd4 AND fold, observed predicate r2 and real Trigger destructors',
            'real composed persistent expressions, complete dispatcher and PlayerParameter/PlayerAttribute/Variable/CurrentFight/Hit/Aspect/Coord handlers; query boundaries compared',
            'real getters, animation Template matcher, ModelInfo virtual equipment enumeration, namespace std::map lookup/insertion and PerkStart RTTI',
            'real PerkStart 4a6fd13c cache load/insert/rehash, 4a5b9710 account accessor and 4a5b1d68 exact lookup; repeated reads preserve cached values after account mutation'],
        fixtures=['current actor/playback fields, real base/derived ModelInfo constructors, equipment slots, modifier namespaces, preinitialized account singleton/hash values',
            'shared live-field actor/Fight/Hit/Coord scene/Variable maps and account level/Settings; full actor/Fight/Account constructors not executed'],
        all_source_condition_expressions=True,perk_start_account_miss=True,
        limitations=['all source records run as isolated records/Operators with explicit live-field bindings; this does not activate whole Trigger Actions',
            'NULL account remains UNSUPPORTED on a cache miss; supplied account missing keys genuinely load zero; inserted cache keys are borrowed',
            'isolated source records, no whole Trigger activation, modifiers/rating/full C++ destructors/ModelObject remain',
            'borrowed trees/programs/contexts; GUI lab unchanged; stage 2 and full game incomplete'])
    suffix='-hardfp' if args.hard_float else '';(ROOT/'build/recovery'/('perk-conditions'+suffix+'-validation.json')).write_text(json.dumps(report,indent=2)+'\n')
    print('PASS Conditions:',counts,flush=True)
if __name__=='__main__':main()
