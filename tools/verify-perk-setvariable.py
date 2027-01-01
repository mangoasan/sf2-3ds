#!/usr/bin/env python3
"""Real SetVariable payload, ordered clamp/map writes and nested expiration."""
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
from unicorn.arm_const import UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_PC, UC_ARM_REG_LR
from sf2_recovery import ROOT, INPUT, sha256, temp_path
from sf2_setvariable_oracle import OriginalSetVariable

spec=importlib.util.spec_from_file_location('setvariable_base',ROOT/'tools/verify-perk-modvariable.py')
v=importlib.util.module_from_spec(spec);spec.loader.exec_module(v)
s=v.s;e=v.e;m=v.m;c=v.c;U=v.U;Text=v.Text

class Portable(v.Portable):
    def trace_variable_writes(self):
        self.variable_writes=[];a=self.arm
        def write(uc,access,address,size,value,context):
            for actor,base in enumerate(self.variable_arrays_arm):
                offset=address-base
                if 0<=offset<64*12 and offset%12==8:
                    p=address-8;n=a.read32(p+4)
                    key=bytes(a.uc.mem_read(a.read32(p),n)).decode() if n else ''
                    self.variable_writes.append([actor,key,value]);return
        return a.uc.hook_add(UC_HOOK_MEM_WRITE,write,begin=min(self.variable_arrays_arm),end=max(self.variable_arrays_arm)+64*12-1)
    def trace_program_runs(self):
        self.program_runs=[];programs={};a=self.arm
        for index,(data,p) in enumerate(zip(self.data,self.data_arm)):
            if data.payload.frames.length:programs[p+176]=[index,'Frames']
            if data.payload.kind in (17,18):
                base=a.read32(p+188)
                for i in range(data.payload.attribute_count):
                    programs[base+20*i+8]=[index,('Value','MinValue','MaxValue')[i]]
        def observe(uc,address,size,context):
            role=programs.get(uc.reg_read(UC_ARM_REG_R0))
            if role is not None:self.program_runs.append(role)
        return a.uc.hook_add(UC_HOOK_CODE,observe,begin=a.symbols['sf2_perk_string_run'],end=a.symbols['sf2_perk_string_run'])

def parser_case(original,portable,node,counts):
    trigger=ET.Element('Trigger');ET.SubElement(trigger,'Actions').append(node)
    blocks=[(trigger,0,1,1,0)]
    want=original.build_fight(blocks);got=portable.begin_fight(blocks,original.names)
    if want!=got:raise RuntimeError(f'SetVariable parser-only {ET.tostring(node)}: {want}/{got}')
    if 0x25c not in original.allocations:raise RuntimeError('Real SetVariable allocation missing')
    original.call(0x4a6f8e18,original.trigger)
    counts['parser_only_cases']+=1;counts['destructors']+=1

