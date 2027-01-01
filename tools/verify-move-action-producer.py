#!/usr/bin/env python3
"""Differential genuine ARM Actions/Trigger queue producer 0x4a488a00."""
import argparse
import ctypes as C
import hashlib
import importlib.util
import json
import os
import struct
import subprocess
import xml.etree.ElementTree as ET
from collections import Counter
from sf2_recovery import ROOT, INPUT, sha256, temp_path
from sf2_move_document import preprocess
from sf2_move_action_producer_oracle import OriginalMoveActionProducer, BOUNDARIES

loader = importlib.util.spec_from_file_location('producer', ROOT/'tools/verify-move-candidate-producer.py')
P = importlib.util.module_from_spec(loader)
loader.loader.exec_module(P)
F, T, require, alloc = P.F, P.T, P.require, P.alloc


def layouts(ptr):
    ty = P.layouts(ptr)
    U, V = C.c_uint32, ty['P']
    ty['Trigger'] = type('Trigger', (C.Structure,), {'_fields_': [
        ('events', V), ('event_count', U), ('conditions', V), ('condition_count', U), ('id', U)]})
    ty['Queue'] = type('Queue', (C.Structure,), {'_fields_': [('items', V), ('count', U), ('capacity', U)]})
    ty['ActionStats'] = type('ActionStats', (C.Structure,), {'_fields_': [
        (n,U) for n in ('player_skips','event_matches','condition_evals','queued',
                       'hit_type_writes','last_hit_type_kind','chained_key_resets')]})
    if ptr == 4:
        require((C.sizeof(ty['Trigger']),C.sizeof(ty['Queue']),C.sizeof(ty['ActionStats'])) == (20,12,28), 'Actions ARM32 layouts')
    return ty


