#!/usr/bin/env python3
"""Real Perk SetCooldown parser/lookup/reset/notification/install and delivery."""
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
from unicorn import UC_HOOK_CODE, UC_HOOK_MEM_WRITE
from unicorn.arm_const import UC_ARM_REG_R1, UC_ARM_REG_PC
from sf2_recovery import ROOT, INPUT, sha256, temp_path
from sf2_setcooldown_oracle import OriginalSetCooldown

spec=importlib.util.spec_from_file_location('cooldown_variable',ROOT/'tools/verify-perk-setvariable.py')
v=importlib.util.module_from_spec(spec);spec.loader.exec_module(v)
m=v.m;c=v.c;e=v.e;s=v.s;U=v.U;Text=v.Text
BUTTONS=['Up','Up-Forward','Forward','Down-Forward','Down','Down-Back','Back','Up-Back','BigUp','BigDown','BigBack','BigForward','Punch','Kick','Ranged','Magic','RaidCharge','Super']
class Slot(C.Structure):_fields_=[(k,U) for k in ('active','elapsed','frames')]
class Actor(C.Structure):_fields_=[('slots',Slot*4)]
class Indicator(C.Structure):_fields_=[(k,U) for k in ('current','rate','target')]
class Listener(C.Structure):_fields_=[('actor',U),('indicators',C.c_void_p)]
class Cooldown(C.Structure):
    _fields_=[('actors',C.c_void_p),('actor_count',C.c_size_t),('misses',C.c_void_p),('miss_count',C.c_size_t),('miss_capacity',C.c_size_t),('listeners',C.c_void_p),('listener_count',C.c_size_t)]

def nt(t):return C.string_at(t.data,t.length).decode() if t.length else ''

class Portable(v.Portable):
    def setup_cooldown(self,actors,indicators,listeners,misses):
        self.cooldown_addresses={};rows=self.hold((Actor*len(actors))());words=[]
        for i,slots in enumerate(actors):
            for j,values in enumerate(slots):rows[i].slots[j]=Slot(*values);words+=values
        rp=self.words(words)
        for i in range(len(actors)):
            for j in range(4):
                for k,key in enumerate(('active','elapsed','frames')):self.cooldown_addresses[rp+48*i+12*j+4*k]=['actor',i,j,key]
        views=[];view_ptrs=[]
        for i,values in enumerate(indicators):
            arr=self.hold((Indicator*4)(*(Indicator(*row) for row in values)));vp=self.words([x for row in values for x in row]);views.append(arr);view_ptrs.append(vp)
            for j in range(4):
                for k,key in enumerate(('current','rate','target')):self.cooldown_addresses[vp+12*j+4*k]=['indicator',i,j,key]
        ls=self.hold((Listener*len(listeners))());lw=[]
        for i,(actor,view) in enumerate(listeners):ls[i]=Listener(actor,C.addressof(views[view]));lw += [actor,view_ptrs[view]]
        lp=self.words(lw);ms=self.hold((Text*64)());mw=[]
        for i,name in enumerate(misses):ms[i],w=self.text(name);mw+=w
        mp=self.words(mw+[0]*(2*(64-len(misses))))
        ctx=self.hold(Cooldown(C.addressof(rows),len(rows),C.addressof(ms),len(misses),64,C.addressof(ls),len(ls)))
        cp=self.words([rp,len(rows),mp,len(misses),64,lp,len(ls)])
        self.runtime.cooldown=C.addressof(ctx);self.arm.uc.mem_write(self.runtime_arm+52,struct.pack('<I',cp))
        self.cooldown=ctx;self.cooldown_arm=cp;self.cooldown_rows=rows;self.cooldown_views=views;self.cooldown_view_ptrs=view_ptrs;self.cooldown_rows_arm=rp;self.cooldown_misses=ms
        self.native.sf2_perk_cooldown_apply.argtypes=[C.c_void_p,U,Text,U]
    def cooldown_snapshot(self,arm=False):
        a=self.arm
        if arm:
            rows=[[list(struct.unpack('<3I',a.uc.mem_read(self.cooldown_rows_arm+48*i+12*j,12))) for j in range(4)] for i in range(2)]
            views=[[list(struct.unpack('<3I',a.uc.mem_read(p+12*j,12))) for j in range(4)] for p in self.cooldown_view_ptrs]
            misses=[];p=a.read32(self.cooldown_arm+8)
            for i in range(a.read32(self.cooldown_arm+12)):
                n=a.read32(p+8*i+4);misses.append(bytes(a.uc.mem_read(a.read32(p+8*i),n)).decode() if n else '')
        else:
            rows=[[[x.active,x.elapsed,x.frames] for x in row.slots] for row in self.cooldown_rows]
            views=[[[x.current,x.rate,x.target] for x in arr] for arr in self.cooldown_views]
            misses=[nt(self.cooldown_misses[i]) for i in range(self.cooldown.miss_count)]
        return [rows,views,sorted([[name,i+1] for i,name in enumerate(BUTTONS)]+[[name,0] for name in misses])]
    def trace_cooldown(self):
        self.cooldown_writes=[]
        def write(uc,access,address,size,value,context):
            key=self.cooldown_addresses.get(address)
            if key is not None:
                if size!=4:raise RuntimeError('Unexpected combined C cooldown write')
                self.cooldown_writes.append(key+[value])
        return self.arm.uc.hook_add(UC_HOOK_MEM_WRITE,write,begin=min(self.cooldown_addresses),end=max(self.cooldown_addresses)+3)