def directed_cases():
    nodes=[ET.fromstring(text) for text in [
        '<SetVariable Name="EffectStep" Value="?Variable[EffectStep]+1" MinValue="?Variable[EffectStep]+2" MaxValue="?Variable[EffectStep]+3" Frames="?Variable[EffectStep]+1" Namespace="NS"/>',
        '<SetVariable Name="New" Value="?Variable[EffectStep]+0.125" Player="Enemy" Frames="2" Namespace="NS"/>',
        '<SetVariable Name="Enemy" Value="?Variable[Enemy]+1" MinValue="?Variable[Enemy]+0.5" MaxValue="?Variable[Enemy]+2" Player="Enemy" Frames="1"/>',
        '<SetVariable Name="" Value="0.125" MinValue="0" MaxValue="1" Frames="1" Namespace="NS"/>',
        '<SetVariable Value="-0.25" Frames="1"/>',
        '<SetVariable Name="Case" Value="?PlayerAttribute[Me].DamageFactor" Player="Enemy" MinValue="?PlayerAttribute[Enemy].CriticalDamage" Frames="1"/>',
        '<SetVariable Name="case" Value="?PlayerAttribute[Enemy].CriticalDamage" MaxValue="?PlayerAttribute[Me].DamageFactor" Frames="1"/>',
        '<SetVariable Name="RNG" Value="?UniformFloatRandom[]" MinValue="?UniformFloatRandom[]" MaxValue="?UniformFloatRandom[]" Frames="?UniformFloatRandom[]*4+1"/>',
        '<SetVariable Name="RNG" Value="?UniformFloatRandom[]" MaxValue="?UniformFloatRandom[]"/>',
        '<SetVariable Name="RNG" Value="?UniformFloatRandom[]" MinValue="?UniformFloatRandom[]"/>',
        '<SetVariable Name="RNG" Value="?UniformFloatRandom[]" MinValue="?UniformFloatRandom[]+5" MaxValue="?UniformFloatRandom[]-5"/>',
        '<SetVariable Name="Same" Value="?Variable[EffectStep]" MinValue="?Variable[EffectStep]" MaxValue="?Variable[EffectStep]" Frames="?Variable[EffectStep]"/>',
        '<SetVariable Name="Spaces " Value="1" Min="999" Max="-999"/>',
    ]]
    # Full expression/interpreter/float path; unordered comparisons and signed
    # zero are observed through the actual map write, never precomputed.
    triples=[('2',None,None),('2','3',None),('2',None,'1'),('2','3','1'),('2','1','3'),
             ('nan','1','3'),('2','nan','3'),('2','1','nan'),('nan','nan','nan'),
             ('inf',None,'3'),('-inf','1',None),('inf','-inf','inf'),
             ('0','-0','0'),('-0','0','-0'),('(-0)','0','-0'),('0','-inf','inf'),
             ('1e+06','1','2000000'),('1e-45','0','1'),('16777217','16777216','16777218'),
             ('(-1/3)','-1','0'),('1e39','0','inf'),('-1e39','-inf','0')]
    for value,minimum,maximum in triples:
        node=ET.Element('SetVariable',Name='New',Value=value,Frames='1',Namespace='NS')
        if minimum is not None:node.set('MinValue',minimum)
        if maximum is not None:node.set('MaxValue',maximum)
        nodes.append(node)
    return nodes

