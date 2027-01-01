#!/usr/bin/env python3
"""Real ModVariable payload/map writes/expiration vs native C and ARM11."""
import argparse
import ctypes as C
import hashlib
import importlib.util
import json
import random
import struct
import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path
from unicorn import UC_HOOK_CODE, UC_HOOK_MEM_WRITE
from unicorn.arm_const import UC_ARM_REG_R1
from sf2_recovery import ROOT, INPUT, sha256, temp_path
from sf2_modvariable_oracle import OriginalModVariable

spec=importlib.util.spec_from_file_location('variable_frames',ROOT/'tools/verify-perk-setmodframes.py')
s=importlib.util.module_from_spec(spec);spec.loader.exec_module(s)
e=s.e;m=e.m;c=m.c;U=m.U;Text=m.Text
class Variables(C.Structure):
    _fields_=[('values',C.c_void_p),('count',C.c_size_t),('capacity',C.c_size_t)]

class Portable(s.Portable):
    def __init__(self,hard):
        super().__init__(hard)
        self.keep=[];self.cursor=0x10400000
        self.native.sf2_perk_action_float.argtypes=[Text,C.c_void_p,C.c_size_t,C.c_void_p]
    def setup_fight(self,blocks,actors,fields,initial=None):
        super().setup_fight(blocks,actors,fields,initial)
        maps=self.hold((Variables*2)());words=[];self.variable_arrays=[];self.variable_arrays_arm=[]
        for i,extra in enumerate(fields['queries']['extras']):
            rows=self.hold((m.bind.c.Named*64)());rw=[]
            for j,(name,value) in enumerate(extra['variables']):
                t,w=self.text(name);rows[j]=m.bind.c.Named(m.bind.h.Text(t.data,t.length),value);rw+=w+[value]
            rp=self.words(rw+[0]*(3*(64-len(extra['variables']))))
            maps[i]=Variables(C.addressof(rows),len(extra['variables']),64);words += [rp,maps[i].count,64]
            self.variable_arrays.append(rows);self.variable_arrays_arm.append(rp)
        self.variables=maps;self.variables_arm=self.words(words)
        self.runtime.variables=C.addressof(maps);self.arm.uc.mem_write(self.runtime_arm+48,struct.pack('<I',self.variables_arm))
    def set_fight(self,present):
        self.runtime.fight_present=present;self.arm.uc.mem_write(self.runtime_arm+36,struct.pack('<I',present))
        ctx=C.cast(self.handlers.base,C.POINTER(m.bind.c.Context)).contents;ctx.queries.fight_present=present
        cp=self.arm.read32(self.hp);self.arm.uc.mem_write(cp+36,struct.pack('<I',present))
    def variable(self,name,value):
        for i in range(2):
            for j in range(self.variables[i].count):
                t=self.variable_arrays[i][j].name
                if C.string_at(t.data,t.length).decode()==name:self.variable_arrays[i][j].bits=value
            a=self.arm;p=self.variable_arrays_arm[i]
            for j in range(a.read32(self.variables_arm+12*i+4)):
                if bytes(a.uc.mem_read(a.read32(p+12*j),a.read32(p+12*j+4))).decode()==name:a.uc.mem_write(p+12*j+8,struct.pack('<I',value))
    def variable_snapshot(self,arm):
        maps=[];a=self.arm
        for i in range(2):
            values=[]
            for j in range(a.read32(self.variables_arm+12*i+4) if arm else self.variables[i].count):
                if arm:
                    p=self.variable_arrays_arm[i]+12*j
                    key=bytes(a.uc.mem_read(a.read32(p),a.read32(p+4))).decode() if a.read32(p+4) else ''
                    value=a.read32(p+8)
                else:
                    row=self.variable_arrays[i][j];key=C.string_at(row.name.data,row.name.length).decode() if row.name.length else '';value=row.bits
                values.append([key,value])
            maps.append(sorted(values))
        return maps
    def snapshot_fight(self,arm):
        return super().snapshot_fight(arm)+[self.variable_snapshot(arm)]
    def trace_variable_writes(self):
        self.variable_writes=[];a=self.arm
        def write(uc,access,address,size,value,context):
            # These map-value slots are written only by ModVariable while
            # execute runs; setup and explicit fixture mutations are outside
            # the hook. This also observes an inlined body in optimized ARM.
            for i,base in enumerate(self.variable_arrays_arm):
                offset=address-base
                if 0<=offset<64*12 and offset%12==8:
                    p=address-8;n=a.read32(p+4)
                    key=bytes(a.uc.mem_read(a.read32(p),n)).decode() if n else ''
                    self.variable_writes.append([i,key,value]);return
        return a.uc.hook_add(UC_HOOK_MEM_WRITE,write,begin=min(self.variable_arrays_arm),end=max(self.variable_arrays_arm)+64*12-1)