def state_fields(j):
    floats=[c.bits(7.75),c.bits(-3.75),0x7fc12345,0x7f800000,0xff800000,0x80000000,c.bits(2147483648),c.bits(-2147483648)]
    actors=[[[[0,1,165,255][(j+i+k)%4],floats[(j+k)%8],(0x80000000+13*i+k)&0xffffffff] for k in range(4)] for i in range(2)]
    indicators=[[[floats[(j+i+k)%8],c.bits(19+i),c.bits(37+k)] for k in range(4)] for i in range(3)]
    listeners=[] if j==0 else [(0,0),(1,1)] if j%2 else [(0,0),(1,1),(0,2)]
    return actors,indicators,listeners

def parser_case(o,p,node,counts):
    primary=e.block(ET.tostring(node,encoding='unicode'))
    want=o.build_fight([primary]);got=p.begin_fight([primary],o.names)
    if want!=got:raise RuntimeError(f'Cooldown parser {ET.tostring(node)}: {want}/{got}')
    if 0x54 not in o.allocations:raise RuntimeError('Real SetCooldown allocation missing')
    o.call(0x4a6f8e18,o.trigger);counts['parser_cases']+=1;counts['destructors']+=1

def direct_case(o,p,node,counts,digest):
    parser_case(o,p,node,counts)
    actors,f=m.fields(0);blocks=[e.block(ET.tostring(node,encoding='unicode'))]
    # Rebuild after destructor; programs/data still live only in the new case.
    o.build_fight(blocks);p.begin_fight(blocks,o.names)
    o.setup_fight(blocks,actors,f);p.setup_fight(blocks,actors,f)
    rows,views,listeners=state_fields(counts['direct_body_cases']%8)
    o.setup_cooldown(rows,views,listeners);p.setup_cooldown(rows,views,listeners,[name for name,value in o.button_map() if value==0])
    for target in (0,1):
        rec=0x1005a000;o.uc.mem_write(rec,bytes(56));o.put(rec+8,0x10040000+0x1000*target);o.put(rec+12,o.actions[0])
        hooks=o.trace_cooldown();ph=p.trace_cooldown()
        try:
            o.call(0x4a6fb528,o.state,rec)
            data=p.data[0].payload;t,w=p.text(nt(data.cooldown_button))
            status=p.native.sf2_perk_cooldown_apply(C.byref(p.cooldown),target,t,data.cooldown_frames)
            other=p.arm.call(p.arm.symbols['sf2_perk_cooldown_apply'],p.cooldown_arm,target,*w,data.cooldown_frames)
        finally:
            for h in hooks:o.uc.hook_del(h)
            p.arm.uc.hook_del(ph)
        actual=p.cooldown_snapshot();want=o.cooldown_snapshot()
        if status or other or want!=actual or actual!=p.cooldown_snapshot(True) or o.cooldown_writes!=p.cooldown_writes:
            raise RuntimeError(f'Cooldown direct {ET.tostring(node)}/{target}: {status}/{other}\n{want}\n{actual}\nwrites {o.cooldown_writes}/{p.cooldown_writes}')
        counts['direct_body_cases']+=1;counts['ordered_writes']+=len(o.cooldown_writes);counts['notifications']+=len(o.cooldown_notifications)
        digest.update(json.dumps(['direct',ET.tostring(node,encoding='unicode'),target,actual,o.cooldown_writes,o.cooldown_notifications]).encode())
    o.call(0x4a6f8e18,o.trigger);counts['destructors']+=1

