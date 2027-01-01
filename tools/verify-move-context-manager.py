#!/usr/bin/env python3
"""No-enemy MoveManager context caller, real embedded contexts -> predicates."""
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
from unicorn import UC_HOOK_MEM_WRITE
from sf2_recovery import ROOT, INPUT, sha256, temp_path
from sf2_move_document import preprocess
from sf2_move_context_manager_oracle import OriginalMoveContextManager, BOUNDARIES, BASE, MANAGER
from sf2_move_context_animation_oracle import META

loader=importlib.util.spec_from_file_location('fight',ROOT/'tools/verify-move-context-fight.py')
F=importlib.util.module_from_spec(loader);loader.loader.exec_module(F)
T=F.T;require=F.require;alloc=F.alloc


def layouts(ptr):
    ty=F.layouts(ptr);P=ty['P'];U=C.c_uint32
    ty['Owned']=type('Owned',(C.Structure,),{'_fields_':[('model',ty['Model']),('context',ty['Prepared']),('storage',ty['Storage']),('actor',U)]})
    ty['Manager']=type('Manager',(C.Structure,),{'_fields_':[('models',P),('model_count',U),('contexts',P),('count',U),('capacity',U)]})
    if ptr==4:require((C.sizeof(ty['Owned']),C.sizeof(ty['Manager']),ty['Owned'].context.offset)==(504,20,140),'manager ARM32 layouts')
    return ty


def frame(m,ip):
    raw=m.read(ip+3648,1844);counts=struct.unpack_from('<4I',raw,1800)
    return [list(struct.unpack_from('<'+'I'*counts[k],raw,k*600)) for k in range(3)]+[counts[3],list(struct.unpack_from('<6I',raw,1816)),raw[1840]]


def metadata(m,ip,i):
    for off,orig,orient in ((1804,0x24,i),(3648,0x68,255-i)):
        m.write(ip+off+1816,struct.pack('<6I',*range(11+orig,17+orig)))
        m.write(ip+off+1840,bytes([orient]))


