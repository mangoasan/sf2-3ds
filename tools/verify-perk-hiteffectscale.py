#!/usr/bin/env python3
"""Real ChangeHitEffectScale float payload, target writes/reset and nested delivery."""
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
from unicorn.arm_const import UC_ARM_REG_R1,UC_ARM_REG_R7,UC_ARM_REG_PC
from sf2_recovery import ROOT,INPUT,sha256, temp_path
from sf2_hiteffectscale_oracle import OriginalHitEffectScale

spec=importlib.util.spec_from_file_location('scale_impulse',ROOT/'tools/verify-perk-changeimpulse.py')
v=importlib.util.module_from_spec(spec);spec.loader.exec_module(v)
m=v.m;c=v.c;e=v.e;s=v.s;U=v.U;Text=v.Text
class Portable(v.Portable):
    def setup_scale(self,rows):
        values=self.hold((U*len(rows))(*rows));ptr=self.words(rows)
        self.runtime.hit_effect_scales=C.addressof(values)
        self.arm.uc.mem_write(self.runtime_arm+60,struct.pack('<I',ptr))
        self.scale_rows=values;self.scale_arm=ptr
    def scale_snapshot(self,arm=False):
        return [self.arm.read32(self.scale_arm+4*i) if arm else self.scale_rows[i] for i in range(2)]
    def trace_scale(self):
        self.scale_writes=[]
        def write(uc,access,address,size,value,context):
            offset=address-self.scale_arm
            if size!=4 or offset%4:raise RuntimeError('Unexpected C Scale write width')
            self.scale_writes.append([offset//4,value])
        return self.arm.uc.hook_add(UC_HOOK_MEM_WRITE,write,begin=self.scale_arm,end=self.scale_arm+7)

def parser_case(o,p,node,counts,digest):
    blocks=[e.block(ET.tostring(node,encoding='unicode'))]
    want=o.build_fight(blocks);got=p.begin_fight(blocks,o.names)
    if want!=got:raise RuntimeError(f'Scale parser {ET.tostring(node)}: {want}/{got}')
    if 0x48 not in o.allocations:raise RuntimeError('Real ChangeHitEffectScale allocation missing')
    counts['parser_cases']+=1;counts['parser_float_getters']+=o.scale_parser_getters
    digest.update(json.dumps(['parser',ET.tostring(node,encoding='unicode'),want]).encode())
    o.call(0x4a6f8e18,o.trigger);counts['destructors']+=1

def parser_nodes():
    # Reuse the full independently generated decimal/hex/NaN text corpus, but
    # exercise this parser/getter itself, with just its exact Scale attribute.
    seen=set()
    for node in v.parser_nodes():
        text=node.get('MultiplierX')
        if text in seen:continue
        seen.add(text)
        yield ET.Element('ChangeHitEffectScale',**({} if text is None else {'Scale':text}))
    yield ET.Element('ChangeHitEffectScale',scale='6',Value='7',Multiplier='8',MultiplierX='9')
    yield ET.Element('ChangeHitEffectScale',Scale='',scale='6',Value='7')

def directed_nodes():
    rows=[{},dict(Scale=''),dict(Scale='1.25'),dict(Scale='0'),dict(Scale='-0'),dict(Scale='nan'),
        dict(Scale='-nan'),dict(Scale='nan(123456789abcde)'),dict(Scale='inf'),dict(Scale='-inf'),
        dict(Scale='1e-45'),dict(Scale='-1e-46'),dict(Scale='16777217'),dict(Scale='1.000000059604644775390626'),
        dict(Scale='?Variable[EffectStep]'),dict(Scale='?UniformFloatRandom[]'),dict(Scale='1+2'),
        dict(Scale='0x1.8p+2'),dict(Scale='  -2.5suffix'),dict(Scale='(-3)'),dict(scale='8',Value='9')]
    nodes=[]
    for i,row in enumerate(rows):
        for player in ('Me','Enemy'):
            attrs=dict(Name='Scale',Namespace='NS',Player=player,**row)
            # Absent and present-empty base Frames also reach the real runtime.
            if i%4:attrs['Frames']=('', '2', '?Variable[EffectStep]+1')[i%4-1]
            nodes.append(ET.Element('ChangeHitEffectScale',attrs))
    for player in ('','Me','Enemy'):
        nodes.append(ET.Element('ChangeHitEffectScale',Player=player,Scale='3'))
    return nodes

def explicit_removals(o,p,counts,digest):
    # 700c34 has a real reset branch even though parser-created ChangeHitEffectScale
    # never retains itself. Supply an explicitly indexed borrowed record, not
    # a fabricated retained byte or a claim about normal queue retention.
    for frames in (None,'','?Variable[EffectStep]+?UniformFloatRandom[]+1'):
        node=ET.Element('ChangeHitEffectScale',Name='Direct',Scale='2')
        if frames is not None:node.set('Frames',frames)
        blocks=[e.block(ET.tostring(node,encoding='unicode'))]
        o.build_fight(blocks);p.begin_fight(blocks,o.names)
        for j in range(8):
            actors,f=m.fields(j);f['starts']=[['OwnerPerk',7]];f['account']=[['OwnerPerk',9]]
            o.setup_fight(blocks,actors,f,'Earlier');p.setup_fight(blocks,actors,f,'Earlier')
            fight=j%2;o.setup_usage(f,1,1,123,fight);p.setup_usage(f,1,1,123,fight);p.set_fight(fight)
            rows=[0x7fc12345,0x80000000]
            o.setup_scale(rows);p.setup_scale(rows)
            target=(j//2)%2;source=(j//4)%2
            rec=o.call(0x4a78f3e8,56);o.uc.mem_write(rec,bytes(56));o.uc.mem_write(rec,b'\x01')
            for offset,value in ((4,0x10040000+source*0x1000),(8,0x10040000+target*0x1000),(12,o.actions[0]),(16,0x80000000),(20,99)):o.put(rec+offset,value)
            # Explicit current local/name vectors mirror C's borrowed active entry.
            for offset,value in ((16,rec),(28,o.actions[0]+28)):
                base=o.read32(o.state+offset);o.put(base,value);o.put(o.state+offset+4,base+4)
            o.uc.mem_write(0x100c0800,bytes(12))
            record=p.hold(m.Record(C.addressof(p.data[0]),1,source,target,0x80000000,99))
            rp=p.words([p.data_arm[0],1,source,target,0x80000000,99])
            C.cast(p.state.records,C.POINTER(C.c_void_p))[0]=C.addressof(record);p.state.count=1
            p.arm.uc.mem_write(p.arm.read32(p.state_arm),struct.pack('<I',rp));p.arm.uc.mem_write(p.state_arm+4,struct.pack('<I',1))
            oh=o.trace_scale();ph=p.trace_scale();orh=o.trace_program_runs();prh=p.trace_program_runs()
            try:
                operation='sweep' if j<4 else 'tick'
                expected=o.execute(operation);actual=p.execute(operation)
            finally:
                for h in (oh,orh):o.uc.hook_del(h)
                for h in (ph,prh):p.arm.uc.hook_del(h)
            result=o.scale_snapshot();nc=p.scale_snapshot();ac=p.scale_snapshot(True)
            if expected!=actual or result!=nc or nc!=ac or o.scale_writes!=p.scale_writes or o.program_runs!=p.program_runs or o.query_trace!=p.query_trace or o.delivery_trace!=p.delivery_trace or o.read32(o.random_address())!=p.random.value:
                raise RuntimeError(f'Explicit Scale removal {j}: {expected}/{actual}, writes={o.scale_writes}/{p.scale_writes}, scale={result}/{nc}/{ac}')
            if result[target]!=0x3f800000 or result[1-target]!=rows[1-target] or o.delivery_trace or o.read32(rec+20)!=record.frames or record.frames!=p.arm.read32(rp+20):raise RuntimeError('Explicit Scale reset/Frames/nonretained delivery differs')
            if o.read32(rec+16)!=record.elapsed_bits or record.elapsed_bits!=p.arm.read32(rp+16):raise RuntimeError('Removal timer elapsed increment differs')
            counts['explicit_removal_cases']+=1;counts['reset_writes']+=len(o.scale_writes)
            counts['removal_query_boundaries']+=len(o.query_trace)
            digest.update(json.dumps(['removal',frames,operation,j,actual,result,record.frames,o.program_runs,o.query_trace,o.scale_writes,p.random.value]).encode())
        o.call(0x4a6f8e18,o.trigger);counts['destructors']+=1

def main():
    ap=argparse.ArgumentParser();ap.add_argument('--hard-float',action='store_true');ap.add_argument('--smoke',action='store_true');args=ap.parse_args()
    o=OriginalHitEffectScale();p=Portable(args.hard_float);digest=hashlib.sha256()
    counts=dict(explicit_removal_cases=0,reset_writes=0,removal_query_boundaries=0,source_action_records=0,directed_cases=0,cases=0,phases=0,parser_cases=0,parser_float_getters=0,ordered_writes=0,body_calls=0,source_body_calls=0,primary_body_calls=0,
        start_calls=0,query_boundaries=0,program_runs=0,deliveries=0,nested_phases=0,peak_delivery_depth=0,no_fight_phases=0,destructors=0)
    paths=[INPUT/'ShadowFight2.elf',INPUT/'unpacked/files/assets/perks.xml',INPUT/'unpacked/files/assets/internalSettings.xml'];hashes={x:sha256(x.read_bytes()) for x in paths}
    for node in parser_nodes():parser_case(o,p,node,counts,digest)
    # Source cache gets an independent original instance after the parser
    # series, preserving all original cache/Set substitutions and lazy globals.
    o=OriginalHitEffectScale();corpus=[]
    if not args.smoke:
        o.prepare(paths[1].read_bytes());o.load_cache()
        corpus=[n for ts in o.loaded_triggers.values() for t in ts for n in s.element(t).findall('Actions/ChangeHitEffectScale')]
        if len(corpus)!=0:raise RuntimeError('Unexpected source ChangeHitEffectScale corpus')
    directed=directed_nodes();counts['source_action_records']=len(corpus);counts['directed_cases']=len(directed)
    for index,node in enumerate(corpus+directed):
        primary=e.block(ET.tostring(node,encoding='unicode')+'<SetCooldown Button="Punch" Frames="?Variable[EffectStep]+1" Player="Enemy"/>'
            '<ModVariable Name="EffectStep" Value="3" Frames="1"/><ModAttributes Name="A" DamageFactor="?Variable[EffectStep]+1" Frames="1" Namespace="NS"/>'
            '<ModFlag Name="NestedAnchor" Namespace="Nested"/><ClearMods Name="A"/>'
            '<ChangeHitEffectScale Player="Enemy" Scale="-0" Frames="?Variable[EffectStep]+1"/>'
            '<ChangeImpulse Player="Enemy" MultiplierX="2" MultiplierY="nan" MultiplierZ="-0"/>')
        response=e.block('<ChangeHitEffectScale Scale="7.5" Frames="?Variable[EffectStep]+2"/>'
            '<SetVariable Name="Seen" Value="?Variable[EffectStep]+1"/><ClearMods Name="NestedAnchor"/>','<ModExpires Name="A"/>','<GreaterEqual Value1="?Variable[EffectStep]" Value2="0"/>')
        inner=e.block('<ChangeHitEffectScale Player="Enemy" Scale="nan(123456789abcde)"/>'
            '<SetCooldown Button="Ranged" Frames="2"/>','<ModExpires Name="NestedAnchor" Namespace="Nested"/>')
        blocks=[primary,response,inner,e.block('', '<ModExpires Name="Never"/>',owner=1),e.block('<ModFlag Name="Remote" Namespace="NS" Frames="1"/>',owner=1,identity=2,mask=0)]
        want=o.build_fight(blocks);got=p.begin_fight(blocks,o.names)
        for row in want:row.pop('clear_name',None);row.pop('clear_namespace',None)
        if want!=got:raise RuntimeError(f'Scale payload {index}: {want}/{got}')
        source_calls=0
        for j in range(8):
            actors,f=m.fields(j)
            for actor,extra in enumerate(f['queries']['extras']):extra['attributes']=[(key,13+actor) for key in o.names]
            f['starts']=[['OwnerPerk',7]];f['account']=[['OwnerPerk',9]]
            o.setup_fight(blocks,actors,f,'Earlier');p.setup_fight(blocks,actors,f,'Earlier')
            fight=int(j!=0);o.setup_usage(f,1,1,123,fight);p.setup_usage(f,1,1,123,fight);p.set_fight(fight)
            rows,views,listeners=v.v.state_fields(j);o.setup_cooldown(rows,views,listeners);p.setup_cooldown(rows,views,listeners,[name for name,value in o.button_map() if value==0])
            scale=[0x7fc12345,0x80000000]
            o.setup_scale(scale);p.setup_scale(scale)
            impulse=[[c.bits(j+.125),0x7fc12345,0x80000000],[0xff800000,c.bits(-j-.75),0xffffffff]]
            o.setup_impulse(impulse);p.setup_impulse(impulse)
            def check(op,indices=(),state_index=0):
                nonlocal source_calls
                old=o.state;o.state=o.states[state_index];p.state=p.perk_states[state_index].active;p.state_arm=p.ps_arm[state_index]+12
                oh=o.trace_scale();ph=p.trace_scale();orh=o.trace_program_runs();prh=p.trace_program_runs();calls=[];peak=[0];notifications=[]
                before_cooldown=o.cooldown_snapshot();before_impulse=o.impulse_snapshot()
                def observe(uc,pc,size,context):
                    nonlocal source_calls
                    if pc==0x4a202560:
                        if uc.reg_read(UC_ARM_REG_R1)==12:notifications.append(pc)
                    else:calls.append(pc)
                    if pc==0x4a497848 and o.read32(uc.reg_read(UC_ARM_REG_R7)+12)==o.actions[0]:source_calls+=1
                ch=[o.uc.hook_add(UC_HOOK_CODE,observe,begin=pc,end=pc) for pc in (0x4a497848,0x4a6fd408,0x4a202560)]
                def depth(uc,access,address,size,value,context):peak[0]=max(peak[0],value)
                dh=p.arm.uc.hook_add(UC_HOOK_MEM_WRITE,depth,begin=p.fight_arm+72,end=p.fight_arm+75)
                try:
                    expected=o.execute(op,indices,j%2,(j//2)%2);actual=p.execute(op,indices,j%2,(j//2)%2)
                except Exception as error:raise RuntimeError(f'Scale case={index} j={j} op={op} node={ET.tostring(node)} pc={o.uc.reg_read(UC_ARM_REG_PC):x}') from error
                finally:
                    for h in [oh,orh]+ch:o.uc.hook_del(h)
                    for h in (ph,prh,dh):p.arm.uc.hook_del(h)
                result=o.scale_snapshot();nc=p.scale_snapshot();ac=p.scale_snapshot(True);random=o.read32(o.random_address());usage=o.usage_snapshot()
                if expected!=actual or result!=nc or nc!=ac or o.scale_writes!=p.scale_writes or o.program_runs!=p.program_runs or o.query_trace!=p.query_trace or o.delivery_trace!=p.delivery_trace or random!=p.random.value or usage!=p.usage_snapshot(False) or usage!=p.usage_snapshot(True) or o.cooldown_snapshot()!=p.cooldown_snapshot() or p.cooldown_snapshot()!=p.cooldown_snapshot(True):
                    raise RuntimeError(f'Scale #{index}/{j}/{op}\nstate {expected}\n{actual}\nscale {result}/{nc}/{ac}\nwrites {o.scale_writes}/{p.scale_writes}\nqueries {o.query_trace}/{p.query_trace}\nruns {o.program_runs}/{p.program_runs}\ndelivery {o.delivery_trace}/{p.delivery_trace}')
                if o.impulse_snapshot()!=p.impulse_snapshot() or p.impulse_snapshot()!=p.impulse_snapshot(True):raise RuntimeError('ChangeImpulse composition differs')
                if indices==[0] and (o.delivery_trace or notifications or before_cooldown!=o.cooldown_snapshot() or before_impulse!=o.impulse_snapshot() or o.read32(o.state+16)!=o.read32(o.state+20)):
                    raise RuntimeError('Standalone Scale retained/delivered/notified/changed unrelated model fields')
                counts['phases']+=1;counts['query_boundaries']+=len(o.query_trace);counts['program_runs']+=len(o.program_runs);counts['body_calls']+=calls.count(0x4a497848);counts['start_calls']+=calls.count(0x4a6fd408);counts['ordered_writes']+=len(o.scale_writes);counts['deliveries']+=len(o.delivery_trace)
                counts['nested_phases']+=int(peak[0]>1);counts['peak_delivery_depth']=max(counts['peak_delivery_depth'],peak[0]);counts['no_fight_phases']+=int(not p.runtime.fight_present)
                digest.update(json.dumps([index,j,op,state_index,actual,result,random,usage,o.query_trace,o.program_runs,o.scale_writes,o.delivery_trace,o.cooldown_snapshot(),o.impulse_snapshot()]).encode());o.state=old
            check('apply',[0]);check('apply',[13],2);check('apply',[0,1,2,3,4,6,7]);check('tick');check('tick');check('tick');check('apply',[5]);check('tick')
            o.update_variable('EffectStep',c.bits(2));p.variable('EffectStep',c.bits(2))
            check('apply',[0,0,1]);check('apply',[3,4,5]);check('tick')
            o.put(0x4a902364,0);p.set_fight(0)
            check('apply',[0,1]);check('apply',[3,5]);check('tick')
        if source_calls!=40:raise RuntimeError(f'Primary ChangeHitEffectScale body calls: {source_calls}')
        counts['primary_body_calls']+=source_calls
        if index<len(corpus):counts['source_body_calls']+=source_calls
        counts['cases']+=1
        for trigger in o.triggers:o.call(0x4a6f8e18,trigger);counts['destructors']+=1
        if index%10==0:print(f'ChangeHitEffectScale {index+1}/{len(corpus)+len(directed)}',flush=True)
    explicit_removals(o,p,counts,digest)
    if not counts['nested_phases'] or counts['start_calls']:raise RuntimeError('Missing nested path or unexpected PerkStart use')
    if args.smoke:print('PASS ChangeHitEffectScale smoke',counts,digest.hexdigest(),flush=True);return
    sanitizer=temp_path('test-perk-hiteffectscale-sanitize')
    subprocess.run(p.flags+['-O1','-g','-fsanitize=address,undefined','-fno-omit-frame-pointer']+p.modules+[str(ROOT/'engine/tests/test_perk_hiteffectscale.c'),'-lm','-o',str(sanitizer)],check=True);subprocess.run([str(sanitizer)],check=True)
    files={'tools/verify-perk-hiteffectscale.py','tools/sf2_hiteffectscale_oracle.py','engine/tests/test_perk_hiteffectscale.c','engine/Makefile','tools/check-engine.py','tools/audit-engine-checkpoint.py'}
    files.update('tools/verify-perk-'+name+'.py' for name in ('changeimpulse','setcooldown','setvariable','modvariable','setmodframes','expiration','modifiers','conditions'))
    files.update(str(Path(x).relative_to(ROOT)) for x in p.modules);files.update(str(x.relative_to(ROOT)) for x in (ROOT/'engine/include/sf2').glob('*.h'))
    files.update(Path(mod.__file__).relative_to(ROOT).as_posix() for mod in list(sys.modules.values()) if getattr(mod,'__file__',None) and Path(mod.__file__).parent==ROOT/'tools')
    for path,h in hashes.items():
        if sha256(path.read_bytes())!=h:raise RuntimeError('Original resource changed')
    report=dict(status='passed',**counts,result_sha256=digest.hexdigest(),arm_float_abi='hardfp' if args.hard_float else 'softfp',armv6k_elf_sha256=sha256(p.arm_path.read_bytes()),native_sanitizers='ASan + UBSan passed',
        source_hashes={x.relative_to(ROOT).as_posix():h for x,h in hashes.items()},implementation_sha256={x:sha256((ROOT/x).read_bytes()) for x in sorted(files)},
        original_execution=['real Perk factory 6e49d8/parser 6e94f4 and actual pugixml Scale getter 2382dc/strtod 7ae6f8 with gethexnan 7ba028 and binary64-to-binary32 narrowing',
            'full 6ff11c dispatch and actual 497848 raw target Scale setter; independent base Frames; explicit 700c34 removal/497854 reset to 1 after reevaluating Frames',
            'real Events/Conditions/queued Actions, ChangeImpulse, SetVariable/ModVariable, SetCooldown with actual Fight indicator listeners, timer/undo/clear, nested expiration/retirement and Trigger destructors'],
        fixtures=['already indexed Fight registrations, explicit current model/indicator fields and real registered Fight listeners; no complete constructors',
            'stable capacity 128 active/name vectors and monotonic record pool; directed synthetic composition, not full source Trigger activation',
            'original cache/Set corpus contains no ChangeHitEffectScale records; parser and runtime use directed records',
            'explicit removal supplies an indexed active record without altering parsed retained byte; normal Scale dispatch never retains itself'],
        limitations=['12 remaining Action kinds, full rating/destructors, constructors, forced caller and other observers remain',
            'raw Scale model field only; later graphical hit effect use is not activated; unsafe null target refused in C',
            'full ModelObject/combat/GUI integration absent; GUI unchanged, stage 2 and full game incomplete'])
    suffix='-hardfp' if args.hard_float else '';(ROOT/'build/recovery'/('perk-hiteffectscale'+suffix+'-validation.json')).write_text(json.dumps(report,indent=2)+'\n');print('PASS ChangeHitEffectScale',counts,digest.hexdigest(),flush=True)
if __name__=='__main__':main()
