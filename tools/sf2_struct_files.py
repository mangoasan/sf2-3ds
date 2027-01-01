"""C tables as files: the generators of a battle write headers with tables of constants; here the same tables become a
picture of the memory of the console (ARM32, little-endian) with a list of the places that hold pointers.

Payload: bytes of the picture, pointers, offset of the root, 0 (u32); offsets of the pointers; padding to 8; the picture. A pointer is stored as an
offset in the picture, the program adds the address (fighter/source/data_file.h). A null pointer is 0 and not in the list.
"""
import functools
import json
import re
import struct

BASIC = {'u8': 'B', 'i8': 'b', 'u16': 'H', 'i16': 'h', 'u32': 'I', 'i32': 'i', 'i64': 'q', 'f32': 'f'}
# name -> fields: name, type, count. A type with * is a pointer to a table of it; str: a string; f32*14: fourteen members in a row.
TYPES = {
    'HudTextureSpec': 'file:str width:u16 height:u16 bytes:u32 crc:u32',
    'HudPart': 'x:u16 y:u16 width:u16 height:u16 left:u16 top:u16 source_width:u16 source_height:u16',
    'SceneLayer': 'factor:f32 scales:u32 models:u32 first:u32 count:u32 emitter:u32 emitters:u32',
    'ScenePicture': 'texture:i32 part:u32 x:f32 y:f32 scale_x:f32 scale_y:f32 red:u8 green:u8 blue:u8 mover:i8',
    'SceneTrackPlace': 'first:u32 count:u32 at:u32 time:f32',
    'Sf2SceneBounds': 'on:u32 low:f32 high:f32',
    'SceneMover': 'tracks:SceneTrackPlace[4] speed:f32[2] base:f32[2] bounds:Sf2SceneBounds[2] strip:u32 strips:u32',
    'SceneStrip': 'y:u16 height:u16 left:u16 right:u16',
    'SceneWords': 'words:u32[75]',
    'SceneEmitter': 'x:f32 y:f32 all:SceneWords',
    'SceneSequence': 'mover:u32 count:u32 speed:f32 offset:f32 pause:f32',
    'SceneEmitterLook': 'x:u16 y:u16 width:u16 height:u16 blend:u32',
    'Sf2ScenePoint': 'period:f32 value:f32 a:f32 b:f32 c:f32',
    'FightReward': 'money:i64 prize_base:f32',
    'Sf2Vec3': 'x:f32 y:f32 z:f32',
    'Sf2FightRules': 'rounds:u32 seconds:i32 recovery:f32 slow_factor:u32 great:f32 start:Sf2Vec3[2] round_frames:u32 label_frames:u32 memory:f32[2]',
    'FighterSpec': 'name:str file:str crc:u32 bytes:u32',
    'MovePackSpec': 'file:str bytes:u32',
    'Sf2MoveText': 'data:str length:u32',
    'Sf2FightAttributeRule': 'name:Sf2MoveText value:f32',
    'Sf2TacticValue': 'numbers:f32*14 linear:u32',
    'Sf2TacticWeight': 'animation:Sf2MoveText value:Sf2TacticValue',
    'Sf2Tactic': 'half_life:f32 memory:f32 weights:Sf2TacticWeight* weight_count:u32 distance_error:Sf2TacticValue[2] frame_error:Sf2TacticValue[2] '
                 'response_delay:Sf2TacticValue[2]',
    'Sf2FightTacticName': 'name:str tactic:Sf2Tactic*',
    'BarFrame': 'name:str x:u16 y:u16 width:u16 height:u16',
    'HudFrame': 'name:str x:u16 y:u16 width:u16 height:u16 advance:i16 xoffset:i16 yoffset:i16',
    'SparkPart': 'x:u16 y:u16 width:u16 height:u16 rotated:u16 across:i16 up:i16',
    'SparkClip': 'texture:HudTextureSpec first:u32 frames:u32',
    'SparkAction': 'id:u32 clip:u32',
    'SoundSpec': 'name:str offset:u32 samples:u32 crc:u32',
    'Sf2FontGlyph': 'id:i32 x:i16 y:i16 width:i16 height:i16 xoffset:i16 yoffset:i16 xadvance:i16 pad:i16',
    'Sf2FightNameFont': 'line_height:i32 scale:f32 height_scale:f32 shift_y:f32',
    'Sf2FightPrizeFactors': 'perfect:f32 first:f32 combo:f32 shock:f32 style:f32',
    'Sf2FightStyleRules': 'per_hit:f32 decrease:f32 penalty:f32 multiplier:f32[6]',
    'Sf2TacticEquivalent': 'move:u32 instead:u32',
    'Sf2FightAiRules': 'pack_checksum:u32 equivalents:Sf2TacticEquivalent* equivalent_count:u32 node:Sf2MoveText threshold:f32',
    'AssetTables': 'bar_texture:HudTextureSpec bar_frames:BarFrame* bar_frame_count:u32 '
                   'hud_texture:HudTextureSpec hud_frames:HudFrame* hud_frame_count:u32 '
                   'timer_texture:HudTextureSpec marks_texture:HudTextureSpec hits_texture:HudTextureSpec digits_texture:HudTextureSpec results_texture:HudTextureSpec '
                   'marks_parts:HudPart* marks_part_count:u32 hits_parts:HudPart* hits_part_count:u32 results_parts:HudPart* results_part_count:u32 '
                   'timer_glyphs:Sf2FontGlyph* timer_glyph_count:u32 timer_line_height:i32 '
                   'number_glyphs:Sf2FontGlyph* number_glyph_count:u32 number_line_height:i32 '
                   'name_font:Sf2FightNameFont prize_factors:Sf2FightPrizeFactors prize_share:f32 '
                   'style_texture:HudTextureSpec style_parts:HudPart* style_part_count:u32 style_rules:Sf2FightStyleRules style_prizes:f32[6] move_style:f32* move_style_count:u32 '
                   'spark_parts:SparkPart* spark_part_count:u32 spark_clips:SparkClip* spark_clip_count:u32 drop_texture:HudTextureSpec drop_scale:f32 spark_actions:SparkAction* spark_action_count:u32 '
                   'arrow_texture:HudTextureSpec arrow_part:HudPart arrow_flashing:i32 '
                   'sound_file:str sound_bytes:u32 sound_crc:u32 sound_rate:u32 sounds:SoundSpec* sound_count:u32 start_sound:u32 '
                   'fighters:FighterSpec[2] move_pack:MovePackSpec turns:MovePackSpec hits:MovePackSpec ai_rules:Sf2FightAiRules '
                   'loadout_player:u8 loadout_opponent:u8 loadout_taught:u8 pad0:u8',
    # battle_data.h
    'TacticTable': 'rows:Sf2FightTacticName* count:u32',
    'SceneSpec': 'textures:HudTextureSpec* texture_count:u32 parts:HudPart** layers:SceneLayer* layer_count:u32 pictures:ScenePicture* picture_count:u32 '
                 'points:Sf2ScenePoint* movers:SceneMover* mover_count:u32 strips:SceneStrip* emitters:SceneEmitter* emitter_count:u32 '
                 'emitter_texture:HudTextureSpec* colour:u32 width:f32 height:f32 floor:f32 centre:f32[3] '
                 'sequences:SceneSequence* sequence_count:u32 looks:SceneEmitterLook* opaque:u32',
    'BattleSpec': 'title:str hits:MovePackSpec opponent:FighterSpec location:str faces:str[2] names:str[2] rewards:FightReward* rules:Sf2FightRules* '
                  'left:f32 right:f32 cheat:u32 tactic:Sf2Tactic* tables:MovePackSpec perks:u32 music:str enemies:u32 variants:u32 loadout:str models:str[4] player_rules:Sf2FightAttributeRule* player_rule_count:u32',
}


