#!/usr/bin/env python3
"""Remaining Events and namespace mutations: original/native/ARM11."""
import argparse
import hashlib
import importlib.util
import json
import struct
import sys
import xml.etree.ElementTree as ET
from pathlib import Path
from sf2_recovery import ROOT, INPUT, sha256
from sf2_event_oracle import OriginalEvents, EVENT_CODES, event_node, bits

module=importlib.util.spec_from_file_location('trigger_verifier',ROOT/'tools/verify-perk-trigger.py')
shared=importlib.util.module_from_spec(module);module.loader.exec_module(shared)

def payload_for(spec,j):
    d=spec[0];f=d.get('filter',{});kind=d['kind']
    def desired(key):
        v=f.get(key,0xffffffff)
        return v if v<0x80000000 else 1
    damage=bits(2)
    if f and kind==9:
        lo=struct.unpack('<f',struct.pack('<I',f['damage_min_bits']))[0]
        damage=bits(lo if lo>-1 else 2)
    name=f.get('animation','') if kind==9 else d['name'] if kind==8 else 'UpperCut'
    animation=[name or 'UpperCut',['Template','Attack','Duplicate','Duplicate']]
    if j%6==1:animation=['Other',[name or 'Template','Attack']]
    elif j%6==2:animation=['Other',['OtherTemplate']]
    elif j%6==3:animation=None
    entries=[['StepFrame',1,([0,1,2,3,0xffffffff,0x80000000,0x7fffffff][j%7] if j else (d['parameter']*2)&0xffffffff),'',None],
        ['Animation',5,0,'',animation],['Defense',2,0,d['name'] if kind==9 else 'Body',None],
        ['Critical',3,desired('critical'),'',None],['Shock',3,desired('shock'),'',None],
        ['Block',3,desired('block'),'',None],['Damage',4,damage,'',None],
        ['ModExpires',2,0,d['name'] if kind==10 else 'Icon',None],['ParentPerk',6,1,'',None]]
    if j==2:entries[2][3]='DifferentDefense'
    if j in (3,4,5):entries[j][2]=(entries[j][2]+1)&255
    if j==6:entries[6][2]=bits(-2)
    if j==7:entries[6][2]=0x7fc12345
    if j==8:entries[-1][2]=2
    if j==11:entries[-2][3]+='?'
    if j==12:entries=[e for e in entries if e[0] not in ('Animation','StepFrame')]
    if j==13:entries=entries[::-1] # same values, different insertion/bucket order
    if j==14:
        entries=[e for e in entries if e[0] not in ('ModExpires','ParentPerk')]
        entries[6][2]=0x7f800000
    if j==15:
        entries[6][2]=0xff800000
        entries += [[f'Collision{i}',1,i,'',None] for i in range(16)]
    return dict(namespace_name=f.get('namespace_name','') if j!=11 else 'OtherNamespace',entries=entries)

