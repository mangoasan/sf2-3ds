#!/usr/bin/env python3
"""Rules of the fight of the application: rounds, time, arena, slow motion.

The same fight of stages.xml that gives the opponent its attributes
(sf2_fight_hits.WARRIOR) and the location it names. Attributes go through the
original pugixml readers with the defaults of 0x4a2709ec (fight), 0x4a42b458
and 0x4a429e30 (location); SlowMode and Great are the words the original
loader 0x4a6a8028 leaves; label frames come from the code of the labels
(OriginalFightRound.measure_labels).
"""
import struct
import xml.etree.ElementTree as ET

from sf2_fight_hits import STAGES, WARRIOR
from sf2_fight_round_oracle import SLOW, OriginalFightRound, bits, f32
from sf2_recovery import INPUT, ROOT, sha256

LOCATIONS = INPUT / 'assets/locations'
GREAT = 0x4a90cc14
CHILD, ATTRIBUTE, AS_INT, AS_FLOAT = 0x4a2387a4, 0x4a238800, 0x4a238160, 0x4a2382dc


class Reader:
    """Attributes of one element through the original readers."""

    def __init__(self, o, element):
        self.o = o
        data = ET.tostring(element, encoding='utf-8')
        o.uc.mem_write(o.INPUT_ADDRESS, data)
        o.call(0x4a239ad8, o.DOC)
        o.call(0x4a23a0cc, o.RESULT, o.DOC, o.INPUT_ADDRESS, len(data), 0x74, 0)
        if o.read32(o.RESULT):
            raise RuntimeError(f'{element.tag}: not read')
        self.node = self.handle(CHILD, o.DOC, element.tag)

    def handle(self, function, holder, name):
        self.o.uc.mem_write(self.o.NAME, name.encode() + b'\0')
        return self.o.call(function, holder, self.o.NAME)

    def value(self, name, reader, default):
        o = self.o
        o.put32(o.HOLDER, self.node)
        o.put32(o.HOLDER + 4, self.handle(ATTRIBUTE, o.HOLDER, name))
        return o.call(reader, o.HOLDER + 4, default)

    def integer(self, name, default):
        return struct.unpack('<i', struct.pack('<I', self.value(name, AS_INT, default)))[0]

    def number(self, name, default):
        return f32(self.value(name, AS_FLOAT, bits(default)))


_FILE_SHA_CACHE = {}
_PARAMS_XML_CACHE = {}


def _cached_sha256(path):
    key = str(path)
    val = _FILE_SHA_CACHE.get(key)
    if val is None:
        val = sha256(path.read_bytes())
        _FILE_SHA_CACHE[key] = val
    return val


def _as_int(elem, name, default):
    v = elem.get(name)
    if v is None:
        return default
    try:
        return int(v)
    except ValueError:
        return int(float(v))


def _as_f32(elem, name, default):
    v = elem.get(name)
    f = float(default) if v is None else float(v)
    return struct.unpack('<f', struct.pack('<f', f))[0]


def read_rules(o):
    """After o.load_hit_settings()."""
    import sf2_atf_native as AN
    zone, battle, fight = WARRIOR
    root = AN.cached_stages_root(STAGES)
    battle = root.find(f"./Zones/Zone[@Name='{zone}']/Battle[@Name='{battle}']")
    fight = battle.find(f"Fight[@Name='{fight}']")
    rules = dict(rounds=_as_int(fight, 'Rounds', 2), seconds=_as_int(fight, 'RoundTime', 60), recovery=_as_f32(fight, 'HealthRecovery', 1.0))
    location = fight.get('Location', battle.get('Location'))
    path = LOCATIONS / location / 'params.xml'
    pkey = str(path)
    place = _PARAMS_XML_CACHE.get(pkey)
    if place is None:
        place = ET.parse(path).getroot()
        _PARAMS_XML_CACHE[pkey] = place
    viewer = [e for e in place.iter('ModelsViewer')]
    if len(viewer) != 1:
        raise RuntimeError(f'{location}: {len(viewer)} places of the models')
    wall = _as_f32(place, 'Wall', 0.0)
    width = _as_f32(place, 'Width', 0.0)
    v0 = viewer[0]
    rules.update(
        # 0x4a40a448: left edge Wall, right edge Width - Wall.
        location=location, ring=(wall, struct.unpack('<f', struct.pack('<f', width - wall))[0]),
        starts=tuple((_as_f32(v0, f'{who}PositionX', 0.0), _as_f32(v0, f'{who}PositionY', 0.0), 0.0) for who in ('Player', 'Enemy')),
        slow=o.read32(SLOW), great=f32(o.read32(GREAT)), label_frames=o.measure_labels(),
        sources=[dict(path=p.relative_to(ROOT).as_posix(), sha256=_cached_sha256(p))
                 for p in (STAGES, path, STAGES.with_name('internalSettings.xml'))])
    if 'FrictionForce' in place.attrib:
        raise RuntimeError('the location has its own friction')
    return rules


def header_lines(rules):
    """constexpr Sf2FightRules and the ring for the application."""
    number = lambda v: f'{float(v)!r}f'
    points = ', '.join('{' + ', '.join(map(number, p)) + '}' for p in rules['starts'])
    frames = rules['label_frames']
    return [
        f'// Fight {"/".join(WARRIOR)} at {rules["location"]}.',
        f'constexpr Sf2FightRules kRules = {{{rules["rounds"]}u, {rules["seconds"]}, {number(rules["recovery"])}, {rules["slow"]}u, '
        f'{struct.unpack("<f", struct.pack("<f", rules["great"]))[0]:.9g}f, {{{points}}}, {frames[2]}u, {frames[5]}u, {{0.0f, 0.0f}}}};',
        f'constexpr float kArenaLeft = {number(rules["ring"][0])}, kArenaRight = {number(rules["ring"][1])};',
    ]


def main():
    o = OriginalFightRound()
    o.load_hit_settings()
    rules = read_rules(o)
    print(rules)
    print('\n'.join(header_lines(rules)))


if __name__ == '__main__':
    main()