@functools.lru_cache(maxsize=None)
def fields(name):
    out = []
    for word in TYPES[name].split():
        field, kind = word.split(':')
        if m := re.fullmatch(r'(\w+)\*(\d+)', kind):
            out += [(f'{field}{i}', m[1], 0) for i in range(int(m[2]))]
        elif m := re.fullmatch(r'(\w+)\[(\d+)\]', kind):
            out.append((field, m[1], int(m[2])))
        else:
            out.append((field, kind, 0))
    return tuple(out)


@functools.lru_cache(maxsize=None)
def layout(kind):
    """Size and alignment."""
    if kind == 'str' or kind.endswith('*'):
        return 4, 4
    if kind in BASIC:
        n = struct.calcsize(BASIC[kind])
        return n, n
    at = align = 0
    for _, k, count in fields(kind):
        size, a = layout(k)
        at += -at % a + size * max(count, 1)
        align = max(align, a)
    return at + -at % align, align


class Picture:
    def __init__(self):
        self.data, self.pointers, self.strings, self.blocks = bytearray(), [], {}, {}

    def block(self, size, align):
        self.data += bytes(-len(self.data) % align)
        at = len(self.data)
        self.data += bytes(size)
        return at

    def string(self, text):
        if text not in self.strings:
            raw = text.encode() + b'\0'
            at = self.block(len(raw), 1)
            self.data[at:at + len(raw)] = raw
            self.strings[text] = at
        return self.strings[text]

    def point(self, at, target):
        struct.pack_into('<I', self.data, at, target)
        self.pointers.append(at)

    def table(self, kind, rows):
        """A table of the program once, also when several pointers show it."""
        key = (kind, id(rows))
        if key not in self.blocks:
            size, align = layout(kind)
            at = self.block(size * len(rows), align)
            self.blocks[key] = (at, rows)
            for i, row in enumerate(rows):
                self.put(at + size * i, kind, row)
        return self.blocks[key][0]

    def put(self, at, kind, value):
        if kind == 'str':
            if value is not None:
                self.point(at, self.string(value))
        elif kind.endswith('*'):
            if value is not None:
                self.point(at, self.table(kind[:-1], value))
        elif kind in BASIC:
            struct.pack_into('<' + BASIC[kind], self.data, at, value)
        else:
            rows = fields(kind)
            if isinstance(value, dict):
                if set(value) != {f for f, _, _ in rows}:
                    raise ValueError(f'{kind}: {set(value) ^ {f for f, _, _ in rows}}')
                value = [value[f] for f, _, _ in rows]
            if len(value) != len(rows):
                raise ValueError(f'{kind}: {len(value)} values for {len(rows)} fields')
            here = at
            for (_, k, count), v in zip(rows, value):
                size, align = layout(k)
                here += -(here - at) % align
                if count:
                    if len(v) != count:
                        raise ValueError(f'{kind}: a row of {len(v)}')
                    for i, one in enumerate(v):
                        self.put(here + size * i, k, one)
                else:
                    self.put(here, k, v)
                here += size * max(count, 1)