def main():
    ap=argparse.ArgumentParser();ap.add_argument('--hard-float',action='store_true');ap.add_argument('--smoke',action='store_true');args=ap.parse_args()
    original=OriginalSetVariable();portable=Portable(args.hard_float);digest=hashlib.sha256()
    paths=[INPUT/'ShadowFight2.elf',INPUT/'unpacked/files/assets/perks.xml',INPUT/'unpacked/files/assets/internalSettings.xml']
    hashes={p:sha256(p.read_bytes()) for p in paths}
    # prepare() resets the arena before loading the source cache. Primitive
    # RPN/strtod runs can initialize lazy globals pointing into that arena;
    # isolate them instead of carrying overwritten lazy state into the loader.
    float_cases=v.primitives(OriginalSetVariable(),portable,digest)
    corpus=[]
    if not args.smoke:
        original.prepare(paths[1].read_bytes());original.load_cache()
        corpus=[n for ts in original.loaded_triggers.values() for t in ts for n in s.element(t).findall('Actions/SetVariable')]
        if len(corpus)!=121:raise RuntimeError('Unexpected source SetVariable corpus')
    directed=directed_cases()
    counts=dict(source_action_records=len(corpus),directed_cases=len(directed),cases=0,phases=0,query_boundaries=0,
        ordered_writes=0,body_calls=0,source_body_calls=0,start_calls=0,deliveries=0,destructors=0,parser_only_cases=0,
        float_cases=float_cases,no_fight_phases=0,program_runs=0,nested_phases=0,peak_delivery_depth=0)
    # All 27 absent/present-empty/present-nonempty combinations. No unsafe
    # empty numeric fallback is run or counted as a runtime PASS.
    for values in itertools.product((None,'','2'),repeat=3):
        node=ET.Element('SetVariable',Name='',Frames='',Player='Both')
        for key,value in zip(('Value','MinValue','MaxValue'),values):
            if value is not None:node.set(key,value)
        parser_case(original,portable,node,counts)
    parser_case(original,portable,ET.fromstring('<SetVariable Value="1" Min="7" Max="8"/>'),counts)
    for index,n in enumerate(corpus+directed):
        name=n.get('Name','');key=name or 'EffectStep';space=n.get('Namespace','')
        # The source action remains intact. Synthetic follow-up Actions read
        # the live map and all base Frames queue before any Value body runs.
        primary=ET.Element('Trigger');actions=ET.SubElement(primary,'Actions');actions.append(n)
        ET.SubElement(actions,'ModVariable',Name=name,Namespace=space,Value=f'?Variable[{key}]+3',Frames='?Variable[EffectStep]+1')
        ET.SubElement(actions,'ModAttributes',Name=name,Namespace=space,DamageFactor='?Variable[EffectStep]+2',Frames='2')
        ET.SubElement(actions,'ModFlag',Name=name,Namespace=space,Frames='?Variable[EffectStep]+1')
        ET.SubElement(actions,'ClearMods',Name=name,Namespace=space)
        ET.SubElement(actions,'ModFlag',Name='__NestedAnchor',Namespace='Nested')
        response=e.block(f'<SetVariable Name="ExpiredResult" Value="?Variable[{key}]+7" MinValue="?Variable[EffectStep]" MaxValue="?Variable[EffectStep]+99"/><ModVariable Name="__ResponseValue" Value="?Variable[ExpiredResult]+1"/><ModFlag Name="__Response"/><ClearMods Name="__NestedAnchor"/>',
                         '<ModExpires Name="'+name+'"/>','<GreaterEqual Value1="?Variable[EffectStep]" Value2="0"/>')
        # A failed Event changes the shared parent owner; a different private
        # Perk uses the same statistical ID without sharing the parent object.
        blocks=[(primary,0,1,1,0),response,e.block('', '<ModExpires Name="__Never"/>',owner=1,identity=1),
                e.block('<ModVariable Name="__Remote" Namespace="NS" Value="11" Frames="1"/>',owner=1,identity=2,mask=0)]
        want=original.build_fight(blocks);got=portable.begin_fight(blocks,original.names)
        for row in want:row.pop('clear_name',None);row.pop('clear_namespace',None)
        if want!=got:raise RuntimeError(f'SetVariable payload {index}: {want}/{got}')
        source_calls=0
        for j in range(8):
            actors,f=m.fields(j)
            for actor,extra in enumerate(f['queries']['extras']):
                values=dict(extra['variables']);values.update({'Enemy':c.bits(.25+actor),'__Seen':c.bits(2),'ExpiredResult':c.bits(5)})
                # Existing and absent target keys; every source expression's
                # other variables stay in the common live fixture.
                if j%2==0:values[name]=c.bits(19+actor)
                elif name not in ('EffectStep',):values.pop(name,None)
                extra['variables']=list(values.items())
                extra['attributes']=[(k,13+actor) for k in original.names]
            # Hit.BaseDamage's typed inputs are CURRENT getter fields, not
            # query answers. This fixture just replaced both real attribute
            # tables above; refresh their decoded Block/Critical snapshots.
            # Following synthetic Attributes write DamageFactor only, so
            # these two getters remain unchanged throughout this scenario.
            hit=f['queries']['context']['hit']
            hit['block_attribute']=dict(f['queries']['extras'][hit['player']]['attributes'])['BlockDamageFactor']
            hit['critical_attribute']=dict(f['queries']['extras'][hit['enemy']]['attributes'])['CriticalDamage']
            f['starts']=[['OwnerPerk',7]];f['account']=[['OwnerPerk',9]]
            original.setup_fight(blocks,actors,f,'Earlier');portable.setup_fight(blocks,actors,f,'Earlier')
            fight=0 if j==0 else 1
            original.setup_usage(f,1,1,123,fight);portable.setup_usage(f,1,1,123,fight)
            portable.set_fight(fight)
            def check(op,indices=(),state_index=0):
                nonlocal source_calls
                old=original.state;original.state=original.states[state_index]
                portable.state=portable.perk_states[state_index].active;portable.state_arm=portable.ps_arm[state_index]+12
                oh=original.trace_variable_writes();ph=portable.trace_variable_writes();calls=[]
                orh=original.trace_program_runs();prh=portable.trace_program_runs();peak=[0]
                def depth(uc,access,address,size,value,context):
                    peak[0]=max(peak[0],value)
                dh=portable.arm.uc.hook_add(UC_HOOK_MEM_WRITE,depth,begin=portable.fight_arm+72,end=portable.fight_arm+75)
                def observe(uc,address,size,context):
                    nonlocal source_calls
                    calls.append(address)
                    if address==0x4a6fde80 and original.read32(uc.reg_read(UC_ARM_REG_R1)+12)==original.actions[0]:source_calls+=1
                hooks=[original.uc.hook_add(UC_HOOK_CODE,observe,begin=a,end=a) for a in (0x4a6fde80,0x4a6fd408)]
                try:
                    expected=original.execute(op,indices,j%2,(j//2)%2);actual=portable.execute(op,indices,j%2,(j//2)%2)
                except Exception as error:
                    raise RuntimeError(f'case={index}, state={j}, op={op}, indices={indices}, heap={original.heap:x}, pc={original.uc.reg_read(UC_ARM_REG_PC):x}, lr={original.uc.reg_read(UC_ARM_REG_LR):x}, runs={original.program_runs}, queries={original.query_trace}, deliveries={original.delivery_trace}') from error
                finally:
                    for h in oh:original.uc.hook_del(h)
                    portable.arm.uc.hook_del(ph)
                    original.uc.hook_del(orh);portable.arm.uc.hook_del(prh);portable.arm.uc.hook_del(dh)
                    for h in hooks:original.uc.hook_del(h)
                random=original.read32(original.random_address());usage=original.usage_snapshot()
                if original.program_runs!=portable.program_runs:raise RuntimeError(f'Expression run order differs {original.program_runs}/{portable.program_runs}')
                counts['program_runs']+=len(original.program_runs)
                counts['nested_phases']+=int(peak[0]>1);counts['peak_delivery_depth']=max(counts['peak_delivery_depth'],peak[0])
                if expected!=actual or random!=portable.random.value or original.query_trace!=portable.query_trace or original.delivery_trace!=portable.delivery_trace or original.variable_writes!=portable.variable_writes or usage!=portable.usage_snapshot(False) or usage!=portable.usage_snapshot(True):
                    raise RuntimeError(f'SetVariable #{index}/{j}/{op}: {ET.tostring(n)}\nstate {expected}\n{actual}\nqueries {original.query_trace}/{portable.query_trace}\nwrites {original.variable_writes}/{portable.variable_writes}\ndelivery {original.delivery_trace}/{portable.delivery_trace}\nusage {usage}/{portable.usage_snapshot(False)}')
                counts['phases']+=1;counts['query_boundaries']+=len(original.query_trace);counts['ordered_writes']+=len(original.variable_writes);counts['deliveries']+=len(original.delivery_trace)
                counts['body_calls']+=calls.count(0x4a6fde80);counts['start_calls']+=calls.count(0x4a6fd408)
                if not portable.runtime.fight_present:counts['no_fight_phases']+=1
                digest.update(json.dumps([index,j,op,state_index,actual,random,usage,original.query_trace,original.variable_writes,original.delivery_trace,original.program_runs]).encode())
                original.state=old
            check('apply',[10],2);check('apply',[5]);check('apply',[0,1,2,3]);check('tick');check('tick');check('tick')
            original.update_variable('EffectStep',c.bits(2));portable.variable('EffectStep',c.bits(2))
            check('apply',[0,0,1]);check('apply',[4]);check('tick')
            # The parent table remains current through a later Fight=NULL.
            original.put(0x4a902364,0);portable.set_fight(0)
            check('apply',[0,1]);check('apply',[4]);check('tick')
        if source_calls!=32:raise RuntimeError(f'Source SetVariable body executions differ: {source_calls}')
        counts['source_body_calls']+=source_calls
        for trigger in original.triggers:original.call(0x4a6f8e18,trigger);counts['destructors']+=1
        counts['cases']+=1
        if index%10==0:print(f'SetVariable {index+1}/{len(corpus)+len(directed)}',flush=True)
    if not counts['nested_phases']:raise RuntimeError('No real nested expiration exercised')
    if counts['start_calls']:raise RuntimeError('SetVariable unexpectedly consumed PerkStart')
    if args.smoke:print('PASS SetVariable smoke',counts,digest.hexdigest(),flush=True);return
    sanitizer=temp_path('test-perk-setvariable-sanitize')
    subprocess.run(portable.flags+['-O1','-g','-fno-fast-math','-ffp-contract=off','-fsanitize=address,undefined','-fno-omit-frame-pointer']+portable.modules+[str(ROOT/'engine/tests/test_perk_setvariable.c'),'-lm','-o',str(sanitizer)],check=True)
    subprocess.run([str(sanitizer)],check=True)
    files={'tools/verify-perk-setvariable.py','tools/sf2_setvariable_oracle.py','engine/tests/test_perk_setvariable.c','engine/Makefile','tools/check-engine.py','tools/audit-engine-checkpoint.py'}
    # importlib-created modules are not registered in sys.modules; include
    # their executable verification/bridge dependencies explicitly.
    files.update('tools/verify-perk-'+name+'.py' for name in ('modvariable','setmodframes','expiration','modifiers','conditions'))
    files.update(str(Path(p).relative_to(ROOT)) for p in portable.modules)
    files.update(str(p.relative_to(ROOT)) for p in (ROOT/'engine/include/sf2').glob('*.h'))
    files.update(Path(mod.__file__).relative_to(ROOT).as_posix() for mod in list(sys.modules.values()) if getattr(mod,'__file__',None) and Path(mod.__file__).parent==ROOT/'tools')
    for p,h in hashes.items():
        if sha256(p.read_bytes())!=h:raise RuntimeError('Original resource changed')
    report=dict(status='passed',**counts,result_sha256=digest.hexdigest(),arm_float_abi='hardfp' if args.hard_float else 'softfp',armv6k_elf_sha256=sha256(portable.arm_path.read_bytes()),native_sanitizers='ASan + UBSan passed',
        source_hashes={p.relative_to(ROOT).as_posix():h for p,h in hashes.items()},implementation_sha256={p:sha256((ROOT/p).read_bytes()) for p in sorted(files)},
        original_execution=['real Perk Actions factory 6e49d8/parser 6e7b34, embedded Value/MinValue/MaxValue interpreters, full 6fde80 and real float prefix/RPN 6fb678',
            'real target getter and std::map<string,float> lookup/insert/rebalance; ordered writes observed in original and ARM11',
            'real live Variable/attribute/RNG queries; all base Frames before bodies, nonretained SetVariable, retained ModVariable/Attributes undo, timer, Events/Conditions/queued ModExpires and retirement, Trigger destructors'],
        fixtures=['already indexed Fight registrations, empty observer list, current actor/account/result fields; no full constructors',
            'active/name vectors have explicit spare capacity 128 matching C storage; original sweep iterator invalidation on reallocation is not a safe runtime case',
            'source SetVariable isolated with synthetic following Actions/response Trigger; no full source Trigger activation',
            'allocator does not reclaim/reuse memory; borrowed C keys/programs/records/variable maps'],
        limitations=['15 remaining Action kinds, full rating/destructors, registration constructors, forced caller and nonempty observers remain',
            'unsafe empty/invalid numeric fallback refused; 27 Value/MinValue/MaxValue presence combinations and ignored Min/Max aliases are parser-only, not runtime PASS',
            'arithmetic NaN payload/sign not guaranteed; GUI lab unchanged; stage 2 and full game incomplete'])
    suffix='-hardfp' if args.hard_float else '';(ROOT/'build/recovery'/('perk-setvariable'+suffix+'-validation.json')).write_text(json.dumps(report,indent=2)+'\n')
    print('PASS SetVariable',counts,digest.hexdigest(),flush=True)
if __name__=='__main__':main()