def write_triggers(st, definitions):
    m, ty = st['m'], st['ty']
    arr, _, specs = P.write_portable_moves(st, definitions)
    trs = []
    for i,d in enumerate(definitions):
        pm = ty['ProdMove'].from_buffer_copy(m.read(arr+i*C.sizeof(ty['ProdMove']),C.sizeof(ty['ProdMove'])))
        trs.append(alloc(m, bytes(ty['Trigger'](pm.events,pm.event_count,pm.conditions,pm.condition_count,d['identity']))))
    return trs, specs


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--hard-float',action='store_true'); ap.add_argument('--report-name')
    args=ap.parse_args(); suffix='-hardfp' if args.hard_float else ''
    flags=[os.environ.get('CC','clang'),'-std=c11','-O2','-Wall','-Wextra','-Werror','-Wconversion',
           '-ffp-contract=off','-fno-fast-math','-I',str(ROOT/'engine/include')]
    sources=sorted((ROOT/'engine/src').glob('*.c'))
    lib=temp_path('libsf2-move-action-producer'+suffix+'.so')
    subprocess.run(flags+['-shared','-fPIC']+list(map(str,sources))+['-lm','-o',str(lib)],check=True)
    arm=ROOT/'build/recovery/armv6k'/('sf2-engine-hardfp.elf' if args.hard_float else 'sf2-animation-armv6k.elf')
    machines=[T.NativeMachine(C.CDLL(str(lib))),T.ArmMachine(arm)]
    tys=[layouts(m.ptr) for m in machines]
    o=OriginalMoveActionProducer()
    source=INPUT/'unpacked/files/assets/animations/moves.xml'; source_sha=sha256(source.read_bytes())
    root,_=preprocess(ET.parse(source).getroot())
    supported={'RoundStage','Keys','Player','Health','Operator','CurrentInterval','CurrentAnimation',
               'PhysicsFrameNumber','RoundResult','Bullets','Name','ModExists'}
    def supports(el):
        return el is None or all(c.tag in supported and (c.tag!='Operator' or supports(c)) for c in el)
    # Select whole Trigger definitions. No unsupported Conditions/Locks/Actions
    # are removed; Locks/Action payloads are preserved in source inventory and
    # remain outside this pre-indexed queue producer's read boundary.
    def selected(el):
        return supports(el.find('Conditions')) and all(e.tag != 'IntervalStart' for e in el.find('Events'))
    definitions=[el for el in root.find('Triggers') if selected(el)]
    corpus_count=len(definitions)
    excluded=[el.get('Name') for el in root.find('Triggers') if not selected(el)]
    fixture_xml=[
        '<Trigger Name="Dup"><Events><EveryFrame Player="Me"/><EveryFrame Player="Me"/></Events></Trigger>',
        '<Trigger Name="Players"><Events>'+''.join('<EveryFrame Player="'+p+'"/>' for p in ('Null','Me','Enemy','Parent','Child','Both'))+'</Events></Trigger>',
        '<Trigger Name="Keys"><Events><KeyPressed Player="Me"/></Events><Conditions><Keys><Key Button="Punch" Type="Tap"/></Keys></Conditions></Trigger>',
        '<Trigger Name="KeyFail"><Events><KeyPressed Player="Both"/></Events><Conditions><RoundStage Name="EndStance"/></Conditions></Trigger>',
        '<Trigger Name="Hit"><Events><Hit Player="Both"/></Events><Conditions><RoundStage Name="Fight"/></Conditions></Trigger>',
        '<Trigger Name="HitTyped"><Events><Hit Player="Both" Type="Block"/></Events><Conditions><RoundStage Name="EndStance"/></Conditions></Trigger>',
        '<Trigger Name="Strike"><Events><Strike Player="Both" Name="Fist"/></Events></Trigger>',
        '<Trigger Name="Relations"><Events><EveryFrame Player="Both"/></Events><Conditions><RoundStage Player="Parent" Name="Fight"/><RoundStage Player="Child" Name="Fight"/><Operator Player="Parent" Type="Or"><RoundStage Name="EndStance"/><RoundStage Name="Fight"/></Operator></Conditions></Trigger>',
        '<Trigger Name="Anim"><Events><AnimationEnd Name="$Move" Player="Me"/><AnimationStart Player="Both"/><KeyReleased Player="Enemy" Name="StanceIdle"/></Events></Trigger>',
        '<Trigger Name="Interval"><Events><IntervalEnd Player="Both" Type="Attack" Name="HitBox"/></Events></Trigger>',
        '<Trigger Name="Misc"><Events><RoundStageStart Player="Both" Name="Fight"/><Birth Player="Both"/><EveryFrame Player="Both"/></Events></Trigger>',
        '<Trigger Name="Mods"><Events><ModExpires Player="Both" Name="Bleed"/></Events><Conditions><ModExists Perk="PerkA" Name="Buff"/></Conditions></Trigger>',
    ]
    fixtures=[ET.fromstring(s) for s in fixture_xml]
    definitions+=fixtures
    parsed_ev=o.parse_events([el.find('Events') for el in definitions])
    wraps=[]
    for el in definitions:
        w=ET.Element('Transitions'); tr=ET.SubElement(w,'Transition')
        co=el.find('Conditions')
        if co is not None: tr.append(co)
        wraps.append(w)
    parsed_co=o.parse_all(wraps)
    defs=[]
    for i,el in enumerate(definitions):
        rec=parsed_co[i][0][0]; ptrs=parsed_ev[i][0]
        defs.append(dict(name=el.get('Name'),spec_ptrs=ptrs,specs=[o.read_spec(p) for p in ptrs],
            cond_rec=rec,conditions=o.read_record(rec)['conditions'],names=[],word_5c=0,word_80=0,identity=i+1))
    fix={d['name']:d for d in defs[corpus_count:]}
    # Preserve the earlier IntervalStart scope explicitly: a copied genuine
    # IntervalEnd object with only type+8 changed to 11, not a parser claim.
    twin=0x37000900; o.uc.mem_write(twin,bytes(o.uc.mem_read(fix['Interval']['spec_ptrs'][0],0x44)));o.put32(twin+8,11)
    defs.append(dict(fix['Interval'],name='IntervalStartTwin',spec_ptrs=[twin],specs=[o.read_spec(twin)],identity=len(defs)+1))
    # Unsupported trees are parsed genuinely and refused as whole lists in C.
    uns=[]
    for tag in ('Distance','Direction','Hit'):
        uns.append(ET.fromstring('<Transitions><Transition><Conditions><'+tag+'/></Conditions></Transition></Transitions>'))
    uns_parsed=o.parse_all(uns)
    def all_conditions(conditions):
        for c in conditions:
            yield c['address']
            yield from all_conditions(c['children'])
    stats=Counter(); coverage=set(); digest=hashlib.sha256()
    initial=dict(intervals=[],moves=[b'InitMove'],animations=[[b'old-me'],[b'old-enemy'],[b'old-parent'],[b'old-child']],physics=[0,0,0])
    parents=[1,None,None,None];children=[[2,3],[],[],[]];order=[0,1,0,3,2]
    rows=[P.encode_row(i,stage=2,check=0,anim_names=[b'StanceIdle']) for i in range(4)]
    groups=[[[(b'PerkA',b'Buff',b'ModFlag',0)]]]
    for active in (False,True):
        o.initialize(initial,0x12345678,4)
        for i in range(4):
            o.put32(o.obj(i)+0x2a4+0x7c,0)
            o.put32(o.obj(i)+0x2a4+0x84,0xffffffff)
            o.put32(o.obj(i)+0x2a4+0x88,0x1234)
        encoded=o.update_sources(rows,parents,children)
        if active:o.update_manager(groups,[])
        o.run_manager(order,active);o.reset_producer_arena(len(order));o.reset_queue()
        for d in defs:
            for sp in d['specs']:
                o.uc.mem_write(sp['address']+0x1c,o.prod_string(sp['type_name']))
                o.put32(sp['address']+4,0)
        tr_ptrs=[o.build_trigger(d['spec_ptrs'],d['cond_rec']) for d in defs]
        # Aliased Trigger pointer in the input bucket must enqueue repeatedly.
        bucket_indices=list(range(len(defs)))+[corpus_count,corpus_count]
        bucket=[tr_ptrs[i] for i in bucket_indices]
        arm_tr={p:i for i,p in enumerate(tr_ptrs)};arm_model={o.obj(i):i for i in range(4)}
        states=[]
        for m,ty in zip(machines,tys):
            st=P.setup_portable_state(m,ty,0x12345678,order,rows,parents,children,encoded,active,groups,[],{})
            trs,specs=write_triggers(st,defs)
            st.update(trs=trs,specs=specs,bucket=alloc(m,b''.join(trs[i].to_bytes(m.ptr,'little') for i in bucket_indices)))
            st['queue']=alloc(m,bytes(ty['Queue'](m.alloc(4096*m.ptr*2),0,4096)))
            for i in range(4):
                own=ty['Owned'].from_buffer_copy(m.read(st['objects'][i],C.sizeof(ty['Owned'])))
                own.context.ctx.direction=-1;m.write(st['objects'][i],bytes(own))
                pm=ty['ProdModel'].from_buffer_copy(m.read(st['pmodels'][i],C.sizeof(ty['ProdModel'])))
                pm.move_word_80=0x1234;m.write(st['pmodels'][i],bytes(pm))
            states.append(st)
        # EveryFrame source self/parent/last child/first child/NULL; duplicated
        # owner slot; no-target source Block; chained gate starts at zero;
        # every implemented event branch, mismatches and repeated updates.
        events=[dict(type=13,source=s,target=1,model_index=mi) for s,mi in ((0,0),(1,0),(3,0),(2,0),(None,0),(0,2),(3,3))]
        events += [dict(type=2,source=0,target=None,chained=c,model_index=0) for c in (1,1,0)]
        events += [dict(type=t,source=0,target=1,model_index=0,stage=2,interval=(b'HitBox',4),expired_name=b'Bleed') for t in (1,3,9,10,11,12,14,15,4,5,8,0,16)]
        for cr,sh,bl,tbl in ((0,0,1,0),(0,0,0,1),(1,0,0,1),(0,1,0,1),(1,1,0,0),(0,0,0,0)):
            events.append(dict(type=6,source=0,target=1,model_index=0,flags=(cr,sh,bl,tbl)))
        events.append(dict(type=7,source=0,target=1,model_index=0,flags=(1,1,0,0)))
        previous_count=0
        for ev in events:
            mi=ev['model_index'];oi=order[mi]
            cr,sh,bl,tbl=ev.get('flags',(0,0,0,0))
            o.set_model_hit_flags(0,cr,sh,bl);o.set_model_hit_flags(1,0,0,tbl)
            hit=dict(class_kind=2,parts=[(b'Fist',0,100)],physics_active=0,physics_frame=0,
                     animation_move=1,animation_start=0,animation_counter=0,critical=cr,shock=sh)
            if ev['type'] in (6,7): ev['hit']=hit
            o.set_model_hit_target_anim(1,0,0,1,0,0)
            # Snapshot every context, Conditions and spec except permitted link
            # and Hit Type writes. No Move fields belong to this branch.
            before=[bytes(o.uc.mem_read(o.obj(i)+0x2a4,0x104)) for i in range(4)]
            cond_objs={p:bytes(o.uc.mem_read(p,0x28)) for d in defs for p in all_conditions(d['conditions'])}
            addr=o.build_event(ev['type'],ev['source'],ev['target'],chained=ev.get('chained',0),stage=ev.get('stage',0),interval=ev.get('interval'),hit=ev.get('hit'),expired_name=ev.get('expired_name'))
            require(not o.run_actions(mi,oi,bucket,addr),'unexpected static guard')
            expected=[(arm_tr[a],arm_model[b]) for a,b in o.read_queue()]
            for p,b in cond_objs.items():require(bytes(o.uc.mem_read(p,len(b)))==b,'Trigger Conditions restored')
            for i,b in enumerate(before):
                after=bytes(o.uc.mem_read(o.obj(i)+0x2a4,0x104));allowed=set(range(0x7c,0x80))|{0xa8}
                require(all(x==y or k in allowed for k,(x,y) in enumerate(zip(b,after))),'Actions wrote Move context fields')
            for obs in o.cond_observations:
                if ev['type']==2 and ev.get('chained'):require(obs['keys_check']==0,'temporary chained gate');stats['chained_observations']+=1
                if ev['type']==6:
                    wanted=b'Critical|Shock' if cr and sh else b'Critical' if cr else b'Shock' if sh else b'Block' if bl else b''
                    require(obs['spec_type_name']==wanted,'Actions Block must read source model');coverage.add('HitType:'+wanted.decode());stats['hit_observations']+=1
            stats['producer_calls']+=1;stats['condition_evals']+=len(o.cond_observations);coverage.add('event:'+str(ev['type']))
            for st in states:
                m,ty=st['m'],st['ty']
                for i,fl in ((0,(cr,sh,bl)),(1,(0,0,tbl))):
                    pm=ty['ProdModel'].from_buffer_copy(m.read(st['pmodels'][i],C.sizeof(ty['ProdModel'])));pm.critical,pm.shock,pm.block=fl;m.write(st['pmodels'][i],bytes(pm))
                ep=P.write_portable_event(st,ev);sp=m.alloc(28)
                require(m.call('sf2_move_actions_produce','pupppupp',st['manager'],mi,st['pmodels'][oi],ep,st['bucket'],len(bucket),st['queue'],sp)==0,'portable Actions producer')
                q=ty['Queue'].from_buffer_copy(m.read(st['queue'],C.sizeof(ty['Queue'])))
                raw=m.read(q.items,q.count*m.ptr*2);actual=[]
                for off in range(0,len(raw),m.ptr*2):
                    a=int.from_bytes(raw[off:off+m.ptr],'little');b=int.from_bytes(raw[off+m.ptr:off+2*m.ptr],'little')
                    actual.append((st['trs'].index(a),st['pmodels'].index(b)))
                require(actual==expected,'Actions queue order/duplicates mismatch')
                cs=ty['ActionStats'].from_buffer_copy(m.read(sp,28))
                require(cs.condition_evals==len(o.cond_observations) and cs.event_matches==cs.condition_evals,'Trigger evaluation count')
                kind=(3 if cr and sh else 1 if cr else 2 if sh else 4 if bl else 0) if ev['type']==6 and o.cond_observations else 0
                require(cs.last_hit_type_kind==kind and cs.hit_type_writes==(len(o.cond_observations) if kind else 0),'Actions temporary Hit Type mismatch')
                require(cs.chained_key_resets==(len(o.cond_observations) if ev['type']==2 and ev.get('chained') else 0),'Actions gate reset count')
                require(cs.queued==len(expected)-previous_count,'Actions queue append count')
                for i in range(4):
                    pm=ty['ProdModel'].from_buffer_copy(m.read(st['pmodels'][i],C.sizeof(ty['ProdModel'])))
                    own=ty['Owned'].from_buffer_copy(m.read(st['objects'][i],C.sizeof(ty['Owned'])))
                    require(pm.event_link==o.read32(o.obj(i)+0x2a4+0x7c),'Actions event model link')
                    require(own.context.ctx.check==o.uc.mem_read(o.obj(i)+0x2a4+0xa8,1)[0],f'Actions chained gate restoration event={ev} model={i} ptr={m.ptr} got={own.context.ctx.check} arm={o.uc.mem_read(o.obj(i)+0x2a4+0xa8,1)[0]}')
                    require(own.context.ctx.direction==-1 and pm.move_word_80==0x1234,'Actions must retain direction/+0x88')
                    require(F.read_names(m,ty,own.context.ctx.moves)==[b'InitMove'],'Actions must retain Move names')
                for i,d in enumerate(defs):
                    for j,p in enumerate(d['spec_ptrs']):
                        ps=ty['ProdEventSpec'].from_buffer_copy(m.read(st['specs'][i]+j*C.sizeof(ty['ProdEventSpec']),C.sizeof(ty['ProdEventSpec'])))
                        back=o.read32(p+4);expected_back=next((st['objects'][k] for k in range(4) if back==o.obj(k)+0x2a4),0)
                        require(ps.linked_model==expected_back,'Trigger spec context backpointer')
                        require(m.read(ps.spec.type_name.data,ps.spec.type_name.length)==o.cpp_string(o.read32(p+0x1c),o.read32(p+0x20)),'Trigger Hit Type cleanup')
            previous_count=len(expected)
            digest.update(json.dumps([active,ev['type'],ev['source'],mi,expected],separators=(',',':')).encode())
        stats['queued_total']+=len(expected)
        # Explicit portable refusals and prefix storage contract.
        for st in states:
            m,ty=st['m'],st['ty'];ep=P.write_portable_event(st,dict(type=13,source=0,target=1))
            tp=alloc(m,st['trs'][corpus_count].to_bytes(m.ptr,'little'))
            q=alloc(m,bytes(ty['Queue'](0,0,0)))
            require(m.call('sf2_move_actions_produce','pupppupp',st['manager'],0,st['pmodels'][0],ep,tp,1,q,0)==5,'Actions capacity refusal');stats['capacity_refusals']+=1
            for idx in range(3):
                d=dict(fix['Dup'],conditions=o.read_record(uns_parsed[idx][0][0])['conditions'])
                tr,_=write_triggers(st,[d]);ta=alloc(m,tr[0].to_bytes(m.ptr,'little'))
                require(m.call('sf2_move_actions_produce','pupppupp',st['manager'],0,st['pmodels'][0],ep,ta,1,q,0)==6,'Actions unsupported Conditions');stats['unsupported_refusals']+=1
            require(m.call('sf2_move_actions_produce','pupppupp',0,0,st['pmodels'][0],ep,tp,1,q,0)==2,'Actions NULL manager');stats['structural_refusals']+=1
            own=ty['Owned'].from_buffer_copy(m.read(st['objects'][0],C.sizeof(ty['Owned'])));own.model.enemy=st['objects'][1];m.write(st['objects'][0],bytes(own))
            require(m.call('sf2_move_actions_produce','pupppupp',st['manager'],0,st['pmodels'][0],ep,tp,1,q,0)==6,'Actions Enemy refusal');stats['enemy_refusals']+=1
    # Missing named Attack part enters the real unverified static fallback.
    hit_missing=dict(hit,parts=[])
    strike_idx=next(i for i,d in enumerate(defs) if d['name']=='Strike')
    addr=o.build_event(7,0,1,hit=hit_missing)
    require(o.run_actions(0,0,[tr_ptrs[strike_idx]],addr),'missing Attack part must reach original static guard')
    stats['arm_static_guard_stops']+=1
    for st in states:
        m,ty=st['m'],st['ty']
        own=ty['Owned'].from_buffer_copy(m.read(st['objects'][0],C.sizeof(ty['Owned'])));own.model.enemy=0;m.write(st['objects'][0],bytes(own))
        ep=P.write_portable_event(st,dict(type=7,source=0,target=1,hit=hit_missing))
        ta=alloc(m,st['trs'][strike_idx].to_bytes(m.ptr,'little'))
        require(m.call('sf2_move_actions_produce','pupppupp',st['manager'],0,st['pmodels'][0],ep,ta,1,st['queue'],0)==6,'Actions missing part refusal')
        stats['missing_part_refusals']+=1
    missing={k:v for k,v in o.action_hits.items() if not v};require(not missing,f'missing ARM boundaries {missing}')
    require(sha256(source.read_bytes())==source_sha,'source unchanged')
    binary=temp_path('test-move-action-producer'+suffix)
    subprocess.run(flags+['-fsanitize=address,undefined','-fno-omit-frame-pointer','-g']+list(map(str,sources))+[str(ROOT/'engine/tests/test_move_action_producer.c'),'-lm','-o',str(binary)],check=True)
    subprocess.run([str(binary)],check=True)
    paths=['engine/include/sf2/move_action_producer.h','engine/src/move_action_producer.c','engine/tests/test_move_action_producer.c','engine/Makefile','tools/sf2_move_action_producer_oracle.py','tools/verify-move-action-producer.py','tools/verify-move-candidate-producer.py','tools/sf2_move_candidate_producer_oracle.py','docs/recovery/move-action-producer-arm-inspection.txt']
    report=dict(status='pass',hard_float=args.hard_float,arm_float_abi='hardfp' if args.hard_float else 'softfp',arm_elf_sha256=sha256(arm.read_bytes()),
        statistics=dict(sorted(stats.items())),coverage=sorted(coverage),corpus_triggers=corpus_count,fixture_triggers=len(defs)-corpus_count,excluded_whole_triggers=excluded,
        original_arm_boundaries={k:hex(v) for k,v in BOUNDARIES.items()},original_arm_hit_counts=o.action_hits,arm_boundaries_verified=len(BOUNDARIES),
        portable_arm32_layouts=dict(trigger=20,queue_item=8,queue=12,stats=28),original_functions_stubbed=False,original_arm_code_sha256=sha256(o.action_code),
        source_trigger_inventory={el.get('Name'):sha256(ET.tostring(el,encoding='utf-8')) for el in definitions[:corpus_count]},
        result_sha256=digest.hexdigest(),native_sanitizers='ASan + UBSan passed',source_files_unchanged=True,source_sha256=source_sha,
        implementation_sha256={p:sha256((ROOT/p).read_bytes()) for p in paths},limitations=[
            'No-enemy owned contexts; full Trigger/ModelObject lifecycle, registration/Locks/bucket creation, outer caller and MoveManager update remain open',
            'Complete selected Trigger Events/Conditions parsed; payload Actions remain source-backed opaque fixture data beyond this enqueue boundary, not executed',
            'Distance/Direction/Event Conditions and missing Attack part are unsupported; IntervalStart is an IntervalEnd copy with type+8=11',
            'Bounded caller-owned queue and borrowed stable owners/triggers/specs; no C++ ownership/allocation-failure or 3DS memory-budget proof; not integrated into fighter'])
    path=ROOT/'build/recovery'/(args.report_name or 'move-action-producer'+suffix+'-validation.json');path.write_text(json.dumps(report,indent=2)+'\n')
    print(f'PASS {dict(stats)}; {len(BOUNDARIES)} ARM boundaries; digest={digest.hexdigest()}',flush=True)

if __name__=='__main__':main()
