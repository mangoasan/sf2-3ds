"""Test-only serialization of one shared Conditions query environment.

All C handlers execute; inputs are actor/Fight/scene fields, never query answers.
"""
import ctypes as C
import importlib.util
from sf2_recovery import ROOT

spec=importlib.util.spec_from_file_location('condition_handlers_types',ROOT/'tools/verify-perk-handlers.py')
h=importlib.util.module_from_spec(spec);spec.loader.exec_module(h)
c=h.ctx
U=C.c_uint32

def bind(portable,q,owner,random_state):
    keep=portable.keep
    def hold(x):keep.append(x);return x
    def text(s):
        t,w=portable.text(s)
        return h.Text(t.data,t.length),w
    def pairs(values):
        rows=hold((c.Named*len(values))());words=[]
        for i,(name,value) in enumerate(values):
            t,w=text(name);rows[i]=c.Named(t,value);words+=w+[value]
        return C.addressof(rows),portable.words(words),len(rows)
    extras=hold((c.Actor*len(q['extras']))());ew=[]
    for i,row in enumerate(q['extras']):
        p,ap,n=pairs(row['attributes']);v,av,vn=pairs(row['variables'])
        extras[i]=c.Actor(p,n,row['info_present'],v,vn);ew += [ap,n,row['info_present'],av,vn]
    ep=portable.words(ew)
    numbers=hold((U*(13*len(q['numbers'])))(*(v for row in q['numbers'] for v in row)))
    np=portable.alloc(bytes(numbers))
    queries=c.Queries(c.strings.Numbers(C.addressof(numbers),len(q['numbers']),owner,(U*3)(*q['settings']),1),
        C.addressof(extras),len(extras),q['fight_present'],q['fight_type'])
    hit=q['context']['hit'];rounds=q['context']['rounds']
    keys=('present','player','enemy','block','critical','shock','damage','base_damage','block_attribute','critical_attribute','block_scale','critical_scale')
    anims=hold((h.Text*len(hit['animations']))());aw=[]
    for i,s in enumerate(hit['animations']):anims[i],w=text(s);aw+=w
    ap=portable.words(aw);defense,dw=text(hit['defense_attribute'])
    ht=c.Hit(*(hit[k]&0xffffffff for k in keys),defense,C.addressof(anims),len(anims))
    duration=rounds[2]*60 & 0xffffffff
    state=hold(c.Context(queries,ht,rounds[0],rounds[1],(duration-rounds[1])&0xffffffff,duration,random_state))
    cp=portable.words([np,len(q['numbers']),owner,*q['settings'],1,ep,len(extras),q['fight_present'],q['fight_type']]+
        [hit[k]&0xffffffff for k in keys]+dw+[ap,len(anims),rounds[0],rounds[1],(duration-rounds[1])&0xffffffff,duration,random_state])
    fields=q['handlers'];actors=hold((h.Actor*len(fields['actors']))());rw=[]
    for i,row in enumerate(fields['actors']):
        nodes=hold((h.Node*len(row['nodes']))());nw=[]
        for j,(name,bits) in enumerate(row['nodes']):
            t,w=text(name);nodes[j]=h.Node(t,(U*3)(*bits));nw+=w+bits
        np=portable.words(nw);cached,cw=text(row['cached_name']);style,sw=text(row['style'])
        scene=h.Scene(C.addressof(nodes),len(nodes),row['cached_node'],cached,(U*3)(*row['center']))
        positions=(h.Record*3)(*(h.Record((U*4)(*r['wall']),r['scene_actor'],r['pivot_actor'],r['pivot_node']) for r in row['positions']))
        actors[i]=h.Actor(scene,positions,(C.c_int32*3)(*row['facing']),row['wall_offset_facing'],style,row.get('child_position',0))
        rw += [np,len(nodes),row['cached_node'],*cw,*row['center']]
        for r in row['positions']:rw += [*r['wall'],r['scene_actor'],r['pivot_actor'],r['pivot_node']]
        rw += [v&0xffffffff for v in row['facing']+[row['wall_offset_facing']]]+sw+[row.get('child_position',0)]
    rp=portable.words(rw)
    entries=hold((h.Entry*len(fields['entries']))(*(h.Entry(*e) for e in fields['entries'])));lp=portable.alloc(bytes(entries))
    utc_type=C.CFUNCTYPE(C.c_uint64,C.c_void_p);calls=[0]
    def utc(context):calls[0]+=1;return fields['utc']
    cb=hold(utc_type(utc))
    up=portable.words([0xe59f0004,0xe59f1004,0xe12fff1e,fields['utc']&0xffffffff,fields['utc']>>32])
    names=hold((h.Text*32)());storage=hold(C.create_string_buffer(2048));nw=[]
    for i,name in enumerate(portable.object_miss_names):names[i],w=text(name);nw+=w
    nw += [0]*(64-len(nw))
    misses=hold(h.Misses(C.addressof(names),len(portable.object_miss_names),32,C.addressof(storage),0,len(storage)))
    mp=portable.words([portable.words(nw),misses.count,32,portable.alloc(bytes(2048)),0,2048])
    numeric=hold(C.create_string_buffer(65536))
    handlers=hold(h.Handlers(C.addressof(state),C.addressof(actors),len(actors),fields['override'],fields['info_present'],fields['override_level'],fields['info_level'],
        C.addressof(entries),len(entries),C.cast(cb,C.c_void_p),None,C.addressof(numeric),len(numeric),C.addressof(misses)))
    hp=portable.words([cp,rp,len(actors),fields['override'],fields['info_present'],fields['override_level']&0xffffffff,fields['info_level']&0xffffffff,lp,len(entries),up,0,0x106e0000,65536,mp])
    return handlers,hp,(misses,mp,calls,up)
