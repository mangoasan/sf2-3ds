#!/usr/bin/env python3
"""Real Fight-present modifier expiration, nested Trigger Actions and retirement."""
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
from unicorn import UC_HOOK_CODE
from unicorn.arm_const import UC_ARM_REG_R0,UC_ARM_REG_R1,UC_ARM_REG_R2
from sf2_recovery import ROOT,INPUT,sha256, temp_path
from sf2_expiration_oracle import OriginalExpiration
from sf2_event_oracle import event_node

spec=importlib.util.spec_from_file_location('expiration_modifiers',ROOT/'tools/verify-perk-modifiers.py')
m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
c=m.c;U=m.U;Text=m.Text;s=c.shared
class PerkState(C.Structure):
    _fields_=[(k,U) for k in ('owner','perk_identity','enabled')]+[('active',m.State),('pending',m.State),('pool',C.c_void_p),('used',C.c_size_t),('capacity',C.c_size_t),('old_names',C.c_void_p),('old_count',C.c_size_t),('old_capacity',C.c_size_t)]
class Trigger(C.Structure):
    _fields_=[('state',C.c_void_p),('mask',U),('events',C.c_void_p),('event_count',C.c_size_t),('conditions',C.c_void_p),('condition_count',C.c_size_t),('actions',C.c_void_p),('action_count',C.c_size_t)]
class Fight(C.Structure):
    _fields_=[('event_namespace',C.c_void_p),('actors',C.c_void_p),('actor_count',C.c_size_t),('states',C.c_void_p),('state_count',C.c_size_t),('triggers',C.c_void_p),('trigger_count',C.c_size_t),('retired',m.State),('local_names',C.c_void_p),('namespace_names',C.c_void_p),('local_capacity',C.c_size_t),('namespace_capacity',C.c_size_t),('namespace_views',C.c_void_p),('namespace_view_capacity',C.c_size_t),('parents',C.c_void_p),('parent_count',C.c_size_t),('depth',U),('manager_context',C.c_void_p),('manager_deliver',C.c_void_p),('manager_find_state',C.c_void_p)]