def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--hard-float',action='store_true');args=parser.parse_args()
    paths=[INPUT/'ShadowFight2.elf',INPUT/'unpacked/files/assets/perks.xml',INPUT/'unpacked/files/assets/internalSettings.xml']
    hashes={p:sha256(p.read_bytes()) for p in paths}
    original=OriginalEvents();portable=shared.Portable(args.hard_float);digest=hashlib.sha256()
    original.prepare(paths[1].read_bytes());original.load_cache()
    def element(record):
        tag,attrs,children=record;n=ET.Element(tag,dict(attrs))
        for child in children:
            if child[0]!='#text':n.append(element(child))
        return n
    corpus=[];unknown={}
    for triggers in original.loaded_triggers.values():
        for record in triggers:
            xml=element(record)
            for n in xml.findall('Events/*'):
                if n.tag in EVENT_CODES:corpus.append(ET.fromstring(ET.tostring(n)))
                else:unknown[n.tag]=unknown.get(n.tag,0)+1
    if unknown:raise RuntimeError(f'Uncovered source Event types: {unknown}')
    counts=dict(source_event_records=len(corpus),lists=0,evaluations=0,predicate_calls=0,destructors=0,
        namespace_insertions=0,r2_boundaries=0,successful_predicates=0)
    tags={}
    for n in corpus:tags[n.tag]=tags.get(n.tag,0)+1
    fixtures=[]
    for tag in ('HitPreCrit','HitPostCrit','PostHit','AnimationStart','AnimationEnd','ModExpires','EveryFrame'):
        fixtures += [ET.fromstring(s) for s in (f'<{tag}/>',f'<{tag} Player="Enemy" Not="1"/>',f'<{tag} Player="Both" Not="2"/>')]
    for step in ('0','1','-1','2','-2','7','-2147483648','2147483647'):
        fixtures.append(ET.fromstring(f'<EveryFrame Step="{step}"/>'))
    for name in ('','UpperCut','Template','uppercut'):
        for tag in ('AnimationStart','AnimationEnd'):fixtures.append(ET.fromstring(f'<{tag} Name="{name}"/>'))
    for ns in ('','FightNS'):
        for player in ('Me','Enemy','Both'):
            fixtures.append(ET.fromstring(f'<ModExpires Name="Icon" Namespace="{ns}" Player="{player}"/>'))
    for tag in ('HitPreCrit','HitPostCrit','PostHit'):
        for extra in ('Defense="Body" Animation="Template" Block="0" Critical="1" Shock="165"',
                      'Block="255" Critical="2" Shock="0"','Block="-2" Critical="-2147483648"',
                      'DamageMin="0" DamageMax="2"','DamageMin="-0.5" DamageMax="-1"',
                      'DamageMin="2" DamageMax="2"','DamageMin="nan"','DamageMax="nan"',
                      'DamageMin="inf" DamageMax="inf"','DamageMin="-inf" DamageMax="-inf"'):
            fixtures.append(ET.fromstring(f'<{tag} {extra}/>'))
    for n in fixtures+corpus:
        xml=ET.fromstring('<Trigger><Events/></Trigger>');xml.find('Events').append(n)
        spec=[event_node(n)];actual=original.build(xml)
        if actual!=[shared.sig(spec),[]]:raise RuntimeError(f'Event parser differs: {ET.tostring(n)}/{actual}/{shared.sig(spec)}')
        filters=[d['filter'] for d in spec if 'filter' in d]
        if original.filters()!=filters:raise RuntimeError(f'Event payload differs: {ET.tostring(n)}/{original.filters()}/{filters}')
        for j in range(16):
            p=payload_for(spec,j);code=spec[0]['value'] if j!=10 else 99
            emitter=0;target=1 if spec[0]['player']==2 else 0
            if j==10:target=1-target
            event=(code,emitter,target,2,int(j!=9));actors=[(1,2,165),(0,3,255)]
            original.setup_event(actors,0,event,[],p)
            expected,trace,selected,registers=original.run(True)
            snap=original.namespace_snapshot()
            got,nselected,nsnap=portable.run(spec,actors,0,event,[],True,p)
            if (got,nselected,nsnap)!=(expected,selected,snap):
                raise RuntimeError(f'Event differs #{counts["lists"]}/{j} {ET.tostring(n)}: {(expected,snap)}/{(got,nsnap)}')
            if registers and registers[0][1]!=0x13579bdf:raise RuntimeError('Incoming event r2 changed')
            counts['predicate_calls']+=len(trace);counts['r2_boundaries']+=len(registers)
            counts['namespace_insertions']+=len(snap)-len(p['entries']);counts['evaluations']+=1
            counts['successful_predicates']+=bool(expected)^bool(spec[0]['invert'])
            digest.update(json.dumps([ET.tostring(n).decode(),j,got,snap,trace]).encode())
        original.call(0x4a6f8e18,original.trigger);counts['destructors']+=1;counts['lists']+=1
        if counts['lists']%100==0:print(f'Events: {counts["lists"]}/{len(corpus)+len(fixtures)}',flush=True)
    # Mixed lists exercise OR short-circuit, namespace side effects and r2
    # chaining after several real bodies, including a namespaced ModExpires
    # which can pass with a deliberately different event code.
    mixed=[
        '<Style/><EveryFrame Step="3"/><AnimationStart Name="Template"/><ModExpires Name="Icon" Namespace="FightNS"/>',
        '<AnimationEnd Name="Missing"/><PostHit Defense="Body"/><EveryFrame Step="-1"/>',
        '<EveryFrame Step="2" Not="1"/><EveryFrame Step="-1"/><ModExpires/>']
    for body in mixed:
        xml=ET.fromstring('<Trigger><Events>'+body+'</Events></Trigger>');spec=[event_node(n) for n in xml.find('Events')]
        original.build(xml)
        for j in range(16):
            p=payload_for([event_node(ET.fromstring('<PostHit Defense="Body"/>'))],j);p['namespace_name']='FightNS'
            for code in (2,5,7,9,10,11,99):
                event=(code,0,0,2,1);actors=[(1,2,1),(0,3,2)]
                original.setup_event(actors,0,event,[],p);expected,trace,selected,regs=original.run(True)
                got,_,snap=portable.run(spec,actors,0,event,[],True,p)
                if got!=expected or snap!=original.namespace_snapshot():raise RuntimeError(f'Mixed event mismatch {body}/{j}/{code}')
                for i,(pred,r2) in enumerate(regs):
                    want=0x13579bdf if i==0 else (0 if spec[regs[i-1][0]]['invert'] else 1)
                    if r2!=want:raise RuntimeError(f'Mixed Events r2 differs {regs}')
                counts['evaluations']+=1;counts['predicate_calls']+=len(trace);counts['r2_boundaries']+=len(regs)
                counts['namespace_insertions']+=len(snap)-len(p['entries'])
                digest.update(json.dumps([body,j,code,got,snap,trace]).encode())
        original.call(0x4a6f8e18,original.trigger);counts['destructors']+=1;counts['lists']+=1
    portable.sanitizers()
    for p,h in hashes.items():
        if sha256(p.read_bytes())!=h:raise RuntimeError('Original resource changed')
    files=['tools/verify-perk-events.py','tools/sf2_event_oracle.py','tools/verify-perk-trigger.py',
           'engine/src/perk_trigger.c','engine/tests/test_perk_trigger.c','engine/Makefile','tools/check-engine.py','tools/audit-engine-checkpoint.py']
    files += [p.relative_to(ROOT).as_posix() for p in (ROOT/'engine/include/sf2').glob('*.h')]
    files += [Path(m.__file__).relative_to(ROOT).as_posix() for m in list(sys.modules.values()) if getattr(m,'__file__',None) and Path(m.__file__).parent==ROOT/'tools']
    report=dict(status='passed',**counts,source_tags=tags,directed_fixtures=len(fixtures),mixed_lists=len(mixed),
        result_sha256=digest.hexdigest(),arm_float_abi='hardfp' if args.hard_float else 'softfp',
        armv6k_elf_sha256=sha256(portable.arm_path.read_bytes()),native_sanitizers='ASan + UBSan passed',
        source_hashes={p.relative_to(ROOT).as_posix():h for p,h in hashes.items()},
        implementation_sha256={f:sha256((ROOT/f).read_bytes()) for f in set(files)},
        original_execution=['real Trigger constructor/parser and all source Event factories/payload parsers',
            'real HitPreCrit/HitPostCrit/PostHit shared body 4a6f165c, AnimationStart/End 4a6f0af0/4a6f07ec, ModExpires 4a6f10d8',
            'real EveryFrame 4a6f0df4, signed 64-bit remainder, namespace hash lookup/insertion/rehash 4a40e614/4a40e7c4, animation name/template matcher 4a46bc84',
            'real OR fold 4a6f8f60, observed r2 boundaries and real Trigger destructor 4a6f8e18 after each list'],
        fixtures=['current actor/Move name and template fields, typed namespace payloads and owner identity; full ModelObject/Fight not constructed'],
        limitations=['isolated source Event records after genuine Set substitution, not activated whole Triggers',
            'Condition bodies are checked separately by perk-conditions; composed source queries/account-miss, modifier payload/application, rating and full C++ runtime destructors remain',
            'missing required original pointer payloads rejected safely in C; namespace insertions are not rolled back on failure',
            'namespace trees/contexts borrowed, no concurrent/reentrant mutation; GUI lab unchanged, stage 2 and full game incomplete'])
    suffix='-hardfp' if args.hard_float else '';(ROOT/'build/recovery'/('perk-events'+suffix+'-validation.json')).write_text(json.dumps(report,indent=2)+'\n')
    print('PASS Events:',counts,flush=True)
if __name__=='__main__':main()
