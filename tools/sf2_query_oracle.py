"""Explicit actor/Fight fixtures for genuine Perk query handlers."""
import struct

from sf2_string_oracle import OriginalStrings


class OriginalQueries(OriginalStrings):
    def actors(self, actors, me, settings):
        super().actors(actors,me,settings)
        self.setup_query_fields()

    def setup_query_fields(self):
        # Real intern pool and getter over fixed 16-entry attribute buckets.
        self.uc.mem_write(0x4a8fbaa4,bytes(12))
        self.uc.mem_write(0x10018000,b'\0')
        empty=self.call(0x4a1f57d8,0x4a8fbaa4,0x10018000)
        self.map_locations=[]
        for i,extra in enumerate(self.extras):
            obj=0x10040000+i*0x1000;info=obj+0x800
            attributes=extra['attributes']
            chunks=[]
            for start in range(0,len(attributes),16):
                bucket=self.call(0x4a78f3e8,128)
                self.uc.mem_write(bucket,struct.pack('<32I',*([empty,0]*16)))
                chunks.append(bucket)
                for j,(name,value) in enumerate(attributes[start:start+16]):
                    self.uc.mem_write(0x10018000,name.encode()+b'\0')
                    intern=self.call(0x4a1f57d8,0x4a8fbaa4,0x10018000)
                    self.uc.mem_write(bucket+j*8,struct.pack('<2I',intern,value))
            storage=self.call(0x4a78f3e8,max(4,len(chunks)*4))
            if chunks:self.uc.mem_write(storage,struct.pack(f'<{len(chunks)}I',*chunks))
            self.uc.mem_write(info+0x1d8,struct.pack('<4I',0,storage,storage+len(chunks)*4,storage+len(chunks)*4))
            if not extra['info_present']:self.uc.mem_write(obj+0x1f4,bytes(4))
            # Genuine std::map<string,float> insertion/rebalance, then genuine
            # lookup inside 4a6e0068. This is not a dictionary lookup hook.
            header=self.call(0x4a78f3e8,0x28)
            self.uc.mem_write(header,struct.pack('<4I',0,0,header,header))
            self.uc.mem_write(obj+0x2f4,struct.pack('<3I',header,0,header))
            self.map_locations.append(obj+0x2f4)
            for name,value in extra['variables']:
                self.string(0x10022000,name)
                self.uc.mem_write(0x1002200c,struct.pack('<I',value))
                self.uc.mem_write(0x10022100,struct.pack('<I',header))
                self.call(0x4a3fb0d0,0x10022108,obj+0x2f4,0x10022100,0x10022000)
            if self.read32(obj+0x2f8)!=len(extra['variables']):
                raise RuntimeError('Original variable map count mismatch')
        fight=0x10030000
        self.uc.mem_write(fight,bytes(0x500))
        self.uc.mem_write(fight+0x22c,struct.pack('<I',fight+0x300))
        self.uc.mem_write(fight+0x440,struct.pack('<I',self.fight_type))
        self.uc.mem_write(0x4a902364,struct.pack('<I',fight if self.fight_present else 0))
        self.map_sizes=[self.read32(p+4) for p in self.map_locations]

    def query(self, expression, actors, extras, me=0, fight_present=1, fight_type=0x15):
        self.extras=extras;self.fight_present=fight_present;self.fight_type=fight_type
        result=super().evaluate(expression,actors=actors,me=me,real_handlers=True)
        if self.map_sizes!=[self.read32(p+4) for p in self.map_locations]:
            raise RuntimeError('Variable query unexpectedly inserted into original map')
        return result
