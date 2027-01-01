"""Real Hit, RoundParameter and PRNG bodies with explicit live-field fixtures."""
import struct
from unicorn import UC_HOOK_CODE
from unicorn.arm_const import UC_ARM_REG_R1
from sf2_query_oracle import OriginalQueries


class OriginalContext(OriginalQueries):
    def actors(self, actors, me, settings):
        super().actors(actors, me, settings)
        self.setup_context_fields()

    def setup_context_fields(self):
        fight=0x10030000;hit=0x10031000;attack=0x10032000
        h=self.context['hit'];rounds=self.context['rounds']
        def word(p,v): self.uc.mem_write(p,struct.pack('<I',v & 0xffffffff))
        def actor(i): return 0 if i==0xffffffff else 0x10040000+i*0x1000
        self.uc.mem_write(hit,bytes(0x80));self.uc.mem_write(attack,bytes(0xc0))
        word(fight+0x1f4,hit if h['present'] else 0)
        word(hit+0x2c,attack);word(hit+0x30,h['base_damage']);word(hit+0x34,h['damage'])
        self.string(hit+0x3c,h['defense_attribute'])
        self.uc.mem_write(hit+0x52,bytes((h['block'],h['critical'],h['shock'])))
        word(hit+0x58,actor(h['player']));word(hit+0x5c,actor(h['enemy']))
        for i,name in enumerate(h['animations']):self.string(0x10033000+i*12,name)
        count=len(h['animations'])
        self.uc.mem_write(attack+0xa8,struct.pack('<3I',0x10033000,0x10033000+count*12,0x10033000+count*12))
        for guard,holder,name,scale in ((0x4a90ccc8,0x4a90cccc,'BlockDamageFactor',h['block_scale']),
                (0x4a90ccdc,0x4a90cce0,'CriticalDamage',h['critical_scale'])):
            word(guard,1);self.string(holder,name);word(holder+12,scale)
        # Genuine Fight getters and masked int read, no getter interception.
        stage=0x10035000;timer=0x10036000;info=0x10037000
        self.uc.mem_write(stage,bytes(0x200));self.uc.mem_write(timer,bytes(0x200));self.uc.mem_write(info,bytes(0x20))
        word(fight+0x138,stage);word(fight+0x274,rounds[0]);word(stage+0x12c,timer)
        word(timer+0x13c,info);word(info+4,rounds[2]) # duration in seconds
        mask=rounds[1] ^ self.read32(0x4a8fbbf0)
        signed=mask if mask<0x80000000 else mask-0x100000000
        check=int.from_bytes(struct.pack('<I',(signed>>3)&0xffffffff),'big')
        word(timer+0x128,mask);word(timer+0x12c,check)
        self.seed_address=self.read32(0x4a8efdd8)
        word(self.seed_address,self.context['seed'])

    def query_context(self, expression, actors, extras, context, **kw):
        self.context=context
        self.float_formats=[]
        hook=self.uc.hook_add(UC_HOOK_CODE,lambda uc,a,n,c:self.float_formats.append(uc.reg_read(UC_ARM_REG_R1)),
            begin=0x4a155aa4,end=0x4a155aa4)
        try:result=self.query(expression,actors,extras,**kw)
        finally:self.uc.hook_del(hook)
        return (*result,self.read32(self.seed_address))

    def uniform(self,seed,scale):
        self.rewind();self.uc.mem_write(0x10038000,struct.pack('<I',seed))
        bits=self.call(0x4a20ee98,0x10038000,scale)
        return bits,self.read32(0x10038000)

    def rounding(self,bits,digits,mode):
        return self.call((0x4a20f1ac,0x4a20f250,0x4a20f160,0x4a20f300)[mode],bits,digits & 0xffffffff)
