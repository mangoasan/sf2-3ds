"""Genuine ModExpires parser/getter/matcher. No callee stubs.

Only the event and its borrowed expired-name std::string are typed fixtures.
The actual event matcher copies that string, calls the real Name getter and
compares it, applies Not, then destroys the copy.
"""
import struct
from unicorn import UC_HOOK_CODE
from sf2_move_event_oracle import OriginalMoveEvents, EVENT, TEXT, INTERVAL

MOD_BOUNDARIES = {'event_matcher':0x4a488368,'mod_matcher':0x4a484604,
                  'mod_post_parse':0x4a468f7c,'mod_name':0x4a469260,
                  'string_copy':0x4a004084,'memcmp':0x4a7a8dc0}


class OriginalMoveEventModExpires(OriginalMoveEvents):
    def __init__(self):
        super().__init__()
        self.mod_hits=dict.fromkeys(MOD_BOUNDARIES,0)
        for name,address in MOD_BOUNDARIES.items():
            self.uc.hook_add(UC_HOOK_CODE,self._count_mod,user_data=name,begin=address,end=address)
        self.mod_code=self._mod_code()

    def _count_mod(self,uc,address,size,name):
        if self.tracing or self.parsing:self.mod_hits[name]+=1

    def _mod_code(self):
        return bytes(self.uc.mem_read(0x4a484604,0x54))+bytes(self.uc.mem_read(0x4a468f7c,0x2ec))

    def read_mod_name(self,spec):
        p=self._run(0x4a469260,spec['address'])
        if p!=spec['address']+0x3c:raise RuntimeError('unexpected ModExpires Name address')
        return self.cpp_string(self.read32(p),self.read32(p+4))

    def match_mod(self,spec,event_type,name):
        if len(name)>0x800:raise RuntimeError('fixture name too long')
        self.uc.mem_write(TEXT,name+b'\0')
        self.uc.mem_write(INTERVAL,struct.pack('<3I',TEXT,TEXT+len(name),TEXT+len(name)+1))
        self.uc.mem_write(EVENT,struct.pack('<5I',0x5a5a5a50,0x5a5a5a54,INTERVAL,0x5a5a5a5a,event_type))
        extra=((spec['address'],0x48),(EVENT,0x20),(INTERVAL,12),(TEXT,len(name)+1))
        before=self._guard(extra)
        if self._mod_code()!=self.mod_code or self._event_code()!=self.event_code:
            raise RuntimeError('original code modified')
        value=self._run(0x4a488368,0x5a5a5a58,spec['address'],0x5a5a5a5c,EVENT)
        if self._guard(extra)!=before:raise RuntimeError('borrowed ModExpires input modified')
        return value
