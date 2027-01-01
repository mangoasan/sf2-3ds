#!/usr/bin/env python3
"""Real Trigger predicates/folds/caller against native and ARM11 C subset."""
import argparse
import ctypes as C
import hashlib
import json
import os
import struct
import subprocess
import xml.etree.ElementTree as ET
from unicorn import UC_HOOK_CODE
from unicorn.arm_const import UC_ARM_REG_R0,UC_ARM_REG_R2
from sf2_recovery import ROOT,INPUT,Arm11Reader,sha256, temp_path
from sf2_trigger_oracle import OriginalTrigger,supported,portable_node

class Text(C.Structure):_fields_=[('data',C.c_void_p),('length',C.c_size_t)]
class Node(C.Structure):pass
Node._fields_=[(k,C.c_uint32) for k in ('kind','invert','player','value','parameter','selected')]+[('name',Text),('children',C.POINTER(Node)),('count',C.c_size_t),('filter',C.c_void_p)]
class Actor(C.Structure):_fields_=[(k,C.c_uint32) for k in ('enemy','stage','area')]
class Event(C.Structure):_fields_=[(k,C.c_uint32) for k in ('code','emitter','target','stage','namespace')]+[('namespace_name',Text)]
class Context(C.Structure):_fields_=[('actors',C.POINTER(Actor)),('count',C.c_size_t),('me',C.c_uint32),('event',C.POINTER(Event)),('mods',C.POINTER(Text)),('mod_count',C.c_size_t),('event_namespace',C.c_void_p),('conditions',C.c_void_p)]
class Filter(C.Structure):_fields_=[('namespace_name',Text),('animation',Text)]+[(k,C.c_uint32) for k in ('block','critical','shock','damage_min_bits','damage_max_bits','parent_perk')]
class Animation(C.Structure):_fields_=[('name',Text),('templates',C.POINTER(Text)),('count',C.c_size_t)]
class Entry(C.Structure):_fields_=[('key',Text),('kind',C.c_uint32),('word',C.c_uint32),('text',Text),('animation',C.POINTER(Animation))]
class Namespace(C.Structure):_fields_=[('entries',C.POINTER(Entry)),('count',C.c_size_t),('capacity',C.c_size_t)]

