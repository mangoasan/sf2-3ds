#!/usr/bin/env python3
"""Active-Fight/no-enemy 4853d0 -> PerkManager descriptions -> predicates.

Concrete base-model fixtures; original code and getters execute unchanged.
Every output field written by this path is compared, including encoded HP,
published keys, relation selection, metadata and retained names. No fighter
integration, enemy, full model/modifier lifecycle or cold key proof.
"""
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
from unicorn import UC_HOOK_CODE, UC_HOOK_MEM_WRITE
from unicorn.arm_const import UC_ARM_REG_PC
from sf2_recovery import ROOT, INPUT, sha256, temp_path
from sf2_move_document import preprocess
from sf2_move_context_fight_oracle import OriginalMoveContextFight, BOUNDARIES, BASE
from sf2_move_context_animation_oracle import META

loader = importlib.util.spec_from_file_location('verify_move_transition', ROOT / 'tools/verify-move-transition.py')
T = importlib.util.module_from_spec(loader); loader.loader.exec_module(T)
require = T.require
loader_m = importlib.util.spec_from_file_location('fight_modifier_layouts', ROOT/'tools/verify-perk-modifiers.py')
M=importlib.util.module_from_spec(loader_m);loader_m.loader.exec_module(M)


def layouts(ptr):
    P = C.c_uint64 if ptr == 8 else C.c_uint32
    U, I, B, F = C.c_uint32, C.c_int32, C.c_uint8, C.c_float
    def typ(name, fields):
        return type(name, (C.Structure,), {'_fields_': fields})
    Text = typ('Text', [('data', P), ('length', U)])
    List = typ('List', [('items', P), ('count', U)])
    Info = typ('Info', [('tap', List), ('hold', List), ('release', List), ('disjoint', U)])
    Names = typ('Names', [('physics', List), ('move', P), ('reference', P), ('words', U*2), ('active', B), ('pad', B*3)])
    Data = typ('Data', [('a', U), ('b', U), ('c', U), ('d', U), ('ref', P)])
    Context = typ('Context', [('intervals', P), ('count', U), ('moves', List), ('animations', List*4),
        ('physics', B*3), ('reserved', B), ('stage', I), ('mods', List*2), ('keys', P), ('direction', I),
        ('orientation', B), ('check', B), ('key_pad', B*2), ('model_name', Text), ('player', B), ('player_pad', B*3),
        ('end', I), ('bullets', I*2), ('over', B), ('won', B), ('round_pad', B*2), ('health', U), ('max', U), ('phys_frame', I)])
    Model = typ('Model', [('names', Names), ('intervals', P), ('count', U), ('input', P), ('enemy', P), ('parent', P),
        ('children', P), ('child_count', U), ('storage', P), ('variables', P), ('ranged', Text), ('present', U),
        ('health', U*2), ('key', U), ('initialized', U), ('kind', U), ('sign', I), ('latch', U), ('frame', U),
        ('physics_frame', I), ('stage', I), ('bullets', I*2), ('end', I), ('max', U), ('remaining', U),
        ('player', B), ('check', B), ('over', B), ('won', B)])
    Prepared = typ('Prepared', [('ctx', Context), ('key_view', Info), ('related', P*2), ('counts', U*2), ('signs', I*4),
        ('frames', U*4), ('data', Data*4), ('storage', P), ('variables', P*2), ('ranged', I), ('remaining', I),
        ('enemy', B), ('kind', B), ('reserved', B*2)])
    if ptr == 4:
        require((C.sizeof(Model), C.sizeof(Prepared), C.sizeof(Context)) == (140,304,124), 'ARM32 ctypes layouts')
    Desc = typ('Desc', [('perk', Text), ('name', Text), ('third', Text)])
    DescList = typ('DescList', [('items', P), ('count', U)])
    Prepared = type('FightPrepared', (Prepared,), {'_fields_': [('active', DescList*2), ('retired', DescList*2)]})
    Storage = typ('Storage', [('active', P), ('active_capacity', P), ('retired', P), ('retired_capacity', P), ('mods', P), ('mod_capacity', P)])
    if ptr == 4: require((C.sizeof(Prepared),C.sizeof(Storage)) == (336,24), 'fight layouts')
    return dict(Desc=Desc, Storage=Storage, P=P, Text=Text, List=List, Info=Info, Names=Names, Data=Data, Context=Context, Model=Model, Prepared=Prepared)


def alloc(m, raw):
    raw = bytes(raw); p = m.alloc(max(4,len(raw))); m.write(p, raw); return p


