#!/usr/bin/env python3
"""Genuine SetModFrames parser/runtime vs native C and ARM11, including timer."""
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
from elftools.elf.elffile import ELFFile
from unicorn import UC_HOOK_CODE, UC_HOOK_MEM_WRITE
from unicorn.arm_const import UC_ARM_REG_PC
from sf2_recovery import ROOT, INPUT, sha256, temp_path
from sf2_setmodframes_oracle import OriginalSetModFrames

spec=importlib.util.spec_from_file_location('frames_expiration',ROOT/'tools/verify-perk-expiration.py')
e=importlib.util.module_from_spec(spec);spec.loader.exec_module(e)
m=e.m;c=m.c;U=m.U;Text=m.Text
class Flag(C.Structure):_fields_=[('name',Text),('flag',U)]
class Use(C.Structure):_fields_=[('perk_id',U),('time',U)]
class Usage(C.Structure):_fields_=[('flags',C.c_void_p),('flag_count',C.c_size_t),('result',U),('time',U),('uses',C.c_void_p),('count',C.c_size_t),('capacity',C.c_size_t)]

class Portable(e.Portable):
    def __init__(self,hard):
        super().__init__(hard)
        with self.arm_path.open('rb') as f:
            symbol=next(s for s in ELFFile(f).get_section_by_name('.symtab').iter_symbols() if s.name=='set_frames_pass')
            self.pass_start=symbol['st_value'];self.pass_end=self.pass_start+symbol['st_size']
    def setup_usage(self,fields,flag,result,time,fight):
        starts=self.hold((c.Start*32)());sw=[]
        for i,(name,count) in enumerate(fields['starts']):starts[i].name,w=self.text(name);starts[i].count=count;sw+=w+[count]
        sep=self.words(sw+[0]*(3*(32-len(fields['starts']))));self.starts=self.hold(c.Map(C.addressof(starts),len(fields['starts']),32));self.starts_arm=self.words([sep,self.starts.count,32])
        account=self.hold((c.Start*len(fields['account']))());aw=[]
        flags=self.hold((Flag*len(account))());fw=[]
        for i,(name,count) in enumerate(fields['account']):
            t,w=self.text(name);account[i]=c.Start(t,count);aw+=w+[count];flags[i]=Flag(t,flag);fw+=w+[flag]
        ap=self.words(aw);ac=self.hold(c.Account(C.addressof(account),len(account)));acp=self.words([ap,len(account)])
        expr=C.cast(self.runtime.expressions,C.POINTER(c.Runtime)).contents;expr.starts=C.addressof(self.starts);expr.account=C.addressof(ac)
        self.arm.uc.mem_write(self.expr_arm+20,struct.pack('<I',self.starts_arm));self.arm.uc.mem_write(self.expr_arm+68,struct.pack('<I',acp))
        uses=self.hold((Use*64)());up=self.alloc(bytes(8*64));fp=self.words(fw)
        self.usage=self.hold(Usage(C.addressof(flags),len(flags),result,time,C.addressof(uses),0,64));self.usage_arm=self.words([fp,len(flags),result,time,up,0,64])
        self.runtime.start_usage=C.addressof(self.usage);self.arm.uc.mem_write(self.runtime_arm+44,struct.pack('<I',self.usage_arm))
        self.runtime.fight_present=fight;self.arm.uc.mem_write(self.runtime_arm+36,struct.pack('<I',fight))
    def usage_snapshot(self,arm):
        a=self.arm
        def at(p):return bytes(a.uc.mem_read(a.read32(p),a.read32(p+4))).decode() if a.read32(p+4) else ''
        if arm:
            starts=[[at(a.read32(self.starts_arm)+12*i),a.read32(a.read32(self.starts_arm)+12*i+8)] for i in range(a.read32(self.starts_arm+4))]
            uses=[list(struct.unpack('<2I',a.uc.mem_read(a.read32(self.usage_arm+16)+8*i,8))) for i in range(a.read32(self.usage_arm+20))]
        else:
            entries=C.cast(self.starts.entries,C.POINTER(c.Start));starts=[[C.string_at(entries[i].name.data,entries[i].name.length).decode(),entries[i].count] for i in range(self.starts.count)]
            uses=[[C.cast(self.usage.uses,C.POINTER(Use))[i].perk_id,C.cast(self.usage.uses,C.POINTER(Use))[i].time] for i in range(self.usage.count)]
        return [sorted(starts),uses]
    def trace_frame_writes(self):
        self.frame_writes=[];a=self.arm
        def write(uc,access,address,size,value,context):
            if not self.pass_start<=uc.reg_read(UC_ARM_REG_PC)<self.pass_end:return
            for offset in range(0,size,4):
                pos=address+offset;word=(value>>(8*offset))&0xffffffff
                # set_frames_pass only writes record Frames/elapsed. Every
                # referenced record has already been identified by a snapshot.
                for field in (20,16):
                    key=('arm',pos-field)
                    if key not in self.record_ids:
                        pools=[(rp,len(rows)) for rows,rp in self.record_pool]
                        pools += [(a.read32(ps+36),a.read32(ps+44)) for ps in self.ps_arm]
                        if any(base<=key[1]<base+24*count and (key[1]-base)%24==0 for base,count in pools):
                            self.record_ids[key]=sum(1 for k in self.record_ids if k[0]=='arm')
                    if key in self.record_ids:
                        self.frame_writes.append([self.record_ids[key],field,word]);break
                # Function prologue/epilogue also write stack words.
        return a.uc.hook_add(UC_HOOK_MEM_WRITE,write,begin=0x10400000,end=0x1067ffff)