class Portable(m.Portable):
    def begin_fight(self,blocks,definitions):
        elements=[n for xml,*_ in blocks for n in xml.findall('Actions/*')]
        rows=super().begin(elements,definitions);self.order=[];self.parsed=[];index=0
        for xml,owner,identity,enabled,mask in blocks:
            conditions=[c.node(n) for n in xml.findall('Conditions/*')]
            c.Portable.begin(self,conditions,append=True)
            conds,cp=self.nodes,self.np
            events=self.hold((s.Node*len(xml.findall('Events/*')))());ep=self.alloc(bytes(44*len(events)))
            for j,n in enumerate(xml.findall('Events/*')):
                d=event_node(n);e=events[j]
                for k in ('kind','invert','player','value','parameter','selected'):setattr(e,k,d[k])
                e.name,tw=self.text(d['name']);fp=0
                if 'filter' in d:
                    f=self.hold(s.Filter());fw=[]
                    for k in ('namespace_name','animation'):t,w=self.text(d['filter'][k]);setattr(f,k,t);fw+=w
                    for k in ('block','critical','shock','damage_min_bits','damage_max_bits','parent_perk'):
                        v=identity if k=='parent_perk' else d['filter'][k];setattr(f,k,v);fw.append(v)
                    fp=self.words(fw);e.filter=C.addressof(f)
                self.arm.uc.mem_write(ep+44*j,struct.pack('<11I',e.kind,e.invert,e.player,e.value,e.parameter,e.selected,*tw,0,0,fp))
            count=len(xml.findall('Actions/*'));self.parsed.append((events,ep,conds,cp,index,index+count));index+=count
        self.step_cursor=self.cursor;self.compile_keep=len(self.keep);return rows
    def setup_fight(self,blocks,actors,fields,initial=None):
        super().setup(actors,fields,fight=1)
        expr=C.cast(self.runtime.expressions,C.POINTER(c.Runtime)).contents
        ca=self.hold((c.Actor*len(actors))());cw=[]
        for i,row in enumerate(fields['actors']):
            for k in c.KEYS:setattr(ca[i],k,row[k])
            cw += [row[k] for k in c.KEYS]+[0]*5
        cap=self.words(cw);expr.actors=C.addressof(ca);self.arm.uc.mem_write(self.expr_arm,struct.pack('<I',cap))
        pa=self.hold((s.Actor*len(actors))(*(s.Actor(*r) for r in actors)));pap=self.words([v for r in actors for v in r])
        entries=self.hold((s.Entry*16)());entry_words=[];count=0
        if initial is not None:
            key,kw=self.text('ModExpires');value,vw=self.text(initial);entries[0]=s.Entry(key,2,0,value,None);entry_words=kw+[2,0]+vw+[0];count=1
        enp=self.words(entry_words+[0]*(7*(16-count)));ens=self.hold(s.Namespace(C.cast(entries,C.POINTER(s.Entry)),count,16));ensp=self.words([enp,count,16]);self.ens=ens
        self.perk_states=[];self.ps_arm=[];self.keys=[];self.state_lookup={}
        for xml,owner,identity,enabled,mask in blocks:
            key=(owner,identity)
            if key in self.state_lookup:continue
            refs=self.hold((C.c_void_p*128)());rp=self.alloc(bytes(512));pending=m.State(C.addressof(refs),0,128)
            pool=self.hold((m.Record*128)());pp=self.alloc(bytes(24*128));old=self.hold((Text*128)());op=self.alloc(bytes(8*128))
            if not self.perk_states:active=self.state;active_words=list(struct.unpack('<3I',self.arm.uc.mem_read(self.state_arm,12)))
            else:
                ar=self.hold((C.c_void_p*128)());active=m.State(C.addressof(ar),0,128);active_words=[self.alloc(bytes(512)),0,128]
            ps=self.hold(PerkState(owner,identity,enabled,active,pending,C.addressof(pool),0,128,C.addressof(old),0,128))
            psa=self.words([owner,identity,enabled]+active_words+[rp,0,128,pp,0,128,op,0,128])
            self.state_lookup[key]=len(self.perk_states);self.keys.append(key);self.perk_states.append(ps);self.ps_arm.append(psa)
        ts=self.hold((Trigger*len(blocks))());tw=[]
        for i,((xml,owner,identity,enabled,mask),(events,ep,conds,cp,start,end)) in enumerate(zip(blocks,self.parsed)):
            k=self.state_lookup[(owner,identity)];ps=self.perk_states[k];psa=self.ps_arm[k]
            actions=self.hold((C.c_void_p*(end-start))(*(C.addressof(d) for d in self.data[start:end])));ap=self.words(self.data_arm[start:end])
            ts[i]=Trigger(C.addressof(ps),mask,C.addressof(events),len(events),C.addressof(conds),len(conds),C.addressof(actions),end-start)
            tw += [psa,mask,ep,len(events),cp,len(conds),ap,end-start]
            for d,p in zip(self.data[start:end],self.data_arm[start:end]):
                d.owner=owner;d.perk_identity=identity;self.arm.uc.mem_write(p+168,struct.pack('<I',owner));self.arm.uc.mem_write(p+192,struct.pack('<I',identity))
        tp=self.words(tw);sp=self.hold((C.c_void_p*len(self.perk_states))(*(C.addressof(p) for p in self.perk_states)));spa=self.words(self.ps_arm)
        refs=self.hold((C.c_void_p*256)());retired=m.State(C.addressof(refs),0,256);retp=self.alloc(bytes(1024))
        local=self.hold((Text*128)());localp=self.alloc(bytes(1024));names=self.hold((Text*512)());namesp=self.alloc(bytes(4096));views=self.hold((c.Namespace*16)());vp=self.alloc(bytes(16*16))
        owners={identity:owner for xml,owner,identity,enabled,mask in blocks}
        parents=self.hold((U*(2*len(owners)))(*(v for identity,owner in owners.items() for v in (identity,owner))));parents_arm=self.words(list(parents))
        self.fight=self.hold(Fight(C.addressof(ens),C.addressof(pa),len(actors),C.addressof(sp),len(sp),C.addressof(ts),len(ts),retired,C.addressof(local),C.addressof(names),128,512,C.addressof(views),16,C.addressof(parents),len(owners),0,0,0,0))
        self.fight_arm=self.words([ensp,pap,len(actors),spa,len(sp),tp,len(ts),retp,0,256,localp,namesp,128,512,vp,16,parents_arm,len(owners),0,0,0,0]);self.ensp=ensp
        self.runtime.fight=C.addressof(self.fight);self.arm.uc.mem_write(self.runtime_arm+40,struct.pack('<I',self.fight_arm))
        self.primary=self.state;self.primary_arm=self.state_arm;self.state=self.perk_states[0].active;self.state_arm=self.ps_arm[0]+12
        self.delivery_trace=[]
    def event_snapshot(self,arm=False):
        rows=[];a=self.arm
        for i in range(a.read32(self.ensp+4) if arm else self.ens.count):
            if arm:
                p=a.read32(self.ensp)+28*i
                def at(p):return bytes(a.uc.mem_read(a.read32(p),a.read32(p+4))).decode() if a.read32(p+4) else ''
                key=at(p);kind=a.read32(p+8);word=a.read32(p+12);value=at(p+16)
            else:
                e=self.ens.entries[i];key=C.string_at(e.key.data,e.key.length).decode() if e.key.length else '';kind=e.kind;word=e.word;value=C.string_at(e.text.data,e.text.length).decode() if e.text.length else ''
            rows.append([key,['perk',word] if kind==6 else ['text',value] if kind==2 else ['none']])
        return sorted(rows)
    def execute(self,op,indices=(),incoming=0,source=0):
        self.delivery_trace=[];other=[];a=self.arm
        def observe(uc,p,n,c):other.append([uc.reg_read(UC_ARM_REG_R1),uc.reg_read(UC_ARM_REG_R2),self.event_snapshot(True)])
        ah=a.uc.hook_add(UC_HOOK_CODE,observe,begin=a.symbols['sf2_perk_mod_deliver'],end=a.symbols['sf2_perk_mod_deliver'])
        # Entry trace is original/ARM; native is compared by full state and
        # query trace. Both execute the real C delivery body.
        try:super().run(list(indices),incoming,source,operation='apply' if op=='sweep' else op)
        finally:a.uc.hook_del(ah)
        n=self.snapshot_fight(False);b=self.snapshot_fight(True)
        if n!=b:raise RuntimeError(f'Expiration native/ARM state differs\n{n}\n{b}')
        self.delivery_trace=other
        return n
    def snapshot_fight(self,arm):
        a=self.arm;primary=self.state;primary_arm=self.state_arm;base=self.snapshot(arm);states=[]
        for ps,psa in zip(self.perk_states,self.ps_arm):
            self.state=ps.active;self.state_arm=psa+12;snap=self.snapshot(arm);old=[]
            for i in range(a.read32(psa+52) if arm else ps.old_count):
                if arm:
                    p=a.read32(psa+48)+8*i;v=bytes(a.uc.mem_read(a.read32(p),a.read32(p+4))).decode() if a.read32(p+4) else ''
                else:
                    t=C.cast(ps.old_names,C.POINTER(Text))[i];v=C.string_at(t.data,t.length).decode() if t.length else ''
                old.append(v)
            states.append([snap[0],snap[1],old,a.read32(psa+28) if arm else ps.pending.count])
        self.state=primary;self.state_arm=primary_arm
        retired=[]
        for i in range(a.read32(self.fight_arm+32) if arm else self.fight.retired.count):
            p=a.read32(a.read32(self.fight_arm+28)+4*i) if arm else C.cast(self.fight.retired.records,C.POINTER(C.c_void_p))[i]
            if arm:words=struct.unpack('<6I',a.uc.mem_read(p,24));idx=self.data_arm.index(words[0]);key=('arm',p)
            else:
                r=C.cast(p,C.POINTER(m.Record)).contents;idx=next(j for j,d in enumerate(self.data) if C.addressof(d)==r.data);words=[r.data,r.expired,r.source,r.target,r.elapsed_bits,r.frames];key=('native',p)
            if key not in self.record_ids:self.record_ids[key]=sum(1 for k in self.record_ids if k[0]==key[0])
            retired.append([self.record_ids[key],idx,*words[1:]])
        parents=[]
        for i in range(a.read32(self.fight_arm+68) if arm else self.fight.parent_count):
            if arm:
                p=a.read32(self.fight_arm+64)+8*i;parents.append([a.read32(p),a.read32(p+4)])
            else:
                p=C.cast(self.fight.parents,C.POINTER(U));parents.append([p[2*i],p[2*i+1]])
        return [base,states,self.event_snapshot(arm),retired,parents]

