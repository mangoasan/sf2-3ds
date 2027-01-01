#!/usr/bin/env python3
"""Actual DisableInterval parser/ABI, live erase and composed manager runtime."""
import argparse
import ctypes as C
import hashlib
import importlib.util
import itertools
import json
import struct
import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path
from unicorn import UC_HOOK_CODE, UC_HOOK_MEM_WRITE
from unicorn.arm_const import UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3, UC_ARM_REG_SP
from sf2_recovery import ROOT, INPUT, sha256, temp_path
from sf2_disableinterval_oracle import OriginalDisableInterval
from sf2_interval_assets import definitions

spec=importlib.util.spec_from_file_location('disable_damage',ROOT/'tools/verify-perk-additionaldamage.py')
v=importlib.util.module_from_spec(spec);spec.loader.exec_module(v)
m=v.m;c=v.c;e=v.e;s=v.s;U=v.U;Text=v.Text
class Live(C.Structure):_fields_=[('records',C.c_void_p),('count',C.c_size_t),('capacity',C.c_size_t)]

class Portable(v.Portable):
    def trace_program_runs(self):
        self.program_runs=[];programs={}
        for index,(data,p) in enumerate(zip(self.data,self.data_arm)):
            if data.payload.frames.length:programs[p+176]=[index,'Frames']
            if data.payload.kind==10:programs[p+196]=[index,'SetFrames']
            if data.payload.kind in (17,18):
                base=self.arm.read32(p+188)
                for i in range(data.payload.attribute_count):programs[base+20*i+8]=[index,('Value','MinValue','MaxValue')[i]]
        def observe(uc,pc,size,context):
            role=programs.get(uc.reg_read(UC_ARM_REG_R0))
            if role is not None:self.program_runs.append(role)
        return self.arm.uc.hook_add(UC_HOOK_CODE,observe,begin=self.arm.symbols['sf2_perk_string_run'],end=self.arm.symbols['sf2_perk_string_run'])

    def setup_intervals(self,fields):
        self.interval_objects=[];self.interval_addresses=[];self.interval_sizes=[]
        rows=self.hold((Live*len(fields))());words=[]
        for actor,items in enumerate(fields):
            objects=self.hold((c.Interval*len(items))());iw=[]
            for i,(name,kind) in enumerate(items):
                objects[i].name,w=self.text(name);objects[i].type=kind;iw+=w+[kind]
            op=self.words(iw);pointers=self.hold((C.c_void_p*(len(items)+1))(*(C.addressof(objects)+C.sizeof(c.Interval)*i for i in range(len(items))),0))
            addresses=[op+12*i for i in range(len(items))];ptr=self.words(addresses+[0])
            rows[actor]=Live(C.addressof(pointers),len(items),len(items)+1);words+=[ptr,len(items),len(items)+1]
            self.interval_objects.append(objects);self.interval_addresses.append(addresses);self.interval_sizes.append(len(items))
        self.interval_rows=rows;self.intervals_arm=self.words(words)
        self.runtime.intervals=C.addressof(rows);self.arm.uc.mem_write(self.runtime_arm+68,struct.pack('<I',self.intervals_arm))

    def interval_snapshot(self,arm=False):
        result=[]
        for actor,objects in enumerate(self.interval_objects):
            if arm:
                base=self.arm.read32(self.intervals_arm+12*actor);count=self.arm.read32(self.intervals_arm+12*actor+4)
                values=[self.interval_addresses[actor].index(self.arm.read32(base+4*i)) for i in range(self.interval_sizes[actor])]
            else:
                row=self.interval_rows[actor];count=row.count;pointers=C.cast(row.records,C.POINTER(C.c_void_p))
                values=[(pointers[i]-C.addressof(objects))//C.sizeof(c.Interval) for i in range(self.interval_sizes[actor])]
            result.append([count,values])
        return result

    def trace_intervals(self):
        self.interval_trace=[];self.interval_abi=[]
        def write(uc,access,address,size,value,context):
            actor=(address-self.intervals_arm)//12
            if size!=4:raise RuntimeError('C live count write width changed')
            self.interval_trace.append(['end',actor,value,self.interval_snapshot(True)[actor][1]])
        hooks=[self.arm.uc.hook_add(UC_HOOK_MEM_WRITE,write,begin=self.intervals_arm+12*i+4,end=self.intervals_arm+12*i+7) for i in range(2)]
        def observe(uc,pc,size,context):
            n=uc.reg_read(UC_ARM_REG_R2);t=self.arm.read32(uc.reg_read(UC_ARM_REG_SP))
            if not n and not t:return
            ptr=uc.reg_read(UC_ARM_REG_R0);actor=(ptr-self.intervals_arm)//12
            if actor not in (0,1):raise RuntimeError('C interval target differs')
            name=bytes(uc.mem_read(uc.reg_read(UC_ARM_REG_R1),n)).decode() if n else ''
            kind=bytes(uc.mem_read(uc.reg_read(UC_ARM_REG_R3),t)).decode() if t else ''
            self.interval_abi.append(['type',actor,{'Attack':4,'Block':5,'Invulnerable':6,'Invisible':7}.get(kind,0)] if t else ['name',actor,name])
        hooks.append(self.arm.uc.hook_add(UC_HOOK_CODE,observe,begin=self.arm.symbols['sf2_perk_disable_interval'],end=self.arm.symbols['sf2_perk_disable_interval']))
        return hooks

def interval_block(items):
    block=ET.Element('Intervals')
    for name,kind in items:ET.SubElement(block,'Interval',Name=name,Type=kind,Start='0',End='10')
    return block

def compare_vectors(o,p,label):
    expected=o.interval_snapshot();native=p.interval_snapshot();arm=p.interval_snapshot(True)
    if expected!=native or native!=arm or o.interval_trace!=p.interval_trace or o.interval_abi!=p.interval_abi:
        raise RuntimeError(f'Interval {label}: {expected}/{native}/{arm}; erases {o.interval_trace}/{p.interval_trace}; ABI {o.interval_abi}/{p.interval_abi}')
    return expected

def parser_nodes():
    for name,kind,frames in itertools.product((None,'','Alpha'),(None,'','Attack'),(None,'','?Variable[EffectStep]+1')):
        node=ET.Element('DisableInterval',Name='Base',Namespace='NS')
        for key,value in [('IntervalName',name),('IntervalType',kind),('Frames',frames)]:
            if value is not None:node.set(key,value)
        yield node
    for kind in ('Attack','Block','Invulnerable','Invisible','Unstable','Uninterrupt','SelfUninterrupt','attack','Attack ',' Attack','0','Unknown','?Variable[EffectStep]','?UniformFloatRandom[]'):
        yield ET.Element('DisableInterval',IntervalName='Alpha',IntervalType=kind)
    yield ET.Element('DisableInterval',intervalName='Alpha',intervalType='Attack',Type='Block')
    yield ET.Element('DisableInterval',IntervalName='A & <B> " C',IntervalType='invisible',Player='Both')
    yield ET.Element('DisableInterval',IntervalName='x'*512,IntervalType='y'*513)

def directed_nodes():
    rows=[{},dict(IntervalName=''),dict(IntervalName='Alpha'),dict(IntervalName='Alpha '),dict(IntervalName='alpha'),
        dict(IntervalName='Unstable'),dict(IntervalType='Attack'),dict(IntervalType='Block'),dict(IntervalType='Invulnerable'),
        dict(IntervalType='Invisible'),dict(IntervalType='Unstable'),dict(IntervalType='attack'),dict(IntervalType='Attack '),
        dict(IntervalName='Alpha',IntervalType='Attack'),dict(IntervalName='Alpha',IntervalType='Unknown'),
        dict(IntervalName='Alpha',IntervalType=''),dict(IntervalName='?Variable[EffectStep]'),
        dict(IntervalName='Alpha',IntervalType='?UniformFloatRandom[]'),dict(intervalType='Attack',intervalName='Alpha')]
    result=[]
    for i,row in enumerate(rows):
        for player in ('Me','Enemy'):
            attrs=dict(Name='Disable',Namespace='NS',Player=player,**row)
            if i%4:attrs['Frames']=('', '2', '?Variable[EffectStep]+?UniformFloatRandom[]+1')[i%4-1]
            result.append(ET.Element('DisableInterval',attrs))
    for player in ('','Me','Enemy','Both'):result.append(ET.Element('DisableInterval',Player=player))
    return result

def vector_cases(o,p,counts,digest,smoke):
    # Exhaustive two-symbol memberships expose skip, stale-tail revisit and
    # separate erase index, rather than assuming remove_if semantics.
    memberships=[interval_block([('Alpha','Attack') if bit else ('Beta','Block') for bit in pattern])
        for n in range(0,5 if smoke else 7) for pattern in itertools.product((0,1),repeat=n)]
    source=ET.parse(INPUT/'unpacked/files/assets/animations/moves.xml').getroot()
    originals=[node.find('Intervals') for node in list(source.iter('Template'))+list(source.iter('Move')) if node.find('Intervals') is not None]
    if not smoke and len(originals)!=563:raise RuntimeError('Source interval block count changed')
    memberships+=originals[:3] if smoke else originals
    blocks=[e.block('<DisableInterval IntervalType="Attack"/><DisableInterval IntervalName="Alpha"/>'
        '<DisableInterval IntervalType="Unknown" IntervalName="Alpha"/><DisableInterval IntervalType="Invisible"/>'
        '<DisableInterval IntervalType="Block"/><DisableInterval IntervalName="Unstable"/>')]
    directed_count=len(memberships)-len(originals if not smoke else originals[:3])
    for index,block in enumerate(memberships):
        for action in ((0,1) if index<directed_count else (index%6,)):
            # Each independent case restores the original snapshot. Keeping
            # XML documents/ModelInfo alive across all cases exhausts the
            # monotonic arena; never recycle memory within a live scenario.
            o.build_fight(blocks);p.begin_fight(blocks,o.names)
            actors,f=m.fields(index%8);o.setup_fight(blocks,actors,f,'Earlier');p.setup_fight(blocks,actors,f,'Earlier')
            data=o.setup_intervals([block,block]);p.setup_intervals(data)
            if data[0]!=[[row['name'],row['type']] for row in definitions(block)]:raise RuntimeError('Real interval parser fields differ from source')
            initial=o.interval_snapshot();oh=o.trace_intervals();ph=p.trace_intervals()
            try:expected=o.execute('apply',[action],index%2,(index//2)%2);actual=p.execute('apply',[action],index%2,(index//2)%2)
            finally:
                for h in oh:o.uc.hook_del(h)
                for h in ph:p.arm.uc.hook_del(h)
            if expected!=actual:raise RuntimeError(f'Vector manager differs {index}/{action}')
            result=compare_vectors(o,p,f'vector {index}/{action}')
            counts['vector_cases']+=1;counts['vector_erases']+=len(o.interval_trace);counts['type_payload_calls']+=sum(row[0]=='type' for row in o.interval_abi)
            counts['source_interval_blocks']+=int(index>=directed_count)
            if index>=directed_count:counts['source_intervals']+=len(block)
            digest.update(json.dumps(['vector',index,action,data,initial,result,o.interval_trace,o.interval_abi,actual]).encode())
            for trigger in o.triggers:o.call(0x4a6f8e18,trigger);counts['destructors']+=1
        if index%100==0:print(f'DisableInterval live vectors {index+1}/{len(memberships)}',flush=True)

def main():
    ap=argparse.ArgumentParser();ap.add_argument('--hard-float',action='store_true');ap.add_argument('--smoke',action='store_true');args=ap.parse_args()
    o=OriginalDisableInterval();p=Portable(args.hard_float);digest=hashlib.sha256()
    counts=dict(classification_only_cases=0,parser_cases=0,vector_cases=0,vector_erases=0,type_payload_calls=0,source_interval_blocks=0,source_intervals=0,
        source_action_records=0,directed_cases=0,cases=0,phases=0,ordered_erases=0,body_calls=0,primary_body_calls=0,source_body_calls=0,source_primary_erases=0,
        start_calls=0,setmodframes_calls=0,live_condition_calls=0,live_condition_passes=0,live_condition_failures=0,
        query_boundaries=0,program_runs=0,deliveries=0,nested_phases=0,peak_delivery_depth=0,no_fight_phases=0,destructors=0)
    paths=[INPUT/'ShadowFight2.elf',INPUT/'unpacked/files/assets/perks.xml',INPUT/'unpacked/files/assets/internalSettings.xml',INPUT/'unpacked/files/assets/animations/moves.xml'];hashes={x:sha256(x.read_bytes()) for x in paths}
    p.native.sf2_perk_action_kind.argtypes=[Text,C.POINTER(U)]
    for tag in ('AddBullets','AddMagicCharge','SetHit'):
        rows=o.build_fight([e.block('<'+tag+'/>')]);text,w=p.text(tag);native=U(999);out=p.words([999])
        status=p.native.sf2_perk_action_kind(text,C.byref(native));other=p.arm.call(p.arm.symbols['sf2_perk_action_kind'],*w,out)
        if status or other or native.value!=rows[0]['kind'] or native.value!=p.arm.read32(out):raise RuntimeError('Real factory classification differs: '+tag)
        counts['classification_only_cases']+=1;digest.update(json.dumps(['classification-only',tag,native.value]).encode())
        o.call(0x4a6f8e18,o.trigger);counts['destructors']+=1
    for node in parser_nodes():
        blocks=[e.block(ET.tostring(node,encoding='unicode'))];want=o.build_fight(blocks);got=p.begin_fight(blocks,o.names)
        if want!=got or 0x5c not in o.allocations:raise RuntimeError(f'Disable parser {ET.tostring(node)}: {want}/{got}')
        digest.update(json.dumps(['parser',ET.tostring(node,encoding='unicode'),want]).encode());counts['parser_cases']+=1
        o.call(0x4a6f8e18,o.trigger);counts['destructors']+=1
    o=OriginalDisableInterval();corpus=[]
    if not args.smoke:
        o.prepare(paths[1].read_bytes());o.load_cache()
        corpus=[n for ts in o.loaded_triggers.values() for t in ts for n in s.element(t).findall('Actions/DisableInterval')]
        if len(corpus)!=1:raise RuntimeError('Source DisableInterval record count changed')
    directed=directed_nodes();counts['source_action_records']=len(corpus);counts['directed_cases']=len(directed)
    print('Source DisableInterval records:',len(corpus),flush=True)
    for index,node in enumerate(corpus+directed):
        primary=e.block(ET.tostring(node,encoding='unicode')+'<SetCooldown Button="Punch" Frames="?Variable[EffectStep]+1" Player="Enemy"/>'
            '<ModVariable Name="EffectStep" Value="3" Frames="1"/><ModAttributes Name="A" DamageFactor="?Variable[EffectStep]+1" Frames="1" Namespace="NS"/>'
            '<ModFlag Name="NestedAnchor" Namespace="Nested"/><ClearMods Name="A"/>'
            '<DisableInterval Player="Enemy" IntervalName="Alpha" Frames="?Variable[EffectStep]+1"/>'
            '<ChangeImpulse Player="Enemy" MultiplierX="2" MultiplierY="nan" MultiplierZ="-0"/>'
            '<ChangeHitEffectScale Player="Enemy" Scale="-2.5"/><ChangeAdditionalDamageValue Name="Damage" Player="Enemy" Value="-0" Frames="1"/>'
            '<SetModFrames Name="Damage" Frames="?Variable[EffectStep]+1"/>')
        response=e.block('<DisableInterval IntervalType="Block" Frames="?Variable[EffectStep]+2"/>'
            '<SetVariable Name="Seen" Value="?Variable[EffectStep]+1"/><ClearMods Name="NestedAnchor"/>','<ModExpires Name="A"/>','<GreaterEqual Value1="?Variable[EffectStep]" Value2="0"/>')
        inner=e.block('<DisableInterval Player="Enemy" IntervalType="Unknown" IntervalName="Alpha"/>'
            '<SetCooldown Button="Ranged" Frames="2"/>','<ModExpires Name="NestedAnchor" Namespace="Nested"/>')
        # This actual Condition observes the live erased vector, not setup's
        # former actor snapshot. It also exercises failed Event shared owner.
        gated=e.block('<SetVariable Name="LiveInterval" Value="7"/>','<ModExpires/>','<CurrentInterval Name="Alpha" Type="Attack"/>',owner=1)
        remote=e.block('<ModFlag Name="Remote" Namespace="NS" Frames="1"/>',owner=1,identity=2,mask=0)
        blocks=[primary,response,inner,gated,remote]
        want=o.build_fight(blocks);got=p.begin_fight(blocks,o.names)
        for row in want:row.pop('clear_name',None);row.pop('clear_namespace',None)
        if want!=got:raise RuntimeError(f'Disable payload {index}: {want}/{got}')
        primary_calls=0
        for j in range(8):
            actors,f=m.fields(j)
            for actor,extra in enumerate(f['queries']['extras']):extra['attributes']=[(key,13+actor) for key in o.names]
            f['starts']=[['OwnerPerk',7]];f['account']=[['OwnerPerk',9]]
            o.setup_fight(blocks,actors,f,'Earlier');p.setup_fight(blocks,actors,f,'Earlier')
            fight=int(j!=0);o.setup_usage(f,1,1,123,fight);p.setup_usage(f,1,1,123,fight);p.set_fight(fight)
            rows,views,listeners=v.v.v.v.state_fields(j);o.setup_cooldown(rows,views,listeners);p.setup_cooldown(rows,views,listeners,[name for name,value in o.button_map() if value==0])
            o.setup_damage([0x7fc12345,0x80000000]);p.setup_damage([0x7fc12345,0x80000000])
            o.setup_scale([0x80000000,0x7fc12345]);p.setup_scale([0x80000000,0x7fc12345])
            impulse=[[c.bits(j+.125),0x7fc12345,0x80000000],[0xff800000,c.bits(-j-.75),0xffffffff]]
            o.setup_impulse(impulse);p.setup_impulse(impulse)
            def reload():
                items=[('Alpha','Attack'),('Beta','Block'),('Alpha','Attack'),('Unstable',''),('Uninterrupt',''),('SelfUninterrupt',''),('Other','Unknown'),('Hidden','Invisible'),('Shield','Invulnerable')]
                if j%3==1:items.reverse()
                if j%3==2:items=items[:2]+items[-2:]
                p.setup_intervals(o.setup_intervals([interval_block(items),interval_block(list(reversed(items)))]))
            reload()
            def check(op,indices=(),state_index=0):
                nonlocal primary_calls
                old=o.state;o.state=o.states[state_index];p.state=p.perk_states[state_index].active;p.state_arm=p.ps_arm[state_index]+12
                oh=o.trace_intervals();ph=p.trace_intervals();orh=o.trace_program_runs();prh=p.trace_program_runs();calls=[];peak=[0];notifications=[];condition_results=[]
                before=[o.damage_snapshot(),o.scale_snapshot(),o.impulse_snapshot(),o.cooldown_snapshot()]
                def observe(uc,pc,size,context):
                    nonlocal primary_calls
                    if pc==0x4a202560:notifications.append(uc.reg_read(UC_ARM_REG_R1))
                    elif pc in (0x4a6e9f0c,0x4a6ea040):condition_results.append(uc.reg_read(UC_ARM_REG_R0))
                    else:calls.append(pc)
                    if pc==0x4a6fb1e0 and o.read32(uc.reg_read(UC_ARM_REG_R1)+12)==o.actions[0]:primary_calls+=1
                ch=[o.uc.hook_add(UC_HOOK_CODE,observe,begin=pc,end=pc) for pc in (0x4a6fb1e0,0x4a6fd408,0x4a6fefe4,0x4a202560,0x4a6e9ed8,0x4a6e9f0c,0x4a6ea040)]
                def depth(uc,access,address,size,value,context):peak[0]=max(peak[0],value)
                dh=p.arm.uc.hook_add(UC_HOOK_MEM_WRITE,depth,begin=p.fight_arm+72,end=p.fight_arm+75)
                try:expected=o.execute(op,indices,j%2,(j//2)%2);actual=p.execute(op,indices,j%2,(j//2)%2)
                except Exception as error:raise RuntimeError(f'Disable case={index} j={j} op={op} node={ET.tostring(node)}') from error
                finally:
                    for h in oh+[orh]+ch:o.uc.hook_del(h)
                    for h in ph+[prh,dh]:p.arm.uc.hook_del(h)
                result=compare_vectors(o,p,f'{index}/{j}/{op}');random=o.read32(o.random_address());usage=o.usage_snapshot()
                if expected!=actual or o.program_runs!=p.program_runs or o.query_trace!=p.query_trace or o.delivery_trace!=p.delivery_trace or random!=p.random.value or usage!=p.usage_snapshot(False) or usage!=p.usage_snapshot(True):
                    raise RuntimeError(f'Disable state {index}/{j}/{op}: {expected}/{actual}; queries {o.query_trace}/{p.query_trace}; runs {o.program_runs}/{p.program_runs}; delivery {o.delivery_trace}/{p.delivery_trace}')
                after=[o.damage_snapshot(),o.scale_snapshot(),o.impulse_snapshot(),o.cooldown_snapshot()]
                for fn in ('damage_snapshot','scale_snapshot','impulse_snapshot','cooldown_snapshot'):
                    if getattr(o,fn)()!=getattr(p,fn)() or getattr(p,fn)()!=getattr(p,fn)(True):raise RuntimeError('Composed model differs: '+fn)
                if indices==[0] and (before!=after or o.delivery_trace or notifications or 0x4a6fd408 in calls or o.read32(o.state+16)!=o.read32(o.state+20)):raise RuntimeError('Standalone Disable retained/notified/changed unrelated fields')
                if indices==[0] and index<len(corpus):counts['source_primary_erases']+=len(o.interval_trace)
                if calls.count(0x4a6fd408)!=calls.count(0x4a6fefe4):raise RuntimeError('PerkStart called outside SetModFrames control')
                if len(condition_results)!=calls.count(0x4a6e9ed8):raise RuntimeError('Live Condition entry/return observations differ')
                counts['live_condition_calls']+=len(condition_results);counts['live_condition_passes']+=sum(bool(x) for x in condition_results);counts['live_condition_failures']+=sum(not x for x in condition_results)
                counts['setmodframes_calls']+=calls.count(0x4a6fefe4)
                counts['phases']+=1;counts['query_boundaries']+=len(o.query_trace);counts['program_runs']+=len(o.program_runs);counts['body_calls']+=calls.count(0x4a6fb1e0);counts['start_calls']+=calls.count(0x4a6fd408);counts['ordered_erases']+=len(o.interval_trace);counts['deliveries']+=len(o.delivery_trace)
                counts['type_payload_calls']+=sum(row[0]=='type' for row in o.interval_abi)
                counts['nested_phases']+=int(peak[0]>1);counts['peak_delivery_depth']=max(counts['peak_delivery_depth'],peak[0]);counts['no_fight_phases']+=int(not p.runtime.fight_present)
                digest.update(json.dumps([index,j,op,state_index,actual,result,random,usage,o.query_trace,o.program_runs,o.interval_trace,o.interval_abi,o.delivery_trace,after]).encode());o.state=old
            check('apply',[0]);check('apply',[17],2);reload();check('apply',[0,1,2,3,4,6,7,8,9]);check('apply',[10]);check('tick');check('tick');check('tick');check('apply',[5]);check('tick')
            o.update_variable('EffectStep',c.bits(2));p.variable('EffectStep',c.bits(2));reload()
            check('apply',[0,0,1]);check('apply',[3,4,5]);check('tick')
            o.put(0x4a902364,0);p.set_fight(0);reload()
            check('apply',[0,1]);check('apply',[3,5]);check('tick')
        if primary_calls!=40:raise RuntimeError(f'Primary Disable calls: {primary_calls}')
        counts['primary_body_calls']+=primary_calls
        if index<len(corpus):counts['source_body_calls']+=primary_calls
        counts['cases']+=1
        for trigger in o.triggers:o.call(0x4a6f8e18,trigger);counts['destructors']+=1
        if index%10==0:print(f'DisableInterval composed {index+1}/{len(corpus)+len(directed)}',flush=True)
    vector_cases(o,p,counts,digest,args.smoke)
    if not args.smoke and (counts['source_interval_blocks'],counts['source_intervals'])!=(563,1931):raise RuntimeError('Original interval corpus incomplete')
    if not args.smoke and not counts['source_primary_erases']:raise RuntimeError('Source DisableInterval never erased a matching live interval')
    if not counts['nested_phases'] or not counts['live_condition_passes'] or not counts['live_condition_failures'] or counts['start_calls']!=counts['setmodframes_calls']:raise RuntimeError('Missing nested/live Condition path or unexpected PerkStart')
    if args.smoke:print('PASS DisableInterval smoke',counts,digest.hexdigest(),flush=True);return
    sanitizer=temp_path('test-perk-disableinterval-sanitize')
    subprocess.run(p.flags+['-O1','-g','-fsanitize=address,undefined','-fno-omit-frame-pointer']+p.modules+[str(ROOT/'engine/tests/test_perk_disableinterval.c'),'-lm','-o',str(sanitizer)],check=True);subprocess.run([str(sanitizer)],check=True)
    files={'tools/verify-perk-disableinterval.py','tools/sf2_disableinterval_oracle.py','engine/tests/test_perk_disableinterval.c','engine/Makefile','tools/check-engine.py','tools/audit-engine-checkpoint.py'}
    files.update(str(Path(x).relative_to(ROOT)) for x in p.modules);files.update(str(x.relative_to(ROOT)) for x in (ROOT/'engine/include/sf2').glob('*.h'))
    files.update(Path(mod.__file__).relative_to(ROOT).as_posix() for mod in list(sys.modules.values()) if getattr(mod,'__file__',None) and Path(mod.__file__).parent==ROOT/'tools')
    for path,h in hashes.items():
        if sha256(path.read_bytes())!=h:raise RuntimeError('Original resource changed')
    report=dict(status='passed',**counts,result_sha256=digest.hexdigest(),arm_float_abi='hardfp' if args.hard_float else 'softfp',armv6k_elf_sha256=sha256(p.arm_path.read_bytes()),native_sanitizers='ASan + UBSan passed',
        source_hashes={x.relative_to(ROOT).as_posix():h for x,h in hashes.items()},implementation_sha256={x:sha256((ROOT/x).read_bytes()) for x in sorted(files)},
        original_execution=['real Perk factory 6e49d8, 5c allocation, dc00 vtable, parser 6e6c08 and two exact strings; optional base Frames and actual target getter',
            'real 6fb1e0, 47010c classifier, aligned stack enum pointer ->494d20 ->44e518; name C string ->494d28 ->44e5b0',
            'real Interval/Attack constructors, XML parsers, live vector memmove/old end/stale tail, full manager dispatch, Events/Conditions including live CurrentInterval, nested expiration and Trigger destructors'],
        fixtures=['indexed Fight registrations and current actor/model/indicator fields; no full constructors',
            'interval membership supplied in live playback vectors with spare readable one-past slot; objects built by actual constructors/parsers, no pose-loop activation',
            'stable capacity 128 active/name vectors and monotonic record pool; source Actions kept whole after real cache/Set substitution; synthetic compositions are not full source Triggers'],
        limitations=['10 other Action kinds, rating, full runtime destructors, constructors, forced caller and other observers remain',
            'unsafe null target/playback refused in C; erased objects remain borrowed; no full model/pose-loop/combat/GUI integration',
            'GUI unchanged, no new GUI run; stage 2 and full game incomplete'])
    suffix='-hardfp' if args.hard_float else '';(ROOT/'build/recovery'/('perk-disableinterval'+suffix+'-validation.json')).write_text(json.dumps(report,indent=2)+'\n');print('PASS DisableInterval',counts,digest.hexdigest(),flush=True)
if __name__=='__main__':main()
