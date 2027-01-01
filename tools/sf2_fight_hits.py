#!/usr/bin/env python3
"""SFHT: what a hit needs beyond the Moves, the companion of one SFMV file.

Settings are read from the memory the original loader 0x4a6a8028 fills from
internalSettings.xml; the Hit inside an Event condition, the byte +0x148 of a
Move and the FileName of a HitEffect from the objects of the original loader
of moves.xml. The fighters are a configuration of this project, written from
original data: the player has the StartingAttributes of CharacterProgress.xml,
the opponent the same attributes with those of one Warrior of stages.xml.
Reader: engine/src/fight_hit_data.c.
"""
import argparse
import json
import struct
import xml.etree.ElementTree as ET
import zlib
from pathlib import Path

import sf2_fight_pack as PK
from sf2_fight_hit_oracle import OriginalFightHit, bits
from sf2_recovery import INPUT, ROOT, sha256

ASSETS = INPUT / 'unpacked/files/assets'
PROGRESS, STAGES = ASSETS / 'CharacterProgress.xml', ASSETS / 'stages.xml'
WARRIOR = ('Punchbag', 'Bosses', '1')       # zone, battle, fight
MAGIC, VERSION, EVENT_KIND, HIT_EFFECT = 0x54484653, 1, 0x15, 9
HIT, ANIMATION_END = 6, 10                  # types of the event inside an Event condition
require = PK.require


def starting_attributes():
    row = ET.parse(PROGRESS).getroot().find('.//StartingAttributes')
    return [(k.encode(), int(v)) for k, v in row.attrib.items()]


def fighters(start=None):
    """[(is_player, attributes, align rules)] of the player and the opponent."""
    start = start or starting_attributes()
    zone, battle, fight = WARRIOR
    path = f"./Zones/Zone[@Name='{zone}']/Battle[@Name='{battle}']/Fight[@Name='{fight}']/Warriors/Warrior"
    warrior = ET.parse(STAGES).getroot().find(path)
    own = {k: int(warrior.get(k.decode(), v)) for k, v in start}
    # 0x4a29d62c: Factor, Shift, Priority 0, Eclipse absent = 2.
    rules = [(bits(float(d.get('Factor', 0))), bits(float(d.get('Shift', 0))), int(d.get('Priority', 0)), 2)
             for d in warrior.find('AttributesAlign')]
    return [(1, start, []), (0, list(own.items()), rules)]


class Strings:
    def __init__(self):
        self.data, self.places = bytearray(), {}

    def put(self, text):
        if text not in self.places:
            self.places[text] = len(self.data)
            self.data += text + b'\0'
        return struct.pack('<2I', self.places[text], len(text))


def nested_hits(world, pack):
    """(offset in the SFMV image, type, Not, Name, Type) of every Event condition: a Hit, or the end of a named Animation of my own
    (0x4a466060 -> 0x4a467070), which has no Type and no Not."""
    o, rows = world.o, []
    for address, c in pack.writer.m.nested:
        event = o.read32(c['address'] + 0x14)
        kind = o.read32(event + 8)
        require(kind == HIT or (kind == ANIMATION_END and o.text(event + 0x10) and not o.text(event + 0x1c) and not o.uc.mem_read(event + 0x34, 1)[0]),
                f'nested event of another type: {kind} {o.text(event + 0x10)}')
        require(o.read32(c['address'] + 0x10) == 1 and o.read32(event + 0x38) == 1, 'nested event')
        require(not o.text(event + 0x28), 'nested event attributes')
        negate = o.uc.mem_read(c['address'] + 0xc, 1)[0]    # 0x4a467aa4 does not read the event's own Not
        rows.append((address - PK.BASES[0], kind, negate, o.text(event + 0x10), o.text(event + 0x1c)))
    return rows


def check_attacks(world, pack):
    """The Player/Enemy factors +0x28..+0x3c of every Attack are 1 and stay 1."""
    o = world.o
    for k in pack.chosen[0]:
        for p in world.full_move(k)['interval_pointers']:
            if o.read32(p + 0x18) != 4:
                continue
            raw = bytes(o.uc.mem_read(p + 0x28, 0x18))
            require(raw[4:8] == raw[16:20] == struct.pack('<f', 1.0) and not raw[0] and not raw[12], 'an Attack with a factor')