def picture(kind, value):
    p = Picture()
    root = p.table(kind, [value])
    p.data += bytes(-len(p.data) % 8)
    head = struct.pack('<4I', len(p.data), len(p.pointers), root, 0) + b''.join(struct.pack('<I', v) for v in sorted(p.pointers))
    return head + bytes(-len(head) % 8) + bytes(p.data)


TOKEN = re.compile(r'\s+|//[^\n]*|/\*.*?\*/|(?P<string>"(?:[^"\\]|\\.)*")|(?P<number>[-+]?(?:0x[0-9a-fA-F]+|(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?)[uf]*)'
                   r'|(?P<name>&?[A-Za-z_][\w:]*)|(?P<mark>[{},;=\[\]*])', re.S)


class Tables:
    """The constants of a generated header: name -> value; a name inside of a value is looked up in this table, then in base."""
    def __init__(self, text, base=None, constants=None):
        self.base, self.values, self.constants = base, {}, constants or {}
        for statement in re.findall(r'^constexpr\s+(.*?);[ \t]*(?://[^\n]*)?$', text, re.S | re.M):
            self.declare(statement)

    def __getitem__(self, name):
        if name in self.values:
            return self.values[name]
        if self.base is not None:
            return self.base[name]
        raise KeyError(name)

    def tokens(self, text):
        at, out = 0, []
        while at < len(text):
            m = TOKEN.match(text, at)
            if not m:
                raise ValueError(f'unknown text {text[at:at + 40]!r}')
            at = m.end()
            if m.lastgroup:
                out.append((m.lastgroup, m[m.lastgroup]))
        return out

    def declare(self, text):
        t = self.tokens(text)
        i = 0
        while i < len(t):                                           # up to the name: the word before =, [ or {
            if t[i][0] == 'name' and i + 1 < len(t) and t[i + 1][1] in ('=', '[', '{'):
                name = t[i][1]
                i += 1
                if t[i][1] == '[':
                    while t[i][1] != ']':
                        i += 1
                    i += 1
                if t[i][1] == '{':
                    self.values[name] = None
                    return
                value, i = self.value(t, i + 1)
                self.values[name] = value
            i += 1

    def value(self, t, i):
        kind, word = t[i]
        if word == '{':
            out = []
            i += 1
            while t[i][1] != '}':
                v, i = self.value(t, i)
                out.append(v)
                if t[i][1] == ',':
                    i += 1
            return out, i + 1
        if kind == 'string':
            return json.loads(word), i + 1
        if kind == 'number':
            if word.lower().startswith(('0x', '-0x')):
                return int(word.rstrip('uU'), 16), i + 1
            number = word.rstrip('uf')
            return (float(number) if re.search(r'[.eE]', number) or word.endswith('f') else int(number)), i + 1
        if word == 'nullptr':
            return None, i + 1
        if word.startswith('&'):
            if word not in self.values:
                found = self[word[1:]]
                self.values[word] = None if found is None else [found]
            return self.values[word], i + 1
        if word in self.constants:
            return self.constants[word], i + 1
        return self[word], i + 1
