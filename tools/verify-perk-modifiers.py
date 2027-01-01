#!/usr/bin/env python3
"""Perk Action payload and real bounded modifier manager vs native/ARM11 C."""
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
from unicorn import UC_HOOK_CODE
from unicorn.arm_const import UC_ARM_REG_R2
from sf2_recovery import ROOT,INPUT,sha256, temp_path
from sf2_modifier_oracle import OriginalModifiers
import sf2_condition_bindings as bind

spec=importlib.util.spec_from_file_location('modifier_conditions',ROOT/'tools/verify-perk-conditions.py')
c=importlib.util.module_from_spec(spec);spec.loader.exec_module(c)
U=C.c_uint32;Text=c.Text
class Parameter(C.Structure):_fields_=[('name',Text),('value',Text)]
class Request(C.Structure):_fields_=[(k,Text) for k in ('tag','player','name','namespace_name','frames')]+[('attributes',C.c_void_p),('count',C.c_size_t),('numeric_scratch',C.c_void_p),('numeric_size',C.c_size_t)]
class Payload(C.Structure):_fields_=[(k,U) for k in ('kind','player','retained')]+[(k,Text) for k in ('tag','name','namespace_name','frames')]+[('attribute_count',C.c_size_t),('bound_flags',U),('cooldown_frames',U),('cooldown_button',Text),('impulse_bits',U*3),('hit_effect_scale_bits',U),('additional_damage_bits',U),('interval_name',Text),('interval_type',Text),('hit_flags',U*4),('bullet_type',Text),('provoke_trigger',Text),('lifesteal_damage_part_bits',U),('health_change_bits',U),('effect_type',U),('icon_image',Text),('icon_stack',Text),('icon_show_expiration',U),('icon_expiration_ver',U)]
class Attribute(C.Structure):_fields_=[('name',Text),('expression',c.Program)]
class Data(C.Structure):_fields_=[('payload',Payload),('owner',U),('perk_id',U),('frames',c.Program),('attributes',C.c_void_p),('perk_identity',U),('set_frames',c.Program),('perk_name',Text),('perk_icon_dir',Text),('perk_default_icon',Text)]
class Actor(C.Structure):_fields_=[('enemy',U),('is_player',U),('attributes',C.c_void_p),('count',C.c_size_t),('capacity',C.c_size_t),('damage_perks',C.c_void_p),('damage_count',C.c_size_t),('damage_capacity',C.c_size_t)]
class Aspect(C.Structure):_fields_=[('name',Text),('attribute',Text),('limit_bits',U)]
class Record(C.Structure):_fields_=[('data',C.c_void_p)]+[(k,U) for k in ('expired','source','target','elapsed_bits','frames')]
class State(C.Structure):_fields_=[('records',C.c_void_p),('count',C.c_size_t),('capacity',C.c_size_t)]
class Namespace(C.Structure):_fields_=[('name',Text),('values',State)]
class Namespaces(C.Structure):_fields_=[('entries',C.c_void_p),('count',C.c_size_t),('capacity',C.c_size_t)]
class Runtime(C.Structure):_fields_=[('expressions',C.c_void_p),('actors',C.c_void_p),('actor_count',C.c_size_t),('namespaces',C.c_void_p),('aspects',C.c_void_p),('aspect_count',C.c_size_t)]+[(k,U) for k in ('level','range_bits','per_level','fight_present')]+[('fight',C.c_void_p),('start_usage',C.c_void_p),('variables',C.c_void_p),('cooldown',C.c_void_p),('impulses',C.c_void_p),('hit_effect_scales',C.c_void_p),('additional_damage_values',C.c_void_p),('intervals',C.c_void_p),('hits',C.c_void_p),('hit_actor',U),('magic',C.c_void_p),('visibility',C.c_void_p),('tactics',C.c_void_p),('provoke',C.c_void_p),('health',C.c_void_p),('effects',C.c_void_p)]
class Binding(C.Structure):_fields_=[('runtime',C.c_void_p),('handlers',C.c_void_p)]