def shock_weapon(o):
    """<Shock> for a fighter with a weapon: SetAttribute (0x4a6b1db0 +0x38, +0x44) and Impulse (+0x48), from the words
    load_hit_settings() has kept: load_settings() of the cycle oracle clears them."""
    at, raw = o.kept[0]
    word = lambda address: struct.unpack_from('<I', raw, address - at)[0]
    begin, end = word(0x4a90ce18), word(0x4a90ce1c)
    return bytes(o.uc.mem_read(begin, end - begin)), word(0x4a90ce24), [word(0x4a90ce28 + 4 * k) for k in range(3)]


def compile_hits(world, pack, settings, team=None, weapons=None):
    """weapons: the names (list.xml) of the weapons of both fighters, None for two with Fists."""
    o, strings = world.o, Strings()
    cache = pack.__dict__.get('_hits_pack_cache')
    if cache is None:
        check_attacks(world, pack)
        flags = bytes(o.uc.mem_read(world.moves[k]['arm'] + 0x148, 1)[0] for k in pack.chosen[0])
        events = nested_hits(world, pack)
        pointer = {n: p for p, n in world.action_index.items()}
        effects = [(n, o.text(pointer[a] + 0x1c)) for n, a in enumerate(pack.writer.action_ids) if world.actions[a]['method'] == HIT_EFFECT]
        shock = shock_weapon(o)
        cache = (flags, events, effects, shock)
        pack.__dict__['_hits_pack_cache'] = cache
    else:
        flags, events, effects, shock = cache
    team = team or fighters()
    text, word = strings.put, lambda *v: struct.pack(f'<{len(v)}I', *(x & 0xffffffff for x in v))
    body = b''.join(text(name) + word(value) for name, value in settings['coefficients'])
    body += struct.pack('<2f2I', settings['shock_threshold'], settings['frame_reduction'], settings['loosening_delay'],
                        settings['damage_factor_max'])
    body += text(settings['block_defense']) + text(settings['default_defense']) + word(
        *settings['combo'], settings['counter_punches'], settings['doubling_range'])
    body += flags + bytes(-len(flags) % 4)
    body += b''.join(word(at, event, negate) + text(name) + text(kind) for at, event, negate, name, kind in events)
    body += b''.join(word(n) + text(name) for n, name in effects)
    body += b''.join(text(name) + word(value) for name, value in settings['targets'])
    body += b''.join(text(name) + word(*numbers) + text(apply) for name, *numbers, apply in settings['formulas'])
    body += b''.join(text(name) + word(base) + text(attribute) for name, base, attribute in settings['charges'])
    weapons = weapons or [next(row[1] for row in PK.FISTS[0] if row[0] == b'Weapon')] * 2
    for weapon, (player, attributes, rules) in zip(weapons, team):
        body += word(player, int(weapon == settings['shock_weapon']), 0, len(attributes), len(rules))
    body += b''.join(text(name) + word(value) for _, attributes, _ in team for name, value in attributes)
    body += b''.join(word(*rule) for _, _, rules in team for rule in rules)
    armed = any(weapon != settings['shock_weapon'] for weapon in weapons)
    if armed:
        name, value, impulse = shock
        require(all(name in dict(a) for w, (_, a, _) in zip(weapons, team) if w != settings['shock_weapon']), 'a weapon without its attribute')
        body += text(name) + word(value, *impulse)
    body += bytes(strings.data)
    header = word(MAGIC, VERSION, 64 + len(body), zlib.crc32(body), struct.unpack_from('<I', pack.data, 28)[0], len(flags), len(events),
                  len(effects), len(settings['targets']), len(settings['formulas']), len(settings['charges']),
                  sum(len(row[1]) for row in team), sum(len(row[2]) for row in team), len(strings.data), int(armed), 0)
    return header + body


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('output', type=Path)
    args = ap.parse_args()
    world = PK.load_world(OriginalFightHit)
    settings = world.o.load_hit_settings()
    world.delays = world.o.load_settings()
    data = compile_hits(world, PK.Pack(world), settings)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_bytes(data)
    print(f'{args.output}: {len(data)} bytes, {sha256(data)}')


if __name__ == '__main__':
    main()
