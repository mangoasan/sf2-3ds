"""Genuine kind-6 parser, enum-pointer ABI and live playback vector erasure.

Game/libc bodies execute unchanged ARM. Hooks observe parser defaults,
arguments, visits and end-pointer writes; none supplies game answers.
"""
import struct
import xml.etree.ElementTree as ET
from unicorn import UC_HOOK_CODE, UC_HOOK_MEM_WRITE
from unicorn.arm_const import UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_SP
from sf2_additionaldamage_oracle import OriginalAdditionalDamage
from sf2_attack_assets import guest_string


class OriginalDisableInterval(OriginalAdditionalDamage):
    def cstring(self,text):
        raw=text.encode()+b'\0';p=self.call(0x4a78f3e8,len(raw));self.uc.mem_write(p,raw);return p

    def trace_program_runs(self):
        self.program_runs=[];programs={}
        for index,p in enumerate(self.actions):
            base=self.read32(p+24);kind=self.read32(p+16)
            if base:programs[base]=[index,'Frames']
            if kind==10:programs[p+0x50]=[index,'SetFrames']
            if kind in (17,18):programs[p+0x44]=[index,'Value']
            if kind==18:
                programs[p+0xf8]=[index,'MinValue'];programs[p+0x1ac]=[index,'MaxValue']
        def observe(uc,pc,size,context):
            role=programs.get(uc.reg_read(UC_ARM_REG_R0))
            if role is not None:self.program_runs.append(role)
        return self.uc.hook_add(UC_HOOK_CODE,observe,begin=0x4a20e7dc,end=0x4a20e7dc)

    def build_actions(self,*args,**kwargs):
        defaults=[]
        def observe(uc,pc,size,context):
            p=uc.reg_read(UC_ARM_REG_R0)
            defaults.append([guest_string(self,p+0x44),guest_string(self,p+0x50),self.uc.mem_read(p+0x34,1)[0]])
        h=self.uc.hook_add(UC_HOOK_CODE,observe,begin=0x4a6e6c08,end=0x4a6e6c08)
        try:rows=super().build_actions(*args,**kwargs)
        finally:self.uc.hook_del(h)
        for row,p in zip(rows,self.actions[-len(rows):] if rows else []):
            if row['kind']==6:
                if self.read32(p)!=0x4a8edc00 or self.read32(self.read32(p)+8)!=0x4a6e6c08:raise RuntimeError('Kind 6 vtable/parser changed')
                row.update(interval_name=guest_string(self,p+0x44),interval_type=guest_string(self,p+0x50))
        if defaults!=[['','',0]]*sum(row['kind']==6 for row in rows):raise RuntimeError(f'Kind 6 defaults changed: {defaults}')
        return rows

    def setup_intervals(self,blocks):
        """Real interval/Attack constructors/XML parsers; membership is a fixture.
        Every vector includes a readable one-past slot for the original LDR.
        """
        self.interval_objects=[];self.interval_vectors=[];self.interval_sizes=[];self.interval_fields=[]
        for actor,block in enumerate(blocks):
            doc=self.parse_document(ET.tostring(block),0x10028000+actor*0x1000)
            root=self.child(doc,'Intervals');child=self.call(0x4a238970,root)
            objects=[];fields=[]
            while child:
                holder=self.call(0x4a78f3e8,4);self.put(holder,child)
                attribute=self.call(0x4a238800,holder,self.cstring('Type'))
                ah=self.call(0x4a78f3e8,4);self.put(ah,attribute)
                text=self.call(0x4a238138,ah,self.cstring(''))
                span=self.call(0x4a78f3e8,12);self.string(span,self.text(text).decode())
                kind=self.call(0x4a47010c,span)
                entry=self.call(0x4a78f3e8,0xd4 if kind==4 else 0x28)
                if kind==4:self.call(0x4a47042c,entry)
                else:self.call(0x4a47005c,entry,kind)
                self.call(0x4a46fc3c,entry,holder);self.call(0x4a46fc80,entry)
                objects.append(entry);fields.append([guest_string(self,entry+12),self.read32(entry+24)])
                child=self.call(0x4a2388b8,holder)
            vector=self.call(0x4a78f3e8,4*(len(objects)+1))
            self.uc.mem_write(vector,struct.pack('<'+'I'*(len(objects)+1),*objects,0))
            playback=self.read32(0x10040630+actor*0x1000)
            for off,value in ((8,vector),(12,vector+4*len(objects)),(16,vector+4*(len(objects)+1))):self.put(playback+off,value)
            self.interval_objects.append(objects);self.interval_vectors.append(vector);self.interval_sizes.append(len(objects));self.interval_fields.append(fields)
        return self.interval_fields

    def interval_snapshot(self):
        result=[]
        for actor,objects in enumerate(self.interval_objects):
            playback=self.read32(0x10040630+actor*0x1000);base=self.read32(playback+8);count=(self.read32(playback+12)-base)//4
            result.append([count,[objects.index(self.read32(base+4*i)) for i in range(self.interval_sizes[actor])]])
        return result

    def trace_intervals(self):
        self.interval_trace=[];self.interval_abi=[]
        def observe(uc,pc,size,context):
            if pc in (0x4a44e518,0x4a44e5b0):
                playback=uc.reg_read(UC_ARM_REG_R0)
                actor=next(i for i in range(2) if self.read32(0x10040630+i*0x1000)==playback)
                arg=uc.reg_read(UC_ARM_REG_R1)
                if pc==0x4a44e518 and (arg!=uc.reg_read(UC_ARM_REG_SP)+4 or arg%4):raise RuntimeError('Type is not the actual local enum pointer at sp+4')
                self.interval_abi.append(['type' if pc==0x4a44e518 else 'name',actor,self.read32(arg) if pc==0x4a44e518 else self.text(arg).decode()])
        hooks=[self.uc.hook_add(UC_HOOK_CODE,observe,begin=pc,end=pc) for pc in (0x4a44e518,0x4a44e5b0)]
        def write(uc,access,address,size,value,context):
            for actor in range(2):
                playback=self.read32(0x10040630+actor*0x1000)
                if address==playback+12:
                    self.interval_trace.append(['end',actor,(value-self.interval_vectors[actor])//4,self.interval_snapshot()[actor][1]])
        for actor in range(2):
            address=self.read32(0x10040630+actor*0x1000)+12
            hooks.append(self.uc.hook_add(UC_HOOK_MEM_WRITE,write,begin=address,end=address+3))
        return hooks