class Portable:
    def __init__(self,hard):
        self.flags=[os.environ.get('CC','clang'),'-std=c11','-Wall','-Wextra','-Werror','-Wconversion','-I',str(ROOT/'engine/include')]
        self.module=str(ROOT/'engine/src/perk_trigger.c')
        self.modules=[str(ROOT/'engine/src'/f'{name}.c') for name in ('perk_trigger','perk_interpreter','perk_numeric','perk_context','perk_queries')]
        path=temp_path('libsf2-perk-trigger.so')
        subprocess.run(self.flags+['-O2','-fno-fast-math','-ffp-contract=off','-shared','-fPIC']+self.modules+['-lm','-o',str(path)],check=True)
        self.native=C.CDLL(str(path))
        for fn in ['sf2_perk_trigger_events','sf2_perk_trigger_conditions']:
            getattr(self.native,fn).argtypes=[C.POINTER(Node),C.c_size_t,C.POINTER(Context),C.POINTER(C.c_uint32)]
        self.arm_path=ROOT/'build/recovery/armv6k'/('sf2-engine-hardfp.elf' if hard else 'sf2-animation-armv6k.elf')
        self.arm=Arm11Reader(self.arm_path)
    def run(self,spec,actors,me,event,mods,events,payload=None):
        keep=[];order=[];a=self.arm;cursor=0x10400000
        def alloc(raw):
            nonlocal cursor
            p=cursor;cursor=(cursor+len(raw)+15)&~15;a.uc.mem_write(p,raw);return p
        def text(value):
            raw=value.encode();b=C.create_string_buffer(raw);keep.append(b)
            return Text(C.addressof(b),len(raw)),[alloc(raw+b'\0'),len(raw)]
        def build(spec):
            ns=(Node*len(spec))();arm_addr=alloc(bytes(44*len(spec)))
            for i,d in enumerate(spec):
                n=ns[i];order.append((n,arm_addr+44*i))
                for k in ('kind','invert','player','value','parameter','selected'):setattr(n,k,d[k])
                raw=d['name'].encode();b=C.create_string_buffer(raw);keep.append(b);n.name=Text(C.addressof(b),len(raw));ptr=alloc(raw+b'\0')
                kids,kidptr=build(d['children']) if d['children'] else (None,0)
                n.children=kids;n.count=len(d['children'])
                fp=0
                if 'filter' in d:
                    f=Filter();fd=[]
                    for key in ('namespace_name','animation'):
                        native,words=text(d['filter'][key]);setattr(f,key,native);fd+=words
                    for key in ('block','critical','shock','damage_min_bits','damage_max_bits','parent_perk'):
                        setattr(f,key,d['filter'][key]);fd.append(d['filter'][key])
                    keep.append(f);n.filter=C.addressof(f);fp=alloc(struct.pack('<10I',*fd))
                a.uc.mem_write(arm_addr+44*i,struct.pack('<11I',n.kind,n.invert,n.player,n.value,n.parameter,n.selected,ptr,len(raw),kidptr,n.count,fp))
            keep.append(ns);return ns,arm_addr
        ns,np=build(spec)
        aa=(Actor*len(actors))(*(Actor(*v) for v in actors));ev=Event(*event,Text())
        # Setup mirrors current stage written by the original event target.
        aa[event[2]].stage=event[3]
        ns_name,ns_words=text(payload.get('namespace_name','') if payload else '')
        ev.namespace_name=ns_name
        ap=alloc(b''.join(struct.pack('<3I',v.enemy,v.stage,v.area) for v in aa));ep=alloc(struct.pack('<7I',*event,*ns_words))
        ms=(Text*len(mods))();amb=[]
        for i,m in enumerate(mods):
            raw=m.encode();b=C.create_string_buffer(raw);keep.append(b);ms[i]=Text(C.addressof(b),len(raw));amb.extend((alloc(raw+b'\0'),len(raw)))
        mp=alloc(struct.pack('<%dI'%len(amb),*amb)) if amb else 0
        nsp=0;nsmap=None
        if payload is not None:
            capacity=len(payload['entries'])+8;entries=(Entry*capacity)();entry_words=[]
            for i,(key,kind,word,value,animation) in enumerate(payload['entries']):
                kn,kw=text(key);tn,tw=text(value);anp=0
                if animation is not None:
                    aname,anwords=text(animation[0]);templates=(Text*len(animation[1]))();words=[]
                    for j,name in enumerate(animation[1]):
                        templates[j],ww=text(name);words+=ww
                    keep.append(templates);tp=alloc(struct.pack('<%dI'%len(words),*words)) if words else 0
                    an=Animation(aname,templates,len(templates));keep.append(an)
                    entries[i].animation=C.pointer(an);anp=alloc(struct.pack('<4I',*anwords,tp,len(templates)))
                entries[i].key=kn;entries[i].kind=kind;entries[i].word=word;entries[i].text=tn
                entry_words += kw+[kind,word]+tw+[anp]
            entry_words += [0]*(7*(capacity-len(payload['entries'])))
            esp=alloc(struct.pack('<%dI'%len(entry_words),*entry_words));nsmap=Namespace(entries,len(payload['entries']),capacity)
            nsp=alloc(struct.pack('<3I',esp,nsmap.count,capacity))
        cx=Context(aa,len(aa),me,C.pointer(ev),ms,len(ms),C.addressof(nsmap) if nsmap is not None else None,None);cp=alloc(struct.pack('<8I',ap,len(aa),me,ep,mp,len(ms),nsp,0));out=alloc(struct.pack('<I',999))
        result=C.c_uint32(999);fn='sf2_perk_trigger_events' if events else 'sf2_perk_trigger_conditions'
        status=getattr(self.native,fn)(ns,len(ns),C.byref(cx),C.byref(result));other=a.call(a.symbols[fn],np,len(ns),cp,out)
        native_selected=[n.selected for n,p in order if 4<=n.kind<=7];arm_selected=[a.read32(p+20) for n,p in order if 4<=n.kind<=7]
        if status or other or result.value!=a.read32(out) or native_selected!=arm_selected:
            raise RuntimeError(f'C/ARM differs {status}/{other}/{result.value}/{a.read32(out)}')
        if nsmap is not None:
            def native_text(t):return C.string_at(t.data,t.length).decode() if t.length else ''
            snap=[];asnap=[]
            for i in range(nsmap.count):
                entry=nsmap.entries[i];an=entry.animation
                snap.append([native_text(entry.key),entry.kind,entry.word,native_text(entry.text),
                    [native_text(an.contents.name),[native_text(an.contents.templates[j]) for j in range(an.contents.count)]] if an else None])
            for i in range(a.read32(nsp+4)):
                p=esp+28*i;ptr=a.read32(p+24)
                def arm_text(q):return bytes(a.uc.mem_read(a.read32(q),a.read32(q+4))).decode() if a.read32(q+4) else ''
                animation=[arm_text(ptr),[arm_text(a.read32(ptr+8)+8*j) for j in range(a.read32(ptr+12))]] if ptr else None
                asnap.append([arm_text(p),a.read32(p+8),a.read32(p+12),arm_text(p+16),animation])
            if sorted(snap)!=sorted(asnap):raise RuntimeError(f'Namespace C/ARM differs: {snap}/{asnap}')
            return result.value,native_selected,sorted(snap)
        return result.value,native_selected
    def sanitizers(self):
        path=temp_path('test-perk-trigger-sanitize')
        subprocess.run(self.flags+['-O1','-g','-fno-fast-math','-ffp-contract=off','-fsanitize=address,undefined','-fno-omit-frame-pointer']+self.modules+[str(ROOT/'engine/tests/test_perk_trigger.c'),'-lm','-o',str(path)],check=True)
        subprocess.run([str(path)],check=True)