def primitives(original,p,digest):
    texts=['0','-0','1','-1.25','.5','1e+06','1e-45','3.4028235e38','1e39','-1e39','nan','inf','-inf',
           '1+2','  +17suffix','(0.75)','(-0.75)','(1/3)','(-1/3)','(16777217)',
           '16777217.000000001','(1.0000000596046448)','(0)','(-0)']
    # Sums that almost vanish: the letter e is stepped over (stray_exponent of perk_modifier.c).
    draw=random.Random(7);strays=[]
    for i in range(200):
        a=draw.choice([str(draw.randint(1,9)),f'{draw.randint(1,9)}.{draw.randint(1,99999)}']);b=f'{a}e-{draw.randint(5,20):02d}';z=draw.choice(['0','0.0000000','0.0'])
        strays.append([f'(-{b})',f'{z}+{b}',f'{z}-{b}',f'{z}+(-{b})'][i%4])
    texts+=strays
    scratch=C.create_string_buffer(65536)
    for text in texts:
        original.string(0x10056000,text);want=original.call(0x4a6fb678,0x10056000)
        t,w=p.text(text);out=U(999);op=p.words([999])
        status=p.native.sf2_perk_action_float(t,C.byref(scratch),len(scratch),C.byref(out))
        other=p.arm.call(p.arm.symbols['sf2_perk_action_float'],*w,0x106d0000,65536,op)
        def equal(x,y):return x==y or (x&0x7fffffff)>0x7f800000 and (y&0x7fffffff)>0x7f800000
        if status or other or not equal(want,out.value) or not equal(want,p.arm.read32(op)):
            raise RuntimeError(f'ModVariable float {text!r}: {status}/{other}/{want:x}/{out.value:x}/{p.arm.read32(op):x}')
        if text not in strays:digest.update(json.dumps([text,want]).encode())       # the digest is of the first texts
    return len(texts)