def compare(state,i,oracle,chosen,before):
    m,ty=state['m'],state['ty'];dest=state['objects'][i]+ty['Owned'].context.offset
    got=ty['Prepared'].from_buffer_copy(m.read(dest,C.sizeof(ty['Prepared'])))
    oracle.CTX=oracle.obj(i)+0x2a4
    expected=bytes(oracle.uc.mem_read(oracle.CTX,oracle.CTX_SIZE))
    word=lambda off:struct.unpack_from('<I',expected,off)[0]
    sint=lambda u:u if u<0x80000000 else u-0x100000000
    require(got.ctx.keys==dest+ty['Prepared'].key_view.offset,'embedded key_view ownership')
    for k,off in (('stage',0xa4),('end',0x80),('health',0x9c),('max',0xa0),('phys_frame',0xb0)):
        require(getattr(got.ctx,k)&0xffffffff==word(off),'caller scalar '+k)
    for k,off in (('check',0xa8),('player',0xa9),('over',0xb8),('won',0xb9)):require(getattr(got.ctx,k)==expected[off],'caller byte '+k)
    require(list(got.ctx.physics)==list(expected[0xac:0xaf]),'physics bytes')
    require(list(got.ctx.bullets)==[sint(word(0xfc)),sint(word(0x100))],'bullets')
    require(list(got.signs)==[sint(word(o)) for o in (0x8c,0x90,0x94,0x98)],'signed orientations')
    require(list(got.frames)==[word(o) for o in (0x6c,0x74,0x70,0x78)],'relation frames')
    require((got.storage,*got.variables,got.ranged,got.remaining,got.enemy,got.kind)==(word(0xbc),word(0xc0),word(0xc4),sint(word(0xf8)),sint(word(0xb4)),expected[0xaa],expected[0xab]),'remaining fields')
    require(got.ctx.intervals==state['intervals'][i] and got.ctx.count==len(state['rows'][i]['intervals']),'own intervals')
    parent=chosen[2]
    require(list(got.related)==[0,state['intervals'][parent] if parent is not None else 0],'related intervals')
    require(list(got.counts)==[0,len(state['rows'][parent]['intervals']) if parent is not None else 0],'related counts')
    for k in range(4):
        require(F.read_names(m,ty,got.ctx.animations[k])==oracle.names(k),'model-owned retained names')
        wanted=struct.unpack_from('<5I',expected,META[k]);data=got.data[k]
        require((data.a,data.c)==(wanted[0],wanted[2]),'animation words')
        require((data.b,data.d)==(before.data[k].b,before.data[k].d),'reserved metadata')
        require(data.ref==(wanted[4] if chosen[k] is not None else before.data[k].ref),'embedded storage retaining')
    active=[oracle.descriptions(o) for o in (0xc8,0xd4)]
    retired=[oracle.descriptions(o) for o in (0xe0,0xec)]
    for k in (0,1):
        require(F.read_descriptions(m,ty,got.active[k])==active[k],'active descriptions')
        require(F.read_descriptions(m,ty,got.retired[k])==retired[k],'retired descriptions')
        require(F.read_mods(m,ty,got.ctx.mods[k])==[x[:2] for x in active[k]],'ModExists projection')
    for k in ('moves','reserved','direction','key_pad','model_name','player_pad','round_pad'):
        a,b=getattr(got.ctx,k),getattr(before.ctx,k)
        require(bytes(a)==bytes(b) if isinstance(a,(C.Array,C.Structure)) else a==b,'unwritten '+k)
    require(bytes(got.reserved)==bytes(before.reserved),'reserved prepared')
    want=oracle.read_info(oracle.obj(i)+0x564)
    original=want+[list(struct.unpack('<6I',oracle.uc.mem_read(oracle.obj(i)+0x588,24))),oracle.uc.mem_read(oracle.obj(i)+0x5a4,1)[0]]
    require(frame(m,state['inputs'][i])==original,'per-model published input')
    for field,values in zip(('tap','hold','release'),want[:3]):
        view=getattr(got.key_view,field)
        require(view.count==len(values) and list(struct.unpack('<'+'I'*view.count,m.read(view.items,view.count*4)))==values,'stable key view')
    require(got.key_view.disjoint==want[3] and got.ctx.orientation==original[-1],'published metadata')
    return got,expected,active,retired