def text(m, ty, raw):
    return ty(alloc(m, raw + b'\0'), len(raw))


def names(m, types, texts):
    rows = b''.join(bytes(text(m, types['Text'], t)) for t in texts)
    return types['List'](alloc(m, rows) if rows else 0, len(texts))


def read_names(m, types, value):
    result = []
    for k in range(value.count):
        t = types['Text'].from_buffer_copy(m.read(value.items + k*C.sizeof(types['Text']), C.sizeof(types['Text'])))
        result.append(m.read(t.data, t.length))
    return result


def put_manager(m,ty,groups,retired):
    # Concrete source graph, never a precomputed description list.
    P,U=ty['P'],C.c_uint32
    def typ(name,fields):return type(name,(C.Structure,),{'_fields_':fields})
    State=typ('ModState',[('records',P),('count',P),('capacity',P)])
    PerkState=typ('PerkState',[(k,U) for k in ('owner','identity','enabled')]+[('active',State),('pending',State),('pool',P),('used',P),('capacity',P),('old_names',P),('old_count',P),('old_capacity',P)])
    Entry=typ('Entry',[('actor',U),('assocs',P),('assoc_count',P),('assoc_capacity',P),('states',P),('state_count',P),('state_capacity',P),('buckets',P*39)])
    Manager=typ('Manager',[(k,P) for k in ('actors','actor_count','actor_capacity','entry_pool','entry_used','entry_capacity','state_pool','state_used','state_capacity','observers','observer_count','observer_capacity','fight')])
    def pointers(values):return alloc(m,b''.join(int(p).to_bytes(m.ptr,'little') for p in values))
    def item(t):
        p=alloc(m,t+b'\0')
        return p.to_bytes(m.ptr,'little')+len(t).to_bytes(m.ptr,'little')
    def record(row):
        perk,name,tag,target=row
        if m.ptr==4:ds,po,no,to=232,208,20,12
        else:
            ds=C.sizeof(M.Data);po=M.Data.perk_name.offset
            no=M.Payload.name.offset;to=M.Payload.tag.offset
        data=bytearray(ds)
        for off,t in ((po,perk),(no,name),(to,tag)):data[off:off+2*m.ptr]=item(t)
        dp=alloc(m,data)
        raw=dp.to_bytes(m.ptr,'little')+struct.pack('<5I',0,0,0xffffffff if target is None else target,0,0)
        return alloc(m,raw+bytes(-len(raw)%m.ptr))
    entries=[]
    for ai,group in enumerate(groups):
        states=[]
        for rows in group:
            rp=pointers([record(row) for row in rows]);ps=PerkState();ps.active=State(rp,len(rows),len(rows))
            states.append(alloc(m,ps))
        ent=Entry();ent.actor=ai;ent.states=pointers(states);ent.state_count=ent.state_capacity=len(states)
        entries.append(alloc(m,ent))
    fight=alloc(m,bytes(256));ret=State(pointers([record(row) for row in retired]),len(retired),len(retired))
    m.write(fight+7*m.ptr,bytes(ret))
    manager=Manager();manager.actors=pointers(entries);manager.actor_count=manager.actor_capacity=len(entries);manager.fight=fight
    return alloc(m,manager)


def read_descriptions(m,ty,value):
    rows=[]
    for k in range(value.count):
        d=ty['Desc'].from_buffer_copy(m.read(value.items+k*C.sizeof(ty['Desc']),C.sizeof(ty['Desc'])))
        rows.append([m.read(t.data,t.length) for t in (d.perk,d.name,d.third)])
    return rows


def read_mods(m,ty,value):
    rows=[]
    for k in range(value.count):
        row=[]
        for off in (0,C.sizeof(ty['Text'])):
            t=ty['Text'].from_buffer_copy(m.read(value.items+k*2*C.sizeof(ty['Text'])+off,C.sizeof(ty['Text'])))
            row.append(m.read(t.data,t.length))
        rows.append(row)
    return rows


