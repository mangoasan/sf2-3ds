#!/usr/bin/env python3
"""Real ChangeAdditionalDamageValue payload, statistics and retained delivery."""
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
from unicorn import UC_HOOK_CODE,UC_HOOK_MEM_WRITE
from unicorn.arm_const import UC_ARM_REG_R1,UC_ARM_REG_PC
from sf2_recovery import ROOT,INPUT,sha256, temp_path
from sf2_additionaldamage_oracle import OriginalAdditionalDamage

spec=importlib.util.spec_from_file_location('damage_scale',ROOT/'tools/verify-perk-hiteffectscale.py')
v=importlib.util.module_from_spec(spec);spec.loader.exec_module(v)
m=v.m;c=v.c;e=v.e;s=v.s;U=v.U;Text=v.Text
class Portable(v.Portable):
    def setup_damage(self,rows):
        values=self.hold((U*len(rows))(*rows));ptr=self.words(rows)
        self.runtime.additional_damage_values=C.addressof(values)
        self.arm.uc.mem_write(self.runtime_arm+64,struct.pack('<I',ptr))
        self.damage_rows=values;self.damage_arm=ptr
    def damage_snapshot(self,arm=False):
        return [self.arm.read32(self.damage_arm+4*i) if arm else self.damage_rows[i] for i in range(2)]
    def trace_damage(self):
        self.damage_writes=[]
        def write(uc,access,address,size,value,context):
            offset=address-self.damage_arm
            if size!=4 or offset%4:raise RuntimeError('Unexpected C Value write width')
            self.damage_writes.append([offset//4,value])
        return self.arm.uc.hook_add(UC_HOOK_MEM_WRITE,write,begin=self.damage_arm,end=self.damage_arm+7)
    def setup_statistics(self,rows):
        for actor,row in enumerate(rows):
            values=C.cast(self.actor_rows[actor].damage_perks,C.POINTER(U))
            for i,value in enumerate(row):values[i]=value
            self.actor_rows[actor].damage_count=len(row)
            base=self.actor_arm_ptr+32*actor;ptr=self.arm.read32(base+20)
            for i,value in enumerate(row):self.arm.uc.mem_write(ptr+4*i,struct.pack('<I',value))
            self.arm.uc.mem_write(base+24,struct.pack('<I',len(row)))

def statistics_cases(o,p,counts,digest):
    blocks=[e.block('<ChangeAdditionalDamageValue Name="First" Namespace="Shared" Player="Enemy" Value="nan(123456789abcde)"/>'
        '<ClearMods Namespace="Shared"/>'),
        e.block('<ChangeAdditionalDamageValue Name="Second" Namespace="Shared" Value="-0"/>',owner=1,identity=2,mask=0),
        e.block('', '<ModExpires Name="Never"/>',owner=1)]
    want=o.build_fight(blocks);got=p.begin_fight(blocks,o.names)
    for row in want:row.pop('clear_name',None);row.pop('clear_namespace',None)
    if want!=got:raise RuntimeError('Statistics suite parser mismatch')
    for case in range(80):
        owner=case%2;incoming=(case//2)%2;source=(case//4)%2
        raw=(0,1,165,255,256)[(case//8)%5];fight=case//40
        actors,f=m.fields(case%8)
        f['actors'][owner]['is_player']=raw;f['actors'][1-owner]['is_player']=int(not(raw&255))
        o.setup_fight(blocks,actors,f,'Earlier');p.setup_fight(blocks,actors,f,'Earlier')
        o.put(0x4a902364,0x10030000 if fight else 0);p.set_fight(fight)
        for parent in dict.fromkeys(o.parents):o.put(parent+0xe8,0x10040000+owner*0x1000)
        parents=C.cast(p.fight.parents,C.POINTER(U));pa=p.arm.read32(p.fight_arm+64)
        for i in range(p.fight.parent_count):
            parents[2*i+1]=owner;p.arm.uc.mem_write(pa+8*i+4,struct.pack('<I',owner))
        # Two private identities may share a statistical ID. Alternate a new
        # ID to exercise ordered unique append and the real original growth.
        second_id=77 if case%2 else 91;o.put(o.parents[1]+0x20,second_id)
        p.data[2].perk_id=second_id;p.arm.uc.mem_write(p.data_arm[2]+172,struct.pack('<I',second_id))
        stats=[[],[101,77]] if (case//2)%2 else [[101,77],[]]
        expected_stats=[list(row) for row in stats]
        o.setup_statistics(stats);p.setup_statistics(stats)
        o.setup_damage([0x7fc12345,0xff800000]);p.setup_damage([0x7fc12345,0xff800000])
        for step,(indices,state_index,perk_id) in enumerate((([0],0,77),([0],0,77),([2],1,second_id),([1],0,None),([],1,None))):
            old=o.state;o.state=o.states[state_index];p.state=p.perk_states[state_index].active;p.state_arm=p.ps_arm[state_index]+12
            oh=o.trace_damage();ph=p.trace_damage();orh=o.trace_program_runs();prh=p.trace_program_runs()
            try:expected=o.execute('apply',indices,incoming,source);actual=p.execute('apply',indices,incoming,source)
            finally:
                for h in (oh,orh):o.uc.hook_del(h)
                for h in (ph,prh):p.arm.uc.hook_del(h)
            if perk_id is not None and raw&255 and perk_id not in expected_stats[source]:expected_stats[source].append(perk_id)
            if expected!=actual or actual[0][4]!=expected_stats or o.damage_snapshot()!=p.damage_snapshot() or p.damage_snapshot()!=p.damage_snapshot(True) or o.damage_writes!=p.damage_writes or o.program_runs!=p.program_runs or o.query_trace!=p.query_trace or o.delivery_trace!=p.delivery_trace:
                raise RuntimeError(f'Statistics {case}/{step}: {expected}/{actual}, expected IDs {expected_stats}, writes {o.damage_writes}/{p.damage_writes}')
            if step<3:
                target=1-incoming if step<2 else incoming
                if o.damage_snapshot()[target]!=(0x7fd1a2b3 if step<2 else 0x80000000):raise RuntimeError('Wrong raw target Value')
            counts['statistics_phases']+=1;counts['statistics_writes']+=len(o.damage_writes)
            digest.update(json.dumps(['statistics',case,step,raw,fight,actual,o.damage_snapshot(),o.damage_writes,o.query_trace,o.delivery_trace]).encode());o.state=old
        if fight:
            if o.damage_snapshot()!=[0,0] or p.fight.retired.count!=3:raise RuntimeError('Retained removal/reset/retirement count differs')
        else:
            if sum(len(row[1]) for row in actual[0][2])!=3:raise RuntimeError('No-Fight Namespace references disappeared')
        counts['statistics_cases']+=1
    for trigger in o.triggers:o.call(0x4a6f8e18,trigger);counts['destructors']+=1

def timer_cases(o,p,counts,digest):
    for frames in (None,'','0','-1','1','2','?Variable[EffectStep]+?UniformFloatRandom[]+1'):
        node=ET.Element('ChangeAdditionalDamageValue',Name='Damage',Namespace='NS',Player='Enemy',Value='0x1.8p2')
        if frames is not None:node.set('Frames',frames)
        blocks=[e.block(ET.tostring(node,encoding='unicode')+'<ModFlag Name="Anchor" Namespace="Nested"/>'),
            e.block('<ClearMods Name="Anchor"/>','<ModExpires Name="Damage"/>'),
            e.block('<ChangeAdditionalDamageValue Name="After" Player="Enemy" Value="nan(123456789abcde)"/>',
                '<ModExpires Name="Anchor" Namespace="Nested"/>'),
            e.block('', '<ModExpires Name="Never"/>',owner=1)]
        o.build_fight(blocks);p.begin_fight(blocks,o.names)
        for j in range(8):
            actors,f=m.fields(j);fight=j%2
            o.setup_fight(blocks,actors,f,'Earlier');p.setup_fight(blocks,actors,f,'Earlier')
            o.put(0x4a902364,0x10030000 if fight else 0);p.set_fight(fight)
            o.setup_damage([0x7fc12345,0x80000000]);p.setup_damage([0x7fc12345,0x80000000])
            incoming=(j//2)%2;source=(j//4)%2
            expected=o.execute('apply',[0,1],incoming,source);actual=p.execute('apply',[0,1],incoming,source)
            if expected!=actual:raise RuntimeError('Timer setup mismatch')
            rec=o.read32(o.read32(o.state+16));native=C.cast(C.cast(p.state.records,C.POINTER(C.c_void_p))[0],C.POINTER(m.Record)).contents
            ar=p.arm.read32(p.arm.read32(p.state_arm))
            elapsed=(0,0x80000000,0x7fc12345,0x7f800000,0xff800000,0x3f800000,0x4f000000,0x40000000)[j]
            expired=1 if j%3==0 else 0
            o.put(rec+16,elapsed);o.uc.mem_write(rec,bytes([expired]));native.elapsed_bits=elapsed;native.expired=expired
            p.arm.uc.mem_write(ar+16,struct.pack('<I',elapsed));p.arm.uc.mem_write(ar+4,struct.pack('<I',expired))
            # Change the owner variable between apply and undo. The supplied
            # parent table remains authoritative even with no Fight.
            o.update_variable('EffectStep',c.bits(7));p.variable('EffectStep',c.bits(7))
            for step,op in enumerate(('tick','sweep')):
                if step:
                    o.uc.mem_write(rec,b'\x01');native.expired=1;p.arm.uc.mem_write(ar+4,struct.pack('<I',1))
                oh=o.trace_damage();ph=p.trace_damage();orh=o.trace_program_runs();prh=p.trace_program_runs();peak=[0]
                def depth(uc,access,address,size,value,context):peak[0]=max(peak[0],value)
                dh=p.arm.uc.hook_add(UC_HOOK_MEM_WRITE,depth,begin=p.fight_arm+72,end=p.fight_arm+75)
                try:expected=o.execute(op);actual=p.execute(op)
                finally:
                    for h in (oh,orh):o.uc.hook_del(h)
                    for h in (ph,prh,dh):p.arm.uc.hook_del(h)
                if expected!=actual or o.damage_snapshot()!=p.damage_snapshot() or p.damage_snapshot()!=p.damage_snapshot(True) or o.damage_writes!=p.damage_writes or o.program_runs!=p.program_runs or o.query_trace!=p.query_trace or o.delivery_trace!=p.delivery_trace or o.read32(o.random_address())!=p.random.value:
                    raise RuntimeError(f'Timer {frames!r}/{j}/{op}: {expected}/{actual}, writes {o.damage_writes}/{p.damage_writes}')
                if o.read32(rec+16)!=native.elapsed_bits or native.elapsed_bits!=p.arm.read32(ar+16) or o.read32(rec+20)!=native.frames or native.frames!=p.arm.read32(ar+20):raise RuntimeError('Removed record elapsed/Frames differs')
                counts['timer_phases']+=1;counts['timer_writes']+=len(o.damage_writes);counts['timer_query_boundaries']+=len(o.query_trace)
                counts['timer_nested_phases']+=int(peak[0]>1)
                digest.update(json.dumps(['timer',frames,j,op,actual,o.damage_snapshot(),o.damage_writes,o.program_runs,o.query_trace,o.delivery_trace,native.elapsed_bits,native.frames,p.random.value]).encode())
            if fight and not p.fight.retired.count:raise RuntimeError('Kind 22 did not produce real retained expiration')
            counts['timer_cases']+=1
        for trigger in o.triggers:o.call(0x4a6f8e18,trigger);counts['destructors']+=1

def parser_case(o,p,node,counts,digest):
    blocks=[e.block(ET.tostring(node,encoding='unicode'))]
    want=o.build_fight(blocks);got=p.begin_fight(blocks,o.names)
    if want!=got:raise RuntimeError(f'Value parser {ET.tostring(node)}: {want}/{got}')
    if 0x48 not in o.allocations:raise RuntimeError('Real ChangeAdditionalDamageValue allocation missing')
    counts['parser_cases']+=1;counts['parser_float_getters']+=o.damage_parser_getters
    digest.update(json.dumps(['parser',ET.tostring(node,encoding='unicode'),want]).encode())
    o.call(0x4a6f8e18,o.trigger);counts['destructors']+=1

def parser_nodes():
    for node in v.parser_nodes():
        text=node.get('Scale')
        yield ET.Element('ChangeAdditionalDamageValue',**({} if text is None else {'Value':text}))
    yield ET.Element('ChangeAdditionalDamageValue',value='6',Scale='7',Multiplier='8',MultiplierX='9')
    yield ET.Element('ChangeAdditionalDamageValue',Value='',value='6',Scale='7')

def directed_nodes():
    rows=[{},dict(Value=''),dict(Value='1.25'),dict(Value='0'),dict(Value='-0'),dict(Value='nan'),
        dict(Value='-nan'),dict(Value='nan(123456789abcde)'),dict(Value='inf'),dict(Value='-inf'),
        dict(Value='1e-45'),dict(Value='-1e-46'),dict(Value='16777217'),dict(Value='1.000000059604644775390626'),
        dict(Value='?Variable[EffectStep]'),dict(Value='?UniformFloatRandom[]'),dict(Value='1+2'),
        dict(Value='0x1.8p+2'),dict(Value='  -2.5suffix'),dict(Value='(-3)'),dict(value='8',Scale='9')]
    nodes=[]
    for i,row in enumerate(rows):
        for player in ('Me','Enemy'):
            attrs=dict(Name='Value',Namespace='NS',Player=player,**row)
            # Absent and present-empty base Frames also reach the real runtime.
            if i%4:attrs['Frames']=('', '2', '?Variable[EffectStep]+1')[i%4-1]
            nodes.append(ET.Element('ChangeAdditionalDamageValue',attrs))
    for player in ('','Me','Enemy'):
        nodes.append(ET.Element('ChangeAdditionalDamageValue',Player=player,Value='3'))
    return nodes


def main():
    ap=argparse.ArgumentParser();ap.add_argument('--hard-float',action='store_true');ap.add_argument('--smoke',action='store_true');args=ap.parse_args()
    o=OriginalAdditionalDamage();p=Portable(args.hard_float);digest=hashlib.sha256()
    counts=dict(timer_cases=0,timer_phases=0,timer_writes=0,timer_query_boundaries=0,timer_nested_phases=0,statistics_cases=0,statistics_phases=0,statistics_writes=0,source_action_records=0,directed_cases=0,cases=0,phases=0,parser_cases=0,parser_float_getters=0,ordered_writes=0,body_calls=0,source_body_calls=0,primary_body_calls=0,
        start_calls=0,query_boundaries=0,program_runs=0,deliveries=0,nested_phases=0,peak_delivery_depth=0,no_fight_phases=0,destructors=0)
    paths=[INPUT/'ShadowFight2.elf',INPUT/'unpacked/files/assets/perks.xml',INPUT/'unpacked/files/assets/internalSettings.xml'];hashes={x:sha256(x.read_bytes()) for x in paths}
    for node in parser_nodes():parser_case(o,p,node,counts,digest)
    # Source cache gets an independent original instance after the parser
    # series, preserving all original cache/Set substitutions and lazy globals.
    o=OriginalAdditionalDamage();corpus=[]
    if not args.smoke:
        o.prepare(paths[1].read_bytes());o.load_cache()
        corpus=[n for ts in o.loaded_triggers.values() for t in ts for n in s.element(t).findall('Actions/ChangeAdditionalDamageValue')]
        if len(corpus)!=1:raise RuntimeError('Unexpected source ChangeAdditionalDamageValue record count')
    directed=directed_nodes();counts['source_action_records']=len(corpus);counts['directed_cases']=len(directed)
    for index,node in enumerate(corpus+directed):
        primary=e.block(ET.tostring(node,encoding='unicode')+'<SetCooldown Button="Punch" Frames="?Variable[EffectStep]+1" Player="Enemy"/>'
            '<ModVariable Name="EffectStep" Value="3" Frames="1"/><ModAttributes Name="A" DamageFactor="?Variable[EffectStep]+1" Frames="1" Namespace="NS"/>'
            '<ModFlag Name="NestedAnchor" Namespace="Nested"/><ClearMods Name="A"/>'
            '<ChangeAdditionalDamageValue Player="Enemy" Value="-0" Frames="?Variable[EffectStep]+1"/>'
            '<ChangeImpulse Player="Enemy" MultiplierX="2" MultiplierY="nan" MultiplierZ="-0"/>'
            '<ChangeHitEffectScale Player="Enemy" Scale="-2.5"/>')
        response=e.block('<ChangeAdditionalDamageValue Value="7.5" Frames="?Variable[EffectStep]+2"/>'
            '<SetVariable Name="Seen" Value="?Variable[EffectStep]+1"/><ClearMods Name="NestedAnchor"/>','<ModExpires Name="A"/>','<GreaterEqual Value1="?Variable[EffectStep]" Value2="0"/>')
        inner=e.block('<ChangeAdditionalDamageValue Player="Enemy" Value="nan(123456789abcde)"/>'
            '<SetCooldown Button="Ranged" Frames="2"/>','<ModExpires Name="NestedAnchor" Namespace="Nested"/>')
        blocks=[primary,response,inner,e.block('', '<ModExpires Name="Never"/>',owner=1),e.block('<ModFlag Name="Remote" Namespace="NS" Frames="1"/>',owner=1,identity=2,mask=0)]
        want=o.build_fight(blocks);got=p.begin_fight(blocks,o.names)
        for row in want:row.pop('clear_name',None);row.pop('clear_namespace',None)
        if want!=got:raise RuntimeError(f'Value payload {index}: {want}/{got}')
        source_calls=0
        for j in range(8):
            actors,f=m.fields(j)
            for actor,extra in enumerate(f['queries']['extras']):extra['attributes']=[(key,13+actor) for key in o.names]
            f['starts']=[['OwnerPerk',7]];f['account']=[['OwnerPerk',9]]
            o.setup_fight(blocks,actors,f,'Earlier');p.setup_fight(blocks,actors,f,'Earlier')
            fight=int(j!=0);o.setup_usage(f,1,1,123,fight);p.setup_usage(f,1,1,123,fight);p.set_fight(fight)
            rows,views,listeners=v.v.v.state_fields(j);o.setup_cooldown(rows,views,listeners);p.setup_cooldown(rows,views,listeners,[name for name,value in o.button_map() if value==0])
            damage=[0x7fc12345,0x80000000]
            o.setup_damage(damage);p.setup_damage(damage)
            o.setup_scale([0x80000000,0x7fc12345]);p.setup_scale([0x80000000,0x7fc12345])
            impulse=[[c.bits(j+.125),0x7fc12345,0x80000000],[0xff800000,c.bits(-j-.75),0xffffffff]]
            o.setup_impulse(impulse);p.setup_impulse(impulse)
            def check(op,indices=(),state_index=0):
                nonlocal source_calls
                old=o.state;o.state=o.states[state_index];p.state=p.perk_states[state_index].active;p.state_arm=p.ps_arm[state_index]+12
                oh=o.trace_damage();ph=p.trace_damage();orh=o.trace_program_runs();prh=p.trace_program_runs();calls=[];peak=[0];notifications=[]
                before_cooldown=o.cooldown_snapshot();before_impulse=o.impulse_snapshot();before_scale=o.scale_snapshot()
                def observe(uc,pc,size,context):
                    nonlocal source_calls
                    if pc==0x4a202560:
                        notifications.append(uc.reg_read(UC_ARM_REG_R1))
                    else:calls.append(pc)
                    if pc==0x4a6fce8c and o.read32(uc.reg_read(UC_ARM_REG_R1)+12)==o.actions[0]:source_calls+=1
                ch=[o.uc.hook_add(UC_HOOK_CODE,observe,begin=pc,end=pc) for pc in (0x4a6fce8c,0x4a6fd408,0x4a202560)]
                def depth(uc,access,address,size,value,context):peak[0]=max(peak[0],value)
                dh=p.arm.uc.hook_add(UC_HOOK_MEM_WRITE,depth,begin=p.fight_arm+72,end=p.fight_arm+75)
                try:
                    expected=o.execute(op,indices,j%2,(j//2)%2);actual=p.execute(op,indices,j%2,(j//2)%2)
                except Exception as error:raise RuntimeError(f'Value case={index} j={j} op={op} node={ET.tostring(node)} pc={o.uc.reg_read(UC_ARM_REG_PC):x}') from error
                finally:
                    for h in [oh,orh]+ch:o.uc.hook_del(h)
                    for h in (ph,prh,dh):p.arm.uc.hook_del(h)
                result=o.damage_snapshot();nc=p.damage_snapshot();ac=p.damage_snapshot(True);random=o.read32(o.random_address());usage=o.usage_snapshot()
                if expected!=actual or result!=nc or nc!=ac or o.damage_writes!=p.damage_writes or o.program_runs!=p.program_runs or o.query_trace!=p.query_trace or o.delivery_trace!=p.delivery_trace or random!=p.random.value or usage!=p.usage_snapshot(False) or usage!=p.usage_snapshot(True) or o.cooldown_snapshot()!=p.cooldown_snapshot() or p.cooldown_snapshot()!=p.cooldown_snapshot(True):
                    raise RuntimeError(f'Value #{index}/{j}/{op}\nstate {expected}\n{actual}\ndamage {result}/{nc}/{ac}\nwrites {o.damage_writes}/{p.damage_writes}\nqueries {o.query_trace}/{p.query_trace}\nruns {o.program_runs}/{p.program_runs}\ndelivery {o.delivery_trace}/{p.delivery_trace}')
                if o.impulse_snapshot()!=p.impulse_snapshot() or p.impulse_snapshot()!=p.impulse_snapshot(True):raise RuntimeError('ChangeImpulse composition differs')
                if o.scale_snapshot()!=p.scale_snapshot() or p.scale_snapshot()!=p.scale_snapshot(True):raise RuntimeError('ChangeHitEffectScale composition differs')
                if indices==[0] and (o.delivery_trace or notifications or before_cooldown!=o.cooldown_snapshot() or before_impulse!=o.impulse_snapshot() or before_scale!=o.scale_snapshot()):
                    raise RuntimeError('Standalone Value delivered/notified/changed unrelated model fields')
                counts['phases']+=1;counts['query_boundaries']+=len(o.query_trace);counts['program_runs']+=len(o.program_runs);counts['body_calls']+=calls.count(0x4a6fce8c);counts['start_calls']+=calls.count(0x4a6fd408);counts['ordered_writes']+=len(o.damage_writes);counts['deliveries']+=len(o.delivery_trace)
                counts['nested_phases']+=int(peak[0]>1);counts['peak_delivery_depth']=max(counts['peak_delivery_depth'],peak[0]);counts['no_fight_phases']+=int(not p.runtime.fight_present)
                digest.update(json.dumps([index,j,op,state_index,actual,result,random,usage,o.query_trace,o.program_runs,o.damage_writes,o.delivery_trace,o.cooldown_snapshot(),o.impulse_snapshot(),o.scale_snapshot()]).encode());o.state=old
            check('apply',[0]);check('apply',[14],2);check('apply',[0,1,2,3,4,6,7,8]);check('tick');check('tick');check('tick');check('apply',[5]);check('tick')
            o.update_variable('EffectStep',c.bits(2));p.variable('EffectStep',c.bits(2))
            check('apply',[0,0,1]);check('apply',[3,4,5]);check('tick')
            o.put(0x4a902364,0);p.set_fight(0)
            check('apply',[0,1]);check('apply',[3,5]);check('tick')
        if source_calls!=40:raise RuntimeError(f'Primary ChangeAdditionalDamageValue body calls: {source_calls}')
        counts['primary_body_calls']+=source_calls
        if index<len(corpus):counts['source_body_calls']+=source_calls
        counts['cases']+=1
        for trigger in o.triggers:o.call(0x4a6f8e18,trigger);counts['destructors']+=1
        if index%10==0:print(f'ChangeAdditionalDamageValue {index+1}/{len(corpus)+len(directed)}',flush=True)
    statistics_cases(o,p,counts,digest)
    timer_cases(o,p,counts,digest)
    if not counts['nested_phases'] or not counts['timer_nested_phases'] or counts['start_calls']:raise RuntimeError('Missing nested path or unexpected PerkStart use')
    if args.smoke:print('PASS ChangeAdditionalDamageValue smoke',counts,digest.hexdigest(),flush=True);return
    sanitizer=temp_path('test-perk-additionaldamage-sanitize')
    subprocess.run(p.flags+['-O1','-g','-fsanitize=address,undefined','-fno-omit-frame-pointer']+p.modules+[str(ROOT/'engine/tests/test_perk_additionaldamage.c'),'-lm','-o',str(sanitizer)],check=True);subprocess.run([str(sanitizer)],check=True)
    files={'tools/verify-perk-additionaldamage.py','tools/sf2_additionaldamage_oracle.py','engine/tests/test_perk_additionaldamage.c','engine/Makefile','tools/check-engine.py','tools/audit-engine-checkpoint.py'}
    files.update('tools/verify-perk-'+name+'.py' for name in ('hiteffectscale','changeimpulse','setcooldown','setvariable','modvariable','setmodframes','expiration','modifiers','conditions'))
    files.update(str(Path(x).relative_to(ROOT)) for x in p.modules);files.update(str(x.relative_to(ROOT)) for x in (ROOT/'engine/include/sf2').glob('*.h'))
    files.update(Path(mod.__file__).relative_to(ROOT).as_posix() for mod in list(sys.modules.values()) if getattr(mod,'__file__',None) and Path(mod.__file__).parent==ROOT/'tools')
    for path,h in hashes.items():
        if sha256(path.read_bytes())!=h:raise RuntimeError('Original resource changed')
    report=dict(status='passed',**counts,result_sha256=digest.hexdigest(),arm_float_abi='hardfp' if args.hard_float else 'softfp',armv6k_elf_sha256=sha256(p.arm_path.read_bytes()),native_sanitizers='ASan + UBSan passed',
        source_hashes={x.relative_to(ROOT).as_posix():h for x,h in hashes.items()},implementation_sha256={x:sha256((ROOT/x).read_bytes()) for x in sorted(files)},
        original_execution=['real Perk factory 6e49d8/parser 6e7ae0 and actual pugixml Value getter 2382dc/strtod 7ae6f8 with gethexnan 7ba028 and binary64-to-binary32 narrowing',
            'full 6ff11c/6fce8c dispatch, actual 497864 raw target Value setter and owner.isPlayer-gated unique source statistic vector; independent base Frames; retained 700c34/497870 reset to zero',
            'real Events/Conditions/queued Actions, ChangeImpulse, SetVariable/ModVariable, SetCooldown with actual Fight indicator listeners, timer/undo/clear, nested expiration/retirement and Trigger destructors'],
        fixtures=['already indexed Fight registrations, explicit current model/indicator fields and real registered Fight listeners; no complete constructors',
            'stable capacity 128 active/name vectors and monotonic record pool; directed synthetic composition, not full source Trigger activation',
            'source Actions are preserved whole after real cache/Set substitution; synthetic follow-ups do not activate full source Triggers',
            'normal retained records are registered, reset to zero and delivered by real expiration'],
        limitations=['11 remaining Action kinds, full rating/destructors, constructors, forced caller and other observers remain',
            'raw additional damage model field only; later damage consumption is not activated; unsafe null target refused in C',
            'full ModelObject/combat/GUI integration absent; GUI unchanged, stage 2 and full game incomplete'])
    suffix='-hardfp' if args.hard_float else '';(ROOT/'build/recovery'/('perk-additionaldamage'+suffix+'-validation.json')).write_text(json.dumps(report,indent=2)+'\n');print('PASS ChangeAdditionalDamageValue',counts,digest.hexdigest(),flush=True)
if __name__=='__main__':main()