class Portable(c.Portable):
    def __init__(self,hard):
        super().__init__(hard)
        self.modules += [str(ROOT/'engine/src/perk_modifier.c'),str(ROOT/'engine/src/pow2.c'),str(ROOT/'engine/src/fight_cooldown.c'),str(ROOT/'engine/tests/perk_modifier_bridge.c')]
        path=temp_path('libsf2-perk-modifiers.so')
        subprocess.run(self.flags+['-O2','-fno-fast-math','-ffp-contract=off','-shared','-fPIC']+self.modules+['-lm','-o',str(path)],check=True)
        self.native=C.CDLL(str(path))
        for name,args in {
            'sf2_perk_string_compile':[C.c_void_p,Text,C.c_void_p],
            'sf2_perk_mod_payload':[C.c_void_p,C.c_void_p,C.c_void_p,C.c_size_t,C.c_void_p,C.c_size_t],
            'sf2_test_modifier_resolve':[C.c_void_p,U,C.c_void_p,C.c_void_p,C.c_size_t,C.c_void_p],
            'sf2_perk_mod_batch':[C.c_void_p,C.c_void_p,C.c_void_p,C.c_size_t,U,U,C.c_void_p],
            'sf2_perk_mod_tick':[C.c_void_p,C.c_void_p],
            'sf2_perk_mod_attributes':[C.c_void_p,C.c_void_p,U]
        }.items():getattr(self.native,name).argtypes=args
    def hold(self,x):self.keep.append(x);return x
    def compile(self,program,arm_program,text):
        t,w=self.text(text);store=self.hold(C.create_string_buffer(65536));sp=self.alloc(bytes(65536))
        workspace=c.Workspace(C.addressof(store),65536,1024,16);wp=self.words([sp,65536,1024,16])
        status=self.native.sf2_perk_string_compile(C.byref(program),t,C.byref(workspace))
        other=self.arm.call(self.arm.symbols['sf2_perk_string_compile'],arm_program,*w,wp)
        if status or other:raise RuntimeError(f'Modifier compile {text!r}: {status}/{other}')
    def begin(self,elements,definitions):
        self.keep=[];self.cursor=0x10400000;self.data=[];self.data_arm=[];self.record_ids={};self.next_id=0;self.object_miss_names=[]
        defs=self.hold((Text*len(definitions))());dw=[]
        for i,name in enumerate(definitions):defs[i],w=self.text(name);dw+=w
        dp=self.words(dw);results=[]
        for element in elements:
            request=Request();words=[]
            for key,value in [('tag',element.tag),('player',element.get('Player','')),('name',element.get('Name','')),('namespace_name',element.get('Namespace','')),('frames',element.get('Frames',''))]:
                t,w=self.text(value);setattr(request,key,t);words+=w
            inputs=self.hold((Parameter*len(element.attrib))());iw=[]
            for i,(name,value) in enumerate(element.attrib.items()):
                nt,nw=self.text(name);vt,vw=self.text(value);inputs[i]=Parameter(nt,vt);iw+=nw+vw
            ip=self.words(iw);request.attributes=C.addressof(inputs);request.count=len(inputs);numeric_size=max((len(value.encode())+1 for value in element.attrib.values()),default=1) if element.tag in ('ChangeImpulse','ChangeHitEffectScale','ChangeAdditionalDamageValue','Lifesteal','ModHealthChange') else 0
            numeric=self.hold(C.create_string_buffer(numeric_size));nsp=self.alloc(bytes(numeric_size));request.numeric_scratch=C.addressof(numeric);request.numeric_size=numeric_size;rp=self.words(words+[ip,len(inputs),nsp,numeric_size])
            payload=Payload();attrs=self.hold((Parameter*len(definitions))());pp=self.alloc(bytes(168));ap=self.alloc(bytes(16*len(definitions)))
            status=self.native.sf2_perk_mod_payload(C.byref(payload),C.byref(request),C.addressof(defs),len(definitions),C.addressof(attrs),len(attrs))
            other=self.arm.call(self.arm.symbols['sf2_perk_mod_payload'],pp,rp,dp,len(definitions),ap,len(definitions))
            if status or other:raise RuntimeError(f'Modifier payload {ET.tostring(element)}: {status}/{other}')
            def nt(t):return C.string_at(t.data,t.length).decode() if t.length else ''
            def at(p):return bytes(self.arm.uc.mem_read(self.arm.read32(p),self.arm.read32(p+4))).decode() if self.arm.read32(p+4) else ''
            result=dict(kind=payload.kind,player=payload.player,retained=payload.retained,tag=nt(payload.tag),name=nt(payload.name),namespace=nt(payload.namespace_name),frames=nt(payload.frames),attributes=[[nt(attrs[i].name),nt(attrs[i].value)] for i in range(payload.attribute_count)])
            arm=[self.arm.read32(pp+i*4) for i in range(3)]+[at(pp+i) for i in (12,20,28,36)]+[[at(ap+16*i),at(ap+16*i+8)] for i in range(self.arm.read32(pp+44))]
            expected=[payload.kind,payload.player,payload.retained,result['tag'],result['name'],result['namespace'],result['frames']]+result['attributes']
            if self.arm.read32(pp+48)!=payload.bound_flags:raise RuntimeError('C/ARM bound flags differ')
            if payload.kind==18:result['bound_flags']=payload.bound_flags
            if payload.kind==19:
                result.update(cooldown_frames=payload.cooldown_frames,cooldown_button=nt(payload.cooldown_button))
            if self.arm.read32(pp+52)!=payload.cooldown_frames or at(pp+56)!=nt(payload.cooldown_button):raise RuntimeError('C/ARM cooldown payload differs')
            if list(payload.impulse_bits)!=[self.arm.read32(pp+64+4*i) for i in range(3)]:raise RuntimeError('C/ARM impulse payload differs')
            if payload.kind==20:result['impulse_bits']=list(payload.impulse_bits)
            if self.arm.read32(pp+76)!=payload.hit_effect_scale_bits:raise RuntimeError('C/ARM Scale payload differs')
            if payload.kind==21:result['hit_effect_scale_bits']=payload.hit_effect_scale_bits
            if self.arm.read32(pp+80)!=payload.additional_damage_bits:raise RuntimeError('C/ARM additional damage payload differs')
            if payload.kind==22:result['additional_damage_bits']=payload.additional_damage_bits
            if payload.kind==6:result.update(interval_name=nt(payload.interval_name),interval_type=nt(payload.interval_type))
            if at(pp+84)!=nt(payload.interval_name) or at(pp+92)!=nt(payload.interval_type):raise RuntimeError('C/ARM interval payload differs')
            if list(payload.hit_flags)!=[self.arm.read32(pp+100+4*i) for i in range(4)]:raise RuntimeError('C/ARM SetHit payload differs')
            if payload.kind==9:result['hit_flags']=list(payload.hit_flags)
            if at(pp+116)!=nt(payload.bullet_type):raise RuntimeError('C/ARM AddBullets payload differs')
            if payload.kind==7:result['bullet_type']=nt(payload.bullet_type)
            if at(pp+124)!=nt(payload.provoke_trigger):raise RuntimeError('C/ARM Provoke payload differs')
            if payload.kind==13:result['provoke_trigger']=nt(payload.provoke_trigger)
            if self.arm.read32(pp+132)!=payload.lifesteal_damage_part_bits:raise RuntimeError('C/ARM Lifesteal payload differs')
            if payload.kind==14:result['lifesteal_damage_part_bits']=payload.lifesteal_damage_part_bits
            if self.arm.read32(pp+136)!=payload.health_change_bits:raise RuntimeError('C/ARM ModHealthChange payload differs')
            if payload.kind==12:result['health_change_bits']=payload.health_change_bits
            if self.arm.read32(pp+140)!=payload.effect_type:raise RuntimeError('C/ARM ApplyModEffect payload differs')
            if payload.kind==11:result['effect_type']=payload.effect_type
            if at(pp+144)!=nt(payload.icon_image) or at(pp+152)!=nt(payload.icon_stack) or self.arm.read32(pp+160)!=payload.icon_show_expiration or self.arm.read32(pp+164)!=payload.icon_expiration_ver:raise RuntimeError('C/ARM ModIcon payload differs')
            if payload.kind==1:result.update(icon_image=nt(payload.icon_image),icon_stack=nt(payload.icon_stack),icon_show_expiration=payload.icon_show_expiration,icon_expiration_ver=payload.icon_expiration_ver)
            if expected!=arm:raise RuntimeError(f'C/ARM payload differs {expected}/{arm}')
            data=self.hold(Data(payload,0,77,c.Program(),0));dpa=self.alloc(bytes(232));self.arm.uc.mem_write(dpa,bytes(self.arm.uc.mem_read(pp,168)));self.arm.uc.mem_write(dpa+168,struct.pack('<2I',0,77))
            aa=self.hold((Attribute*payload.attribute_count)());aap=self.alloc(bytes(20*len(aa)))
            for i in range(len(aa)):
                aa[i].name=attrs[i].name;self.arm.uc.mem_write(aap+20*i,bytes(self.arm.uc.mem_read(ap+16*i,8)))
                self.compile(aa[i].expression,aap+20*i+8,nt(attrs[i].value))
            data.attributes=C.addressof(aa);self.arm.uc.mem_write(dpa+188,struct.pack('<I',aap))
            if payload.frames.length:self.compile(data.frames,dpa+176,result['frames'])
            if payload.kind==10:
                self.compile(data.set_frames,dpa+196,result['frames'])
                result.update(set_frames=result['frames'],set_name=result['name'],set_namespace=result['namespace'])
            data.perk_name,pnw=self.text('OwnerPerk');self.arm.uc.mem_write(dpa+208,struct.pack('<2I',*pnw))
            data.perk_icon_dir,idw=self.text('');self.arm.uc.mem_write(dpa+216,struct.pack('<2I',*idw))
            data.perk_default_icon,diw=self.text('');self.arm.uc.mem_write(dpa+224,struct.pack('<2I',*diw))
            self.data.append(data);self.data_arm.append(dpa);results.append(result)
        self.step_cursor=self.cursor;self.compile_keep=len(self.keep);return results
    def setup(self,actors,fields,aspects=(),range_bits=0x3f800000,per_level=0,fight=0):
        del self.keep[self.compile_keep:]
        self.cursor=self.step_cursor;self.record_ids={};self.next_id=0;self.record_pool=[];self.attrs=[];self.actor_arm=[]
        rows=self.hold((Actor*len(actors))());rw=[]
        for i,extra in enumerate(fields['queries']['extras']):
            values=self.hold((bind.c.Named*40)());vw=[]
            for j,(name,value) in enumerate(extra['attributes']):
                t,w=self.text(name);values[j]=bind.c.Named(bind.h.Text(t.data,t.length),value);vw+=w+[value]
            vp=self.words(vw+[0]*(3*(40-len(extra['attributes']))));stats=self.hold((U*32)());stp=self.alloc(bytes(128))
            rows[i]=Actor(actors[i][0],fields['actors'][i]['is_player'],C.addressof(values),len(extra['attributes']),40,C.addressof(stats),0,32)
            self.attrs.append(values);rw += [actors[i][0],rows[i].is_player,vp,rows[i].count,40,stp,0,32]
        self.actor_arm_ptr=self.words(rw);self.actor_rows=rows
        ns=self.hold((Namespace*16)());nw=[]
        for i in range(len(ns)):
            refs=self.hold((C.c_void_p*64)());rp=self.alloc(bytes(256));ns[i].values=State(C.addressof(refs),0,64);nw += [0,0,rp,0,64]
        self.ns_entries=ns;nep=self.words(nw);self.nsmap=self.hold(Namespaces(C.addressof(ns),0,len(ns)));self.nsmap_arm=self.words([nep,0,len(ns)])
        refs=self.hold((C.c_void_p*128)());self.state=self.hold(State(C.addressof(refs),0,128));self.state_arm=self.words([self.alloc(bytes(512)),0,128])
        self.random=self.hold(U(fields['random_state']));self.random_arm=self.words([self.random.value]);scratch=self.hold(C.create_string_buffer(262144));numeric=self.hold(C.create_string_buffer(65536));out=self.hold(C.create_string_buffer(8192));out2=self.hold(C.create_string_buffer(8192))
        expr=self.hold(c.Runtime(None,2,fields['owner'],C.addressof(self.random),0,0,0,0,c.Workspace(C.addressof(scratch),len(scratch),1024,16),C.addressof(out),C.addressof(out2),8192,C.addressof(numeric),len(numeric),0))
        self.expr_arm=self.words([0,2,fields['owner'],self.random_arm,0,0,self.arm.symbols['sf2_test_modifier_resolve'],0,0x10680000,262144,1024,16,0x106c0000,0x106c2000,8192,0x106d0000,65536,0,0,0,0])
        mapping=self.hold((Aspect*len(aspects))());mw=[]
        for i,(name,alias,limit) in enumerate(aspects):
            t,w=self.text(name);a,aw=self.text(alias);mapping[i]=Aspect(t,a,limit);mw+=w+aw+[limit]
        map_arm=self.words(mw);level=fields['queries']['handlers']['override_level']&0xffffffff
        self.runtime=self.hold(Runtime(C.addressof(expr),C.addressof(rows),len(rows),C.addressof(self.nsmap),C.addressof(mapping),len(mapping),level,range_bits,per_level,fight,0,0,0,0,0,0,0,0,0,0xffffffff,0,0,0,0,0,0))
        self.runtime_arm=self.words([self.expr_arm,self.actor_arm_ptr,len(rows),self.nsmap_arm,map_arm,len(mapping),level,range_bits,per_level,fight,0,0,0,0,0,0,0,0,0,0xffffffff,0,0,0,0,0,0])
        q=fields['queries'];q['fight_present']=fight
        handlers,hp,extra=bind.bind(self,q,fields['owner'],fields['random_state']);self.handlers=handlers;self.hp=hp;self.extra=extra
        binding=self.hold(Binding(C.addressof(self.runtime),C.addressof(handlers)));bp=self.words([self.runtime_arm,hp]);expr.resolve_context=C.addressof(binding);self.arm.uc.mem_write(self.expr_arm+28,struct.pack('<I',bp))
        self.query_trace=[]
        def nt(t):return C.string_at(t.data,t.length).decode() if t.length else ''
        def callback(opaque,owner,q,out,cap,length):
            v=q.contents;self.query_trace.append([nt(v.name),nt(v.property),[nt(v.arguments[i]) for i in range(v.count)],nt(v.value)])
            return self.native.sf2_test_modifier_resolve(opaque,owner,q,out,cap,length)
        cb=self.hold(self.callback_type(callback));expr.resolve=C.cast(cb,C.c_void_p)
        for d,p in zip(self.data,self.data_arm):d.owner=fields['owner'];self.arm.uc.mem_write(p+168,struct.pack('<I',d.owner))
    def run(self,indices=None,incoming=0,source=0,operation='apply'):
        self.query_trace=[];other_trace=[];a=self.arm
        def at(p):return bytes(a.uc.mem_read(a.read32(p),a.read32(p+4))).decode() if a.read32(p+4) else ''
        def observe(uc,p,n,c):
            q=uc.reg_read(UC_ARM_REG_R2);args=a.read32(q+20)
            other_trace.append([at(q+4),at(q+12),[at(args+i*8) for i in range(a.read32(q+24))],at(q+28)])
        hook=a.uc.hook_add(UC_HOOK_CODE,observe,begin=a.symbols['sf2_test_modifier_resolve'],end=a.symbols['sf2_test_modifier_resolve'])
        try:
            if operation=='apply':
                values=self.hold((C.c_void_p*len(indices))(*(C.addressof(self.data[i]) for i in indices)));vp=self.words([self.data_arm[i] for i in indices])
                records=self.hold((Record*len(indices))());rp=self.alloc(bytes(24*len(indices)));self.record_pool.append((records,rp))
                status=self.native.sf2_perk_mod_batch(C.byref(self.state),C.addressof(records),C.addressof(values),len(indices),incoming,source,C.byref(self.runtime))
                other=a.call(a.symbols['sf2_perk_mod_batch'],self.state_arm,rp,vp,len(indices),incoming,source,self.runtime_arm)
            elif operation=='tick':
                status=self.native.sf2_perk_mod_tick(C.byref(self.state),C.byref(self.runtime));other=a.call(a.symbols['sf2_perk_mod_tick'],self.state_arm,self.runtime_arm)
            else:
                record=C.cast(self.state.records,C.POINTER(C.c_void_p))[0];record_arm=a.read32(a.read32(self.state_arm))
                status=self.native.sf2_perk_mod_attributes(record,C.byref(self.runtime),1);other=a.call(a.symbols['sf2_perk_mod_attributes'],record_arm,self.runtime_arm,1)
        finally:a.uc.hook_del(hook)
        if status or other or self.query_trace!=other_trace:raise RuntimeError(f'Modifier C/ARM status/trace mismatch {status}/{other}: {self.query_trace}/{other_trace}')
        native=self.snapshot(False);arm=self.snapshot(True)
        if native!=arm:raise RuntimeError(f'Modifier C/ARM state mismatch {native}/{arm}')
        if self.random.value!=a.read32(self.random_arm):raise RuntimeError('Modifier C/ARM LCG differs')
        return native
    def variable(self,name,bits):
        ctx=C.cast(self.handlers.base,C.POINTER(bind.c.Context)).contents
        native=C.cast(ctx.queries.actors,C.POINTER(bind.c.Actor));a=self.arm
        cp=a.read32(self.hp);ep=a.read32(cp+28)
        for i in range(2):
            for j in range(native[i].variable_count):
                values=C.cast(native[i].variables,C.POINTER(bind.c.Named))
                t=values[j].name
                if C.string_at(t.data,t.length).decode()==name:values[j].bits=bits
            p=ep+20*i;vp=a.read32(p+12)
            for j in range(a.read32(p+16)):
                key=bytes(a.uc.mem_read(a.read32(vp+12*j),a.read32(vp+12*j+4))).decode()
                if key==name:a.uc.mem_write(vp+12*j+8,struct.pack('<I',bits))
    def mark(self):
        for i in range(self.state.count):
            p=C.cast(self.state.records,C.POINTER(C.c_void_p))[i];C.cast(p,C.POINTER(Record)).contents.expired=1
            ap=self.arm.read32(self.arm.read32(self.state_arm)+4*i);self.arm.uc.mem_write(ap+4,struct.pack('<I',1))
    def elapsed(self,bits):
        for i in range(self.state.count):
            p=C.cast(self.state.records,C.POINTER(C.c_void_p))[i];C.cast(p,C.POINTER(Record)).contents.elapsed_bits=bits
            ap=self.arm.read32(self.arm.read32(self.state_arm)+4*i);self.arm.uc.mem_write(ap+16,struct.pack('<I',bits))
    def snapshot(self,arm):
        a=self.arm
        def nt(t):return C.string_at(t.data,t.length).decode() if t.length else ''
        def at(p):return bytes(a.uc.mem_read(a.read32(p),a.read32(p+4))).decode() if a.read32(p+4) else ''
        def record(pointer):
            if arm:
                words=struct.unpack('<6I',a.uc.mem_read(pointer,24));index=self.data_arm.index(words[0]);key=('arm',pointer)
            else:
                r=C.cast(pointer,C.POINTER(Record)).contents;index=next(i for i,d in enumerate(self.data) if C.addressof(d)==r.data);words=[r.data,r.expired,r.source,r.target,r.elapsed_bits,r.frames];key=('native',pointer)
            if key not in self.record_ids:
                # Separate canonical identity sequences for the two ABIs.
                self.record_ids[key]=sum(1 for k in self.record_ids if k[0]==key[0])
            return [self.record_ids[key],index,*words[1:]]
        def state(s):
            if arm:return [record(a.read32(a.read32(s)+4*i)) for i in range(a.read32(s+4))]
            return [record(C.cast(s.records,C.POINTER(C.c_void_p))[i]) for i in range(s.count)]
        active=state(self.state_arm if arm else self.state);names=[nt(self.data[row[1]].payload.name) for row in active];nss=[]
        slots=[]
        for i in range(a.read32(self.nsmap_arm+4) if arm else self.nsmap.count):
            if arm:
                p=a.read32(self.nsmap_arm)+20*i;slots.append((at(p),p+8))
            else:slots.append((nt(self.ns_entries[i].name),self.ns_entries[i].values))
        # Canonical identities are assigned in the real map's sorted order,
        # also when every retained record was removed before observation.
        nss=[[name,state(values)] for name,values in sorted(slots,key=lambda row:row[0])]
        attrs=[];stats=[]
        for i in range(2):
            if arm:
                p=self.actor_arm_ptr+32*i;ptr=a.read32(p+8);attrs.append(sorted([[at(ptr+12*j),a.read32(ptr+12*j+8)] for j in range(a.read32(p+12))]));stats.append([a.read32(a.read32(p+20)+4*j) for j in range(a.read32(p+24))])
            else:
                row=self.actor_rows[i];attrs.append(sorted([[nt(self.attrs[i][j].name),self.attrs[i][j].bits] for j in range(row.count)]));stats.append([C.cast(row.damage_perks,C.POINTER(U))[j] for j in range(row.damage_count)])
        return [active,names,sorted(nss),attrs,stats]