def main():
    p = argparse.ArgumentParser(description=__doc__); p.add_argument('--hard-float', action='store_true')
    p.add_argument('--report-name'); args = p.parse_args()
    suffix = '-hardfp' if args.hard_float else ''
    flags = [os.environ.get('CC','clang'), '-std=c11','-O2','-Wall','-Wextra','-Werror','-Wconversion',
             '-ffp-contract=off','-fno-fast-math','-I',str(ROOT/'engine/include')]
    sources = sorted((ROOT/'engine/src').glob('*.c'))
    lib = temp_path('libsf2-move-context-fight'+suffix+'.so')
    subprocess.run(flags+['-shared','-fPIC']+list(map(str,sources))+['-lm','-o',str(lib)],check=True)
    arm = ROOT/'build/recovery/armv6k'/('sf2-engine-hardfp.elf' if args.hard_float else 'sf2-animation-armv6k.elf')
    machines = [T.NativeMachine(C.CDLL(str(lib))),T.ArmMachine(arm)]
    oracle = OriginalMoveContextFight()
    moves = INPUT/'unpacked/files/assets/animations/moves.xml'; source_sha = sha256(moves.read_bytes())
    root,_ = preprocess(ET.parse(moves).getroot()); corpus = [m.find('Events') for m in root.find('Moves') if m.find('Events') is not None]
    fixture = ET.Element('Events')
    for player in ('Me','Enemy','Parent','Child','Both','Null'):
        for name in ('','UpperCut','$Move'):
            for negate in ('0','1'): ET.SubElement(fixture,'AnimationEnd',Player=player,Name=name,Not=negate)
    specs=[]
    for elem,(pointers,_) in zip(corpus+[fixture],oracle.parse_events(corpus+[fixture])):
        specs.extend(oracle.read_spec(q) for child,q in zip(elem,pointers) if child.tag in ('KeyReleased','AnimationStart','AnimationEnd'))
    source_names=[m.get('Name').encode() for m in root.find('Moves')]
    stats=Counter(); coverage=set(); digest=hashlib.sha256()
    initial=dict(intervals=[],moves=[b'UpperCut',b''],animations=[[b'old-me'],[b'old-enemy'],[b'old-parent'],[b'old-child']],physics=[0,0,0])

    def row(index, step):
        n=index+step
        active=(0,1,2,255)[n%4]
        return dict(words=[n*17,0xffffffff-n],remaining_bits=(0x3fc00000,0xbfc00000,0x7f800000,0xff800000,0x7fc00001,0x4f000000,0xcf000001)[n%7],
            stage=(1,2,3,7,-1)[n%5],check=(0,1,2,255)[n%4],bullets=[n,-n],max_bits=(0,0x42c80000,0x7f800000,0x7fc01234)[n%4],
            end=n%7,won=(0,1,2,255)[n%4],over=(255,2,1,0)[n%4],player=(0,1,2,255)[n%4],
            health_bits=(0x42480000,0,0x80000000,0x7f800000,0xff800000,0x7fc12345,0xbf800000)[n%7],
            ranged=(None,b'',b'NoRanged',b'NoRange',b'NoRangedX',b'NoRanged\0',b'XoRanged')[n%7],
            latch=(0,1,2,255)[n%4],sign=(-128,-1,0,1,127)[n%5],frame=(0xffffffff-n),active=active,physics_frame=(-1,n,-n)[n%3],
            physics_names=[] if n%3==0 else [source_names[n%len(source_names)],b'UpperCut',b'A\0B'],
            move_names=(None,[],[b'UpperCut',source_names[n%len(source_names)]])[n%3],intervals=[] if n%2 else [(b'Attack',4)])

    def input_meta(m, ip):
        for off,orient in ((1804,0),(3648,255)):
            original_off=0x24 if off==1804 else 0x68
            m.write(ip+off+1816,struct.pack('<6I',*range(11+original_off,17+original_off)))
            m.write(ip+off+1840,bytes([orient]))

    def check_frame(m, ip):
        raw=m.read(ip+3648,1844); values=[]
        counts=struct.unpack_from('<4I',raw,1800)
        for k in range(3): values.append(list(struct.unpack_from('<'+'I'*counts[k],raw,k*600)))
        values += [counts[3],list(struct.unpack_from('<6I',raw,1816)),raw[1840]]
        require(values==oracle.published(),'published KeyInfo differs, including metadata/orientation')
        return values

    # Parse real ModExists objects, without manufacturing predicate replies.
    cond_xml=ET.Element('Transitions')
    for player in ('Me','Enemy','Parent','Child','Both','Null'):
        for name,perk in (('Flag',''),('Flag','PerkA'),('Missing',''),('',''),('X','PerkB')):
            for negate in ('0','1'):
                tr=ET.SubElement(cond_xml,'Transition');co=ET.SubElement(tr,'Conditions')
                ET.SubElement(co,'ModExists',Player=player,Name=name,Perk=perk,Not=negate)
    for co in root.findall('.//ModExists'):
        tr=ET.SubElement(cond_xml,'Transition');ls=ET.SubElement(tr,'Conditions')
        ls.append(ET.fromstring(ET.tostring(co)))
    mod_specs=[oracle.read_record(q)['conditions'][0] for q in oracle.parse_all([cond_xml])[0][0]]
    corpus_mods=[]
    perks_path=ROOT/'build/recovery/perks-prepared.xml'
    for perk in ET.parse(perks_path).getroot().findall('.//Perk'):
        for action in perk.findall('.//Actions/*'):
            corpus_mods.append((perk.get('Name','').encode(),action.get('Name','').encode(),action.tag.encode()))
    require(corpus_mods,'missing original Action names')
    source_sha_perks=sha256(perks_path.read_bytes())

    def groups_for(scenario,step):
        # Per-state Perk name is shared, as in a real registered PerkState.
        # Directed growth/shrink/empty/refill plus cross-actor target filters.
        count=(1,5,2,0)[step]
        groups=[]
        for actor in range(2):
            states=[]
            for state in range(2):
                perk=(b'PerkA',b'PerkB')[state]
                rows=[]
                for k in range(count):
                    _,name,tag=corpus_mods[(scenario*11+actor*7+state*3+k)%len(corpus_mods)]
                    if k==0:name=b'Flag'
                    if scenario%5==0 and k==1:name=b'A\0B'
                    if scenario%7==0 and k==2:name=b''
                    rows.append((perk,name,tag,(0,1,None)[(k+actor)%3]))
                states.append(rows)
            groups.append(states)
        retired=[(b'PerkA',b'Flag',b'ModFlag',0),(b'PerkB',b'X',b'ModAttributes',1)] if step!=3 else []
        if step==1:retired+= [(b'',b'',b'ModFlag',0),(b'PerkA',b'A\0B',b'ModVariable',0)]
        return groups,retired

    for scenario in range(96):
        key_value=(0,0x12345678,0xffffffff)[scenario%3]
        oracle.initialize_fight(initial,key_value)
        states=[]
        for m in machines:
            m.reset(); ty=layouts(m.ptr)
            cp,raw=T.put_context(m,initial)
            require(len(raw)==C.sizeof(ty['Context']),'native context layout')
            dest=alloc(m,raw+b'\xa5'*(C.sizeof(ty['Prepared'])-len(raw)))
            ip=m.alloc(5512);m.call('sf2_input_history_init','p',ip);input_meta(m,ip)
            states.append(dict(m=m,ty=ty,dest=dest,ip=ip))
        parent=(None,1,0)[(scenario//6)%3];children=([],[2],[2,3],[3,2],[2,0],[3,3])[scenario%6]
        for step in range(4):
            rows=[row(scenario*4+i,step) for i in range(4)]
            encoded=oracle.update_models(rows,parent,children)
            operations=[('press',13+step)] if step!=1 else [('tick',0),('release',13)]
            for op,key in operations:
                oracle.input_step(op,key)
                for state in states:state['m'].call('sf2_input_history_'+op,'p' if op=='tick' else 'pup',state['ip'],*(() if op=='tick' else (key,state['m'].alloc(8))))
            groups,retired=groups_for(scenario,step)
            oracle.update_manager(groups,retired)
            expected,timeline,calls=oracle.prepare_fight()
            query_calls=[c for c in calls if c[0] in ('active','retired','descriptions_copy','descriptions_destroy')]
            require([c[0] for c in query_calls]==['active','descriptions_copy','descriptions_destroy','retired','descriptions_copy','descriptions_destroy'], 'query/copy/destroy caller order')
            require(all(c[2]==oracle.manager and c[3]==BASE for c in query_calls if c[0] in ('active','retired')), 'actual Fight+1c0/model caller arguments')
            require([c[1] for c in query_calls if c[0]=='descriptions_copy']==[oracle.CTX+0xc8,oracle.CTX+0xe0], 'copy destinations')
            require(timeline.index(('store',0xf0,4))<timeline.index(('store',0xc0,4)), 'Enemy clear before variables')
            want_active=oracle.descriptions(0xc8);want_retired=oracle.descriptions(0xe0)
            require(not oracle.descriptions(0xd4) and not oracle.descriptions(0xec),'original Enemy vectors clear')
            stats['active_triples']+=len(want_active);stats['retired_triples']+=len(want_retired)
            digest.update(repr((want_active,want_retired)).encode())
            word=lambda off:struct.unpack_from('<I',expected,off)[0]
            sint=lambda u: u if u<0x80000000 else u-0x100000000
            chosen=[0,None,parent,children[-1] if children else None]
            publish=timeline.index(('call','publish'))
            require(timeline.index(('store',0x98,4))<publish<timeline.index(('store',0,4)), 'original publish ordering')
            metadata=[x for x in timeline if x[0]=='store' and any(x[1] in (off,off+8,off+16) for off in META)]
            want_meta=[('store',META[k]+off,4) for k in (0,2,1,3) if chosen[k] is not None for off in (16,0,8)]
            require(metadata==want_meta,'original relation helper order')
            for state in states:
                m,ty,dest,ip=(state[k] for k in ('m','ty','dest','ip'))
                objects=[m.alloc(C.sizeof(ty['Model'])) for _ in rows]; interval_ptrs=[]; original_models=[]
                for i,r in enumerate(rows):
                    obj=ty['Model']();obj.names.physics=names(m,ty,r['physics_names']);obj.names.active=r['active']
                    obj.names.move=alloc(m,names(m,ty,r['move_names'])) if r['move_names'] is not None else 0
                    obj.names.reference=oracle.obj(i)+0x3f8;obj.names.words[:]=r['words']
                    intervals=b''.join(bytes(text(m,ty['Text'],n))+struct.pack('<I',kind)+bytes(-(C.sizeof(ty['Text'])+4)%m.ptr) for n,kind in r['intervals'])
                    obj.intervals=alloc(m,intervals) if intervals else 0;obj.count=len(r['intervals']);interval_ptrs.append(obj.intervals)
                    obj.input=ip if i==0 else 0
                    obj.parent=objects[parent] if i==0 and parent is not None else 0
                    obj.children=alloc(m,struct.pack('<'+('Q' if m.ptr==8 else 'I')*len(children),*(objects[k] for k in children))) if i==0 and children else 0
                    obj.child_count=len(children) if i==0 else 0
                    obj.storage=oracle.obj(i)+0x170;obj.variables=oracle.obj(i)+0x1160
                    obj.ranged=text(m,ty['Text'],r['ranged'] or b'');obj.present=r['ranged'] is not None
                    obj.health[:]=struct.unpack('<2I',encoded[i]);obj.key=key_value;obj.initialized=1;obj.kind=1
                    for k,source in (('sign','sign'),('latch','latch'),('frame','frame'),('physics_frame','physics_frame'),('stage','stage'),('end','end'),('max','max_bits'),('remaining','remaining_bits'),('player','player'),('check','check'),('over','over'),('won','won')):setattr(obj,k,r[source])
                    obj.bullets[:]=r['bullets'];m.write(objects[i],bytes(obj));original_models.append(bytes(obj))
                state['objects']=objects
                before=ty['Prepared'].from_buffer_copy(m.read(dest,C.sizeof(ty['Prepared'])))
                writes=[];hook=None
                # Trace both the published count update and context signs/key pointer.
                if m.ptr==4:
                    hook=m.arm.uc.hook_add(UC_HOOK_MEM_WRITE,lambda uc,access,a,n,v,_:writes.append((a,n)),begin=min(dest,ip),end=max(dest+C.sizeof(ty['Prepared']),ip+5512))
                manager=put_manager(m,ty,groups,retired)
                ap=m.alloc(C.sizeof(ty['Desc'])*32);rp=m.alloc(C.sizeof(ty['Desc'])*32)
                mods=m.alloc(m.ptr*4*32)
                storage=alloc(m,ty['Storage'](ap,32,rp,32,mods,32))
                state.update(manager=manager,storage=storage)
                try:rc=m.call('sf2_move_context_prepare_fight','pppup',dest,objects[0],manager,0,storage)
                finally:
                    if hook is not None:m.arm.uc.hook_del(hook)
                require(rc==0,'valid Fight preparation refused')
                got=ty['Prepared'].from_buffer_copy(m.read(dest,C.sizeof(ty['Prepared'])))
                require(got.ctx.keys==dest+ty['Prepared'].key_view.offset,'key_view ownership/reference')
                if m.ptr==4:
                    at=lambda a:next(i for i,w in enumerate(writes) if w[0]==a)
                    require(at(dest+ty['Prepared'].signs.offset+12)<at(ip+3648+1800)<at(dest+ty['Context'].keys.offset),'portable publish ordering')
                    actual=[(a-dest-ty['Prepared'].data.offset,n) for a,n in writes if dest+ty['Prepared'].data.offset<=a<dest+ty['Prepared'].data.offset+80]
                    require(actual==[(k*20+off,4) for k in (0,2,1,3) if chosen[k] is not None for off in (16,0,8)],'portable helper stores/order')
                for k,off in (('stage',0xa4),('end',0x80),('health',0x9c),('max',0xa0),('phys_frame',0xb0)):
                    require(getattr(got.ctx,k)&0xffffffff==word(off),'prepared scalar '+k)
                for k,off in (('check',0xa8),('player',0xa9),('over',0xb8),('won',0xb9)):
                    require(getattr(got.ctx,k)==expected[off],'raw byte '+k)
                require(list(got.ctx.physics)==list(expected[0xac:0xaf]),'raw physics bytes')
                require(list(got.ctx.bullets)==[sint(word(0xfc)),sint(word(0x100))],'bullet getters')
                require(list(got.signs)==[sint(word(o)) for o in (0x8c,0x90,0x94,0x98)],'signed orientations')
                require(list(got.frames)==[word(o) for o in (0x6c,0x74,0x70,0x78)],'animation frames')
                require((got.storage,*got.variables,got.ranged,got.remaining,got.enemy,got.kind)==(word(0xbc),word(0xc0),word(0xc4),sint(word(0xf8)),sint(word(0xb4)),expected[0xaa],expected[0xab]),'remaining preparation fields')
                require(got.ctx.intervals==interval_ptrs[0] and got.ctx.count==len(rows[0]['intervals']),'own intervals reference')
                require(list(got.related)==[0,interval_ptrs[parent] if parent is not None else 0] and list(got.counts)==[0,len(rows[parent]['intervals']) if parent is not None else 0],'related interval references')
                for k in range(4):
                    require(read_names(m,ty,got.ctx.animations[k])==oracle.names(k),'prepared animation names')
                    wanted=struct.unpack_from('<5I',expected,META[k]);actual_data=got.data[k]
                    require((actual_data.a,actual_data.c)==(wanted[0],wanted[2]),'metadata words')
                    require(actual_data.b==before.data[k].b and actual_data.d==before.data[k].d,'reserved metadata words')
                    require(actual_data.ref==(wanted[4] if chosen[k] is not None else before.data[k].ref),'embedded reference/retention')
                require(read_descriptions(m,ty,got.active[0])==want_active,'active descriptions')
                require(read_descriptions(m,ty,got.retired[0])==want_retired,'retired descriptions')
                require(got.active[1].count==got.retired[1].count==got.ctx.mods[1].count==0,'Enemy descriptions not cleared')
                require(got.active[1].items==before.active[1].items and got.retired[1].items==before.retired[1].items and got.ctx.mods[1].items==before.ctx.mods[1].items,'Enemy storage pointers must survive')
                require(read_mods(m,ty,got.ctx.mods[0])==[x[:2] for x in want_active],'ModExists projection')
                if m.ptr==4:
                    at=lambda a:next(i for i,w in enumerate(writes) if w[0]==a)
                    require(at(dest+ty['Prepared'].retired.offset+12)<at(dest+ty['Prepared'].variables.offset),'portable mods before variables')
                # Every field the original leaves untouched must retain its portable bytes.
                for k in ('moves','reserved','direction','key_pad','model_name','player_pad','round_pad'):
                    require(bytes(getattr(got.ctx,k))==bytes(getattr(before.ctx,k)) if isinstance(getattr(got.ctx,k),(C.Array,C.Structure)) else getattr(got.ctx,k)==getattr(before.ctx,k),'unwritten field '+k)
                require(bytes(got.reserved)==bytes(before.reserved),'prepared reserved bytes')
                frame=check_frame(m,ip)
                for field,values in zip(('tap','hold','release'),frame[:3]):
                    view=getattr(got.key_view,field);require(view.count==len(values),'key view count')
                    require(list(struct.unpack('<'+'I'*view.count,m.read(view.items,view.count*4)))==values,'published key view contents')
                require(got.key_view.disjoint==frame[3] and got.ctx.orientation==frame[5],'key metadata')
                require(all(m.read(p,len(raw))==raw for p,raw in zip(objects,original_models)),'borrowed model views changed')
                for field,count in (('active_capacity',len(want_active)),('retired_capacity',len(want_retired)),('mod_capacity',len(want_active))):
                    if not count:continue
                    sr=m.read(storage,C.sizeof(ty['Storage']));small=ty['Storage'].from_buffer_copy(sr)
                    setattr(small,field,count-1);m.write(storage,bytes(small))
                    snapshot=(m.read(dest,C.sizeof(ty['Prepared'])),m.read(ip,5512))
                    require(m.call('sf2_move_context_prepare_fight','pppup',dest,objects[0],manager,0,storage)==5,'insufficient '+field)
                    require(snapshot==(m.read(dest,C.sizeof(ty['Prepared'])),m.read(ip,5512)),'capacity refusal wrote output/input')
                    m.write(storage,sr);stats['capacity_refusals']+=1

            stats['preparations']+=1;stats['metadata_stores']+=len(metadata)
            coverage.add(f'parent={parent};children={tuple(children)}')
            digest.update(expected[0x80:0xbc]);digest.update(expected[0xf8:0x104])
            digest.update(expected[8:20]+expected[0x6c:0x7c]+expected[0xbc:0xc8]+expected[0x104:0x154])
            for k in range(4):
                texts=oracle.names(k);digest.update(struct.pack('<I',len(texts)))
                for name in texts:digest.update(struct.pack('<I',len(name))+name)
            digest.update(json.dumps(oracle.published()).encode())
            selected=[specs[(scenario*4+step)%len(specs)],specs[-36+(scenario+step)%36]]
            if scenario==95 and step==3:selected+=specs
            for s in selected:
                for parent_flag in (0,1):
                    value=oracle.match_prepared(s,parent_flag)
                    for state in states:
                        m,ty,dest=(state[k] for k in ('m','ty','dest'))
                        sp=alloc(m,T.put_text(m,s['name'])+T.put_text(m,s['type_name'])+struct.pack('<IIi4B',s['type'],s['player'],0,s['negate'],0,0,0))
                        ep=alloc(m,T.pack_struct([('P',0),('I',s['type']),('i',0),('I',0)],m.ptr));out=m.alloc(4)
                        require(m.call('sf2_move_event_match_context','pppup',sp,ep,dest,parent_flag,out)==0 and m.read(out,4)==struct.pack('<I',value),'prepared -> genuine event matcher')
                    stats['matches']+=1;stats['true_values']+=value;digest.update(struct.pack('<4I',s['type'],s['player'],parent_flag,value))
            chosen_mods=[mod_specs[(scenario*4+step)%len(mod_specs)]]
            if scenario==95 and step==3:chosen_mods+=mod_specs
            for co in chosen_mods:
                value=oracle.eval_condition(co)['value']
                for state in states:
                    m,ty,dest=(state[k] for k in ('m','ty','dest'));op=m.alloc(4)
                    cp=T.put_condition(m,co)
                    require(m.call('sf2_move_condition_eval','ppp',cp,dest,op)==0 and m.read(op,4)==struct.pack('<I',value),'prepared -> ModExists')
                stats['mod_matches']+=1;stats['mod_true']+=value;digest.update(struct.pack('<I',value))
        # Unsupported/invalid inputs must refuse BEFORE any output/input mutation.
        for state in states:
            m,ty,dest,ip=(state[k] for k in ('m','ty','dest','ip'));mp=state['objects'][0]
            raw=m.read(mp,C.sizeof(ty['Model']));obj=ty['Model'].from_buffer_copy(raw)
            cases=[('enemy','enemy',1,6),('class','kind',2,6),('cold','initialized',0,6),('checksum','health',None,2),('capacity',None,0,3)]
            for name,field,value,want in cases:
                change=ty['Model'].from_buffer_copy(raw)
                if field=='health':change.health[1]=0x7fc00000
                elif field:setattr(change,field,value)
                sp=state['storage'];sr=m.read(sp,C.sizeof(ty['Storage']))
                if name=='capacity':
                    ss=ty['Storage'].from_buffer_copy(sr);ss.mod_capacity=0;m.write(sp,bytes(ss))
                    # A nonzero capacity with NULL array is invalid even
                    # when the last successful query was empty.
                    ss=ty['Storage'].from_buffer_copy(sr);ss.active=0;ss.active_capacity=1;m.write(sp,bytes(ss));want=2
                m.write(mp,bytes(change));before=(m.read(dest,C.sizeof(ty['Prepared'])),m.read(ip,5512))
                require(m.call('sf2_move_context_prepare_fight','pppup',dest,mp,state['manager'],0,sp)==want,'refusal '+name)
                require(before==(m.read(dest,C.sizeof(ty['Prepared'])),m.read(ip,5512)),'refusal wrote '+name)
                m.write(mp,raw);m.write(sp,sr)
            stats['refusals']+=len(cases)
    # Observe real error/cold-initialization boundaries, stopping before the
    # original abort/static-guard call; never inject a successful return.
    stopped=[]
    attr=BASE+0x1000
    saved=bytes(oracle.uc.mem_read(attr+0x1a8,8))
    for address,cold in ((0x4a27ce04,True),(0x4a27ce9c,False)):
        oracle.put32(0x4a8fbe38,0 if cold else 1)
        oracle.uc.mem_write(attr+0x1a8,saved)
        if not cold:oracle.put32(attr+0x1ac,0x7fc00000)
        hook=oracle.uc.hook_add(UC_HOOK_CODE,lambda uc,a,n,_:uc.emu_stop(),begin=address,end=address)
        try:
            try:oracle.call(0x4a6d540c,attr)
            except RuntimeError:
                require(oracle.uc.reg_read(UC_ARM_REG_PC)==address,'unexpected stopped boundary')
            else:raise RuntimeError('expected genuine stop was not reached')
            stopped.append(hex(address))
        finally:oracle.uc.hook_del(hook)
    oracle.put32(0x4a8fbe38,1);oracle.uc.mem_write(attr+0x1a8,saved)
    stats['parsed_specs']=len(specs);stats['fixture_specs']=36;stats['mod_specs']=len(mod_specs);stats['source_action_names']=len(corpus_mods)
    require(len(coverage)==18,'missing relation combinations')
    require(all(oracle.mod_hits.values()),f'missing genuine boundaries {oracle.mod_hits}')
    require(source_sha==sha256(moves.read_bytes()) and source_sha_perks==sha256(perks_path.read_bytes()),'source resources changed')
    test=temp_path('test-move-context-fight'+suffix)
    subprocess.run(flags+['-fsanitize=address,undefined','-fno-omit-frame-pointer','-g']+list(map(str,sources))+[str(ROOT/'engine/tests/test_move_context_fight.c'),'-lm','-o',str(test)],check=True)
    subprocess.run([str(test)],check=True)
    paths=['engine/include/sf2/move_context_prepare.h','engine/src/move_context_prepare.c','engine/tests/test_move_context_fight.c',
           'tools/sf2_move_context_fight_oracle.py','tools/verify-move-context-fight.py','engine/include/sf2/move_context_fight.h','engine/src/perk_manager.c','engine/include/sf2/perk_manager.h', 'engine/src/input_history.c',
           'engine/src/move_context.c','engine/include/sf2/move_context.h','engine/include/sf2/input_history.h',
           'engine/include/sf2/move_transition.h','tools/sf2_move_context_animation_oracle.py','tools/sf2_move_context_prepare_oracle.py','tools/verify-move-transition.py','build/recovery/perks-prepared.xml','tools/verify-perk-modifiers.py']
    report=dict(status='pass',hard_float=args.hard_float,arm_float_abi='hardfp' if args.hard_float else 'softfp',
        arm_elf_sha256=sha256(arm.read_bytes()),statistics=dict(sorted(stats.items())),coverage=sorted(coverage),
        arm_boundaries_verified=len(BOUNDARIES),original_arm_boundaries={k:hex(v) for k,v in BOUNDARIES.items()},
        original_arm_hit_counts=oracle.mod_hits,portable_arm32_layouts=dict(model=140,prepared=336,context=124,storage=24),
        original_functions_stubbed=False,stopped_health_boundaries=stopped,result_sha256=digest.hexdigest(),native_sanitizers='ASan + UBSan passed',
        source_files_unchanged=True,source_sha256=source_sha,perks_source_sha256=source_sha_perks,implementation_sha256={p:sha256((ROOT/p).read_bytes()) for p in paths},
        limitations=['Active Fight, enemy=NULL, base ModelObject vtable, non-NULL animations and initialized ObfuscatedFloat key; no full lifecycle',
            'Model/attribute/physics/animation/item/relations remain concrete fixtures; Move names are not parsed; allocator adapter is not C++ ownership or a 3DS memory budget',
            'Manager entries/states/records and Perk/Action strings are typed source graphs; creation/retirement not replayed. Full triples and predicate projection borrow immutable names; output arrays and stable key_view belong to caller',
            'Not caller 486d88, Enemy preparation, candidate producer 4884f0, Actions, fighter integration or a fight; FPSCR=0'])
    (ROOT/'build/recovery'/(args.report_name or 'move-context-fight'+suffix+'-validation.json')).write_text(json.dumps(report,indent=2)+'\n')
    print(f'PASS {dict(stats)}, {len(BOUNDARIES)} ARM boundaries, digest={digest.hexdigest()}',flush=True)


if __name__=='__main__':main()