def element(record):
    tag,attrs,kids=record;n=ET.Element(tag,dict(attrs))
    for child in kids:
        if child[0]!='#text':n.append(element(child))
    return n

def main():
    ap=argparse.ArgumentParser();ap.add_argument('--hard-float',action='store_true');ap.add_argument('--smoke',action='store_true');args=ap.parse_args()
    original=OriginalSetModFrames();portable=Portable(args.hard_float);digest=hashlib.sha256()
    paths=[INPUT/'ShadowFight2.elf',INPUT/'unpacked/files/assets/perks.xml',INPUT/'unpacked/files/assets/internalSettings.xml']
    hashes={p:sha256(p.read_bytes()) for p in paths}
    corpus=[]
    if not args.smoke:
        original.prepare(paths[1].read_bytes());original.load_cache()
        corpus=[n for ts in original.loaded_triggers.values() for t in ts for n in element(t).findall('Actions/SetModFrames')]
    directed=[ET.fromstring(t) for t in [
        '<SetModFrames Name="A" Namespace="NS" Frames="?UniformFloatRandom[]*50+1"/>',
        '<SetModFrames Name="A" Namespace="NS" Player="Both" Frames="?PlayerAttribute[Me].DamageFactor"/>',
        '<SetModFrames Name="" Namespace="NS" Frames="2"/>',
        '<SetModFrames Name="Missing" Namespace="New" Frames="1"/>',
        '<SetModFrames Name="A" Frames="0"/>',
        '<SetModFrames Name="A" Namespace="NS" Frames="-1"/>',
        '<SetModFrames Name="A" Namespace="NS" Frames="(2147483647.9)"/>',
        '<SetModFrames Name="A" Namespace="NS" Frames="1000000"/>',
        '<SetModFrames Name="A" Namespace="NS" Frames="?Variable[EffectStep]"/>',
        '<SetModFrames Name="A" Namespace="NS" Frames="?PlayerAttribute[Enemy].CriticalDamage"/>',
    ]]
    cases=corpus+directed
    counts=dict(source_action_records=len(corpus),directed_cases=len(directed),cases=0,phases=0,query_boundaries=0,ordered_writes=0,set_calls=0,start_calls=0,deliveries=0,destructors=0,parser_only_cases=0)
    # Empty/absent Frames still parse the embedded program, unlike base +0x18.
    for text in ('<SetModFrames/>','<SetModFrames Frames="" Name="" Namespace="" Player="Enemy"/>'):
        xml=ET.fromstring('<Trigger><Actions>'+text+'</Actions></Trigger>');want=original.build_fight([(xml,0,1,1,0)]);got=portable.begin_fight([(xml,0,1,1,0)],original.names)
        if want!=got:raise RuntimeError(f'Empty parser differs {want}/{got}')
        original.call(0x4a6f8e18,original.trigger);counts['parser_only_cases']+=1;counts['destructors']+=1
    for index,n in enumerate(cases):
        name=n.get('Name','');space=n.get('Namespace','') or 'NS'
        if space=='New':space='SeedNS'  # real Namespace miss, after local writes
        seed=ET.Element('Actions')
        for tag,nm,ns in [('ModAttributes',name,space),('ModFlag','Other',space),('ModFlag','',space)]:
            v=ET.SubElement(seed,tag,Name=nm,Namespace=ns,Frames='100')
            if tag=='ModAttributes':v.set('DamageFactor','?Variable[EffectStep]')
        seed.append(n)
        primary=ET.Element('Trigger');primary.append(seed)
        remote=ET.Element('Trigger');actions=ET.SubElement(remote,'Actions')
        for nm in (name,'Other',''):ET.SubElement(actions,'ModFlag',Name=nm,Namespace=space,Frames='100')
        # A real delivery can reset the remaining timers, including namespace
        # references belonging to a different private Perk with the same ID.
        response=e.block('<SetModFrames Name="Other" Namespace="'+space+'" Frames="2"/>','<ModExpires/>',owner=1,identity=1)
        blocks=[(primary,0,1,1,0),(remote,1,2,1,0),response]
        want=original.build_fight(blocks);got=portable.begin_fight(blocks,original.names)
        for row in want:row.pop('clear_name',None);row.pop('clear_namespace',None)
        if want!=got:raise RuntimeError(f'Frames payload {index}: {want}/{got}')
        for j in range(6):
            actors,f=m.fields(j);f['owner']=0
            f['starts']=[] if j%3==2 else [['OwnerPerk',[0,1,0xffffffff][j%3]]]
            f['account']=[['OwnerPerk',7],['OwnerPerkOther',99]]
            # Independently vary isPlayer, parent owner, incoming and target.
            for i,extra in enumerate(f['queries']['extras']):extra['attributes']=[(key,13+i) for key in original.names]
            fight=0 if j==0 else 1;flag=[0,1,165,255,256,1][j];result=j%2;time=(0xffffffff-j)&0xffffffff
            original.setup_fight(blocks,actors,f,'Earlier');portable.setup_fight(blocks,actors,f,'Earlier')
            original.setup_usage(f,flag,result,time,fight);portable.setup_usage(f,flag,result,time,fight)
            def check(op,indices=(),state_index=0):
                old=original.state;original.state=original.states[state_index]
                portable.state=portable.perk_states[state_index].active;portable.state_arm=portable.ps_arm[state_index]+12
                oh=original.trace_frame_writes();ph=portable.trace_frame_writes();calls=[]
                hooks=[original.uc.hook_add(UC_HOOK_CODE,lambda uc,a,n,c:calls.append(a),begin=a,end=a) for a in (0x4a6fefe4,0x4a6fd408)]
                try:
                    expected=original.execute(op,indices,j%2,(j//2)%2);actual=portable.execute(op,indices,j%2,(j//2)%2)
                finally:
                    for h in oh:original.uc.hook_del(h)
                    portable.arm.uc.hook_del(ph)
                    for h in hooks:original.uc.hook_del(h)
                usage=original.usage_snapshot();native=portable.usage_snapshot(False);arm=portable.usage_snapshot(True)
                random=original.read32(original.random_address())
                if expected!=actual or usage!=native or usage!=arm or random!=portable.random.value or original.query_trace!=portable.query_trace or original.delivery_trace!=portable.delivery_trace or original.frame_writes!=portable.frame_writes:
                    raise RuntimeError(f'SetModFrames #{index}/{j}/{op}/{state_index}: {ET.tostring(n)}\nstate {expected}\n{actual}\nusage {usage}/{native}/{arm}\nqueries {original.query_trace}/{portable.query_trace}\nwrites {original.frame_writes}/{portable.frame_writes}\ndelivery {original.delivery_trace}/{portable.delivery_trace}')
                counts['phases']+=1;counts['query_boundaries']+=len(original.query_trace);counts['ordered_writes']+=len(original.frame_writes);counts['deliveries']+=len(original.delivery_trace)
                counts['set_calls']+=calls.count(0x4a6fefe4);counts['start_calls']+=calls.count(0x4a6fd408)
                digest.update(json.dumps([index,j,op,state_index,actual,usage,random,original.query_trace,original.frame_writes,original.delivery_trace]).encode())
                original.state=old
            check('apply',[4,5,6],1);check('apply',[0,1,2])
            # Current elapsed includes unordered/Inf/negative zero. Set must
            # write +0 even if the new Frames is zero or negative.
            for k,state in enumerate(original.states[:2]):
                original.state=state;portable.state=portable.perk_states[k].active;portable.state_arm=portable.ps_arm[k]+12
                elapsed=[c.bits(7),0x7fc12345,0x7f800000,0x80000000,c.bits(-2),c.bits(99)][j]
                for q in range(original.read32(state+16),original.read32(state+20),4):original.put(original.read32(q)+16,elapsed)
                portable.elapsed(elapsed)
            original.state=original.states[0]
            check('apply',[3]);check('tick');check('tick')
            original.update_variable('EffectStep',c.bits(2));portable.variable('EffectStep',c.bits(2))
            # Base Frames of BOTH new records are evaluated before attribute
            # application. The two embedded evaluations see the changed owner.
            check('apply',[0,3]);check('tick');check('tick')
            # Reevaluate undo Frames/Attribute, exercise nested delivery and
            # observe no-Fight Namespace references still receiving resets.
            for q in range(original.read32(original.states[0]+16),original.read32(original.states[0]+20),4):original.uc.mem_write(original.read32(q),b'\x01')
            portable.state=portable.perk_states[0].active;portable.state_arm=portable.ps_arm[0]+12;portable.mark()
            # Set does not revive expired records: the batch still sweeps them.
            check('apply',[3]);check('apply',[3]);check('tick')
        for trigger in original.triggers:original.call(0x4a6f8e18,trigger);counts['destructors']+=1
        counts['cases']+=1
        if index%10==0:print(f'SetModFrames {index+1}/{len(cases)}',flush=True)
    if args.smoke:print('PASS SetModFrames smoke',counts,digest.hexdigest(),flush=True);return
    sanitizer=temp_path('test-perk-setmodframes-sanitize')
    subprocess.run(portable.flags+['-O1','-g','-fno-fast-math','-ffp-contract=off','-fsanitize=address,undefined','-fno-omit-frame-pointer']+portable.modules+[str(ROOT/'engine/tests/test_perk_setmodframes.c'),'-lm','-o',str(sanitizer)],check=True)
    subprocess.run([str(sanitizer)],check=True)
    files={'tools/verify-perk-setmodframes.py','tools/sf2_setmodframes_oracle.py','engine/tests/test_perk_setmodframes.c','engine/Makefile','tools/check-engine.py','tools/audit-engine-checkpoint.py'}
    files.update(str(Path(p).relative_to(ROOT)) for p in portable.modules)
    files.update(str(p.relative_to(ROOT)) for p in (ROOT/'engine/include/sf2').glob('*.h'))
    files.update(Path(mod.__file__).relative_to(ROOT).as_posix() for mod in list(sys.modules.values()) if getattr(mod,'__file__',None) and Path(mod.__file__).parent==ROOT/'tools')
    for p,h in hashes.items():
        if sha256(p.read_bytes())!=h:raise RuntimeError('Original resource changed')
    report=dict(status='passed',**counts,result_sha256=digest.hexdigest(),arm_float_abi='hardfp' if args.hard_float else 'softfp',armv6k_elf_sha256=sha256(portable.arm_path.read_bytes()),native_sanitizers='ASan + UBSan passed',
        source_hashes={p.relative_to(ROOT).as_posix():h for p,h in hashes.items()},implementation_sha256={p:sha256((ROOT/p).read_bytes()) for p in sorted(files)},
        original_execution=['real factory 6e49d8/parser 6e84f4, independent base/embedded Frames trees and full 6fefe4 body with two embedded evaluations',
            'real 6fd408 start decrement, account count/flag lookup, 3feb80 player result lookup, 5ffbbc command constructor/queue append',
            'local then Namespace writes observed in original and ARM11; real timers, reevaluated undo, nested ModExpires delivery/retirement and Trigger destructors'],
        fixtures=['indexed Fight registrations, empty observer list, current account table/consumable flags and player-result chain; no full constructors',
            '66 source SetModFrames isolated with synthetic modifiers/response Trigger; no full source Trigger activation',
            'no-Fight diagnostic logger observes and returns; original allocator does not reclaim/reuse memory'],
        limitations=['17 remaining Action kinds, full rating/destructors, registration constructors, forced caller and nonempty observers remain',
            'C projects account usage as borrowed rows and appended perk_id/time records, not complete C++ command/result ownership',
            'unsafe empty/invalid numeric fallback refused by C; parser-only empty/absent cases not counted as runtime PASS',
            'GUI lab unchanged; stage 2 and full game incomplete'])
    suffix='-hardfp' if args.hard_float else '';(ROOT/'build/recovery'/('perk-setmodframes'+suffix+'-validation.json')).write_text(json.dumps(report,indent=2)+'\n')
    print('PASS SetModFrames',counts,digest.hexdigest(),flush=True)
if __name__=='__main__':main()