def sig(nodes):
    return [[d['kind'],d['invert'],d['player'],d['value'] if d['kind']<=3 or d['kind']>=8 or d['kind'] in (5,7) else 0,d['parameter'],d['name'],sig(d['children'])] for d in nodes]

def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--hard-float',action='store_true');args=parser.parse_args()
    paths=[INPUT/'ShadowFight2.elf',INPUT/'unpacked/files/assets/perks.xml',INPUT/'unpacked/files/assets/internalSettings.xml']
    hashes={p:sha256(p.read_bytes()) for p in paths}
    original=OriginalTrigger();portable=Portable(args.hard_float);digest=hashlib.sha256()
    # Consume the actual parameter-expanded Trigger XML delivered by the real
    # Perk loader. In particular _Step must not accidentally become atoi(0).
    original.prepare(paths[1].read_bytes());original.load_cache()
    def element(record):
        tag,attrs,children=record
        n=ET.Element(tag,dict(attrs))
        for child in children:
            if child[0]!='#text':n.append(element(child))
        return n
    source=ET.Element('RuntimeTriggers')
    for triggers in original.loaded_triggers.values():
        for record in triggers:source.append(element(record))
    corpus=[];counts=dict(source_event_records=0,source_condition_records=0,lists=0,evaluations=0,predicate_calls=0,caller_cases=0,destructors=0,r2_boundaries=0)
    # Isolated source records test actual payload->predicate behavior, without
    # claiming that dropping other conditions would preserve a whole Trigger.
    for parent in source.iter():
        if parent.tag not in ('Events','Conditions'):continue
        for n in parent:
            if not supported(n,parent.tag=='Events'):continue
            counts['source_event_records' if parent.tag=='Events' else 'source_condition_records']+=1
            corpus.append(ET.fromstring('<Trigger><'+parent.tag+'>'+ET.tostring(n,encoding='unicode')+'</'+parent.tag+'></Trigger>'))
    fixtures=[
        '<Events/>','<Conditions/>',
        '<Events><Style/><Combo/><MagicCharged/><AreaEnter/><AreaExit/></Events>',
        '<Events><Style Not="1"/><Combo Not="1"/></Events>',
        '<Events><RoundStageStart Name="Fight"/><EveryFrame Step="0"/><AreaExit Player="Enemy"/></Events>',
        '<Events><PerkEventMagicCharged/><Unknown/><MagicCharged Player="Both"/></Events>',
        '<Conditions><InTheArea/><ModExists Name="Icon"/><RoundStage Name="Fight"/></Conditions>',
        '<Conditions><InTheArea Not="1"/><ModExists Name="Icon" Not="1"/></Conditions>',
        '<Conditions><Operator Type="Or"><ModExists Name="Icon"/><InTheArea/></Operator><ModExists Name="Icon"/></Conditions>',
        '<Conditions><Operator Type="And"><InTheArea Not="1"/><ModExists Name="Icon"/></Operator></Conditions>',
        '<Conditions><Operator><ModExists Name="Icon"/><InTheArea/></Operator></Conditions>',
        '<Conditions><Operator Type="Or"/><Operator Type="And"/></Conditions>',
        '<Conditions><RoundStage Player="Enemy" Name="StartStance"/><ModExists Player="Enemy" Name="Icon"/></Conditions>',
        '<Conditions><RoundStage Player="Both"/><InTheArea Player="Both"/></Conditions>',
        '<Conditions><ModExists Name=""/><ModExists Name="Icon" Not="-1"/></Conditions>',
    ]
    # The two dropped event names in fixture 5 are intentional actual-factory
    # behavior. They are not silently classified as ordinary code predicates.
    corpus += [ET.fromstring('<Trigger>'+s+'</Trigger>') for s in fixtures]
    for index,xml in enumerate(corpus):
        spec=[[portable_node(n,group=='Events') for n in xml.find(group) if supported(n,group=='Events')] if xml.find(group) is not None else [] for group in ('Events','Conditions')]
        actual_sig=original.build(xml)
        if actual_sig!=[sig(v) for v in spec]:raise RuntimeError(f'Original parsed payload differs {ET.tostring(xml)}: {actual_sig}/{[sig(v) for v in spec]}')
        # Vary identity filters, nonboolean raw byte, round stage, same saved r2
        # modifier vector after earlier predicates, and source-player selection.
        for j in range(12):
            actors=[(1,1,[0,1,2,165,255][j%5]),(0,3,[255,165,2,1,0][j%5])]
            event=([1,2,3,4,8,12,13][j%7],j%2,(j//2)%2,[0,1,2,3][j%4],j%2)
            def mod_names(nodes):
                return [d['name'] for d in nodes if d['kind']==6]+[n for d in nodes for n in mod_names(d['children'])]
            matching=mod_names(spec[1]) or ['Icon']
            mods=[[],matching,['x']+matching+matching,[''],[m.lower()+'?' for m in matching]][j%5];me=j%2
            for events in (True,False):
                original.setup(actors,me,event,mods)
                expected,trace,selected,registers=original.run(events)
                result,nselected=portable.run(spec[0 if events else 1],actors,me,event,mods,events)
                if events:selected=[] # event subset has no condition children
                if (result,nselected)!=(expected,selected):
                    raise RuntimeError(f'Predicate mismatch #{index}/{j}/{events}: {(expected,selected)}/{(result,nselected)}')
                if events:
                    for k,(pred,r2) in enumerate(registers):
                        if r2!=(0x13579bdf if k==0 else (1 if original.uc.mem_read(original.nodes[registers[k-1][0]][0]+4,1)[0]==0 else 0)):
                            raise RuntimeError(f'Events r2 chain changed: {registers}')
                elif any(r2!=0x10051000 for pred,r2 in registers):raise RuntimeError(f'Conditions r2 not restored: {registers}')
                counts['r2_boundaries']+=len(registers);counts['predicate_calls']+=len(trace);counts['evaluations']+=1
                digest.update(json.dumps([index,j,events,result,nselected,trace]).encode())
        original.call(0x4a6f8e18,original.trigger);counts['destructors']+=1;counts['lists']+=1
        if (index+1)%100==0:print(f'Trigger runtime: {index+1}/{len(corpus)}',flush=True)
    # Real caller: cached candidates/pending-modifier inputs are fixtures;
    # actual Events/Conditions and bodies run, only final action dispatch sinks.
    xml=ET.fromstring('<Trigger><Events><Style/></Events><Conditions><InTheArea/><ModExists Name="Icon"/></Conditions></Trigger>')
    original.build(xml)
    for forced in (False,True):
        for enabled in (False,True):
            for code in (3,4):
                for area in (0,165):
                    original.setup([(1,2,area),(0,3,1)],0,(code,0,0,2,0),['Icon'])
                    result,calls,trace=original.caller(code,forced,enabled)
                    applied='0x4a700298' if forced else '0x4a6ff9f0'
                    want=enabled and area!=0 and (forced or code==3)
                    if result!=1 or (applied in calls)!=want:raise RuntimeError(f'Caller differs: {forced}/{enabled}/{code}/{area}: {calls}/{trace}')
                    if forced and any(original.nodes[i][1]<=3 for i,r2 in trace):raise RuntimeError('Forced caller evaluated Events')
                    counts['caller_cases']+=1;digest.update(json.dumps([forced,enabled,code,area,calls]).encode())
    portable.sanitizers()
    files=['tools/verify-perk-trigger.py','tools/sf2_trigger_oracle.py','engine/src/perk_trigger.c','engine/include/sf2/perk_trigger.h','engine/tests/test_perk_trigger.c','engine/Makefile','tools/check-engine.py','tools/audit-engine-checkpoint.py']
    import sys
    files += [p.relative_to(ROOT).as_posix() for p in (ROOT/'engine/include/sf2').glob('*.h')]
    files += [__import__('pathlib').Path(m.__file__).relative_to(ROOT).as_posix() for m in list(sys.modules.values()) if getattr(m,'__file__',None) and __import__('pathlib').Path(m.__file__).parent==ROOT/'tools']
    for p,h in hashes.items():
        if sha256(p.read_bytes())!=h:raise RuntimeError('Original resource changed')
    report=dict(status='passed',**counts,result_sha256=digest.hexdigest(),arm_float_abi='hardfp' if args.hard_float else 'softfp',armv6k_elf_sha256=sha256(portable.arm_path.read_bytes()),native_sanitizers='ASan + UBSan passed',
        source_hashes={p.relative_to(ROOT).as_posix():h for p,h in hashes.items()},implementation_sha256={f:sha256((ROOT/f).read_bytes()) for f in set(files)},
        original_execution=['real 4a6f93d4 parser, 4a6efbbc/4a6eb734 factories and payload parsers','real generic code/area events, RoundStageStart, Step=0 EveryFrame; InTheArea raw byte, RoundStage, empty-Namespace ModExists, recursive Operator','real 4a6f8f60/4a6f8fd4 folds, observed r2 at real predicate entries, real 4a700814 caller, real 4a6f8e18 destructor'],
        fixtures=['typed live actor fields; full ModelObject/Fight not constructed','caller candidate selection, prior-modifier lookup, namespace lookup and post-predicate action application explicitly adapted'],
        limitations=['this regression corpus retains the first Trigger subset; additional Events are checked separately by perk-events','EveryFrame Step!=0 is covered by perk-events; additional Condition kinds and nonempty Namespace are checked separately by perk-conditions','source records isolated; this does not activate whole source Triggers or their Actions','C borrows stable trees; complete C++ Perk/Trigger/modifier destructors and rating/application remain','GUI lab unchanged; stage 2 and full game incomplete'])
    suffix='-hardfp' if args.hard_float else '';(ROOT/'build/recovery'/('perk-trigger'+suffix+'-validation.json')).write_text(json.dumps(report,indent=2)+'\n')
    print('PASS Trigger subset:',counts,flush=True)
if __name__=='__main__':main()