def block(actions='',events='',conditions='',owner=0,identity=1,enabled=1,mask=1<<11):
    return (ET.fromstring(f'<Trigger><Events>{events}</Events><Conditions>{conditions}</Conditions><Actions>{actions}</Actions></Trigger>'),owner,identity,enabled,mask)

def main():
    ap=argparse.ArgumentParser();ap.add_argument('--hard-float',action='store_true');ap.add_argument('--smoke',action='store_true');args=ap.parse_args()
    original=OriginalExpiration();portable=Portable(args.hard_float);digest=hashlib.sha256();counts=dict(cases=0,phases=0,deliveries=0,query_boundaries=0,retired=0,destructors=0,source_action_records=0,source_event_records=0,directed_cases=0,namespace_removals=0,queued_trigger_batches=0,manager_flushes=0)
    fixtures=[
        [block('<ModFlag Name="A" Namespace="NS" Frames="1"/>')],
        [block('<ModAttributes Name="A" Namespace="NS" DamageFactor="7" Frames="1"/>'),block('<ModAttributes Name="After" DamageFactor="?PlayerAttribute[Me].DamageFactor"/>','<ModExpires Name="A" Namespace="NS"/>')],
        [block('<ModFlag Name="A" Namespace="NS" Frames="1"/><ModFlag Name="B" Namespace="NS" Frames="1"/>'),block('<ClearMods Name="B"/>','<ModExpires Name="A"/>'),block('<ModAttributes Name="Nested" DamageFactor="3"/>','<ModExpires Name="B"/>')],
        [block('<ModAttributes Name="A" Namespace="NS" DamageFactor="5" Frames="1"/>'),block('<ModFlag Name="Gated"/>','<ModExpires Name="A"/>','<ModExists Name="A" Namespace="NS" Not="1"/>')],
        [block('<ModFlag Name="A" Player="Enemy" Namespace="NS" Frames="1"/>'),block('<ModFlag Name="EnemyDelivered"/>','<ModExpires Name="A" Player="Enemy"/>')],
        [block('<ModFlag Name="A" Namespace="NS" Frames="1"/>',enabled=0),block('<ModFlag Name="Disabled"/>','<ModExpires Name="A"/>',enabled=0)],
        [block('<ModFlag Name="A" Namespace="NS" Frames="1"/>'),block('<ModFlag Name="OtherParent"/>','<ModExpires Name="A" Namespace="NS"/>',identity=2)],
        [block('<ModFlag Name="A" Namespace="NS" Frames="1"/>'),block('<ModFlag Name="OtherActor"/>','<ModExpires Name="A" Namespace="NS"/>',owner=1)],
        [block('<ModAttributes Name="A" DamageFactor="?Variable[EffectStep]" Namespace="NS" Frames="1"/>'),block('<ModAttributes Name="Queued" DamageFactor="11"/><ModFlag Name="Frame" Frames="?PlayerAttribute[Me].DamageFactor"/>','<ModExpires Name="A"/>','<Random Chance="1"/><GreaterEqual Value1="?Variable[EffectStep]" Value2="0"/>')],
    ]
    fixtures += [
        [block('<ModAttributes Name="A" DamageFactor="5" Namespace="NS" Frames="1"/><ModAttributes Name="B" DamageFactor="7" Namespace="NS" Frames="1"/><ModAttributes Name="C" DamageFactor="11" Namespace="NS" Frames="1"/>'),block('<ModAttributes Name="Observed" CriticalDamage="?PlayerAttribute[Me].DamageFactor"/>','<ModExpires Namespace="NS"/>')],
        [block('<ModFlag Name="A" Namespace="NS" Frames="1"/>'),block('<ModAttributes Name="FirstQueued" DamageFactor="17"/>','<ModExpires Name="A"/>'),block('<ModFlag Name="SecondFrames" Frames="?PlayerAttribute[Me].DamageFactor"/>','<ModExpires Name="A"/>')],
        [block('<ModFlag Name="A" Namespace="NS" Frames="1"/>'),block('<ModFlag Name="LocalMiss"/>','<ModExpires Name="A"/>','<ModExists Name="A" Not="1"/><ModExists Namespace="Missing" Name="Missing" Not="1"/>')],
        [block('<ModFlag Name="A" Namespace="NS" Frames="1"/>'),block('<ModFlag Name="NestedB" Frames="1" Namespace="Other"/><ClearMods Name="NestedB"/>','<ModExpires Name="A"/>'),block('<ModAttributes Name="AfterNested" DamageFactor="13"/>','<ModExpires Name="NestedB" Namespace="Other"/>')],
        [block('<ModFlag Name="A" Namespace="NS" Frames="1"/>'),block('<ModAttributes Name="Owner1" Player="Enemy" DamageFactor="?PlayerAttribute[Me].DamageFactor"/>','<ModExpires Name="A" Namespace="NS"/>',owner=1)],
        [block('<ModFlag Name="A" Player="Both" Namespace="NS" Frames="1"/>')],
        [block('<ModAttributes Name="A" DamageFactor="?PlayerAttribute[Me].CriticalDamage" Namespace="NS" Frames="1"/><ModAttributes Name="B" DamageFactor="?PlayerAttribute[Me].CriticalDamage" Namespace="NS" Frames="1"/>'),block('<ModFlag Name="OwnerChanged"/>','<ModExpires Name="WrongName"/>',owner=1)],
        [block('<ModAttributes Name="Owner1" Player="Enemy" DamageFactor="?PlayerAttribute[Me].CriticalDamage" Namespace="NS" Frames="1"/>','',owner=1),block('<ModFlag Name="FromOwner1"/>','<ModExpires Name="Owner1"/>',owner=1)],
    ]
    counts['directed_cases']=len(fixtures)
    paths=[INPUT/'ShadowFight2.elf',INPUT/'unpacked/files/assets/perks.xml',INPUT/'unpacked/files/assets/internalSettings.xml']
    hashes={p:sha256(p.read_bytes()) for p in paths}
    if not args.smoke:
        original.prepare(paths[1].read_bytes());original.load_cache()
        def element(record):
            tag,attrs,kids=record;n=ET.Element(tag,dict(attrs))
            for child in kids:
                if child[0]!='#text':n.append(element(child))
            return n
        for triggers in original.loaded_triggers.values():
            for trigger in triggers:
                xml=element(trigger)
                for n in xml.findall('Actions/*'):
                    if n.tag in ('ModAttributes','ModFlag','ClearMods'):
                        fixtures.append([block(ET.tostring(n,encoding='unicode'))]);counts['source_action_records']+=1
                for n in xml.findall('Events/ModExpires'):
                    name=n.get('Name','') or 'SourceExpire';space=n.get('Namespace','')
                    seed=ET.Element('ModFlag',Name=name,Namespace=space,Frames='1')
                    fixtures.append([block(ET.tostring(seed,encoding='unicode')),block('<ModAttributes Name="Delivered" DamageFactor="7"/>',ET.tostring(n,encoding='unicode'))]);counts['source_event_records']+=1
    else:fixtures=fixtures[:4]
    for index,blocks in enumerate(fixtures):
        want=original.build_fight(blocks);got=portable.begin_fight(blocks,original.names)
        for r in want:r.pop('clear_name',None);r.pop('clear_namespace',None)
        if want!=got:raise RuntimeError(f'Expiration payload {want}/{got}')
        for j in range(2):
            actors,f=m.fields(j);f['owner']=blocks[0][1]
            for i,extra in enumerate(f['queries']['extras']):extra['attributes']=[(name,13+i) for name in original.names]
            initial='' if j else 'Earlier'
            original.setup_fight(blocks,actors,f,initial);portable.setup_fight(blocks,actors,f,initial)
            for op,indices in [('apply',list(range(*original.ranges[0]))),('tick',[]),('tick',[]),('tick',[]),('sweep',[])]:
                if op=='sweep':
                    for q in range(original.read32(original.state+16),original.read32(original.state+20),4):original.uc.mem_write(original.read32(q),b'\x01')
                    portable.mark()
                expected=original.execute(op,indices);actual=portable.execute(op,indices)
                if expected!=actual or original.query_trace!=portable.query_trace or original.delivery_trace!=portable.delivery_trace:
                    raise RuntimeError(f'Expiration #{index}/{j}/{op}\n{expected}\n{actual}\nqueries {original.query_trace}/{portable.query_trace}\ndelivery {original.delivery_trace}/{portable.delivery_trace}')
                counts['phases']+=1;counts['deliveries']+=len(original.delivery_trace);counts['query_boundaries']+=len(original.query_trace)
                digest.update(json.dumps([index,j,op,actual,original.query_trace,original.delivery_trace]).encode())
            counts['retired']+=len(expected[3]);counts['namespace_removals']+=original.boundary_counts['0x4a6feb64'];counts['queued_trigger_batches']+=original.boundary_counts['0x4a6ff9f0'];counts['manager_flushes']+=original.boundary_counts['0x4a700238']
        for trigger in original.triggers:original.call(0x4a6f8e18,trigger);counts['destructors']+=1
        counts['cases']+=1
        if index<counts['directed_cases'] or (index+1)%50==0:print(f'Expiration {index+1}/{len(fixtures)}',flush=True)
    if args.smoke:print('PASS expiration smoke',counts,digest.hexdigest(),flush=True);return
    sanitizer=temp_path('test-perk-expiration-sanitize')
    subprocess.run(portable.flags+['-O1','-g','-fno-fast-math','-ffp-contract=off','-fsanitize=address,undefined','-fno-omit-frame-pointer']+portable.modules+[str(ROOT/'engine/tests/test_perk_expiration.c'),'-lm','-o',str(sanitizer)],check=True)
    subprocess.run([str(sanitizer)],check=True)
    files={'tools/verify-perk-expiration.py','tools/sf2_expiration_oracle.py','engine/tests/test_perk_expiration.c','engine/Makefile','tools/check-engine.py','tools/audit-engine-checkpoint.py'}
    files.update(str(Path(p).relative_to(ROOT)) for p in portable.modules)
    files.update(str(p.relative_to(ROOT)) for p in (ROOT/'engine/include/sf2').glob('*.h'))
    files.update(Path(mod.__file__).relative_to(ROOT).as_posix() for mod in list(sys.modules.values()) if getattr(mod,'__file__',None) and Path(mod.__file__).parent==ROOT/'tools')
    for p,h in hashes.items():
        if sha256(p.read_bytes())!=h:raise RuntimeError('Original resource changed')
    report=dict(status='passed',**counts,result_sha256=digest.hexdigest(),arm_float_abi='hardfp' if args.hard_float else 'softfp',armv6k_elf_sha256=sha256(portable.arm_path.read_bytes()),native_sanitizers='ASan + UBSan passed',
        source_hashes={p.relative_to(ROOT).as_posix():h for p,h in hashes.items()},implementation_sha256={p:sha256((ROOT/p).read_bytes()) for p in sorted(files)},
        original_execution=['real 700c34/6feb64 namespace removal; Fight.Namespace ModExpires/Namespace/ParentPerk bindings',
            'real 700814, 6fb330 indexed candidate lookup, 6fb29c state lookup, Events/Conditions bodies and persistent query handlers',
            'real 6ff9f0 queue, 700238/7001b4 flush, 6ff11c supported action bodies; nested expiry and Fight deferred retirement',
            'real Trigger destructors; no event delivery, manager lookup or modifier/query body intercepted'],
        fixtures=['explicit already-indexed actor/Perk registrations and empty observer list; full manager/Fight constructors not executed',
            '441 source supported Actions isolated for expiration; 50 source ModExpires Events paired with synthetic effect Actions, not full source Trigger activation',
            'typed current actor/Fight/query fields; same shared original Perk ID for distinct private identities; stable non-reclaiming oracle arena'],
        limitations=['18 other Action kinds, forced caller, arbitrary observer callbacks, registration constructors, rating and complete runtime destructors remain',
            'borrowed data/keys/programs and monotonic caller-owned record pool; full reclamation and peak live memory not measured',
            'full ModelObject/combat/GUI integration absent; GUI unchanged and stage 2 incomplete'])
    suffix='-hardfp' if args.hard_float else '';(ROOT/'build/recovery'/('perk-expiration'+suffix+'-validation.json')).write_text(json.dumps(report,indent=2)+'\n')
    print('PASS expiration',counts,digest.hexdigest(),flush=True)
if __name__=='__main__':main()