def directed_cases():
    nodes=[ET.Element('SetCooldown',Button=button,Frames='2',Name='Cooldown',Namespace='NS') for button in BUTTONS+['','punch','Punch ','Missing','Missing ']]
    nodes += [ET.fromstring(t) for t in [
        '<SetCooldown/>','<SetCooldown Button="Punch"/>','<SetCooldown Button="Kick" Frames=""/>',
        '<SetCooldown Button="Ranged" Frames="0"/>','<SetCooldown Button="RaidCharge" Frames="-1"/>',
        '<SetCooldown Button="Punch" Frames="?Variable[EffectStep]+2" Player="Enemy"/>',
        '<SetCooldown Button="Kick" Frames="?UniformFloatRandom[]*4+1"/>',
        '<SetCooldown Button="Ranged" Frames="(2+3)"/>',
        '<SetCooldown Button="Magic" Frames="1" Player="Both"/>',
        '<SetCooldown Button="Missing" Frames="1" Player="Both"/>']]
    return nodes

def main():
    ap=argparse.ArgumentParser();ap.add_argument('--hard-float',action='store_true');ap.add_argument('--smoke',action='store_true');args=ap.parse_args()
    o=OriginalSetCooldown();p=Portable(args.hard_float);digest=hashlib.sha256()
    paths=[INPUT/'ShadowFight2.elf',INPUT/'unpacked/files/assets/perks.xml',INPUT/'unpacked/files/assets/internalSettings.xml']
    hashes={x:sha256(x.read_bytes()) for x in paths}
    counts=dict(source_action_records=0,directed_cases=0,cases=0,phases=0,query_boundaries=0,program_runs=0,body_calls=0,source_body_calls=0,
        start_calls=0,ordered_writes=0,notifications=0,listener_calls=0,deliveries=0,nested_phases=0,peak_delivery_depth=0,no_fight_phases=0,parser_cases=0,direct_body_cases=0,destructors=0)
    # The direct-body series executes actual parsed integer payloads without
    # assigning runtime PASS to unsafe base Frames numeric fallbacks.
    for raw in [None,'','0','-0','1','-1','0x10','-0x10','+0x10','010','2147483647','2147483648','-2147483648','-2147483649','4294967295',
                '9999999999999999999999999','-9999999999999999999999999','1.9','-1.9','1e2','(2)','garbage','  -0XfTAIL','0X7fffffff','0x80000000','-0x80000000']:
        node=ET.Element('SetCooldown',Button='Punch')
        if raw is not None:node.set('Frames',raw)
        direct_case(o,p,node,counts,digest)
    for button in (None,'','Punch','punch','Punch ','Magic','Super','Missing'):
        node=ET.Element('SetCooldown',Frames='')
        if button is not None:node.set('Button',button)
        parser_case(o,p,node,counts)
    # Source loading starts in an independent original instance. Its prepare
    # resets the arena, so direct primitive lazy globals must not contaminate it.
    o=OriginalSetCooldown();corpus=[]
    if not args.smoke:
        o.prepare(paths[1].read_bytes());o.load_cache()
        corpus=[n for ts in o.loaded_triggers.values() for t in ts for n in s.element(t).findall('Actions/SetCooldown')]
        if not corpus:raise RuntimeError('Empty source SetCooldown corpus')
    directed=directed_cases();counts['source_action_records']=len(corpus);counts['directed_cases']=len(directed)
    for index,node in enumerate(corpus+directed):
        primary=e.block(ET.tostring(node,encoding='unicode')+'<SetCooldown Button="Kick" Frames="?Variable[EffectStep]+1" Player="Enemy"/><ModVariable Name="EffectStep" Value="3" Frames="1"/><ModFlag Name="Anchor" Frames="1" Namespace="NS"/><ModFlag Name="NestedAnchor" Namespace="Nested"/><ClearMods Name="Anchor"/>')
        response=e.block('<SetCooldown Button="Ranged" Frames="3"/><SetCooldown Button="RaidCharge" Frames="-1" Player="Enemy"/><ClearMods Name="NestedAnchor"/>','<ModExpires Name="Anchor"/>','<GreaterEqual Value1="?Variable[EffectStep]" Value2="0"/>')
        inner=e.block('<SetCooldown Button="Punch" Frames="4"/><SetVariable Name="NestedResult" Value="?Variable[EffectStep]+1"/>','<ModExpires Name="NestedAnchor" Namespace="Nested"/>')
        blocks=[primary,response,inner,e.block('', '<ModExpires Name="Never"/>',owner=1),e.block('<ModFlag Name="Remote" Namespace="NS" Frames="1"/>',owner=1,identity=2,mask=0)]
        want=o.build_fight(blocks);got=p.begin_fight(blocks,o.names)
        for row in want:row.pop('clear_name',None);row.pop('clear_namespace',None)
        if want!=got:raise RuntimeError(f'Cooldown payload {index}: {want}/{got}')
        source_calls=0
        for j in range(8):
            actors,f=m.fields(j)
            for actor,extra in enumerate(f['queries']['extras']):extra['attributes']=[(key,13+actor) for key in o.names]
            f['starts']=[['OwnerPerk',7]];f['account']=[['OwnerPerk',9]]
            o.setup_fight(blocks,actors,f,'Earlier');p.setup_fight(blocks,actors,f,'Earlier')
            fight=int(j!=0);o.setup_usage(f,1,1,123,fight);p.setup_usage(f,1,1,123,fight);p.set_fight(fight)
            rows,views,listeners=state_fields(j);o.setup_cooldown(rows,views,listeners);p.setup_cooldown(rows,views,listeners,[name for name,value in o.button_map() if value==0])
            def check(op,indices=(),state_index=0):
                nonlocal source_calls
                old=o.state;o.state=o.states[state_index];p.state=p.perk_states[state_index].active;p.state_arm=p.ps_arm[state_index]+12
                hooks=o.trace_cooldown();ph=p.trace_cooldown();orh=o.trace_program_runs();prh=p.trace_program_runs();calls=[];peak=[0]
                def observe(uc,pc,size,context):
                    nonlocal source_calls
                    calls.append(pc)
                    if pc==0x4a6fb528 and o.read32(uc.reg_read(UC_ARM_REG_R1)+12)==o.actions[0]:source_calls+=1
                ch=[o.uc.hook_add(UC_HOOK_CODE,observe,begin=pc,end=pc) for pc in (0x4a6fb528,0x4a4076ac,0x4a6fd408)]
                def depth(uc,access,address,size,value,context):peak[0]=max(peak[0],value)
                dh=p.arm.uc.hook_add(UC_HOOK_MEM_WRITE,depth,begin=p.fight_arm+72,end=p.fight_arm+75)
                try:
                    expected=o.execute(op,indices,j%2,(j//2)%2);actual=p.execute(op,indices,j%2,(j//2)%2)
                except Exception as error:raise RuntimeError(f'Cooldown case={index} j={j} op={op} node={ET.tostring(node)} pc={o.uc.reg_read(UC_ARM_REG_PC):x}') from error
                finally:
                    for h in hooks+ch+[orh]:o.uc.hook_del(h)
                    for h in (ph,prh,dh):p.arm.uc.hook_del(h)
                cool=o.cooldown_snapshot();nc=p.cooldown_snapshot();ac=p.cooldown_snapshot(True)
                random=o.read32(o.random_address());usage=o.usage_snapshot()
                if expected!=actual or cool!=nc or nc!=ac or o.cooldown_writes!=p.cooldown_writes or o.program_runs!=p.program_runs or o.query_trace!=p.query_trace or o.delivery_trace!=p.delivery_trace or random!=p.random.value or usage!=p.usage_snapshot(False) or usage!=p.usage_snapshot(True):
                    raise RuntimeError(f'Cooldown #{index}/{j}/{op}\nstate {expected}\n{actual}\ncooldown {cool}\n{nc}\n{ac}\nwrites {o.cooldown_writes}/{p.cooldown_writes}\nqueries {o.query_trace}/{p.query_trace}\nruns {o.program_runs}/{p.program_runs}\ndelivery {o.delivery_trace}/{p.delivery_trace}')
                for actor,payload,snapshot in o.cooldown_notifications:
                    key=payload[0];slot={13:0,14:1,15:2,17:3}[key]
                    if payload!=[key,0,0,0xffffffff] or snapshot[0][actor][slot][:2]!=[0,0]:raise RuntimeError('Reset/notification payload order differs')
                counts['phases']+=1;counts['query_boundaries']+=len(o.query_trace);counts['program_runs']+=len(o.program_runs);counts['body_calls']+=calls.count(0x4a6fb528);counts['start_calls']+=calls.count(0x4a6fd408);counts['listener_calls']+=calls.count(0x4a4076ac)
                counts['ordered_writes']+=len(o.cooldown_writes);counts['notifications']+=len(o.cooldown_notifications);counts['deliveries']+=len(o.delivery_trace);counts['nested_phases']+=int(peak[0]>1);counts['peak_delivery_depth']=max(counts['peak_delivery_depth'],peak[0]);counts['no_fight_phases']+=int(not p.runtime.fight_present)
                digest.update(json.dumps([index,j,op,state_index,actual,cool,random,usage,o.query_trace,o.program_runs,o.cooldown_writes,o.cooldown_notifications,o.delivery_trace]).encode());o.state=old
            check('apply',[11],2);check('apply',[0,1,2,3,4]);check('tick');check('tick');check('tick');check('apply',[5]);check('tick')
            o.update_variable('EffectStep',c.bits(2));p.variable('EffectStep',c.bits(2))
            check('apply',[0,0,1]);check('apply',[3,4,5]);check('tick')
            o.put(0x4a902364,0);p.set_fight(0)
            check('apply',[0,1]);check('apply',[3,5]);check('tick')
        if source_calls!=32:raise RuntimeError(f'Source cooldown body calls: {source_calls}')
        counts['source_body_calls']+=source_calls;counts['cases']+=1
        for trigger in o.triggers:o.call(0x4a6f8e18,trigger);counts['destructors']+=1
        if index%10==0:print(f'SetCooldown {index+1}/{len(corpus)+len(directed)}',flush=True)
    if not counts['nested_phases'] or not counts['listener_calls'] or counts['start_calls']:raise RuntimeError('Missing nested/listener path or unexpected PerkStart use')
    if args.smoke:print('PASS SetCooldown smoke',counts,digest.hexdigest(),flush=True);return
    sanitizer=temp_path('test-perk-setcooldown-sanitize')
    subprocess.run(p.flags+['-O1','-g','-fsanitize=address,undefined','-fno-omit-frame-pointer']+p.modules+[str(ROOT/'engine/tests/test_perk_setcooldown.c'),'-lm','-o',str(sanitizer)],check=True);subprocess.run([str(sanitizer)],check=True)
    files={'tools/verify-perk-setcooldown.py','tools/sf2_setcooldown_oracle.py','engine/tests/test_perk_setcooldown.c','engine/Makefile','tools/check-engine.py','tools/audit-engine-checkpoint.py'}
    files.update('tools/verify-perk-'+name+'.py' for name in ('setvariable','modvariable','setmodframes','expiration','modifiers','conditions'))
    files.update(str(Path(x).relative_to(ROOT)) for x in p.modules);files.update(str(x.relative_to(ROOT)) for x in (ROOT/'engine/include/sf2').glob('*.h'))
    files.update(Path(mod.__file__).relative_to(ROOT).as_posix() for mod in list(sys.modules.values()) if getattr(mod,'__file__',None) and Path(mod.__file__).parent==ROOT/'tools')
    for path,h in hashes.items():
        if sha256(path.read_bytes())!=h:raise RuntimeError('Original resource changed')
    report=dict(status='passed',**counts,result_sha256=digest.hexdigest(),arm_float_abi='hardfp' if args.hard_float else 'softfp',armv6k_elf_sha256=sha256(p.arm_path.read_bytes()),native_sanitizers='ASan + UBSan passed',
        source_hashes={x.relative_to(ROOT).as_posix():h for x,h in hashes.items()},implementation_sha256={x:sha256((ROOT/x).read_bytes()) for x in sorted(files)},
        original_execution=['real Perk factory 6e49d8/parser 6e91b8, pugixml as_int/strtol, independent base Frames interpreter, full 6fb528',
            'real MovesMaps initializer/lookup/insert/rebalance, 4973ec reset, 202560/202330 observer dispatch with negative this adjustment, actual 4076ac/419bb4 Fight indicator listener, 49751c signed minimum/install',
            'real Events/Conditions/queued Actions, timer/undo/clear, nested expiration and deferred retirement; real Trigger destructors'],
        fixtures=['already indexed Fight registrations and explicit model/indicator fields; real Fight listener members registered for event 12, no callback sinks',
            '18 initial button names/enums checked; unknown button keys stay borrowed in C; stable capacity 128 active/name vectors and monotonic record pool',
            'source actions intact in synthetic composition; not activation of complete original source Trigger; direct-body signed/parser series separate from base-expression queue'],
        limitations=['14 remaining Action kinds, full rating/destructors, constructors, forced caller and other observer methods remain',
            'unsafe base numeric fallbacks excluded from queue runtime PASS; direct-body series still runs true integer payload/parser and original body',
            'full cooldown regeneration clock, HUD rendering, model construction/combat/GUI integration absent; GUI unchanged, stage 2 and full game incomplete'])
    suffix='-hardfp' if args.hard_float else '';(ROOT/'build/recovery'/('perk-setcooldown'+suffix+'-validation.json')).write_text(json.dumps(report,indent=2)+'\n');print('PASS SetCooldown',counts,digest.hexdigest(),flush=True)
if __name__=='__main__':main()