def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--hard-float',action='store_true');parser.add_argument('--report-name');args=parser.parse_args()
    suffix='-hardfp' if args.hard_float else ''
    flags=[os.environ.get('CC','clang'),'-std=c11','-O2','-Wall','-Wextra','-Werror','-Wconversion','-ffp-contract=off','-fno-fast-math','-I',str(ROOT/'engine/include')]
    sources=sorted((ROOT/'engine/src').glob('*.c'));lib=temp_path('libsf2-move-context-manager'+suffix+'.so')
    subprocess.run(flags+['-shared','-fPIC']+list(map(str,sources))+['-lm','-o',str(lib)],check=True)
    arm=ROOT/'build/recovery/armv6k'/('sf2-engine-hardfp.elf' if args.hard_float else 'sf2-animation-armv6k.elf')
    machines=[T.NativeMachine(C.CDLL(str(lib))),T.ArmMachine(arm)]
    oracle=OriginalMoveContextManager()
    moves=INPUT/'unpacked/files/assets/animations/moves.xml';source_sha=sha256(moves.read_bytes())
    root,_=preprocess(ET.parse(moves).getroot());source_names=[x.get('Name').encode() for x in root.find('Moves')]
    corpus=[x.find('Events') for x in root.find('Moves') if x.find('Events') is not None]
    fixture=ET.Element('Events')
    for player in ('Me','Enemy','Parent','Child','Both','Null'):
        for name in ('','UpperCut','$Move'):
            for negate in ('0','1'):ET.SubElement(fixture,'AnimationEnd',Player=player,Name=name,Not=negate)
    specs=[]
    for elem,(pointers,_) in zip(corpus+[fixture],oracle.parse_events(corpus+[fixture])):
        specs.extend(oracle.read_spec(p) for child,p in zip(elem,pointers) if child.tag in ('KeyReleased','AnimationStart','AnimationEnd'))
    conditions=ET.Element('Conditions')
    for player in ('Me','Enemy','Both'):
        for name in ('Flag','','A\u00e9'):
            for negate in ('0','1'):ET.SubElement(conditions,'ModExists',Player=player,Perk='PerkA',Name=name,Not=negate)
    wrapped=ET.Element('Transitions')
    for co in conditions:
        tr=ET.SubElement(wrapped,'Transition');ls=ET.SubElement(tr,'Conditions');ls.append(co)
    mods=[oracle.read_record(p)['conditions'][0] for p in oracle.parse_all([wrapped])[0][0]]
    initial=dict(intervals=[],moves=[b'UpperCut',b''],animations=[[b'old-me'],[b'old-enemy'],[b'old-parent'],[b'old-child']],physics=[0,0,0])
    orders=[[],[0],[3,1,3,0,2,3],[2,2],[],[1,0,1],[0,1,2,3],[3],[2,0,2,1,3,0,3],[],[1,1,0],[0,3,2,1]]
    stats=Counter();coverage=set();digest=hashlib.sha256()
    for scenario in range(18):
        key=(0,0x12345678,0xffffffff)[scenario%3];reserve=(0,2,8)[scenario%3]
        oracle.initialize(initial,key,reserve)
        states=[]
        for m in machines:
            m.reset();ty=layouts(m.ptr)
            objects=[m.alloc(C.sizeof(ty['Owned'])) for _ in range(4)];inputs=[m.alloc(5512) for _ in range(4)]
            for i,op in enumerate(objects):
                obj=ty['Owned']();_,raw=T.put_context(m,initial)
                prepared=ty['Prepared'].from_buffer_copy(raw+b'\xa5'*(C.sizeof(ty['Prepared'])-len(raw)))
                for k in (0,1):
                    texts=[b'old-perk',b'old-action',b'old-third']
                    descriptions=alloc(m,b''.join(bytes(F.text(m,ty['Text'],t)) for t in texts))
                    prepared.active[k]=type(prepared.active[k])(descriptions,1)
                    prepared.retired[k]=type(prepared.retired[k])(descriptions,1)
                    prepared.ctx.mods[k]=ty['List'](alloc(m,b''.join(bytes(F.text(m,ty['Text'],t)) for t in texts[:2])),1)
                obj.context=prepared;obj.actor=i
                obj.storage=ty['Storage'](m.alloc(C.sizeof(ty['Desc'])*16),16,m.alloc(C.sizeof(ty['Desc'])*16),16,m.alloc(C.sizeof(ty['Text'])*32),16)
                m.write(op,bytes(obj));m.call('sf2_input_history_init','p',inputs[i]);metadata(m,inputs[i],i)
            slots=m.alloc(m.ptr*max(1,reserve));manager=alloc(m,ty['Manager'](0,0,slots if reserve else 0,0,reserve))
            states.append(dict(m=m,ty=ty,objects=objects,inputs=inputs,manager=manager))
        for step,order in enumerate(orders):
            active=(scenario+step)%3!=0
            parents=[(None,(i+1)%4,i)[(scenario+step+i)%3] for i in range(4)]
            children=[([],[(i+2)%4],[(i+2)%4,i,(i+3)%4],[(i+1)%4,(i+1)%4])[(scenario+step+i)%4] for i in range(4)]
            rows=[]
            for i in range(4):
                n=scenario*48+step*4+i
                mode=(step+i)%5
                rows.append(dict(words=[n,0xffffffff-n],remaining_bits=(0x3fc00000,0xbfc00000,0x7f800000,0x7fc00000)[n%4],stage=(1,2,3,7)[n%4],check=(0,1,2,255)[n%4],bullets=[n,-n],max_bits=0x42c80000,end=n%5,won=n%4,over=(n+1)%4,player=(0,1,2,255)[n%4],health_bits=(0,0x42480000,0x80000000,0x7fc12345)[n%4],ranged=(None,b'NoRanged',b'NoRanged\0')[n%3],latch=(0,1,2,255)[n%4],sign=(-128,-1,0,1,127)[n%5],frame=n+1,active=1 if mode in (0,1) else 0,physics_frame=-n,physics_names=[source_names[n%len(source_names)],b'A\0B'] if mode==0 else [],move_names=[] if mode==2 else [b'UpperCut',source_names[n%len(source_names)]] if mode==3 else None,intervals=[(b'Attack',4)] if n%2 else []))
            encoded=oracle.update_sources(rows,parents,children)
            groups=[[[ (b'PerkA',b'Flag',b'ModFlag',i),(b'PerkA',b'',b'ModVariable',(i+1)%4)] for i in range(4)], [[(b'PerkA',b'A\xc3\xa9',b'ModFlag',0),(b'PerkA',b'Flag',b'ModFlag',0)]]]
            retired=[(b'PerkA',b'Flag',b'Ignored',i) for i in (3,1,3,0)] if step%3 else []
            oracle.update_manager(groups if step%4 else [],retired)
            for i in range(4):
                operation='press' if step%2==0 else 'tick';keycode=13+(step+i)%4
                oracle.call(0x4a48d354 if operation=='press' else 0x4a48d124,oracle.obj(i)+0x4fc,*((keycode,) if operation=='press' else ()))
                for st in states:st['m'].call('sf2_input_history_'+operation,'pup' if operation=='press' else 'p',st['inputs'][i],*((keycode,st['m'].alloc(8)) if operation=='press' else ()))
            old_begin=oracle.read32(MANAGER+0x3c);old_capacity=(oracle.read32(MANAGER+0x44)-old_begin)//4
            old_slots=bytes(oracle.uc.mem_read(old_begin,old_capacity*4)) if old_capacity else b''
            pointers,capacity,events=oracle.run_manager(order,active)
            require(capacity==max(old_capacity,len(order)),'original reserve growth after reset')
            if len(order)<=old_capacity:
                require(oracle.read32(MANAGER+0x3c)==old_begin,'original reserve pointer retained')
                require(bytes(oracle.uc.mem_read(old_begin+len(order)*4,(old_capacity-len(order))*4))==old_slots[len(order)*4:],'original unused vector tail changed')
            require(pointers==[oracle.obj(i)+0x2a4 for i in order],'original embedded context vector')
            calls=[e for e in events if e[0]=='call' and e[1] in ('manager_prepare','context_resize','embedded_context','prepare')]
            require([e[1] for e in calls]==['manager_prepare','context_resize']+[x for i in order for x in ('embedded_context','prepare')],'caller order')
            require(calls[0][2]==MANAGER and calls[1][2]==MANAGER+0x3c and calls[1][4]==len(order),'resize arguments')
            require(oracle.slot_snapshots==[[oracle.obj(i)+0x2a4 for i in order[:k+1]]+[0]*(len(order)-k-1) for k in range(len(order))],'store embedded context before each preparation')
            require([e[2] for e in calls if e[1]=='embedded_context']==[oracle.obj(i) for i in order],'getter model order')
            require([e[2:] for e in calls if e[1]=='prepare']==[(MANAGER,oracle.obj(i)+0x2a4,oracle.obj(i)) for i in order],'preparer embedded arguments')
            stats['caller_runs']+=1;stats['preparations']+=len(order);stats['duplicate_preparations']+=len(order)-len(set(order));stats['empty_runs']+=not order
            coverage.add(('fight' if active else 'detached')+':'+str(len(order)))
            for st in states:
                m,ty=st['m'],st['ty'];before=[];intervals=[]
                for i,op in enumerate(st['objects']):
                    owned=ty['Owned'].from_buffer_copy(m.read(op,C.sizeof(ty['Owned'])));before.append(owned.context)
                    r=rows[i];obj=ty['Model']();obj.names.physics=F.names(m,ty,r['physics_names']);obj.names.active=r['active'];obj.names.move=alloc(m,F.names(m,ty,r['move_names'])) if r['move_names'] is not None else 0
                    obj.names.reference=oracle.obj(i)+0x3f8;obj.names.words[:]=r['words']
                    raw=b''.join(bytes(F.text(m,ty['Text'],t))+struct.pack('<I',kind)+bytes(-(C.sizeof(ty['Text'])+4)%m.ptr) for t,kind in r['intervals'])
                    obj.intervals=alloc(m,raw) if raw else 0;obj.count=len(r['intervals']);intervals.append(obj.intervals)
                    obj.input=st['inputs'][i];obj.parent=st['objects'][parents[i]] if parents[i] is not None else 0
                    obj.children=alloc(m,b''.join(st['objects'][j].to_bytes(m.ptr,'little') for j in children[i])) if children[i] else 0;obj.child_count=len(children[i])
                    obj.storage=oracle.obj(i)+0x170;obj.variables=oracle.obj(i)+0x1160;obj.ranged=F.text(m,ty['Text'],r['ranged'] or b'');obj.present=r['ranged'] is not None
                    obj.health[:]=struct.unpack('<2I',encoded[i]);obj.key=key;obj.initialized=1;obj.kind=1
                    for k,v in (('sign','sign'),('latch','latch'),('frame','frame'),('physics_frame','physics_frame'),('stage','stage'),('end','end'),('max','max_bits'),('remaining','remaining_bits'),('player','player'),('check','check'),('over','over'),('won','won')):setattr(obj,k,r[v])
                    obj.bullets[:]=r['bullets'];m.write(op,bytes(obj))
                st['intervals']=intervals;st['rows']=rows
                man=ty['Manager'].from_buffer_copy(m.read(st['manager'],C.sizeof(ty['Manager'])));man.models=alloc(m,b''.join(st['objects'][i].to_bytes(m.ptr,'little') for i in order));man.model_count=len(order)
                if len(order)>man.capacity:
                    # Bounded capacity failure before writes, then caller supplies a larger reserve.
                    m.write(st['manager'],bytes(man));snap=[m.read(p,C.sizeof(ty['Owned'])) for p in st['objects']];raw=bytes(man)
                    require(m.call('sf2_move_context_manager_prepare','pp',st['manager'],0)==5,'bounded vector capacity refusal')
                    require(m.read(st['manager'],len(raw))==raw and snap==[m.read(p,len(v)) for p,v in zip(st['objects'],snap)],'capacity refusal modified state')
                    stats['capacity_refusals']+=1;man.contexts=m.alloc(m.ptr*capacity);man.capacity=capacity
                unused=m.read(man.contexts+len(order)*m.ptr,(man.capacity-len(order))*m.ptr) if man.capacity else b''
                m.write(st['manager'],bytes(man));source_start=m.cursor;perks=F.put_manager(m,ty,groups if step%4 else [],retired) if active else 0
                graph_start=m.base+source_start if m.ptr==8 else source_start
                graph_end=m.base+m.cursor if m.ptr==8 else m.cursor
                source_graph=m.read(graph_start,graph_end-graph_start)
                original_models=[m.read(p,C.sizeof(ty['Model'])) for p in st['objects']]
                writes=[];hook=None
                if m.ptr==4:
                    def trace(uc,access,a,n,v,_):writes.append((a,n,v))
                    hook=m.arm.uc.hook_add(UC_HOOK_MEM_WRITE,trace,begin=min(st['objects']),end=max(st['objects'])+C.sizeof(ty['Owned'])-1)
                try:require(m.call('sf2_move_context_manager_prepare','pp',st['manager'],perks)==0,'valid caller refused')
                finally:
                    if hook is not None:m.arm.uc.hook_del(hook)
                require(source_graph==m.read(graph_start,len(source_graph)),'portable manager source graph changed')
                got_man=ty['Manager'].from_buffer_copy(m.read(st['manager'],C.sizeof(ty['Manager'])))
                require(m.read(man.contexts+len(order)*m.ptr,len(unused))==unused,'portable unused vector tail changed')
                require(got_man.count==len(order) and got_man.capacity==man.capacity and got_man.contexts==man.contexts,'vector size/reserve retention')
                got_pointers=[int.from_bytes(m.read(man.contexts+k*m.ptr,m.ptr),'little') for k in range(len(order))]
                require(got_pointers==[st['objects'][i]+ty['Owned'].context.offset for i in order],'model-owned context vector')
                if m.ptr==4:
                    observed=[a-ty['Owned'].context.offset-ty['Prepared'].signs.offset for a,n,v in writes if any(a==p+ty['Owned'].context.offset+ty['Prepared'].signs.offset for p in st['objects'])]
                    require(observed==[st['objects'][i] for i in order],'duplicate preparation order')
                require(original_models==[m.read(p,len(raw)) for p,raw in zip(st['objects'],original_models)],'model source views changed')
                for i in range(4):
                    if i in order:compare(st,i,oracle,[i,None,parents[i],children[i][-1] if children[i] else None],before[i])
                    else:require(m.read(st['objects'][i]+ty['Owned'].context.offset,C.sizeof(ty['Prepared']))==bytes(before[i]),'unselected context changed')
                st['before']=before
            # Use owned contexts directly as downstream predicate inputs; no copied/prepared replies.
            for i in dict.fromkeys(order):
                oracle.CTX=oracle.obj(i)+0x2a4
                _,expected,ac,rc=compare(states[0],i,oracle,[i,None,parents[i],children[i][-1] if children[i] else None],states[0]['before'][i])
                digest.update(expected[0x80:0xbc]+expected[0xf8:0x104]);digest.update(repr((ac,rc,[oracle.names(k) for k in range(4)])).encode())
                selected=[specs[(scenario*48+step*4+i)%len(specs)]]
                if scenario==17 and step==11 and i==0:selected+=specs
                for spec in selected:
                    for parent in (0,1):
                        value=oracle.match_prepared(spec,parent)
                        for st in states:
                            m,ty=st['m'],st['ty'];dest=st['objects'][i]+ty['Owned'].context.offset
                            sp=alloc(m,T.put_text(m,spec['name'])+T.put_text(m,spec['type_name'])+struct.pack('<IIi4B',spec['type'],spec['player'],0,spec['negate'],0,0,0))
                            ep=alloc(m,T.pack_struct([('P',0),('I',spec['type']),('i',0),('I',0)],m.ptr));out=m.alloc(4)
                            require(m.call('sf2_move_event_match_context','pppup',sp,ep,dest,parent,out)==0 and m.read(out,4)==struct.pack('<I',value),'caller -> animation matcher')
                        stats['animation_matches']+=1;stats['animation_true']+=value;digest.update(struct.pack('<I',value))
                for co in mods:
                    value=oracle.eval_condition(co)['value']
                    for st in states:
                        m,ty=st['m'],st['ty'];out=m.alloc(4);dest=st['objects'][i]+ty['Owned'].context.offset
                        require(m.call('sf2_move_condition_eval','ppp',T.put_condition(m,co),dest,out)==0 and m.read(out,4)==struct.pack('<I',value),'caller -> ModExists')
                    stats['mod_matches']+=1;stats['mod_true']+=value;digest.update(struct.pack('<I',value))
            digest.update(bytes(order)+struct.pack('<II',capacity,active))
        for st in states:
            m,ty=st['m'],st['ty'];mp=st['objects'][0];raw=m.read(mp,C.sizeof(ty['Model']))
            first=ty['Model'].from_buffer_copy(m.read(st['objects'][3],C.sizeof(ty['Model'])));first.parent=first.children=first.child_count=0;m.write(st['objects'][3],bytes(first))
            man=ty['Manager'].from_buffer_copy(m.read(st['manager'],C.sizeof(ty['Manager'])))
            man.models=alloc(m,b''.join(st['objects'][i].to_bytes(m.ptr,'little') for i in (3,0,1)));man.model_count=3
            for field,value,want in (('enemy',st['objects'][1],6),('kind',2,6),('initialized',0,6),('health',None,2)):
                change=ty['Model'].from_buffer_copy(raw)
                if field=='health':change.health[1]=0x7fc00000
                else:setattr(change,field,value)
                m.write(mp,bytes(change));m.write(st['manager'],bytes(man))
                before_ctx=m.read(mp+ty['Owned'].context.offset,C.sizeof(ty['Prepared']));before_input=m.read(st['inputs'][0],5512)
                require(m.call('sf2_move_context_manager_prepare','pp',st['manager'],0)==want,'late model refusal '+field)
                actual=[int.from_bytes(m.read(man.contexts+k*m.ptr,m.ptr),'little') for k in range(3)]
                require(actual==[st['objects'][3]+ty['Owned'].context.offset,mp+ty['Owned'].context.offset,0],'late refusal vector prefix/NULL suffix')
                require(before_ctx==m.read(mp+ty['Owned'].context.offset,len(before_ctx)) and before_input==m.read(st['inputs'][0],5512),'late refusal wrote failing context/input')
                m.write(mp,raw);stats['late_refusals']+=1
            # Structural NULL refusal leaves the complete vector/manager untouched.
            m.write(man.models+m.ptr,bytes(m.ptr));m.write(st['manager'],bytes(man));vector=m.read(man.contexts,man.capacity*m.ptr)
            require(m.call('sf2_move_context_manager_prepare','pp',st['manager'],0)==2,'NULL model refusal')
            require(m.read(st['manager'],C.sizeof(ty['Manager']))==bytes(man) and m.read(man.contexts,len(vector))==vector,'structural refusal wrote vector')
            stats['structural_refusals']+=1
    require(all(oracle.caller_hits.values()),f'missing ARM boundaries {oracle.caller_hits}')
    require(sha256(moves.read_bytes())==source_sha,'original source changed')
    test=temp_path('test-move-context-manager'+suffix)
    subprocess.run(flags+['-fsanitize=address,undefined','-fno-omit-frame-pointer','-g']+list(map(str,sources))+[str(ROOT/'engine/tests/test_move_context_manager.c'),'-lm','-o',str(test)],check=True);subprocess.run([str(test)],check=True)
    paths=['engine/include/sf2/move_context_manager.h','engine/src/move_context_manager.c','engine/tests/test_move_context_manager.c','engine/Makefile','tools/sf2_move_context_manager_oracle.py','tools/verify-move-context-manager.py','tools/verify-move-context-fight.py','tools/sf2_move_context_fight_oracle.py','engine/include/sf2/move_context_fight.h','engine/src/move_context_prepare.c']
    report=dict(status='pass',hard_float=args.hard_float,arm_float_abi='hardfp' if args.hard_float else 'softfp',arm_elf_sha256=sha256(arm.read_bytes()),statistics=dict(sorted(stats.items())),coverage=sorted(coverage),animation_specs=len(specs),mod_specs=len(mods),arm_boundaries_verified=len(BOUNDARIES),original_arm_boundaries={k:hex(v) for k,v in BOUNDARIES.items()},original_arm_hit_counts=oracle.caller_hits,portable_arm32_layouts=dict(model=140,prepared=336,owned_model=504,manager=20,context=124,storage=24),original_functions_stubbed=False,result_sha256=digest.hexdigest(),native_sanitizers='ASan + UBSan passed',source_files_unchanged=True,source_sha256=source_sha,implementation_sha256={p:sha256((ROOT/p).read_bytes()) for p in paths},limitations=['No Enemy; base ModelObject/non-NULL animation/initialized key, FPSCR=0; typed model/attribute/relations and PerkManager source graphs, no full lifecycle','C vector reserve is bounded caller storage; allocation failure, original owning strings, cold key/abort and 3DS memory budget are not proved','Unwritten context fields including Move names/direction are fixtures; no candidate producer, Actions, fighter integration or complete fight'])
    (ROOT/'build/recovery'/(args.report_name or 'move-context-manager'+suffix+'-validation.json')).write_text(json.dumps(report,indent=2)+'\n')
    print(f'PASS {dict(stats)}; {len(BOUNDARIES)} ARM boundaries; digest={digest.hexdigest()}',flush=True)

if __name__=='__main__':main()