def fields(j):
    f=c.fixture_fields(j);actors=[(1,2,0),(0,2,0)];f['owner']=(j//2)%2;c.query_fields(j,f,actors)
    return actors,f

def primitives(original,p,digest):
    count=0;fn=p.native.sf2_perk_action_integer;fn.argtypes=[Text,C.c_void_p,C.c_size_t,C.c_void_p]
    scratch=C.create_string_buffer(65536)
    texts=['0','-0','1','-1','1e+06','-1.25','0.75','(0.75)','(-0.75)','(1+1)','1+1','(1/3)',
        '2147483647','2147483648','-2147483649','4294967295','9999999999999999999999999999',
        '(2147483647.9)','(-2147483648.9)','  +17suffix']
    for text in texts:
        original.string(0x10056000,text);expected=original.call(0x4a6fb5d0,0x10056000)
        t,w=p.text(text);out=U(999);op=p.words([999])
        status=fn(t,C.byref(scratch),len(scratch),C.byref(out));other=p.arm.call(p.arm.symbols['sf2_perk_action_integer'],*w,0x106d0000,65536,op)
        if status or other or expected!=out.value or expected!=p.arm.read32(op):raise RuntimeError(f'Action integer {text}: {status}/{other}/{expected}/{out.value}/{p.arm.read32(op)}')
        digest.update(json.dumps([text,expected]).encode());count+=1
    transforms=0;fn=p.native.sf2_perk_mod_transform;fn.argtypes=[C.c_void_p,U,U,U,U,C.c_void_p]
    for limit in [c.bits(10000),c.bits(1/3),c.bits(-7),0x7f800000,0x7fc12345]:
        aspect=Aspect(Text(),Text(),limit);ap=p.words([0,0,0,0,limit]);original.put(0x10056008,limit)
        for value in (0,1,3000,0xffffe926,0x80000000,0x7fffffff):
            for level,step in ((0,0),(19,10),(0xffffffff,10),(0x7fffffff,0x7fffffff)):
                scale=c.bits(108);raw=c.bits(float(value if value<0x80000000 else value-0x100000000))
                expected=original.call(0x4a67a734,0x10056000,raw,level,step,scale)
                out=U(999);op=p.words([999]);status=fn(C.byref(aspect),value,level,scale,step,C.byref(out))
                other=p.arm.call(p.arm.symbols['sf2_perk_mod_transform'],ap,value,level,scale,step,op)
                if status or other or expected!=out.value or expected!=p.arm.read32(op):raise RuntimeError(f'Modifier transform {limit:x}/{value:x}/{level:x}/{step:x}: {expected}/{out.value}/{p.arm.read32(op)}')
                digest.update(struct.pack('<5I',limit,value,level,step,expected));transforms+=1
    return dict(integer_cases=count,transform_cases=transforms)

def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--hard-float',action='store_true');parser.add_argument('--smoke',action='store_true');args=parser.parse_args()
    original=OriginalModifiers();portable=Portable(args.hard_float);digest=hashlib.sha256()
    paths=[INPUT/'ShadowFight2.elf',INPUT/'unpacked/files/assets/perks.xml',INPUT/'unpacked/files/assets/internalSettings.xml']
    hashes={p:sha256(p.read_bytes()) for p in paths}
    original.prepare(paths[1].read_bytes());original.load_cache()
    def element(record):
        tag,attrs,kids=record;n=ET.Element(tag,dict(attrs))
        for child in kids:
            if child[0]!='#text':n.append(element(child))
        return n
    corpus=[];tags={}
    for triggers in original.loaded_triggers.values():
        for trigger in triggers:
            for n in element(trigger).findall('Actions/*'):
                tags[n.tag]=tags.get(n.tag,0)+1
                if n.tag in ('ModAttributes','ModFlag','ClearMods'):corpus.append(n)
    fixtures=[
        '<ModAttributes Name="A" DamageFactor="17" CriticalDamage="?PlayerAttribute[Me].DamageFactor" Frames="1" Namespace="NS"/><ModFlag Name="F" Frames="?PlayerAttribute[Me].DamageFactor" Namespace="NS"/><ClearMods Name="A"/>',
        '<ModAttributes Name="A" DamageFactor="?Variable[EffectStep]" Frames="1" Namespace="NS"/><ModAttributes Name="B" DamageFactor="23" Frames="1"/><ModAttributes Name="C" DamageFactor="31" Frames="1" Namespace="NS"/>',
        '<ModFlag Name="F" Frames="1" Namespace="NS"/><ModFlag Name="F" Frames="1" Namespace="NS"/><ModFlag Name="F" Frames="1" Namespace="NS"/>',
        '<ModFlag Name="F" Player="Both" Frames="-1" Namespace="NS"/><ClearMods Name="F" Player="Both" Namespace="Missing"/>',
        '<ModAttributes Name="A" CriticalChance="3000" Frames="2"/><ModAttributes Name="B" Lifesteal="-3000" Frames="2" Namespace="NS"/>',
        '<ModAttributes Name="A" DamageFactor="1000000" CriticalDamage="-100000" Frames="0"/><ClearMods Namespace="Missing"/>',
        '<ModAttributes Name="A" DamageFactor="?Variable[EffectStep]" Frames="?Variable[EffectStep]" Namespace="NS"/>',
        '<ModFlag Name="F" Frames="60+?UniformFloatRandom[]*240" Namespace="NS"/><ModAttributes Name="A" CriticalDamage="?UniformFloatRandom[]*1000" Namespace="NS"/>',
        '<ModAttributes Player="Enemy" Name="A" DamageFactor="17" Frames="1"/><ClearMods Player="Me" Name="Missing"/>',
        '<ModAttributes Name="A" DamageFactor="17" Frames="1" Namespace="NS"/><ClearMods Namespace="NS"/>',
        '<ModFlag Name="F" Namespace="Z"/><ModAttributes Name="A" DamageFactor="7" Namespace="A"/><ClearMods/>'
    ]
    blocks=[ET.fromstring('<Trigger><Actions>'+ET.tostring(n,encoding='unicode')+'</Actions></Trigger>') for n in corpus]
    blocks += [ET.fromstring('<Trigger><Actions>'+text+'</Actions></Trigger>') for text in fixtures]
    counts=dict(source_action_records=len(corpus),source_action_tags=tags,lists=0,phases=0,query_boundaries=0,destructors=0,attribute_undo_phases=0,ticks=0,fight_present_phases=0)
    selected=list(enumerate(blocks))
    if args.smoke:selected=selected[-len(fixtures):]
    for index,xml in selected:
        want=original.build_actions(xml);actual=portable.begin(list(xml.find('Actions')),original.names)
        for row in want:row.pop('clear_name',None);row.pop('clear_namespace',None)
        if want!=actual:raise RuntimeError(f'Original/C modifier payload #{index}: {want}/{actual}')
        for j in range(8):
            actors,f=fields(j);mapping=[('CriticalChance','CriticalRating',c.bits(10000))] if j%3==2 else []
            for i,extra in enumerate(f['queries']['extras']):
                extra['attributes']=[(name,((j+1)*13+i*7)&0xffffffff) for name in original.names] if j!=7 else []
            original.setup_modifiers(actors,f,mapping,c.bits(108),10);portable.setup(actors,f,mapping,c.bits(108),10)
            def check(operation,indices=None):
                if operation=='apply':expected=original.apply(indices,j%2,(j//2)%2);got=portable.run(indices,j%2,(j//2)%2)
                elif operation=='tick':expected=original.tick();got=portable.run(operation='tick');counts['ticks']+=1
                else:expected=original.undo();got=portable.run(operation='undo');counts['attribute_undo_phases']+=1
                if expected!=got or original.query_trace!=portable.query_trace or original.read32(original.random_address())!=portable.random.value:
                    raise RuntimeError(f'Modifier #{index}/{j}/{operation} {ET.tostring(xml)}\n{expected}/{got}\n{original.query_trace}/{portable.query_trace}')
                counts['phases']+=1;counts['query_boundaries']+=len(original.query_trace);digest.update(json.dumps([index,j,operation,got,original.query_trace,portable.random.value]).encode())
            check('apply',list(range(len(actual))))
            if index>=len(corpus):
                elapsed=[0,0x7f800000,0xff800000,0x7fc12345,0x80000000,c.bits(1),c.bits(2),0][j]
                for q in range(original.read32(original.state+16),original.read32(original.state+20),4):original.put(original.read32(q)+16,elapsed)
                portable.elapsed(elapsed)
            check('tick');check('tick')
            # Mutate a real Variable value after application: removal must
            # reevaluate, including a different delta and different Frames.
            original.update_variable('EffectStep',c.bits(7));portable.variable('EffectStep',c.bits(7))
            if index>=len(corpus) and original.read32(original.state+16)!=original.read32(original.state+20):
                first=original.read32(original.read32(original.state+16))
                if original.read32(original.read32(first+12)+16)==3:check('undo')
            if index>=len(corpus):
                for q in range(original.read32(original.state+16),original.read32(original.state+20),4):original.uc.mem_write(original.read32(q),b'\x01')
                portable.mark();check('apply',[])
            # Force expiry via the actual end-of-batch clear scan. The real
            # clear action has no target filter and inserts missing namespaces.
            if any(row['kind']==3 for row in actual) and original.read32(original.state+16)!=original.read32(original.state+20):
                active=original.read32(original.read32(original.state+16));data=original.read32(active+12)
                if original.read32(data+16)==3:check('undo')
        # Direct apply/undo also runs with the real current Fight field view;
        # do not cross Fight-present expiration/ModExpires in this checkpoint.
        if index<len(corpus):
            for j in range(4):
                actors,f=fields(j);mapping=[('CriticalChance','CriticalRating',c.bits(10000))] if j==2 else []
                for i,extra in enumerate(f['queries']['extras']):
                    extra['attributes']=[(name,((j+1)*13+i*7)&0xffffffff) for name in original.names]
                original.setup_modifiers(actors,f,mapping,c.bits(108),10,fight=1);portable.setup(actors,f,mapping,c.bits(108),10,fight=1)
                check('apply',list(range(len(actual))));counts['fight_present_phases']+=1
                if actual[0]['kind']==3:check('undo');counts['fight_present_phases']+=1
        original.call(0x4a6f8e18,original.trigger);counts['destructors']+=1;counts['lists']+=1
        if (index+1)%50==0:print(f'Modifiers: {index+1}/{len(blocks)}',flush=True)
    if args.smoke:print('PASS modifiers smoke',counts,flush=True);return
    counts.update(primitives(original,portable,digest))
    sanitizer=temp_path('test-perk-modifiers-sanitize')
    subprocess.run(portable.flags+['-O1','-g','-fno-fast-math','-ffp-contract=off','-fsanitize=address,undefined','-fno-omit-frame-pointer']+portable.modules+[str(ROOT/'engine/tests/test_perk_modifiers.c'),'-lm','-o',str(sanitizer)],check=True)
    subprocess.run([str(sanitizer)],check=True)
    files=['tools/verify-perk-modifiers.py','engine/src/pow2.c','engine/include/sf2/pow2.h','tools/sf2_modifier_oracle.py','tools/sf2_condition_bindings.py','tools/verify-perk-conditions.py','tools/verify-perk-handlers.py','tools/verify-perk-context.py','tools/verify-perk-string.py','tools/verify_perk_runtime_native.py','tools/verify-perk-trigger.py','engine/tests/test_perk_modifiers.c','engine/Makefile','tools/check-engine.py','tools/audit-engine-checkpoint.py']
    files += [str(Path(p).relative_to(ROOT)) for p in portable.modules]
    files += [str(p.relative_to(ROOT)) for p in (ROOT/'engine/include/sf2').glob('*.h')]
    files += [Path(m.__file__).relative_to(ROOT).as_posix() for m in list(sys.modules.values()) if getattr(m,'__file__',None) and Path(m.__file__).parent==ROOT/'tools']
    for p,h in hashes.items():
        if sha256(p.read_bytes())!=h:raise RuntimeError('Original resources changed')
    report=dict(status='passed',**counts,result_sha256=digest.hexdigest(),arm_float_abi='hardfp' if args.hard_float else 'softfp',armv6k_elf_sha256=sha256(portable.arm_path.read_bytes()),native_sanitizers='ASan + UBSan passed',
        source_hashes={p.relative_to(ROOT).as_posix():h for p,h in hashes.items()},implementation_sha256={p:sha256((ROOT/p).read_bytes()) for p in set(files)},
        original_execution=['real Perk Actions factory/parsers, 6ff11c modifier dispatch, 6fcc1c apply/undo, 6fee54 ClearMods, retained flag registration, namespace lookup/insert',
            'real 700c34 expiration and 7010d8 timer traversal, including stale tail references, real attribute containers/getters/setters and powf transform',
            'real persistent expressions/dispatcher and parent Perk owner; all Frames evaluated before applying action bodies; real Trigger destructors'],
        fixtures=['typed current actor/ModelInfo/scene/account/query fields, actual ModelInfo constructors; bounded dispatcher accepts ModAttributes/ModFlag/ClearMods only',
            'Apply/direct undo include Fight-present current fields; Fight absent during expiration, when original skips namespace removal and ModExpires delivery',
            'temporary 56-byte record construction is an explicit caller adapter; real target getter/Frames and full dispatch execute, not the full outer callers'],
        limitations=['remaining Perk Action payloads/application, Fight-present expiration/ModExpires delivery, ratings and full C++ runtime destructors remain',
            'record/data/inserted attribute and namespace keys borrowed until all references removed; no implicit allocation/reclamation in C',
            'full ModelObject/combat/GUI integration absent; GUI unchanged and stage 2 incomplete'])
    suffix='-hardfp' if args.hard_float else '';(ROOT/'build/recovery'/('perk-modifiers'+suffix+'-validation.json')).write_text(json.dumps(report,indent=2)+'\n')
    print('PASS modifiers:',counts,flush=True)
if __name__=='__main__':main()
