"""Native and ARM11 sides of the Perk parameter differential check."""
import ctypes as C
import os
import struct
import subprocess

from sf2_recovery import ROOT, Arm11Reader, temp_path


class Text(C.Structure):
    _fields_ = [('data', C.c_void_p), ('length', C.c_size_t)]
class Parameter(C.Structure):
    _fields_ = [('name', Text), ('value', Text)]
class Definition(C.Structure):
    _fields_ = [('name', Text), ('id', C.c_uint32), ('has_rating', C.c_uint32),
                ('parameters', C.c_void_p), ('parameter_count', C.c_uint32)]
class Request(C.Structure):
    _fields_ = [('name', Text), ('has_set', C.c_uint32), ('has_rating', C.c_uint32),
                ('parameters', C.c_void_p), ('parameter_count', C.c_uint32)]


class PortablePerkRuntime:
    def __init__(self, definitions, hard_float):
        self.out = ROOT/'build/recovery'
        self.flags = [os.environ.get('CC','clang'), '-std=c11', '-Wall', '-Wextra', '-Werror', '-Wconversion',
                      '-fno-fast-math', '-ffp-contract=off', '-I', str(ROOT/'engine/include')]
        self.modules = [str(ROOT/'engine/src'/name) for name in ('perk.c','perk_expression.c')]
        suffix = '-hardfp' if hard_float else ''
        library = temp_path('libsf2-perk-runtime'+suffix+'.so')
        subprocess.run(self.flags+['-O2','-shared','-fPIC']+self.modules+['-o',str(library)], check=True)
        self.native = C.CDLL(str(library))
        self.native.sf2_perk_expand_expression.argtypes = [Text, C.c_void_p, C.c_uint32, C.c_void_p,
                                                         C.c_size_t, C.c_void_p, C.c_void_p, C.c_size_t]
        self.native.sf2_perk_rating_parameter.argtypes = [C.c_void_p, Text, C.c_void_p, C.c_uint32]
        self.native.sf2_perk_map_instance_plan.argtypes = [C.c_void_p,C.c_void_p,C.c_uint32,C.c_void_p,C.c_void_p,C.c_size_t]
        self.arm_path = self.out/('armv6k/sf2-engine-hardfp.elf' if hard_float else 'armv6k/sf2-animation-armv6k.elf')
        self.arm = Arm11Reader(self.arm_path)
        self.keep = []
        self.string = 0x10500000
        self.defs = (Definition*len(definitions))()
        parameter_address = 0x10410000
        for i,node in enumerate(definitions):
            setting = node.find('Set')
            values = list(setting.attrib.items()) if setting is not None else []
            p = self.native_pairs(values)
            rating = int(node.find('RatingEvaluation') is not None)
            self.defs[i] = Definition(self.text(node.get('Name')),int(node.get('ID')),rating,
                                      C.addressof(p) if values else 0,len(values))
            self.arm.uc.mem_write(0x10400000+i*24,struct.pack('<6I',*self.arm_text(node.get('Name')),
                int(node.get('ID')),rating,self.arm_pairs(values,parameter_address),len(values)))
            parameter_address += len(values)*16
        self.def_keep = self.keep
        self.keep = []
        self.capacity = 8192
        self.output = C.create_string_buffer(self.capacity)
        self.scratch = C.create_string_buffer(self.capacity*2)

    def text(self, value):
        b = value.encode(); s = C.create_string_buffer(b); self.keep.append(s)
        return Text(C.addressof(s),len(b))

    def arm_text(self,value):
        b=value.encode(); address=self.string; self.string += len(b)+1
        self.arm.uc.mem_write(address,b+b'\0')
        return address,len(b)

    def native_pairs(self,values):
        p=(Parameter*len(values))(*(Parameter(self.text(k),self.text(v)) for k,v in values))
        self.keep.append(p)
        return p

    def arm_pairs(self,values,address):
        if not values:return 0
        self.arm.uc.mem_write(address,b''.join(struct.pack('<4I',*self.arm_text(k),*self.arm_text(v)) for k,v in values))
        return address

    def arguments(self,values):
        self.keep=[];self.string=0x10600000
        np=self.native_pairs(values)
        return np,self.arm_pairs(values,0x10460000)

    def expand(self,value,values):
        np,ap=self.arguments(values)
        length=C.c_size_t(0xa5a5a5a5)
        result=self.native.sf2_perk_expand_expression(self.text(value),np,len(values),self.output,
            self.capacity,C.byref(length),self.scratch,len(self.scratch))
        ar=self.arm.call(self.arm.symbols['sf2_perk_expand_expression'],*self.arm_text(value),ap,len(values),
                         0x10470000,self.capacity,0x10468000,0x10480000,self.capacity*2)
        if result or ar != result:raise RuntimeError(f'expression status differs for {value!r}: C={result}, ARM={ar}')
        actual=self.output.raw[:length.value]
        al=self.arm.read32(0x10468000)
        if bytes(self.arm.uc.mem_read(0x10470000,al+1)) != actual+b'\0':
            raise RuntimeError('expression original/native/ARM bytes differ')
        return actual.decode()

    def rating(self,value,values):
        np,ap=self.arguments(values)
        text=Text()
        result=self.native.sf2_perk_rating_parameter(C.byref(text),self.text(value),np,len(values))
        ar=self.arm.call(self.arm.symbols['sf2_perk_rating_parameter'],0x10468000,*self.arm_text(value),ap,len(values))
        if result or ar != result:raise RuntimeError(f'rating parameter status differs for {value!r}')
        pointer,length=struct.unpack('<2I',self.arm.uc.mem_read(0x10468000,8))
        actual=C.string_at(text.data,text.length)
        if bytes(self.arm.uc.mem_read(pointer,length)) != actual:raise RuntimeError('rating parameter bytes differ')
        return actual.decode()

    def map_plan(self,name,values,rating):
        np,ap=self.arguments(values)
        req=Request(self.text(name),0,int(rating),C.addressof(np) if values else 0,len(values))
        self.arm.uc.mem_write(0x10430000,struct.pack('<6I',*self.arm_text(name),0,int(rating),ap,len(values)))
        plan=(C.c_uint32*5)();parameters=(Parameter*128)()
        result=self.native.sf2_perk_map_instance_plan(plan,self.defs,len(self.defs),C.byref(req),parameters,128)
        ar=self.arm.call(self.arm.symbols['sf2_perk_map_instance_plan'],0x10440000,0x10400000,len(self.defs),
                         0x10430000,0x10450000,128)
        if result or ar != result:raise RuntimeError('map plan status differs')
        if bytes(plan) != bytes(self.arm.uc.mem_read(0x10440000,20)):raise RuntimeError('map plan differs C/ARM')
        values=[(C.string_at(p.name.data,p.name.length).decode(),C.string_at(p.value.data,p.value.length).decode())
                for p in parameters[:plan[4]]]
        arm_values=[]
        for i in range(plan[4]):
            a,b,c,d=struct.unpack('<4I',self.arm.uc.mem_read(0x10450000+i*16,16))
            arm_values.append((bytes(self.arm.uc.mem_read(a,b)).decode(),bytes(self.arm.uc.mem_read(c,d)).decode()))
        if values != arm_values:raise RuntimeError('map parameter values differ C/ARM')
        return list(plan),values

    def sanitizers(self):
        executable=temp_path('test-perk-runtime-sanitize')
        subprocess.run(self.flags+['-O1','-g','-fsanitize=address,undefined','-fno-omit-frame-pointer']+
                       self.modules+[str(ROOT/'engine/tests/test_perk_runtime.c'),'-o',str(executable)],check=True)
        subprocess.run([str(executable)],check=True)