def main():
    ap=argparse.ArgumentParser();ap.add_argument('--hard-float',action='store_true');ap.add_argument('--smoke',action='store_true');args=ap.parse_args()
    original=OriginalModVariable();portable=Portable(args.hard_float);digest=hashlib.sha256()
    paths=[INPUT/'ShadowFight2.elf',INPUT/'unpacked/files/assets/perks.xml',INPUT/'unpacked/files/assets/internalSettings.xml']
    hashes={p:sha256(p.read_bytes()) for p in paths}
    # prepare() resets the arena before loading the source cache. Primitive
    # RPN/strtod runs can initialize lazy globals pointing into that arena;
    # isolate them instead of carrying overwritten lazy state into the loader.
    float_cases=primitives(OriginalModVariable(),portable,digest)
    corpus=[]
    if not args.smoke:
        original.prepare(paths[1].read_bytes());original.load_cache()
        corpus=[n for ts in original.loaded_triggers.values() for t in ts for n in s.element(t).findall('Actions/ModVariable')]
        if len(corpus)!=94:raise RuntimeError('Unexpected source ModVariable corpus')
    directed=[ET.fromstring(x) for x in [
        '<ModVariable Name="EffectStep" Value="?Variable[EffectStep]+1" Frames="?Variable[EffectStep]+1" Namespace="NS"/>',
        '<ModVariable Name="New" Value="?Variable[EffectStep]+0.125" Player="Enemy" Frames="2" Namespace="NS"/>',
        '<ModVariable Name="Enemy" Value="?Variable[Enemy]+1" Player="Enemy" Frames="1"/>',
        '<ModVariable Name="" Value="0.125" Frames="1" Namespace="NS"/>',
        '<ModVariable Value="-0.25" Frames="1"/>',
        '<ModVariable Name="Case" Value="?PlayerAttribute[Me].DamageFactor" Player="Enemy" Frames="1"/>',
        '<ModVariable Name="case" Value="?PlayerAttribute[Enemy].CriticalDamage" Frames="1"/>',
        '<ModVariable Name="RNG" Value="?UniformFloatRandom[]" Frames="?UniformFloatRandom[]*4+1"/>',
        '<ModVariable Name="New" Value="1e+06" Frames="0"/>',
        '<ModVariable Name="New" Value="(-1/3)" Frames="-1"/>',
        '<ModVariable Name="New" Value="1e-45" Frames="1"/>',
        '<ModVariable Name="New" Value="16777217" Frames="1"/>',
        '<ModVariable Name="New" Value="inf" Frames="1"/>',
        '<ModVariable Name="New" Value="nan" Frames="1"/>',
    ]]
    counts=dict(source_action_records=len(corpus),directed_cases=len(directed),cases=0,phases=0,query_boundaries=0,
        ordered_writes=0,body_calls=0,source_body_calls=0,start_calls=0,deliveries=0,destructors=0,parser_only_cases=0,float_cases=float_cases,no_fight_phases=0)
    for text in ('<ModVariable/>','<ModVariable Value="" Name="" Frames="" Player="Both"/>'):
        blocks=[e.block(text,mask=0)];want=original.build_fight(blocks);got=portable.begin_fight(blocks,original.names)
        if want!=got:raise RuntimeError(f'Empty Value payload differs {want}/{got}')
        original.call(0x4a6f8e18,original.trigger);counts['parser_only_cases']+=1;counts['destructors']+=1
    for index,n in enumerate(corpus+directed):
        name=n.get('Name','');key=name or 'EffectStep';space=n.get('Namespace','')
        # The source action remains intact. Synthetic follow-up Actions read
        # the live map and all base Frames queue before any Value body runs.
        primary=ET.Element('Trigger');actions=ET.SubElement(primary,'Actions');actions.append(n)
        ET.SubElement(actions,'ModVariable',Name='__Seen',Value=f'?Variable[{key}]+3',Frames='?Variable[EffectStep]+1')
        ET.SubElement(actions,'ModAttributes',Name='__Attr',DamageFactor='?Variable[EffectStep]+2',Frames='2')
        ET.SubElement(actions,'ModFlag',Name='__Frame',Frames='?Variable[EffectStep]+1')
        ET.SubElement(actions,'ClearMods',Name=name,Namespace=space)
        response=e.block(f'<ModVariable Name="__Expired" Value="?Variable[{key}]+7"/><ModFlag Name="__Response"/>',
                         '<ModExpires Name="'+name+'"/>','<GreaterEqual Value1="?Variable[EffectStep]" Value2="0"/>')
        # A failed Event changes the shared parent owner; a different private
        # Perk uses the same statistical ID without sharing the parent object.
        blocks=[(primary,0,1,1,0),response,e.block('', '<ModExpires Name="__Never"/>',owner=1,identity=1),
                e.block('<ModVariable Name="__Remote" Namespace="NS" Value="11" Frames="1"/>',owner=1,identity=2,mask=0)]
        want=original.build_fight(blocks);got=portable.begin_fight(blocks,original.names)
        for row in want:row.pop('clear_name',None);row.pop('clear_namespace',None)
        if want!=got:raise RuntimeError(f'ModVariable payload {index}: {want}/{got}')
        source_calls=0
        for j in range(8):
            actors,f=m.fields(j)
            for actor,extra in enumerate(f['queries']['extras']):
                values=dict(extra['variables']);values.update({'Enemy':c.bits(.25+actor),'__Seen':c.bits(2),'__Expired':c.bits(5)})
                # Existing and absent target keys; every source expression's
                # other variables stay in the common live fixture.
                if j%2==0:values[name]=c.bits(19+actor)
                elif name not in ('EffectStep',):values.pop(name,None)
                extra['variables']=list(values.items())
                extra['attributes']=[(k,13+actor) for k in original.names]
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
                def observe(uc,address,size,context):
                    nonlocal source_calls
                    calls.append(address)
                    if address==0x4a6fe074 and original.read32(uc.reg_read(UC_ARM_REG_R1)+12)==original.actions[0]:source_calls+=1
                hooks=[original.uc.hook_add(UC_HOOK_CODE,observe,begin=a,end=a) for a in (0x4a6fe074,0x4a6fd408)]
                try:
                    expected=original.execute(op,indices,j%2,(j//2)%2);actual=portable.execute(op,indices,j%2,(j//2)%2)
                except Exception as error:
                    raise RuntimeError(f'case={index}, state={j}, op={op}, indices={indices}, heap={original.heap:x}') from error
                finally:
                    original.uc.hook_del(oh);portable.arm.uc.hook_del(ph)
                    for h in hooks:original.uc.hook_del(h)
                random=original.read32(original.random_address());usage=original.usage_snapshot()
                if expected!=actual or random!=portable.random.value or original.query_trace!=portable.query_trace or original.delivery_trace!=portable.delivery_trace or original.variable_writes!=portable.variable_writes or usage!=portable.usage_snapshot(False) or usage!=portable.usage_snapshot(True):
                    raise RuntimeError(f'ModVariable #{index}/{j}/{op}: {ET.tostring(n)}\nstate {expected}\n{actual}\nqueries {original.query_trace}/{portable.query_trace}\nwrites {original.variable_writes}/{portable.variable_writes}\ndelivery {original.delivery_trace}/{portable.delivery_trace}\nusage {usage}/{portable.usage_snapshot(False)}')
                counts['phases']+=1;counts['query_boundaries']+=len(original.query_trace);counts['ordered_writes']+=len(original.variable_writes);counts['deliveries']+=len(original.delivery_trace)
                counts['body_calls']+=calls.count(0x4a6fe074);counts['start_calls']+=calls.count(0x4a6fd408)
                if not portable.runtime.fight_present:counts['no_fight_phases']+=1
                digest.update(json.dumps([index,j,op,state_index,actual,random,usage,original.query_trace,original.variable_writes,original.delivery_trace]).encode())
                original.state=old
            check('apply',[7],2);check('apply',[0,1,2,3]);check('tick');check('tick');check('tick')
            original.update_variable('EffectStep',c.bits(2));portable.variable('EffectStep',c.bits(2))
            check('apply',[0,0,1]);check('apply',[4]);check('tick')
            # The parent table remains current through a later Fight=NULL.
            original.put(0x4a902364,0);portable.set_fight(0)
            check('apply',[0,1]);check('apply',[4]);check('tick')
        if source_calls!=32:raise RuntimeError(f'Source ModVariable body executions differ: {source_calls}')
        counts['source_body_calls']+=source_calls
        for trigger in original.triggers:original.call(0x4a6f8e18,trigger);counts['destructors']+=1
        counts['cases']+=1
        if index%10==0:print(f'ModVariable {index+1}/{len(corpus)+len(directed)}',flush=True)
    if counts['start_calls']:raise RuntimeError('ModVariable unexpectedly consumed PerkStart')
    if args.smoke:print('PASS ModVariable smoke',counts,digest.hexdigest(),flush=True);return
    sanitizer=temp_path('test-perk-modvariable-sanitize')
    subprocess.run(portable.flags+['-O1','-g','-fno-fast-math','-ffp-contract=off','-fsanitize=address,undefined','-fno-omit-frame-pointer']+portable.modules+[str(ROOT/'engine/tests/test_perk_modvariable.c'),'-lm','-o',str(sanitizer)],check=True)
    subprocess.run([str(sanitizer)],check=True)
    files={'tools/verify-perk-modvariable.py','tools/sf2_modvariable_oracle.py','engine/tests/test_perk_modvariable.c','engine/Makefile','tools/check-engine.py','tools/audit-engine-checkpoint.py'}
    files.update(str(Path(p).relative_to(ROOT)) for p in portable.modules)
    files.update(str(p.relative_to(ROOT)) for p in (ROOT/'engine/include/sf2').glob('*.h'))
    files.update(Path(mod.__file__).relative_to(ROOT).as_posix() for mod in list(sys.modules.values()) if getattr(mod,'__file__',None) and Path(mod.__file__).parent==ROOT/'tools')
    for p,h in hashes.items():
        if sha256(p.read_bytes())!=h:raise RuntimeError('Original resource changed')
    report=dict(status='passed',**counts,result_sha256=digest.hexdigest(),arm_float_abi='hardfp' if args.hard_float else 'softfp',armv6k_elf_sha256=sha256(portable.arm_path.read_bytes()),native_sanitizers='ASan + UBSan passed',
        source_hashes={p.relative_to(ROOT).as_posix():h for p,h in hashes.items()},implementation_sha256={p:sha256((ROOT/p).read_bytes()) for p in sorted(files)},
        original_execution=['real Perk Actions factory 6e49d8/parser 6e7990, embedded Value interpreter, full 6fe074 and real float prefix/RPN 6fb678',
            'real target getter and std::map<string,float> lookup/insert/rebalance; ordered writes observed in original and ARM11',
            'real live Variable/attribute/RNG queries; all base Frames before bodies, real no-Value undo, timer, Events/Conditions/queued ModExpires and retirement, Trigger destructors'],
        fixtures=['already indexed Fight registrations, empty observer list, current actor/account/result fields; no full constructors',
            'active/name vectors have explicit spare capacity 128 matching C storage; original sweep iterator invalidation on reallocation is not a safe runtime case',
            'source ModVariable isolated with synthetic following Actions/response Trigger; no full source Trigger activation',
            'allocator does not reclaim/reuse memory; borrowed C keys/programs/records/variable maps'],
        limitations=['16 remaining Action kinds, full rating/destructors, registration constructors, forced caller and nonempty observers remain',
            'unsafe empty/invalid numeric fallback refused; empty/absent Value parser cases not counted as runtime PASS',
            'arithmetic NaN payload/sign not guaranteed; GUI lab unchanged; stage 2 and full game incomplete'])
    suffix='-hardfp' if args.hard_float else '';(ROOT/'build/recovery'/('perk-modvariable'+suffix+'-validation.json')).write_text(json.dumps(report,indent=2)+'\n')
    print('PASS ModVariable',counts,digest.hexdigest(),flush=True)
if __name__=='__main__':main()
